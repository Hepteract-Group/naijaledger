"""Analytics aggregate API tests (spec 0063 / #345)."""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.api.app import app
from naijaledger.api.deps import get_connection
from naijaledger.finance.models import PartyCreate
from naijaledger.finance.service import create_party


@pytest.fixture
def api_client(db_connection: Connection) -> Generator[TestClient, None, None]:
    def _override() -> Generator[Connection, None, None]:
        yield db_connection

    app.dependency_overrides[get_connection] = _override
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


def _seed_overview_rows(db_connection: Connection) -> None:
    agency = create_party(
        db_connection,
        PartyCreate(party_type="agency", canonical_name="Analytics Agency"),
    )
    supplier = create_party(
        db_connection,
        PartyCreate(party_type="company", canonical_name="Analytics Supplier"),
    )
    db_connection.execute(
        text(
            """
            INSERT INTO tenders (
                ocid, agency_id, title, value_amount, state_code, fiscal_year
            ) VALUES
                ('ocds-an-ek', :agency_id, 'Ekiti works', 20000, 'EK', 2026),
                ('ocds-an-la', :agency_id, 'Lagos works', 10000, 'LA', 2026),
                ('ocds-an-ab', :agency_id, 'Abia works', 0, 'AB', 2026),
                ('ocds-an-blank', :agency_id, 'No amount', NULL, 'OY', 2026)
            """
        ),
        {"agency_id": agency.id},
    )
    tender_id = db_connection.execute(
        text("SELECT id FROM tenders WHERE ocid = 'ocds-an-ek'")
    ).scalar_one()
    db_connection.execute(
        text(
            """
            INSERT INTO awards (tender_id, supplier_id, value_amount, awarded_at)
            VALUES (:tender_id, :supplier_id, 20000, TIMESTAMPTZ '2026-03-01T00:00:00Z')
            """
        ),
        {"tender_id": tender_id, "supplier_id": supplier.id},
    )
    db_connection.execute(
        text(
            """
            INSERT INTO payments (
                agency_id, beneficiary_id, amount, paid_at, purpose, source_ref
            ) VALUES
                (:agency_id, :supplier_id, 500, TIMESTAMPTZ '2026-01-15T00:00:00Z',
                 'January transfer', 'govspend:an-1'),
                (:agency_id, :supplier_id, 700, TIMESTAMPTZ '2025-12-02T00:00:00Z',
                 'December transfer', 'govspend:an-2')
            """
        ),
        {"agency_id": agency.id, "supplier_id": supplier.id},
    )
    db_connection.execute(
        text(
            """
            INSERT INTO budget_lines (
                fiscal_year, agency_id, code, description, allocated_amount,
                currency, jurisdiction, meta
            ) VALUES (
                2026, :agency_id, 'AN-1', 'TOTAL stored line', 123456,
                'NGN', 'federal',
                '{"status":"active","document_role":"authoritative","row_class":"total"}'::jsonb
            )
            """
        ),
        {"agency_id": agency.id},
    )


