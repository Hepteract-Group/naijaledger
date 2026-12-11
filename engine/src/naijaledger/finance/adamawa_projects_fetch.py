"""Paginated Adamawa projects list fetch (spec 0050 / #190).

List page ``/projects?page=N`` returns HTML cards (9 per page; 659 results /
74 pages probed 2026-12-11). Seed URL is page 1; this helper walks pages,
archives concatenated card HTML, and routes through
``adamawa_html_to_ocds_package``. Detail pages are out of scope for v1.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import UTC, datetime
from typing import Any

import httpx
from minio import Minio
from sqlalchemy.engine import Connection

from naijaledger.config import Settings, load_settings
from naijaledger.fetch.capture import FetchCaptureResult, persist_fetch_capture
from naijaledger.finance.adapters import ADAMAWA_URL
from naijaledger.http.client import create_http_client
from naijaledger.sources.models import SourceRecord

logger = logging.getLogger("naijaledger.finance.adamawa_projects_fetch")

_USER_AGENT = "NaijaLedger/0.1 (+https://github.com/Hepteract-Group/naijaledger; civic research)"
_PAGE_DELAY_S = 1.0
_MAX_PAGES_HARD_CAP = 500
_CARD = re.compile(
    r'<div class="card card-hover h-100 border-0">[\s\S]*?</div>\s*</div>\s*</div>\s*</div>',
    re.IGNORECASE,
)
_OCID_IN_HREF = re.compile(
    r'/projects/(ocds-adamawa-[^"\'/]+)',
    re.IGNORECASE,
)


def projects_page_url(page: int) -> str:
    if page <= 1:
        return ADAMAWA_URL.rstrip("/")
    return f"{ADAMAWA_URL.rstrip('/')}?page={page}"


def extract_card_html_chunks(html: str) -> list[str]:
    return _CARD.findall(html)


def extract_page_ocids(html: str) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for match in _OCID_IN_HREF.finditer(html):
        ocid = match.group(1).strip()
        if ocid not in seen:
            seen.add(ocid)
            ordered.append(ocid)
    return ordered


def build_combined_projects_html(card_chunks: list[str]) -> bytes:
    body = "\n".join(card_chunks)
    doc = (
        "<!DOCTYPE html><html><head><title>Adamawa projects (combined)</title></head>"
        f"<body><!-- paginated combine from {ADAMAWA_URL} -->"
        f'<div class="row">{body}</div></body></html>'
    )
    return doc.encode("utf-8")


def fetch_adamawa_projects_pages(
    http_client: httpx.Client,
    *,
    max_pages: int | None = None,
    page_delay_s: float = _PAGE_DELAY_S,
) -> tuple[bytes, dict[str, Any]]:
    """GET successive list pages; return combined HTML + meta.

    Meta includes ``stop_reason``:
    - ``no_new_ocids`` — clean end of crawl
    - ``http_error`` — a later page returned HTTP ≥400 (partial)
    - ``card_href_mismatch`` — href OCIDs exceeded extractable cards (partial)
    - ``max_pages`` — hit the page cap
    """
    all_cards: list[str] = []
    seen_ocids: set[str] = set()
    pages_fetched = 0
    page_limit = max_pages if max_pages is not None else _MAX_PAGES_HARD_CAP
    last_status = 200
    stop_reason = "max_pages"

    for page in range(1, page_limit + 1):
        url = projects_page_url(page)
        response = http_client.get(
            url,
            headers={"User-Agent": _USER_AGENT, "Accept": "text/html"},
            follow_redirects=True,
        )
        last_status = response.status_code
        if response.status_code >= 400:
            logger.warning("Adamawa page %s HTTP %s — stopping", page, response.status_code)
            stop_reason = "http_error"
            break
        html = response.text
        ocids = extract_page_ocids(html)
        cards = extract_card_html_chunks(html)
        new_ocids = [ocid for ocid in ocids if ocid not in seen_ocids]
        if not new_ocids:
            logger.info("Adamawa page %s produced no new OCIDs — stopping", page)
            stop_reason = "no_new_ocids"
            break
        if len(cards) < len(new_ocids):
            # Count href OCIDs as seen only when we also archive matching cards.
            logger.warning(
                "Adamawa page %s: %s new OCIDs but %s cards — stopping as partial",
                page,
                len(new_ocids),
                len(cards),
            )
            stop_reason = "card_href_mismatch"
            break
        for ocid in new_ocids:
            seen_ocids.add(ocid)
        all_cards.extend(cards)
        pages_fetched = page
        logger.info(
            "Adamawa page %s: %s new OCIDs (total %s)",
            page,
            len(new_ocids),
            len(seen_ocids),
        )
        if page < page_limit:
            time.sleep(page_delay_s)
    else:
        stop_reason = "max_pages"

    combined = build_combined_projects_html(all_cards)
    meta = {
        "pages_fetched": pages_fetched,
        "card_count": len(all_cards),
        "ocid_count": len(seen_ocids),
        "max_pages": max_pages,
        "last_status": last_status,
        "stop_reason": stop_reason,
    }
    return combined, meta


def adamawa_projects_fetch_source(
    connection: Connection,
    source: SourceRecord,
    *,
    minio_client: Minio,
    bucket: str,
    requested_at: datetime | None = None,
    settings: Settings | None = None,
    http_client: httpx.Client | None = None,
    max_pages: int | None = None,
) -> FetchCaptureResult:
    """Paginate Adamawa projects list; archive combined HTML for normalize_load."""
    config = settings or load_settings()
    when = requested_at or datetime.now(tz=UTC)
    owns_client = http_client is None
    client = http_client or create_http_client(config)
    try:
        try:
            body, meta = fetch_adamawa_projects_pages(client, max_pages=max_pages)
        except Exception as exc:
            logger.warning("adamawa projects fetch failed: %s", exc)
            return persist_fetch_capture(
                connection,
                source,
                url=ADAMAWA_URL,
                requested_at=when,
                status_code=None,
                body=None,
                headers=None,
                error=str(exc),
                minio_client=minio_client,
                bucket=bucket,
            )

        if meta["ocid_count"] == 0:
            return persist_fetch_capture(
                connection,
                source,
                url=ADAMAWA_URL,
                requested_at=when,
                status_code=meta.get("last_status"),
                body=None,
                headers=None,
                error="no_adamawa_ocids",
                minio_client=minio_client,
                bucket=bucket,
            )

        stop_reason = str(meta.get("stop_reason") or "")
        partial = stop_reason in {"http_error", "card_href_mismatch"}
        # Always archive bytes already fetched. persist_fetch_capture drops the body
        # when error= is set, so partial stops are stamped on document_meta instead.
        if partial:
            logger.warning(
                "Adamawa paginated fetch partial (%s): pages=%s ocids=%s last_status=%s",
                stop_reason,
                meta.get("pages_fetched"),
                meta.get("ocid_count"),
                meta.get("last_status"),
            )
        return persist_fetch_capture(
            connection,
            source,
            url=ADAMAWA_URL,
            requested_at=when,
            status_code=200,
            body=body,
            headers={"content-type": "text/html; charset=utf-8"},
            error=None,
            minio_client=minio_client,
            bucket=bucket,
            document_title="Adamawa projects (paginated list)",
            document_meta={
                "adamawa_projects_fetch": {
                    "role": "combined_paginated_list",
                    "partial": partial,
                    "partial_reason": stop_reason if partial else None,
                    **meta,
                }
            },
        )
    finally:
        if owns_client:
            client.close()
