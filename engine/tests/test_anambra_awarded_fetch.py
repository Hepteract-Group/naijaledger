"""Tests for Anambra DataTables / award_publication populated fetch (#246)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest
from sqlalchemy import text

from naijaledger.archive.types import ArchiveStoreResult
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
from naijaledger.sources.service import create_source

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

    def fake_try(client: httpx.Client, *, length: int = 100):  # noqa: ARG001
        return payload, 200, None

    monkeypatch.setattr(
        "naijaledger.finance.anambra_awarded_fetch.try_fetch_datatables_payload",
        fake_try,
    )
    result = fetch_anambra_awarded_contracts_html(client=httpx.Client(), max_rows=10)
    assert result["strategy"] == "datatables_api"
    assert result["source_url"] == ANAMBRA_DATATABLES_API_URL
    assert result["row_count"] == 2
    package = anambra_html_to_ocds_package(result["html"])
    assert package["meta"]["release_count"] == 2


def test_fetch_falls_back_to_award_publication(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    publication = (_FIXTURES / "anambra_award_publication_snippet.html").read_bytes()

    def fake_try(client: httpx.Client, *, length: int = 100):  # noqa: ARG001
        return (
            None,
            403,
            '{"status":"error","message":"Unauthorized request. Invalid access code."}',
        )

    class _FakeResponse:
        status_code = 200
        content = publication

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
    package = anambra_html_to_ocds_package(result["html"])
    assert package["meta"]["release_count"] == 2


def test_anambra_awarded_fetch_source_archives(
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
            "strategy": "award_publication_reshape",
            "source_url": ANAMBRA_AWARD_PUBLICATION_URL,
            "api_status_code": 403,
            "api_error": "Unauthorized request. Invalid access code.",
            "row_count": 2,
        },
    )
    monkeypatch.setattr(
        "naijaledger.fetch.capture.store_raw_bytes",
        lambda *args, **kwargs: ArchiveStoreResult(  # noqa: ARG005
            archive_key="sha256/anambra-populated",
            content_hash="anambra-populated",
            byte_count=len(html),
            created=True,
        ),
    )

    result = anambra_awarded_fetch_source(
        db_connection,
        source,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert result["ok"] is True
    assert result["document_id"] is not None

    fetch_url = db_connection.execute(
        text("SELECT url FROM fetch_records WHERE id = :id"),
        {"id": result["fetch_record_id"]},
    ).scalar_one()
    assert fetch_url == ANAMBRA_AWARD_PUBLICATION_URL
