"""Classify a federal Appropriation document as authoritative or comparison."""

from __future__ import annotations

import re
from typing import Literal

DocumentRole = Literal["authoritative", "comparison"]

_YEAR = re.compile(r"\b(20\d{2})\b")
_NAMED_ACT_YEARS = frozenset({2024, 2025, 2026})


def _haystack(*parts: str | None) -> str:
    joined = " ".join(part.strip().lower() for part in parts if part and part.strip())
    return joined.replace("-", " ").replace("_", " ")


def classify_appropriation_document(
    *,
    title: str | None = None,
    fetch_url: str | None = None,
    catalog_url: str | None = None,
) -> DocumentRole:
    """Return the year-set role for one archived Appropriation PDF.

    Spec 0066 §3.5: canonical year lines come only from the named 2024 Act,
    2025 Act, and 2026 Act details. Bills, the 2025 as-passed Act, amendment
    Acts, and any other appropriation PDF stay comparison.
    """
    text = _haystack(title, fetch_url, catalog_url)
    if "as passed" in text or "bill" in text or "amendment" in text:
        return "comparison"
    year_match = _YEAR.search(text)
    if year_match is None:
        return "comparison"
    year = int(year_match.group(1))
    if year not in _NAMED_ACT_YEARS:
        return "comparison"
    if "appropriation act" not in text:
        return "comparison"
    if year == 2026 and "detail" not in text:
        return "comparison"
    return "authoritative"
