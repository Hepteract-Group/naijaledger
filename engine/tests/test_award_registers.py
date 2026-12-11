"""Lagos award-register + Jigawa XLSX loaders (specs 0045 / 0046)."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.finance.adapters import JIGAWA_URL, LAGOS_URL, adapter_for_source
from naijaledger.finance.award_registers import (
    JIGAWA_METHOD_VERSION,
    LAGOS_METHOD_VERSION,
    is_budget_appropriation_candidate,
    is_jigawa_award_xlsx_url,
    is_lagos_award_register_url,
    jigawa_xlsx_to_ocds_package,
    lagos_award_rows_to_ocds_package,
)
from naijaledger.finance.ocds import normalize_ocds_document
from naijaledger.finance.ocds_load import load_normalized_release

_FIXTURES = Path(__file__).parent / "fixtures"


def test_allowlists() -> None:
    assert is_lagos_award_register_url(
        "https://www.lagosppa.gov.ng/wp-content/uploads/2025/12/AWARD-REGISTER-NOVEMBER-2025.pdf"
    )
    assert is_lagos_award_register_url(
        "https://lagosppa.gov.ng/wp-content/uploads/2026/07/AWARD-REGISTER-FOR-DECEMBER-2025.pdf"
    )
    assert not is_lagos_award_register_url(
        "https://www.lagosppa.gov.ng/wp-content/uploads/2025/12/annual-report.pdf"
    )
    assert is_jigawa_award_xlsx_url(
        "https://dueprocess.jigawastate.gov.ng/storage/contracts/reports/abc.xlsx"
    )
    assert not is_jigawa_award_xlsx_url(
        "https://dueprocess.jigawastate.gov.ng/storage/contracts/reports/abc.pdf"
    )
    assert is_budget_appropriation_candidate(
        title="Appropriation Act 2025",
        url="https://budgetoffice.gov.ng/index.php/download",
    )
    assert not is_budget_appropriation_candidate(
        title="Guidelines",
        url="https://budgetoffice.gov.ng/index.php/download",
    )


def test_adapters_match_catalog_child_formats() -> None:
    lagos = adapter_for_source(source_url=LAGOS_URL, document_format="pdf")
    assert lagos is not None
    assert lagos.adapter_id == "lagos-award-register"
    assert lagos.method_version == LAGOS_METHOD_VERSION
    assert adapter_for_source(source_url=LAGOS_URL, document_format="html") is None

    jigawa = adapter_for_source(source_url=JIGAWA_URL, document_format="xlsx")
    assert jigawa is not None
    assert jigawa.adapter_id == "jigawa-contract-xlsx"
    assert jigawa.method_version == JIGAWA_METHOD_VERSION
    assert adapter_for_source(source_url=JIGAWA_URL, document_format="pdf") is None


def test_lagos_fixture_rows_to_package() -> None:
    payload = json.loads((_FIXTURES / "lagos_award_register_rows.json").read_text())
    rows = [payload["header"], *payload["rows"]]
    package = lagos_award_rows_to_ocds_package(rows, max_rows=10)
    assert package["meta"]["release_count"] >= 2
    assert package["meta"]["method_version"] == LAGOS_METHOD_VERSION
    releases = normalize_ocds_document(package)
    assert len(releases) >= 2
    assert all(r.ocid.startswith("ocds-nl-la-") for r in releases)
    assert all(r.tender is not None and r.tender.state_code == "LA" for r in releases)
    assert all(r.awards for r in releases)
    first = releases[0]
    assert first.awards[0].value_amount == 1_485_400_000  # 14,854,000 naira → kobo


def test_lagos_idempotent_ocid() -> None:
    payload = json.loads((_FIXTURES / "lagos_award_register_rows.json").read_text())
    rows = [payload["header"], *payload["rows"]]
    first = lagos_award_rows_to_ocds_package(rows)
    second = lagos_award_rows_to_ocds_package(rows)
    assert [r["ocid"] for r in first["releases"]] == [r["ocid"] for r in second["releases"]]


def test_jigawa_xlsx_fixture_to_package() -> None:
    data = (_FIXTURES / "jigawa_awards_sample.xlsx").read_bytes()
    package = jigawa_xlsx_to_ocds_package(data, max_rows=10)
    assert package["meta"]["release_count"] >= 2
    assert package["meta"]["method_version"] == JIGAWA_METHOD_VERSION
    ocids = {r["ocid"] for r in package["releases"]}
    assert "ocds-nl-ji-JEC-9-2026-VOL-I-6" in ocids
    assert "ocds-nl-ji-JEC-10-2026-VOL-I-6" in ocids
    releases = normalize_ocds_document(package)
    assert len(releases) >= 2
    assert all(r.tender is not None and r.tender.state_code == "JI" for r in releases)
    hospital = next(r for r in releases if "JEC-9-2026" in r.ocid)
    assert hospital.awards
    assert hospital.awards[0].value_amount == 915_505_579  # 9155055.79 naira → kobo


def test_lagos_and_jigawa_db_load_idempotent(db_connection: Connection) -> None:
    payload = json.loads((_FIXTURES / "lagos_award_register_rows.json").read_text())
    lagos_package = lagos_award_rows_to_ocds_package(
        [payload["header"], *payload["rows"]],
        max_rows=2,
    )
    jigawa_package = jigawa_xlsx_to_ocds_package(
        (_FIXTURES / "jigawa_awards_sample.xlsx").read_bytes(),
        max_rows=2,
    )

    for package in (lagos_package, jigawa_package):
        for release in normalize_ocds_document(package):
            load_normalized_release(db_connection, release, identity="legacy")
            load_normalized_release(db_connection, release, identity="legacy")

    tender_count = db_connection.execute(text("SELECT count(*) FROM tenders")).scalar_one()
    assert tender_count == 4  # 2 Lagos + 2 Jigawa, no dupes
