"""Unit tests for deterministic portal ↔ DB amount crosscheck."""

from __future__ import annotations

from pathlib import Path

from naijaledger.finance.amount_crosscheck import (
    DbAwardAmount,
    classify_row,
    compare_amounts,
    find_supplier,
    portal_naira_by_ocid,
)
from naijaledger.finance.ocds import amount_to_kobo

_FIXTURES = Path(__file__).parent / "fixtures"


def test_classify_exact_kobo() -> None:
    portal = 375_000_000.0
    db = amount_to_kobo(portal)
    assert db == 37_500_000_000
    bucket, expected, ratio = classify_row(
        portal_naira=portal,
        db_kobo=db,
        portal_present=True,
    )
    assert bucket == "exact_kobo"
    assert expected == db
    assert ratio == 100.0


def test_classify_other_ratio_not_100x() -> None:
    bucket, expected, ratio = classify_row(
        portal_naira=375_000_000.0,
        db_kobo=375_000_000,  # stored major units as if kobo
        portal_present=True,
    )
    assert bucket == "other_ratio"
    assert expected == 37_500_000_000
    assert ratio == 1.0


def test_classify_naive_100x_near_miss() -> None:
    # Off-by-one from amount_to_kobo but still ~100× vs portal major units.
    bucket, expected, ratio = classify_row(
        portal_naira=100.0,
        db_kobo=9_999,
        portal_present=True,
    )
    assert expected == 10_000
    assert bucket == "naive_100x"
    assert ratio is not None
    assert abs(ratio - 100.0) < 0.05


def test_classify_missing_and_nulls() -> None:
    assert classify_row(portal_naira=None, db_kobo=1, portal_present=False)[0] == ("missing_portal")
    assert classify_row(portal_naira=None, db_kobo=1, portal_present=True)[0] == "portal_null"
    assert classify_row(portal_naira=1.0, db_kobo=None, portal_present=True)[0] == "db_null"


def test_ekiti_fixture_portal_amounts_and_onalar_style() -> None:
    html = (_FIXTURES / "ekiti_procurements.html").read_bytes()
    amounts = portal_naira_by_ocid(html, "ekiti")
    assert len(amounts) >= 2
    # Build DB rows as correct kobo for every portal amount.
    db_rows = [
        DbAwardAmount(
            ocid=ocid,
            award_kobo=amount_to_kobo(naira) if naira is not None else None,
            tender_kobo=amount_to_kobo(naira) if naira is not None else None,
            supplier_name="fixture-supplier",
            title="fixture",
            state_code="EK",
        )
        for ocid, naira in amounts.items()
    ]
    comparisons, summary = compare_amounts(db_rows, amounts, portal="ekiti")
    assert summary.exact_kobo == len(db_rows)
    assert summary.other_ratio == 0
    assert summary.naive_100x == 0
    assert summary.display_raw_kobo_as_ngn_would_be_100x == summary.exact_kobo
    assert all(row.bucket == "exact_kobo" for row in comparisons)


def test_find_supplier() -> None:
    comparisons, _ = compare_amounts(
        [
            DbAwardAmount(
                ocid="a",
                award_kobo=100,
                tender_kobo=100,
                supplier_name="ONALAR FARMS AGRO ALLIED LIMITED",
                title="land clearing",
                state_code="EK",
            )
        ],
        {"a": 1.0},
        portal="ekiti",
    )
    hits = find_supplier(comparisons, "onalar")
    assert len(hits) == 1
    assert hits[0].ocid == "a"
