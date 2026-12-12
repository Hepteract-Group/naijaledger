"""Stories enhancer_documents ingest + publish wiring (spec 0051 / #304)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from naijaledger.api.app import app
from naijaledger.api.deps import get_connection
from naijaledger.archive.storage import ArchiveStoreResult
from naijaledger.enhancers.extract import EXCERPT_MAX_CHARS, cap_text, extract_html_article
from naijaledger.enhancers.models import EnhancerCreate
from naijaledger.enhancers.narrative import (
    build_enhancer_narrative_draft,
    enqueue_enhancer_for_review,
)
from naijaledger.enhancers.service import (
    EnhancerValidationError,
    get_enhancer_document,
    ingest_enhancer_captured,
    ingest_enhancer_leaf,
    insert_enhancer_document,
)
from naijaledger.enhancers.url_guard import assert_enhancer_url_allowed
from naijaledger.review.service import decide_review
from naijaledger.seeds.catalog import SEED_ADDED_BY
from naijaledger.sources.models import SourceCreate
from naijaledger.sources.service import approve_source, create_source
from naijaledger.stories.service import get_story, get_story_by_slug

FIXTURE = Path(__file__).parent / "fixtures" / "enhancer_news_article.html"
ALLOW = frozenset({"punchng.com", "rss.punchng.com"})


@pytest.fixture(autouse=True)
def _public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hostname allowlist checks resolve DNS; keep unit tests offline-safe."""

    def _fake_resolve(hostname: str) -> list[str]:
        host = hostname.lower().rstrip(".")
        if host in {"evil.internal", "ssrf.local"}:
            return ["127.0.0.1"]
        if host == "cgnat.example":
            return ["100.100.100.200"]
        return ["93.184.216.34"]

    monkeypatch.setattr(
        "naijaledger.enhancers.url_guard._resolve_host_addresses",
        _fake_resolve,
    )


@pytest.fixture
def api_client(db_connection: Connection):
    def _override():
        yield db_connection

    app.dependency_overrides[get_connection] = _override
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


def _approved_source(db_connection: Connection):
    source = create_source(
        db_connection,
        SourceCreate(
            name="Punch Newspapers (Stories enhancer)",
            jurisdiction="federal",
            category="other",
            url="https://rss.punchng.com/v1/category/business",
            fetch_method="http",
            format="html",
            added_by=SEED_ADDED_BY,
        ),
    )
    return approve_source(db_connection, source.id, approved_by="human:test")


def _pending_source(db_connection: Connection):
    return create_source(
        db_connection,
        SourceCreate(
            name="Pending Punch",
            jurisdiction="federal",
            category="other",
            url="https://rss.punchng.com/v1/category/business",
            fetch_method="http",
            format="html",
            added_by=SEED_ADDED_BY,
        ),
    )


def _fake_store(
    _client: object,
    _bucket: str,
    data: bytes,
    **_kwargs: object,
) -> ArchiveStoreResult:
    return ArchiveStoreResult(
        archive_key="sha256/enhancerfixture",
        content_hash="enhancerfixture",
        byte_count=len(data),
        created=True,
    )


def test_url_guard_rejects_ssrf_and_off_allowlist() -> None:
    assert_enhancer_url_allowed("https://punchng.com/story", allowed_hosts=ALLOW)
    with pytest.raises(ValueError, match="allowlist"):
        assert_enhancer_url_allowed("https://example.com/x", allowed_hosts=ALLOW)
    with pytest.raises(ValueError, match="blocked"):
        assert_enhancer_url_allowed("http://127.0.0.1/x", allowed_hosts=ALLOW)
    with pytest.raises(ValueError, match="blocked"):
        assert_enhancer_url_allowed("http://169.254.1.1/x", allowed_hosts=ALLOW)
    with pytest.raises(ValueError, match="scheme"):
        assert_enhancer_url_allowed("file:///tmp/x", allowed_hosts=ALLOW)


def test_url_guard_rejects_dns_to_private() -> None:
    hosts = frozenset({"evil.internal"})
    with pytest.raises(ValueError, match="resolves to blocked"):
        assert_enhancer_url_allowed("https://evil.internal/x", allowed_hosts=hosts)


def test_url_guard_rejects_cgnat_literal_and_dns() -> None:
    cgnat_hosts = frozenset({"100.100.100.200", "cgnat.example"})
    with pytest.raises(ValueError, match="blocked"):
        assert_enhancer_url_allowed(
            "http://100.100.100.200/x",
            allowed_hosts=cgnat_hosts,
        )
    with pytest.raises(ValueError, match="blocked"):
        assert_enhancer_url_allowed(
            "http://[::ffff:100.100.100.200]/x",
            allowed_hosts=frozenset({"::ffff:100.100.100.200"}),
        )
    with pytest.raises(ValueError, match="resolves to blocked"):
        assert_enhancer_url_allowed(
            "https://cgnat.example/x",
            allowed_hosts=cgnat_hosts,
        )


