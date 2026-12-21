"""Classify a federal Appropriation document as authoritative or comparison."""

from __future__ import annotations

import re
from typing import Literal

DocumentRole = Literal["authoritative", "comparison"]

_YEAR = re.compile(r"\b(20\d{2})\b")
_TOKEN = re.compile(r"[a-z0-9]+")
_NAMED_ACT_YEARS = frozenset({2024, 2025, 2026})
_COMPARISON_MARKERS = (
    "as passed",
    "bill",
    "amendment",
    "guideline",
    "implementation",
)
# Live Budget Office titles are often the link text "download". The named Act
# then has to be recognised from the URL after the phrase is stripped.
# catalog_url is the year page, shared by the Act, bill, and guideline.
_URL_BOILERPLATE = frozenset(
    {
        "https",
        "http",
        "www",
        "budgetoffice",
        "gov",
        "ng",
        "index",
        "php",
        "download",
        "file",
        "pdf",
        "resources",
        "internal",
        "budget",
        "documents",
    }
)


def _haystack(*parts: str | None) -> str:
    joined = " ".join(part.strip().lower() for part in parts if part and part.strip())
    return joined.replace("-", " ").replace("_", " ")


def _named_act_phrase(year: int) -> str:
    if year == 2026:
        return "2026 appropriation act details"
    return f"{year} appropriation act"


def _leftover_is_url_boilerplate(text: str, phrase: str) -> bool:
    leftover = text.replace(phrase, " ")
    return all(token.isdigit() or token in _URL_BOILERPLATE for token in _TOKEN.findall(leftover))


def classify_appropriation_document(
    *,
    title: str | None = None,
    fetch_url: str | None = None,
    catalog_url: str | None = None,
) -> DocumentRole:
    """Return the year-set role for one archived Appropriation PDF.

    Spec 0066 §3.5: canonical year lines come only from the named 2024 Act,
    2025 Act, and 2026 Act details. Bills, the 2025 as-passed Act, amendment
    Acts, the 2025 implementation guideline, and any other appropriation PDF
    stay comparison.
    """
    text = _haystack(title, fetch_url, catalog_url)
    if any(marker in text for marker in _COMPARISON_MARKERS):
        return "comparison"
    year_match = _YEAR.search(text)
    if year_match is None:
        return "comparison"
    year = int(year_match.group(1))
    if year not in _NAMED_ACT_YEARS:
        return "comparison"
    phrase = _named_act_phrase(year)
    if phrase not in text:
        return "comparison"
    if not _leftover_is_url_boilerplate(text, phrase):
        return "comparison"
    return "authoritative"
