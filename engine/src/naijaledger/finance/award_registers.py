"""Lagos award-register PDF + Jigawa contract XLSX → OCDS release packages.

Specs: 0045 (#192), 0046 (#193). Never invent amounts or missing fields.
"""

from __future__ import annotations

import hashlib
import io
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from naijaledger.extract.docling_map import blocks_from_docling_dict
from naijaledger.finance.html_portal import parse_naira_amount, parse_portal_date
from naijaledger.finance.ocds import amount_to_kobo

LAGOS_METHOD_VERSION = "lagos-award-register-1"
JIGAWA_METHOD_VERSION = "jigawa-contract-xlsx-1"
LAGOS_STATE_CODE = "LA"
JIGAWA_STATE_CODE = "JI"
LAGOS_OCID_PREFIX = "ocds-nl-la-"
JIGAWA_OCID_PREFIX = "ocds-nl-ji-"

_LAGOS_HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "entity": ("mda",),
    "title": ("project description",),
    "amount": ("amount",),
    "contractor": ("contractor",),
    "duration": ("contract duration",),
    "award_date": ("date of registration of letter of award in ppa", "date of registr"),
}
_LAGOS_REQUIRED = ("entity", "title", "amount", "contractor")

_JIGAWA_HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "entity": ("name of procuring entity",),
    "title": ("project title",),
    "description": ("project description",),
    "year": ("project approval year",),
    "award_date": ("award date",),
    "contract_no": ("contract no.", "contract no"),
    "amount": ("award amount",),
    "contractor": (
        "name of contractors/ suppliers",
        "name of contractors/suppliers",
        "name of contractors",
    ),
    "address": (
        "address of contractors/ suppliers",
        "address of contractors/suppliers",
        "address of contractors",
    ),
    "duration": ("contract duration", "duration"),
}
_JIGAWA_REQUIRED = ("entity", "title", "contractor", "amount")
_BANNER_TITLES = frozenset(
    {
        "total",
        "grand total",
        "sub total",
        "subtotal",
        "health sector",
        "education sector",
        "works sector",
    }
)

_AWARD_REGISTER_NAME = re.compile(r"award[-_\s]?register", re.IGNORECASE)
_YEAR = re.compile(r"\b((?:19|20)\d{2})\b")


def _norm_header(cell: str) -> str:
    return re.sub(r"\s+", " ", str(cell).strip().lower())


def _party_id(prefix: str, name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48] or "unknown"
    return f"{prefix}-{slug}"


def _stable_ocid(prefix: str, *parts: str) -> str:
    material = "|".join(part.strip() for part in parts)
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}{digest}"


def _slug_ocid(prefix: str, raw: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", raw.strip()).strip("-")[:64]
    if not slug:
        return _stable_ocid(prefix, raw)
    return f"{prefix}{slug}"


def _cell(row: list[str], index: int | None) -> str:
    if index is None or index < 0 or index >= len(row):
        return ""
    return str(row[index]).strip()


def _header_map(
    header_row: list[str],
    aliases: dict[str, tuple[str, ...]],
    *,
    required: tuple[str, ...],
) -> dict[str, int] | None:
    normalized = [_norm_header(cell) for cell in header_row]
    found: dict[str, int] = {}
    for field, field_aliases in aliases.items():
        # Prefer exact header match so short aliases (e.g. ``amount``) do not
        # bind to longer neighbours like ``amount in words``.
        for index, label in enumerate(normalized):
            if any(label == alias for alias in field_aliases):
                found[field] = index
                break
        if field in found:
            continue
        for index, label in enumerate(normalized):
            if any(label.startswith(alias) for alias in field_aliases):
                found[field] = index
                break
    if any(field not in found for field in required):
        return None
    return found


def _parse_amount(raw: str) -> float | None:
    cleaned = raw.strip().replace("\xa0", " ")
    if not cleaned:
        return None
    parsed = parse_naira_amount(cleaned)
    if parsed is not None:
        if parsed != parsed or parsed in (float("inf"), float("-inf")):
            return None
        return parsed
    # Plain numeric cells from openpyxl (no currency symbol).
    try:
        value = float(re.sub(r"[,\s]", "", cleaned))
    except ValueError:
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return value


def _year_from(*texts: str) -> int | None:
    for text in texts:
        match = _YEAR.search(text or "")
        if match is not None:
            return int(match.group(1))
    return None


def _iso_datetime(date_iso: str | None) -> str | None:
    if date_iso is None:
        return None
    return f"{date_iso}T00:00:00Z"


def is_lagos_award_register_url(url: str) -> bool:
    path = urlparse(url).path
    name = path.rsplit("/", 1)[-1]
    return bool(_AWARD_REGISTER_NAME.search(name)) and name.lower().endswith(".pdf")


def is_jigawa_award_xlsx_url(url: str) -> bool:
    path = urlparse(url).path.lower()
    return path.endswith(".xlsx") and "/storage/contracts/reports/" in path


def is_budget_appropriation_candidate(*, title: str | None, url: str) -> bool:
    blob = f"{title or ''} {url}".lower()
    if "appropriation" not in blob:
        return False
    # Prefer Act; still accept Bill if that is what was archived.
    return True


def lagos_award_rows_to_ocds_package(
    rows: list[list[str]],
    *,
    pages: list[int | None] | None = None,
    max_rows: int | None = None,
) -> dict[str, Any]:
    """Map flattened award-register table rows (including headers) → OCDS package."""
    releases: list[dict[str, Any]] = []
    seen: set[str] = set()
    columns: dict[str, int] | None = None
    for index, row in enumerate(rows):
        if not row or not any(str(cell).strip() for cell in row):
            continue
        maybe = _header_map(row, _LAGOS_HEADER_ALIASES, required=_LAGOS_REQUIRED)
        if maybe is not None:
            columns = maybe
            continue
        if columns is None:
            continue
        release = _lagos_row_to_release(
            row,
            columns,
            page=pages[index] if pages is not None and index < len(pages) else None,
        )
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
        "uri": "naijaledger:lagos-award-register",
        "version": "1.1",
        "publishedDate": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "releases": releases,
        "meta": {
            "converter": "lagos_award_rows_to_ocds_package",
            "method_version": LAGOS_METHOD_VERSION,
            "release_count": len(releases),
        },
    }


