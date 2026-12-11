"""Live Anambra awarded-contracts fetch (DataTables AJAX + public publication fallback).

Discovery (2026-12-11, lawful public awards only — no credential stuffing):

1. ``awarded_contracts.php`` serves an empty ``<tbody>``. Inline JS configures
   DataTables ``serverSide`` against relative ``admin/api/api-request.php`` with
   ``act=AwardContract.fetchAwardedContracts``. That admin path returns HTTP 404.
2. The real API leaf is ``POST /api/api-request.php`` (same host). Without a
   portal-issued access code it returns HTTP 403
   ``{"status":"error","message":"Unauthorized request. Invalid access code."}``.
   A browser session cookie alone is not enough (Playwright reproduce: rewrite
   admin→api still 403).
3. Sibling public page ``award_publication.php`` embeds the same OCIDs with
   published ``CONTRACT PRICE`` / successful bidder / award date in static HTML
   (malformed tags + nested bidder table — flatten before parse). Same portal
   family used for the #189 fixture amounts; we never invent naira values.

Fetch strategy for ``portal-load-anambra`` / Anambra scrapling jobs:

- Try the DataTables API first (correct ``/api/api-request.php`` path). On
  success, archive the JSON as the fetch body and render an
  ``awarded_contracts``-shaped HTML document for ``anambra-html-table``.
- Otherwise fetch ``award_publication.php``, archive that HTML unmodified, and
  store a derived awarded_contracts table document (meta links
  ``raw_archive_key`` / ``raw_sha256``). Catalog leaf stays
  ``awarded_contracts.php`` for adapter routing.
"""

from __future__ import annotations

import html
import json
import logging
import re
from datetime import datetime
from typing import Any, Literal, TypedDict
from xml.sax.saxutils import escape

import httpx
from minio import Minio
from sqlalchemy.engine import Connection

from naijaledger.archive.storage import store_raw_bytes
from naijaledger.config import Settings, load_settings
from naijaledger.documents.service import upsert_document_from_fetch
from naijaledger.fetch.capture import FetchCaptureResult, fetch_ok, now_utc, persist_fetch_capture
from naijaledger.fetch.service import create_fetch_record
from naijaledger.finance.adapters import ANAMBRA_URL
from naijaledger.finance.html_portal import parse_portal_date
from naijaledger.http.client import create_http_client
from naijaledger.sources.health import validate_probe_url
from naijaledger.sources.models import SourceRecord
from naijaledger.sources.service import record_fetch_success

logger = logging.getLogger("naijaledger.finance.anambra_awarded_fetch")

ANAMBRA_DATATABLES_API_URL = "https://eprocure.bpp.an.gov.ng/api/api-request.php"
ANAMBRA_DATATABLES_API_ACT = "AwardContract.fetchAwardedContracts"
# Broken relative URL embedded in awarded_contracts.php (documented for ops).
ANAMBRA_DATATABLES_ADMIN_API_PATH = "admin/api/api-request.php"
ANAMBRA_AWARD_PUBLICATION_URL = "https://eprocure.bpp.an.gov.ng/award_publication.php"

_USER_AGENT = "NaijaLedger/0.1 (+https://github.com/Hepteract-Group/naijaledger; civic research)"
_OCID = re.compile(r"^ocds-[a-z0-9]+-.+", re.IGNORECASE)
_NESTED_TABLE = re.compile(r"<table\b.*?</table>", re.IGNORECASE | re.DOTALL)
_TBODY = re.compile(r"<tbody\b[^>]*>(.*?)</tbody>", re.IGNORECASE | re.DOTALL)
_THEAD = re.compile(r"<thead\b[^>]*>(.*?)</thead>", re.IGNORECASE | re.DOTALL)
_TR_SPLIT = re.compile(r"<tr\b[^>]*>", re.IGNORECASE)
_TD_SPLIT = re.compile(r"<td\b[^>]*>", re.IGNORECASE)
_TH_SPLIT = re.compile(r"<th\b[^>]*>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")

