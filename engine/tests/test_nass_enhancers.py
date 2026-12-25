"""NASS Senate/House loan and budget enhancers (spec 0053 / #253)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.archive.storage import ArchiveStoreResult, archive_object_key, content_hash
from naijaledger.enhancers.narrative import enqueue_enhancer_for_review
from naijaledger.enhancers.nass import (
    NASS_ALLOWED_HOSTS,
    extract_nass_news_html,
    extract_nass_votes_pdf,
    fetch_nass_enhancer_source,
    ingest_nass_enhancer_captured,
    ingest_nass_enhancer_leaf,
)
from naijaledger.enhancers.service import get_enhancer_document
from naijaledger.enhancers.url_guard import assert_enhancer_url_allowed
from naijaledger.jobs.models import Job
from naijaledger.jobs.worker import run_fetch_source_job
from naijaledger.review.service import decide_review
from naijaledger.seeds.catalog import NASS_SEED_ADDED_BY, SEED_CATALOG, seed_entry_stays_proposed
from naijaledger.seeds.run import apply_seed_catalog
from naijaledger.sources.models import SourceCreate
from naijaledger.sources.service import approve_source, create_source, get_source_by_url_and_format

FIXTURES = Path(__file__).parent / "fixtures"
SENATE_VOTES = FIXTURES / "nass_senate_votes_11040.pdf"
HOUSE_ORDER = FIXTURES / "nass_house_order_paper_11165.pdf"
MISSING_AMOUNT = FIXTURES / "nass_votes_missing_amount.pdf"
NEWS = FIXTURES / "nass_news_1594.html"
LAGOS = ZoneInfo("Africa/Lagos")


@pytest.fixture(autouse=True)
def _public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    def _fake_resolve(hostname: str) -> list[str]:
        host = hostname.lower().rstrip(".")
        if host in {"localhost", "127.0.0.1"}:
            return ["127.0.0.1"]
        return ["93.184.216.34"]

    monkeypatch.setattr(
        "naijaledger.enhancers.url_guard._resolve_host_addresses",
        _fake_resolve,
    )


def _fake_store(
    _client: object,
    _bucket: str,
    data: bytes,
    **_kwargs: object,
) -> ArchiveStoreResult:
    digest = content_hash(data)
    return ArchiveStoreResult(
        archive_key=archive_object_key(digest),
        content_hash=digest,
        byte_count=len(data),
        created=True,
    )


def _approved(db_connection: Connection, *, name: str, url: str):
    source = create_source(
        db_connection,
        SourceCreate(
            name=name,
            jurisdiction="federal",
            category="other",
            url=url,
            fetch_method="http",
            format="pdf",
            added_by=NASS_SEED_ADDED_BY,
        ),
    )
    return approve_source(db_connection, source.id, approved_by="human:test")


def test_seed_nass_sources_are_other_not_budget() -> None:
    nass = [entry for entry in SEED_CATALOG if entry.name.startswith("NASS ")]
    assert len(nass) == 2
    chambers = {entry.name for entry in nass}
    assert any("Senate" in name for name in chambers)
    assert any("House" in name for name in chambers)
    for entry in nass:
        assert entry.category == "other"
        assert entry.url.startswith("https://nass.gov.ng/")
        assert "budgetoffice" not in entry.url
        assert entry.approved_by == "human:founder-2026-12-12"
        assert not seed_entry_stays_proposed(entry)


def test_seed_apply_approves_nass_enhancer_sources(db_connection: Connection) -> None:
    apply_seed_catalog(db_connection)
    for url in (
        "https://nass.gov.ng/documents/download/11040",
        "https://nass.gov.ng/documents/download/11165",
    ):
        source = get_source_by_url_and_format(db_connection, url, "pdf")
        assert source is not None
        assert source.status == "approved"
        assert source.approved_by == "human:founder-2026-12-12"
        assert source.category == "other"


def test_news_extract_uses_heading_and_byline() -> None:
    extracted = extract_nass_news_html(
        NEWS.read_bytes(),
        outbound_url="https://nass.gov.ng/news/item/1594",
    )
    assert extracted["title"] == (
        "Senate approves Buhari’s $5.8bn 2018-2020 external borrowing request"
    )
    assert extracted["lede"] is not None
    assert "â€™" not in extracted["lede"]
    assert "Buhari’s" in extracted["lede"]
    assert extracted["published_at"] == datetime(2021, 12, 16, 12, 0, tzinfo=LAGOS)
    assert extracted["chamber_label"] == "senate"
    assert "amount" not in extracted


def test_senate_votes_pdf_uses_cover_date_not_creation_date() -> None:
    pdf = SENATE_VOTES.read_bytes()
    assert b"CreationDate(D:20220117" in pdf
    extracted = extract_nass_votes_pdf(
        pdf,
        outbound_url="https://nass.gov.ng/documents/download/11040",
    )
    assert extracted["published_at"] == datetime(2021, 12, 15, 12, 0, tzinfo=LAGOS)
    assert extracted["published_at"].date().isoformat() != "2022-01-17"
    assert extracted["chamber_label"] == "senate"
    assert "VOTES AND PROCEEDINGS" in extracted["title"].upper()


def test_house_order_paper_extracts_printed_date() -> None:
    extracted = extract_nass_votes_pdf(
        HOUSE_ORDER.read_bytes(),
        outbound_url="https://nass.gov.ng/documents/download/11165",
    )
    assert extracted["chamber_label"] == "house"
    assert extracted["published_at"] == datetime(2024, 11, 21, 12, 0, tzinfo=LAGOS)


def test_missing_amount_fixture_omits_fabricated_fields() -> None:
    extracted = extract_nass_votes_pdf(
        MISSING_AMOUNT.read_bytes(),
        outbound_url="https://nass.gov.ng/documents/download/11040",
    )
    blob = " ".join(
        part for part in (extracted["title"], extracted["lede"] or "", extracted["excerpt"] or "")
    )
    assert "vote_count" not in extracted
    assert "$" not in blob
    assert "₦" not in blob


def test_nass_ingest_senate_pdf_archives_and_records_pages(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved(
        db_connection,
        name="NASS Senate (Stories enhancer — loans/budgets)",
        url="https://nass.gov.ng/documents/download/11040",
    )
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    before_awards = db_connection.execute(text("SELECT count(*) FROM awards")).scalar_one()
    before_budget = db_connection.execute(text("SELECT count(*) FROM budget_lines")).scalar_one()
    result = ingest_nass_enhancer_captured(
        db_connection,
        source,
        url="https://nass.gov.ng/documents/download/11040",
        body=SENATE_VOTES.read_bytes(),
        headers={"content-type": "application/pdf"},
        status_code=200,
        category="loan",
        chamber="senate",
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert result["ok"] is True
    enhancer = get_enhancer_document(db_connection, result["enhancer_id"])
    assert enhancer.chamber == "senate"
    assert enhancer.category == "loan"
    assert enhancer.outbound_url.endswith("/11040")
    assert enhancer.fetch_record_id == result["fetch_record_id"]
    assert enhancer.document_id is not None
    assert enhancer.published_at == datetime(2021, 12, 15, 12, 0, tzinfo=LAGOS)
    assert enhancer.raw_extract is not None
    for key in ("amount", "vote_count", "loan_total", "budget_total"):
        assert key not in enhancer.raw_extract
    pages = db_connection.execute(
        text(
            """
            SELECT count(*) FROM provenance_edges
            WHERE document_id = :document_id AND page IS NOT NULL
            """
        ),
        {"document_id": enhancer.document_id},
    ).scalar_one()
    assert pages > 0
    after_awards = db_connection.execute(text("SELECT count(*) FROM awards")).scalar_one()
    after_budget = db_connection.execute(text("SELECT count(*) FROM budget_lines")).scalar_one()
    assert after_awards == before_awards
    assert after_budget == before_budget

    pending = enqueue_enhancer_for_review(db_connection, enhancer.id)
    assert pending.decision == "pending"
    assert pending.subject_id == enhancer.id


def test_nass_ingest_house_pdf(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved(
        db_connection,
        name="NASS House (Stories enhancer — loans/budgets)",
        url="https://nass.gov.ng/documents/download/11165",
    )
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    result = ingest_nass_enhancer_captured(
        db_connection,
        source,
        url="https://nass.gov.ng/documents/download/11165",
        body=HOUSE_ORDER.read_bytes(),
        headers={"content-type": "application/pdf"},
        status_code=200,
        category="loan",
        chamber="house",
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert result["ok"] is True
    enhancer = get_enhancer_document(db_connection, result["enhancer_id"])
    assert enhancer.chamber == "house"
    assert enhancer.category == "loan"
    assert enhancer.outbound_url.endswith("/11165")
    assert enhancer.fetch_record_id == result["fetch_record_id"]
    assert enhancer.document_id is not None
    assert enhancer.published_at == datetime(2024, 11, 21, 12, 0, tzinfo=LAGOS)
    pages = db_connection.execute(
        text(
            """
            SELECT count(*) FROM provenance_edges
            WHERE document_id = :document_id AND page IS NOT NULL
            """
        ),
        {"document_id": enhancer.document_id},
    ).scalar_one()
    assert pages > 0
    pending = enqueue_enhancer_for_review(db_connection, enhancer.id)
    assert pending.decision == "pending"
    assert pending.subject_id == enhancer.id


def test_nass_ssrf_rejects_localhost_before_archive(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved(
        db_connection,
        name="NASS Senate (Stories enhancer — loans/budgets)",
        url="https://nass.gov.ng/documents/download/11040",
    )
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    result = ingest_nass_enhancer_captured(
        db_connection,
        source,
        url="http://127.0.0.1/secret.pdf",
        body=b"%PDF-1.4",
        headers={"content-type": "application/pdf"},
        status_code=200,
        category="loan",
        chamber="senate",
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert result["ok"] is False
    assert result["fetch_record_id"] is None
    with pytest.raises(ValueError):
        assert_enhancer_url_allowed("file:///etc/passwd", allowed_hosts=NASS_ALLOWED_HOSTS)
    with pytest.raises(ValueError):
        assert_enhancer_url_allowed(
            "https://evil.example/doc.pdf",
            allowed_hosts=NASS_ALLOWED_HOSTS,
        )


def test_nass_chamber_mismatch_does_not_insert_enhancer(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved(
        db_connection,
        name="NASS Senate (Stories enhancer — loans/budgets)",
        url="https://nass.gov.ng/documents/download/11165",
    )
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    result = ingest_nass_enhancer_captured(
        db_connection,
        source,
        url="https://nass.gov.ng/documents/download/11165",
        body=HOUSE_ORDER.read_bytes(),
        headers={"content-type": "application/pdf"},
        status_code=200,
        category="loan",
        chamber="senate",
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert result["ok"] is False
    assert result["enhancer_id"] is None
    assert result["error"] and "does not match" in result["error"]


def test_nass_leaf_blocks_redirect_before_archive(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved(
        db_connection,
        name="NASS Senate (Stories enhancer — loans/budgets)",
        url="https://nass.gov.ng/documents/download/11040",
    )
    stored = {"called": False}

    def _store(*_args: object, **_kwargs: object) -> ArchiveStoreResult:
        stored["called"] = True
        return _fake_store(*_args, **_kwargs)

    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _store)
    requested: list[str] = []

    def _get(url: str, *, follow_redirects: bool = False) -> httpx.Response:
        assert follow_redirects is False
        requested.append(url)
        if url == "https://nass.gov.ng/documents/download/11040":
            return httpx.Response(
                302,
                headers={"location": "http://127.0.0.1/secret.pdf"},
                request=httpx.Request("GET", url),
            )
        raise AssertionError(f"blocked hop must not be fetched: {url}")

    http_client = MagicMock()
    http_client.get.side_effect = _get
    result = ingest_nass_enhancer_leaf(
        db_connection,
        source_id=source.id,
        url="https://nass.gov.ng/documents/download/11040",
        category="loan",
        http_client=http_client,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert result["ok"] is False
    assert result["enhancer_id"] is None
    assert requested == ["https://nass.gov.ng/documents/download/11040"]
    assert stored["called"] is False
    assert result["error"] and "blocked" in result["error"]


def test_nass_due_fetch_enqueues_review(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved(
        db_connection,
        name="NASS Senate (Stories enhancer — loans/budgets)",
        url="https://nass.gov.ng/documents/download/11040",
    )
    source = source.model_copy(update={"added_by": NASS_SEED_ADDED_BY})
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    before_awards = db_connection.execute(text("SELECT count(*) FROM awards")).scalar_one()

    def _get(url: str, *, follow_redirects: bool = False) -> httpx.Response:
        assert follow_redirects is False
        return httpx.Response(
            200,
            content=SENATE_VOTES.read_bytes(),
            headers={"content-type": "application/pdf"},
            request=httpx.Request("GET", url),
        )

    http_client = MagicMock()
    http_client.get.side_effect = _get
    result = fetch_nass_enhancer_source(
        db_connection,
        source,
        http_client=http_client,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert result["ok"] is True
    assert result["document_id"] is not None
    pending = db_connection.execute(
        text(
            """
            SELECT decision FROM review_decisions
            WHERE subject_type = 'story' AND decision = 'pending'
            """
        )
    ).all()
    assert pending
    after_awards = db_connection.execute(text("SELECT count(*) FROM awards")).scalar_one()
    assert after_awards == before_awards


def test_nass_refetch_same_bytes_keeps_one_pending_story(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved(
        db_connection,
        name="NASS Senate (Stories enhancer — loans/budgets)",
        url="https://nass.gov.ng/documents/download/11040",
    )
    source = source.model_copy(update={"added_by": NASS_SEED_ADDED_BY})
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)

    def _get(url: str, *, follow_redirects: bool = False) -> httpx.Response:
        assert follow_redirects is False
        return httpx.Response(
            200,
            content=SENATE_VOTES.read_bytes(),
            headers={"content-type": "application/pdf"},
            request=httpx.Request("GET", url),
        )

    http_client = MagicMock()
    http_client.get.side_effect = _get
    first = fetch_nass_enhancer_source(
        db_connection,
        source,
        http_client=http_client,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    second = fetch_nass_enhancer_source(
        db_connection,
        source,
        http_client=http_client,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert first["ok"] is True
    assert second["ok"] is True
    assert first["fetch_record_id"] != second["fetch_record_id"]
    assert first["document_id"] == second["document_id"]
    enhancers = db_connection.execute(
        text("SELECT count(*) FROM enhancer_documents WHERE source_id = :source_id"),
        {"source_id": source.id},
    ).scalar_one()
    pending = db_connection.execute(
        text(
            """
            SELECT count(*) FROM review_decisions
            WHERE subject_type = 'story' AND decision = 'pending'
            """
        )
    ).scalar_one()
    extractions = db_connection.execute(
        text("SELECT count(*) FROM extractions WHERE document_id = :document_id"),
        {"document_id": first["document_id"]},
    ).scalar_one()
    assert enhancers == 1
    assert pending == 1
    assert extractions == 1


def test_nass_refetch_does_not_reopen_decided_review(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved(
        db_connection,
        name="NASS Senate (Stories enhancer — loans/budgets)",
        url="https://nass.gov.ng/documents/download/11040",
    )
    source = source.model_copy(update={"added_by": NASS_SEED_ADDED_BY})
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)

    def _get(url: str, *, follow_redirects: bool = False) -> httpx.Response:
        assert follow_redirects is False
        return httpx.Response(
            200,
            content=SENATE_VOTES.read_bytes(),
            headers={"content-type": "application/pdf"},
            request=httpx.Request("GET", url),
        )

    http_client = MagicMock()
    http_client.get.side_effect = _get
    first = fetch_nass_enhancer_source(
        db_connection,
        source,
        http_client=http_client,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert first["ok"] is True
    pending_id = db_connection.execute(
        text("SELECT id FROM review_decisions WHERE decision = 'pending'"),
    ).scalar_one()
    decide_review(
        db_connection,
        pending_id,
        decision="approve_publish",
        reviewer="human:alice",
    )
    second = fetch_nass_enhancer_source(
        db_connection,
        source,
        http_client=http_client,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert second["ok"] is True
    pending = db_connection.execute(
        text("SELECT COUNT(*) FROM review_decisions WHERE decision = 'pending'"),
    ).scalar_one()
    enhancers = db_connection.execute(
        text("SELECT count(*) FROM enhancer_documents WHERE source_id = :source_id"),
        {"source_id": source.id},
    ).scalar_one()
    assert pending == 0
    assert enhancers == 1
    assert db_connection.execute(text("SELECT COUNT(*) FROM stories")).scalar_one() == 1


def test_nass_refetch_changed_bytes_opens_new_enhancer_and_review(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved(
        db_connection,
        name="NASS Senate (Stories enhancer — loans/budgets)",
        url="https://nass.gov.ng/documents/download/11040",
    )
    source = source.model_copy(update={"added_by": NASS_SEED_ADDED_BY})
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    bodies = [SENATE_VOTES.read_bytes(), MISSING_AMOUNT.read_bytes()]

    def _get(url: str, *, follow_redirects: bool = False) -> httpx.Response:
        assert follow_redirects is False
        return httpx.Response(
            200,
            content=bodies.pop(0),
            headers={"content-type": "application/pdf"},
            request=httpx.Request("GET", url),
        )

    http_client = MagicMock()
    http_client.get.side_effect = _get
    first = fetch_nass_enhancer_source(
        db_connection,
        source,
        http_client=http_client,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    pending_id = db_connection.execute(
        text("SELECT id FROM review_decisions WHERE decision = 'pending'"),
    ).scalar_one()
    decide_review(
        db_connection,
        pending_id,
        decision="approve_publish",
        reviewer="human:alice",
    )
    second = fetch_nass_enhancer_source(
        db_connection,
        source,
        http_client=http_client,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert first["ok"] is True
    assert second["ok"] is True
    assert first["document_id"] != second["document_id"]
    first_extractions = db_connection.execute(
        text("SELECT count(*) FROM extractions WHERE document_id = :document_id"),
        {"document_id": first["document_id"]},
    ).scalar_one()
    second_extractions = db_connection.execute(
        text("SELECT count(*) FROM extractions WHERE document_id = :document_id"),
        {"document_id": second["document_id"]},
    ).scalar_one()
    enhancers = db_connection.execute(
        text("SELECT count(*) FROM enhancer_documents WHERE source_id = :source_id"),
        {"source_id": source.id},
    ).scalar_one()
    pending = db_connection.execute(
        text(
            """
            SELECT count(*) FROM review_decisions
            WHERE subject_type = 'story' AND decision = 'pending'
            """
        )
    ).scalar_one()
    decided = db_connection.execute(
        text(
            """
            SELECT count(*) FROM review_decisions
            WHERE subject_type = 'story' AND decision = 'approve_publish'
            """
        )
    ).scalar_one()
    assert enhancers == 2
    assert pending == 1
    assert decided == 1
    assert first_extractions == 1
    assert second_extractions == 1


def test_nass_refetch_reuses_any_prior_matching_hash(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved(
        db_connection,
        name="NASS Senate (Stories enhancer — loans/budgets)",
        url="https://nass.gov.ng/documents/download/11040",
    )
    source = source.model_copy(update={"added_by": NASS_SEED_ADDED_BY})
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    bodies = [
        SENATE_VOTES.read_bytes(),
        MISSING_AMOUNT.read_bytes(),
        SENATE_VOTES.read_bytes(),
    ]

    def _get(url: str, *, follow_redirects: bool = False) -> httpx.Response:
        assert follow_redirects is False
        return httpx.Response(
            200,
            content=bodies.pop(0),
            headers={"content-type": "application/pdf"},
            request=httpx.Request("GET", url),
        )

    http_client = MagicMock()
    http_client.get.side_effect = _get
    first = fetch_nass_enhancer_source(
        db_connection,
        source,
        http_client=http_client,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    second = fetch_nass_enhancer_source(
        db_connection,
        source,
        http_client=http_client,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    first_enhancer = db_connection.execute(
        text(
            """
            SELECT id FROM enhancer_documents
            WHERE source_id = :source_id AND document_id = :document_id
            """
        ),
        {"source_id": source.id, "document_id": first["document_id"]},
    ).scalar_one()
    second_enhancer = db_connection.execute(
        text(
            """
            SELECT id FROM enhancer_documents
            WHERE source_id = :source_id AND document_id = :document_id
            """
        ),
        {"source_id": source.id, "document_id": second["document_id"]},
    ).scalar_one()
    pending_b = db_connection.execute(
        text(
            """
            SELECT id FROM review_decisions
            WHERE subject_type = 'story'
              AND subject_id = :subject_id
              AND decision = 'pending'
            """
        ),
        {"subject_id": second_enhancer},
    ).scalar_one()
    decide_review(
        db_connection,
        pending_b,
        decision="approve_publish",
        reviewer="human:alice",
    )
    third = ingest_nass_enhancer_captured(
        db_connection,
        source,
        url=source.url,
        body=SENATE_VOTES.read_bytes(),
        headers={"content-type": "application/pdf"},
        status_code=200,
        category="loan",
        chamber="senate",
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert first["ok"] is True
    assert second["ok"] is True
    assert third["ok"] is True
    assert first["document_id"] != second["document_id"]
    assert third["document_id"] == first["document_id"]
    assert first_enhancer != second_enhancer
    assert third["enhancer_id"] == first_enhancer
    first_extractions = db_connection.execute(
        text("SELECT count(*) FROM extractions WHERE document_id = :document_id"),
        {"document_id": first["document_id"]},
    ).scalar_one()
    enhancers = db_connection.execute(
        text("SELECT count(*) FROM enhancer_documents WHERE source_id = :source_id"),
        {"source_id": source.id},
    ).scalar_one()
    pending_subjects = (
        db_connection.execute(
            text(
                """
            SELECT subject_id FROM review_decisions
            WHERE subject_type = 'story' AND decision = 'pending'
            """
            )
        )
        .scalars()
        .all()
    )
    decided = db_connection.execute(
        text(
            """
            SELECT count(*) FROM review_decisions
            WHERE subject_type = 'story' AND decision = 'approve_publish'
            """
        )
    ).scalar_one()
    assert enhancers == 2
    assert pending_subjects == [first_enhancer]
    assert decided == 1
    assert first_extractions == 1


def test_nass_worker_fetch_enqueues_review_without_normalize(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved(
        db_connection,
        name="NASS Senate (Stories enhancer — loans/budgets)",
        url="https://nass.gov.ng/documents/download/11040",
    )
    source = source.model_copy(update={"added_by": NASS_SEED_ADDED_BY})
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    before_awards = db_connection.execute(text("SELECT count(*) FROM awards")).scalar_one()
    before_budget = db_connection.execute(text("SELECT count(*) FROM budget_lines")).scalar_one()

    def _get(url: str, *, follow_redirects: bool = False) -> httpx.Response:
        assert follow_redirects is False
        return httpx.Response(
            200,
            content=SENATE_VOTES.read_bytes(),
            headers={"content-type": "application/pdf"},
            request=httpx.Request("GET", url),
        )

    http_client = MagicMock()
    http_client.get.side_effect = _get
    http_client.__enter__.return_value = http_client
    http_client.__exit__.return_value = False
    monkeypatch.setattr("naijaledger.jobs.worker.create_http_client", lambda: http_client)

    now = datetime.now(UTC)
    job = Job(
        id=uuid4(),
        kind="fetch_source",
        subject_id=source.id,
        status="running",
        idempotency_key=f"fetch_source:{source.id}:test",
        run_after=now,
        attempts=1,
        max_attempts=3,
        locked_at=now,
        locked_by="test",
        last_error=None,
        result=None,
        created_at=now,
        updated_at=now,
    )
    summary = run_fetch_source_job(
        db_connection,
        job,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert summary["ok"] is True
    assert summary["normalize_load_job_id"] is None
    pending = db_connection.execute(
        text(
            """
            SELECT count(*) FROM review_decisions
            WHERE subject_type = 'story' AND decision = 'pending'
            """
        )
    ).scalar_one()
    assert pending == 1
    after_awards = db_connection.execute(text("SELECT count(*) FROM awards")).scalar_one()
    after_budget = db_connection.execute(text("SELECT count(*) FROM budget_lines")).scalar_one()
    assert after_awards == before_awards
    assert after_budget == before_budget
