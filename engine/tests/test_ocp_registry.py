"""Fixture tests for OCP state bulk load (spec 0041 / #203)."""

from __future__ import annotations

import gzip
import json
import re
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import httpx
from sqlalchemy import text

from naijaledger.finance.loader_pacing import LoaderPacing
from naijaledger.finance.ocds import normalize_ocds_release
from naijaledger.finance.ocds_load import load_normalized_release
from naijaledger.finance.ocds_models import (
    NormalizedAward,
    NormalizedParty,
    NormalizedRelease,
    NormalizedTender,
)
from naijaledger.finance.ocp_load import (
    LoadHooks,
    _gate_publication,
    load_all_publications,
    load_publication_body,
    run_load_job,
)
from naijaledger.finance.ocp_registry import (
    OcpPublication,
    flatten_compiled_release,
    licence_matches_record,
    normalize_ocp_release,
    parse_last_retrieved,
    parse_licence_field,
    parse_licence_record,
    prepare_release_dict,
    publication_download_url,
    publication_page_url,
)
from naijaledger.jobs.service import enqueue_due_fetch_jobs
from naijaledger.seeds.catalog import SEED_APPROVED_BY, SEED_CATALOG
from naijaledger.seeds.run import apply_seed_catalog
from naijaledger.sources.models import SourceCreate
from naijaledger.sources.service import approve_source, create_source

_FIXTURES = Path(__file__).parent / "fixtures"
_LICENCE_PHRASE = "Open Data Commons Public Domain Dedication and Licence (PDDL)"


def _write_licence(tmp_path: Path, slug: str, publication_id: str) -> Path:
    path = tmp_path / f"ocp-state-{slug}.md"
    path.write_text(
        f"""# Licence record — {slug}

- **Publication URL**: https://data.open-contracting.org/en/publication/{publication_id}
- **Download URL**: https://data.open-contracting.org/en/publication/{publication_id}/download?name=full.jsonl.gz
- **Licence phrase as read**: {_LICENCE_PHRASE}
- **Date read**: 2026-10-10
- **Signed by**: human:founder-2026-10-10
""",
        encoding="utf-8",
    )
    return path


def _seed_source(db_connection, publication: OcpPublication):
    source = create_source(
        db_connection,
        SourceCreate(
            name=f"OCP {publication.state_name}",
            jurisdiction="state",
            region=publication.state_name,
            category="procurement",
            url=publication_download_url(publication.publication_id),
            fetch_method="api",
            format="json",
            expected_cadence=None,
            added_by="test",
            ingest_role="leaf",
        ),
    )
    approve_source(db_connection, source.id, approved_by="human:issue-203")
    return source


def _fake_store(monkeypatch):
    def store(minio_client, bucket, body, content_type="application/octet-stream"):
        digest = f"sha256/{len(body)}"
        return {"archive_key": digest, "content_hash": digest[7:]}

    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", store)


def test_flatten_edo_required_for_supplier() -> None:
    raw = json.loads(gzip.open(_FIXTURES / "ocp_edo.jsonl.gz", "rt").readline())
    assert raw["awards"][0].get("suppliers") is None
    flat = flatten_compiled_release(raw)
    assert flat["awards"][0]["suppliers"][0]["name"] == "SOLWIN ENGINEERING COMPANY LIMITED"
    prepared = prepare_release_dict(raw)
    release = normalize_ocds_release(prepared)
    assert release.awards[0].value_amount == 18383599000
    assert "SOLWIN" in release.awards[0].supplier_ref or any(
        "SOLWIN" in p.canonical_name for p in release.parties.values()
    )


def test_parse_licence_field_ignores_nav_phrase() -> None:
    html = (_FIXTURES / "ocp_page_nav_only_pddl.html").read_text(encoding="utf-8")
    field = parse_licence_field(html)
    assert field is None or not field.strip()


def test_parse_licence_field_real_edo_page() -> None:
    html = (_FIXTURES / "ocp_page_edo_real.html").read_text(encoding="utf-8")
    field = parse_licence_field(html)
    assert field is not None
    assert "Public Domain Dedication" in field
    record = parse_licence_record(
        f"**Licence phrase as read**: {_LICENCE_PHRASE}\n"
        "**Publication URL**: https://data.open-contracting.org/en/publication/102\n"
        "**Date read**: 2026-10-10\n"
        "**Signed by**: human:test\n"
    )
    assert record is not None
    assert licence_matches_record(field, record)


def test_parse_licence_field_publisher_prefix() -> None:
    """Live OCP HTML (2026-12) uses <dt>Publisher's license:</dt>."""
    pddl = "Open Data Commons Public Domain Dedication and Licence (PDDL)"
    html = f"""
    <dl>
      <dt>Publisher's license:</dt>
      <dd><a href="https://opendatacommons.org/licenses/pddl/">{pddl}</a></dd>
    </dl>
    """
    field = parse_licence_field(html)
    assert field is not None
    assert "Public Domain Dedication" in field
    # Bare License: still works for older fixtures / pages.
    bare = parse_licence_field(f"<dt>License:</dt><dd>{pddl}</dd>")
    assert bare is not None
    assert "Public Domain Dedication" in bare


def test_licence_matches_short_form() -> None:
    record = parse_licence_record(
        f"**Licence phrase as read**: {_LICENCE_PHRASE}\n"
        "**Publication URL**: https://example.test\n"
        "**Date read**: 2026-10-10\n"
        "**Signed by**: human:test\n"
    )
    assert record is not None
    assert licence_matches_record("public domain dedication (pddl)", record)


def test_licence_ingest_override_matches_non_pddl_phrase() -> None:
    record = parse_licence_record(
        "**Licence phrase as read**: http://oyostate.gov.ng\n"
        "**Publication URL**: https://example.test\n"
        "**Date read**: 2026-12-11\n"
        "**Signed by**: human:founder-2026-12-11\n"
        "**Ingest override**: founder-directed-2026-12-11\n"
    )
    assert record is not None
    assert record.ingest_override is True
    assert licence_matches_record("http://oyostate.gov.ng", record)
    assert not licence_matches_record("http", record)
    assert not licence_matches_record("http://oyostate.gov.ng (all rights reserved)", record)
    assert not licence_matches_record("Open Data Commons Public Domain Dedication", record)
    plateau = parse_licence_record(
        "**Licence phrase as read**: The publisher has not declared a license\n"
        "**Publication URL**: https://example.test\n"
        "**Date read**: 2026-12-12\n"
        "**Signed by**: human:founder-2026-12-11\n"
        "**Ingest override**: founder-directed-2026-12-11\n"
    )
    assert plateau is not None
    live_plateau = (
        "The publisher has not declared a license. Without one, you cannot assume "
        "permission to reuse this dataset . What the law allows by default varies "
        "by jurisdiction . Check the publication policy for terms of use, or contact "
        "the publisher to ask what reuse is permitted."
    )
    assert licence_matches_record(live_plateau, plateau)
    assert licence_matches_record("The publisher has not declared a license", plateau)
    assert not licence_matches_record(
        "The publisher has not declared a license. Creative Commons Attribution 4.0",
        plateau,
    )
    assert not licence_matches_record(
        "The publisher has not declared a license. All rights reserved.",
        plateau,
    )
    assert not licence_matches_record(
        "The publisher has not declared a license. See https://creativecommons.org/licenses/by/4.0/",
        plateau,
    )
    assert not licence_matches_record(
        "The publisher has not declared a license. This dataset is proprietary.",
        plateau,
    )
    yes_only = parse_licence_record(
        "**Licence phrase as read**: http://oyostate.gov.ng\n"
        "**Publication URL**: https://example.test\n"
        "**Date read**: 2026-12-11\n"
        "**Signed by**: human:founder-2026-12-11\n"
        "**Ingest override**: yes\n"
    )
    assert yes_only is not None
    assert yes_only.ingest_override is False