def test_cap_text_truncates() -> None:
    long = "a" * (EXCERPT_MAX_CHARS + 50)
    capped = cap_text(long)
    assert capped is not None
    assert len(capped) == EXCERPT_MAX_CHARS


def test_extract_prefers_meta_description_not_long_body() -> None:
    html = FIXTURE.read_bytes()
    extracted = extract_html_article(
        html,
        outbound_url="https://punchng.com/senate-budget/",
    )
    assert extracted["title"] == "Senate clears budget adjustment"
    assert extracted["lede"] is not None
    assert "500000000000" not in (extracted["lede"] or "")
    assert "NGN 500,000,000,000" not in (extracted["lede"] or "")
    assert len(extracted["lede"]) <= EXCERPT_MAX_CHARS
    assert extracted["published_at"] is not None


def test_insert_rejects_excerpt_under_metadata_only(db_connection: Connection) -> None:
    source = _approved_source(db_connection)
    with pytest.raises(EnhancerValidationError):
        insert_enhancer_document(
            db_connection,
            EnhancerCreate(
                source_id=source.id,
                fetch_record_id=source.id,
                document_id=source.id,
                outbound_url="https://punchng.com/x",
                title="t",
                excerpt="not allowed",
                text_policy="metadata_only",
                category="budget",
            ),
        )


