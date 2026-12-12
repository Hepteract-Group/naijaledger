"""HTML extract helpers for Stories enhancers (spec 0051 / 0052)."""

from __future__ import annotations

import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from html import unescape
from typing import Any

from naijaledger.enhancers.models import EXCERPT_MAX_CHARS

_TITLE_RE = re.compile(
    r"<title[^>]*>(.*?)</title>",
    re.IGNORECASE | re.DOTALL,
)
_OG_TITLE_RE = re.compile(
    r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_META_DESC_RE = re.compile(
    r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_OG_DESC_RE = re.compile(
    r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_TIME_RE = re.compile(
    r"<time[^>]+datetime=[\"']([^\"']+)[\"']",
    re.IGNORECASE,
)
_ARTICLE_PUBLISHED_RE = re.compile(
    r'<meta[^>]+property=["\']article:published_time["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_AUTHOR_META_RE = re.compile(
    r'<meta[^>]+name=["\']author["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_ARTICLE_AUTHOR_RE = re.compile(
    r'<meta[^>]+property=["\']article:author["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_REL_AUTHOR_RE = re.compile(
    r'<a[^>]+rel=["\']author["\'][^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_P_RE = re.compile(r"<p[^>]*>(.*?)</p>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def cap_text(value: str | None, *, max_chars: int = EXCERPT_MAX_CHARS) -> str | None:
    if value is None:
        return None
    cleaned = _WS_RE.sub(" ", value).strip()
    if not cleaned:
        return None
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[:max_chars].rstrip()


def _strip_tags(html_fragment: str) -> str:
    return unescape(_TAG_RE.sub(" ", html_fragment))


def _aware_or_none(parsed: datetime | None) -> datetime | None:
    if parsed is None or parsed.tzinfo is None:
        return None
    return parsed


def _parse_published_at(raw: str | None) -> datetime | None:
    if not raw:
        return None
    text = raw.strip()
    try:
        if text.endswith("Z"):
            return _aware_or_none(datetime.fromisoformat(text.replace("Z", "+00:00")))
        return _aware_or_none(datetime.fromisoformat(text))
    except ValueError:
        pass
    try:
        return _aware_or_none(parsedate_to_datetime(text))
    except (TypeError, ValueError, IndexError):
        return None


def extract_html_article(
    html: bytes | str,
    *,
    outbound_url: str,
) -> dict[str, Any]:
    """Deterministic title/lede/date extract — never invents missing fields."""
    text = html.decode("utf-8", errors="replace") if isinstance(html, bytes) else html

    title: str | None = None
    og = _OG_TITLE_RE.search(text)
    if og:
        title = unescape(og.group(1)).strip()
    if not title:
        match = _TITLE_RE.search(text)
        if match:
            title = _strip_tags(match.group(1)).strip()

    lede: str | None = None
    for pattern in (_META_DESC_RE, _OG_DESC_RE):
        found = pattern.search(text)
        if found:
            lede = unescape(found.group(1)).strip()
            break
    if not lede:
        paragraph = _P_RE.search(text)
        if paragraph:
            lede = _strip_tags(paragraph.group(1)).strip()

    published_at: datetime | None = None
    time_match = _TIME_RE.search(text)
    if time_match:
        published_at = _parse_published_at(time_match.group(1))
    if published_at is None:
        published_meta = _ARTICLE_PUBLISHED_RE.search(text)
        if published_meta:
            published_at = _parse_published_at(published_meta.group(1))

    authors: list[str] | None = None
    for pattern in (_AUTHOR_META_RE, _ARTICLE_AUTHOR_RE):
        found = pattern.search(text)
        if found:
            name = unescape(found.group(1)).strip()
            if name:
                authors = [name]
                break
    if authors is None:
        rel = _REL_AUTHOR_RE.search(text)
        if rel:
            name = _strip_tags(rel.group(1)).strip()
            if name:
                authors = [name]

    return {
        "outbound_url": outbound_url,
        "title": title or "",
        "lede": cap_text(lede),
        "published_at": published_at,
        "authors": authors,
    }
