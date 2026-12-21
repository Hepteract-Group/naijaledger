"""Map appropriation table grids → normalized budget line drafts (specs 0037, 0066)."""

from __future__ import annotations

import hashlib
import logging
import re
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from naijaledger.extract.docling_map import blocks_from_docling_dict
from naijaledger.finance.budget_document import DocumentRole
from naijaledger.finance.ocds import amount_to_kobo

logger = logging.getLogger("naijaledger.finance.budget_map")

_CODE_HEADERS = ("code", "vote", "head", "item code", "economic code")
_DESC_HEADERS = (
    "line item",
    "project name",
    "projectname",
    "description",
    "particulars",
    "details",
    "narrative",
    "item",
)
_AMOUNT_HEADERS = ("amount", "allocated", "allocation", "naira")
_AGENCY_HEADERS = ("agency", "mda", "ministry", "department", "organisation", "organization")
_HEADER_LABELS = frozenset(
    {
        "act",
        "act amount",
        "agency",
        "amount",
        "capital",
        "code",
        "description",
        "line item",
        "mda",
        "no",
        "overhead",
        "personnel",
        "project name",
        "projectname",
        "total allocation",
        "type",
    }
)

RowClass = Literal["leaf", "parent", "total", "unclassified"]
LineStatus = Literal["active", "superseded"]
UnitScale = Literal[1, 1000, 1_000_000]
MAPPER_VERSION = "budget-office-appropriation-3"

_PARENT_LABELS = frozenset(
    {
        "expenditure",
        "personnel cost",
        "overhead cost",
        "capital expenditure",
        "other recurrent cost",
        "other recurrent costs",
        "salary",
        "salaries and wages",
        "purchase of fixed assets",
        "purchase of fixed assets - general",
    }
)
_LINE_ITEM_AS_AGENCY = _PARENT_LABELS | frozenset(
    {
        "total allocation",
        "total personnel",
        "total overhead",
        "total recurrent",
        "total capital",
        "total expenditure",
    }
)


# PostgreSQL bigint. A parsed kobo amount outside this range cannot be stored.
_BIGINT_MIN = -9223372036854775808
_BIGINT_MAX = 9223372036854775807
_AMOUNT_TOKEN = re.compile(r"^-?\d+(?:\.\d+)?$")
_CODE_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9./-]*$")
_PRINTED_CODE = re.compile(r"^(\d{6,})\b")
_NUMBER_COLUMN = re.compile(r"^[:\s]*\d[\d,.\s]*$")
_GROUPED_NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+")
_HEADING_WORDS = frozenset(
    {
        "act",
        "amount",
        "appropriation",
        "code",
        "item",
        "line",
        "lineitem",
        "mount",
        "new",
        "ongoing",
        "ount",
        "type",
        "typeamount",
    }
)


class NormalizedBudgetLine(BaseModel):
    fiscal_year: int
    agency_name: str = Field(min_length=1)
    code: str = Field(min_length=1)
    description: str | None = None
    allocated_amount: int | None = None
    jurisdiction: str = "federal"
    page: int | None = None
    row_class: RowClass = "unclassified"
    unit_scale: UnitScale = 1
    amount_header: str = ""
    source_document_id: UUID | None = None
    source_row_key: str = ""
    document_role: DocumentRole = "authoritative"
    status: LineStatus = "active"
    printed_code: str = ""
    printed_mda_title: str = ""


class BudgetAmountSkip(BaseModel):
    reason: str
    raw_amount: str
    code: str | None = None
    description: str | None = None
    page: int | None = None


class BudgetTableMapStat(BaseModel):
    page: int | None = None
    amount_header: str = ""
    unit_scale: int = 1
    agency_header: str = ""
    description_header: str = ""
    line_count: int = 0
    blank_description_count: int = 0
    leaf_count: int = 0
    parent_count: int = 0
    total_count: int = 0


class BudgetMapResult(BaseModel):
    lines: list[NormalizedBudgetLine]
    skipped: list[BudgetAmountSkip]
    tables: list[BudgetTableMapStat] = Field(default_factory=list)


def _norm_header(cell: str) -> str:
    return re.sub(r"\s+", " ", cell.strip().lower())