def test_parse_last_retrieved_from_dt_dd() -> None:
    """Real OCP pages put the date in <dd>, not inline after the label."""
    html = (_FIXTURES / "ocp_page_edo_real.html").read_text(encoding="utf-8")
    assert parse_last_retrieved(html) == date(2022, 6, 3)


def test_parse_last_retrieved_dt_dd_without_inline() -> None:
    html = """
    <dl>
      <dt>Last retrieved:</dt>
      <dd>
        Apr 26, 2023
      </dd>
    </dl>
    """
    assert parse_last_retrieved(html) == date(2023, 4, 26)


def test_parse_last_retrieved_inline_fallback() -> None:
    html = "<p>Last retrieved: Sep 9, 2024</p>"
    assert parse_last_retrieved(html) == date(2024, 9, 9)


def test_parse_last_retrieved_full_month_name() -> None:
    html = "<p>Last retrieved: June 3, 2022</p>"
    assert parse_last_retrieved(html) == date(2022, 6, 3)


def test_parse_last_retrieved_empty_dd_returns_none() -> None:
    html = "<dl><dt>Last retrieved:</dt><dd>-</dd></dl>"
    assert parse_last_retrieved(html) is None


def test_parse_last_retrieved_impossible_date_returns_none() -> None:
    html = "<dl><dt>Last retrieved:</dt><dd>Feb 31, 2022</dd></dl>"
    assert parse_last_retrieved(html) is None


def test_parse_last_retrieved_dt_with_trailing_markup() -> None:
    html = """
    <dl>
      <dt>Last retrieved: <a href="#">?</a></dt>
      <dd>Apr 26, 2023</dd>
    </dl>
    """
    assert parse_last_retrieved(html) == date(2023, 4, 26)


def test_load_flat_idempotent(db_connection, monkeypatch, tmp_path) -> None:
    _fake_store(monkeypatch)
    pub = OcpPublication("abia", "Abia", "107", "AB")
    source = _seed_source(db_connection, pub)
    body = (_FIXTURES / "ocp_flat.jsonl.gz").read_bytes()
    hooks = LoadHooks(events=[])
    first = load_publication_body(
        db_connection,
        source,
        pub,
        body,
        retrieved_on=date(2023, 4, 26),
        minio_client=MagicMock(),
        bucket="test",
        hooks=hooks,
    )
    assert first.skip_reason == ""
    assert first.releases == 1
    assert first.awards_written == 1
    tenders = db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one()
    awards = db_connection.execute(text("SELECT count(*) FROM awards")).scalar_one()
    contracts = db_connection.execute(text("SELECT count(*) FROM contracts")).scalar_one()
    second = load_publication_body(
        db_connection,
        source,
        pub,
        body,
        retrieved_on=date(2023, 4, 26),
        minio_client=MagicMock(),
        bucket="test",
        hooks=LoadHooks(),
    )
    assert second.awards_written == 1
    assert db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one() == tenders
    assert db_connection.execute(text("SELECT count(*) FROM awards")).scalar_one() == awards
    assert db_connection.execute(text("SELECT count(*) FROM contracts")).scalar_one() == contracts


def test_load_edo_contract_and_meta(db_connection, monkeypatch) -> None:
    _fake_store(monkeypatch)
    pub = OcpPublication("edo", "Edo", "102", "ED")
    source = _seed_source(db_connection, pub)
    body = (_FIXTURES / "ocp_edo.jsonl.gz").read_bytes()
    summary = load_publication_body(
        db_connection,
        source,
        pub,
        body,
        retrieved_on=date(2022, 6, 3),
        minio_client=MagicMock(),
        bucket="test",
        hooks=LoadHooks(),
    )
    assert summary.awards_written == 1
    assert summary.awards_positive_amount == 1
    row = db_connection.execute(
        text(
            """
            SELECT t.state_code, t.value_amount, t.meta, a.value_amount AS award_amount,
                   p.canonical_name
            FROM tenders t
            JOIN awards a ON a.tender_id = t.id
            JOIN parties p ON p.id = a.supplier_id
            WHERE t.ocid = 'ocds-fmoaoq-edsg-dca8-00002'
            """
        )
    ).one()
    assert row.state_code == "ED"
    assert row.award_amount == 18383599000
    assert row.canonical_name == "SOLWIN ENGINEERING COMPANY LIMITED"
    assert row.meta["ocp_publication_id"] == "102"
    assert row.meta["ocp_retrieved_on"] == "2022-06-03"
    assert row.meta["source_kind"] == "ocp_registry"
    assert "Open Contracting Partnership" in row.meta["attribution"]
    contract = db_connection.execute(
        text(
            """
            SELECT c.meta->>'ocds_contract_id' AS cid,
                   c.meta->>'ocds_contract_id_raw' AS raw,
                   a.meta->>'ocds_award_id' AS award_id
            FROM contracts c
            JOIN awards a ON a.id = c.award_id
            """
        )
    ).one()
    assert contract.cid == "ocds-fmoaoq-edsg-dca8-00002:ocds-fmoaoq-edsg-dca8-00002-contract"
    assert contract.raw == "ocds-fmoaoq-edsg-dca8-00002-contract"
    assert contract.award_id == "ocds-fmoaoq-edsg-dca8-00002-award"
    second = load_publication_body(
        db_connection,
        source,
        pub,
        body,
        retrieved_on=date(2022, 6, 3),
        minio_client=MagicMock(),
        bucket="test",
        hooks=LoadHooks(),
    )
    assert db_connection.execute(text("SELECT count(*) FROM awards")).scalar_one() == 1
    assert db_connection.execute(text("SELECT count(*) FROM contracts")).scalar_one() == 1
    assert second.awards_written == 1


def test_zero_amount_counted(db_connection, monkeypatch) -> None:
    _fake_store(monkeypatch)
    pub = OcpPublication("abia", "Abia", "107", "AB")
    source = _seed_source(db_connection, pub)
    summary = load_publication_body(
        db_connection,
        source,
        pub,
        (_FIXTURES / "ocp_zero.jsonl.gz").read_bytes(),
        retrieved_on=date(2023, 4, 26),
        minio_client=MagicMock(),
        bucket="test",
        hooks=LoadHooks(),
    )
    assert summary.awards_written == 1
    assert summary.awards_positive_amount == 0
    amount = db_connection.execute(text("SELECT value_amount FROM awards")).scalar_one()
    assert amount == 0