def test_ingest_rejects_non_approved_source(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _pending_source(db_connection)
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    result = ingest_enhancer_captured(
        db_connection,
        source,
        url="https://punchng.com/senate-budget/",
        body=FIXTURE.read_bytes(),
        headers={"content-type": "text/html"},
        status_code=200,
        category="budget",
        allowed_hosts=ALLOW,
        minio_client=MagicMock(),
        bucket="test-bucket",
        text_policy="metadata_only",
    )
    assert result["ok"] is False
    assert result["enhancer_id"] is None
    assert result["fetch_record_id"] is None
    assert result["document_id"] is None
    assert result["error"] and "not approved" in result["error"]


def test_ingest_fixture_archives_and_inserts(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved_source(db_connection)
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    html = FIXTURE.read_bytes()
    result = ingest_enhancer_captured(
        db_connection,
        source,
        url="https://punchng.com/senate-budget/",
        body=html,
        headers={"content-type": "text/html"},
        status_code=200,
        category="budget",
        allowed_hosts=ALLOW,
        minio_client=MagicMock(),
        bucket="test-bucket",
        text_policy="metadata_only",
        requested_at=datetime(2026, 12, 11, 12, 0, tzinfo=UTC),
    )
    assert result["ok"] is True
    assert isinstance(result["enhancer_id"], UUID)
    enhancer = get_enhancer_document(db_connection, result["enhancer_id"])
    assert enhancer.document_id == result["document_id"]
    assert enhancer.outbound_url.startswith("https://punchng.com/")
    assert enhancer.category == "budget"
    assert enhancer.excerpt is None
    assert enhancer.lede is not None
    assert "500000000000" not in (enhancer.lede or "")
    assert "NGN 500,000,000,000" not in (enhancer.summary or "")

    doc_row = db_connection.execute(
        text("SELECT sha256 FROM documents WHERE id = :id"),
        {"id": result["document_id"]},
    ).one()
    assert doc_row.sha256 == "enhancerfixture"
    fetch_row = db_connection.execute(
        text("SELECT sha256 FROM fetch_records WHERE id = :id"),
        {"id": result["fetch_record_id"]},
    ).one()
    assert fetch_row.sha256 == "enhancerfixture"

    assert db_connection.execute(text("SELECT COUNT(*) FROM tenders")).scalar_one() == 0
    assert db_connection.execute(text("SELECT COUNT(*) FROM awards")).scalar_one() == 0


def test_paraphrase_without_summary_fails(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved_source(db_connection)
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    result = ingest_enhancer_captured(
        db_connection,
        source,
        url="https://punchng.com/senate-budget/",
        body=FIXTURE.read_bytes(),
        headers={"content-type": "text/html"},
        status_code=200,
        category="loan",
        allowed_hosts=ALLOW,
        minio_client=MagicMock(),
        bucket="test-bucket",
        text_policy="paraphrase",
        summary=None,
    )
    assert result["ok"] is False
    assert result["enhancer_id"] is None
    assert result["error"] and "summary" in result["error"]


def test_ingest_rejects_excerpt_under_metadata_only(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved_source(db_connection)
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    result = ingest_enhancer_captured(
        db_connection,
        source,
        url="https://punchng.com/senate-budget/",
        body=FIXTURE.read_bytes(),
        headers={"content-type": "text/html"},
        status_code=200,
        category="budget",
        allowed_hosts=ALLOW,
        minio_client=MagicMock(),
        bucket="test-bucket",
        text_policy="metadata_only",
        excerpt="caller verbatim should fail",
    )
    assert result["ok"] is False
    assert result["enhancer_id"] is None
    assert result["error"] and "excerpt only allowed" in result["error"]


def test_check_rejects_excerpt_with_wrong_policy(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved_source(db_connection)
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    result = ingest_enhancer_captured(
        db_connection,
        source,
        url="https://punchng.com/senate-budget/",
        body=FIXTURE.read_bytes(),
        headers={"content-type": "text/html"},
        status_code=200,
        category="budget",
        allowed_hosts=ALLOW,
        minio_client=MagicMock(),
        bucket="test-bucket",
        text_policy="metadata_only",
    )
    assert result["ok"]
    with pytest.raises(IntegrityError):
        db_connection.execute(
            text(
                """
                UPDATE enhancer_documents
                SET excerpt = 'verbatim body'
                WHERE id = :id
                """
            ),
            {"id": result["enhancer_id"]},
        )
        db_connection.flush()


def test_leaf_blocks_redirect_before_fetch(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved_source(db_connection)
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)

    requested: list[str] = []

    def _get(url: str, *, follow_redirects: bool = False) -> httpx.Response:
        assert follow_redirects is False
        requested.append(url)
        if url == "https://punchng.com/start":
            return httpx.Response(
                302,
                headers={"location": "http://127.0.0.1/secret"},
                request=httpx.Request("GET", url),
            )
        raise AssertionError(f"blocked hop must not be fetched: {url}")

    http_client = MagicMock()
    http_client.get.side_effect = _get

    result = ingest_enhancer_leaf(
        db_connection,
        source_id=source.id,
        url="https://punchng.com/start",
        category="budget",
        allowed_hosts=ALLOW,
        http_client=http_client,
        minio_client=MagicMock(),
        bucket="test-bucket",
        text_policy="metadata_only",
    )
    assert result["ok"] is False
    assert result["enhancer_id"] is None
    assert requested == ["https://punchng.com/start"]
    assert result["error"] and "blocked" in result["error"]


def test_ingest_with_chamber_senate(
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved_source(db_connection)
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    html = b"""
    <html><head><title>Senate loan approval</title>
    <meta name="description" content="Senate approved an external borrowing request." />
    </head><body><p>Senate approved an external borrowing request.</p></body></html>
    """
    result = ingest_enhancer_captured(
        db_connection,
        source,
        url="https://nass.gov.ng/news/item/1594",
        body=html,
        headers={"content-type": "text/html"},
        status_code=200,
        category="loan",
        allowed_hosts=frozenset({"nass.gov.ng"}),
        minio_client=MagicMock(),
        bucket="test-bucket",
        chamber="senate",
        text_policy="metadata_only",
    )
    assert result["ok"] is True
    enhancer = get_enhancer_document(db_connection, result["enhancer_id"])
    assert enhancer.chamber == "senate"
    assert enhancer.category == "loan"


def test_narrative_and_publish_sets_category(
    api_client: TestClient,
    db_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _approved_source(db_connection)
    monkeypatch.setattr("naijaledger.fetch.capture.store_raw_bytes", _fake_store)
    result = ingest_enhancer_captured(
        db_connection,
        source,
        url="https://punchng.com/senate-budget/",
        body=FIXTURE.read_bytes(),
        headers={"content-type": "text/html"},
        status_code=200,
        category="budget",
        allowed_hosts=ALLOW,
        minio_client=MagicMock(),
        bucket="test-bucket",
        text_policy="metadata_only",
    )
    assert result["ok"]
    enhancer = get_enhancer_document(db_connection, result["enhancer_id"])
    draft = build_enhancer_narrative_draft(enhancer)
    assert draft["enhancer"]["outbound_links"]
    assert draft["enhancer"]["document_ids"] == [str(enhancer.document_id)]
    assert draft["narrative"]["slug"].endswith(enhancer.id.hex[:8])
    assert "500000000000" not in str(draft["narrative"])
    assert "NGN 500,000,000,000" not in str(draft["narrative"])

    pending = enqueue_enhancer_for_review(
        db_connection,
        enhancer.id,
        reviewer_prep_meta={"enhancer": {"category": "loan"}, "note": "prep"},
    )
    assert pending.meta is not None
    assert pending.subject_id == enhancer.id
    assert pending.meta.get("note") == "prep"
    # Enhancer meta wins over prep overwrite of the same key.
    assert pending.meta.get("enhancer", {}).get("category") == "budget"
    assert pending.meta.get("enhancer", {}).get("document_ids") == [str(enhancer.document_id)]

    decided = decide_review(
        db_connection,
        pending.id,
        decision="approve_publish",
        reviewer="human:alice",
    )
    listed = api_client.get("/v1/stories").json()["items"]
    assert len(listed) == 1
    assert listed[0]["category"] == "budget"
    assert listed[0]["demo"] is False
    assert listed[0]["id"] == str(enhancer.id)
    assert "raw_extract" not in listed[0]

    by_id = get_story(db_connection, enhancer.id)
    by_slug = get_story_by_slug(db_connection, draft["narrative"]["slug"])
    assert by_id.id == by_slug.id == enhancer.id
    assert decided.decision == "approve_publish"
