"""Portal HTML major units ↔ DB kobo validation (#261)."""

from pathlib import Path

from sqlalchemy import text

from naijaledger.finance.html_portal import ekiti_html_to_ocds_package, parse_naira_amount
from naijaledger.finance.ocds import amount_to_kobo, normalize_ocds_document
from naijaledger.finance.ocds_load import load_normalized_release
from naijaledger.finance.portal_amount_validate import (
    PortalAmountSample,
    compare_portal_samples_to_db,
    portal_html_to_amount_samples,
)

_FIXTURES = Path(__file__).parent / "fixtures"

# Founder sample: portal ₦375,000,000.00 → 37_500_000_000 kobo.
_ONALAR_MAJOR = 375_000_000.0
_ONALAR_KOBO = 37_500_000_000
_ONALAR_OCID = "ocds-6olpk7-MAFS/BPP/CONO/122026/77881087"


def test_onalar_naira_parse_and_kobo() -> None:
    assert parse_naira_amount("₦375,000,000.00") == _ONALAR_MAJOR
    assert parse_naira_amount("375,000,000.00") == _ONALAR_MAJOR
    assert parse_naira_amount("N375,000,000") == _ONALAR_MAJOR
    assert amount_to_kobo(_ONALAR_MAJOR) == _ONALAR_KOBO
    assert amount_to_kobo("375000000") == _ONALAR_KOBO


def test_portal_html_samples_expect_kobo_not_raw_naira() -> None:
    html = (_FIXTURES / "ekiti_procurements.html").read_bytes()
    samples = portal_html_to_amount_samples(html, source="ekiti", max_rows=10)
    assert samples
    for sample in samples:
        assert sample.expected_kobo == amount_to_kobo(sample.portal_major)
        if sample.portal_major >= 1:
            assert sample.expected_kobo == int(round(sample.portal_major * 100))


def test_compare_detects_when_db_stores_major_instead_of_kobo(db_connection) -> None:
    """If someone stored major units as value_amount, validator must fail."""
    samples = [
        PortalAmountSample(
            ocid=_ONALAR_OCID,
            supplier_name="ONALAR FARMS AGRO ALLIED LIMITED",
            portal_major=_ONALAR_MAJOR,
            expected_kobo=_ONALAR_KOBO,
        )
    ]
    agency = db_connection.execute(
        text(
            """
            INSERT INTO parties (party_type, canonical_name)
            VALUES ('agency', 'Test Agency Amount Validate')
            RETURNING id
            """
        )
    ).scalar_one()
    supplier = db_connection.execute(
        text(
            """
            INSERT INTO parties (party_type, canonical_name)
            VALUES ('company', 'ONALAR FARMS AGRO ALLIED LIMITED')
            RETURNING id
            """
        )
    ).scalar_one()
    tender_id = db_connection.execute(
        text(
            """
            INSERT INTO tenders (ocid, agency_id, title, value_amount, currency)
            VALUES (:ocid, :agency_id, 'Wrong major store', :amount, 'NGN')
            RETURNING id
            """
        ),
        {"ocid": _ONALAR_OCID, "agency_id": agency, "amount": int(_ONALAR_MAJOR)},
    ).scalar_one()
    db_connection.execute(
        text(
            """
            INSERT INTO awards (tender_id, supplier_id, value_amount, currency)
            VALUES (:tender_id, :supplier_id, :amount, 'NGN')
            """
        ),
        {
            "tender_id": tender_id,
            "supplier_id": supplier,
            "amount": int(_ONALAR_MAJOR),
        },
    )

    report = compare_portal_samples_to_db(db_connection, samples)
    assert not report.ok
    assert len(report.mismatches) == 2
    assert all(m.actual_kobo == int(_ONALAR_MAJOR) for m in report.mismatches)
    assert all(m.expected_kobo == _ONALAR_KOBO for m in report.mismatches)


def test_compare_passes_when_db_stores_kobo(db_connection) -> None:
    html = (_FIXTURES / "ekiti_procurements.html").read_bytes()
    package = ekiti_html_to_ocds_package(html, max_rows=2)
    for release in normalize_ocds_document(package):
        load_normalized_release(db_connection, release)

    samples = portal_html_to_amount_samples(html, source="ekiti", max_rows=2)
    report = compare_portal_samples_to_db(db_connection, samples)
    assert report.ok
    assert report.compared == len(samples)
    assert report.missing_in_db == 0