def test_missing_award_id_fallback(db_connection, monkeypatch) -> None:
    _fake_store(monkeypatch)
    pub = OcpPublication("abia", "Abia", "107", "AB")
    source = _seed_source(db_connection, pub)
    body = (_FIXTURES / "ocp_missing_award_id.jsonl.gz").read_bytes()
    load_publication_body(
        db_connection,
        source,
        pub,
        body,
        retrieved_on=date(2023, 4, 26),
        minio_client=MagicMock(),
        bucket="test",
        hooks=LoadHooks(),
    )
    meta = db_connection.execute(text("SELECT meta FROM awards")).scalar_one()
    assert meta["ocds_award_id"] == "ocds-test-noid-00001:award:0"
    load_publication_body(
        db_connection,
        source,
        pub,
        body,
        retrieved_on=date(2023, 4, 26),
        minio_client=MagicMock(),
        bucket="test",
        hooks=LoadHooks(),
    )
    assert db_connection.execute(text("SELECT count(*) FROM awards")).scalar_one() == 1


def test_tender_only(db_connection, monkeypatch) -> None:
    _fake_store(monkeypatch)
    pub = OcpPublication("abia", "Abia", "107", "AB")
    source = _seed_source(db_connection, pub)
    summary = load_publication_body(
        db_connection,
        source,
        pub,
        (_FIXTURES / "ocp_tender_only.jsonl.gz").read_bytes(),
        retrieved_on=date(2024, 4, 7),
        minio_client=MagicMock(),
        bucket="test",
        hooks=LoadHooks(),
    )
    assert summary.releases == 1
    assert summary.awards_written == 0
    assert db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one() == 1


def test_archive_before_parse(db_connection, monkeypatch) -> None:
    _fake_store(monkeypatch)
    pub = OcpPublication("abia", "Abia", "107", "AB")
    source = _seed_source(db_connection, pub)
    hooks = LoadHooks()
    load_publication_body(
        db_connection,
        source,
        pub,
        (_FIXTURES / "ocp_flat.jsonl.gz").read_bytes(),
        retrieved_on=date(2023, 4, 26),
        minio_client=MagicMock(),
        bucket="test",
        hooks=hooks,
    )
    assert hooks.events.index("archive_done") < hooks.events.index("parse_start")


def test_null_amount_preserves_stored(db_connection, monkeypatch) -> None:
    _fake_store(monkeypatch)
    pub = OcpPublication("edo", "Edo", "102", "ED")
    source = _seed_source(db_connection, pub)
    load_publication_body(
        db_connection,
        source,
        pub,
        (_FIXTURES / "ocp_edo.jsonl.gz").read_bytes(),
        retrieved_on=date(2022, 6, 3),
        minio_client=MagicMock(),
        bucket="test",
        hooks=LoadHooks(),
    )
    # second load with null tender value via prepared release path: update meta omit retrieved
    parties = {
        "a": NormalizedParty(
            party_type="agency",
            canonical_name="Directorate of Central Administration",
        ),
    }
    release = NormalizedRelease(
        ocid="ocds-fmoaoq-edsg-dca8-00002",
        parties=parties,
        tender=NormalizedTender(
            ocid="ocds-fmoaoq-edsg-dca8-00002",
            agency_ref="a",
            title="CONNECTION OF EDSG LOCATIONS",
            method="direct",
            value_amount=None,
            currency="NGN",
            state_code="ED",
            meta={"source_kind": "ocp_registry"},
        ),
        awards=[],
        contracts=[],
    )
    load_normalized_release(db_connection, release, identity="ocp")
    row = db_connection.execute(
        text("SELECT value_amount, meta FROM tenders WHERE ocid = 'ocds-fmoaoq-edsg-dca8-00002'")
    ).one()
    assert row.value_amount == 18383599000
    assert row.meta["ocp_retrieved_on"] == "2022-06-03"


def test_live_portal_beats_archive(db_connection, monkeypatch) -> None:
    _fake_store(monkeypatch)
    pub = OcpPublication("edo", "Edo", "102", "ED")
    source = _seed_source(db_connection, pub)
    load_publication_body(
        db_connection,
        source,
        pub,
        (_FIXTURES / "ocp_edo.jsonl.gz").read_bytes(),
        retrieved_on=date(2022, 6, 3),
        minio_client=MagicMock(),
        bucket="test",
        hooks=LoadHooks(),
    )
    parties = {
        "a": NormalizedParty(
            party_type="agency",
            canonical_name="Directorate of Central Administration",
        ),
    }
    live = NormalizedRelease(
        ocid="ocds-fmoaoq-edsg-dca8-00002",
        parties=parties,
        tender=NormalizedTender(
            ocid="ocds-fmoaoq-edsg-dca8-00002",
            agency_ref="a",
            title="Live fresher title",
            method="direct",
            value_amount=9990000,
            currency="NGN",
            state_code="ED",
            meta={"source_kind": "live_portal"},
        ),
        awards=[],
        contracts=[],
    )
    load_normalized_release(db_connection, live, identity="ocp")
    # archive reload must not overwrite
    load_publication_body(
        db_connection,
        source,
        pub,
        (_FIXTURES / "ocp_edo.jsonl.gz").read_bytes(),
        retrieved_on=date(2022, 6, 3),
        minio_client=MagicMock(),
        bucket="test",
        hooks=LoadHooks(),
    )
    row = db_connection.execute(
        text("SELECT title, value_amount, meta FROM tenders WHERE ocid = :ocid"),
        {"ocid": "ocds-fmoaoq-edsg-dca8-00002"},
    ).one()
    assert row.title == "Live fresher title"
    assert row.value_amount == 9990000
    assert row.meta["source_kind"] == "live_portal"
    assert row.meta["ocp_retrieved_on"] == "2022-06-03"


def test_award_dedupe_ignores_supplier_string(db_connection, monkeypatch) -> None:
    _fake_store(monkeypatch)
    pub = OcpPublication("abia", "Abia", "107", "AB")
    source = _seed_source(db_connection, pub)
    load_publication_body(
        db_connection,
        source,
        pub,
        (_FIXTURES / "ocp_flat.jsonl.gz").read_bytes(),
        retrieved_on=date(2023, 4, 26),
        minio_client=MagicMock(),
        bucket="test",
        hooks=LoadHooks(),
    )
    parties = {
        "a": NormalizedParty(party_type="agency", canonical_name="Test Agency"),
        "s": NormalizedParty(party_type="company", canonical_name="Flat Supplier Limited"),
    }
    release = NormalizedRelease(
        ocid="ocds-test-flat-00001",
        parties=parties,
        tender=NormalizedTender(
            ocid="ocds-test-flat-00001",
            agency_ref="a",
            title="Flat road works",
            method="open",
            value_amount=100000,
            currency="NGN",
            meta={"source_kind": "ocp_registry"},
        ),
        awards=[
            NormalizedAward(
                ocds_award_id="ocds-test-flat-00001-award",
                supplier_ref="s",
                value_amount=100000,
                currency="NGN",
                meta={"source_kind": "ocp_registry"},
            )
        ],
    )
    load_normalized_release(db_connection, release, identity="ocp")
    assert db_connection.execute(text("SELECT count(*) FROM awards")).scalar_one() == 1