def _lagos_row_to_release(
    row: list[str],
    columns: dict[str, int],
    *,
    page: int | None,
) -> dict[str, Any] | None:
    entity = _cell(row, columns.get("entity"))
    title = _cell(row, columns.get("title"))
    contractor = _cell(row, columns.get("contractor"))
    amount_raw = _cell(row, columns.get("amount"))
    award_raw = _cell(row, columns.get("award_date"))
    duration = _cell(row, columns.get("duration"))
    if not entity and not title and not contractor:
        return None
    # Skip continued header echoes / SN-only noise.
    sn = _cell(row, 0)
    if _norm_header(sn) in {"sn", "s/n"}:
        return None
    amount = _parse_amount(amount_raw)
    award_date = parse_portal_date(award_raw)
    if award_date is None and award_raw:
        # Lagos registers use day-first slash dates (Nigeria).
        for fmt in ("%d/%m/%Y", "%d-%m-%Y"):
            try:
                award_date = datetime.strptime(award_raw.strip(), fmt).date().isoformat()
                break
            except ValueError:
                continue
    ocid = _stable_ocid(
        LAGOS_OCID_PREFIX,
        entity,
        title,
        amount_raw,
        contractor,
        award_raw,
    )
    buyer_id = _party_id("buyer", entity or "unknown-agency")
    supplier_id = _party_id("supplier", contractor or "unknown-supplier")
    parties: list[dict[str, Any]] = []
    if entity:
        parties.append({"id": buyer_id, "name": entity, "roles": ["buyer", "procuringEntity"]})
    if contractor:
        parties.append({"id": supplier_id, "name": contractor, "roles": ["supplier"]})

    fiscal_year = _year_from(award_date or "", award_raw, title)
    tender: dict[str, Any] = {
        "id": ocid,
        "title": title or ocid,
        "procuringEntity": {"id": buyer_id, "name": entity} if entity else None,
        "nlStateCode": LAGOS_STATE_CODE,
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
        iso = _iso_datetime(award_date)
        if iso is not None:
            award["date"] = iso
        awards.append(award)

    meta: dict[str, Any] = {
        "portal": "lagos-award-register",
        "method_version": LAGOS_METHOD_VERSION,
    }
    if duration:
        meta["contract_duration"] = duration
    if page is not None:
        meta["page"] = page
    # Provenance tip: kobo when amount parsed (never invent).
    if amount is not None:
        meta["amount_kobo"] = amount_to_kobo(amount)

    release: dict[str, Any] = {
        "ocid": ocid,
        "parties": parties,
        "tender": {k: v for k, v in tender.items() if v is not None},
        "awards": awards,
        "meta": meta,
    }
    if entity:
        release["buyer"] = {"id": buyer_id, "name": entity}
    return release


def lagos_docling_dict_to_ocds_package(
    docling_dict: dict[str, Any],
    *,
    max_rows: int | None = None,
) -> dict[str, Any]:
    rows: list[list[str]] = []
    pages: list[int | None] = []
    for block in blocks_from_docling_dict(docling_dict):
        if block["kind"] != "table":
            continue
        table_rows = block["payload"].get("rows") or []
        page = block.get("page")
        for table_row in table_rows:
            rows.append([str(cell) for cell in table_row])
            pages.append(page if isinstance(page, int) else None)
    return lagos_award_rows_to_ocds_package(rows, pages=pages, max_rows=max_rows)


def lagos_pdf_to_ocds_package(data: bytes, *, max_rows: int | None = None) -> dict[str, Any]:
    from tempfile import NamedTemporaryFile

    from docling.document_converter import DocumentConverter

    with NamedTemporaryFile(suffix=".pdf") as tmp:
        tmp.write(data)
        tmp.flush()
        converted = DocumentConverter().convert(tmp.name)
        docling_dict = converted.document.export_to_dict()
    return lagos_docling_dict_to_ocds_package(docling_dict, max_rows=max_rows)


def jigawa_award_rows_to_ocds_package(
    rows: list[list[str]],
    *,
    max_rows: int | None = None,
) -> dict[str, Any]:
    releases: list[dict[str, Any]] = []
    seen: set[str] = set()
    columns: dict[str, int] | None = None
    for row in rows:
        if not row or not any(str(cell).strip() for cell in row):
            continue
        maybe = _header_map(row, _JIGAWA_HEADER_ALIASES, required=_JIGAWA_REQUIRED)
        if maybe is not None:
            columns = maybe
            continue
        if columns is None:
            continue
        release = _jigawa_row_to_release(row, columns)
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
        "uri": "naijaledger:jigawa-contract-xlsx",
        "version": "1.1",
        "publishedDate": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "releases": releases,
        "meta": {
            "converter": "jigawa_award_rows_to_ocds_package",
            "method_version": JIGAWA_METHOD_VERSION,
            "release_count": len(releases),
        },
    }


