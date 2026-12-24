"""NASS Senate/House loan and budget enhancers (spec 0053)."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from html import unescape
from typing import Any, TypedDict
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
from minio import Minio
from sqlalchemy.engine import Connection

from naijaledger.documents.service import get_document
from naijaledger.enhancers.extract import cap_text
from naijaledger.enhancers.models import (
    EnhancerCategory,
    EnhancerChamber,
    EnhancerCreate,
    EnhancerIngestResult,
    EnhancerTextPolicy,
)
from naijaledger.enhancers.narrative import enqueue_enhancer_review_if_needed
from naijaledger.enhancers.service import (
    EnhancerValidationError,
    _failure_result,
    _follow_redirects_safely,
    _require_approved_source,
    _resolve_text_fields,
    find_latest_enhancer_for_source_url,
    insert_enhancer_document,
)
from naijaledger.enhancers.url_guard import (
    assert_enhancer_url_allowed,
    normalize_allowed_hosts,
)
from naijaledger.extract.parsers_pdf import parse_pdf
from naijaledger.extract.pipeline import extract_document, persist_outcome
from naijaledger.fetch.capture import FetchCaptureResult, now_utc, persist_fetch_capture
from naijaledger.fetch.service import get_fetch_record
from naijaledger.seeds.catalog import NASS_SEED_ADDED_BY
from naijaledger.sources.models import SourceRecord
from naijaledger.sources.service import get_source

NASS_ALLOWED_HOSTS = frozenset({"nass.gov.ng", "www.nass.gov.ng"})
# Civil dates with no clock time are stored at noon Africa/Lagos (spec 0053).
_LAGOS = ZoneInfo("Africa/Lagos")
_MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}
_ENTRY_TITLE_RE = re.compile(
    r'<div class="entry-title">\s*<h2>(.*?)</h2>',
    re.IGNORECASE | re.DOTALL,
)
_BYLINE_RE = re.compile(
    r'icon-calendar3"></i>\s*(\d{1,2}/\d{1,2}/\d{4})',
    re.IGNORECASE,
)
_PRINTED_DATE_RE = re.compile(
    r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)?,?\s*"
    r"(\d{1,2})\s*(?:st|nd|rd|th)?\s+"
    r"(January|February|March|April|May|June|July|August|September|"
    r"October|November|December),?\s+(\d{4})",
    re.IGNORECASE,
)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_AMOUNT_KEYS = ("amount", "vote_count", "loan_total", "budget_total")
logger = logging.getLogger("naijaledger.enhancers.nass")


class NassExtract(TypedDict):
    outbound_url: str
    title: str
    lede: str | None
    excerpt: str | None
    published_at: datetime | None
    chamber_label: str | None
    page: int | None
    region: dict[str, Any] | None


def lagos_noon(year: int, month: int, day: int) -> datetime:
    """Store a date-only civil day at 12:00 Africa/Lagos."""
    return datetime(year, month, day, 12, 0, tzinfo=_LAGOS)


# Windows-1252 bytes 0x80-0x9F, including the undefined slots the portal kept as C1 controls.
_CP1252_FROM_UNICODE = {
    "\u20ac": 0x80,
    "\u201a": 0x82,
    "\u0192": 0x83,
    "\u201e": 0x84,
    "\u2026": 0x85,
    "\u2020": 0x86,
    "\u2021": 0x87,
    "\u02c6": 0x88,
    "\u2030": 0x89,
    "\u0160": 0x8A,
    "\u2039": 0x8B,
    "\u0152": 0x8C,
    "\u017d": 0x8E,
    "\u2018": 0x91,
    "\u2019": 0x92,
    "\u201c": 0x93,
    "\u201d": 0x94,
    "\u2022": 0x95,
    "\u2013": 0x96,
    "\u2014": 0x97,
    "\u02dc": 0x98,
    "\u2122": 0x99,
    "\u0161": 0x9A,
    "\u203a": 0x9B,
    "\u0153": 0x9C,
    "\u017e": 0x9E,
    "\u0178": 0x9F,
}


def _mojibake_bytes(text: str) -> bytes | None:
    raw = bytearray()
    for char in text:
        code = ord(char)
        if code <= 0xFF:
            raw.append(code)
            continue
        mapped = _CP1252_FROM_UNICODE.get(char)
        if mapped is None:
            return None
        raw.append(mapped)
    return bytes(raw)


def repair_portal_mojibake(text: str) -> str:
    """Undo UTF-8 bytes that the portal stored as Windows-1252 text."""
    raw = _mojibake_bytes(text)
    if raw is None:
        return text
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return text


def _clean(text: str) -> str:
    cleaned = _WS_RE.sub(" ", unescape(_TAG_RE.sub(" ", text))).strip()
    return repair_portal_mojibake(cleaned)


def parse_printed_date(text: str) -> datetime | None:
    """Return the first printed calendar date. Never reads PDF metadata."""
    match = _PRINTED_DATE_RE.search(text)
    if not match:
        return None
    day = int(match.group(1))
    month = _MONTHS[match.group(2).lower()]
    year = int(match.group(3))
    try:
        return lagos_noon(year, month, day)
    except ValueError:
        return None


def parse_byline_date(raw: str) -> datetime | None:
    parts = raw.strip().split("/")
    if len(parts) != 3:
        return None
    try:
        day, month, year = (int(part) for part in parts)
        return lagos_noon(year, month, day)
    except ValueError:
        return None


def _chamber_label(text: str) -> str | None:
    lowered = text.lower()
    if "house of representatives" in lowered:
        return "house"
    if "senate of the federal republic" in lowered or re.search(r"\bsenate\b", lowered):
        return "senate"
    return None


def extract_nass_news_html(html: bytes, *, outbound_url: str) -> NassExtract:
    """Title from the news heading; date from the byline, else a printed body date."""
    text = html.decode("utf-8", errors="replace")
    title_match = _ENTRY_TITLE_RE.search(text)
    title = _clean(title_match.group(1)) if title_match else ""
    byline = _BYLINE_RE.search(text)
    published_at = parse_byline_date(byline.group(1)) if byline else None
    if published_at is None:
        published_at = parse_printed_date(_clean(text))
    paragraph = re.search(
        r'<div class="entry-content[^"]*"[^>]*>(.*?)</div>',
        text,
        re.IGNORECASE | re.DOTALL,
    )
    body = _clean(paragraph.group(1)) if paragraph else ""
    lede = cap_text(body) if body else None
    excerpt = cap_text(title) if title and len(title) <= 400 else None
    return {
        "outbound_url": outbound_url,
        "title": title,
        "lede": lede,
        "excerpt": excerpt,
        "published_at": published_at,
        "chamber_label": _chamber_label(f"{title} {body[:800]}"),
        "page": None,
        "region": None,
    }


def _block_text(block: Mapping[str, Any]) -> str:
    payload = block.get("payload") or {}
    if not isinstance(payload, Mapping):
        return ""
    raw = payload.get("text") or payload.get("content") or ""
    return str(raw).strip()


def extract_nass_votes_from_blocks(
    blocks: Sequence[Mapping[str, Any]],
    *,
    outbound_url: str,
) -> NassExtract:
    """Title and published_at from printed block text. Ignores PDF metadata."""
    lines: list[tuple[int | None, dict[str, Any] | None, str]] = []
    for block in blocks:
        text = repair_portal_mojibake(_block_text(block))
        if text:
            lines.append((block.get("page"), block.get("region"), text))
    joined = "\n".join(item[2] for item in lines)
    title = ""
    title_page: int | None = None
    title_region: dict[str, Any] | None = None
    for page, region, text in lines:
        lowered = text.lower()
        if "votes and proceedings" in lowered or "order paper" in lowered:
            title = text
            title_page = page
            title_region = region if isinstance(region, dict) else None
            break
    if not title and lines:
        title = lines[0][2]
        title_page = lines[0][0]
        title_region = lines[0][1] if isinstance(lines[0][1], dict) else None
    chamber = None
    head = " ".join(item[2] for item in lines[:12])
    if "house of representatives" in head.lower():
        chamber = "house"
        if title:
            title = f"House of Representatives — {title}"
    elif "senate" in head.lower():
        chamber = "senate"
        if title and "senate" not in title.lower():
            title = f"Senate — {title}"
    published_at = parse_printed_date(joined)
    excerpt_source = next(
        (text for _page, _region, text in lines if "votes and proceedings" in text.lower()),
        title,
    )
    return {
        "outbound_url": outbound_url,
        "title": title,
        "lede": cap_text(excerpt_source),
        "excerpt": cap_text(excerpt_source),
        "published_at": published_at,
        "chamber_label": chamber,
        "page": title_page,
        "region": title_region,
    }


def extract_nass_votes_pdf(
    pdf_bytes: bytes,
    *,
    outbound_url: str,
    parse: Any = None,
) -> NassExtract:
    """Title and published_at from printed PDF text only.

    `parse` defaults to Docling `parse_pdf`. PDF /CreationDate is ignored.
    """
    parser = parse or parse_pdf
    outcome = parser(pdf_bytes, content_type="application/pdf", content_type_conf=0.99)
    blocks = list(outcome.get("blocks") or [])
    return extract_nass_votes_from_blocks(blocks, outbound_url=outbound_url)


def _raw_extract(extracted: NassExtract, *, extractor: str) -> dict[str, Any]:
    """Citation metadata only. Amount and vote fields stay absent when not stored."""
    payload: dict[str, Any] = {
        "extractor": extractor,
        "chamber_label": extracted["chamber_label"],
        "page": extracted["page"],
    }
    for key in _AMOUNT_KEYS:
        payload.pop(key, None)
    return payload


def ingest_nass_enhancer_captured(
    connection: Connection,
    source: SourceRecord,
    *,
    url: str,
    body: bytes,
    headers: dict[str, str] | None,
    status_code: int,
    category: EnhancerCategory,
    chamber: EnhancerChamber,
    minio_client: Minio,
    bucket: str,
    allowed_hosts: set[str] | frozenset[str] | list[str] | None = None,
    text_policy: EnhancerTextPolicy = "excerpt",
    summary: str | None = None,
    requested_at: datetime | None = None,
    parse_pdf_fn: Any = None,
) -> EnhancerIngestResult:
    """Archive first, then extract. Never loads finance tables."""
    hosts = normalize_allowed_hosts(allowed_hosts or NASS_ALLOWED_HOSTS)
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
    )
    if not capture["ok"] or capture["document_id"] is None:
        return _failure_result(
            error="fetch capture failed or missing document_id",
            fetch_record_id=capture["fetch_record_id"],
        )

    # Compare the archived hash before extract. Same bytes at the same public
    # URL reuse the latest enhancer and must not append another extraction.
    archived = get_document(connection, capture["document_id"])
    existing = find_latest_enhancer_for_source_url(
        connection,
        source_id=source.id,
        outbound_url=url,
    )
    if existing is not None:
        previous = get_document(connection, existing.document_id)
        if previous.sha256 == archived.sha256:
            logger.info(
                "NASS ingest enhancer %s extract=skipped hash_match=true",
                existing.id,
            )
            return EnhancerIngestResult(
                enhancer_id=existing.id,
                fetch_record_id=capture["fetch_record_id"],
                document_id=capture["document_id"],
                ok=True,
                error=None,
            )

    is_pdf = body.startswith(b"%PDF")
    if is_pdf:
        document = archived
        if parse_pdf_fn is None:
            outcome = extract_document(document, body, enable_pass2=False)
        else:
            outcome = parse_pdf_fn(
                body,
                content_type="application/pdf",
                content_type_conf=0.99,
            )
        persist_outcome(connection, document_id=document.id, outcome=outcome)
        extracted = extract_nass_votes_from_blocks(
            outcome.get("blocks") or [],
            outbound_url=url,
        )
        extractor = "nass_votes_pdf_v1"
    else:
        extracted = extract_nass_news_html(body, outbound_url=url)
        extractor = "nass_news_html_v1"

    title = extracted["title"].strip()
    if not title:
        return _failure_result(
            error="title could not be extracted",
            fetch_record_id=capture["fetch_record_id"],
            document_id=capture["document_id"],
        )
    label = extracted["chamber_label"]
    if label is not None and label != chamber:
        return _failure_result(
            error=f"extracted chamber {label!r} does not match source chamber {chamber!r}",
            fetch_record_id=capture["fetch_record_id"],
            document_id=capture["document_id"],
        )

    excerpt = extracted["excerpt"] if text_policy == "excerpt" else None
    try:
        lede, stored_excerpt, stored_summary = _resolve_text_fields(
            text_policy=text_policy,
            lede=extracted["lede"],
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
                published_at=extracted["published_at"],
                lede=lede,
                excerpt=stored_excerpt,
                summary=stored_summary,
                text_policy=text_policy,
                category=category,
                chamber=chamber,
                raw_extract=_raw_extract(extracted, extractor=extractor),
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


def chamber_for_source_name(name: str) -> EnhancerChamber:
    lowered = name.lower()
    if "house" in lowered:
        return "house"
    if "senate" in lowered:
        return "senate"
    raise EnhancerValidationError(f"cannot infer NASS chamber from source name {name!r}")


def ingest_nass_enhancer_leaf(
    connection: Connection,
    *,
    source_id: UUID,
    url: str,
    category: EnhancerCategory,
    http_client: httpx.Client,
    minio_client: Minio,
    bucket: str,
    text_policy: EnhancerTextPolicy = "excerpt",
    now: datetime | None = None,
) -> EnhancerIngestResult:
    """Fetch with per-hop NASS allowlist checks, then archive and extract."""
    hosts = normalize_allowed_hosts(NASS_ALLOWED_HOSTS)
    source = get_source(connection, source_id)
    try:
        _require_approved_source(source)
        response = _follow_redirects_safely(http_client, url, allowed_hosts=hosts)
    except (ValueError, EnhancerValidationError) as exc:
        return _failure_result(error=str(exc))
    except httpx.HTTPError as exc:
        return _failure_result(error=f"http error: {exc}")

    headers = {key.lower(): value for key, value in response.headers.items()}
    chamber = chamber_for_source_name(source.name)
    return ingest_nass_enhancer_captured(
        connection,
        source,
        url=str(response.url),
        body=response.content,
        headers=headers,
        status_code=response.status_code,
        category=category,
        chamber=chamber,
        minio_client=minio_client,
        bucket=bucket,
        allowed_hosts=hosts,
        text_policy=text_policy,
        requested_at=now or now_utc(),
    )


def fetch_nass_enhancer_source(
    connection: Connection,
    source: SourceRecord,
    *,
    http_client: httpx.Client,
    minio_client: Minio,
    bucket: str,
    requested_at: datetime | None = None,
) -> FetchCaptureResult:
    """Due-fetch path for NASS enhancer seeds: archive, extract, enqueue review."""
    if source.added_by != NASS_SEED_ADDED_BY:
        msg = f"not a NASS enhancer seed: {source.added_by!r}"
        raise ValueError(msg)
    result = ingest_nass_enhancer_leaf(
        connection,
        source_id=source.id,
        url=source.url,
        category="loan",
        http_client=http_client,
        minio_client=minio_client,
        bucket=bucket,
        now=requested_at,
    )
    if result["ok"] and result["enhancer_id"] is not None:
        enqueued = enqueue_enhancer_review_if_needed(connection, result["enhancer_id"])
        logger.info(
            "NASS fetch enhancer %s review_enqueue=%s",
            result["enhancer_id"],
            "enqueued" if enqueued else "skipped",
        )
    if result["fetch_record_id"] is None:
        msg = result["error"] or "NASS enhancer fetch failed before archive"
        raise ValueError(msg)
    record = get_fetch_record(connection, result["fetch_record_id"])
    return FetchCaptureResult(
        fetch_record_id=record.id,
        ok=result["ok"] and record.ok,
        archive_key=record.archive_key,
        content_hash=record.sha256,
        document_id=result["document_id"],
    )


def ingest_nass_source_leaf(
    connection: Connection,
    *,
    source_id: UUID,
    url: str,
    category: EnhancerCategory,
    body: bytes,
    headers: dict[str, str] | None,
    status_code: int,
    minio_client: Minio,
    bucket: str,
    text_policy: EnhancerTextPolicy = "excerpt",
) -> EnhancerIngestResult:
    source = get_source(connection, source_id)
    chamber = chamber_for_source_name(source.name)
    return ingest_nass_enhancer_captured(
        connection,
        source,
        url=url,
        body=body,
        headers=headers,
        status_code=status_code,
        category=category,
        chamber=chamber,
        minio_client=minio_client,
        bucket=bucket,
        text_policy=text_policy,
    )