def _http_factory(pages: dict[str, tuple[int, str | bytes]]):
    def http_get(url: str, timeout: float = 30.0):
        status, body = pages[url]
        if isinstance(body, str):
            return httpx.Response(status, text=body, request=httpx.Request("GET", url))
        return httpx.Response(status, content=body, request=httpx.Request("GET", url))

    return http_get


def test_gate_no_licence_record(db_connection, monkeypatch, tmp_path) -> None:
    _fake_store(monkeypatch)
    pub = OcpPublication("abia", "Abia", "107", "AB")
    _seed_source(db_connection, pub)
    called: list[str] = []

    def http_get(url: str, timeout: float = 30.0):
        called.append(url)
        raise AssertionError("should not download")

    summaries = load_all_publications(
        db_connection,
        minio_client=MagicMock(),
        bucket="test",
        licences_dir=tmp_path,
        hooks=LoadHooks(http_get=http_get, sleep=lambda _: None),
        publications=(pub,),
    )
    assert summaries[0].skip_reason == "no_licence_record"
    assert called == []


def test_gate_nav_only_pddl_does_not_download(db_connection, monkeypatch, tmp_path) -> None:
    _fake_store(monkeypatch)
    pub = OcpPublication("abia", "Abia", "107", "AB")
    _seed_source(db_connection, pub)
    _write_licence(tmp_path, "abia", "107")
    page = publication_page_url("107")
    nav = (_FIXTURES / "ocp_page_nav_only_pddl.html").read_text(encoding="utf-8")
    called: list[str] = []

    def http_get(url: str, timeout: float = 30.0):
        called.append(url)
        if url == page:
            return httpx.Response(200, text=nav, request=httpx.Request("GET", url))
        raise AssertionError(f"unexpected download {url}")

    summaries = load_all_publications(
        db_connection,
        minio_client=MagicMock(),
        bucket="test",
        licences_dir=tmp_path,
        hooks=LoadHooks(http_get=http_get, sleep=lambda _: None),
        publications=(pub,),
    )
    assert summaries[0].skip_reason == "no_open_licence"
    assert called == [page]


def test_gate_empty_licence_and_other(db_connection, monkeypatch, tmp_path) -> None:
    _fake_store(monkeypatch)
    pub = OcpPublication("abia", "Abia", "107", "AB")
    _seed_source(db_connection, pub)
    _write_licence(tmp_path, "abia", "107")
    page = publication_page_url("107")
    download = publication_download_url("107")

    empty = (_FIXTURES / "ocp_page_empty_licence.html").read_text(encoding="utf-8")
    summaries = load_all_publications(
        db_connection,
        minio_client=MagicMock(),
        bucket="test",
        licences_dir=tmp_path,
        hooks=LoadHooks(
            http_get=_http_factory({page: (200, empty)}),
            sleep=lambda _: None,
        ),
        publications=(pub,),
    )
    assert summaries[0].skip_reason == "no_open_licence"

    other = (_FIXTURES / "ocp_page_other_licence.html").read_text(encoding="utf-8")
    summaries = load_all_publications(
        db_connection,
        minio_client=MagicMock(),
        bucket="test",
        licences_dir=tmp_path,
        hooks=LoadHooks(
            http_get=_http_factory({page: (200, other), download: (200, b"nope")}),
            sleep=lambda _: None,
        ),
        publications=(pub,),
    )
    assert summaries[0].skip_reason == "licence_mismatch"


def test_gate_signed_non_pddl_blocked(db_connection, monkeypatch, tmp_path) -> None:
    _fake_store(monkeypatch)
    pub = OcpPublication("abia", "Abia", "107", "AB")
    _seed_source(db_connection, pub)
    non_pddl_record = tmp_path / "ocp-state-abia.md"
    non_pddl_record.write_text(
        """# Licence record — abia

- **Publication URL**: https://data.open-contracting.org/en/publication/107
- **Download URL**: https://data.open-contracting.org/en/publication/107/download?name=full.jsonl.gz
- **Licence phrase as read**: Creative Commons Attribution 4.0 International
- **Date read**: 2026-10-10
- **Signed by**: human:founder-2026-10-10
""",
        encoding="utf-8",
    )
    called: list[str] = []

    def http_get(url: str, timeout: float = 30.0):
        called.append(url)
        raise AssertionError("should not download when signed record is not PDDL")

    summaries = load_all_publications(
        db_connection,
        minio_client=MagicMock(),
        bucket="test",
        licences_dir=tmp_path,
        hooks=LoadHooks(http_get=http_get, sleep=lambda _: None),
        publications=(pub,),
    )
    assert summaries[0].skip_reason == "licence_not_pddl"
    assert called == []


def test_fetch_failed_retry_and_auth_stop(db_connection, monkeypatch, tmp_path) -> None:
    _fake_store(monkeypatch)
    pubs = (
        OcpPublication("abia", "Abia", "107", "AB"),
        OcpPublication("edo", "Edo", "102", "ED"),
        OcpPublication("enugu", "Enugu", "104", "EN"),
    )
    for pub in pubs:
        _seed_source(db_connection, pub)
        _write_licence(tmp_path, pub.slug, pub.publication_id)
    pddl = (_FIXTURES / "ocp_page_pddl.html").read_text(encoding="utf-8")
    attempts: dict[str, int] = {}
    pacing = LoaderPacing(max_retries=2)

    def http_get(url: str, timeout: float = 30.0):
        attempts[url] = attempts.get(url, 0) + 1
        if "download" in url and "107" in url:
            return httpx.Response(500, request=httpx.Request("GET", url))
        if url.rstrip("/").endswith("/102") and "download" not in url:
            return httpx.Response(403, request=httpx.Request("GET", url))
        return httpx.Response(200, text=pddl, request=httpx.Request("GET", url))

    # Pin retries so this test stays stable if product LOADER_MAX_RETRIES changes.
    pacing = LoaderPacing(max_retries=2, concurrency=1, jitter_ratio=0.0)
    summaries = load_all_publications(
        db_connection,
        minio_client=MagicMock(),
        bucket="test",
        licences_dir=tmp_path,
        hooks=LoadHooks(http_get=http_get, sleep=lambda _: None, pacing=pacing),
        publications=pubs,
    )
    assert summaries[0].skip_reason == "fetch_failed"
    assert attempts[publication_download_url("107")] == pacing.max_retries
    assert len(summaries) == 2
    assert summaries[1].skip_reason == "fetch_failed"
    assert summaries[1].auth_stop is True
    # Third publication must never be requested after auth stop.
    assert publication_page_url("104") not in attempts


