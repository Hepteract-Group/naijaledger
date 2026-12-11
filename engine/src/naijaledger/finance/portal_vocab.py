"""Adapter-generic portal vocabulary helpers (status / method display).

Portal-declared listing fields — not CAC registry facts, not OCDS contract.status.
First vocabulary from Ekiti sourcer counts; unknown raw values are kept as-is.
"""

from __future__ import annotations

# Case-folded portal status → human-readable display (#236).
# Unknown tokens stay raw (caller stores status_raw; status_display is None).
_STATUS_DISPLAY: dict[str, str] = {
    "valid": "Valid",
    "completed": "Completed",
    "ongoing": "Ongoing",
}


def normalize_portal_status(raw: str | None) -> str | None:
    """Return a human-readable display label for known portal statuses.

    Fold is case-insensitive. Unknown / empty → None (preserve raw separately).
    """
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    return _STATUS_DISPLAY.get(text.casefold())


def portal_status_for_public(status_display: str | None, status_raw: str | None) -> str | None:
    """Prefer normalized display; fall back to raw portal string; empty → None."""
    for candidate in (status_display, status_raw):
        if candidate is None:
            continue
        text = candidate.strip()
        if text:
            return text
    return None