def _header_index(headers: list[str], candidates: tuple[str, ...]) -> int | None:
    normalized = [_norm_header(h) for h in headers]
    for candidate in candidates:
        for idx, header in enumerate(normalized):
            if candidate in header:
                return idx
    return None


def _cell(row: list[str], index: int | None) -> str:
    if index is None or index < 0 or index >= len(row):
        return ""
    return str(row[index]).strip()


def _amount_tokens(raw: str) -> list[str]:
    without_currency = raw.replace("₦", " ").replace("NGN", " ").replace("ngn", " ")
    return [part for part in without_currency.split() if part]


def _letters(token: str) -> str:
    return re.sub(r"[^A-Za-z]", "", token).lower()


def _is_heading_token(token: str) -> bool:
    if re.search(r"\d", token):
        return False
    letters = _letters(token)
    if not letters:
        return True
    if letters in _HEADING_WORDS:
        return True
    return any(word in letters for word in ("amount", "appropriat", "lineitem"))


def _parse_amount_token(token: str, *, unit_scale: int) -> int | None:
    cleaned = token.strip()
    if (
        len(cleaned) >= 2
        and cleaned[0] in "[]{}"
        and cleaned[-1] in "[]{}"
        and _AMOUNT_TOKEN.fullmatch(cleaned[1:-1].replace(",", ""))
    ):
        cleaned = cleaned[1:-1]
    elif cleaned[-1:] in "[]{}" and _AMOUNT_TOKEN.fullmatch(cleaned[:-1].replace(",", "")):
        cleaned = cleaned[:-1]
    elif (
        cleaned[:1] in "[]{}"
        and cleaned[1:2].isdigit()
        and _AMOUNT_TOKEN.fullmatch(cleaned[1:].replace(",", ""))
    ):
        cleaned = cleaned[1:]
    cleaned = cleaned.replace(",", "")
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = f"-{cleaned[1:-1]}"
    if _AMOUNT_TOKEN.fullmatch(cleaned) is None:
        return None
    kobo = amount_to_kobo(cleaned)
    if kobo is None:
        return None
    return kobo * unit_scale


def parse_budget_amount_figures(raw: str, *, unit_scale: int = 1) -> tuple[list[int], str | None]:
    """Read printed figures from one amount cell.

    Heading and status words are ignored when a figure remains. Identical
    figures collapse to that one stated amount. Different figures stay
    separate. An unseparated digit run is one token and is not split.
    """
    if not raw or not raw.strip():
        return [], None
    tokens = _amount_tokens(raw)
    if not tokens:
        return [], None
    parsed: list[int] = []
    leftover: list[str] = []
    for token in tokens:
        amount = _parse_amount_token(token, unit_scale=unit_scale)
        if amount is not None:
            parsed.append(amount)
            continue
        if _is_heading_token(token):
            continue
        leftover.append(token)
    if leftover:
        if re.search(r"\d", raw):
            return [], "amount_unreadable"
        return [], "amount_heading"
    if not parsed:
        if re.search(r"\d", raw):
            return [], "amount_unreadable"
        return [], "amount_heading"
    if any(amount < _BIGINT_MIN or amount > _BIGINT_MAX for amount in parsed):
        return [], "amount_out_of_range"
    if len(set(parsed)) == 1:
        return [parsed[0]], None
    return parsed, None


def parse_budget_amount_cell(raw: str, *, unit_scale: int = 1) -> tuple[int | None, str | None]:
    """Parse one amount cell into a single figure, or a skip reason.

    Different printed figures are not one amount. The mapper splits those
    cells into separate lines.
    """
    figures, reason = parse_budget_amount_figures(raw, unit_scale=unit_scale)
    if reason is not None:
        return None, reason
    if not figures:
        return None, None
    if len(figures) != 1:
        return None, "amount_unreadable"
    return figures[0], None


def number_column_value(cell: str) -> bool:
    """True when a cell holds a table number, including a personnel `0`."""
    text = cell.strip()
    if not text:
        return False
    if _NUMBER_COLUMN.fullmatch(text):
        return True
    return _GROUPED_NUMBER.search(text) is not None


