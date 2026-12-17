"""Map appropriation table grids → normalized budget line drafts (spec 0037)."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from pydantic import BaseModel, Field

from naijaledger.extract.docling_map import blocks_from_docling_dict
from naijaledger.finance.ocds import amount_to_kobo

_CODE_HEADERS = ("code", "vote", "head", "item code", "economic code")
_DESC_HEADERS = ("description", "particulars", "details", "item", "narrative")
_AMOUNT_HEADERS = ("amount", "allocated", "appropriation", "allocation", "naira")
_AGENCY_HEADERS = ("agency", "mda", "ministry", "department", "organisation", "organization")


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


class BudgetAmountSkip(BaseModel):
    reason: str
    raw_amount: str
    code: str | None = None
    description: str | None = None
    page: int | None = None


class BudgetMapResult(BaseModel):
    lines: list[NormalizedBudgetLine]
    skipped: list[BudgetAmountSkip]


def _norm_header(cell: str) -> str:
    return re.sub(r"\s+", " ", cell.strip().lower())


def _header_index(headers: list[str], candidates: tuple[str, ...]) -> int | None:
    normalized = [_norm_header(h) for h in headers]
    for idx, header in enumerate(normalized):
        for candidate in candidates:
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


def _header_row_index(grid: list[list[str]]) -> int:
    limit = min(len(grid), 6)
    for index in range(limit):
        labels = {_norm_header(str(cell)) for cell in grid[index]}
        has_name_label = bool(labels & {"code", "line item", "description", "mda"})
        has_amount_label = any(
            label in {"amount", "act amount", "total allocation"}
            or label.startswith("amount")
            or "allocation" in label
            for label in labels
        )
        if has_name_label and has_amount_label:
            return index
    return 0


def _is_appropriation_banner(cell: str) -> bool:
    norm = _norm_header(cell)
    return "appropriation" in norm or norm in {"act amount", "amount", "total allocation"}


def _agency_from_title_rows(grid: list[list[str]], header_i: int) -> str | None:
    """Return the printed MDA name from rows above the column header."""
    for row in grid[:header_i]:
        for cell in row:
            text = str(cell).strip()
            if not text or _is_appropriation_banner(text):
                continue
            printed = organisation_name(text)
            if printed is not None:
                return printed
    return None


def _unit_scale_from_headers(headers: list[str]) -> int:
    joined = " ".join(_norm_header(h) for h in headers)
    if "000" in joined or "thousand" in joined:
        return 1_000
    if "million" in joined or "’m" in joined or "'m" in joined:
        return 1_000_000
    return 1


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


def map_table_grid_to_budget_result(
    grid: list[list[str]],
    *,
    fiscal_year: int,
    default_agency: str = "Federal Government of Nigeria",
    max_rows: int | None = None,
    page: int | None = None,
) -> BudgetMapResult:
    """Map a Docling-style table grid (row 0 = headers) to lines and amount skips."""
    if len(grid) < 2:
        return BudgetMapResult(lines=[], skipped=[])
    header_i = _header_row_index(grid)
    headers = [str(cell) for cell in grid[header_i]]
    code_i = _header_index(headers, _CODE_HEADERS)
    desc_i = _header_index(headers, _DESC_HEADERS)
    amount_i = _header_index(headers, _AMOUNT_HEADERS)
    agency_i = _header_index(headers, _AGENCY_HEADERS)
    if amount_i is None and desc_i is None and code_i is None:
        return BudgetMapResult(lines=[], skipped=[])
    unit_scale = _unit_scale_from_headers(headers)
    table_agency = _agency_from_title_rows(grid, header_i) or default_agency

    lines: list[NormalizedBudgetLine] = []
    skipped: list[BudgetAmountSkip] = []
    for row in grid[header_i + 1 :]:
        if max_rows is not None and len(lines) >= max_rows:
            break
        if not any(str(cell).strip() for cell in row):
            continue
        description = _cell(row, desc_i) or None
        raw_amount = _cell(row, amount_i)
        figures, skip_reason = parse_budget_amount_figures(raw_amount, unit_scale=unit_scale)
        agency, explicit_code = _office_and_code(
            [str(cell) for cell in row],
            agency_cell=_cell(row, agency_i),
            code_cell=_cell(row, code_i),
            default_agency=table_agency,
        )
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
            if max_rows is not None and len(lines) >= max_rows:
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
            lines.append(
                NormalizedBudgetLine(
                    fiscal_year=fiscal_year,
                    agency_name=agency,
                    code=code,
                    description=description,
                    allocated_amount=amount,
                    page=page,
                )
            )
    return BudgetMapResult(lines=lines, skipped=skipped)


def map_table_grid_to_budget_lines(
    grid: list[list[str]],
    *,
    fiscal_year: int,
    default_agency: str = "Federal Government of Nigeria",
    max_rows: int | None = None,
    page: int | None = None,
) -> list[NormalizedBudgetLine]:
    """Map a Docling-style table grid (row 0 = headers) to budget line drafts."""
    return map_table_grid_to_budget_result(
        grid,
        fiscal_year=fiscal_year,
        default_agency=default_agency,
        max_rows=max_rows,
        page=page,
    ).lines


def map_docling_dict_to_budget_result(
    docling_dict: dict[str, Any],
    *,
    fiscal_year: int,
    default_agency: str = "Federal Government of Nigeria",
    max_rows: int | None = None,
) -> BudgetMapResult:
    lines: list[NormalizedBudgetLine] = []
    skipped: list[BudgetAmountSkip] = []
    remaining = max_rows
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
        )
        lines.extend(batch.lines)
        skipped.extend(batch.skipped)
        if remaining is not None:
            remaining -= len(batch.lines)
            if remaining <= 0:
                break
    return BudgetMapResult(lines=lines, skipped=skipped)


def map_docling_dict_to_budget_lines(
    docling_dict: dict[str, Any],
    *,
    fiscal_year: int,
    default_agency: str = "Federal Government of Nigeria",
    max_rows: int | None = None,
) -> list[NormalizedBudgetLine]:
    return map_docling_dict_to_budget_result(
        docling_dict,
        fiscal_year=fiscal_year,
        default_agency=default_agency,
        max_rows=max_rows,
    ).lines


def infer_fiscal_year(*candidates: str | None) -> int | None:
    for candidate in candidates:
        if not candidate:
            continue
        match = re.search(r"\b(20\d{2})\b", candidate)
        if match:
            return int(match.group(1))
    return None