FetchStrategy = Literal["datatables_api", "award_publication_reshape"]

_AWARDED_HEADERS = (
    "SNO",
    "OCID ID",
    "Procuring Entity",
    "Project Title",
    "Contract Amount",
    "Release Date",
    "Status",
    "Contractor/Supplier",
    "Budget Year",
    "Award Date",
)

_PUBLICATION_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "entity": ("procuring entity",),
    "title": ("contract description", "project title"),
    "ocid": ("contract ref no.", "contract ref no", "ocid id", "ocid"),
    # Prefer successful bidder over contractor's name (alias order = priority).
    "contractor": ("successful bidder", "contractor’s name", "contractor's name", "contractor"),
    "amount": ("contract price", "contract amount"),
    "release_date": ("date of bid opening", "release date"),
    "award_date": ("date of award", "award date"),
    "budget_year": ("budget year", "year"),
}


class AnambraAwardedFetchResult(TypedDict):
    html: bytes
    raw_body: bytes
    raw_content_type: str
    raw_status_code: int
    strategy: FetchStrategy
    source_url: str
    api_status_code: int | None
    api_error: str | None
    row_count: int


def _clean_cell(raw: str) -> str:
    text = _TAG.sub(" ", raw)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _strip_nested_tables(fragment: str) -> str:
    return _NESTED_TABLE.sub("", fragment)


def _split_cells(fragment: str, *, header: bool) -> list[str]:
    splitter = _TH_SPLIT if header else _TD_SPLIT
    parts = splitter.split(fragment)[1:]
    return [_clean_cell(part) for part in parts]


def _normalize_label(cell: str) -> str:
    return re.sub(r"\s+", " ", cell.strip().lower())


def _publication_column_map(header_cells: list[str]) -> dict[str, int] | None:
    """Map fields → indices; alias tuples are priority order (first match wins)."""
    normalized = [_normalize_label(cell) for cell in header_cells]
    found: dict[str, int] = {}
    for field, aliases in _PUBLICATION_FIELD_ALIASES.items():
        for alias in aliases:
            for index, label in enumerate(normalized):
                if label == alias:
                    found[field] = index
                    break
            if field in found:
                break
    required = ("ocid", "title", "entity", "contractor", "amount")
    if any(field not in found for field in required):
        return None
    return found


def _cell(row: list[str], index: int | None) -> str:
    if index is None or index >= len(row):
        return ""
    return row[index].strip()


def _release_date_cell(raw: str) -> str:
    iso = parse_portal_date(raw.split("T", 1)[0] if "T" in raw else raw)
    return iso or raw.strip()


def render_awarded_contracts_html(
    rows: list[dict[str, str]],
    *,
    note: str,
) -> bytes:
    """Build awarded_contracts.php-shaped HTML for ``anambra_html_to_ocds_package``."""
    body_rows: list[str] = []
    for index, row in enumerate(rows, start=1):
        cells = [
            str(index),
            row.get("ocid", ""),
            row.get("entity", ""),
            row.get("title", ""),
            row.get("amount", ""),
            row.get("release_date", ""),
            row.get("status", ""),
            row.get("contractor", ""),
            row.get("budget_year", ""),
            row.get("award_date", ""),
        ]
        tds = "".join(f"<td>{escape(cell)}</td>" for cell in cells)
        body_rows.append(f"<tr>{tds}</tr>")
    header = "".join(f"<th>{escape(label)}</th>" for label in _AWARDED_HEADERS)
    doc = f"""<!DOCTYPE html>
<html lang="en">
<head><title>Awarded Contracts | Anambra State BPP (NaijaLedger archive)</title></head>
<body>
<!-- {escape(note)} -->
<table class="table" id="contractTable">
<thead><tr>{header}</tr></thead>
<tbody>
{chr(10).join(body_rows)}
</tbody>
</table>
</body>
</html>
"""
    return doc.encode("utf-8")


