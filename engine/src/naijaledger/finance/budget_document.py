"""Classify a federal Appropriation document as authoritative or comparison."""

from __future__ import annotations

from typing import Literal

DocumentRole = Literal["authoritative", "comparison"]


def _haystack(*parts: str | None) -> str:
    return " ".join(part.strip().lower() for part in parts if part and part.strip())


def classify_appropriation_document(
    *,
    title: str | None = None,
    fetch_url: str | None = None,
    catalog_url: str | None = None,
) -> DocumentRole:
    """Return the year-set role for one archived Appropriation PDF.

    Spec 0066: 2024/2026 bills and the 2025 Appropriation Act as passed are
    comparison-only. An Act title or Act fetch path is authoritative.
    """
    text = _haystack(title, fetch_url, catalog_url)
    if "as passed" in text or "as-passed" in text:
        return "comparison"
    if "bill" in text:
        return "comparison"
    return "authoritative"