def organisation_name(cell: str) -> str | None:
    """Return a printed organisation name, without a leading printed code."""
    text = re.sub(r"\s+", " ", cell).strip()
    if (
        not text
        or text.startswith("SYN-")
        or number_column_value(text)
        or re.search(r"[A-Za-z]", text) is None
    ):
        return None
    match = re.match(r"^(\d{6,})\s+(.+)$", text)
    if match and re.search(r"[A-Za-z]", match.group(2)):
        return match.group(2)
    if " " not in text:
        return None
    return text


def _printed_code_from_row(row: list[str], code_cell: str) -> str | None:
    match = _PRINTED_CODE.match(code_cell.strip())
    if match:
        return match.group(1)
    for cell in row:
        found = _PRINTED_CODE.match(str(cell).strip())
        if found:
            return found.group(1)
    return None


def _office_and_code(
    row: list[str],
    *,
    agency_cell: str,
    code_cell: str,
    default_agency: str,
) -> tuple[str, str]:
    if not number_column_value(agency_cell):
        return agency_cell or default_agency, code_cell
    printed = organisation_name(code_cell)
    if printed is None:
        return agency_cell, code_cell
    printed_code = _printed_code_from_row(row, code_cell)
    return printed, printed_code or code_cell


def _code_tokens(raw: str) -> list[str]:
    parts = [part for part in raw.split() if part]
    if len(parts) >= 2 and all(
        _CODE_TOKEN.fullmatch(part) and re.search(r"\d", part) for part in parts
    ):
        return parts
    return [raw] if raw else []


def _row_cells(row: list[str]) -> list[str]:
    return [str(cell).strip() for cell in row]


def _is_appropriation_banner(cell: str) -> bool:
    norm = _norm_header(cell)
    return "appropriation" in norm or norm in {"act amount", "amount", "total allocation"}


def _row_has_printed_amount(row: list[str]) -> bool:
    return any(_GROUPED_NUMBER.search(cell) for cell in _row_cells(row))


def _is_pure_header_row(row: list[str]) -> bool:
    cells = _row_cells(row)
    if _row_has_printed_amount(cells):
        return False
    norms = [_norm_header(cell) for cell in cells if cell]
    if not norms:
        return False
    if any(re.match(r"(?i)^code\s+\S+", cell) for cell in cells):
        return False
    labels = set(norms)
    if labels & {"line item", "project name", "projectname"}:
        return True
    if "code" in labels and (
        labels & {"amount", "act amount", "mda", "description", "line item"}
        or any("allocation" in label or label.startswith("amount") for label in labels)
        or labels <= _HEADER_LABELS
        or labels == {"code"}
    ):
        return True
    if "mda" in labels and any("allocation" in label or "amount" in label for label in labels):
        return True
    return False


def _mda_title_from_row(row: list[str]) -> str | None:
    if _is_pure_header_row(row) or _row_has_printed_amount(row):
        return None
    printed_code = False
    organisation: str | None = None
    for cell in _row_cells(row):
        if not cell or _is_appropriation_banner(cell):
            continue
        match = _PRINTED_CODE.match(cell)
        if match and len(match.group(1)) >= 10:
            printed_code = True
        name = organisation_name(cell)
        if name is not None:
            organisation = name
    if printed_code and organisation is not None:
        return organisation
    return None


def _columns_from_header(headers: list[str]) -> dict[str, Any]:
    code_i = _header_index(headers, _CODE_HEADERS)
    desc_i = _header_index(headers, _DESC_HEADERS)
    amount_i = _header_index(headers, _AMOUNT_HEADERS)
    agency_i = _header_index(headers, _AGENCY_HEADERS)
    if desc_i is None:
        taken = {index for index in (code_i, amount_i, agency_i) if index is not None}
        for index, header in enumerate(headers):
            if index in taken:
                continue
            if _norm_header(header) in {"", "type", "act"}:
                desc_i = index
                break
    if amount_i is None and headers:
        amount_i = len(headers) - 1
    amount_header = _cell(headers, amount_i)
    amount_norm = _norm_header(amount_header)
    if amount_header and "appropriation" in amount_norm and "amount" not in amount_norm:
        amount_header = ""
    return {
        "code_i": code_i,
        "desc_i": desc_i,
        "amount_i": amount_i,
        "agency_i": agency_i,
        "amount_header": amount_header,
        "agency_header": _cell(headers, agency_i),
        "description_header": _cell(headers, desc_i),
    }


