"""Compare portal HTML major-unit amounts to Postgres kobo (display/ETL honesty).

DB stores minor units (kobo). Portal HTML shows naira. Expected:
  amount_to_kobo(portal_naira) == awards.value_amount / tenders.value_amount

This validates the ETL path stays honest — it does NOT rewrite amounts.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.finance.html_portal import (
    anambra_html_to_ocds_package,
    ekiti_html_to_ocds_package,
    osun_html_to_ocds_package,
)
from naijaledger.finance.ocds import amount_to_kobo
from naijaledger.finance.portal_load_cli import PortalSource

_PORTAL_PACKAGE_FN = {
    "ekiti": ekiti_html_to_ocds_package,
    "anambra": anambra_html_to_ocds_package,
    "osun": osun_html_to_ocds_package,
}


@dataclass(frozen=True, slots=True)
class PortalAmountSample:
    ocid: str
    supplier_name: str | None
    portal_major: float
    expected_kobo: int


@dataclass(frozen=True, slots=True)
class AmountMismatch:
    ocid: str
    field: Literal["tender", "award"]
    expected_kobo: int
    actual_kobo: int | None
    portal_major: float
    supplier_name: str | None


@dataclass(frozen=True, slots=True)
class AmountValidationReport:
    compared: int
    missing_in_db: int
    mismatches: tuple[AmountMismatch, ...]
    samples: tuple[PortalAmountSample, ...]

    @property
    def ok(self) -> bool:
        return len(self.mismatches) == 0


def portal_html_to_amount_samples(
    html: bytes,
    *,
    source: PortalSource = "ekiti",
    max_rows: int | None = 50,
) -> list[PortalAmountSample]:
    """Parse portal HTML → samples with expected kobo (portal naira × 100)."""
    package_fn = _PORTAL_PACKAGE_FN[source]
    package = package_fn(html, max_rows=max_rows)
    samples: list[PortalAmountSample] = []
    for release in package.get("releases") or []:
        if not isinstance(release, dict):
            continue
        ocid = release.get("ocid")
        if not isinstance(ocid, str) or not ocid.strip():
            continue
        tender = release.get("tender")
        value = tender.get("value") if isinstance(tender, dict) else None
        if not isinstance(value, dict):
            continue
        major_raw = value.get("amount")
        expected = amount_to_kobo(major_raw)
        if expected is None:
            continue
        try:
            portal_major = float(str(major_raw))
        except (TypeError, ValueError):
            continue
        supplier_name: str | None = None
        awards = release.get("awards")
        if isinstance(awards, list) and awards:
            first = awards[0]
            if isinstance(first, dict):
                suppliers = first.get("suppliers")
                if isinstance(suppliers, list) and suppliers:
                    name = suppliers[0].get("name") if isinstance(suppliers[0], dict) else None
                    if isinstance(name, str) and name.strip():
                        supplier_name = name.strip()
        samples.append(
            PortalAmountSample(
                ocid=ocid.strip(),
                supplier_name=supplier_name,
                portal_major=portal_major,
                expected_kobo=expected,
            )
        )
    return samples


def _db_amounts_by_ocid(
    connection: Connection, ocids: list[str]
) -> dict[str, tuple[int | None, int | None]]:
    """ocid → (tender.value_amount, first award.value_amount)."""
    if not ocids:
        return {}
    rows = connection.execute(
        text(
            """
            SELECT t.ocid,
                   t.value_amount AS tender_amount,
                   (
                     SELECT a.value_amount
                     FROM awards a
                     WHERE a.tender_id = t.id
                     ORDER BY a.created_at ASC
                     LIMIT 1
                   ) AS award_amount
            FROM tenders t
            WHERE t.ocid = ANY(:ocids)
            """
        ),
        {"ocids": ocids},
    ).mappings()
    return {
        str(row["ocid"]): (
            int(row["tender_amount"]) if row["tender_amount"] is not None else None,
            int(row["award_amount"]) if row["award_amount"] is not None else None,
        )
        for row in rows
    }


def compare_portal_samples_to_db(
    connection: Connection,
    samples: list[PortalAmountSample],
) -> AmountValidationReport:
    """Fail when DB kobo ≠ portal major × 100 for tenders/awards present in both."""
    by_ocid = _db_amounts_by_ocid(connection, [s.ocid for s in samples])
    mismatches: list[AmountMismatch] = []
    compared = 0
    missing = 0
    for sample in samples:
        db_row = by_ocid.get(sample.ocid)
        if db_row is None:
            missing += 1
            continue
        tender_kobo, award_kobo = db_row
        compared += 1
        if tender_kobo is not None and tender_kobo != sample.expected_kobo:
            mismatches.append(
                AmountMismatch(
                    ocid=sample.ocid,
                    field="tender",
                    expected_kobo=sample.expected_kobo,
                    actual_kobo=tender_kobo,
                    portal_major=sample.portal_major,
                    supplier_name=sample.supplier_name,
                )
            )
        if award_kobo is not None and award_kobo != sample.expected_kobo:
            mismatches.append(
                AmountMismatch(
                    ocid=sample.ocid,
                    field="award",
                    expected_kobo=sample.expected_kobo,
                    actual_kobo=award_kobo,
                    portal_major=sample.portal_major,
                    supplier_name=sample.supplier_name,
                )
            )
    return AmountValidationReport(
        compared=compared,
        missing_in_db=missing,
        mismatches=tuple(mismatches),
        samples=tuple(samples),
    )


def validate_portal_html_against_db(
    connection: Connection,
    html: bytes,
    *,
    source: PortalSource = "ekiti",
    max_rows: int = 50,
) -> AmountValidationReport:
    samples = portal_html_to_amount_samples(html, source=source, max_rows=max_rows)
    return compare_portal_samples_to_db(connection, samples)


def report_to_dict(report: AmountValidationReport) -> dict[str, Any]:
    return {
        "ok": report.ok,
        "compared": report.compared,
        "missing_in_db": report.missing_in_db,
        "mismatch_count": len(report.mismatches),
        "mismatches": [
            {
                "ocid": m.ocid,
                "field": m.field,
                "expected_kobo": m.expected_kobo,
                "actual_kobo": m.actual_kobo,
                "portal_major": m.portal_major,
                "supplier_name": m.supplier_name,
                "ratio_if_actual": (
                    None
                    if m.actual_kobo is None or m.actual_kobo == 0
                    else round(m.actual_kobo / m.expected_kobo, 6)
                ),
            }
            for m in report.mismatches
        ],
        "onalar": next(
            (
                {
                    "ocid": s.ocid,
                    "supplier_name": s.supplier_name,
                    "portal_major": s.portal_major,
                    "expected_kobo": s.expected_kobo,
                }
                for s in report.samples
                if s.supplier_name and "ONALAR" in s.supplier_name.upper()
            ),
            None,
        ),
    }