def test_compressed_cap(db_connection, monkeypatch, tmp_path) -> None:
    _fake_store(monkeypatch)
    pub = OcpPublication("abia", "Abia", "107", "AB")
    _seed_source(db_connection, pub)
    _write_licence(tmp_path, "abia", "107")
    pddl = (_FIXTURES / "ocp_page_pddl.html").read_text(encoding="utf-8")
    page = publication_page_url("107")
    download = publication_download_url("107")
    huge = b"x" * (50 * 1024 * 1024 + 1)
    summaries = load_all_publications(
        db_connection,
        minio_client=MagicMock(),
        bucket="test",
        licences_dir=tmp_path,
        hooks=LoadHooks(
            http_get=_http_factory({page: (200, pddl), download: (200, huge)}),
            sleep=lambda _: None,
        ),
        publications=(pub,),
    )
    assert summaries[0].skip_reason == "fetch_failed"


def test_decompressed_cap(db_connection, monkeypatch, tmp_path) -> None:
    _fake_store(monkeypatch)
    monkeypatch.setattr("naijaledger.finance.ocp_load.MAX_DECOMPRESSED_BYTES", 50)
    pub = OcpPublication("abia", "Abia", "107", "AB")
    source = _seed_source(db_connection, pub)
    summary = load_publication_body(
        db_connection,
        source,
        pub,
        (_FIXTURES / "ocp_flat.jsonl.gz").read_bytes(),
        retrieved_on=date(2023, 4, 26),
        minio_client=MagicMock(),
        bucket="test",
        hooks=LoadHooks(),
    )
    assert summary.skip_reason == "fetch_failed"


def test_single_line_too_large(db_connection, monkeypatch, tmp_path) -> None:
    """Blocker 3: over-long line hits bounded readline and fails without inflating."""
    _fake_store(monkeypatch)
    monkeypatch.setattr("naijaledger.finance.ocp_load.MAX_DECOMPRESSED_BYTES", 100)
    pub = OcpPublication("abia", "Abia", "107", "AB")
    source = _seed_source(db_connection, pub)
    body = gzip.compress(b"A" * 200)
    summary = load_publication_body(
        db_connection,
        source,
        pub,
        body,
        retrieved_on=date(2023, 4, 26),
        minio_client=MagicMock(),
        bucket="test",
        hooks=LoadHooks(),
    )
    assert summary.skip_reason == "fetch_failed"


def test_corrupt_json_marks_extraction_failed(db_connection, monkeypatch) -> None:
    """Blocker 2: corrupt JSON line marks extraction failed."""
    _fake_store(monkeypatch)
    pub = OcpPublication("abia", "Abia", "107", "AB")
    source = _seed_source(db_connection, pub)
    line1 = b'{"ocid":"ocds-test-001","id":"1","tag":["tender"],'
    line2 = b'"tender":{"id":"t1","title":"Valid"}}\n'
    valid_line = line1 + line2
    corrupt_line = b'{"ocid":"bad","broken json\n'
    body = gzip.compress(valid_line + corrupt_line)
    summary = load_publication_body(
        db_connection,
        source,
        pub,
        body,
        retrieved_on=date(2023, 4, 26),
        minio_client=MagicMock(),
        bucket="test",
        hooks=LoadHooks(),
    )
    assert summary.skip_reason == "fetch_failed"
    query = "SELECT ok, status, payload FROM extractions ORDER BY created_at DESC LIMIT 1"
    extraction_row = db_connection.execute(text(query)).one()
    assert extraction_row.ok is False
    assert extraction_row.status == "failed"
    assert "error" in extraction_row.payload


def test_corrupt_line_no_partial_commits(db_engine, monkeypatch, tmp_path) -> None:
    """Blocker 2 extended: corrupt line rolls back all releases, no partial commit."""
    _fake_store(monkeypatch)
    pub = OcpPublication("abia", "Abia", "107", "AB")

    with db_engine.begin() as setup_conn:
        source = _seed_source(setup_conn, pub)
        source_id = source.id

    _write_licence(tmp_path, pub.slug, pub.publication_id)
    pddl = (_FIXTURES / "ocp_page_pddl.html").read_text(encoding="utf-8")
    valid_release = (_FIXTURES / "ocp_flat.jsonl.gz").read_bytes()
    valid_line = gzip.decompress(valid_release).split(b"\n")[0] + b"\n"
    corrupt_line = b'{"ocid":"bad","broken json\n'
    body = gzip.compress(valid_line + corrupt_line)

    def http_get(url: str, timeout: float = 30.0):
        if "download" in url:
            return httpx.Response(200, content=body, request=httpx.Request("GET", url))
        return httpx.Response(200, text=pddl, request=httpx.Request("GET", url))

    with db_engine.begin() as before_conn:
        before_tenders = before_conn.execute(text("SELECT COUNT(*) FROM tenders")).scalar()
        before_awards = before_conn.execute(text("SELECT COUNT(*) FROM awards")).scalar()
        before_contracts = before_conn.execute(text("SELECT COUNT(*) FROM contracts")).scalar()

    summaries = run_load_job(
        db_engine,
        minio_client=MagicMock(),
        bucket="test",
        licences_dir=tmp_path,
        hooks=LoadHooks(http_get=http_get, sleep=lambda _: None),
        publications=(pub,),
    )

    with db_engine.begin() as after_conn:
        after_tenders = after_conn.execute(text("SELECT COUNT(*) FROM tenders")).scalar()
        after_awards = after_conn.execute(text("SELECT COUNT(*) FROM awards")).scalar()
        after_contracts = after_conn.execute(text("SELECT COUNT(*) FROM contracts")).scalar()
        failed_count = after_conn.execute(
            text(
                """
                SELECT COUNT(*) FROM extractions e
                JOIN documents d ON e.document_id = d.id
                WHERE e.status = 'failed' AND d.source_id = :source_id
                """
            ),
            {"source_id": source_id},
        ).scalar()

    assert after_tenders == before_tenders
    assert after_awards == before_awards
    assert after_contracts == before_contracts
    assert failed_count == 1
    assert summaries[0].releases == 0
    assert summaries[0].awards_written == 0
    assert summaries[0].awards_positive_amount == 0
    assert summaries[0].skip_reason == "fetch_failed"


