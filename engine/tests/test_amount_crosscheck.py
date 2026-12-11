"""Unit tests for deterministic portal ↔ DB amount crosscheck."""

from __future__ import annotations

from pathlib import Path

from naijaledger.finance.amount_crosscheck import (
    CrosscheckSummary,
    DbAwardAmount,
    PortalKind,
    classify_row,
    compare_amounts,
    exit_code_for_summary,
    find_supplier,
    portal_naira_by_ocid,
)
from naijaledger.finance.ocds import amount_to_kobo

_FIXTURES = Path(__file__).parent / "fixtures"

# Pinned Ekiti fixture row (engine/tests/fixtures/ekiti_procurements.html).
_EKITI_BSP_OCID = "ocds-6olpk7-BSP/BPP/CONO/72026/77421663"
_EKITI_BSP_NAIRA = 947_554.05
_EKITI_BSP_KOBO = 94_755_405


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
    assert classify_row(portal_naira=None, db_kobo=1, portal_present=False)[0] == "missing_portal"
    assert classify_row(portal_naira=None, db_kobo=1, portal_present=True)[0] == "portal_null"
    assert classify_row(portal_naira=1.0, db_kobo=None, portal_present=True)[0] == "db_null"


def _empty_summary(
    *,
    exact_kobo: int = 0,
    naive_100x: int = 0,
    other_ratio: int = 0,
    portal_null: int = 0,
    db_null: int = 0,
    missing_portal: int = 0,
) -> CrosscheckSummary:
    return CrosscheckSummary(
        portal="ekiti",
        db_rows=exact_kobo + naive_100x + other_ratio + portal_null + db_null + missing_portal,
        portal_releases=0,
        matched_ocid=0,
        exact_kobo=exact_kobo,
        naive_100x=naive_100x,
        other_ratio=other_ratio,
        portal_null=portal_null,
        db_null=db_null,
        missing_portal=missing_portal,
        display_raw_kobo_as_ngn_would_be_100x=exact_kobo,
    )


def test_exit_code_ignores_missing_portal_and_nulls() -> None:
    assert exit_code_for_summary(_empty_summary(missing_portal=50, portal_null=3, db_null=1)) == 0
    assert exit_code_for_summary(_empty_summary(exact_kobo=10, missing_portal=40)) == 0


def test_exit_code_fails_on_amount_mismatches_only() -> None:
    assert exit_code_for_summary(_empty_summary(other_ratio=1)) == 2
    assert exit_code_for_summary(_empty_summary(naive_100x=1)) == 2
    assert exit_code_for_summary(_empty_summary(other_ratio=1, missing_portal=99)) == 2


def _assert_fixture_exact_kobo(
    filename: str,
    portal: PortalKind,
    state_code: str,
) -> None:
    html = (_FIXTURES / filename).read_bytes()
    amounts = portal_naira_by_ocid(html, portal)
    assert len(amounts) >= 1
    db_rows = [
        DbAwardAmount(
            ocid=ocid,
            award_kobo=amount_to_kobo(naira) if naira is not None else None,
            supplier_name="fixture-supplier",
            title="fixture",
            state_code=state_code,
        )
        for ocid, naira in amounts.items()
        if naira is not None
    ]
    # Rows with null portal amounts are omitted from db_rows (portal_null).
    comparisons, summary = compare_amounts(db_rows, amounts, portal=portal)
    assert summary.exact_kobo == len(db_rows)
    assert summary.other_ratio == 0
    assert summary.naive_100x == 0
    assert summary.display_raw_kobo_as_ngn_would_be_100x == summary.exact_kobo
    assert all(row.bucket == "exact_kobo" for row in comparisons)


def test_ekiti_fixture_pins_bsp_amount() -> None:
    html = (_FIXTURES / "ekiti_procurements.html").read_bytes()
    amounts = portal_naira_by_ocid(html, "ekiti")
    assert amounts[_EKITI_BSP_OCID] == _EKITI_BSP_NAIRA
    assert amount_to_kobo(_EKITI_BSP_NAIRA) == _EKITI_BSP_KOBO
    _assert_fixture_exact_kobo("ekiti_procurements.html", "ekiti", "EK")


def test_anambra_fixture_portal_amounts_exact_kobo() -> None:
    _assert_fixture_exact_kobo("anambra_awarded_contracts.html", "anambra", "AN")


def test_osun_fixture_portal_amounts_exact_kobo() -> None:
    _assert_fixture_exact_kobo("osun_awarded_contracts.html", "osun", "OS")


def test_find_supplier() -> None:
    comparisons, _ = compare_amounts(
        [
            DbAwardAmount(
                ocid="a",
                award_kobo=100,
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