def _infer_columns(row: list[str]) -> dict[str, Any]:
    width = len(row)
    desc_i = 1 if width >= 2 else None
    amount_i = width - 1 if width >= 2 else None
    return {
        "code_i": 0 if width else None,
        "desc_i": desc_i,
        "amount_i": amount_i,
        "agency_i": None,
        "amount_header": "",
        "agency_header": "",
        "description_header": "",
    }


def _split_labelled_text(cell: str, label: str) -> tuple[str, str] | None:
    match = re.search(rf"(?i){label}\s*(.*)$", cell)
    if match is None:
        return None
    return cell[: match.start()].strip(), match.group(1).strip(" :-")


def _recover_merged_row(row: list[str]) -> dict[str, str] | None:
    cells = _row_cells(row)
    recovered: dict[str, str] = {}
    for cell in cells:
        labelled = _split_labelled_text(cell, r"line\s*item") or _split_labelled_text(
            cell, r"project\s*name"
        )
        if labelled is None:
            continue
        before, after = labelled
        name = organisation_name(before) if before else None
        if name is not None:
            recovered["agency"] = name
        elif before and re.search(r"[A-Za-z]", before):
            recovered["agency"] = before
        if after:
            recovered["description"] = after
        recovered["merged"] = "1"
    for cell in cells:
        code_match = re.search(r"(?i)\bcode\s+([A-Za-z0-9][A-Za-z0-9./-]*)", cell)
        if code_match and not _PRINTED_CODE.fullmatch(cell):
            recovered["code"] = code_match.group(1)
            recovered["merged"] = "1"
    if "merged" not in recovered:
        return None
    for cell in reversed(cells):
        figures, reason = parse_budget_amount_figures(cell, unit_scale=1)
        if reason is None and figures:
            recovered["amount"] = cell
            break
    return recovered


def unit_scale_from_amount_header(header: str) -> UnitScale:
    """Scale only from the amount-column header cell (spec 0066 §3.1)."""
    raw = header.strip()
    norm = _norm_header(raw)
    compact = re.sub(r"\s+", "", raw.lower())
    if "thousand" in norm or "₦'000" in compact or "'000" in compact or '"000"' in compact:
        return 1_000
    tokens = [token for token in re.split(r"[^0-9A-Za-z]+", norm) if token]
    if "000" in tokens:
        return 1_000
    if "million" in norm or "’m" in raw or "'m" in raw:
        return 1_000_000
    return 1


def _norm_label(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value.strip().lower())


def _is_line_item_label(value: str) -> bool:
    label = _norm_label(value)
    if not label:
        return False
    if label in _LINE_ITEM_AS_AGENCY:
        return True
    return label.startswith("total ")


def source_row_key(
    *,
    document_id: UUID | None,
    page: int | None,
    printed_mda_title: str,
    printed_code: str,
    line_item: str,
    occurrence_index: int,
) -> str:
    return "|".join(
        [
            str(document_id) if document_id is not None else "",
            "" if page is None else str(page),
            printed_mda_title.strip(),
            printed_code.strip(),
            line_item.strip(),
            str(occurrence_index),
        ]
    )


def classify_budget_row(
    *,
    description: str | None,
    printed_code: str,
    later_printed_codes: list[str],
) -> RowClass:
    label = _norm_label(description)
    if label.startswith("total"):
        return "total"
    code = printed_code.strip()
    if code and any(
        later != code and later.startswith(code) for later in later_printed_codes if later
    ):
        return "parent"
    short_heading_code = (not code) or (code.isdigit() and len(code) < 8)
    if label in _PARENT_LABELS and short_heading_code:
        return "parent"
    if code or label:
        return "leaf"
    return "unclassified"


def drilldown_leaf_lines(lines: list[NormalizedBudgetLine]) -> list[NormalizedBudgetLine]:
    """Drill-down amounts are leaf rows only. Parent and TOTAL rows are not extra money."""
    return [line for line in lines if line.row_class == "leaf"]


