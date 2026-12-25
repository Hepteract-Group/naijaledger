"""Persist and ingest Stories enhancer documents (spec 0051)."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from urllib.parse import urljoin
from uuid import UUID, uuid4

import httpx
from minio import Minio
from sqlalchemy import text
from sqlalchemy.engine import Connection, Row
from sqlalchemy.exc import NoResultFound

from naijaledger.enhancers.extract import cap_text, extract_html_article
from naijaledger.enhancers.models import (
    EXCERPT_MAX_CHARS,
    EnhancerCategory,
    EnhancerChamber,
    EnhancerCreate,
    EnhancerDocument,
    EnhancerIngestResult,
    EnhancerTextPolicy,
)
from naijaledger.enhancers.url_guard import (
    assert_enhancer_url_allowed,
    normalize_allowed_hosts,
)
from naijaledger.fetch.capture import now_utc, persist_fetch_capture
from naijaledger.sources.models import SourceRecord
from naijaledger.sources.service import get_source

_COLUMNS = """
    id, source_id, fetch_record_id, document_id, outbound_url, title,
    published_at, authors, lede, excerpt, summary, text_policy, category,
    chamber, event_fingerprint, also_reported_by, summary_model,
    summary_model_version, raw_extract, created_at, updated_at
"""
_MAX_REDIRECTS = 5


class EnhancerNotFoundError(LookupError):
    pass


class EnhancerValidationError(ValueError):
    pass


def _failure_result(
    *,
    error: str,
    fetch_record_id: UUID | None = None,
    document_id: UUID | None = None,
) -> EnhancerIngestResult:
    return EnhancerIngestResult(
        enhancer_id=None,
        fetch_record_id=fetch_record_id,
        document_id=document_id,
        ok=False,
        error=error,
    )


def _require_approved_source(source: SourceRecord) -> None:
    if source.status != "approved":
        raise EnhancerValidationError(
            f"source {source.id} is not approved (status={source.status!r})"
        )


def _row_to_document(row: Row[Any]) -> EnhancerDocument:
    mapping = row._mapping
    authors = mapping["authors"]
    if isinstance(authors, str):
        authors = json.loads(authors)
    raw_extract = mapping["raw_extract"]
    if isinstance(raw_extract, str):
        raw_extract = json.loads(raw_extract)
    return EnhancerDocument(
        id=mapping["id"],
        source_id=mapping["source_id"],
        fetch_record_id=mapping["fetch_record_id"],
        document_id=mapping["document_id"],
        outbound_url=mapping["outbound_url"],
        title=mapping["title"],
        published_at=mapping["published_at"],
        authors=authors,
        lede=mapping["lede"],
        excerpt=mapping["excerpt"],
        summary=mapping["summary"],
        text_policy=mapping["text_policy"],
        category=mapping["category"],
        chamber=mapping["chamber"],
        event_fingerprint=mapping["event_fingerprint"],
        also_reported_by=list(mapping["also_reported_by"] or []) or None,
        summary_model=mapping["summary_model"],
        summary_model_version=mapping["summary_model_version"],
        raw_extract=raw_extract,
        created_at=mapping["created_at"],
        updated_at=mapping["updated_at"],
    )


def _validate_create(data: EnhancerCreate) -> None:
    if not data.title.strip():
        raise EnhancerValidationError("title is required")
    if not data.outbound_url.strip():
        raise EnhancerValidationError("outbound_url is required")
    if data.text_policy == "excerpt" and not data.excerpt:
        raise EnhancerValidationError("excerpt required when text_policy=excerpt")
    if data.text_policy == "paraphrase" and not data.summary:
        raise EnhancerValidationError("summary required when text_policy=paraphrase")
    if data.excerpt is not None and data.text_policy != "excerpt":
        raise EnhancerValidationError("excerpt only allowed when text_policy=excerpt")
    for field_name, value in (("lede", data.lede), ("excerpt", data.excerpt)):
        if value is not None and len(value) > EXCERPT_MAX_CHARS:
            raise EnhancerValidationError(
                f"{field_name} exceeds EXCERPT_MAX_CHARS ({EXCERPT_MAX_CHARS})"
            )


def insert_enhancer_document(
    connection: Connection,
    data: EnhancerCreate,
    *,
    enhancer_id: UUID | None = None,
) -> EnhancerDocument:
    _validate_create(data)
    row_id = enhancer_id or uuid4()
    row = connection.execute(
        text(
            f"""
            INSERT INTO enhancer_documents (
                id, source_id, fetch_record_id, document_id, outbound_url, title,
                published_at, authors, lede, excerpt, summary, text_policy, category,
                chamber, event_fingerprint, also_reported_by, summary_model,
                summary_model_version, raw_extract, created_at, updated_at
            ) VALUES (
                :id, :source_id, :fetch_record_id, :document_id, :outbound_url, :title,
                :published_at, CAST(:authors AS jsonb), :lede, :excerpt, :summary,
                :text_policy, :category, :chamber, NULL, NULL, :summary_model,
                :summary_model_version, CAST(:raw_extract AS jsonb), now(), now()
            )
            RETURNING {_COLUMNS}
            """
        ),
        {
            "id": row_id,
            "source_id": data.source_id,
            "fetch_record_id": data.fetch_record_id,
            "document_id": data.document_id,
            "outbound_url": data.outbound_url,
            "title": data.title.strip(),
            "published_at": data.published_at,
            "authors": json.dumps(data.authors) if data.authors is not None else None,
            "lede": data.lede,
            "excerpt": data.excerpt,
            "summary": data.summary,
            "text_policy": data.text_policy,
            "category": data.category,
            "chamber": data.chamber,
            "summary_model": data.summary_model,
            "summary_model_version": data.summary_model_version,
            "raw_extract": json.dumps(data.raw_extract) if data.raw_extract else None,
        },
    ).one()
    return _row_to_document(row)


def get_enhancer_document(connection: Connection, enhancer_id: UUID) -> EnhancerDocument:
    try:
        row = connection.execute(
            text(f"SELECT {_COLUMNS} FROM enhancer_documents WHERE id = :id"),
            {"id": enhancer_id},
        ).one()
    except NoResultFound as exc:
        raise EnhancerNotFoundError(str(enhancer_id)) from exc
    return _row_to_document(row)


def find_latest_enhancer_for_source_url(
    connection: Connection,
    *,
    source_id: UUID,
    outbound_url: str,
) -> EnhancerDocument | None:
    """Return the newest enhancer for this source and public URL, if any."""
    row = connection.execute(
        text(
            f"""
            SELECT {_COLUMNS}
            FROM enhancer_documents
            WHERE source_id = :source_id AND outbound_url = :outbound_url
            ORDER BY created_at DESC, id DESC
            LIMIT 1
            """
        ),
        {"source_id": source_id, "outbound_url": outbound_url},
    ).first()
    if row is None:
        return None
    return _row_to_document(row)


def find_enhancer_for_source_url_sha256(
    connection: Connection,
    *,
    source_id: UUID,
    outbound_url: str,
    sha256: str,
) -> EnhancerDocument | None:
    """Return the newest enhancer for this source URL whose document sha256 matches."""
    row = connection.execute(
        text(
            """
            SELECT enhancer_documents.id, enhancer_documents.source_id,
                   enhancer_documents.fetch_record_id, enhancer_documents.document_id,
                   enhancer_documents.outbound_url, enhancer_documents.title,
                   enhancer_documents.published_at, enhancer_documents.authors,
                   enhancer_documents.lede, enhancer_documents.excerpt,
                   enhancer_documents.summary, enhancer_documents.text_policy,
                   enhancer_documents.category, enhancer_documents.chamber,
                   enhancer_documents.event_fingerprint, enhancer_documents.also_reported_by,
                   enhancer_documents.summary_model, enhancer_documents.summary_model_version,
                   enhancer_documents.raw_extract, enhancer_documents.created_at,
                   enhancer_documents.updated_at
            FROM enhancer_documents
            JOIN documents ON documents.id = enhancer_documents.document_id
            WHERE enhancer_documents.source_id = :source_id
              AND enhancer_documents.outbound_url = :outbound_url
              AND documents.sha256 = :sha256
            ORDER BY enhancer_documents.created_at DESC, enhancer_documents.id DESC
            LIMIT 1
            """
        ),
        {"source_id": source_id, "outbound_url": outbound_url, "sha256": sha256},
    ).first()
    if row is None:
        return None
    return _row_to_document(row)


def _resolve_text_fields(
    *,
    text_policy: EnhancerTextPolicy,
    lede: str | None,
    excerpt: str | None,
    summary: str | None,
) -> tuple[str | None, str | None, str | None]:
    if excerpt is not None and text_policy != "excerpt":
        raise EnhancerValidationError(
            f"excerpt only allowed when text_policy=excerpt (got {text_policy!r})"
        )
    capped_lede = cap_text(lede)
    capped_excerpt = cap_text(excerpt) if text_policy == "excerpt" else None
    if text_policy == "excerpt" and not capped_excerpt:
        raise EnhancerValidationError("excerpt required when text_policy=excerpt")
    if text_policy == "paraphrase":
        if not summary or not summary.strip():
            raise EnhancerValidationError("summary required when text_policy=paraphrase")
        return capped_lede, None, summary.strip()
    if text_policy == "metadata_only":
        return capped_lede, None, None
    return capped_lede, capped_excerpt, summary.strip() if summary else None


def _follow_redirects_safely(
    http_client: httpx.Client,
    url: str,
    *,
    allowed_hosts: frozenset[str],
) -> httpx.Response:
    """GET with per-hop allowlist+SSRF checks (never follow_redirects=True)."""
    current = url
    for _ in range(_MAX_REDIRECTS + 1):
        assert_enhancer_url_allowed(current, allowed_hosts=allowed_hosts)
        response = http_client.get(current, follow_redirects=False)
        if response.is_redirect or response.status_code in {301, 302, 303, 307, 308}:
            location = response.headers.get("location")
            if not location:
                msg = f"redirect response missing Location header from {current}"
                raise ValueError(msg)
            current = urljoin(str(response.url), location)
            continue
        return response
    msg = f"too many redirects while fetching enhancer URL (max {_MAX_REDIRECTS})"
    raise ValueError(msg)


def ingest_enhancer_captured(
    connection: Connection,
    source: SourceRecord,
    *,
    url: str,
    body: bytes,
    headers: dict[str, str] | None,
    status_code: int,
    category: EnhancerCategory,
    allowed_hosts: set[str] | frozenset[str] | list[str],
    minio_client: Minio,
    bucket: str,
    chamber: EnhancerChamber | None = None,
    text_policy: EnhancerTextPolicy = "metadata_only",
    summary: str | None = None,
    excerpt: str | None = None,
    title_override: str | None = None,
    published_at_override: datetime | None = None,
    requested_at: datetime | None = None,
) -> EnhancerIngestResult:
    """Archive captured bytes + insert enhancer (no live network)."""
    hosts = normalize_allowed_hosts(allowed_hosts)
    try:
        _require_approved_source(source)
        assert_enhancer_url_allowed(url, allowed_hosts=hosts)
    except (ValueError, EnhancerValidationError) as exc:
        return _failure_result(error=str(exc))

    capture = persist_fetch_capture(
        connection,
        source,
        url=url,
        requested_at=requested_at or now_utc(),
        status_code=status_code,
        body=body,
        headers=headers,
        error=None,
        minio_client=minio_client,
        bucket=bucket,
        document_title=title_override,
    )
    if not capture["ok"] or capture["document_id"] is None:
        return _failure_result(
            error="fetch capture failed or missing document_id",
            fetch_record_id=capture["fetch_record_id"],
        )

    extracted = extract_html_article(body, outbound_url=url)
    title = (title_override or extracted["title"] or "").strip()
    if not title:
        return _failure_result(
            error="title could not be extracted",
            fetch_record_id=capture["fetch_record_id"],
            document_id=capture["document_id"],
        )

    try:
        lede, stored_excerpt, stored_summary = _resolve_text_fields(
            text_policy=text_policy,
            lede=extracted.get("lede"),
            excerpt=excerpt,
            summary=summary,
        )
        created = insert_enhancer_document(
            connection,
            EnhancerCreate(
                source_id=source.id,
                fetch_record_id=capture["fetch_record_id"],
                document_id=capture["document_id"],
                outbound_url=url,
                title=title,
                published_at=published_at_override
                if published_at_override is not None
                else extracted.get("published_at"),
                authors=extracted.get("authors"),
                lede=lede,
                excerpt=stored_excerpt,
                summary=stored_summary,
                text_policy=text_policy,
                category=category,
                chamber=chamber,
                raw_extract={
                    "extractor": "html_article_v1",
                    # Store only non-body metadata keys — never full HTML.
                    "title_source": "override" if title_override else "html",
                },
            ),
        )
    except EnhancerValidationError as exc:
        return _failure_result(
            error=str(exc),
            fetch_record_id=capture["fetch_record_id"],
            document_id=capture["document_id"],
        )

    return EnhancerIngestResult(
        enhancer_id=created.id,
        fetch_record_id=created.fetch_record_id,
        document_id=created.document_id,
        ok=True,
        error=None,
    )


def ingest_enhancer_leaf(
    connection: Connection,
    *,
    source_id: UUID,
    url: str,
    category: EnhancerCategory,
    allowed_hosts: set[str] | frozenset[str] | list[str],
    http_client: httpx.Client,
    minio_client: Minio,
    bucket: str,
    chamber: EnhancerChamber | None = None,
    text_policy: EnhancerTextPolicy = "metadata_only",
    summary: str | None = None,
    excerpt: str | None = None,
    now: datetime | None = None,
) -> EnhancerIngestResult:
    """Fetch allowlisted URL with per-hop SSRF checks, then archive + insert.

    Callers must pass registry hosts from spec 0051 §4.2. Do not derive
    `allowed_hosts` from the leaf URL host.
    """
    hosts = normalize_allowed_hosts(allowed_hosts)
    source = get_source(connection, source_id)
    try:
        _require_approved_source(source)
        response = _follow_redirects_safely(http_client, url, allowed_hosts=hosts)
    except (ValueError, EnhancerValidationError) as exc:
        return _failure_result(error=str(exc))
    except httpx.HTTPError as exc:
        return _failure_result(error=f"http error: {exc}")

    headers = {key.lower(): value for key, value in response.headers.items()}
    return ingest_enhancer_captured(
        connection,
        source,
        url=str(response.url),
        body=response.content,
        headers=headers,
        status_code=response.status_code,
        category=category,
        allowed_hosts=hosts,
        minio_client=minio_client,
        bucket=bucket,
        chamber=chamber,
        text_policy=text_policy,
        summary=summary,
        excerpt=excerpt,
        requested_at=now or now_utc(),
    )