def award_publication_html_to_awarded_contracts_html(
    publication_html: bytes,
    *,
    max_rows: int | None = None,
) -> tuple[bytes, int]:
    """Reshape public award_publication.php HTML into awarded_contracts table HTML."""
    text = publication_html.decode("utf-8", errors="replace")
    thead_match = _THEAD.search(text)
    tbody_match = _TBODY.search(text)
    if thead_match is None or tbody_match is None:
        return (
            render_awarded_contracts_html(
                [],
                note="award_publication reshape: missing thead/tbody",
            ),
            0,
        )

    header_cells = _split_cells(_strip_nested_tables(thead_match.group(1)), header=True)
    columns = _publication_column_map(header_cells)
    if columns is None:
        return (
            render_awarded_contracts_html(
                [],
                note="award_publication reshape: required headers not found",
            ),
            0,
        )

    flat_body = _strip_nested_tables(tbody_match.group(1))
    mapped: list[dict[str, str]] = []
    seen: set[str] = set()
    for fragment in _TR_SPLIT.split(flat_body)[1:]:
        cells = _split_cells(fragment, header=False)
        ocid = _cell(cells, columns.get("ocid"))
        if not _OCID.match(ocid):
            continue
        if ocid in seen:
            continue
        seen.add(ocid)
        award_raw = _cell(cells, columns.get("award_date"))
        release_raw = _cell(cells, columns.get("release_date"))
        mapped.append(
            {
                "ocid": ocid,
                "entity": _cell(cells, columns.get("entity")),
                "title": _cell(cells, columns.get("title")),
                "amount": _cell(cells, columns.get("amount")),
                "release_date": _release_date_cell(release_raw),
                # Publication has no status column — leave blank (do not reuse scope text).
                "status": "",
                "contractor": _cell(cells, columns.get("contractor")),
                # Only use an explicit budget-year cell; do not invent from award date.
                "budget_year": _cell(cells, columns.get("budget_year")),
                "award_date": award_raw,
            }
        )
        if max_rows is not None and len(mapped) >= max_rows:
            break

    html_bytes = render_awarded_contracts_html(
        mapped,
        note=(
            "Reshaped from public award_publication.php on the Anambra e-GP host. "
            "Amounts are published CONTRACT PRICE values only — never invented. "
            "See anambra_awarded_fetch module docstring for DataTables API discovery."
        ),
    )
    return html_bytes, len(mapped)


def _row_from_datatables_entry(entry: Any) -> dict[str, str] | None:
    if isinstance(entry, dict):
        ocid = str(
            entry.get("ocid") or entry.get("OCID") or entry.get("ocid_id") or entry.get(1) or ""
        ).strip()
        if not _OCID.match(ocid):
            # Some portals key numeric columns as strings "0".."9"
            ocid = str(entry.get("1") or "").strip()
        if not _OCID.match(ocid):
            return None
        amount = entry.get("amount") or entry.get("contractAmount") or entry.get("4") or ""
        return {
            "ocid": ocid,
            "entity": str(entry.get("entity") or entry.get("2") or "").strip(),
            "title": str(entry.get("title") or entry.get("3") or "").strip(),
            "amount": str(amount).strip(),
            "release_date": str(entry.get("releaseDate") or entry.get("5") or "").strip(),
            "status": str(entry.get("status") or entry.get("6") or "").strip(),
            "contractor": str(entry.get("contractor") or entry.get("7") or "").strip(),
            "budget_year": str(entry.get("budgetYear") or entry.get("8") or "").strip(),
            "award_date": str(entry.get("awardDate") or entry.get("9") or "").strip(),
        }

    if isinstance(entry, list) and len(entry) >= 5:
        ocid = str(entry[1]).strip()
        if not _OCID.match(ocid):
            return None
        return {
            "ocid": ocid,
            "entity": str(entry[2]).strip() if len(entry) > 2 else "",
            "title": str(entry[3]).strip() if len(entry) > 3 else "",
            "amount": str(entry[4]).strip() if len(entry) > 4 else "",
            "release_date": str(entry[5]).strip() if len(entry) > 5 else "",
            "status": str(entry[6]).strip() if len(entry) > 6 else "",
            "contractor": str(entry[7]).strip() if len(entry) > 7 else "",
            "budget_year": str(entry[8]).strip() if len(entry) > 8 else "",
            "award_date": str(entry[9]).strip() if len(entry) > 9 else "",
        }
    return None


