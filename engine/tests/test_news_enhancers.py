"""Punch + Vanguard news enhancer seed and archive extract (spec 0052 / #252)."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock
from uuid import UUID

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.archive.storage import ArchiveStoreResult
from naijaledger.enhancers.extract import EXCERPT_MAX_CHARS, _parse_published_at
from naijaledger.enhancers.models import EnhancerIngestResult
from naijaledger.enhancers.news import (
    PUNCH_HOSTS,
    PUNCH_SEED_URL,
    VANGUARD_HOSTS,
    VANGUARD_SEED_URL,
    canonical_article_url,
    category_from_text,
    ingest_news_article_captured,
    ingest_news_from_rss_captured,
    ingest_punch_or_vanguard_article,
    parse_rss_items,
    pick_rss_item,
)
from naijaledger.enhancers.news_cli import enqueue_news_ingest_for_review
from naijaledger.enhancers.service import get_enhancer_document
from naijaledger.jobs.service import enqueue_due_fetch_jobs
from naijaledger.review.service import decide_review
from naijaledger.seeds.catalog import SEED_ADDED_BY, SEED_CATALOG
from naijaledger.seeds.run import apply_seed_catalog
from naijaledger.sources.models import SourceCreate
from naijaledger.sources.service import (
    approve_source,
    create_source,
    get_source_by_url_and_format,
)

FIXTURES = Path(__file__).parent / "fixtures"
PUNCH_RSS = FIXTURES / "punch_latest_news_rss.xml"
PUNCH_ARTICLE = FIXTURES / "enhancer_news_article.html"
VANGUARD_RSS = FIXTURES / "vanguard_feed_rss.xml"
VANGUARD_ARTICLE = FIXTURES / "vanguard_article.html"
PAYWALL = FIXTURES / "paywall_article.html"
UNDATED = FIXTURES / "undated_article.html"
SOFT404 = FIXTURES / "soft404_article.html"


@pytest.fixture(autouse=True)
def _public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    def _fake_resolve(hostname: str) -> list[str]:
        host = hostname.lower().rstrip(".")
        if host in {"evil.internal", "ssrf.local"}:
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
    digest = hashlib.sha256(data).hexdigest()
    return ArchiveStoreResult(
        archive_key=f"sha256/{digest}",
        content_hash=digest,
        byte_count=len(data),
        created=True,
    )


def _approved_news_source(db_connection: Connection, *, outlet: str):
    if outlet == "punch":
        name = "Punch Newspapers (Stories enhancer)"
        url = PUNCH_SEED_URL
    else:
        name = "Vanguard Newspapers (Stories enhancer)"
        url = VANGUARD_SEED_URL
    source = create_source(
        db_connection,
        SourceCreate(
            name=name,
            jurisdiction="federal",
            category="other",
            url=url,
            fetch_method="manual",
            format="html",
            added_by=SEED_ADDED_BY,
            ingest_role="catalog",
        ),
    )
    return approve_source(db_connection, source.id, approved_by="human:test")


def test_seed_catalog_includes_punch_and_vanguard() -> None:
    by_name = {entry.name: entry for entry in SEED_CATALOG}
    punch = by_name["Punch Newspapers (Stories enhancer)"]
    vanguard = by_name["Vanguard Newspapers (Stories enhancer)"]
    assert punch.category == "other"
    assert vanguard.category == "other"
    assert punch.url == PUNCH_SEED_URL
    assert vanguard.url == VANGUARD_SEED_URL
    assert punch.jurisdiction == "federal"
    assert vanguard.format == "html"
    assert punch.fetch_method == "manual"
    assert vanguard.fetch_method == "manual"
    assert punch.expected_cadence is None
    assert vanguard.expected_cadence is None


def test_seed_apply_creates_news_sources(db_connection: Connection) -> None:
    apply_seed_catalog(db_connection)
    punch = get_source_by_url_and_format(db_connection, PUNCH_SEED_URL, "html")
    vanguard = get_source_by_url_and_format(db_connection, VANGUARD_SEED_URL, "html")
    assert punch is not None and punch.status == "approved" and punch.category == "other"
    assert vanguard is not None and vanguard.status == "approved" and vanguard.category == "other"
    assert punch.fetch_method == "manual" and punch.expected_cadence is None
    assert vanguard.fetch_method == "manual" and vanguard.expected_cadence is None
    summary = enqueue_due_fetch_jobs(
        db_connection,
        now=datetime(2026, 12, 12, 12, 0, tzinfo=UTC),
    )
    queued = db_connection.execute(
        text("SELECT subject_id FROM jobs WHERE kind = 'fetch_source'")
    ).all()
    queued_ids = {row.subject_id for row in queued}
    assert punch.id not in queued_ids
    assert vanguard.id not in queued_ids
    assert summary["attempted"] >= 0


def test_parse_rss_and_pick_skips_off_allowlist() -> None:
    items = parse_rss_items(PUNCH_RSS.read_bytes())
    picked = pick_rss_item(items, allowed_hosts=PUNCH_HOSTS)
    assert picked is not None
    assert "punchng.com" in picked.link
    assert canonical_article_url(picked.link) == "https://punchng.com/senate-budget/"


def test_category_keywords_are_whole_words() -> None:
    assert category_from_text("space capacity impact") is None
    assert category_from_text("Senate budget hearing") == "budget"
    assert category_from_text("PAC oversight hearing") == "oversight"
    assert _parse_published_at("2024-06-15T10:00:00") is None
    assert _parse_published_at("2024-06-15T10:00:00+01:00") is not None


def test_fixture_rss_and_article_archives_enhancer(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved_news_source(db_connection, outlet="punch")
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    rss = PUNCH_RSS.read_bytes()
    html = PUNCH_ARTICLE.read_bytes()
    result = ingest_news_from_rss_captured(
        db_connection,
        source,
        rss_url=PUNCH_SEED_URL,
        rss_body=rss,
        article_url="https://punchng.com/senate-budget/",
        article_body=html,
        allowed_hosts=PUNCH_HOSTS,
        minio_client=MagicMock(),
        bucket="test-bucket",
        requested_at=datetime(2026, 12, 12, 0, 0, tzinfo=UTC),
    )
    assert result["ok"] is True
    assert isinstance(result["enhancer_id"], UUID)
    enhancer = get_enhancer_document(db_connection, result["enhancer_id"])
    assert enhancer.title
    assert enhancer.outbound_url == "https://punchng.com/senate-budget/"
    assert enhancer.document_id == result["document_id"]
    assert enhancer.text_policy == "metadata_only"
    assert enhancer.excerpt is None
    assert enhancer.summary is None
    assert enhancer.lede is not None
    assert len(enhancer.lede) <= EXCERPT_MAX_CHARS
    assert "500000000000" not in enhancer.lede
    assert "NGN 500,000,000,000" not in (enhancer.lede or "")
    assert html.decode("utf-8") not in (enhancer.lede or "")

    article_hash = hashlib.sha256(html).hexdigest()
    fetch_row = db_connection.execute(
        text("SELECT sha256, url FROM fetch_records WHERE id = :id"),
        {"id": result["fetch_record_id"]},
    ).one()
    assert fetch_row.sha256 == article_hash
    doc_row = db_connection.execute(
        text("SELECT sha256 FROM documents WHERE id = :id"),
        {"id": result["document_id"]},
    ).one()
    assert doc_row.sha256 == article_hash
    rss_hash = hashlib.sha256(rss).hexdigest()
    rss_rows = db_connection.execute(
        text("SELECT sha256 FROM fetch_records WHERE url = :url"),
        {"url": PUNCH_SEED_URL},
    ).all()
    assert any(row.sha256 == rss_hash for row in rss_rows)

    assert db_connection.execute(text("SELECT COUNT(*) FROM tenders")).scalar_one() == 0
    assert db_connection.execute(text("SELECT COUNT(*) FROM awards")).scalar_one() == 0
    assert db_connection.execute(text("SELECT COUNT(*) FROM budget_lines")).scalar_one() == 0


def test_vanguard_fixture_path(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved_news_source(db_connection, outlet="vanguard")
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    result = ingest_news_from_rss_captured(
        db_connection,
        source,
        rss_url=VANGUARD_SEED_URL,
        rss_body=VANGUARD_RSS.read_bytes(),
        article_url=(
            "https://www.vanguardngr.com/2026/12/fg-orders-contractors-to-clear-federal-roads/"
        ),
        article_body=VANGUARD_ARTICLE.read_bytes(),
        allowed_hosts=VANGUARD_HOSTS,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert result["ok"] is True
    enhancer = get_enhancer_document(db_connection, result["enhancer_id"])
    assert enhancer.category == "procurement"
    assert enhancer.authors == ["Oboh"]
    assert "12000000000" not in (enhancer.lede or "")
    assert "NGN 12,000,000,000" not in (enhancer.lede or "")


def test_unparseable_date_stays_null(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved_news_source(db_connection, outlet="punch")
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    result = ingest_news_from_rss_captured(
        db_connection,
        source,
        rss_url=PUNCH_SEED_URL,
        rss_body=PUNCH_RSS.read_bytes(),
        article_url="https://punchng.com/undated-note/",
        article_body=UNDATED.read_bytes(),
        allowed_hosts=PUNCH_HOSTS,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert result["ok"] is True
    enhancer = get_enhancer_document(db_connection, result["enhancer_id"])
    assert enhancer.published_at is None


def test_paywall_html_skips_enhancer_insert(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved_news_source(db_connection, outlet="punch")
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    result = ingest_news_article_captured(
        db_connection,
        source,
        url="https://punchng.com/paywalled/",
        body=PAYWALL.read_bytes(),
        headers={"content-type": "text/html"},
        status_code=200,
        allowed_hosts=PUNCH_HOSTS,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert result["ok"] is False
    assert result["enhancer_id"] is None
    assert result["error"] and "paywall" in result["error"]
    assert result["fetch_record_id"] is not None
    assert db_connection.execute(text("SELECT COUNT(*) FROM enhancer_documents")).scalar_one() == 0


def test_soft404_html_skips_enhancer_insert(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved_news_source(db_connection, outlet="punch")
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    result = ingest_news_article_captured(
        db_connection,
        source,
        url="https://punchng.com/missing-budget/",
        body=SOFT404.read_bytes(),
        headers={"content-type": "text/html"},
        status_code=200,
        allowed_hosts=PUNCH_HOSTS,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert result["ok"] is False
    assert result["enhancer_id"] is None
    assert result["error"] and "paywall" in result["error"]
    assert result["fetch_record_id"] is not None
    assert db_connection.execute(text("SELECT COUNT(*) FROM enhancer_documents")).scalar_one() == 0


def test_unapproved_live_ingest_does_not_fetch(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = create_source(
        db_connection,
        SourceCreate(
            name="Punch Newspapers (Stories enhancer)",
            jurisdiction="federal",
            category="other",
            url=PUNCH_SEED_URL,
            fetch_method="manual",
            format="html",
            added_by=SEED_ADDED_BY,
            ingest_role="catalog",
        ),
    )
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    http_client = MagicMock()
    result = ingest_punch_or_vanguard_article(
        db_connection,
        source_id=source.id,
        outlet="punch",
        http_client=http_client,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert result["ok"] is False
    assert result["enhancer_id"] is None
    http_client.get.assert_not_called()
    assert db_connection.execute(text("SELECT COUNT(*) FROM fetch_records")).scalar_one() == 0


def test_mismatched_source_url_does_not_fetch(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved_news_source(db_connection, outlet="vanguard")
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    http_client = MagicMock()
    result = ingest_punch_or_vanguard_article(
        db_connection,
        source_id=source.id,
        outlet="punch",
        http_client=http_client,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert result["ok"] is False
    assert "does not match" in (result["error"] or "")
    http_client.get.assert_not_called()
    assert db_connection.execute(text("SELECT COUNT(*) FROM fetch_records")).scalar_one() == 0


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://example.com/stolen-copy",
        "http://127.0.0.1/secret",
        "http://169.254.0.1/secret",
        "file:///tmp/x",
    ],
)
def test_ssrf_article_urls_skip_without_archive(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
    bad_url: str,
) -> None:
    source = _approved_news_source(db_connection, outlet="punch")
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    result = ingest_news_article_captured(
        db_connection,
        source,
        url=bad_url,
        body=PUNCH_ARTICLE.read_bytes(),
        headers={"content-type": "text/html"},
        status_code=200,
        allowed_hosts=PUNCH_HOSTS,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert result["ok"] is False
    assert result["fetch_record_id"] is None
    assert result["document_id"] is None
    assert db_connection.execute(text("SELECT COUNT(*) FROM fetch_records")).scalar_one() == 0


def test_live_ingest_blocks_redirect_off_allowlist(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved_news_source(db_connection, outlet="punch")
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    requested: list[str] = []

    def _get(url: str, *, follow_redirects: bool = False) -> httpx.Response:
        assert follow_redirects is False
        requested.append(url)
        if url == PUNCH_SEED_URL:
            return httpx.Response(
                200,
                content=PUNCH_RSS.read_bytes(),
                headers={"content-type": "application/rss+xml"},
                request=httpx.Request("GET", url),
            )
        if url.startswith("https://punchng.com/senate-budget"):
            return httpx.Response(
                302,
                headers={"location": "https://evil.example/out"},
                request=httpx.Request("GET", url),
            )
        raise AssertionError(f"blocked hop must not be fetched: {url}")

    http_client = MagicMock()
    http_client.get.side_effect = _get
    result: EnhancerIngestResult = ingest_punch_or_vanguard_article(
        db_connection,
        source_id=source.id,
        outlet="punch",
        http_client=http_client,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert result["ok"] is False
    assert result["enhancer_id"] is None
    assert "evil.example" not in requested
    assert result["error"]


def _ingest_punch_fixture(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> EnhancerIngestResult:
    source = _approved_news_source(db_connection, outlet="punch")
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    return ingest_news_from_rss_captured(
        db_connection,
        source,
        rss_url=PUNCH_SEED_URL,
        rss_body=PUNCH_RSS.read_bytes(),
        article_url="https://punchng.com/senate-budget/",
        article_body=PUNCH_ARTICLE.read_bytes(),
        allowed_hosts=PUNCH_HOSTS,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )


def test_successful_news_ingest_enqueues_review_without_publishing(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = _ingest_punch_fixture(db_connection, monkeypatch)
    assert result["ok"] is True
    enqueue_news_ingest_for_review(db_connection, result)
    pending = db_connection.execute(
        text(
            """
            SELECT COUNT(*) FROM review_decisions
            WHERE subject_type = 'story' AND subject_id = :id AND decision = 'pending'
            """
        ),
        {"id": result["enhancer_id"]},
    ).scalar_one()
    assert pending == 1
    assert db_connection.execute(text("SELECT COUNT(*) FROM stories")).scalar_one() == 0
    enqueue_news_ingest_for_review(db_connection, result)
    pending_again = db_connection.execute(
        text("SELECT COUNT(*) FROM review_decisions WHERE decision = 'pending'"),
    ).scalar_one()
    assert pending_again == 1


def test_same_bytes_reuse_existing_news_enhancer(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = _ingest_punch_fixture(db_connection, monkeypatch)
    source = get_source_by_url_and_format(db_connection, PUNCH_SEED_URL, "html")
    assert source is not None
    second = ingest_news_from_rss_captured(
        db_connection,
        source,
        rss_url=PUNCH_SEED_URL,
        rss_body=PUNCH_RSS.read_bytes(),
        article_url="https://punchng.com/senate-budget/",
        article_body=PUNCH_ARTICLE.read_bytes(),
        allowed_hosts=PUNCH_HOSTS,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    assert first["ok"] is True
    assert second["ok"] is True
    assert second["enhancer_id"] == first["enhancer_id"]
    assert db_connection.execute(text("SELECT COUNT(*) FROM enhancer_documents")).scalar_one() == 1


def test_article_403_leaves_enhancers_and_reviews_empty(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved_news_source(db_connection, outlet="vanguard")
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    result = ingest_news_article_captured(
        db_connection,
        source,
        url="https://www.vanguardngr.com/2026/12/nelfund-denies-political-influence-in-student-loan-approvals/",
        body=b"cloudflare challenge",
        headers={"content-type": "text/html"},
        status_code=403,
        allowed_hosts=VANGUARD_HOSTS,
        minio_client=MagicMock(),
        bucket="test-bucket",
    )
    enqueue_news_ingest_for_review(db_connection, result)
    assert result["ok"] is False
    assert result["enhancer_id"] is None
    assert db_connection.execute(text("SELECT COUNT(*) FROM enhancer_documents")).scalar_one() == 0
    assert db_connection.execute(text("SELECT COUNT(*) FROM review_decisions")).scalar_one() == 0
    assert db_connection.execute(text("SELECT COUNT(*) FROM stories")).scalar_one() == 0


def test_decided_news_review_is_not_reopened(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = _ingest_punch_fixture(db_connection, monkeypatch)
    enqueue_news_ingest_for_review(db_connection, result)
    pending_id = db_connection.execute(
        text("SELECT id FROM review_decisions WHERE decision = 'pending'"),
    ).scalar_one()
    decide_review(
        db_connection,
        pending_id,
        decision="approve_publish",
        reviewer="human:alice",
    )
    enqueue_news_ingest_for_review(db_connection, result)
    pending = db_connection.execute(
        text("SELECT COUNT(*) FROM review_decisions WHERE decision = 'pending'"),
    ).scalar_one()
    assert pending == 0
    assert db_connection.execute(text("SELECT COUNT(*) FROM stories")).scalar_one() == 1