def finalize_document_budget_lines(
    lines: list[NormalizedBudgetLine],
    *,
    document_id: UUID | None = None,
) -> list[NormalizedBudgetLine]:
    """Classify across the MDA block and count occurrence_index across each page."""
    occurrence: dict[tuple[int | None, str, str, str], int] = {}
    finalized: list[NormalizedBudgetLine] = []
    for index, line in enumerate(lines):
        later: list[str] = []
        for other in lines[index + 1 :]:
            if other.printed_mda_title != line.printed_mda_title:
                break
            later.append(other.printed_code)
        row_class = classify_budget_row(
            description=line.description,
            printed_code=line.printed_code,
            later_printed_codes=later,
        )
        identity = (
            line.page,
            line.printed_mda_title,
            line.printed_code,
            line.description or "",
        )
        occurrence_index = occurrence.get(identity, 0)
        occurrence[identity] = occurrence_index + 1
        source_id = document_id if document_id is not None else line.source_document_id
        finalized.append(
            line.model_copy(
                update={
                    "row_class": row_class,
                    "source_document_id": source_id,
                    "source_row_key": source_row_key(
                        document_id=source_id,
                        page=line.page,
                        printed_mda_title=line.printed_mda_title,
                        printed_code=line.printed_code,
                        line_item=line.description or "",
                        occurrence_index=occurrence_index,
                    ),
                }
            )
        )
    return finalized


def _table_stat_from_lines(
    *,
    page: int | None,
    amount_header: str,
    unit_scale: int,
    agency_header: str,
    description_header: str,
    lines: list[NormalizedBudgetLine],
) -> BudgetTableMapStat:
    return BudgetTableMapStat(
        page=page,
        amount_header=amount_header,
        unit_scale=unit_scale,
        agency_header=agency_header,
        description_header=description_header,
        line_count=len(lines),
        blank_description_count=sum(1 for line in lines if not line.description),
        leaf_count=sum(1 for line in lines if line.row_class == "leaf"),
        parent_count=sum(1 for line in lines if line.row_class == "parent"),
        total_count=sum(1 for line in lines if line.row_class == "total"),
    )


def _printed_code_for_identity(explicit_code: str) -> str:
    text = explicit_code.strip()
    if not text or text.startswith("SYN-"):
        return ""
    return text


def _stable_synthetic_code(
    *,
    agency: str,
    description: str | None,
    amount: int | None,
    printed_code: str = "",
    split_index: int = 0,
) -> str:
    material = f"{agency}|{printed_code}|{split_index}|{description or ''}|{amount or 0}"
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:12]
    return f"SYN-{digest}"


def _table_starts_new_mda_block(grid: list[list[str]]) -> bool:
    seen_title = False
    for raw_row in grid:
        row = [str(cell) for cell in raw_row]
        title = _mda_title_from_row(row)
        if title is not None:
            if seen_title:
                return False
            seen_title = True
            continue
        if not seen_title or _is_pure_header_row(row):
            continue
        code = _cell(row, 0)
        description = _norm_label(_cell(row, 1))
        if code == "2" or description == "expenditure":
            return True
        if _row_has_printed_amount(row) or code:
            return False
    return False