def datatables_payload_to_awarded_contracts_html(
    payload: dict[str, Any],
    *,
    max_rows: int | None = None,
) -> tuple[bytes, int]:
    """Convert AwardContract.fetchAwardedContracts JSON into awarded_contracts HTML."""
    raw_rows = payload.get("data")
    if not isinstance(raw_rows, list):
        raw_rows = payload.get("rows")
    if not isinstance(raw_rows, list):
        raw_rows = []

    mapped: list[dict[str, str]] = []
    seen: set[str] = set()
    for entry in raw_rows:
        row = _row_from_datatables_entry(entry)
        if row is None:
            continue
        ocid = row["ocid"]
        if ocid in seen:
            continue
        seen.add(ocid)
        # Leave budget_year blank when the payload omits it — do not invent from dates.
        mapped.append(row)
        if max_rows is not None and len(mapped) >= max_rows:
            break

    html_bytes = render_awarded_contracts_html(
        mapped,
        note=(
            "Rendered from DataTables JSON at /api/api-request.php "
            f"({ANAMBRA_DATATABLES_API_ACT}). Amounts copied from the API payload only."
        ),
    )
    return html_bytes, len(mapped)


def try_fetch_datatables_payload(
    client: httpx.Client,
    *,
    length: int = 100,
    start: int = 0,
    draw: int = 1,
    establish_session: bool = True,
) -> tuple[dict[str, Any] | None, int | None, str | None]:
    """POST the public DataTables act. Returns (payload, status, error)."""
    validate_probe_url(ANAMBRA_DATATABLES_API_URL)
    headers = {
        "User-Agent": _USER_AGENT,
        "Referer": ANAMBRA_URL,
        "Origin": "https://eprocure.bpp.an.gov.ng",
        "X-Requested-With": "XMLHttpRequest",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    }
    form = {
        "draw": str(max(1, draw)),
        "start": str(max(0, start)),
        "length": str(max(1, length)),
        "act": ANAMBRA_DATATABLES_API_ACT,
        "filterBy": "release_date",
        "mda": "",
        "startDate": "",
        "endDate": "",
    }
    try:
        # Establish PHP session the same way a browser would before the XHR.
        if establish_session:
            client.get(ANAMBRA_URL, headers={"User-Agent": _USER_AGENT}, follow_redirects=True)
        response = client.post(
            ANAMBRA_DATATABLES_API_URL,
            headers=headers,
            data=form,
            follow_redirects=True,
        )
    except httpx.HTTPError as exc:
        return None, None, str(exc)

    if response.status_code >= 400:
        detail = response.text.strip()[:300]
        return None, response.status_code, detail or f"HTTP {response.status_code}"

    try:
        payload = response.json()
    except json.JSONDecodeError:
        return None, response.status_code, "response was not JSON"

    if not isinstance(payload, dict):
        return None, response.status_code, "JSON root was not an object"

    if str(payload.get("status", "")).lower() == "error":
        return None, response.status_code, str(payload.get("message") or "API status=error")

    return payload, response.status_code, None


_DATATABLES_PAGE_SIZE = 1_000


