"""Parse state OCDS portal HTML award tables into release packages."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from html import unescape
from html.parser import HTMLParser
from typing import Any

from naijaledger.finance.geo import normalize_lga, parse_fiscal_year
from naijaledger.finance.portal_vocab import normalize_portal_status

_NAIRA_AMOUNT = re.compile(
    r"^[₦N]?\s*([\d,]+(?:\.\d+)?)\s*$",
    re.IGNORECASE,
)
_OCID = re.compile(r"^ocds-[a-z0-9]+-.+", re.IGNORECASE)
_YEAR_IN_TEXT = re.compile(r"\b((?:19|20)\d{2})\b")

# Ekiti Procurements table column layout (sampled 2026-07-11 / 2026-12-11).
_COL_TITLE = 1
_COL_ENTITY = 2
_COL_OCID = 3
_COL_COST = 4
_COL_CONTRACTOR = 5
_COL_CLASS = 6
_COL_ASSET_RANGE = 7
_COL_EMPLOYEE = 8
_COL_YEAR = 9
_COL_STATUS = 10
_COL_REMARK = 11
_COL_AWARD_DATE = 12
_COL_PUBLICATION_DATE = 13
_COL_LOCATION = 14
_EKITI_STATE_CODE = "EK"
_ANAMBRA_STATE_CODE = "AN"

# Anambra awarded_contracts.php headers (probed 2026-12-11). Index map is derived
# at parse time — do not hard-code Ekiti indices for Anambra.
_ANAMBRA_HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "ocid": ("ocid id", "ocid"),
    "entity": ("procuring entity", "ministry", "entity"),
    "title": ("project title", "project name", "title"),
    "amount": ("contract amount", "project cost", "amount"),
    "contractor": ("contractor/supplier", "contractor", "supplier"),
    "year": ("budget year", "year"),
    "award_date": ("award date",),
    # Optional — show when present; blank when absent (multi-state).
    "status": ("status",),
    "publication_date": ("publication date", "release date"),
    "portal_class": ("class",),
    "asset_range": ("asset range",),
    "employee_count": ("no of employee", "no of employees", "employees", "employee"),
}
_ANAMBRA_REQUIRED_FIELDS = ("ocid", "title", "entity", "contractor", "amount")

# Osun awarded_contracts.php header labels (versioned map; fixture 2026-12-11).
# Seed leaf: https://egp.osunstate.gov.ng/awarded_contracts.php
# award_publication.php is a separate page with broken markup, not an alias.
_OSUN_METHOD_VERSION = "osun-html-awarded-contracts-3"
_OSUN_STATE_CODE = "OS"
_OSUN_HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "ocid": ("ocid id", "ocid", "contract ref no.", "contract ref no"),
    "title": ("project title", "contract description", "project name"),
    "entity": ("procuring entity",),
    "contractor": (
        "contractor/supplier",
        "contractor’s name",
        "contractor's name",
        "successful bidder",
        "contractor",
    ),
    "amount": ("contract amount", "contract price", "project cost"),
    "award_date": ("award date", "date of award"),
    "year": ("budget year", "year"),
    "status": ("status",),
    # Osun "Release Date" is the portal publication stamp (not award date).
    "publication_date": ("release date", "publication date"),
    "portal_class": ("class",),
    "asset_range": ("asset range",),
    "employee_count": ("no of employee", "no of employees", "employees", "employee"),
}

# Kogi award_contract_.php (probed 2026-12-11). Header lists Status; live body
# rows are mixed: most include Status (10 cells), some omit it (9 cells).
_KOGI_METHOD_VERSION = "kogi-html-awarded-contracts-2"
_KOGI_STATE_CODE = "KO"
_KOGI_HEADER_MARKERS = ("ocid id", "procuring entity", "contract amount")
# Shared leading columns (Status presence only shifts the tail).
_KOGI_BODY_SHARED: dict[str, int] = {
    "ocid": 1,
    "entity": 2,
    "title": 3,
    "amount": 4,
    "publication_date": 5,
}
# Status absent (9 cells): contractor/year/award start at 6.
_KOGI_BODY_NO_STATUS: dict[str, int] = {
    **_KOGI_BODY_SHARED,
    "contractor": 6,
    "year": 7,
    "award_date": 8,
}
# Status present (10 cells): Status at 6; contractor/year/award shift by one.
_KOGI_BODY_WITH_STATUS: dict[str, int] = {
    **_KOGI_BODY_SHARED,
    "status": 6,
    "contractor": 7,
    "year": 8,
    "award_date": 9,
}

# Sokoto eprocure homepage contract-award publications (probed 2026-12-11).
# No publisher OCID — synthetic ocds-nl-so-* (same honesty as Lagos). Homepage
# table only; archive/pagination pages not verified this pass.
_SOKOTO_METHOD_VERSION = "sokoto-html-award-publications-1"
_SOKOTO_STATE_CODE = "SO"
_SOKOTO_OCID_PREFIX = "ocds-nl-so-"
_SOKOTO_HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "title": ("project name",),
    "entity": ("procuring entity",),
    "contractor": ("contractor’s name", "contractor's name", "contractor"),
    "amount": ("project price", "contract amount", "amount"),
    "award_date": ("date of award", "award date"),
    "duration": ("contract duration", "duration"),
}
_SOKOTO_REQUIRED = ("title", "entity", "contractor", "amount")

# Benue all-awards Inertia page (probed 2026-12-11). Awards live in
# data-page-data JSON (amounts present — Oct bake-off HTML table note is stale).
_BENUE_METHOD_VERSION = "benue-data-page-awards-1"
_BENUE_STATE_CODE = "BE"
_BENUE_OCID_PREFIX = "ocds-nl-be-"

# Adamawa projects list cards (probed 2026-12-11). Full OCID in href; display badge truncated.
# List has no contractor — tender+amount only; ₦0 stored as 0 (publisher-recorded).
_ADAMAWA_METHOD_VERSION = "adamawa-html-projects-1"
_ADAMAWA_STATE_CODE = "AD"
_ADAMAWA_CARD = re.compile(
    r'<div class="card card-hover h-100 border-0">(.*?)</div>\s*</div>\s*</div>\s*</div>',
    re.IGNORECASE | re.DOTALL,
)
_ADAMAWA_HREF = re.compile(
    r'href=["\'][^"\']*/projects/(ocds-adamawa-[^"\'/]+)["\']',
    re.IGNORECASE,
)
_ADAMAWA_TITLE = re.compile(
    r"card-title[^>]*>\s*<a[^>]*>(.*?)</a>",
    re.IGNORECASE | re.DOTALL,
)
_ADAMAWA_ENTITY = re.compile(
    r"ti-building[\s\S]*?<small[^>]*>(.*?)</small>",
    re.IGNORECASE | re.DOTALL,
)
_ADAMAWA_AMOUNT = re.compile(
    r"fw-bold text-primary[^>]*>(.*?)</span>",
    re.IGNORECASE | re.DOTALL,
)
_ADAMAWA_DATE = re.compile(
    r"ti-calendar[^>]*>\s*</i>\s*([^<]+)",
    re.IGNORECASE,
)
_ADAMAWA_STATUS = re.compile(
    r"badge bg-soft-[^>]+>\s*([^<]*?)\s*</span>",
    re.IGNORECASE | re.DOTALL,
)

_DATA_PAGE_ATTR = re.compile(
    r"""data-page-data\s*=\s*["'](.*?)["']""",
    re.IGNORECASE | re.DOTALL,
)