def _jigawa_row_to_release(
    row: list[str],
    columns: dict[str, int],
) -> dict[str, Any] | None:
    entity = _cell(row, columns.get("entity"))
    title = _cell(row, columns.get("title")) or _cell(row, columns.get("description"))
    contractor = _cell(row, columns.get("contractor"))
    amount_raw = _cell(row, columns.get("amount"))
    award_raw = _cell(row, columns.get("award_date"))
    contract_no = _cell(row, columns.get("contract_no"))
    year_raw = _cell(row, columns.get("year"))
    address = _cell(row, columns.get("address"))
    duration = _cell(row, columns.get("duration"))
    if _norm_header(entity).startswith("name of procuring"):
        return None
    if "ocds format" in _norm_header(entity):
        return None
    # Section banners / totals: not awards (spec 0046).
    if _norm_header(title) in _BANNER_TITLES or _norm_header(entity) in _BANNER_TITLES:
        return None
    # Require a contract number, or both title and contractor.
    if not contract_no and not (title and contractor):
        return None

    amount = _parse_amount(amount_raw)
    award_date = parse_portal_date(award_raw)
    if award_date is None and award_raw:
        text = award_raw.strip()
        if " " in text:
            text = text.split()[0]
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y"):
            try:
                award_date = datetime.strptime(text, fmt).date().isoformat()
                break
            except ValueError:
                continue

    if contract_no:
        ocid = _slug_ocid(JIGAWA_OCID_PREFIX, contract_no)
    else:
        ocid = _stable_ocid(
            JIGAWA_OCID_PREFIX,
            entity,
            title,
            amount_raw,
            contractor,
            award_raw,
        )

    buyer_id = _party_id("buyer", entity or "unknown-agency")
    supplier_id = _party_id("supplier", contractor or "unknown-supplier")
    parties: list[dict[str, Any]] = []
    if entity:
        parties.append({"id": buyer_id, "name": entity, "roles": ["buyer", "procuringEntity"]})
    if contractor:
        parties.append({"id": supplier_id, "name": contractor, "roles": ["supplier"]})

    fiscal_year = _year_from(year_raw, award_date or "", award_raw)
    tender: dict[str, Any] = {
        "id": ocid,
        "title": title or contract_no or ocid,
        "procuringEntity": {"id": buyer_id, "name": entity} if entity else None,
        "nlStateCode": JIGAWA_STATE_CODE,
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
        iso = _iso_datetime(award_date)
        if iso is not None:
            award["date"] = iso
        awards.append(award)

    meta: dict[str, Any] = {
        "portal": "jigawa-contract-xlsx",
        "method_version": JIGAWA_METHOD_VERSION,
    }
    if contract_no:
        meta["contract_no"] = contract_no
    if address:
        meta["address"] = address
    if duration:
        meta["contract_duration"] = duration

    release: dict[str, Any] = {
        "ocid": ocid,
        "parties": parties,
        "tender": {k: v for k, v in tender.items() if v is not None},
        "awards": awards,
        "meta": meta,
    }
    if entity:
        release["buyer"] = {"id": buyer_id, "name": entity}
    return release


def jigawa_xlsx_to_ocds_package(data: bytes, *, max_rows: int | None = None) -> dict[str, Any]:
    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        all_rows: list[list[str]] = []
        for sheet_name in workbook.sheetnames:
            if _norm_header(sheet_name) in {"general info", "guide"}:
                continue
            sheet = workbook[sheet_name]
            for row in sheet.iter_rows(values_only=True):
                cells = ["" if cell is None else str(cell).strip() for cell in row]
                if any(cells):
                    all_rows.append(cells)
        return jigawa_award_rows_to_ocds_package(all_rows, max_rows=max_rows)
    finally:
        workbook.close()