def fetch_datatables_payload_complete(
    client: httpx.Client,
    *,
    max_rows: int | None,
) -> tuple[dict[str, Any] | None, int | None, str | None]:
    """Page DataTables until ``recordsTotal`` is consumed (or ``max_rows``).

    Fail closed when the server returns fewer rows than ``recordsTotal`` claims
    and no further page advances the cursor — never archive a silent sample.
    """
    page_size = (
        max(1, max_rows)
        if max_rows is not None and max_rows < _DATATABLES_PAGE_SIZE
        else _DATATABLES_PAGE_SIZE
    )
    collected: list[Any] = []
    records_total: int | None = None
    last_status: int | None = None
    draw = 1
    start = 0
    while True:
        payload, status, error = try_fetch_datatables_payload(
            client,
            length=page_size,
            start=start,
            draw=draw,
            establish_session=(draw == 1),
        )
        last_status = status
        if payload is None:
            return None, status, error
        if records_total is None:
            raw_total = payload.get("recordsTotal")
            try:
                records_total = int(raw_total) if raw_total is not None else 0
            except (TypeError, ValueError):
                records_total = 0
        rows = payload.get("data")
        if not isinstance(rows, list):
            return None, status, "DataTables payload missing data list"
        if not rows and start == 0 and records_total > 0:
            return None, status, f"DataTables returned 0 rows but recordsTotal={records_total}"
        collected.extend(rows)
        if max_rows is not None and len(collected) >= max_rows:
            collected = collected[:max_rows]
            break
        if records_total is not None and len(collected) >= records_total:
            break
        if len(rows) < page_size:
            if records_total is not None and len(collected) < records_total:
                return (
                    None,
                    status,
                    f"DataTables short page: got {len(collected)} of recordsTotal={records_total}",
                )
            break
        start += len(rows)
        draw += 1
        if draw > 500:
            return None, status, "DataTables pagination exceeded 500 pages"

    merged: dict[str, Any] = {
        "draw": 1,
        "recordsTotal": records_total if records_total is not None else len(collected),
        "recordsFiltered": records_total if records_total is not None else len(collected),
        "data": collected,
    }
    return merged, last_status, None


def fetch_anambra_awarded_contracts_html(
    *,
    client: httpx.Client | None = None,
    settings: Settings | None = None,
    max_rows: int | None = 100,
) -> AnambraAwardedFetchResult:
    """Fetch portal bytes and build awarded_contracts-shaped HTML for the mapper.

    ``raw_body`` is the unmodified upstream response (API JSON or publication HTML).
    ``html`` is the derived table the ``anambra-html-table`` adapter consumes.
    """
    config = settings or load_settings()
    owns_client = client is None
    http_client = client or create_http_client(config)
    api_status: int | None = None
    api_error: str | None = None
    try:
        # None = page until recordsTotal; int = cap after paging (fail if short).
        payload, api_status, api_error = fetch_datatables_payload_complete(
            http_client,
            max_rows=max_rows,
        )
        if payload is not None:
            html_bytes, row_count = datatables_payload_to_awarded_contracts_html(
                payload,
                max_rows=max_rows,
            )
            if row_count > 0:
                raw_body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                return AnambraAwardedFetchResult(
                    html=html_bytes,
                    raw_body=raw_body,
                    raw_content_type="application/json; charset=utf-8",
                    raw_status_code=api_status or 200,
                    strategy="datatables_api",
                    source_url=ANAMBRA_DATATABLES_API_URL,
                    api_status_code=api_status,
                    api_error=None,
                    row_count=row_count,
                )
            api_error = api_error or "DataTables payload had no OCID rows"

        validate_probe_url(ANAMBRA_AWARD_PUBLICATION_URL)
        publication = http_client.get(
            ANAMBRA_AWARD_PUBLICATION_URL,
            headers={"User-Agent": _USER_AGENT},
            follow_redirects=True,
        )
        publication.raise_for_status()
        raw_body = publication.content
        html_bytes, row_count = award_publication_html_to_awarded_contracts_html(
            raw_body,
            max_rows=max_rows,
        )
        content_type = publication.headers.get(
            "content-type",
            "text/html; charset=utf-8",
        )
        return AnambraAwardedFetchResult(
            html=html_bytes,
            raw_body=raw_body,
            raw_content_type=content_type,
            raw_status_code=publication.status_code,
            strategy="award_publication_reshape",
            source_url=ANAMBRA_AWARD_PUBLICATION_URL,
            api_status_code=api_status,
            api_error=api_error,
            row_count=row_count,
        )
    finally:
        if owns_client:
            http_client.close()