class _TableExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._in_cell = False
        self._cell = ""
        self._row: list[str] = []
        self.rows: list[list[str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lowered = tag.lower()
        if lowered == "tr":
            self._row = []
        elif lowered in {"td", "th"}:
            self._in_cell = True
            self._cell = ""

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        if lowered in {"td", "th"} and self._in_cell:
            self._in_cell = False
            self._row.append(re.sub(r"\s+", " ", self._cell).strip())
        elif lowered == "tr" and self._row:
            self.rows.append(self._row)

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cell += data


def parse_naira_amount(raw: str) -> float | None:
    cleaned = raw.strip().replace("\xa0", " ")
    match = _NAIRA_AMOUNT.match(cleaned)
    if match is None:
        return None
    try:
        return float(match.group(1).replace(",", ""))
    except ValueError:
        return None


def parse_portal_date(raw: str) -> str | None:
    """Return ISO date (YYYY-MM-DD) from common portal date strings."""
    text = raw.strip()
    if not text:
        return None
    # Drop trailing time when present (e.g. Anambra "29-06-2026 13:29:29").
    if re.match(r"^\d{1,2}-\d{1,2}-\d{4}\s+\d", text):
        text = text.split(None, 1)[0]
    # Drop fractional seconds / timezone suffixes for strptime variants below.
    text = text.replace("\xa0", " ")
    for fmt in (
        "%A, %B %d, %Y",
        "%B %d, %Y",
        "%b %d, %Y",  # Adamawa list cards: "Jul 14, 2020"
        "%d %b %Y",  # Sokoto award pubs: "11 Dec 2024"
        "%d %B %Y",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M",
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%Y/%m/%d",
    ):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def extract_table_rows(html: bytes) -> list[list[str]]:
    parser = _TableExtractor()
    try:
        parser.feed(html.decode("utf-8", errors="replace"))
    except Exception:
        parser.feed(html.decode("latin-1", errors="replace"))
    return parser.rows


def _looks_like_header_row(row: list[str]) -> bool:
    joined = " ".join(cell.lower() for cell in row)
    return ("ocid" in joined and "project" in joined) or (
        "ocid id" in joined and "procuring" in joined
    )


def _party_id(prefix: str, name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48] or "unknown"
    return f"{prefix}-{slug}"


def _normalize_header(cell: str) -> str:
    return re.sub(r"\s+", " ", cell.strip().lower())


def _header_column_map(
    header_row: list[str],
    aliases: dict[str, tuple[str, ...]],
    *,
    required: tuple[str, ...] = ("ocid",),
) -> dict[str, int] | None:
    """Map logical fields → column indices from a portal header row."""
    normalized = [_normalize_header(cell) for cell in header_row]
    found: dict[str, int] = {}
    for field, field_aliases in aliases.items():
        for index, label in enumerate(normalized):
            if label in field_aliases:
                found[field] = index
                break
    if any(field not in found for field in required):
        return None
    return found


def resolve_anambra_column_map(header_row: list[str]) -> dict[str, int] | None:
    """Anambra map — all required award columns must be present (layout drift → None)."""
    return _header_column_map(
        header_row,
        _ANAMBRA_HEADER_ALIASES,
        required=_ANAMBRA_REQUIRED_FIELDS,
    )


def _cell(row: list[str], index: int | None) -> str:
    if index is None or index >= len(row):
        return ""
    return row[index].strip()


def _year_from_text(raw: str) -> int | None:
    fiscal = parse_fiscal_year(raw)
    if fiscal is not None:
        return fiscal
    match = _YEAR_IN_TEXT.search(raw.strip())
    if match is None:
        return None
    return int(match.group(1))


def _optional_cell(row: list[str], index: int) -> str:
    if index >= len(row):
        return ""
    return row[index].strip()


def _apply_portal_listing_fields(
    tender: dict[str, Any],
    *,
    status_raw: str,
    publication_raw: str,
    portal_class: str = "",
    remark_raw: str = "",
) -> None:
    """Stamp NL extensions for portal listing Status / Publication Date (+ Class/Remark).

    Contractor Class/Asset/Employee also go on the supplier party (company card).
    """
    if status_raw:
        tender["nlStatusRaw"] = status_raw
        display = normalize_portal_status(status_raw)
        if display is not None:
            tender["nlStatusDisplay"] = display
    publication_date = parse_portal_date(publication_raw) if publication_raw else None
    if publication_date is not None:
        tender["nlPublicationDate"] = publication_date
    if portal_class:
        tender["nlPortalClass"] = portal_class
    # Skip placeholder remarks (~ / dashes).
    remark = remark_raw.strip()
    if remark and remark not in {"~", "-", "—", "n/a", "N/A"}:
        tender["nlPortalRemark"] = remark


def _stamp_supplier_portal_descriptors(
    party: dict[str, Any],
    *,
    portal_class: str = "",
    asset_range: str = "",
    employee_count: str = "",
) -> None:
    """Portal contractor descriptors (not CAC) — public on company cards (#230)."""
    if portal_class:
        party["nlPortalClass"] = portal_class
    if asset_range:
        party["nlAssetRange"] = asset_range
    if employee_count:
        party["nlEmployeeCount"] = employee_count


def row_to_ocds_release(row: list[str]) -> dict[str, Any] | None:
    if len(row) <= _COL_OCID:
        return None
    ocid = row[_COL_OCID].strip()
    if not _OCID.match(ocid):
        return None
    title = row[_COL_TITLE].strip() if len(row) > _COL_TITLE else ""
    entity = row[_COL_ENTITY].strip() if len(row) > _COL_ENTITY else ""
    contractor = row[_COL_CONTRACTOR].strip() if len(row) > _COL_CONTRACTOR else ""
    cost_raw = row[_COL_COST].strip() if len(row) > _COL_COST else ""
    award_raw = row[_COL_AWARD_DATE].strip() if len(row) > _COL_AWARD_DATE else ""
    year_raw = row[_COL_YEAR].strip() if len(row) > _COL_YEAR else ""
    location_raw = row[_COL_LOCATION].strip() if len(row) > _COL_LOCATION else ""
    status_raw = _optional_cell(row, _COL_STATUS)
    publication_raw = _optional_cell(row, _COL_PUBLICATION_DATE)
    portal_class = _optional_cell(row, _COL_CLASS)
    asset_range = _optional_cell(row, _COL_ASSET_RANGE)
    employee_count = _optional_cell(row, _COL_EMPLOYEE)
    remark_raw = _optional_cell(row, _COL_REMARK)
    amount = parse_naira_amount(cost_raw)
    award_date = parse_portal_date(award_raw)
    fiscal_year = parse_fiscal_year(year_raw)
    lga = normalize_lga(location_raw)

    buyer_id = _party_id("buyer", entity or "unknown-agency")
    supplier_id = _party_id("supplier", contractor or "unknown-supplier")
    parties: list[dict[str, Any]] = []
    if entity:
        parties.append({"id": buyer_id, "name": entity, "roles": ["buyer", "procuringEntity"]})
    if contractor:
        supplier: dict[str, Any] = {
            "id": supplier_id,
            "name": contractor,
            "roles": ["supplier"],
        }
        _stamp_supplier_portal_descriptors(
            supplier,
            portal_class=portal_class,
            asset_range=asset_range,
            employee_count=employee_count,
        )
        parties.append(supplier)

    tender: dict[str, Any] = {
        "id": ocid,
        "title": title or ocid,
        "procuringEntity": {"id": buyer_id, "name": entity} if entity else None,
        # NaijaLedger extension fields (read by ocds._normalize_tender).
        "nlStateCode": _EKITI_STATE_CODE,
        "nlLga": lga,
        "nlFiscalYear": fiscal_year,
    }
    _apply_portal_listing_fields(
        tender,
        status_raw=status_raw,
        publication_raw=publication_raw,
        portal_class=portal_class,
        remark_raw=remark_raw,
    )
    if amount is not None:
        tender["value"] = {"amount": amount, "currency": "NGN"}

    awards: list[dict[str, Any]] = []
    if contractor:
        award: dict[str, Any] = {
            "id": f"{ocid}-award",
            "suppliers": [{"id": supplier_id, "name": contractor}],
        }
        if amount is not None:
            award["value"] = {"amount": amount, "currency": "NGN"}
        if award_date is not None:
            award["date"] = f"{award_date}T00:00:00Z"
        awards.append(award)

    release: dict[str, Any] = {
        "ocid": ocid,
        "parties": parties,
        "tender": {k: v for k, v in tender.items() if v is not None},
        "awards": awards,
        "meta": {"portal": "ekiti-html-table", "source_columns": len(row)},
    }
    if entity:
        release["buyer"] = {"id": buyer_id, "name": entity}
    return release


def ekiti_html_to_ocds_package(
    html: bytes,
    *,
    max_rows: int | None = None,
) -> dict[str, Any]:
    """Convert Ekiti Procurements HTML into an OCDS release package."""
    releases: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in extract_table_rows(html):
        if _looks_like_header_row(row):
            continue
        release = row_to_ocds_release(row)
        if release is None:
            continue
        ocid = str(release["ocid"])
        if ocid in seen:
            continue
        seen.add(ocid)
        releases.append(release)
        if max_rows is not None and len(releases) >= max_rows:
            break
    return {
        "uri": "naijaledger:ekiti-html-table",
        "version": "1.1",
        "publishedDate": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "releases": releases,
        "meta": {
            "converter": "ekiti_html_to_ocds_package",
            "release_count": len(releases),
        },
    }


def osun_row_to_ocds_release(
    row: list[str],
    columns: dict[str, int],
) -> dict[str, Any] | None:
    """Map one Osun awarded-contracts row using a header-derived column map."""
    ocid = _cell(row, columns.get("ocid"))
    if not _OCID.match(ocid):
        return None
    title = _cell(row, columns.get("title"))
    entity = _cell(row, columns.get("entity"))
    contractor = _cell(row, columns.get("contractor"))
    cost_raw = _cell(row, columns.get("amount"))
    award_raw = _cell(row, columns.get("award_date"))
    year_raw = _cell(row, columns.get("year"))
    amount = parse_naira_amount(cost_raw)
    award_date = parse_portal_date(award_raw)
    fiscal_year = _year_from_text(year_raw)

    portal_class = _cell(row, columns.get("portal_class"))
    asset_range = _cell(row, columns.get("asset_range"))
    employee_count = _cell(row, columns.get("employee_count"))

    buyer_id = _party_id("buyer", entity or "unknown-agency")
    supplier_id = _party_id("supplier", contractor or "unknown-supplier")
    parties: list[dict[str, Any]] = []
    if entity:
        parties.append({"id": buyer_id, "name": entity, "roles": ["buyer", "procuringEntity"]})
    if contractor:
        supplier: dict[str, Any] = {
            "id": supplier_id,
            "name": contractor,
            "roles": ["supplier"],
        }
        _stamp_supplier_portal_descriptors(
            supplier,
            portal_class=portal_class,
            asset_range=asset_range,
            employee_count=employee_count,
        )
        parties.append(supplier)

    tender: dict[str, Any] = {
        "id": ocid,
        "title": title or ocid,
        "procuringEntity": {"id": buyer_id, "name": entity} if entity else None,
        "nlStateCode": _OSUN_STATE_CODE,
        "nlFiscalYear": fiscal_year,
    }
    _apply_portal_listing_fields(
        tender,
        status_raw=_cell(row, columns.get("status")),
        publication_raw=_cell(row, columns.get("publication_date")),
        portal_class=portal_class,
    )
    if amount is not None:
        tender["value"] = {"amount": amount, "currency": "NGN"}

    awards: list[dict[str, Any]] = []
    if contractor:
        # OCP identity: single-award HTML row → {ocid}:award:0 (spec 0041 / 0044).
        # source_kind=live_portal is stamped after normalize in load_ocds_package.
        award: dict[str, Any] = {
            "id": f"{ocid}:award:0",
            "suppliers": [{"id": supplier_id, "name": contractor}],
        }
        if amount is not None:
            award["value"] = {"amount": amount, "currency": "NGN"}
        if award_date is not None:
            award["date"] = f"{award_date}T00:00:00Z"
        awards.append(award)

    release: dict[str, Any] = {
        "ocid": ocid,
        "parties": parties,
        "tender": {k: v for k, v in tender.items() if v is not None},
        "awards": awards,
        "meta": {
            "portal": "osun-html-awarded-contracts",
            "method_version": _OSUN_METHOD_VERSION,
            "source_columns": len(row),
        },
    }
    if entity:
        release["buyer"] = {"id": buyer_id, "name": entity}
    return release


def osun_html_to_ocds_package(
    html: bytes,
    *,
    max_rows: int | None = None,
) -> dict[str, Any]:
    """Convert Osun awarded-contracts HTML into an OCDS release package."""
    releases: list[dict[str, Any]] = []
    seen: set[str] = set()
    columns: dict[str, int] | None = None
    for row in extract_table_rows(html):
        if columns is None:
            maybe = _header_column_map(row, _OSUN_HEADER_ALIASES)
            if maybe is not None:
                columns = maybe
                continue
        if columns is None:
            continue
        if _looks_like_header_row(row):
            continue
        release = osun_row_to_ocds_release(row, columns)
        if release is None:
            continue
        ocid = str(release["ocid"])
        if ocid in seen:
            continue
        seen.add(ocid)
        releases.append(release)
        if max_rows is not None and len(releases) >= max_rows:
            break
    return {
        "uri": "naijaledger:osun-html-awarded-contracts",
        "version": "1.1",
        "publishedDate": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "releases": releases,
        "meta": {
            "converter": "osun_html_to_ocds_package",
            "method_version": _OSUN_METHOD_VERSION,
            "release_count": len(releases),
        },
    }


def anambra_row_to_ocds_release(
    row: list[str],
    columns: dict[str, int],
) -> dict[str, Any] | None:
    """Anambra header-mapped row → OCDS release. Unparseable amounts stay null."""
    ocid = _cell(row, columns.get("ocid"))
    if not _OCID.match(ocid):
        return None
    title = _cell(row, columns.get("title"))
    entity = _cell(row, columns.get("entity"))
    contractor = _cell(row, columns.get("contractor"))
    cost_raw = _cell(row, columns.get("amount"))
    award_raw = _cell(row, columns.get("award_date"))
    year_raw = _cell(row, columns.get("year"))
    amount = parse_naira_amount(cost_raw)
    award_date = parse_portal_date(award_raw)
    fiscal_year = parse_fiscal_year(year_raw)
    portal_class = _cell(row, columns.get("portal_class"))
    asset_range = _cell(row, columns.get("asset_range"))
    employee_count = _cell(row, columns.get("employee_count"))

    buyer_id = _party_id("buyer", entity or "unknown-agency")
    supplier_id = _party_id("supplier", contractor or "unknown-supplier")
    parties: list[dict[str, Any]] = []
    if entity:
        parties.append({"id": buyer_id, "name": entity, "roles": ["buyer", "procuringEntity"]})
    if contractor:
        supplier_party: dict[str, Any] = {
            "id": supplier_id,
            "name": contractor,
            "roles": ["supplier"],
        }
        _stamp_supplier_portal_descriptors(
            supplier_party,
            portal_class=portal_class,
            asset_range=asset_range,
            employee_count=employee_count,
        )
        parties.append(supplier_party)

    tender: dict[str, Any] = {
        "id": ocid,
        "title": title or ocid,
        "procuringEntity": {"id": buyer_id, "name": entity} if entity else None,
        "nlStateCode": _ANAMBRA_STATE_CODE,
        "nlFiscalYear": fiscal_year,
    }
    _apply_portal_listing_fields(
        tender,
        status_raw=_cell(row, columns.get("status")),
        publication_raw=_cell(row, columns.get("publication_date")),
        portal_class=portal_class,
    )
    if amount is not None:
        tender["value"] = {"amount": amount, "currency": "NGN"}

    awards: list[dict[str, Any]] = []
    if contractor:
        # Legacy identity: {ocid}-award (spec 0043 — not an OCP convergence target).
        award: dict[str, Any] = {
            "id": f"{ocid}-award",
            "suppliers": [{"id": supplier_id, "name": contractor}],
        }
        if amount is not None:
            award["value"] = {"amount": amount, "currency": "NGN"}
        if award_date is not None:
            award["date"] = f"{award_date}T00:00:00Z"
        awards.append(award)

    release: dict[str, Any] = {
        "ocid": ocid,
        "parties": parties,
        "tender": {k: v for k, v in tender.items() if v is not None},
        "awards": awards,
        "meta": {"portal": "anambra-html-table", "source_columns": len(row)},
    }
    if entity:
        release["buyer"] = {"id": buyer_id, "name": entity}
    return release


def anambra_html_to_ocds_package(
    html: bytes,
    *,
    max_rows: int | None = None,
) -> dict[str, Any]:
    """Convert Anambra awarded_contracts HTML into an OCDS release package.

    Column indices come from header labels (see ``_ANAMBRA_HEADER_ALIASES``).
    Amounts that fail ``parse_naira_amount`` are omitted — never invented.
    """
    releases: list[dict[str, Any]] = []
    seen: set[str] = set()
    columns: dict[str, int] | None = None
    for row in extract_table_rows(html):
        if columns is None:
            maybe = resolve_anambra_column_map(row)
            if maybe is not None:
                columns = maybe
                continue
        if columns is None:
            continue
        if _looks_like_header_row(row):
            continue
        release = anambra_row_to_ocds_release(row, columns)
        if release is None:
            continue
        ocid = str(release["ocid"])
        if ocid in seen:
            continue
        seen.add(ocid)
        releases.append(release)
        if max_rows is not None and len(releases) >= max_rows:
            break
    return {
        "uri": "naijaledger:anambra-html-table",
        "version": "1.1",
        "publishedDate": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "releases": releases,
        "meta": {
            "converter": "anambra_html_to_ocds_package",
            "release_count": len(releases),
        },
    }


def _looks_like_kogi_header(row: list[str]) -> bool:
    joined = " ".join(_normalize_header(cell) for cell in row)
    return all(marker in joined for marker in _KOGI_HEADER_MARKERS)


def _kogi_body_columns(row: list[str]) -> dict[str, int]:
    """Pick Status-present vs Status-absent index map from live row width."""
    # Header is 10 cells. Body with Status has 10; body omitting Status has 9.
    if len(row) >= 10:
        return _KOGI_BODY_WITH_STATUS
    return _KOGI_BODY_NO_STATUS


def kogi_row_to_ocds_release(row: list[str]) -> dict[str, Any] | None:
    """Map one Kogi award_contract_.php body row (9- or 10-cell Status variants)."""
    columns = _kogi_body_columns(row)
    ocid = _cell(row, columns["ocid"])
    if not _OCID.match(ocid):
        return None
    title = _cell(row, columns["title"])
    entity = _cell(row, columns["entity"])
    contractor = _cell(row, columns["contractor"])
    cost_raw = _cell(row, columns["amount"])
    award_raw = _cell(row, columns["award_date"])
    year_raw = _cell(row, columns["year"])
    publication_raw = _cell(row, columns["publication_date"])
    status_raw = _cell(row, columns.get("status"))
    amount = parse_naira_amount(cost_raw)
    award_date = parse_portal_date(award_raw)
    fiscal_year = parse_fiscal_year(year_raw) or _year_from_text(year_raw)

    buyer_id = _party_id("buyer", entity or "unknown-agency")
    supplier_id = _party_id("supplier", contractor or "unknown-supplier")
    parties: list[dict[str, Any]] = []
    if entity:
        parties.append({"id": buyer_id, "name": entity, "roles": ["buyer", "procuringEntity"]})
    if contractor:
        parties.append({"id": supplier_id, "name": contractor, "roles": ["supplier"]})

    tender: dict[str, Any] = {
        "id": ocid,
        "title": title or ocid,
        "procuringEntity": {"id": buyer_id, "name": entity} if entity else None,
        "nlStateCode": _KOGI_STATE_CODE,
        "nlFiscalYear": fiscal_year,
    }
    _apply_portal_listing_fields(
        tender,
        status_raw=status_raw,  # blank only when Status cell is absent — never invent.
        publication_raw=publication_raw,
    )
    if amount is not None:
        tender["value"] = {"amount": amount, "currency": "NGN"}

    awards: list[dict[str, Any]] = []
    if contractor:
        award: dict[str, Any] = {
            "id": f"{ocid}:award:0",
            "suppliers": [{"id": supplier_id, "name": contractor}],
        }
        if amount is not None:
            award["value"] = {"amount": amount, "currency": "NGN"}
        if award_date is not None:
            award["date"] = f"{award_date}T00:00:00Z"
        awards.append(award)

    release: dict[str, Any] = {
        "ocid": ocid,
        "parties": parties,
        "tender": {k: v for k, v in tender.items() if v is not None},
        "awards": awards,
        "meta": {
            "portal": "kogi-html-awarded-contracts",
            "method_version": _KOGI_METHOD_VERSION,
            "source_columns": len(row),
            "status_column_absent": "status" not in columns,
        },
    }
    if entity:
        release["buyer"] = {"id": buyer_id, "name": entity}
    return release


def kogi_html_to_ocds_package(
    html: bytes,
    *,
    max_rows: int | None = None,
) -> dict[str, Any]:
    """Convert Kogi award_contract_.php HTML into an OCDS release package."""
    releases: list[dict[str, Any]] = []
    seen: set[str] = set()
    saw_header = False
    for row in extract_table_rows(html):
        if not saw_header:
            if _looks_like_kogi_header(row):
                saw_header = True
            continue
        if _looks_like_header_row(row) or _looks_like_kogi_header(row):
            continue
        release = kogi_row_to_ocds_release(row)
        if release is None:
            continue
        ocid = str(release["ocid"])
        if ocid in seen:
            continue
        seen.add(ocid)
        releases.append(release)
        if max_rows is not None and len(releases) >= max_rows:
            break
    return {
        "uri": "naijaledger:kogi-html-awarded-contracts",
        "version": "1.1",
        "publishedDate": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "releases": releases,
        "meta": {
            "converter": "kogi_html_to_ocds_package",
            "method_version": _KOGI_METHOD_VERSION,
            "release_count": len(releases),
        },
    }


def _stable_synthetic_ocid(prefix: str, *parts: str) -> str:
    material = "|".join(part.strip() for part in parts)
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}{digest}"


def resolve_sokoto_column_map(header_row: list[str]) -> dict[str, int] | None:
    return _header_column_map(
        header_row,
        _SOKOTO_HEADER_ALIASES,
        required=_SOKOTO_REQUIRED,
    )


def sokoto_row_to_ocds_release(
    row: list[str],
    columns: dict[str, int],
) -> dict[str, Any] | None:
    """Map one Sokoto contract-award publications row. Synthetic OCID; no invention."""
    title = _cell(row, columns.get("title"))
    entity = _cell(row, columns.get("entity"))
    contractor = _cell(row, columns.get("contractor"))
    cost_raw = _cell(row, columns.get("amount"))
    if not title or not entity or not contractor:
        return None
    amount = parse_naira_amount(cost_raw)
    award_raw = _cell(row, columns.get("award_date"))
    duration_raw = _cell(row, columns.get("duration"))
    award_date = parse_portal_date(award_raw)
    fiscal_year = _year_from_text(award_raw) if award_raw else None
    ocid = _stable_synthetic_ocid(
        _SOKOTO_OCID_PREFIX,
        entity,
        title,
        cost_raw,
        award_raw,
    )

    buyer_id = _party_id("buyer", entity)
    supplier_id = _party_id("supplier", contractor)
    parties: list[dict[str, Any]] = [
        {"id": buyer_id, "name": entity, "roles": ["buyer", "procuringEntity"]},
        {"id": supplier_id, "name": contractor, "roles": ["supplier"]},
    ]

    tender: dict[str, Any] = {
        "id": ocid,
        "title": title,
        "procuringEntity": {"id": buyer_id, "name": entity},
        "nlStateCode": _SOKOTO_STATE_CODE,
        "nlFiscalYear": fiscal_year,
    }
    if amount is not None:
        tender["value"] = {"amount": amount, "currency": "NGN"}

    award: dict[str, Any] = {
        "id": f"{ocid}:award:0",
        "suppliers": [{"id": supplier_id, "name": contractor}],
    }
    if amount is not None:
        award["value"] = {"amount": amount, "currency": "NGN"}
    if award_date is not None:
        award["date"] = f"{award_date}T00:00:00Z"

    meta: dict[str, Any] = {
        "portal": "sokoto-html-award-publications",
        "method_version": _SOKOTO_METHOD_VERSION,
        "source_columns": len(row),
        "ocid_synthetic": True,
        "coverage": "homepage-award-table-only",
    }
    # Persist real durations via the normalizer allowlist (same path as Lagos).
    if duration_raw and duration_raw not in {"—", "-", "~", "n/a", "N/A"}:
        meta["contract_duration"] = duration_raw

    return {
        "ocid": ocid,
        "parties": parties,
        "buyer": {"id": buyer_id, "name": entity},
        "tender": {k: v for k, v in tender.items() if v is not None},
        "awards": [award],
        "meta": meta,
    }


def _looks_like_sokoto_notice_header(row: list[str]) -> bool:
    joined = " ".join(_normalize_header(cell) for cell in row)
    return "project name" in joined and "opening date" in joined


def sokoto_html_to_ocds_package(
    html: bytes,
    *,
    max_rows: int | None = None,
) -> dict[str, Any]:
    """Convert Sokoto homepage contract-award publications HTML → OCDS package.

    Only rows under the award-publications header are parsed. A later non-award
    header (e.g. tender notices) clears the column map so notice body rows never
    become awards.
    """
    releases: list[dict[str, Any]] = []
    seen: set[str] = set()
    columns: dict[str, int] | None = None
    for row in extract_table_rows(html):
        maybe = resolve_sokoto_column_map(row)
        if maybe is not None:
            columns = maybe
            continue
        # Leave the award section when another table header appears.
        if _looks_like_sokoto_notice_header(row) or _looks_like_header_row(row):
            columns = None
            continue
        if columns is None:
            continue
        release = sokoto_row_to_ocds_release(row, columns)
        if release is None:
            continue
        ocid = str(release["ocid"])
        if ocid in seen:
            continue
        seen.add(ocid)
        releases.append(release)
        if max_rows is not None and len(releases) >= max_rows:
            break
    return {
        "uri": "naijaledger:sokoto-html-award-publications",
        "version": "1.1",
        "publishedDate": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "releases": releases,
        "meta": {
            "converter": "sokoto_html_to_ocds_package",
            "method_version": _SOKOTO_METHOD_VERSION,
            "release_count": len(releases),
            "coverage": "homepage-award-table-only",
        },
    }


def extract_benue_awards(html: bytes) -> list[dict[str, Any]]:
    """Parse ``data-page-data`` awards array from Benue all-awards HTML."""
    text = html.decode("utf-8", errors="replace")
    match = _DATA_PAGE_ATTR.search(text)
    if match is None:
        return []
    raw = unescape(match.group(1))
    try:
        payload: Any = json.loads(raw)
    except json.JSONDecodeError:
        return []

    def _find(node: Any) -> list[dict[str, Any]] | None:
        if isinstance(node, dict):
            awards = node.get("awards")
            if isinstance(awards, list):
                return [row for row in awards if isinstance(row, dict)]
            for value in node.values():
                found = _find(value)
                if found is not None:
                    return found
        elif isinstance(node, list):
            for item in node:
                found = _find(item)
                if found is not None:
                    return found
        return None

    found = _find(payload)
    return found or []


def benue_award_to_ocds_release(row: dict[str, Any]) -> dict[str, Any] | None:
    """Map one Benue data-page-data award. Publisher id → synthetic OCID."""
    raw_id = row.get("id")
    title = str(row.get("title") or "").strip()
    entity = str(row.get("ministry") or "").strip()
    contractor = str(row.get("contractor") or "").strip()
    # Ministry may be null on live rows that still have id/title/contractor/amount.
    if raw_id is None or not title or not contractor:
        return None
    ocid = f"{_BENUE_OCID_PREFIX}{raw_id}"
    amount = parse_naira_amount(str(row.get("amount") or ""))
    year_raw = str(row.get("year") or "").strip()
    fiscal_year = parse_fiscal_year(year_raw) or _year_from_text(year_raw)
    award_status = str(row.get("award_status") or "").strip()
    project_status = str(row.get("project_status") or "").strip()
    status_raw = award_status or project_status
    location_raw = str(row.get("project_location") or "").strip()
    lga = normalize_lga(location_raw) if location_raw else None

    # Live rows can omit ministry; keep the award with an explicit unknown buyer.
    buyer_name = entity or "Unknown agency"
    buyer_id = _party_id("buyer", buyer_name)
    supplier_id = _party_id("supplier", contractor)
    parties: list[dict[str, Any]] = [
        {"id": buyer_id, "name": buyer_name, "roles": ["buyer", "procuringEntity"]},
        {"id": supplier_id, "name": contractor, "roles": ["supplier"]},
    ]

    tender: dict[str, Any] = {
        "id": ocid,
        "title": title,
        "procuringEntity": {"id": buyer_id, "name": buyer_name},
        "nlStateCode": _BENUE_STATE_CODE,
        "nlFiscalYear": fiscal_year,
        "nlLga": lga,
    }
    _apply_portal_listing_fields(tender, status_raw=status_raw, publication_raw="")
    if amount is not None:
        tender["value"] = {"amount": amount, "currency": "NGN"}

    award: dict[str, Any] = {
        "id": f"{ocid}:award:0",
        "suppliers": [{"id": supplier_id, "name": contractor}],
    }
    if amount is not None:
        award["value"] = {"amount": amount, "currency": "NGN"}

    meta: dict[str, Any] = {
        "portal": "benue-data-page-awards",
        "method_version": _BENUE_METHOD_VERSION,
        "publisher_award_id": raw_id,
        "ocid_synthetic": True,
    }
    if award_status:
        meta["award_status"] = award_status
    if project_status:
        meta["project_status"] = project_status

    return {
        "ocid": ocid,
        "parties": parties,
        "buyer": {"id": buyer_id, "name": buyer_name},
        "tender": {k: v for k, v in tender.items() if v is not None},
        "awards": [award],
        "meta": meta,
    }


def benue_html_to_ocds_package(
    html: bytes,
    *,
    max_rows: int | None = None,
) -> dict[str, Any]:
    """Convert Benue all-awards ``data-page-data`` HTML into an OCDS package."""
    releases: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in extract_benue_awards(html):
        release = benue_award_to_ocds_release(row)
        if release is None:
            continue
        ocid = str(release["ocid"])
        if ocid in seen:
            continue
        seen.add(ocid)
        releases.append(release)
        if max_rows is not None and len(releases) >= max_rows:
            break
    return {
        "uri": "naijaledger:benue-data-page-awards",
        "version": "1.1",
        "publishedDate": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "releases": releases,
        "meta": {
            "converter": "benue_html_to_ocds_package",
            "method_version": _BENUE_METHOD_VERSION,
            "release_count": len(releases),
        },
    }


_HTML_TAG = re.compile(r"<[^>]+>")


def _strip_tags(raw: str) -> str:
    return re.sub(r"\s+", " ", _HTML_TAG.sub(" ", raw)).strip()


def adamawa_card_to_ocds_release(card_html: str) -> dict[str, Any] | None:
    """Map one Adamawa list card. ₦0 is stored as 0; contractor absent on list."""
    href = _ADAMAWA_HREF.search(card_html)
    if href is None:
        return None
    ocid = href.group(1).strip()
    if not _OCID.match(ocid):
        return None
    title_m = _ADAMAWA_TITLE.search(card_html)
    entity_m = _ADAMAWA_ENTITY.search(card_html)
    amount_m = _ADAMAWA_AMOUNT.search(card_html)
    date_m = _ADAMAWA_DATE.search(card_html)
    status_m = _ADAMAWA_STATUS.search(card_html)
    title = unescape(_strip_tags(title_m.group(1))) if title_m else ""
    entity = unescape(_strip_tags(entity_m.group(1))) if entity_m else ""
    cost_raw = _strip_tags(amount_m.group(1)) if amount_m else ""
    amount = parse_naira_amount(cost_raw) if cost_raw else None
    list_date = parse_portal_date(date_m.group(1).strip()) if date_m else None
    status_raw = _strip_tags(status_m.group(1)) if status_m else ""
    fiscal_year = _year_from_text(list_date or "") if list_date else None

    buyer_id = _party_id("buyer", entity or "unknown-agency")
    parties: list[dict[str, Any]] = []
    if entity:
        parties.append({"id": buyer_id, "name": entity, "roles": ["buyer", "procuringEntity"]})

    tender: dict[str, Any] = {
        "id": ocid,
        "title": title or ocid,
        "procuringEntity": {"id": buyer_id, "name": entity} if entity else None,
        "nlStateCode": _ADAMAWA_STATE_CODE,
        "nlFiscalYear": fiscal_year,
    }
    # Card calendar is a list date, not publication_date (Explore labels that field).
    _apply_portal_listing_fields(tender, status_raw=status_raw, publication_raw="")
    if list_date is not None:
        tender["nlListDate"] = list_date
    # Recorded zeros stay 0 — do not treat as missing (spec 0050 / #190).
    if amount is not None:
        tender["value"] = {"amount": amount, "currency": "NGN"}

    release: dict[str, Any] = {
        "ocid": ocid,
        "parties": parties,
        "tender": {k: v for k, v in tender.items() if v is not None},
        # List page has no contractor — no invented award/supplier.
        "awards": [],
        "meta": {
            "portal": "adamawa-html-projects",
            "method_version": _ADAMAWA_METHOD_VERSION,
            "list_page": True,
            "contractor_absent_on_list": True,
        },
    }
    if entity:
        release["buyer"] = {"id": buyer_id, "name": entity}
    return release


def adamawa_html_to_ocds_package(
    html: bytes,
    *,
    max_rows: int | None = None,
) -> dict[str, Any]:
    """Convert Adamawa projects list HTML (one or many pages concatenated) → OCDS."""
    text = html.decode("utf-8", errors="replace")
    releases: list[dict[str, Any]] = []
    seen: set[str] = set()
    for match in _ADAMAWA_CARD.finditer(text):
        release = adamawa_card_to_ocds_release(match.group(0))
        if release is None:
            continue
        ocid = str(release["ocid"])
        if ocid in seen:
            continue
        seen.add(ocid)
        releases.append(release)
        if max_rows is not None and len(releases) >= max_rows:
            break
    return {
        "uri": "naijaledger:adamawa-html-projects",
        "version": "1.1",
        "publishedDate": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "releases": releases,
        "meta": {
            "converter": "adamawa_html_to_ocds_package",
            "method_version": _ADAMAWA_METHOD_VERSION,
            "release_count": len(releases),
            "coverage": "projects-list-cards",
        },
    }