def test_overview_tender_and_payment_totals_leave_budget_blank(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    _seed_overview_rows(db_connection)
    response = api_client.get("/v1/analytics/overview")
    assert response.status_code == 200
    body = response.json()
    assert body["tender_totals_kobo"] == 30000
    assert body["tender_count"] == 4
    assert body["tender_blank_amount_count"] == 1
    assert body["payments_recorded_kobo"] == 1200
    assert body["money_in_kobo"] is None
    assert body["federal_allocated_sum_kobo"] is None
    encoded = response.text
    assert "123456" not in encoded
    reasons = {row["metric"]: row["unavailable_reason"] for row in body["honesty"]}
    assert reasons["federal_allocated"] == "The stored federal amounts are being checked."
    assert "tender records" in body["source_families"]
    captions = {row["metric"]: row["caption"] for row in body["honesty"]}
    assert captions["tender_totals"] == "Tender totals"


def test_overview_state_filter_blanks_payments_and_budget(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    _seed_overview_rows(db_connection)
    response = api_client.get("/v1/analytics/overview", params={"state": "EK"})
    assert response.status_code == 200
    body = response.json()
    assert body["tender_totals_kobo"] == 20000
    assert body["payments_recorded_kobo"] is None
    assert body["payments_recorded_unavailable_reason"] == "Payments have no state."
    assert body["federal_allocated_sum_kobo"] is None


def test_overview_record_type_payments_hides_tender_totals(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    _seed_overview_rows(db_connection)
    response = api_client.get("/v1/analytics/overview", params={"record_type": "payments"})
    body = response.json()
    assert body["tender_totals_kobo"] is None
    assert body["payments_recorded_kobo"] == 1200


def test_overview_record_type_contracts_hides_payments(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    _seed_overview_rows(db_connection)
    response = api_client.get("/v1/analytics/overview", params={"record_type": "contracts"})
    body = response.json()
    assert body["tender_totals_kobo"] == 30000
    assert body["payments_recorded_kobo"] is None
    assert body["payments_recorded_unavailable_reason"] == (
        "This record type does not report payments recorded."
    )
    assert body["federal_allocated_sum_kobo"] is None
    assert "123456" not in response.text


def test_overview_record_type_awards_hides_money_totals(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    _seed_overview_rows(db_connection)
    response = api_client.get("/v1/analytics/overview", params={"record_type": "awards"})
    body = response.json()
    assert body["award_count"] == 1
    assert body["tender_totals_kobo"] is None
    assert body["payments_recorded_kobo"] is None
    assert body["federal_allocated_sum_kobo"] is None
    assert "123456" not in response.text


def test_overview_record_type_signed_deals_stays_blank(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    _seed_overview_rows(db_connection)
    response = api_client.get("/v1/analytics/overview", params={"record_type": "signed_deals"})
    body = response.json()
    assert body["signed_deal_count"] is None
    assert body["signed_deal_unavailable_reason"] == "no public signed-deal list"
    assert body["tender_totals_kobo"] is None
    assert body["payments_recorded_kobo"] is None
    assert body["federal_allocated_sum_kobo"] is None
    assert "123456" not in response.text


def test_overview_all_zero_tender_sum_stays_blank(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    _seed_overview_rows(db_connection)
    response = api_client.get("/v1/analytics/overview", params={"state": "AB"})
    body = response.json()
    assert body["tender_count"] == 1
    assert body["tender_totals_kobo"] is None
    reasons = {row["metric"]: row["unavailable_reason"] for row in body["honesty"]}
    assert reasons["tender_totals"] == "No stored tender amount for this filter."
    assert body["federal_allocated_sum_kobo"] is None
    assert "123456" not in response.text


def test_overview_record_type_budget_lines_keeps_allocated_blank(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    _seed_overview_rows(db_connection)
    response = api_client.get("/v1/analytics/overview", params={"record_type": "budget_lines"})
    body = response.json()
    assert body["tender_totals_kobo"] is None
    assert body["payments_recorded_kobo"] is None
    assert body["federal_allocated_sum_kobo"] is None
    reasons = {row["metric"]: row["unavailable_reason"] for row in body["honesty"]}
    assert reasons["federal_allocated"] == "The stored federal amounts are being checked."
    assert "123456" not in response.text


def test_overview_year_filter_and_blank_payment_year(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    _seed_overview_rows(db_connection)
    agency_id = db_connection.execute(
        text("SELECT agency_id FROM tenders WHERE ocid = 'ocds-an-ek'")
    ).scalar_one()
    db_connection.execute(
        text(
            """
            INSERT INTO tenders (
                ocid, agency_id, title, value_amount, state_code, fiscal_year
            ) VALUES ('ocds-an-2025', :agency_id, 'Prior year works', 4000, 'EK', 2025)
            """
        ),
        {"agency_id": agency_id},
    )
    unfiltered = api_client.get("/v1/analytics/overview").json()
    year_2026 = api_client.get("/v1/analytics/overview", params={"year": 2026}).json()
    assert year_2026["tender_totals_kobo"] == 30000
    assert year_2026["payments_recorded_kobo"] == 500
    assert year_2026["federal_allocated_sum_kobo"] is None
    assert (
        year_2026["federal_allocated_blank_year_count"]
        == unfiltered["federal_allocated_blank_year_count"]
    )
    year_2024 = api_client.get("/v1/analytics/overview", params={"year": 2024}).json()
    assert year_2024["tender_totals_kobo"] is None
    assert year_2024["payments_recorded_kobo"] is None
    assert year_2024["payments_recorded_unavailable_reason"] == (
        "No stored payment amount for this filter."
    )
    assert year_2024["federal_allocated_sum_kobo"] is None


def test_compare_previous_year_and_another_state(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    _seed_overview_rows(db_connection)
    agency_id = db_connection.execute(
        text("SELECT agency_id FROM tenders WHERE ocid = 'ocds-an-ek'")
    ).scalar_one()
    db_connection.execute(
        text(
            """
            INSERT INTO tenders (
                ocid, agency_id, title, value_amount, state_code, fiscal_year
            ) VALUES ('ocds-an-2025', :agency_id, 'Prior year works', 4000, 'EK', 2025)
            """
        ),
        {"agency_id": agency_id},
    )
    previous = api_client.get(
        "/v1/analytics/overview",
        params={"year": 2026, "compare": "previous_year"},
    )
    assert previous.status_code == 200
    previous_body = previous.json()
    assert previous_body["tender_totals_kobo"] == 30000
    assert previous_body["compare_overview"]["tender_totals_kobo"] == 4000
    assert previous_body["federal_allocated_sum_kobo"] is None
    assert previous_body["compare_overview"]["federal_allocated_sum_kobo"] is None
    another = api_client.get(
        "/v1/analytics/overview",
        params={
            "state": "EK",
            "year": 2026,
            "compare": "another_state",
            "compare_state": "LA",
        },
    )
    assert another.status_code == 200
    another_body = another.json()
    assert another_body["tender_totals_kobo"] == 20000
    assert another_body["compare_overview"]["tender_totals_kobo"] == 10000
    assert another_body["payments_recorded_kobo"] is None
    assert another_body["compare_overview"]["payments_recorded_kobo"] is None
    missing = api_client.get(
        "/v1/analytics/overview",
        params={"year": 2025, "compare": "previous_year"},
    ).json()
    assert missing["tender_totals_kobo"] == 4000
    assert missing["compare_overview"]["tender_totals_kobo"] is None


def test_overview_unknown_state_is_404(api_client: TestClient) -> None:
    response = api_client.get("/v1/analytics/overview", params={"state": "ZZ"})
    assert response.status_code == 404


def test_compare_previous_year_requires_year(api_client: TestClient) -> None:
    response = api_client.get(
        "/v1/analytics/overview",
        params={"compare": "previous_year"},
    )
    assert response.status_code == 400


def test_series_tender_totals_by_state_blanks_zero_amount(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    _seed_overview_rows(db_connection)
    response = api_client.get(
        "/v1/analytics/series",
        params={"metric": "tender_totals", "group_by": "state"},
    )
    assert response.status_code == 200
    body = response.json()
    by_key = {point["key"]: point for point in body["points"]}
    assert by_key["EK"]["value"] == 20000
    assert by_key["AB"]["value"] is None
    assert by_key["AB"]["n"] == 1
    assert body["caption"] == "Tender totals"


def test_series_payments_by_paid_month(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    _seed_overview_rows(db_connection)
    response = api_client.get(
        "/v1/analytics/series",
        params={"metric": "payments_recorded", "group_by": "paid_month"},
    )
    body = response.json()
    by_key = {point["key"]: point["value"] for point in body["points"]}
    assert by_key["2026-01"] == 500
    assert by_key["2025-12"] == 700


def test_series_federal_allocated_stays_empty(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    _seed_overview_rows(db_connection)
    response = api_client.get(
        "/v1/analytics/series",
        params={"metric": "federal_allocated", "group_by": "year"},
    )
    body = response.json()
    assert body["points"] == []
    assert body["unavailable_reason"] == "The stored federal amounts are being checked."
    assert "123456" not in response.text


def test_overview_federal_counts_ignore_leftover_and_comparison_rows(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    _seed_overview_rows(db_connection)
    agency_id = db_connection.execute(
        text("SELECT agency_id FROM budget_lines WHERE code = 'AN-1'")
    ).scalar_one()
    db_connection.execute(
        text(
            """
            INSERT INTO budget_lines (
                fiscal_year, agency_id, code, description, allocated_amount,
                currency, jurisdiction, meta
            ) VALUES
                (
                    2026, :agency_id, 'AN-LEFT', 'TOTAL leftover', NULL,
                    'NGN', 'federal',
                    '{"status":"superseded","document_role":"authoritative"}'::jsonb
                ),
                (
                    2026, :agency_id, 'AN-BILL', 'TOTAL bill', NULL,
                    'NGN', 'federal',
                    '{"status":"active","document_role":"comparison"}'::jsonb
                )
            """
        ),
        {"agency_id": agency_id},
    )
    body = api_client.get("/v1/analytics/overview").json()
    assert body["federal_allocated_sum_kobo"] is None
    assert body["federal_allocated_blank_count"] == 0
    assert body["federal_total_like_description_count"] == 1
