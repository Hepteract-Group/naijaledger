"""Punch and Vanguard news-leaf ingest (spec 0052)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from html import unescape
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from uuid import UUID
from xml.etree import ElementTree as ET

import httpx
from minio import Minio
from sqlalchemy.engine import Connection

from naijaledger.documents.service import get_document
from naijaledger.enhancers.extract import cap_text, extract_html_article
from naijaledger.enhancers.models import (
    EnhancerCategory,
    EnhancerCreate,
    EnhancerIngestResult,
)
from naijaledger.enhancers.service import (
    EnhancerValidationError,
    _follow_redirects_safely,
    find_latest_enhancer_for_source_url,
    insert_enhancer_document,
)
from naijaledger.enhancers.url_guard import (
    assert_enhancer_url_allowed,
    normalize_allowed_hosts,
)
from naijaledger.fetch.capture import now_utc, persist_fetch_capture
from naijaledger.sources.models import SourceRecord
from naijaledger.sources.service import get_source

NewsOutlet = Literal["punch", "vanguard"]

PUNCH_HOSTS = frozenset({"punchng.com", "www.punchng.com", "rss.punchng.com"})
VANGUARD_HOSTS = frozenset({"vanguardngr.com", "www.vanguardngr.com"})

# Cited discovery leaves (spec 0052 §3.1). Punch business RSS was empty on
# 2026-12-12, so the seed uses latest_news; both remain allowlisted.
PUNCH_SEED_URL = "https://rss.punchng.com/v1/category/latest_news"
VANGUARD_SEED_URL = "https://www.vanguardngr.com/feed/"

_UTM_PREFIX = "utm_"
_DC_CREATOR = "{http://purl.org/dc/elements/1.1/}creator"
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_BLOCKED_MARKERS = (
    "just a moment",
    "cf-browser-verification",
    "subscribe to continue",
    "sign in to read",
    "this content is for subscribers",
    "paywall",
    "page not found",
    "article not found",
)
_CATEGORY_KEYWORDS: tuple[tuple[EnhancerCategory, tuple[str, ...]], ...] = (
    ("loan", ("loan", "borrowing", "debt relief", "external debt")),
    ("budget", ("budget", "appropriation", "fiscal")),
    (
        "procurement",
        (
            "procurement",
            "tender",
            "tenders",
            "contract",
            "contracts",
            "contractor",
            "contractors",
            "award",
            "awards",
        ),
    ),
    ("oversight", ("oversight", "probe", "hearing", "audit", "pac")),
)


class NewsExtractError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class NewsOutletConfig:
    outlet: NewsOutlet
    seed_url: str
    allowed_hosts: frozenset[str]
    source_name: str


@dataclass(frozen=True, slots=True)
class RssItem:
    title: str
    link: str
    published_at: datetime | None
    description: str | None
    authors: list[str] | None


OUTLETS: dict[NewsOutlet, NewsOutletConfig] = {
    "punch": NewsOutletConfig(
        outlet="punch",
        seed_url=PUNCH_SEED_URL,
        allowed_hosts=PUNCH_HOSTS,
        source_name="Punch Newspapers (Stories enhancer)",
    ),
    "vanguard": NewsOutletConfig(
        outlet="vanguard",
        seed_url=VANGUARD_SEED_URL,
        allowed_hosts=VANGUARD_HOSTS,
        source_name="Vanguard Newspapers (Stories enhancer)",
    ),
}


def canonical_article_url(url: str) -> str:
    """Drop tracking query params; keep the public article path."""
    parsed = urlparse(url.strip())
    kept = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith(_UTM_PREFIX)
    ]
    return urlunparse(
        (
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            "",
            urlencode(kept),
            "",
        )
    )


def _strip_tags(fragment: str) -> str:
    return unescape(_WS_RE.sub(" ", _TAG_RE.sub(" ", fragment))).strip()


def _parse_rss_date(raw: str | None) -> datetime | None:
    if not raw or not raw.strip():
        return None
    try:
        parsed = parsedate_to_datetime(raw.strip())
    except (TypeError, ValueError, IndexError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed


def parse_rss_items(xml: bytes | str) -> list[RssItem]:
    text = xml.decode("utf-8", errors="replace") if isinstance(xml, bytes) else xml
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise NewsExtractError(f"RSS parse failed: {exc}") from exc
    items: list[RssItem] = []
    for node in root.findall("./channel/item"):
        title = (node.findtext("title") or "").strip()
        link = (node.findtext("link") or "").strip()
        if not title or not link:
            continue
        creator = (node.findtext(_DC_CREATOR) or "").strip()
        description_raw = node.findtext("description")
        description = _strip_tags(description_raw) if description_raw else None
        items.append(
            RssItem(
                title=title,
                link=link,
                published_at=_parse_rss_date(node.findtext("pubDate")),
                description=description or None,
                authors=[creator] if creator else None,
            )
        )
    return items


def article_url_is_allowed(url: str, *, allowed_hosts: frozenset[str]) -> bool:
    try:
        assert_enhancer_url_allowed(url, allowed_hosts=allowed_hosts)
    except ValueError:
        return False
    return True


def _keyword_matches(haystack: str, keyword: str) -> bool:
    pattern = rf"(?<!\w){re.escape(keyword.lower())}(?!\w)"
    return re.search(pattern, haystack) is not None


def category_from_text(text: str) -> EnhancerCategory | None:
    haystack = text.lower()
    for category, keywords in _CATEGORY_KEYWORDS:
        if any(_keyword_matches(haystack, keyword) for keyword in keywords):
            return category
    return None


def pick_rss_item(
    items: list[RssItem],
    *,
    allowed_hosts: frozenset[str],
) -> RssItem | None:
    """First allowlisted item whose title or description matches a Stories keyword."""
    for item in items:
        if not article_url_is_allowed(item.link, allowed_hosts=allowed_hosts):
            continue
        blob = f"{item.title} {item.description or ''}"
        if category_from_text(blob) is not None:
            return item
    return None


def looks_like_blocked_article(html: bytes | str) -> bool:
    text = html.decode("utf-8", errors="replace") if isinstance(html, bytes) else html
    lowered = text.lower()
    return any(marker in lowered for marker in _BLOCKED_MARKERS)


def extract_news_article_html(
    html: bytes | str,
    *,
    outbound_url: str,
    rss_item: RssItem | None = None,
) -> dict[str, object]:
    """Title/date/lede extract. Never invents missing fields."""
    if looks_like_blocked_article(html):
        raise NewsExtractError("paywall_or_challenge")
    extracted = extract_html_article(html, outbound_url=outbound_url)
    title = str(extracted.get("title") or "").strip()
    if not title and rss_item is not None:
        title = rss_item.title
    published_at = extracted.get("published_at")
    if published_at is None and rss_item is not None:
        published_at = rss_item.published_at
    authors = extracted.get("authors")
    if not authors and rss_item is not None:
        authors = rss_item.authors
    lede = extracted.get("lede")
    if not lede and rss_item is not None:
        lede = cap_text(rss_item.description)
    return {
        "outbound_url": outbound_url,
        "title": title,
        "lede": lede,
        "published_at": published_at,
        "authors": authors,
    }


def _failure(
    error: str,
    *,
    fetch_record_id: UUID | None = None,
    document_id: UUID | None = None,
) -> EnhancerIngestResult:
    return {
        "enhancer_id": None,
        "fetch_record_id": fetch_record_id,
        "document_id": document_id,
        "ok": False,
        "error": error,
    }


def ingest_news_article_captured(
    connection: Connection,
    source: SourceRecord,
    *,
    url: str,
    body: bytes,
    headers: dict[str, str] | None,
    status_code: int,
    allowed_hosts: frozenset[str],
    minio_client: Minio,
    bucket: str,
    rss_item: RssItem | None = None,
    requested_at: datetime | None = None,
) -> EnhancerIngestResult:
    """Archive article HTML, then insert enhancer under metadata_only."""
    hosts = normalize_allowed_hosts(allowed_hosts)
    canonical = canonical_article_url(url)
    try:
        if source.status != "approved":
            raise EnhancerValidationError(
                f"source {source.id} is not approved (status={source.status!r})"
            )
        assert_enhancer_url_allowed(canonical, allowed_hosts=hosts)
    except (ValueError, EnhancerValidationError) as exc:
        return _failure(str(exc))

    capture = persist_fetch_capture(
        connection,
        source,
        url=canonical,
        requested_at=requested_at or now_utc(),
        status_code=status_code,
        body=body,
        headers=headers,
        error=None,
        minio_client=minio_client,
        bucket=bucket,
        document_title=rss_item.title if rss_item is not None else None,
    )
    if not capture["ok"] or capture["document_id"] is None:
        return _failure(
            "fetch capture failed or missing document_id",
            fetch_record_id=capture["fetch_record_id"],
        )

    if status_code < 200 or status_code >= 400:
        return _failure(
            f"article fetch status {status_code}",
            fetch_record_id=capture["fetch_record_id"],
            document_id=capture["document_id"],
        )

    try:
        extracted = extract_news_article_html(
            body,
            outbound_url=canonical,
            rss_item=rss_item,
        )
    except NewsExtractError as exc:
        return _failure(
            str(exc),
            fetch_record_id=capture["fetch_record_id"],
            document_id=capture["document_id"],
        )

    title = str(extracted.get("title") or "").strip()
    if not title:
        return _failure(
            "title could not be extracted",
            fetch_record_id=capture["fetch_record_id"],
            document_id=capture["document_id"],
        )
    lede = extracted.get("lede")
    authors = extracted.get("authors")
    published_at = extracted.get("published_at")
    blob = f"{title} {lede or ''} {rss_item.description if rss_item else ''}"
    category = category_from_text(blob)
    if category is None:
        return _failure(
            "article text has no budget, loan, procurement, or oversight keyword",
            fetch_record_id=capture["fetch_record_id"],
            document_id=capture["document_id"],
        )
    existing = find_latest_enhancer_for_source_url(
        connection,
        source_id=source.id,
        outbound_url=canonical,
    )
    if existing is not None:
        archived = get_document(connection, capture["document_id"])
        previous = get_document(connection, existing.document_id)
        if previous.sha256 == archived.sha256:
            return {
                "enhancer_id": existing.id,
                "fetch_record_id": capture["fetch_record_id"],
                "document_id": capture["document_id"],
                "ok": True,
                "error": None,
            }
    try:
        created = insert_enhancer_document(
            connection,
            EnhancerCreate(
                source_id=source.id,
                fetch_record_id=capture["fetch_record_id"],
                document_id=capture["document_id"],
                outbound_url=canonical,
                title=title,
                published_at=published_at if isinstance(published_at, datetime) else None,
                authors=authors if isinstance(authors, list) else None,
                lede=cap_text(lede if isinstance(lede, str) else None),
                excerpt=None,
                summary=None,
                text_policy="metadata_only",
                category=category,
                chamber=None,
                raw_extract={
                    "extractor": "news_article_v1",
                    "outlet_host": urlparse(canonical).hostname,
                },
            ),
        )
    except EnhancerValidationError as exc:
        return _failure(
            str(exc),
            fetch_record_id=capture["fetch_record_id"],
            document_id=capture["document_id"],
        )
    return {
        "enhancer_id": created.id,
        "fetch_record_id": created.fetch_record_id,
        "document_id": created.document_id,
        "ok": True,
        "error": None,
    }


def ingest_news_from_rss_captured(
    connection: Connection,
    source: SourceRecord,
    *,
    rss_url: str,
    rss_body: bytes,
    article_url: str,
    article_body: bytes,
    allowed_hosts: frozenset[str],
    minio_client: Minio,
    bucket: str,
    article_status: int = 200,
    requested_at: datetime | None = None,
) -> EnhancerIngestResult:
    """Archive RSS, require the article link to come from that feed, then archive the article."""
    hosts = normalize_allowed_hosts(allowed_hosts)
    if source.status != "approved":
        return _failure(f"source {source.id} is not approved (status={source.status!r})")
    try:
        assert_enhancer_url_allowed(rss_url, allowed_hosts=hosts)
    except ValueError as exc:
        return _failure(str(exc))

    rss_capture = persist_fetch_capture(
        connection,
        source,
        url=rss_url,
        requested_at=requested_at or now_utc(),
        status_code=200,
        body=rss_body,
        headers={"content-type": "application/rss+xml"},
        error=None,
        minio_client=minio_client,
        bucket=bucket,
        document_title=None,
    )
    if not rss_capture["ok"]:
        return _failure(
            "RSS archive failed",
            fetch_record_id=rss_capture["fetch_record_id"],
        )

    try:
        items = parse_rss_items(rss_body)
    except NewsExtractError as exc:
        return _failure(str(exc), fetch_record_id=rss_capture["fetch_record_id"])

    canonical = canonical_article_url(article_url)
    matched = next(
        (
            item
            for item in items
            if canonical_article_url(item.link) == canonical
            or item.link.strip() == article_url.strip()
        ),
        None,
    )
    if matched is None:
        return _failure(
            "article URL is not an item link from the archived RSS",
            fetch_record_id=rss_capture["fetch_record_id"],
        )
    if not article_url_is_allowed(matched.link, allowed_hosts=hosts):
        return _failure(
            f"RSS item link is not allowlisted: {matched.link}",
            fetch_record_id=rss_capture["fetch_record_id"],
        )

    return ingest_news_article_captured(
        connection,
        source,
        url=matched.link,
        body=article_body,
        headers={"content-type": "text/html"},
        status_code=article_status,
        allowed_hosts=hosts,
        minio_client=minio_client,
        bucket=bucket,
        rss_item=matched,
        requested_at=requested_at,
    )


def ingest_punch_or_vanguard_article(
    connection: Connection,
    *,
    source_id: UUID,
    outlet: NewsOutlet,
    http_client: httpx.Client,
    minio_client: Minio,
    bucket: str,
    now: datetime | None = None,
) -> EnhancerIngestResult:
    """Live discovery: archive RSS, pick an allowlisted item, archive the article."""
    config = OUTLETS[outlet]
    source = get_source(connection, source_id)
    hosts = config.allowed_hosts
    requested_at = now or now_utc()
    if source.status != "approved":
        return _failure(f"source {source.id} is not approved (status={source.status!r})")
    if source.url != config.seed_url:
        return _failure(
            f"source url {source.url!r} does not match {outlet} seed {config.seed_url!r}"
        )
    try:
        rss_response = _follow_redirects_safely(
            http_client,
            config.seed_url,
            allowed_hosts=hosts,
        )
    except (ValueError, httpx.HTTPError) as exc:
        return _failure(str(exc))

    rss_capture = persist_fetch_capture(
        connection,
        source,
        url=str(rss_response.url),
        requested_at=requested_at,
        status_code=rss_response.status_code,
        body=rss_response.content,
        headers={key.lower(): value for key, value in rss_response.headers.items()},
        error=None,
        minio_client=minio_client,
        bucket=bucket,
        document_title=None,
    )
    if not rss_capture["ok"]:
        return _failure("RSS archive failed", fetch_record_id=rss_capture["fetch_record_id"])

    try:
        items = parse_rss_items(rss_response.content)
    except NewsExtractError as exc:
        return _failure(str(exc), fetch_record_id=rss_capture["fetch_record_id"])

    item = pick_rss_item(items, allowed_hosts=hosts)
    if item is None:
        return _failure(
            "no allowlisted article link in archived RSS",
            fetch_record_id=rss_capture["fetch_record_id"],
        )

    try:
        article_response = _follow_redirects_safely(
            http_client,
            item.link,
            allowed_hosts=hosts,
        )
    except (ValueError, httpx.HTTPError) as exc:
        return _failure(str(exc), fetch_record_id=rss_capture["fetch_record_id"])

    return ingest_news_article_captured(
        connection,
        source,
        url=str(article_response.url),
        body=article_response.content,
        headers={key.lower(): value for key, value in article_response.headers.items()},
        status_code=article_response.status_code,
        allowed_hosts=hosts,
        minio_client=minio_client,
        bucket=bucket,
        rss_item=item,
        requested_at=requested_at,
    )
