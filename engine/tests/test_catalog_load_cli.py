"""Catalog-load fetch dispatch: HTTP catalogs must not go through scrapling."""

from __future__ import annotations

from unittest.mock import MagicMock

import httpx
import pytest

from naijaledger.config import load_settings
from naijaledger.fetch.capture import FetchCaptureResult
from naijaledger.finance.adapters import BUDGET_OFFICE_URL, LAGOS_URL
from naijaledger.finance.catalog_load_cli import fetch_catalog_index
from naijaledger.seeds.catalog import SEED_ADDED_BY
from naijaledger.sources.models import SourceCreate
from naijaledger.sources.service import approve_source, create_source


def _ok_result() -> FetchCaptureResult:
    return {
        "fetch_record_id": MagicMock(),
        "ok": True,
        "archive_key": "sha256/test",
        "content_hash": "test",
        "document_id": MagicMock(),
    }


def test_fetch_catalog_index_uses_static_fetch_for_http_budget_source(
    db_connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = create_source(
        db_connection,
        SourceCreate(
            name="Budget Office of the Federation — Budget Documents",
            jurisdiction="federal",
            category="budget",
            url=BUDGET_OFFICE_URL,
            fetch_method="http",
            format="html",
            added_by=SEED_ADDED_BY,
            ingest_role="catalog",
        ),
    )
    approved = approve_source(db_connection, source.id, approved_by="test")
    called = {"static": 0, "scrapling": 0}

    def fake_static(*_args: object, **_kwargs: object) -> FetchCaptureResult:
        called["static"] += 1
        return _ok_result()

    def fake_scrapling(*_args: object, **_kwargs: object) -> FetchCaptureResult:
        called["scrapling"] += 1
        return _ok_result()

    monkeypatch.setattr(
        "naijaledger.finance.catalog_load_cli.static_fetch_source",
        fake_static,
    )
    monkeypatch.setattr(
        "naijaledger.finance.catalog_load_cli.scrapling_fetch_source",
        fake_scrapling,
    )

    result = fetch_catalog_index(
        db_connection,
        approved,
        minio_client=MagicMock(),
        bucket="test-bucket",
        settings=load_settings(),
        http_client=httpx.Client(),
    )

    assert result["ok"] is True
    assert called == {"static": 1, "scrapling": 0}


def test_fetch_catalog_index_uses_scrapling_for_lagos_catalog(
    db_connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = create_source(
        db_connection,
        SourceCreate(
            name="Lagos State Public Procurement Agency — Registered Awards",
            jurisdiction="state",
            region="Lagos",
            category="procurement",
            url=LAGOS_URL,
            fetch_method="scrapling",
            format="html",
            added_by=SEED_ADDED_BY,
            ingest_role="catalog",
        ),
    )
    approved = approve_source(db_connection, source.id, approved_by="test")
    called = {"static": 0, "scrapling": 0}

    def fake_static(*_args: object, **_kwargs: object) -> FetchCaptureResult:
        called["static"] += 1
        return _ok_result()

    def fake_scrapling(*_args: object, **_kwargs: object) -> FetchCaptureResult:
        called["scrapling"] += 1
        return _ok_result()

    monkeypatch.setattr(
        "naijaledger.finance.catalog_load_cli.static_fetch_source",
        fake_static,
    )
    monkeypatch.setattr(
        "naijaledger.finance.catalog_load_cli.scrapling_fetch_source",
        fake_scrapling,
    )

    result = fetch_catalog_index(
        db_connection,
        approved,
        minio_client=MagicMock(),
        bucket="test-bucket",
        settings=load_settings(),
        http_client=httpx.Client(),
    )

    assert result["ok"] is True
    assert called == {"static": 0, "scrapling": 1}


def test_fetch_catalog_index_rejects_unsupported_method(db_connection) -> None:
    source = create_source(
        db_connection,
        SourceCreate(
            name="Playwright catalog",
            jurisdiction="federal",
            category="budget",
            url="https://example.com/catalog",
            fetch_method="playwright",
            format="html",
            added_by=SEED_ADDED_BY,
            ingest_role="catalog",
        ),
    )
    approved = approve_source(db_connection, source.id, approved_by="test")

    with pytest.raises(ValueError, match="catalog fetch supports http and scrapling"):
        fetch_catalog_index(
            db_connection,
            approved,
            minio_client=MagicMock(),
            bucket="test-bucket",
            settings=load_settings(),
            http_client=httpx.Client(),
        )
