"""Tests for Anambra DataTables / award_publication populated fetch (#246)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest
from sqlalchemy import text

from naijaledger.archive.types import ArchiveStoreResult
from naijaledger.documents.service import get_document
from naijaledger.fetch.scrapling_fetch import scrapling_fetch_source
from naijaledger.finance.anambra_awarded_fetch import (
    ANAMBRA_AWARD_PUBLICATION_URL,
    ANAMBRA_DATATABLES_API_URL,
    anambra_awarded_fetch_source,
    award_publication_html_to_awarded_contracts_html,
    datatables_payload_to_awarded_contracts_html,
    fetch_anambra_awarded_contracts_html,
)
from naijaledger.finance.html_portal import anambra_html_to_ocds_package
from naijaledger.seeds.catalog import SEED_ADDED_BY
from naijaledger.sources.models import SourceCreate
from naijaledger.sources.service import approve_source, create_source

_FIXTURES = Path(__file__).parent / "fixtures"


def test_award_publication_reshape_feeds_existing_mapper() -> None:
    publication = (_FIXTURES / "anambra_award_publication_snippet.html").read_bytes()
    html, row_count = award_publication_html_to_awarded_contracts_html(publication)
    assert row_count == 2

    package = anambra_html_to_ocds_package(html, max_rows=10)
    assert package["meta"]["release_count"] == 2
    ocids = {release["ocid"] for release in package["releases"]}
    assert "ocds-j74acu-109857-AN/MOL/05-NG" in ocids
    assert "ocds-j74acu-108889-AN/WRK/01-NG" in ocids

    lands = next(r for r in package["releases"] if "MOL" in r["ocid"])
    # Published CONTRACT PRICE from award_publication — not nested bid prices.
    assert lands["tender"]["value"]["amount"] == 134_375_000.0
    assert lands["awards"][0]["date"] == "2026-06-29T00:00:00Z"
    # No budget-year column on publication → fiscal year stays absent.
    assert "nlFiscalYear" not in lands["tender"]


def test_datatables_payload_to_html_feeds_existing_mapper() -> None:
    payload = json.loads((_FIXTURES / "anambra_datatables_awarded.json").read_text())
    html, row_count = datatables_payload_to_awarded_contracts_html(payload)
    assert row_count == 2
    package = anambra_html_to_ocds_package(html)
    assert package["meta"]["release_count"] == 2
    works = next(r for r in package["releases"] if "WRK" in r["ocid"])
    assert works["tender"]["value"]["amount"] == 397_730_557.0


def test_fetch_prefers_datatables_api_when_authorized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = json.loads((_FIXTURES / "anambra_datatables_awarded.json").read_text())

    def fake_try(client: httpx.Client, **_kwargs: object):  # noqa: ARG001
        return payload, 200, None

    monkeypatch.setattr(
        "naijaledger.finance.anambra_awarded_fetch.try_fetch_datatables_payload",
        fake_try,
    )
    result = fetch_anambra_awarded_contracts_html(client=httpx.Client(), max_rows=10)
    assert result["strategy"] == "datatables_api"
    assert result["source_url"] == ANAMBRA_DATATABLES_API_URL
    assert result["row_count"] == 2
    assert json.loads(result["raw_body"] or b"{}")["data"] == payload["data"]
    assert "json" in result["raw_content_type"]
    package = anambra_html_to_ocds_package(result["html"])
    assert package["meta"]["release_count"] == 2


def test_datatables_pages_until_records_total(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []

    def fake_try(
        client: httpx.Client,
        *,
        length: int = 100,
        start: int = 0,
        draw: int = 1,
        establish_session: bool = True,
    ) -> tuple[dict, int, None]:
        del client, length, draw, establish_session
        calls.append(start)
        if start == 0:
            return (
                {
                    "draw": 1,
                    "recordsTotal": 3,
                    "recordsFiltered": 3,
                    "data": [
                        [
                            "1",
                            "ocds-j74acu-1-AN",
                            "MDA",
                            "T1",
                            "1",
                            "2024-01-01",
                            "Awarded",
                            "Co",
                            "2024",
                        ],
                        [
                            "2",
                            "ocds-j74acu-2-AN",
                            "MDA",
                            "T2",
                            "2",
                            "2024-01-02",
                            "Awarded",
                            "Co",
                            "2024",
                        ],
                    ],
                },
                200,
                None,
            )
        return (
            {
                "draw": 2,
                "recordsTotal": 3,
                "recordsFiltered": 3,
                "data": [
                    [
                        "3",
                        "ocds-j74acu-3-AN",
                        "MDA",
                        "T3",
                        "3",
                        "2024-01-03",
                        "Awarded",
                        "Co",
                        "2024",
                    ],
                ],
            },
            200,
            None,
        )

    monkeypatch.setattr(
        "naijaledger.finance.anambra_awarded_fetch.try_fetch_datatables_payload",
        fake_try,
    )
    monkeypatch.setattr(
        "naijaledger.finance.anambra_awarded_fetch._DATATABLES_PAGE_SIZE",
        2,
    )
    result = fetch_anambra_awarded_contracts_html(client=httpx.Client(), max_rows=None)
    assert result["strategy"] == "datatables_api"
    assert result["row_count"] == 3
    assert calls == [0, 2]


def test_datatables_fails_closed_on_short_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    publication = (_FIXTURES / "anambra_award_publication_snippet.html").read_bytes()

    def fake_try(client: httpx.Client, **_kwargs: object):  # noqa: ARG001
        return (
            {
                "draw": 1,
                "recordsTotal": 50,
                "recordsFiltered": 50,
                "data": [
                    [
                        "1",
                        "ocds-j74acu-only-AN",
                        "MDA",
                        "T",
                        "1",
                        "2024-01-01",
                        "Awarded",
                        "Co",
                        "2024",
                    ]
                ],
            },
            200,
            None,
        )

    class _FakeResponse:
        status_code = 200
        content = publication
        headers = {"content-type": "text/html; charset=UTF-8"}

        def raise_for_status(self) -> None:
            return None

    class _FakeClient:
        def get(self, url: str, **kwargs: object) -> _FakeResponse:  # noqa: ARG002
            return _FakeResponse()

        def close(self) -> None:
            return None

    monkeypatch.setattr(
        "naijaledger.finance.anambra_awarded_fetch.try_fetch_datatables_payload",
        fake_try,
    )
    monkeypatch.setattr(
        "naijaledger.finance.anambra_awarded_fetch._DATATABLES_PAGE_SIZE",
        1000,
    )
    result = fetch_anambra_awarded_contracts_html(client=_FakeClient(), max_rows=None)
    # Short DataTables page → fall back to publication reshape, not silent sample.
    assert result["strategy"] == "award_publication_reshape"


def test_fetch_falls_back_to_award_publication(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    publication = (_FIXTURES / "anambra_award_publication_snippet.html").read_bytes()

    def fake_try(client: httpx.Client, **_kwargs: object):  # noqa: ARG001
        return (
            None,
            403,
            '{"status":"error","message":"Unauthorized request. Invalid access code."}',
        )

    class _FakeResponse:
        status_code = 200
        content = publication
        headers = {"content-type": "text/html; charset=UTF-8"}

        def raise_for_status(self) -> None:
            return None

    class _FakeClient:
        def get(self, url: str, **kwargs: object) -> _FakeResponse:  # noqa: ARG002
            assert url == ANAMBRA_AWARD_PUBLICATION_URL
            return _FakeResponse()

        def close(self) -> None:
            return None

    monkeypatch.setattr(
        "naijaledger.finance.anambra_awarded_fetch.try_fetch_datatables_payload",
        fake_try,
    )
    result = fetch_anambra_awarded_contracts_html(client=_FakeClient(), max_rows=10)
    assert result["strategy"] == "award_publication_reshape"
    assert result["source_url"] == ANAMBRA_AWARD_PUBLICATION_URL
    assert result["api_status_code"] == 403
    assert result["row_count"] == 2
    assert result["raw_body"] == publication
    package = anambra_html_to_ocds_package(result["html"])
    assert package["meta"]["release_count"] == 2


def test_anambra_awarded_fetch_source_archives_raw_and_derived(
    db_connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = create_source(
        db_connection,
        SourceCreate(
            name="Anambra fetch source",
            jurisdiction="state",
            region="Anambra",
            category="procurement",
            url="https://eprocure.bpp.an.gov.ng/awarded_contracts.php",
            fetch_method="scrapling",
            format="html",
            added_by=SEED_ADDED_BY,
        ),
    )
    publication = (_FIXTURES / "anambra_award_publication_snippet.html").read_bytes()
    html, row_count = award_publication_html_to_awarded_contracts_html(publication)
    assert row_count == 2

    monkeypatch.setattr(
        "naijaledger.finance.anambra_awarded_fetch.fetch_anambra_awarded_contracts_html",
        lambda **kwargs: {  # noqa: ARG005
            "html": html,
            "raw_body": publication,
            "raw_content_type": "text/html; charset=UTF-8",
            "raw_status_code": 200,
            "strategy": "award_publication_reshape",
            "source_url": ANAMBRA_AWARD_PUBLICATION_URL,
            "api_status_code": 403,
            "api_error": "Unauthorized request. Invalid access code.",
            "row_count": 2,
        },
    )

    stored: dict[str, bytes] = {}

    def fake_store(
        _client: object,
        _bucket: str,
        data: bytes,
        **kwargs: object,
    ) -> ArchiveStoreResult:
        digest = f"hash-{len(stored)}-{len(data)}"
        stored[digest] = data
        return ArchiveStoreResult(
            archive_key=f"sha256/{digest}",
            content_hash=digest,
            byte_count=len(data),
            created=True,
        )

    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", fake_store)
    monkeypatch.setattr(
        "naijaledger.finance.anambra_awarded_fetch.store_raw_bytes",
        fake_store,
    )

    result = anambra_awarded_fetch_source(
        db_connection,
        source,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert result["ok"] is True
    assert result["document_id"] is not None

    fetch_row = db_connection.execute(
        text("SELECT url, sha256 FROM fetch_records WHERE id = :id"),
        {"id": result["fetch_record_id"]},
    ).one()
    assert fetch_row.url == ANAMBRA_AWARD_PUBLICATION_URL
    # Fetch sha must be the unmodified upstream publication bytes.
    assert stored[fetch_row.sha256] == publication

    document = get_document(db_connection, result["document_id"])
    assert stored[document.sha256] == html
    assert document.sha256 != fetch_row.sha256
    meta = document.meta or {}
    fetch_meta = meta.get("anambra_awarded_fetch") or {}
    assert fetch_meta.get("raw_sha256") == fetch_row.sha256
    assert fetch_meta.get("raw_archive_key") == f"sha256/{fetch_row.sha256}"

    package = anambra_html_to_ocds_package(stored[document.sha256])
    assert package["meta"]["release_count"] == 2

    html_docs = db_connection.execute(
        text("SELECT count(*) FROM documents WHERE source_id = :id AND format = 'html'"),
        {"id": source.id},
    ).scalar_one()
    # Only the derived awarded-contracts table is an HTML document (raw stays on fetch).
    assert html_docs == 1


def test_scrapling_fetch_routes_anambra_to_populated_path(
    db_connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = create_source(
        db_connection,
        SourceCreate(
            name="Anambra scrapling route",
            jurisdiction="state",
            region="Anambra",
            category="procurement",
            url="https://eprocure.bpp.an.gov.ng/awarded_contracts.php",
            fetch_method="scrapling",
            format="html",
            added_by=SEED_ADDED_BY,
        ),
    )
    approve_source(db_connection, source.id, approved_by="test")
    called: dict[str, bool] = {"anambra": False}

    def fake_anambra(*args: object, **kwargs: object) -> object:
        called["anambra"] = True
        assert kwargs.get("max_rows") is None
        return {
            "fetch_record_id": source.id,
            "ok": True,
            "archive_key": "sha256/x",
            "content_hash": "x",
            "document_id": source.id,
        }

    def boom(*args: object, **kwargs: object) -> object:
        raise AssertionError("static scrapling must not run for Anambra awards leaf")

    monkeypatch.setattr(
        "naijaledger.fetch.scrapling_fetch.anambra_awarded_fetch_source",
        fake_anambra,
    )
    monkeypatch.setattr(
        "naijaledger.fetch.scrapling_fetch.fetch_url_with_scrapling",
        boom,
    )
    scrapling_fetch_source(
        db_connection,
        source,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert called["anambra"] is True