def test_nocopo_reload_no_duplicates(db_connection, monkeypatch) -> None:
    """Regression: NOCOPO-style re-load with two suppliers preserves both."""
    from naijaledger.finance.ocds_load import load_normalized_release
    from naijaledger.finance.ocds_models import (
        NormalizedAward,
        NormalizedContract,
        NormalizedParty,
        NormalizedRelease,
        NormalizedTender,
    )

    _fake_store(monkeypatch)

    # Create parties with simple string refs (OCDS-style identifiers)
    buyer = NormalizedParty(
        party_type="agency",
        party_ref="NG-MDAs:TA",
        canonical_name="Test Agency",
        identifier_scheme="NG-MDAs",
        identifier_id="TA",
    )
    supplier1 = NormalizedParty(
        party_type="company",
        party_ref="supplier:1",
        canonical_name="Supplier 1",
        identifier_scheme=None,
        identifier_id=None,
    )
    supplier2 = NormalizedParty(
        party_type="company",
        party_ref="supplier:2",
        canonical_name="Supplier 2",
        identifier_scheme=None,
        identifier_id=None,
    )

    tender = NormalizedTender(
        ocds_tender_id="t1",
        ocid="ocds-test-nocopo-001",
        title="Test Tender",
        agency_ref="NG-MDAs:TA",
        value_amount=5000,
        currency="NGN",
        method="open",
    )

    award1 = NormalizedAward(
        ocds_award_id="award-1",
        supplier_ref="supplier:1",
        value_amount=1000,
        currency="NGN",
    )
    award2 = NormalizedAward(
        ocds_award_id="award-1",
        supplier_ref="supplier:2",
        value_amount=1000,
        currency="NGN",
    )

    contract1 = NormalizedContract(
        ocds_contract_id="contract-1",
        award_ref="award-1",
        supplier_ref="supplier:1",
        agency_ref="NG-MDAs:TA",
        value_amount=1000,
        currency="NGN",
    )
    contract2 = NormalizedContract(
        ocds_contract_id="contract-1",
        award_ref="award-1",
        supplier_ref="supplier:2",
        agency_ref="NG-MDAs:TA",
        value_amount=1000,
        currency="NGN",
    )

    release = NormalizedRelease(
        ocid="ocds-test-nocopo-001",
        parties={"NG-MDAs:TA": buyer, "supplier:1": supplier1, "supplier:2": supplier2},
        tender=tender,
        awards=[award1, award2],
        contracts=[contract1, contract2],
        skipped=[],
    )

    # First load
    result1 = load_normalized_release(db_connection, release, provenance=None, identity="legacy")

    # Re-load same data
    result2 = load_normalized_release(db_connection, release, provenance=None, identity="legacy")

    # Should update existing rows, not create duplicates
    assert result1.tender_id == result2.tender_id
    assert len(result1.award_ids) == 2
    assert len(result2.award_ids) == 2

    # Verify no duplicates in database
    tender_count = db_connection.execute(
        text("SELECT COUNT(*) FROM tenders WHERE ocid = 'ocds-test-nocopo-001'")
    ).scalar()
    assert tender_count == 1

    # Should have two award rows (one per supplier)
    award_count = db_connection.execute(
        text("SELECT COUNT(*) FROM awards WHERE tender_id = :tid"),
        {"tid": result1.tender_id},
    ).scalar()
    assert award_count == 2

    # Should have two contract rows (one per supplier)
    agency_uuid = result1.party_ids.get("NG-MDAs:TA")
    contract_count = db_connection.execute(
        text("SELECT COUNT(*) FROM contracts WHERE agency_id = :aid"),
        {"aid": agency_uuid},
    ).scalar()
    assert contract_count == 2

    # Verify both suppliers are preserved
    supplier_ids = db_connection.execute(
        text("SELECT DISTINCT supplier_id FROM awards WHERE tender_id = :tid"),
        {"tid": result1.tender_id},
    ).fetchall()
    assert len(supplier_ids) == 2

    # Verify distinct supplier count
    distinct_award_suppliers = db_connection.execute(
        text("SELECT COUNT(DISTINCT supplier_id) FROM awards WHERE tender_id = :tid"),
        {"tid": result1.tender_id},
    ).scalar()
    assert distinct_award_suppliers == 2

    distinct_contract_suppliers = db_connection.execute(
        text("SELECT COUNT(DISTINCT supplier_id) FROM contracts WHERE agency_id = :aid"),
        {"aid": agency_uuid},
    ).scalar()
    assert distinct_contract_suppliers == 2


def test_legacy_idless_award_contract_inserts(db_connection, monkeypatch) -> None:
    """Legacy identity inserts id-less awards and contracts (base behavior)."""
    from naijaledger.finance.ocds_load import load_normalized_release
    from naijaledger.finance.ocds_models import (
        NormalizedAward,
        NormalizedContract,
        NormalizedParty,
        NormalizedRelease,
        NormalizedTender,
    )

    _fake_store(monkeypatch)

    buyer = NormalizedParty(
        party_type="agency",
        party_ref="NG-MDAs:TB",
        canonical_name="Test Agency B",
        identifier_scheme="NG-MDAs",
        identifier_id="TB",
    )
    supplier = NormalizedParty(
        party_type="company",
        party_ref="supplier:3",
        canonical_name="Supplier 3",
        identifier_scheme=None,
        identifier_id=None,
    )

    tender = NormalizedTender(
        ocds_tender_id="t2",
        ocid="ocds-test-legacy-002",
        title="Test Tender 2",
        agency_ref="NG-MDAs:TB",
        value_amount=10000,
        currency="NGN",
        method="open",
    )

    award_idless = NormalizedAward(
        ocds_award_id=None,
        supplier_ref="supplier:3",
        value_amount=2000,
        currency="NGN",
    )

    contract_idless = NormalizedContract(
        ocds_contract_id=None,
        award_ref=None,
        supplier_ref="supplier:3",
        agency_ref="NG-MDAs:TB",
        value_amount=2000,
        currency="NGN",
    )

    release = NormalizedRelease(
        ocid="ocds-test-legacy-002",
        parties={"NG-MDAs:TB": buyer, "supplier:3": supplier},
        tender=tender,
        awards=[award_idless],
        contracts=[contract_idless],
        skipped=[],
    )

    result = load_normalized_release(db_connection, release, provenance=None, identity="legacy")

    # Both id-less award and contract should be inserted under legacy identity
    assert len(result.award_ids) == 1
    assert result.awards_inserted == 1

    tender_id = result.tender_id
    assert tender_id is not None

    award_count = db_connection.execute(
        text("SELECT COUNT(*) FROM awards WHERE tender_id = :tid"),
        {"tid": tender_id},
    ).scalar()
    assert award_count == 1

    agency_uuid = result.party_ids.get("NG-MDAs:TB")
    contract_count = db_connection.execute(
        text("SELECT COUNT(*) FROM contracts WHERE agency_id = :aid"),
        {"aid": agency_uuid},
    ).scalar()
    assert contract_count == 1