def map_table_grid_to_budget_result(
    grid: list[list[str]],
    *,
    fiscal_year: int,
    default_agency: str = "Federal Government of Nigeria",
    max_rows: int | None = None,
    page: int | None = None,
    document_id: UUID | None = None,
    document_role: DocumentRole = "authoritative",
    carried_agency: str | None = None,
    seen_agencies: set[str] | None = None,
    finalize: bool = True,
) -> BudgetMapResult:
    """Map a Docling-style table grid (row 0 = headers) to lines and amount skips."""
    if len(grid) < 2:
        return BudgetMapResult(lines=[], skipped=[])

    columns: dict[str, Any] | None = None
    table_agency = default_agency
    saw_title = False
    grid_has_title = any(_mda_title_from_row([str(cell) for cell in raw_row]) for raw_row in grid)
    if carried_agency and not grid_has_title and not _table_starts_new_mda_block(grid):
        table_agency = carried_agency
        saw_title = True
    amount_header = ""
    unit_scale: UnitScale = 1
    agency_header = ""
    description_header = ""

    drafts: list[NormalizedBudgetLine] = []
    skipped: list[BudgetAmountSkip] = []
    for raw_row in grid:
        if max_rows is not None and len(drafts) >= max_rows:
            break
        row = [str(cell) for cell in raw_row]
        if not any(cell.strip() for cell in row):
            continue
        title = _mda_title_from_row(row)
        if title is not None:
            if (
                carried_agency
                and title != carried_agency
                and not saw_title
                and seen_agencies is not None
                and title in seen_agencies
                and not _table_starts_new_mda_block(grid)
            ):
                table_agency = carried_agency
            else:
                table_agency = title
            saw_title = True
            continue
        if _is_pure_header_row(row):
            columns = _columns_from_header(row)
            amount_header = str(columns["amount_header"])
            unit_scale = unit_scale_from_amount_header(amount_header)
            agency_header = str(columns["agency_header"])
            description_header = str(columns["description_header"])
            continue
        recovered = _recover_merged_row(row)
        if recovered is not None:
            if recovered.get("agency"):
                table_agency = recovered["agency"]
                saw_title = True
            if not recovered.get("amount"):
                continue
            if columns is None:
                columns = _infer_columns(row)
        elif columns is None:
            first = _cell(row, 0)
            looks_like_data = bool(re.search(r"\d", first)) and (
                _row_has_printed_amount(row) or bool(_cell(row, 1))
            )
            if not looks_like_data:
                continue
            columns = _infer_columns(row)
        code_i = columns["code_i"]
        desc_i = columns["desc_i"]
        amount_i = columns["amount_i"]
        agency_i = columns["agency_i"]
        first = _cell(row, 0)
        if (
            recovered is None
            and not _cell(row, amount_i)
            and not _row_has_printed_amount(row)
            and re.search(r"\d", first) is None
        ):
            continue
        description = (recovered.get("description") if recovered else None) or (
            _cell(row, desc_i) or None
        )
        raw_amount = (recovered.get("amount") if recovered else None) or _cell(row, amount_i)
        figures, skip_reason = parse_budget_amount_figures(raw_amount, unit_scale=unit_scale)
        agency, explicit_code = _office_and_code(
            row,
            agency_cell=_cell(row, agency_i),
            code_cell=(recovered.get("code") if recovered else None) or _cell(row, code_i),
            default_agency=table_agency,
        )
        if recovered and recovered.get("code"):
            explicit_code = recovered["code"]
        if recovered and recovered.get("agency"):
            agency = recovered["agency"]
        if _is_line_item_label(agency):
            agency = table_agency
        if skip_reason is not None:
            skipped.append(
                BudgetAmountSkip(
                    reason=skip_reason,
                    raw_amount=raw_amount,
                    code=explicit_code or None,
                    description=description,
                    page=page,
                )
            )
            continue
        amounts: list[int | None] = list(figures) if figures else [None]
        codes = _code_tokens(explicit_code)
        paired_codes = codes if len(amounts) > 1 and len(codes) == len(amounts) else []
        for index, amount in enumerate(amounts):
            if max_rows is not None and len(drafts) >= max_rows:
                break
            if paired_codes:
                code = paired_codes[index]
            elif len(amounts) == 1 and explicit_code:
                code = explicit_code
            else:
                code = _stable_synthetic_code(
                    agency=agency,
                    description=description,
                    amount=amount,
                    printed_code=explicit_code,
                    split_index=index,
                )
            if description is None and amount is None and not explicit_code:
                continue
            printed_code = (
                paired_codes[index] if paired_codes else _printed_code_for_identity(explicit_code)
            )
            drafts.append(
                NormalizedBudgetLine(
                    fiscal_year=fiscal_year,
                    agency_name=agency,
                    code=code,
                    description=description,
                    allocated_amount=amount,
                    page=page,
                    unit_scale=unit_scale,
                    amount_header=amount_header,
                    source_document_id=document_id,
                    document_role=document_role,
                    status="active",
                    printed_code=printed_code,
                    printed_mda_title=table_agency if saw_title else agency,
                )
            )

    lines = finalize_document_budget_lines(drafts, document_id=document_id) if finalize else drafts

    stat = _table_stat_from_lines(
        page=page,
        amount_header=amount_header,
        unit_scale=unit_scale,
        agency_header=agency_header or ("MDA title" if saw_title else ""),
        description_header=description_header,
        lines=lines,
    )
    logger.info(
        "appropriation table mapped document_id=%s page=%s amount_header=%s "
        "scale=%s agency_header=%s description_header=%s lines=%s blank_description=%s "
        "leaf=%s parent=%s total=%s",
        document_id,
        page,
        amount_header,
        unit_scale,
        stat.agency_header,
        description_header,
        stat.line_count,
        stat.blank_description_count,
        stat.leaf_count,
        stat.parent_count,
        stat.total_count,
    )
    return BudgetMapResult(lines=lines, skipped=skipped, tables=[stat])


