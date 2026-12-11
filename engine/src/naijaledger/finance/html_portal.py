"""Parse state OCDS portal HTML award tables into release packages.

Ekiti uses a fixed column layout (sampled 2026-07-11). Anambra uses a
header-name map (probed 2026-12-11 on awarded_contracts.php) so layout drift
is caught by missing headers rather than silent column shifts.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Any

from naijaledger.finance.geo import normalize_lga, parse_fiscal_year

_NAIRA_AMOUNT = re.compile(
    r"^[₦N]?\s*([\d,]+(?:\.\d+)?)\s*$",
    re.IGNORECASE,
)
_OCID = re.compile(r"^ocds-[a-z0-9]+-.+", re.IGNORECASE)

# Ekiti Procurements table column layout (sampled 2026-07-11).
_COL_TITLE = 1
_COL_ENTITY = 2
_COL_OCID = 3
_COL_COST = 4
_COL_CONTRACTOR = 5
_COL_YEAR = 9
_COL_AWARD_DATE = 12
_COL_LOCATION = 14
_EKITI_STATE_CODE = "EK"
_ANAMBRA_STATE_CODE = "AN"

# Anambra awarded_contracts.php headers (probed 2026-12-11). Keys are logical
# fields; values are accepted header labels (case-insensitive, whitespace-folded).
# Index map when headers match exactly (SNO=0 … Award Date=9) is derived at parse
# time — do not hard-code Ekiti indices for Anambra.
_ANAMBRA_HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "ocid": ("ocid id", "ocid"),
    "entity": ("procuring entity", "ministry", "entity"),
    "title": ("project title", "project name", "title"),
    "amount": ("contract amount", "project cost", "amount"),
    "contractor": ("contractor/supplier", "contractor", "supplier"),
    "year": ("budget year", "year"),
    "award_date": ("award date",),
}
_ANAMBRA_REQUIRED_FIELDS = ("ocid", "title", "entity", "contractor", "amount")


class _TableExtractor(HTMLParser):
    """Minimal HTML table extractor (td + th) without pulling in BeautifulSoup."""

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
        elif lowered in ("td", "th"):
            self._in_cell = True
            self._cell = ""

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        if lowered in ("td", "th") and self._in_cell:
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
    # Drop trailing time when present (e.g. "29-06-2026 13:29:29").
    if "T" in text:
        text = text.split("T", 1)[0].strip()
    elif re.match(r"^\d{1,2}-\d{1,2}-\d{4}\s+\d", text):
        text = text.split(None, 1)[0]
    for fmt in (
        "%A, %B %d, %Y",
        "%B %d, %Y",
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
    return "ocid" in joined and "project" in joined


def _normalize_header_label(raw: str) -> str:
    return re.sub(r"\s+", " ", raw.strip().lower())


def resolve_anambra_column_map(header_row: list[str]) -> dict[str, int] | None:
    """Map Anambra logical fields → column indices from a header row.

    Returns None when required headers are missing (layout drift).
    """
    labels = [_normalize_header_label(cell) for cell in header_row]
    resolved: dict[str, int] = {}
    for field, aliases in _ANAMBRA_HEADER_ALIASES.items():
        for index, label in enumerate(labels):
            if label in aliases:
                resolved[field] = index
                break
    if any(field not in resolved for field in _ANAMBRA_REQUIRED_FIELDS):
        return None
    return resolved


def _party_id(prefix: str, name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48] or "unknown"
    return f"{prefix}-{slug}"


def _cells_to_ocds_release(
    *,
    ocid: str,
    title: str,
    entity: str,
    contractor: str,
    cost_raw: str,
    award_raw: str,
    year_raw: str,
    location_raw: str,
    state_code: str,
    portal: str,
    source_columns: int,
) -> dict[str, Any] | None:
    if not _OCID.match(ocid):
        return None
    amount = parse_naira_amount(cost_raw)
    award_date = parse_portal_date(award_raw)
    fiscal_year = parse_fiscal_year(year_raw)
    lga = normalize_lga(location_raw) if location_raw else None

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
        # NaijaLedger extension fields (read by ocds._normalize_tender).
        "nlStateCode": state_code,
        "nlLga": lga,
        "nlFiscalYear": fiscal_year,
    }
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
        "meta": {"portal": portal, "source_columns": source_columns},
    }
    if entity:
        release["buyer"] = {"id": buyer_id, "name": entity}
    return release


def row_to_ocds_release(row: list[str]) -> dict[str, Any] | None:
    """Ekiti fixed-index row → OCDS release."""
    if len(row) <= _COL_OCID:
        return None
    return _cells_to_ocds_release(
        ocid=row[_COL_OCID].strip(),
        title=row[_COL_TITLE].strip() if len(row) > _COL_TITLE else "",
        entity=row[_COL_ENTITY].strip() if len(row) > _COL_ENTITY else "",
        contractor=row[_COL_CONTRACTOR].strip() if len(row) > _COL_CONTRACTOR else "",
        cost_raw=row[_COL_COST].strip() if len(row) > _COL_COST else "",
        award_raw=row[_COL_AWARD_DATE].strip() if len(row) > _COL_AWARD_DATE else "",
        year_raw=row[_COL_YEAR].strip() if len(row) > _COL_YEAR else "",
        location_raw=row[_COL_LOCATION].strip() if len(row) > _COL_LOCATION else "",
        state_code=_EKITI_STATE_CODE,
        portal="ekiti-html-table",
        source_columns=len(row),
    )


def anambra_row_to_ocds_release(
    row: list[str],
    column_map: dict[str, int],
) -> dict[str, Any] | None:
    """Anambra header-mapped row → OCDS release. Unparseable amounts stay null."""

    def cell(field: str) -> str:
        index = column_map.get(field)
        if index is None or index >= len(row):
            return ""
        return row[index].strip()

    return _cells_to_ocds_release(
        ocid=cell("ocid"),
        title=cell("title"),
        entity=cell("entity"),
        contractor=cell("contractor"),
        cost_raw=cell("amount"),
        award_raw=cell("award_date"),
        year_raw=cell("year"),
        location_raw="",
        state_code=_ANAMBRA_STATE_CODE,
        portal="anambra-html-table",
        source_columns=len(row),
    )


def _package_from_releases(
    releases: list[dict[str, Any]],
    *,
    uri: str,
    converter: str,
) -> dict[str, Any]:
    return {
        "uri": uri,
        "version": "1.1",
        "publishedDate": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "releases": releases,
        "meta": {
            "converter": converter,
            "release_count": len(releases),
        },
    }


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
    return _package_from_releases(
        releases,
        uri="naijaledger:ekiti-html-table",
        converter="ekiti_html_to_ocds_package",
    )


def anambra_html_to_ocds_package(
    html: bytes,
    *,
    max_rows: int | None = None,
) -> dict[str, Any]:
    """Convert Anambra awarded_contracts HTML into an OCDS release package.

    Column indices come from header labels (see ``_ANAMBRA_HEADER_ALIASES``).
    Amounts that fail ``parse_naira_amount`` are omitted — never invented.
    """
    rows = extract_table_rows(html)
    column_map: dict[str, int] | None = None
    data_rows: list[list[str]] = []
    for row in rows:
        if column_map is None and _looks_like_header_row(row):
            column_map = resolve_anambra_column_map(row)
            continue
        data_rows.append(row)

    if column_map is None:
        # thead used <th> only / no "project"+"ocid" header — try first row.
        if rows:
            column_map = resolve_anambra_column_map(rows[0])
            if column_map is not None:
                data_rows = rows[1:]
        if column_map is None:
            return _package_from_releases(
                [],
                uri="naijaledger:anambra-html-table",
                converter="anambra_html_to_ocds_package",
            )

    releases: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in data_rows:
        if _looks_like_header_row(row):
            continue
        release = anambra_row_to_ocds_release(row, column_map)
        if release is None:
            continue
        ocid = str(release["ocid"])
        if ocid in seen:
            continue
        seen.add(ocid)
        releases.append(release)
        if max_rows is not None and len(releases) >= max_rows:
            break
    return _package_from_releases(
        releases,
        uri="naijaledger:anambra-html-table",
        converter="anambra_html_to_ocds_package",
    )
