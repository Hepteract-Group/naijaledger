"""Unit + DB tests for GovSpend payment helpers / per-page commits."""

from __future__ import annotations

from unittest.mock import MagicMock

import httpx
import pytest
from sqlalchemy import text

from naijaledger.archive.storage import ArchiveStoreResult
from naijaledger.finance.govspend_load import (
    SOURCE_URL,
    beneficiary_party_type,
    normalize_govspend_next_url,
    run_govspend_load,
)
from naijaledger.finance.ocds import amount_to_kobo


def test_beneficiary_party_type_always_company() -> None:
    assert beneficiary_party_type("MANASIK TRAVEL AGENCY LTD") == "company"
    assert beneficiary_party_type("Bashir Abubakar") == "company"
    assert beneficiary_party_type("Lagos State Government") == "company"


def test_normalize_govspend_next_url_accepts_same_host() -> None:
    current = f"{SOURCE_URL}?page=1"
    accepted = normalize_govspend_next_url(
        f"{SOURCE_URL}?page=2",
        current_url=current,
    )
    assert accepted == f"{SOURCE_URL}?page=2"
    relative = normalize_govspend_next_url("/api/payments/?page=3", current_url=current)
    assert relative == "https://app.govspend.ng/api/payments/?page=3"


def test_normalize_govspend_next_url_rejects_foreign_hosts() -> None:
    current = f"{SOURCE_URL}?page=1"
    assert normalize_govspend_next_url("http://127.0.0.1/x", current_url=current) is None
    assert (
        normalize_govspend_next_url("https://evil.example/api/payments/", current_url=current)
        is None
    )
    assert normalize_govspend_next_url("https://app.govspend.ng/other", current_url=current) is None
    assert (
        normalize_govspend_next_url(
            "https://app.govspend.ng/api/payments/../../../@evil.example/",
            current_url=current,
        )
        is None
    )
    assert (
        normalize_govspend_next_url(
            "https://app.govspend.ng/api/payments/%2e%2e/%2e%2e/secret",
            current_url=current,
        )
        is None
    )
    assert (
        normalize_govspend_next_url(
            "https://app.govspend.ng:444/api/payments/",
            current_url=current,
        )
        is None
    )
    assert (
        normalize_govspend_next_url(
            "https://user:pass@app.govspend.ng/api/payments/?page=2",
            current_url=current,
        )
        is None
    )
    assert (
        normalize_govspend_next_url(
            "https://app.govspend.ng/api/payments/%252e%252e/secret",
            current_url=current,
        )
        is None
    )
    assert (
        normalize_govspend_next_url(
            "https://app.govspend.ng/api/payments/%5csecret",
            current_url=current,
        )
        is None
    )


def test_amount_to_kobo_from_govspend_float() -> None:
    assert amount_to_kobo(22996722.0) == 2299672200


def _page_payload(payment_no: str) -> dict[str, object]:
    return {
        "count": 1,
        "next": None,
        "previous": None,
        "results": [
            {
                "payment_no": payment_no,
                "date": "2024-01-15",
                "amount": 1000.0,
                "payer_code": "0220001",
                "organization_name": "Federal Ministry of Test",
                "beneficiary_name": "Acme Supplies LTD",
                "description": "Test payment",
            }
        ],
    }


def test_page1_fetch_survives_invalid_page2(
    db_engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Per-page commit: page-1 fetch must remain after page-2 JSON failure."""
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if "page=1" in str(request.url):
            return httpx.Response(
                200,
                json=_page_payload("GS-1"),
                headers={"content-type": "application/json"},
            )
        return httpx.Response(
            200,
            content=b"not-json{",
            headers={"content-type": "application/json"},
        )

    hashes = {"n": 0}

    def fake_store(
        _client: object,
        _bucket: str,
        data: bytes,
        **_kwargs: object,
    ) -> ArchiveStoreResult:
        hashes["n"] += 1
        digest = f"hash{hashes['n']}"
        return ArchiveStoreResult(
            archive_key=f"sha256/{digest}",
            content_hash=digest,
            byte_count=len(data),
            created=True,
        )

    monkeypatch.setattr(
        "naijaledger.finance.govspend_load.store_raw_bytes",
        fake_store,
    )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    summary = run_govspend_load(
        db_engine,
        minio_client=MagicMock(),
        bucket="test-bucket",
        max_pages=2,
        client=client,
        sleep=lambda _s: None,
    )

    assert summary.pages_fetched == 1
    assert summary.inserted == 1

    with db_engine.begin() as connection:
        fetches = connection.execute(
            text(
                """
                SELECT url, ok, error FROM fetch_records
                WHERE url LIKE :prefix
                ORDER BY requested_at
                """
            ),
            {"prefix": f"{SOURCE_URL}%"},
        ).all()
        payments = connection.execute(
            text("SELECT source_ref FROM payments WHERE source_ref = 'govspend:GS-1'")
        ).all()
        party = connection.execute(
            text(
                """
                SELECT party_type FROM parties
                WHERE lower(canonical_name) = lower('Acme Supplies LTD')
                """
            )
        ).scalar_one()

    assert len(fetches) == 2
    assert fetches[0].ok is True
    assert fetches[0].url.endswith("page=1")
    assert fetches[1].ok is False
    assert fetches[1].url.endswith("page=2")
    assert fetches[1].error is not None
    assert "invalid_json" in fetches[1].error
    assert len(payments) == 1
    assert party == "company"
    # Ensure request bodies were archived before parse (page1 + page2).
    assert hashes["n"] == 2
    assert calls["n"] == 2


def test_uncapped_govspend_rejects_foreign_next(
    db_engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        payload = _page_payload("GS-foreign")
        payload["next"] = "http://127.0.0.1/steal"
        return httpx.Response(
            200,
            json=payload,
            headers={"content-type": "application/json"},
        )

    def fake_store(
        _client: object,
        _bucket: str,
        data: bytes,
        **_kwargs: object,
    ) -> ArchiveStoreResult:
        return ArchiveStoreResult(
            archive_key="sha256/foreign",
            content_hash="foreign",
            byte_count=len(data),
            created=True,
        )

    monkeypatch.setattr("naijaledger.finance.govspend_load.store_raw_bytes", fake_store)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    summary = run_govspend_load(
        db_engine,
        minio_client=MagicMock(),
        bucket="test-bucket",
        max_pages=None,
        client=client,
        sleep=lambda _s: None,
    )
    assert summary.pages_fetched == 1
    assert summary.inserted == 1
    assert calls == [f"{SOURCE_URL}?page=1"]
    with db_engine.begin() as connection:
        failed = connection.execute(
            text(
                """
                SELECT error FROM fetch_records
                WHERE ok = false AND error LIKE 'invalid_next:%'
                """
            )
        ).all()
    assert len(failed) == 1