def map_table_grid_to_budget_lines(
    grid: list[list[str]],
    *,
    fiscal_year: int,
    default_agency: str = "Federal Government of Nigeria",
    max_rows: int | None = None,
    page: int | None = None,
    document_id: UUID | None = None,
    document_role: DocumentRole = "authoritative",
) -> list[NormalizedBudgetLine]:
    """Map a Docling-style table grid (row 0 = headers) to budget line drafts."""
    return map_table_grid_to_budget_result(
        grid,
        fiscal_year=fiscal_year,
        default_agency=default_agency,
        max_rows=max_rows,
        page=page,
        document_id=document_id,
        document_role=document_role,
    ).lines


def map_docling_dict_to_budget_result(
    docling_dict: dict[str, Any],
    *,
    fiscal_year: int,
    default_agency: str = "Federal Government of Nigeria",
    max_rows: int | None = None,
    document_id: UUID | None = None,
    document_role: DocumentRole = "authoritative",
) -> BudgetMapResult:
    lines: list[NormalizedBudgetLine] = []
    skipped: list[BudgetAmountSkip] = []
    tables: list[BudgetTableMapStat] = []
    remaining = max_rows
    carried_agency: str | None = None
    seen_agencies: set[str] = set()
    for block in blocks_from_docling_dict(docling_dict):
        if block["kind"] != "table":
            continue
        payload = block["payload"]
        rows = payload.get("rows") if isinstance(payload, dict) else None
        if not isinstance(rows, list) or not rows:
            continue
        grid = [[str(cell) for cell in row] for row in rows if isinstance(row, list)]
        batch = map_table_grid_to_budget_result(
            grid,
            fiscal_year=fiscal_year,
            default_agency=default_agency,
            max_rows=remaining,
            page=block.get("page"),
            document_id=document_id,
            document_role=document_role,
            carried_agency=carried_agency,
            seen_agencies=seen_agencies,
            finalize=False,
        )
        if batch.lines:
            carried_agency = batch.lines[-1].printed_mda_title or carried_agency
            seen_agencies.update(
                line.printed_mda_title for line in batch.lines if line.printed_mda_title
            )
        lines.extend(batch.lines)
        skipped.extend(batch.skipped)
        tables.extend(batch.tables)
        if remaining is not None:
            remaining -= len(batch.lines)
            if remaining <= 0:
                break
    finalized = finalize_document_budget_lines(lines, document_id=document_id)
    offset = 0
    refreshed: list[BudgetTableMapStat] = []
    for stat in tables:
        chunk = finalized[offset : offset + stat.line_count]
        offset += stat.line_count
        refreshed.append(
            _table_stat_from_lines(
                page=stat.page,
                amount_header=stat.amount_header,
                unit_scale=stat.unit_scale,
                agency_header=stat.agency_header,
                description_header=stat.description_header,
                lines=chunk,
            )
        )
    return BudgetMapResult(lines=finalized, skipped=skipped, tables=refreshed)


def map_docling_dict_to_budget_lines(
    docling_dict: dict[str, Any],
    *,
    fiscal_year: int,
    default_agency: str = "Federal Government of Nigeria",
    max_rows: int | None = None,
    document_id: UUID | None = None,
    document_role: DocumentRole = "authoritative",
) -> list[NormalizedBudgetLine]:
    return map_docling_dict_to_budget_result(
        docling_dict,
        fiscal_year=fiscal_year,
        default_agency=default_agency,
        max_rows=max_rows,
        document_id=document_id,
        document_role=document_role,
    ).lines


def infer_fiscal_year(*candidates: str | None) -> int | None:
    for candidate in candidates:
        if not candidate:
            continue
        match = re.search(r"\b(20\d{2})\b", candidate)
        if match:
            return int(match.group(1))
    return None