def test_legacy_overwrites_with_none_and_replaces_meta(db_connection, monkeypatch) -> None:
    """Legacy identity overwrites with None values and replaces meta outright."""
    from naijaledger.finance.ocds_load import load_normalized_release
    from naijaledger.finance.ocds_models import (
        NormalizedAward,
        NormalizedContract,
        NormalizedParty,
        NormalizedRelease,
        NormalizedTender,
    )

    _fake_store(monkeypatch)

    buyer = NormalizedParty(
        party_type="agency",
        party_ref="NG-MDAs:TC",
        canonical_name="Test Agency C",
        identifier_scheme="NG-MDAs",
        identifier_id="TC",
    )
    supplier = NormalizedParty(
        party_type="company",
        party_ref="supplier:4",
        canonical_name="Supplier 4",
        identifier_scheme=None,
        identifier_id=None,
    )

    tender1 = NormalizedTender(
        ocds_tender_id="t3",
        ocid="ocds-test-legacy-003",
        title="Original Title",
        agency_ref="NG-MDAs:TC",
        value_amount=50000,
        currency="NGN",
        method="open",
        meta={"source_kind": "legacy", "version": 1},
    )

    award1 = NormalizedAward(
        ocds_award_id="award-3",
        supplier_ref="supplier:4",
        value_amount=3000,
        currency="NGN",
        meta={"source_kind": "legacy", "version": 1},
    )

    contract1 = NormalizedContract(
        ocds_contract_id="contract-3",
        award_ref="award-3",
        supplier_ref="supplier:4",
        agency_ref="NG-MDAs:TC",
        value_amount=3000,
        currency="NGN",
        meta={"source_kind": "legacy", "version": 1},
    )

    release1 = NormalizedRelease(
        ocid="ocds-test-legacy-003",
        parties={"NG-MDAs:TC": buyer, "supplier:4": supplier},
        tender=tender1,
        awards=[award1],
        contracts=[contract1],
        skipped=[],
    )

    # First load
    result1 = load_normalized_release(db_connection, release1, provenance=None, identity="legacy")
    tender_id = result1.tender_id
    award_id = result1.award_ids[0]
    agency_uuid = result1.party_ids.get("NG-MDAs:TC")

    # Reload with None value_amount and changed title/meta
    tender2 = NormalizedTender(
        ocds_tender_id="t3",
        ocid="ocds-test-legacy-003",
        title="Changed Title",
        agency_ref="NG-MDAs:TC",
        value_amount=None,
        currency="NGN",
        method="open",
        meta={"source_kind": "legacy", "version": 2},
    )

    award2 = NormalizedAward(
        ocds_award_id="award-3",
        supplier_ref="supplier:4",
        value_amount=None,
        currency="NGN",
        meta={"source_kind": "legacy", "version": 2},
    )

    contract2 = NormalizedContract(
        ocds_contract_id="contract-3",
        award_ref="award-3",
        supplier_ref="supplier:4",
        agency_ref="NG-MDAs:TC",
        value_amount=None,
        currency="NGN",
        meta={"source_kind": "legacy", "version": 2},
    )

    release2 = NormalizedRelease(
        ocid="ocds-test-legacy-003",
        parties={"NG-MDAs:TC": buyer, "supplier:4": supplier},
        tender=tender2,
        awards=[award2],
        contracts=[contract2],
        skipped=[],
    )

    load_normalized_release(db_connection, release2, provenance=None, identity="legacy")

    # Verify tender: null value_amount, changed title, meta replaced
    tender_row = db_connection.execute(
        text("SELECT value_amount, title, meta FROM tenders WHERE id = :tid"),
        {"tid": tender_id},
    ).first()
    assert tender_row.value_amount is None
    assert tender_row.title == "Changed Title"
    assert tender_row.meta == {"source_kind": "legacy", "version": 2}

    # Verify award: null value_amount, meta replaced
    award_row = db_connection.execute(
        text("SELECT value_amount, meta FROM awards WHERE id = :aid"),
        {"aid": award_id},
    ).first()
    assert award_row.value_amount is None
    assert award_row.meta == {"ocds_award_id": "award-3", "source_kind": "legacy", "version": 2}

    # Verify contract: null value_amount, meta replaced
    contract_row = db_connection.execute(
        text("SELECT value_amount, meta FROM contracts WHERE agency_id = :aid"),
        {"aid": agency_uuid},
    ).first()
    assert contract_row.value_amount is None
    assert contract_row.meta == {
        "ocds_contract_id": "contract-3",
        "source_kind": "legacy",
        "version": 2,
    }


def test_short_contract_ids_do_not_collide(db_connection, monkeypatch) -> None:
    _fake_store(monkeypatch)
    pub = OcpPublication("abia", "Abia", "107", "AB")
    source = _seed_source(db_connection, pub)
    summary = load_publication_body(
        db_connection,
        source,
        pub,
        (_FIXTURES / "ocp_contract_collide.jsonl.gz").read_bytes(),
        retrieved_on=date(2023, 4, 26),
        minio_client=MagicMock(),
        bucket="test",
        hooks=LoadHooks(),
    )
    assert summary.skip_reason == ""
    assert summary.releases == 2
    rows = db_connection.execute(
        text(
            """
            SELECT meta->>'ocds_contract_id' AS cid,
                   meta->>'ocds_contract_id_raw' AS raw
            FROM contracts
            ORDER BY cid
            """
        )
    ).all()
    assert len(rows) == 2
    assert {r.cid for r in rows} == {
        "ocds-test-collide-a:1",
        "ocds-test-collide-b:1",
    }
    assert {r.raw for r in rows} == {"1"}


def test_ocp_multi_supplier_award_one_row(db_connection) -> None:
    raw = {
        "ocid": "ocds-test-jv-00001",
        "buyer": {"name": "JV Agency"},
        "tender": {
            "id": "t-jv",
            "title": "Joint venture works",
            "procuringEntity": {"name": "JV Agency"},
            "value": {"amount": 500, "currency": "NGN"},
            "procurementMethod": "open",
        },
        "awards": [
            {
                "id": "jv-award",
                "suppliers": [
                    {"name": "Alpha Construction Ltd"},
                    {"name": "Beta Partners Ltd"},
                ],
                "value": {"amount": 500, "currency": "NGN"},
            }
        ],
        "contracts": [],
    }
    prepared = prepare_release_dict(raw)
    normalized = normalize_ocp_release(prepared)
    assert len(normalized.awards) == 1
    assert (normalized.awards[0].meta or {}).get("additional_supplier_names") == [
        "Beta Partners Ltd"
    ]
    from naijaledger.finance.ocp_registry import stamp_normalized_release

    stamp_normalized_release(
        normalized,
        state_code="AB",
        publication_id="107",
        retrieved_on=date(2023, 4, 26),
    )
    result = load_normalized_release(db_connection, normalized, identity="ocp")
    assert len(result.award_ids) == 1
    assert db_connection.execute(text("SELECT count(*) FROM awards")).scalar_one() == 1
    supplier = db_connection.execute(
        text(
            """
            SELECT p.canonical_name, a.meta
            FROM awards a
            JOIN parties p ON p.id = a.supplier_id
            """
        )
    ).one()
    assert supplier.canonical_name == "Alpha Construction Ltd"
    assert supplier.meta["additional_supplier_names"] == ["Beta Partners Ltd"]


def test_provenance_region_has_ocid(db_connection, monkeypatch) -> None:
    _fake_store(monkeypatch)
    pub = OcpPublication("abia", "Abia", "107", "AB")
    source = _seed_source(db_connection, pub)
    load_publication_body(
        db_connection,
        source,
        pub,
        (_FIXTURES / "ocp_flat.jsonl.gz").read_bytes(),
        retrieved_on=date(2023, 4, 26),
        minio_client=MagicMock(),
        bucket="test",
        hooks=LoadHooks(),
    )
    region = db_connection.execute(
        text("SELECT region FROM provenance_edges WHERE subject_type = 'award' LIMIT 1")
    ).scalar_one()
    assert region["ocid"] == "ocds-test-flat-00001"
    assert region["publication_id"] == "107"