def anambra_awarded_fetch_source(
    connection: Connection,
    source: SourceRecord,
    *,
    minio_client: Minio,
    bucket: str,
    requested_at: datetime | None = None,
    settings: Settings | None = None,
    http_client: httpx.Client | None = None,
    max_rows: int | None = 100,
) -> FetchCaptureResult:
    """Archive unmodified portal bytes; expose derived HTML as the load document.

    Fetch-record / raw MinIO object = upstream response (replayable).
    Document archive = awarded_contracts-shaped HTML for ``anambra-html-table``.
    Document meta links ``raw_archive_key`` / ``raw_sha256``.
    """
    config = settings or load_settings()
    when = requested_at or now_utc()
    try:
        fetched = fetch_anambra_awarded_contracts_html(
            client=http_client,
            settings=config,
            max_rows=max_rows,
        )
    except Exception as exc:
        logger.warning("anambra awarded fetch failed: %s", exc)
        return persist_fetch_capture(
            connection,
            source,
            url=ANAMBRA_URL,
            requested_at=when,
            status_code=None,
            body=None,
            headers=None,
            error=str(exc),
            minio_client=minio_client,
            bucket=bucket,
        )

    # Archive unmodified upstream on the fetch record only (no HTML document row).
    raw_headers = {"content-type": fetched["raw_content_type"]}
    raw_store = store_raw_bytes(
        minio_client,
        bucket,
        fetched["raw_body"],
        content_type=fetched["raw_content_type"],
    )
    raw_ok = fetch_ok(fetched["raw_status_code"])
    raw_record = create_fetch_record(
        connection,
        source_id=source.id,
        url=fetched["source_url"],
        requested_at=when,
        status_code=fetched["raw_status_code"],
        ok=raw_ok,
        byte_count=len(fetched["raw_body"]),
        sha256=raw_store["content_hash"],
        headers=raw_headers,
        error=None if raw_ok else f"HTTP {fetched['raw_status_code']}",
        archive_key=raw_store["archive_key"],
    )
    if not raw_ok:
        return FetchCaptureResult(
            fetch_record_id=raw_record.id,
            ok=False,
            archive_key=raw_store["archive_key"],
            content_hash=raw_store["content_hash"],
            document_id=None,
        )

    if fetched["row_count"] < 1:
        logger.warning(
            "anambra awarded fetch archived raw body but found 0 OCID rows (%s)",
            fetched["api_error"],
        )
        return FetchCaptureResult(
            fetch_record_id=raw_record.id,
            ok=False,
            archive_key=raw_store["archive_key"],
            content_hash=raw_store["content_hash"],
            document_id=None,
        )

    derived = store_raw_bytes(
        minio_client,
        bucket,
        fetched["html"],
        content_type="text/html; charset=utf-8",
    )
    meta = {
        "anambra_awarded_fetch": {
            "role": "derived_awarded_contracts_table",
            "strategy": fetched["strategy"],
            "source_url": fetched["source_url"],
            "api_status_code": fetched["api_status_code"],
            "api_error": fetched["api_error"],
            "row_count": fetched["row_count"],
            "catalog_leaf": ANAMBRA_URL,
            "datatables_admin_path_broken": ANAMBRA_DATATABLES_ADMIN_API_PATH,
            "raw_archive_key": raw_store["archive_key"],
            "raw_sha256": raw_store["content_hash"],
            "raw_fetch_record_id": str(raw_record.id),
        }
    }
    upsert = upsert_document_from_fetch(
        connection,
        source_id=source.id,
        first_fetch_id=raw_record.id,
        sha256=derived["content_hash"],
        archive_key=derived["archive_key"],
        format="html",
        title="Anambra awarded contracts (populated)",
        meta=meta,
    )
    # last_success_hash tracks the upstream payload, not the derived table.
    record_fetch_success(
        connection,
        source.id,
        fetched_at=when,
        content_hash=raw_store["content_hash"],
    )
    return FetchCaptureResult(
        fetch_record_id=raw_record.id,
        ok=True,
        archive_key=derived["archive_key"],
        content_hash=derived["content_hash"],
        document_id=upsert["document_id"],
    )
