"""Unit tests for GovSpend payment helpers (no network)."""

from naijaledger.finance.govspend_load import beneficiary_party_type
from naijaledger.finance.ocds import amount_to_kobo


def test_beneficiary_party_type_company_markers() -> None:
    assert beneficiary_party_type("MANASIK TRAVEL AGENCY LTD") == "company"
    assert beneficiary_party_type("First Bank of Nigeria PLC") == "company"


def test_beneficiary_party_type_person_heuristic() -> None:
    assert beneficiary_party_type("Bashir Abubakar") == "person"


def test_amount_to_kobo_from_govspend_float() -> None:
    assert amount_to_kobo(22996722.0) == 2299672200