def test_seed_approved_by_and_no_enqueue(db_connection) -> None:
    apply_seed_catalog(db_connection)
    ocp_urls = {e.url for e in SEED_CATALOG if e.name.startswith("OCP Data Registry")}
    rows = db_connection.execute(
        text("SELECT url, name, approved_by, expected_cadence FROM sources WHERE url = ANY(:urls)"),
        {"urls": list(ocp_urls)},
    ).all()
    assert len(rows) == 10
    approved_count = 0
    for row in rows:
        assert row.expected_cadence is None
        if "Oyo" in row.name or "Plateau" in row.name:
            assert row.approved_by == "human:founder-2026-12-11"
        elif "Anambra" in row.name:
            assert row.approved_by == "human:issue-295"
        else:
            assert row.approved_by == "human:issue-203"
        approved_count += 1
    assert approved_count == 10
    july = db_connection.execute(
        text("SELECT approved_by FROM sources WHERE url LIKE '%nocopo%' OR name LIKE 'Ekiti%'")
    ).all()
    assert any(r.approved_by == SEED_APPROVED_BY for r in july)
    summary = enqueue_due_fetch_jobs(db_connection)
    ocp_source_ids = {
        str(r.id)
        for r in db_connection.execute(
            text("SELECT id FROM sources WHERE name LIKE 'OCP Data Registry%'")
        ).all()
    }
    job_subjects = {
        str(r.subject_id)
        for r in db_connection.execute(
            text("SELECT subject_id FROM jobs WHERE kind = 'fetch_source'")
        ).all()
    }
    assert ocp_source_ids.isdisjoint(job_subjects)
    assert summary["inserted"] >= 0


def test_oyo_plateau_approved_with_ingest_override(db_connection, monkeypatch, tmp_path) -> None:
    """Founder override: Oyo/Plateau are approved and load with non-PDDL records."""
    _fake_store(monkeypatch)
    apply_seed_catalog(db_connection)
    oyo_url = "https://data.open-contracting.org/en/publication/106/download?name=full.jsonl.gz"
    plateau_url = "https://data.open-contracting.org/en/publication/125/download?name=full.jsonl.gz"
    rows = db_connection.execute(
        text("SELECT url, status, approved_by FROM sources WHERE url IN (:oyo, :plateau)"),
        {"oyo": oyo_url, "plateau": plateau_url},
    ).all()
    assert len(rows) == 2
    for row in rows:
        assert row.status == "approved"
        assert row.approved_by == "human:founder-2026-12-11"

    for slug, phrase, pub_id in (
        ("oyo", "http://oyostate.gov.ng", "106"),
        ("plateau", "The publisher has not declared a license", "125"),
    ):
        (tmp_path / f"ocp-state-{slug}.md").write_text(
            f"**Licence phrase as read**: {phrase}\n"
            f"**Publication URL**: https://data.open-contracting.org/en/publication/{pub_id}\n"
            "**Date read**: 2026-12-11\n"
            "**Signed by**: human:founder-2026-12-11\n"
            "**Ingest override**: founder-directed-2026-12-11\n",
            encoding="utf-8",
        )

    pages = {
        publication_page_url("106"): (
            200,
            "<dl><dt>Publisher's license:</dt><dd>http://oyostate.gov.ng</dd></dl>"
            "<dl><dt>Last retrieved:</dt><dd>April 7, 2024</dd></dl>",
        ),
        publication_page_url("125"): (
            200,
            "<dl><dt>Publisher's license:</dt>"
            "<dd>The publisher has not declared a license</dd></dl>"
            "<dl><dt>Last retrieved:</dt><dd>November 12, 2025</dd></dl>",
        ),
    }
    hooks = LoadHooks(http_get=_http_factory(pages), sleep=lambda _: None)
    for pub in (
        OcpPublication("oyo", "Oyo", "106", "OY"),
        OcpPublication("plateau", "Plateau", "125", "PL"),
    ):
        record, retrieved, skip = _gate_publication(
            pub,
            licences_dir=tmp_path,
            hooks=hooks,
            client=None,
        )
        assert skip == ""
        assert record is not None
        assert record.ingest_override is True
        assert retrieved is not None


def test_plateau_live_undeclared_licence_html_passes_gate(tmp_path) -> None:
    """Live OCP Plateau <dd> appends reuse-warning copy after the signed sentence."""
    html = (_FIXTURES / "ocp_page_plateau_no_license.html").read_text(encoding="utf-8")
    field = parse_licence_field(html)
    assert field == "The publisher has not declared a license"
    (tmp_path / "ocp-state-plateau.md").write_text(
        "**Licence phrase as read**: The publisher has not declared a license\n"
        "**Publication URL**: https://data.open-contracting.org/en/publication/125\n"
        "**Date read**: 2026-12-12\n"
        "**Signed by**: human:founder-2026-12-11\n"
        "**Ingest override**: founder-directed-2026-12-11\n",
        encoding="utf-8",
    )
    record, retrieved, skip = _gate_publication(
        OcpPublication("plateau", "Plateau", "125", "PL"),
        licences_dir=tmp_path,
        hooks=LoadHooks(
            http_get=_http_factory({publication_page_url("125"): (200, html)}),
            sleep=lambda _: None,
        ),
        client=None,
    )
    assert skip == ""
    assert record is not None
    assert record.ingest_override is True
    assert retrieved == date(2025, 11, 12)


def _plateau_page_with_licence(licence_dd: str) -> str:
    html = (_FIXTURES / "ocp_page_plateau_no_license.html").read_text(encoding="utf-8")
    return re.sub(
        r"(<dt[^>]*>\s*Publisher'?s license:\s*</dt>\s*<dd[^>]*>)(.*?)(</dd>)",
        rf"\1{licence_dd}\3",
        html,
        count=1,
        flags=re.I | re.S,
    )


def test_plateau_undeclared_licence_with_other_licence_skips_gate(tmp_path) -> None:
    """A named licence after the undeclared sentence must not download."""
    (tmp_path / "ocp-state-plateau.md").write_text(
        "**Licence phrase as read**: The publisher has not declared a license\n"
        "**Publication URL**: https://data.open-contracting.org/en/publication/125\n"
        "**Date read**: 2026-12-12\n"
        "**Signed by**: human:founder-2026-12-11\n"
        "**Ingest override**: founder-directed-2026-12-11\n",
        encoding="utf-8",
    )
    for licence_dd in (
        "The publisher has not declared a license. Creative Commons Attribution 4.0",
        "The publisher has not declared a license. All rights reserved.",
    ):
        html = _plateau_page_with_licence(licence_dd)
        field = parse_licence_field(html)
        assert field == licence_dd
        record, retrieved, skip = _gate_publication(
            OcpPublication("plateau", "Plateau", "125", "PL"),
            licences_dir=tmp_path,
            hooks=LoadHooks(
                http_get=_http_factory({publication_page_url("125"): (200, html)}),
                sleep=lambda _: None,
            ),
            client=None,
        )
        assert skip == "licence_mismatch"
        assert record is None
        assert retrieved is None
