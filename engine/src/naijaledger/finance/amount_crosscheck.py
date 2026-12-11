"""Deterministic portal HTML ↔ DB amount integrity checks (no LLM).

Canonical finance amounts are integer minor units (kobo for NGN). Portal HTML
tables publish major units (naira). Integrity match uses ``amount_to_kobo``
(``Decimal`` ×100, ``ROUND_HALF_UP``) — not float ``round(naira * 100)``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any, Literal

from naijaledger.finance.adapters import ANAMBRA_URL, EKITI_URL, OSUN_URL
from naijaledger.finance.html_portal import (
    anambra_html_to_ocds_package,
    ekiti_html_to_ocds_package,
    osun_html_to_ocds_package,
)
from naijaledger.finance.ocds import amount_to_kobo

PortalKind = Literal["ekiti", "anambra", "osun"]

_PORTAL_PACKAGE = {
    "ekiti": ekiti_html_to_ocds_package,
    "anambra": anambra_html_to_ocds_package,
    "osun": osun_html_to_ocds_package,
}

PORTAL_URLS: dict[PortalKind, str] = {
    "ekiti": EKITI_URL,
    "anambra": ANAMBRA_URL,
    "osun": OSUN_URL,
}

RatioBucket = Literal[
    "exact_kobo",
    "naive_100x",
    "other_ratio",
    "portal_null",
    "db_null",
    "missing_portal",
]


@dataclass(frozen=True, slots=True)
class DbAwardAmount:
    ocid: str
    award_kobo: int | None
    supplier_name: str
    title: str
    state_code: str | None


@dataclass(frozen=True, slots=True)
class RowComparison:
    ocid: str
    portal_naira: float | None
    db_kobo: int | None
    expected_kobo: int | None
    naive_ratio: float | None
    bucket: RatioBucket
    supplier_name: str
    title: str


@dataclass(frozen=True, slots=True)
class CrosscheckSummary:
    portal: PortalKind
    db_rows: int
    portal_releases: int
    matched_ocid: int
    exact_kobo: int
    naive_100x: int
    other_ratio: int
    portal_null: int
    db_null: int
    missing_portal: int
    # Informational only: exact_kobo rows look ~100× if UI labels kobo as NGN.
    display_raw_kobo_as_ngn_would_be_100x: int


def portal_naira_by_ocid(html: bytes, portal: PortalKind) -> dict[str, float | None]:
    """Parse portal HTML → OCID → tender amount in major units (naira), or None."""
    package = _PORTAL_PACKAGE[portal](html)
    out: dict[str, float | None] = {}
    for release in package.get("releases") or []:
        if not isinstance(release, dict):
            continue
        ocid = release.get("ocid")
        if not isinstance(ocid, str) or not ocid.strip():
            continue
        tender = release.get("tender") or {}
        value = tender.get("value") if isinstance(tender, dict) else None
        amount: float | None = None
        if isinstance(value, dict) and value.get("amount") is not None:
            try:
                amount = float(value["amount"])
            except (TypeError, ValueError):
                amount = None
        out[ocid.strip()] = amount
    return out


def classify_row(
    *,
    portal_naira: float | None,
    db_kobo: int | None,
    portal_present: bool,
) -> tuple[RatioBucket, int | None, float | None]:
    """Return (bucket, expected_kobo, naive_db/portal ratio)."""
    if not portal_present:
        return "missing_portal", None, None
    if portal_naira is None:
        return "portal_null", None, None
    if db_kobo is None:
        return "db_null", None, None

    expected = amount_to_kobo(portal_naira)
    naive_ratio = (db_kobo / portal_naira) if portal_naira != 0 else None

    if expected is not None and db_kobo == expected:
        # Success: DB is kobo. naive_ratio≈100 here is expected (unit difference), not a bug.
        return "exact_kobo", expected, naive_ratio

    # Near-miss: db/portal≈100 but not equal to amount_to_kobo(portal) (e.g. off-by-one).
    if naive_ratio is not None and abs(naive_ratio - 100.0) < 0.05:
        return "naive_100x", expected, naive_ratio

    return "other_ratio", expected, naive_ratio


def exit_code_for_summary(summary: CrosscheckSummary) -> int:
    """Non-zero only for amount integrity mismatches.

    ``missing_portal`` is expected when HTML is capped / DB has extra OCIDs — do not fail.
    ``portal_null`` / ``db_null`` are reported but not hard failures (unparseable / absent).
    """
    if summary.other_ratio or summary.naive_100x:
        return 2
    return 0


def compare_amounts(
    db_rows: Sequence[DbAwardAmount],
    portal_amounts: Mapping[str, float | None],
    *,
    portal: PortalKind = "ekiti",
) -> tuple[list[RowComparison], CrosscheckSummary]:
    comparisons: list[RowComparison] = []
    counts: dict[RatioBucket, int] = {
        "exact_kobo": 0,
        "naive_100x": 0,
        "other_ratio": 0,
        "portal_null": 0,
        "db_null": 0,
        "missing_portal": 0,
    }

    for row in db_rows:
        present = row.ocid in portal_amounts
        portal_naira = portal_amounts.get(row.ocid) if present else None
        bucket, expected, naive_ratio = classify_row(
            portal_naira=portal_naira if present else None,
            db_kobo=row.award_kobo,
            portal_present=present,
        )
        counts[bucket] += 1
        comparisons.append(
            RowComparison(
                ocid=row.ocid,
                portal_naira=portal_naira if present else None,
                db_kobo=row.award_kobo,
                expected_kobo=expected,
                naive_ratio=naive_ratio,
                bucket=bucket,
                supplier_name=row.supplier_name,
                title=row.title,
            )
        )

    summary = CrosscheckSummary(
        portal=portal,
        db_rows=len(db_rows),
        portal_releases=len(portal_amounts),
        matched_ocid=len(db_rows) - counts["missing_portal"],
        exact_kobo=counts["exact_kobo"],
        naive_100x=counts["naive_100x"],
        other_ratio=counts["other_ratio"],
        portal_null=counts["portal_null"],
        db_null=counts["db_null"],
        missing_portal=counts["missing_portal"],
        display_raw_kobo_as_ngn_would_be_100x=counts["exact_kobo"],
    )
    return comparisons, summary


def summary_to_dict(summary: CrosscheckSummary) -> dict[str, Any]:
    return asdict(summary)


def find_supplier(
    comparisons: Sequence[RowComparison],
    needle: str,
) -> list[RowComparison]:
    upper = needle.strip().upper()
    return [
        row
        for row in comparisons
        if upper in row.supplier_name.upper() or upper in row.title.upper()
    ]
