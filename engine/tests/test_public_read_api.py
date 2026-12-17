"""Public read API tests (spec 0023 / E9.1)."""

from collections.abc import Generator
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.anomaly.models import FlagDraft
from naijaledger.anomaly.service import dismiss_flag, upsert_open_flag
from naijaledger.api.app import app
from naijaledger.api.deps import get_connection
from naijaledger.extractions.models import ExtractionCreate, ProvenanceEdgeCreate
from naijaledger.extractions.service import create_extraction, create_provenance_edge
from naijaledger.finance.models import PartyCreate
from naijaledger.finance.service import create_party
from naijaledger.sources.models import SourceCreate
from naijaledger.sources.service import approve_source, create_source


@pytest.fixture
def api_client(db_connection: Connection) -> Generator[TestClient, None, None]:
    def _override() -> Generator[Connection, None, None]:
        yield db_connection

    app.dependency_overrides[get_connection] = _override
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


def test_health_still_ok(api_client: TestClient) -> None:
    response = api_client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_parties_empty_page(api_client: TestClient) -> None:
    response = api_client.get("/v1/parties")
    assert response.status_code == 200
    body = response.json()
    assert body == {"items": [], "limit": 50, "offset": 0, "count": 0, "total": 0}


def test_party_not_found(api_client: TestClient) -> None:
    response = api_client.get(f"/v1/parties/{uuid4()}")
    assert response.status_code == 404


def test_party_list_and_get_excludes_sensitive_fields(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    party = create_party(
        db_connection,
        PartyCreate(
            party_type="agency",
            canonical_name="Bureau of Public Procurement",
            identifiers={"rc": "RC-1"},
            address={"city": "Abuja"},
            meta={"internal": True, "roles": ["buyer", "procuringEntity", "buyer"]},
        ),
    )
    listed = api_client.get("/v1/parties")
    assert listed.status_code == 200
    body = listed.json()
    assert body["count"] == 1
    item = body["items"][0]
    assert item["id"] == str(party.id)
    assert item["canonical_name"] == "Bureau of Public Procurement"
    assert item["roles"] == ["buyer", "procuringentity"]
    assert "identifiers" not in item
    assert "address" not in item
    assert "meta" not in item
    assert item["portal_class"] is None
    assert item["portal_asset_range"] is None
    assert item["portal_employee_count"] is None

    got = api_client.get(f"/v1/parties/{party.id}")
    assert got.status_code == 200
    detail = got.json()
    assert detail["id"] == str(party.id)
    assert detail["roles"] == ["buyer", "procuringentity"]
    assert "identifiers" not in detail
    assert "meta" not in detail


def test_party_roles_empty_when_meta_missing(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    party = create_party(
        db_connection,
        PartyCreate(party_type="company", canonical_name="No Roles Co"),
    )
    got = api_client.get(f"/v1/parties/{party.id}")
    assert got.status_code == 200
    assert got.json()["roles"] == []


def test_portal_contractor_descriptors_on_public_party(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    """#230: Class / Asset / Employee are public portal descriptors on company cards."""
    company = create_party(
        db_connection,
        PartyCreate(
            party_type="company",
            canonical_name="Portal Contractor Ltd",
            meta={
                "roles": ["supplier"],
                "portal_class": "LIMITED LIABILITY COMPANY (LIMITED BY SHARES)",
                "portal_asset_range": "₦5,000,001 to ₦10,000,000",
                "portal_employee_count": "12",
            },
        ),
    )
    body = api_client.get(f"/v1/parties/{company.id}").json()
    assert "meta" not in body
    assert body["roles"] == ["supplier"]
    assert body["portal_class"] == "LIMITED LIABILITY COMPANY (LIMITED BY SHARES)"
    assert body["portal_asset_range"] == "₦5,000,001 to ₦10,000,000"
    assert body["portal_employee_count"] == "12"


def test_sources_default_approved(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    proposed = create_source(
        db_connection,
        SourceCreate(
            name="Proposed Portal",
            jurisdiction="federal",
            category="procurement",
            url="https://example.com/proposed",
            fetch_method="http",
            format="html",
            expected_cadence=timedelta(days=1),
            added_by="test",
        ),
    )
    approved = create_source(
        db_connection,
        SourceCreate(
            name="Approved Portal",
            jurisdiction="federal",
            region="FCT",
            category="payments",
            url="https://example.com/approved",
            fetch_method="http",
            format="html",
            expected_cadence=timedelta(hours=12),
            added_by="test",
        ),
    )
    approve_source(db_connection, approved.id, approved_by="human:test")

    default = api_client.get("/v1/sources")
    assert default.status_code == 200
    ids = {row["id"] for row in default.json()["items"]}
    assert str(approved.id) in ids
    assert str(proposed.id) not in ids

    item = next(row for row in default.json()["items"] if row["id"] == str(approved.id))
    assert item["region"] == "FCT"
    assert item["expected_cadence"] == 12 * 3600
    assert "added_by" not in item
    assert "approved_by" not in item
    assert "last_success_hash" not in item

    all_statuses = api_client.get("/v1/sources", params={"status": "all"})
    assert all_statuses.status_code == 200
    all_ids = {row["id"] for row in all_statuses.json()["items"]}
    assert str(approved.id) in all_ids
    assert str(proposed.id) in all_ids

    assert api_client.get(f"/v1/sources/{uuid4()}").status_code == 404
    got = api_client.get(f"/v1/sources/{approved.id}")
    assert got.status_code == 200
    assert got.json()["name"] == "Approved Portal"


def test_flags_open_only(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    subject = uuid4()
    open_flag = upsert_open_flag(
        db_connection,
        FlagDraft(
            subject_type="contract",
            subject_id=subject,
            rule="single_bidder",
            severity="high",
            evidence={"summary": "Only one bidder"},
            created_by="system:test",
        ),
    )
    assert open_flag is not None
    dismissed = upsert_open_flag(
        db_connection,
        FlagDraft(
            subject_type="contract",
            subject_id=uuid4(),
            rule="price_outlier",
            severity="medium",
            evidence={"summary": "Price outlier"},
            created_by="system:test",
        ),
    )
    assert dismissed is not None
    dismiss_flag(db_connection, dismissed.id, reviewed_by="human:test")

    listed = api_client.get("/v1/flags")
    assert listed.status_code == 200
    ids = {row["id"] for row in listed.json()["items"]}
    assert str(open_flag.id) in ids
    assert str(dismissed.id) not in ids
    flag_body = listed.json()["items"][0]
    assert "created_by" not in flag_body
    assert "reviewed_by" not in flag_body
    assert "meta" not in flag_body

    ok = api_client.get(f"/v1/flags/{open_flag.id}")
    assert ok.status_code == 200
    assert ok.json()["status"] == "open"

    hidden = api_client.get(f"/v1/flags/{dismissed.id}")
    assert hidden.status_code == 404


def test_tenders_awards_contracts(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    agency = create_party(
        db_connection,
        PartyCreate(party_type="agency", canonical_name="Test Agency"),
    )
    supplier = create_party(
        db_connection,
        PartyCreate(party_type="company", canonical_name="Test Supplier"),
    )
    tender_id = db_connection.execute(
        text(
            """
            INSERT INTO tenders (ocid, agency_id, title, method, value_amount)
            VALUES ('ocds-test-1', :agency_id, 'Road works', 'open', 1000000)
            RETURNING id
            """
        ),
        {"agency_id": agency.id},
    ).scalar_one()
    award_id = db_connection.execute(
        text(
            """
            INSERT INTO awards (tender_id, supplier_id, value_amount)
            VALUES (:tender_id, :supplier_id, 900000)
            RETURNING id
            """
        ),
        {"tender_id": tender_id, "supplier_id": supplier.id},
    ).scalar_one()
    contract_id = db_connection.execute(
        text(
            """
            INSERT INTO contracts (award_id, supplier_id, agency_id, value_amount, status)
            VALUES (:award_id, :supplier_id, :agency_id, 900000, 'active')
            RETURNING id
            """
        ),
        {
            "award_id": award_id,
            "supplier_id": supplier.id,
            "agency_id": agency.id,
        },
    ).scalar_one()

    tenders = api_client.get("/v1/tenders")
    assert tenders.status_code == 200
    assert tenders.json()["count"] == 1
    assert tenders.json()["items"][0]["title"] == "Road works"
    assert "meta" not in tenders.json()["items"][0]

    tender = api_client.get(f"/v1/tenders/{tender_id}")
    assert tender.status_code == 200
    assert tender.json()["ocid"] == "ocds-test-1"

    award = api_client.get(f"/v1/awards/{award_id}")
    assert award.status_code == 200
    assert award.json()["value_amount"] == 900000

    contract = api_client.get(f"/v1/contracts/{contract_id}")
    assert contract.status_code == 200
    assert contract.json()["status"] == "active"

    assert api_client.get(f"/v1/tenders/{uuid4()}").status_code == 404
    assert api_client.get(f"/v1/awards/{uuid4()}").status_code == 404
    assert api_client.get(f"/v1/contracts/{uuid4()}").status_code == 404
    assert tenders.json()["items"][0]["ocp_retrieved_on"] is None
    assert tenders.json()["items"][0]["portal_status"] is None
    assert tenders.json()["items"][0]["publication_date"] is None
    assert tenders.json()["items"][0]["portal_class"] is None
    assert award.json()["ocp_retrieved_on"] is None
    assert contract.json()["ocp_retrieved_on"] is None


def test_portal_listing_fields_on_public_tender(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    """#230 / #236: Status / Publication Date / Class project from meta; raw meta stays private."""
    agency = create_party(
        db_connection,
        PartyCreate(party_type="agency", canonical_name="Portal Agency"),
    )
    tender_id = db_connection.execute(
        text(
            """
            INSERT INTO tenders (ocid, agency_id, title, method, value_amount, meta)
            VALUES (
              'ocds-portal-1', :agency_id, 'Portal road', NULL, 1000000,
              CAST(:meta AS jsonb)
            )
            RETURNING id
            """
        ),
        {
            "agency_id": agency.id,
            "meta": (
                '{"status_raw":"VALID","status_display":"Valid",'
                '"publication_date":"2026-07-06",'
                '"portal_class":"GOVERNMENT ORGANISATION (GO)"}'
            ),
        },
    ).scalar_one()

    body = api_client.get(f"/v1/tenders/{tender_id}").json()
    assert "meta" not in body
    assert body["portal_status"] == "Valid"
    assert body["publication_date"] == "2026-07-06"
    assert body["portal_class"] == "GOVERNMENT ORGANISATION (GO)"

    # Unknown fold → public status falls back to raw.
    unknown_id = db_connection.execute(
        text(
            """
            INSERT INTO tenders (ocid, agency_id, title, meta)
            VALUES (
              'ocds-portal-2', :agency_id, 'Active listing',
              '{"status_raw":"Active"}'::jsonb
            )
            RETURNING id
            """
        ),
        {"agency_id": agency.id},
    ).scalar_one()
    unknown = api_client.get(f"/v1/tenders/{unknown_id}").json()
    assert unknown["portal_status"] == "Active"
    assert unknown["publication_date"] is None
    assert unknown["portal_class"] is None


def test_ocp_retrieved_on_on_public_amounts(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    """Spec 0042 / #206: archive amounts carry ocp_retrieved_on; full meta stays private."""
    agency = create_party(
        db_connection,
        PartyCreate(party_type="agency", canonical_name="OCP Agency"),
    )
    supplier = create_party(
        db_connection,
        PartyCreate(party_type="company", canonical_name="OCP Supplier"),
    )
    tender_id = db_connection.execute(
        text(
            """
            INSERT INTO tenders (
                ocid, agency_id, title, method, value_amount, state_code, meta
            ) VALUES (
                'ocds-ocp-1', :agency_id, 'OCP road', 'open', 500000, 'ED',
                CAST(:meta AS jsonb)
            )
            RETURNING id
            """
        ),
        {
            "agency_id": agency.id,
            "meta": (
                '{"source_kind":"ocp_registry","ocp_retrieved_on":"2022-06-03",'
                '"attribution":"secret"}'
            ),
        },
    ).scalar_one()
    live_id = db_connection.execute(
        text(
            """
            INSERT INTO tenders (
                ocid, agency_id, title, method, value_amount, state_code, meta
            ) VALUES (
                'ocds-live-1', :agency_id, 'Live road', 'open', 100, 'ED',
                CAST(:meta AS jsonb)
            )
            RETURNING id
            """
        ),
        {
            "agency_id": agency.id,
            "meta": '{"source_kind":"live_portal","ocp_retrieved_on":"2022-06-03"}',
        },
    ).scalar_one()
    award_id = db_connection.execute(
        text(
            """
            INSERT INTO awards (tender_id, supplier_id, value_amount, meta)
            VALUES (:tender_id, :supplier_id, 450000, CAST(:meta AS jsonb))
            RETURNING id
            """
        ),
        {
            "tender_id": tender_id,
            "supplier_id": supplier.id,
            "meta": '{"source_kind":"ocp_registry"}',
        },
    ).scalar_one()
    contract_id = db_connection.execute(
        text(
            """
            INSERT INTO contracts (
                award_id, supplier_id, agency_id, value_amount, status, meta
            ) VALUES (
                :award_id, :supplier_id, :agency_id, 450000, 'active',
                CAST(:meta AS jsonb)
            )
            RETURNING id
            """
        ),
        {
            "award_id": award_id,
            "supplier_id": supplier.id,
            "agency_id": agency.id,
            "meta": '{"source_kind":"ocp_registry"}',
        },
    ).scalar_one()

    ocp = api_client.get(f"/v1/tenders/{tender_id}")
    assert ocp.status_code == 200
    body = ocp.json()
    assert body["ocp_retrieved_on"] == "2022-06-03"
    assert body["value_amount"] == 500000
    assert "meta" not in body
    assert "attribution" not in body

    live = api_client.get(f"/v1/tenders/{live_id}")
    assert live.json()["ocp_retrieved_on"] is None

    award = api_client.get(f"/v1/awards/{award_id}")
    assert award.json()["ocp_retrieved_on"] == "2022-06-03"

    contract = api_client.get(f"/v1/contracts/{contract_id}")
    assert contract.json()["ocp_retrieved_on"] == "2022-06-03"

    mapped = api_client.get("/v1/map/states")
    by_id = {item["id"]: item for item in mapped.json()["items"]}
    assert by_id["ED"]["ocp_archive_tender_count"] == 1
    assert by_id["ED"]["ocp_retrieved_on_min"] == "2022-06-03"
    assert by_id["ED"]["ocp_retrieved_on_max"] == "2022-06-03"


def test_tender_geo_year_filters_and_facets(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    agency = create_party(
        db_connection,
        PartyCreate(party_type="agency", canonical_name="Ekiti Agency"),
    )
    db_connection.execute(
        text(
            """
            INSERT INTO tenders (
                ocid, agency_id, title, method, value_amount,
                state_code, lga, fiscal_year
            ) VALUES
            ('ocds-ek-1', :agency_id, 'Ekiti road', 'open', 100,
             'EK', 'ADO-EKITI', 2026),
            ('ocds-la-1', :agency_id, 'Lagos bridge', 'open', 200,
             'LA', 'IKEJA', 2025)
            """
        ),
        {"agency_id": agency.id},
    )
    ekiti = api_client.get("/v1/tenders", params={"state": "EK", "year": 2026})
    assert ekiti.status_code == 200
    assert ekiti.json()["count"] == 1
    assert ekiti.json()["items"][0]["lga"] == "ADO-EKITI"
    assert ekiti.json()["items"][0]["state_code"] == "EK"

    lga = api_client.get("/v1/tenders", params={"lga": "IKEJA"})
    assert lga.json()["count"] == 1
    assert lga.json()["items"][0]["title"] == "Lagos bridge"

    facets = api_client.get("/v1/facets")
    assert facets.status_code == 200
    body = facets.json()
    assert "EK" in {row["code"] for row in body["states"]}
    assert 2026 in body["years"]
    assert "ADO-EKITI" in body["lgas"]
    state_names = [row["name"] for row in body["states"]]
    assert state_names == sorted(state_names, key=str.casefold)
    assert state_names.index("Bayelsa") < state_names.index("Borno")
    # Used tender states (Ekiti, Lagos) must not jump ahead of Abia.
    assert state_names[0] == "Abia"
    assert state_names.index("Abia") < state_names.index("Ekiti")
    assert body["lgas"] == sorted(body["lgas"], key=str.casefold)

    ekiti_facets = api_client.get("/v1/facets", params={"state": "EK"})
    assert ekiti_facets.status_code == 200
    ekiti_lgas = ekiti_facets.json()["lgas"]
    assert "ADO-EKITI" in ekiti_lgas
    assert "IKEJA" not in ekiti_lgas

    la_facets = api_client.get("/v1/facets", params={"state": "LA"})
    assert "IKEJA" in la_facets.json()["lgas"]
    assert "ADO-EKITI" not in la_facets.json()["lgas"]


def test_map_states_aggregates(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    agency = create_party(
        db_connection,
        PartyCreate(party_type="agency", canonical_name="Map Agency"),
    )
    tender_id = db_connection.execute(
        text(
            """
            INSERT INTO tenders (
                ocid, agency_id, title, method, value_amount, state_code, fiscal_year
            ) VALUES (
                'ocds-map-la', :agency_id, 'Lagos works', 'open', 50000, 'LA', 2026
            )
            RETURNING id
            """
        ),
        {"agency_id": agency.id},
    ).scalar_one()
    upsert_open_flag(
        db_connection,
        FlagDraft(
            subject_type="tender",
            subject_id=tender_id,
            rule="single_bidder",
            severity="medium",
            evidence={"summary": "map aggregate test"},
            created_by="test",
        ),
    )

    response = api_client.get("/v1/map/states")
    assert response.status_code == 200
    body = response.json()
    assert body["count"] >= 37
    by_id = {item["id"]: item for item in body["items"]}
    assert "LA" in by_id
    assert by_id["LA"]["contract_volume"] == 50000
    assert by_id["LA"]["tender_count"] == 1
    assert by_id["LA"]["open_flag_count"] == 1
    assert by_id["LA"]["anomaly_density"] == 1.0
    assert by_id["LA"]["ocp_archive_tender_count"] == 0
    assert by_id["LA"]["ocp_retrieved_on_min"] is None
    assert by_id["EK"]["contract_volume"] == 0

    filtered = api_client.get("/v1/map/states", params={"year": 2025})
    assert filtered.status_code == 200
    assert {item["id"]: item for item in filtered.json()["items"]}["LA"]["tender_count"] == 0


def test_sources_state_filter_exact_region(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    ekiti = create_source(
        db_connection,
        SourceCreate(
            name="Ekiti portal",
            jurisdiction="state",
            region="Ekiti",
            category="procurement",
            url=f"https://example.test/ekiti/{uuid4().hex}",
            fetch_method="http",
            format="html",
            added_by="test",
        ),
    )
    approve_source(db_connection, ekiti.id, approved_by="human:test")
    niger = create_source(
        db_connection,
        SourceCreate(
            name="Niger state portal",
            jurisdiction="state",
            region="Niger",
            category="procurement",
            url=f"https://example.test/niger/{uuid4().hex}",
            fetch_method="http",
            format="html",
            added_by="test",
        ),
    )
    approve_source(db_connection, niger.id, approved_by="human:test")
    nigeria_wide = create_source(
        db_connection,
        SourceCreate(
            name="Federal Nigeria catalog",
            jurisdiction="federal",
            region="Federal Republic of Nigeria",
            category="other",
            url=f"https://example.test/nigeria/{uuid4().hex}",
            fetch_method="http",
            format="html",
            added_by="test",
        ),
    )
    approve_source(db_connection, nigeria_wide.id, approved_by="human:test")

    by_ek = api_client.get("/v1/sources", params={"state": "EK"})
    assert by_ek.status_code == 200
    names = {item["name"] for item in by_ek.json()["items"]}
    assert "Ekiti portal" in names
    assert "Niger state portal" not in names

    by_ni = api_client.get("/v1/sources", params={"state": "NI"})
    ni_names = {item["name"] for item in by_ni.json()["items"]}
    assert "Niger state portal" in ni_names
    # Must not substring-match "Nigeria".
    assert "Federal Nigeria catalog" not in ni_names


def test_v1_is_get_only(api_client: TestClient) -> None:
    for method in ("post", "put", "patch", "delete"):
        response = getattr(api_client, method)("/v1/parties")
        assert response.status_code in {405, 422}


def test_party_query_filters(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    create_party(
        db_connection,
        PartyCreate(party_type="agency", canonical_name="Lagos Ministry"),
    )
    create_party(
        db_connection,
        PartyCreate(party_type="company", canonical_name="Lagos Builders Ltd"),
    )
    filtered = api_client.get("/v1/parties", params={"party_type": "company", "q": "lagos"})
    assert filtered.status_code == 200
    items = filtered.json()["items"]
    assert len(items) == 1
    assert items[0]["party_type"] == "company"
    assert "Builders" in items[0]["canonical_name"]


def test_awards_list_filters_and_empty_page(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    empty = api_client.get("/v1/awards")
    assert empty.status_code == 200
    assert empty.json() == {"items": [], "limit": 50, "offset": 0, "count": 0, "total": 0}

    agency = create_party(
        db_connection,
        PartyCreate(party_type="agency", canonical_name="Awards List Agency"),
    )
    supplier_a = create_party(
        db_connection,
        PartyCreate(party_type="company", canonical_name="Supplier A"),
    )
    supplier_b = create_party(
        db_connection,
        PartyCreate(party_type="company", canonical_name="Supplier B"),
    )
    tender_a = db_connection.execute(
        text(
            """
            INSERT INTO tenders (ocid, agency_id, title, value_amount)
            VALUES ('ocds-awards-a', :agency_id, 'Tender A', 100)
            RETURNING id
            """
        ),
        {"agency_id": agency.id},
    ).scalar_one()
    tender_b = db_connection.execute(
        text(
            """
            INSERT INTO tenders (ocid, agency_id, title, value_amount)
            VALUES ('ocds-awards-b', :agency_id, 'Tender B', 200)
            RETURNING id
            """
        ),
        {"agency_id": agency.id},
    ).scalar_one()
    award_a = db_connection.execute(
        text(
            """
            INSERT INTO awards (tender_id, supplier_id, value_amount, awarded_at)
            VALUES (:tender_id, :supplier_id, 90, TIMESTAMPTZ '2026-08-01T00:00:00Z')
            RETURNING id
            """
        ),
        {"tender_id": tender_a, "supplier_id": supplier_a.id},
    ).scalar_one()
    db_connection.execute(
        text(
            """
            INSERT INTO awards (tender_id, supplier_id, value_amount, awarded_at)
            VALUES (:tender_id, :supplier_id, 180, TIMESTAMPTZ '2026-09-01T00:00:00Z')
            """
        ),
        {"tender_id": tender_b, "supplier_id": supplier_b.id},
    )

    by_tender = api_client.get("/v1/awards", params={"tender_id": str(tender_a)})
    assert by_tender.status_code == 200
    body = by_tender.json()
    assert body["count"] == 1
    item = body["items"][0]
    assert item["id"] == str(award_a)
    assert item["tender_id"] == str(tender_a)
    assert item["supplier_id"] == str(supplier_a.id)
    assert item["awarded_at"] is not None
    assert "meta" not in item

    by_supplier = api_client.get("/v1/awards", params={"supplier_id": str(supplier_b.id)})
    assert by_supplier.status_code == 200
    assert by_supplier.json()["count"] == 1
    assert by_supplier.json()["items"][0]["supplier_id"] == str(supplier_b.id)

    none = api_client.get("/v1/awards", params={"tender_id": str(uuid4())})
    assert none.status_code == 200
    assert none.json()["count"] == 0


def test_tender_journey_shape_pii_and_empty_steps(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    agency = create_party(
        db_connection,
        PartyCreate(
            party_type="agency",
            canonical_name="Journey Agency",
            identifiers={"rc": "SECRET-RC"},
            address={"city": "Ado"},
            meta={"roles": ["buyer", "procuringentity"]},
        ),
    )
    supplier = create_party(
        db_connection,
        PartyCreate(
            party_type="company",
            canonical_name="Journey Supplier Ltd",
            identifiers={"tin": "SECRET-TIN"},
            address={"city": "Ibadan"},
            meta={"roles": ["supplier"]},
        ),
    )
    tender_id = db_connection.execute(
        text(
            """
            INSERT INTO tenders (
                ocid, agency_id, title, value_amount, state_code, lga, fiscal_year
            ) VALUES (
                'ocds-journey-1', :agency_id, 'Journey road', 1000000,
                'EK', 'Ado-Ekiti', 2026
            )
            RETURNING id
            """
        ),
        {"agency_id": agency.id},
    ).scalar_one()
    award_id = db_connection.execute(
        text(
            """
            INSERT INTO awards (tender_id, supplier_id, value_amount, awarded_at)
            VALUES (
                :tender_id, :supplier_id, 950000,
                TIMESTAMPTZ '2026-11-15T12:00:00Z'
            )
            RETURNING id
            """
        ),
        {"tender_id": tender_id, "supplier_id": supplier.id},
    ).scalar_one()

    source = create_source(
        db_connection,
        SourceCreate(
            name="Journey Portal",
            jurisdiction="state",
            region="Ekiti",
            category="procurement",
            url=f"https://example.test/journey/{uuid4().hex}",
            fetch_method="http",
            format="html",
            added_by="test",
        ),
    )
    fetch_url = f"https://example.test/journey/fetch/{uuid4().hex}"
    fetch_id = db_connection.execute(
        text(
            """
            INSERT INTO fetch_records (
                source_id, url, requested_at, status_code, ok, sha256, archive_key
            ) VALUES (
                :source_id, :url, now(), 200, true,
                'journey-doc-sha', 'sha256/journey-doc-sha'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "url": fetch_url},
    ).scalar_one()
    document_id = db_connection.execute(
        text(
            """
            INSERT INTO documents (
                source_id, first_fetch_id, sha256, format, archive_key, title
            ) VALUES (
                :source_id, :fetch_id, 'journey-doc-sha', 'html',
                'sha256/journey-doc-sha', 'Ekiti portal page'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "fetch_id": fetch_id},
    ).scalar_one()
    extraction = create_extraction(
        db_connection,
        ExtractionCreate(
            document_id=document_id,
            method="json",
            method_version="test-1",
            derivation="extracted",
            confidence=1.0,
            ok=True,
            payload={"rows": 1},
            status="parsed",
        ),
    )
    create_provenance_edge(
        db_connection,
        ProvenanceEdgeCreate(
            subject_type="tender",
            subject_id=tender_id,
            document_id=document_id,
            extraction_id=extraction.id,
            method="json",
            derivation="extracted",
            confidence=1.0,
        ),
    )
    create_provenance_edge(
        db_connection,
        ProvenanceEdgeCreate(
            subject_type="award",
            subject_id=award_id,
            document_id=document_id,
            extraction_id=extraction.id,
            method="json",
            derivation="extracted",
            confidence=1.0,
        ),
    )

    missing = api_client.get(f"/v1/tenders/{uuid4()}/journey")
    assert missing.status_code == 404

    response = api_client.get(f"/v1/tenders/{tender_id}/journey")
    assert response.status_code == 200
    body = response.json()

    assert body["tender"]["id"] == str(tender_id)
    assert body["tender"]["ocid"] == "ocds-journey-1"
    assert "meta" not in body["tender"]

    assert body["agency"] == {
        "id": str(agency.id),
        "canonical_name": "Journey Agency",
        "party_type": "agency",
        "roles": ["buyer", "procuringentity"],
    }
    assert "identifiers" not in body["agency"]
    assert "address" not in body["agency"]
    assert "meta" not in body["agency"]

    assert len(body["awards"]) == 1
    journey_award = body["awards"][0]
    assert journey_award["id"] == str(award_id)
    assert journey_award["value_amount"] == 950000
    assert journey_award["awarded_at"].startswith("2026-11-15")
    assert journey_award["supplier"] == {
        "id": str(supplier.id),
        "canonical_name": "Journey Supplier Ltd",
        "party_type": "company",
        "roles": ["supplier"],
    }
    assert "identifiers" not in journey_award["supplier"]
    assert "address" not in journey_award["supplier"]

    assert body["contracts"] == []
    assert body["payments"] == []

    assert body["provenance"]["edge_count"] == 2
    assert body["provenance"]["status"] == "present"
    assert len(body["provenance"]["documents"]) == 1
    doc = body["provenance"]["documents"][0]
    assert doc["id"] == str(document_id)
    assert doc["sha256"] == "journey-doc-sha"
    assert doc["format"] == "html"
    assert doc["source_id"] == str(source.id)
    assert doc["source_name"] == "Journey Portal"
    assert doc["title"] == "Ekiti portal page"
    assert doc["archive_available"] is True
    assert doc["source_url"] == fetch_url
    assert doc["source_url"] != source.url
    assert doc["fetched_at"] is not None
    assert "archive_key" not in doc
    assert len(body["provenance"]["edges"]) == 2
    assert {edge["derivation"] for edge in body["provenance"]["edges"]} == {"extracted"}
    assert all(edge["confidence"] == 1.0 for edge in body["provenance"]["edges"])

    openapi = api_client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    assert "/v1/awards" in paths
    assert "/v1/tenders/{tender_id}/journey" in paths
    assert "/v1/tenders/{tender_id}/provenance" in paths
    assert "/v1/awards/{award_id}/provenance" in paths
    assert "/v1/parties/{party_id}/provenance" in paths


def test_tender_journey_includes_contracts_payments_and_contract_provenance(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    agency = create_party(
        db_connection,
        PartyCreate(party_type="agency", canonical_name="Contracted Agency"),
    )
    supplier = create_party(
        db_connection,
        PartyCreate(party_type="company", canonical_name="Contracted Supplier"),
    )
    tender_id = db_connection.execute(
        text(
            """
            INSERT INTO tenders (ocid, agency_id, title, value_amount)
            VALUES ('ocds-journey-contracted', :agency_id, 'With contract', 500)
            RETURNING id
            """
        ),
        {"agency_id": agency.id},
    ).scalar_one()
    award_id = db_connection.execute(
        text(
            """
            INSERT INTO awards (tender_id, supplier_id, value_amount, awarded_at)
            VALUES (
                :tender_id, :supplier_id, 500,
                TIMESTAMPTZ '2026-10-01T00:00:00Z'
            )
            RETURNING id
            """
        ),
        {"tender_id": tender_id, "supplier_id": supplier.id},
    ).scalar_one()
    contract_id = db_connection.execute(
        text(
            """
            INSERT INTO contracts (
                award_id, supplier_id, agency_id, value_amount, status, signed_at
            ) VALUES (
                :award_id, :supplier_id, :agency_id, 500, 'active',
                TIMESTAMPTZ '2026-10-02T00:00:00Z'
            )
            RETURNING id
            """
        ),
        {
            "award_id": award_id,
            "supplier_id": supplier.id,
            "agency_id": agency.id,
        },
    ).scalar_one()
    payment_id = db_connection.execute(
        text(
            """
            INSERT INTO payments (
                contract_id, agency_id, beneficiary_id, amount, paid_at, purpose,
                source_ref, meta
            ) VALUES (
                :contract_id, :agency_id, :beneficiary_id, 250,
                TIMESTAMPTZ '2026-10-15T00:00:00Z', 'First tranche',
                'pay-ref-secret', CAST(:meta AS jsonb)
            )
            RETURNING id
            """
        ),
        {
            "contract_id": contract_id,
            "agency_id": agency.id,
            "beneficiary_id": supplier.id,
            "meta": '{"internal": true}',
        },
    ).scalar_one()

    source = create_source(
        db_connection,
        SourceCreate(
            name="Contract Provenance Source",
            jurisdiction="federal",
            category="procurement",
            url=f"https://example.test/contract-prov/{uuid4().hex}",
            fetch_method="http",
            format="json",
            added_by="test",
        ),
    )
    fetch_id = db_connection.execute(
        text(
            """
            INSERT INTO fetch_records (
                source_id, url, requested_at, status_code, ok, sha256, archive_key
            ) VALUES (
                :source_id, :url, now(), 200, true,
                'contract-prov-sha', 'sha256/contract-prov-sha'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "url": source.url},
    ).scalar_one()
    document_id = db_connection.execute(
        text(
            """
            INSERT INTO documents (
                source_id, first_fetch_id, sha256, format, archive_key
            ) VALUES (
                :source_id, :fetch_id, 'contract-prov-sha', 'json',
                'sha256/contract-prov-sha'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "fetch_id": fetch_id},
    ).scalar_one()
    extraction = create_extraction(
        db_connection,
        ExtractionCreate(
            document_id=document_id,
            method="json",
            method_version="test-1",
            derivation="extracted",
            confidence=1.0,
            ok=True,
            payload={"contract": True},
            status="parsed",
        ),
    )
    create_provenance_edge(
        db_connection,
        ProvenanceEdgeCreate(
            subject_type="contract",
            subject_id=contract_id,
            document_id=document_id,
            extraction_id=extraction.id,
            method="json",
            derivation="extracted",
            confidence=1.0,
        ),
    )

    response = api_client.get(f"/v1/tenders/{tender_id}/journey")
    assert response.status_code == 200
    body = response.json()
    assert len(body["contracts"]) == 1
    assert body["contracts"][0]["id"] == str(contract_id)
    assert body["contracts"][0]["status"] == "active"
    assert "meta" not in body["contracts"][0]

    assert len(body["payments"]) == 1
    payment = body["payments"][0]
    assert payment["id"] == str(payment_id)
    assert payment["amount"] == 250
    assert payment["purpose"] == "First tranche"
    assert "meta" not in payment
    # Journey embed omits selecting source_ref → null (never leaks the upsert key).
    assert payment.get("source_ref") is None

    assert body["provenance"]["edge_count"] == 1
    assert body["provenance"]["status"] == "present"
    assert len(body["provenance"]["documents"]) == 1
    assert body["provenance"]["documents"][0]["id"] == str(document_id)
    assert body["provenance"]["documents"][0]["source_name"]
    assert len(body["provenance"]["edges"]) == 1


def test_subject_provenance_present_and_missing(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    agency = create_party(
        db_connection,
        PartyCreate(party_type="agency", canonical_name="Prov Agency"),
    )
    tender_with = db_connection.execute(
        text(
            """
            INSERT INTO tenders (ocid, agency_id, title, value_amount)
            VALUES ('ocds-prov-1', :agency_id, 'With edges', 100)
            RETURNING id
            """
        ),
        {"agency_id": agency.id},
    ).scalar_one()
    tender_without = db_connection.execute(
        text(
            """
            INSERT INTO tenders (ocid, agency_id, title, value_amount)
            VALUES ('ocds-prov-2', :agency_id, 'No edges', 50)
            RETURNING id
            """
        ),
        {"agency_id": agency.id},
    ).scalar_one()
    award_id = db_connection.execute(
        text(
            """
            INSERT INTO awards (tender_id, supplier_id, value_amount)
            VALUES (:tender_id, :supplier_id, 90)
            RETURNING id
            """
        ),
        {"tender_id": tender_with, "supplier_id": agency.id},
    ).scalar_one()

    source = create_source(
        db_connection,
        SourceCreate(
            name="Ekiti OCDS Portal",
            jurisdiction="state",
            region="Ekiti",
            category="procurement",
            url=f"https://example.test/prov/{uuid4().hex}",
            fetch_method="http",
            format="html",
            added_by="test",
        ),
    )
    fetch_id = db_connection.execute(
        text(
            """
            INSERT INTO fetch_records (
                source_id, url, requested_at, status_code, ok, sha256, archive_key
            ) VALUES (
                :source_id, :url, now(), 200, true, 'prov-doc-sha', 'sha256/prov-doc-sha'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "url": source.url},
    ).scalar_one()
    document_id = db_connection.execute(
        text(
            """
            INSERT INTO documents (
                source_id, first_fetch_id, sha256, format, archive_key, title
            ) VALUES (
                :source_id, :fetch_id, 'prov-doc-sha', 'html',
                'sha256/prov-doc-sha', 'Portal HTML archive'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "fetch_id": fetch_id},
    ).scalar_one()
    extraction = create_extraction(
        db_connection,
        ExtractionCreate(
            document_id=document_id,
            method="json",
            method_version="test-1",
            derivation="extracted",
            confidence=1.0,
            ok=True,
            payload={"rows": 1},
            status="parsed",
        ),
    )
    create_provenance_edge(
        db_connection,
        ProvenanceEdgeCreate(
            subject_type="tender",
            subject_id=tender_with,
            document_id=document_id,
            extraction_id=extraction.id,
            method="json",
            derivation="extracted",
            confidence=1.0,
        ),
    )
    create_provenance_edge(
        db_connection,
        ProvenanceEdgeCreate(
            subject_type="award",
            subject_id=award_id,
            document_id=document_id,
            extraction_id=extraction.id,
            method="json",
            derivation="inferred",
            confidence=0.9,
        ),
    )
    create_provenance_edge(
        db_connection,
        ProvenanceEdgeCreate(
            subject_type="party",
            subject_id=agency.id,
            document_id=document_id,
            extraction_id=extraction.id,
            method="json",
            derivation="inferred",
            confidence=0.8,
        ),
    )

    present = api_client.get(f"/v1/tenders/{tender_with}/provenance")
    assert present.status_code == 200
    body = present.json()
    assert body["subject_type"] == "tender"
    assert body["subject_id"] == str(tender_with)
    assert body["status"] == "present"
    assert body["edge_count"] == 1
    assert body["documents"][0]["source_name"] == "Ekiti OCDS Portal"
    assert body["documents"][0]["format"] == "html"
    assert body["documents"][0]["sha256"] == "prov-doc-sha"
    assert body["documents"][0]["archive_available"] is True
    assert body["documents"][0]["source_url"] == source.url
    assert body["documents"][0]["fetched_at"] is not None
    assert "archive_key" not in body["documents"][0]
    assert body["edges"][0]["derivation"] == "extracted"
    assert body["edges"][0]["confidence"] == 1.0
    assert body["edges"][0]["extraction_id"] == str(extraction.id)

    missing = api_client.get(f"/v1/tenders/{tender_without}/provenance")
    assert missing.status_code == 200
    miss = missing.json()
    assert miss["status"] == "missing"
    assert miss["edge_count"] == 0
    assert miss["documents"] == []
    assert miss["edges"] == []

    award_prov = api_client.get(f"/v1/awards/{award_id}/provenance")
    assert award_prov.status_code == 200
    assert award_prov.json()["status"] == "present"
    assert award_prov.json()["edges"][0]["confidence"] == 0.9

    party_prov = api_client.get(f"/v1/parties/{agency.id}/provenance")
    assert party_prov.status_code == 200
    assert party_prov.json()["status"] == "present"
    assert party_prov.json()["edges"][0]["derivation"] == "inferred"

    assert api_client.get(f"/v1/tenders/{uuid4()}/provenance").status_code == 404
    assert api_client.get(f"/v1/awards/{uuid4()}/provenance").status_code == 404
    assert api_client.get(f"/v1/parties/{uuid4()}/provenance").status_code == 404


def test_payments_list_detail_and_provenance(
    api_client: TestClient,
    db_connection: Connection,
) -> None:
    """GovSpend-style payments (null contract) are listable with source_ref; meta stays private."""
    agency = create_party(
        db_connection,
        PartyCreate(party_type="agency", canonical_name="Federal Paying MDA"),
    )
    beneficiary = create_party(
        db_connection,
        PartyCreate(party_type="company", canonical_name="Payment Beneficiary Ltd"),
    )
    payment_id = db_connection.execute(
        text(
            """
            INSERT INTO payments (
                contract_id, agency_id, beneficiary_id, amount, currency, paid_at,
                purpose, source_ref, meta
            ) VALUES (
                NULL, :agency_id, :beneficiary_id, 125000, 'NGN',
                TIMESTAMPTZ '2026-11-01T00:00:00Z', 'Fuel subsidy tranche',
                'govspend:PAY-TEST-1', CAST(:meta AS jsonb)
            )
            RETURNING id
            """
        ),
        {
            "agency_id": agency.id,
            "beneficiary_id": beneficiary.id,
            "meta": '{"payer_raw": "SECRET", "attribution": "BudgIT GovSpend"}',
        },
    ).scalar_one()

    empty_prefix = api_client.get("/v1/payments", params={"source_ref_prefix": "missing:"})
    assert empty_prefix.status_code == 200
    assert empty_prefix.json()["count"] == 0
    assert empty_prefix.json()["total"] == 0

    listed = api_client.get(
        "/v1/payments",
        params={"source_ref_prefix": "govspend:", "q": "Fuel", "limit": 10},
    )
    assert listed.status_code == 200
    body = listed.json()
    assert body["count"] == 1
    assert body["total"] == 1
    item = body["items"][0]
    assert item["id"] == str(payment_id)
    assert item["amount"] == 125000
    assert item["source_ref"] == "govspend:PAY-TEST-1"
    assert item["contract_id"] is None
    assert item["agency_id"] == str(agency.id)
    assert item["beneficiary_id"] == str(beneficiary.id)
    assert "meta" not in item

    detail = api_client.get(f"/v1/payments/{payment_id}")
    assert detail.status_code == 200
    assert detail.json()["purpose"] == "Fuel subsidy tranche"
    assert detail.json()["source_ref"] == "govspend:PAY-TEST-1"
    assert "meta" not in detail.json()

    assert api_client.get(f"/v1/payments/{uuid4()}").status_code == 404
    unknown = uuid4()
    assert api_client.get(f"/v1/payments/{unknown}/provenance").status_code == 404

    missing_prov = api_client.get(f"/v1/payments/{payment_id}/provenance")
    assert missing_prov.status_code == 200
    assert missing_prov.json()["subject_type"] == "payment"
    assert missing_prov.json()["status"] == "missing"
    assert missing_prov.json()["edge_count"] == 0

    source = create_source(
        db_connection,
        SourceCreate(
            name="GovSpend Fixture Source",
            jurisdiction="federal",
            category="payments",
            url=f"https://example.test/govspend/{uuid4().hex}",
            fetch_method="api",
            format="json",
            added_by="test",
        ),
    )
    fetch_id = db_connection.execute(
        text(
            """
            INSERT INTO fetch_records (
                source_id, url, requested_at, status_code, ok, sha256, archive_key
            ) VALUES (
                :source_id, :url, now(), 200, true,
                'govspend-pay-sha', 'sha256/govspend-pay-sha'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "url": source.url},
    ).scalar_one()
    document_id = db_connection.execute(
        text(
            """
            INSERT INTO documents (
                source_id, first_fetch_id, sha256, format, archive_key
            ) VALUES (
                :source_id, :fetch_id, 'govspend-pay-sha', 'json',
                'sha256/govspend-pay-sha'
            )
            RETURNING id
            """
        ),
        {"source_id": source.id, "fetch_id": fetch_id},
    ).scalar_one()
    extraction = create_extraction(
        db_connection,
        ExtractionCreate(
            document_id=document_id,
            method="json",
            method_version="test-1",
            derivation="extracted",
            confidence=1.0,
            ok=True,
            payload={"page": 1},
            status="parsed",
        ),
    )
    create_provenance_edge(
        db_connection,
        ProvenanceEdgeCreate(
            subject_type="payment",
            subject_id=payment_id,
            document_id=document_id,
            extraction_id=extraction.id,
            method="json",
            derivation="extracted",
            confidence=1.0,
        ),
    )
    present = api_client.get(f"/v1/payments/{payment_id}/provenance")
    assert present.status_code == 200
    present_body = present.json()
    assert present_body["status"] == "present"
    assert present_body["edge_count"] == 1
    assert present_body["edges"][0]["extraction_id"] == str(extraction.id)
    assert "region" not in present_body["edges"][0]
    assert "page" not in present_body["edges"][0]
    assert "archive_key" not in present_body["documents"][0]

    by_agency = api_client.get("/v1/payments", params={"agency_id": str(agency.id)})
    assert by_agency.status_code == 200
    assert by_agency.json()["count"] == 1
    assert by_agency.json()["total"] == 1

    for index in range(3):
        db_connection.execute(
            text(
                """
                INSERT INTO payments (
                    contract_id, agency_id, beneficiary_id, amount, currency, paid_at,
                    purpose, source_ref, meta
                ) VALUES (
                    NULL, :agency_id, :beneficiary_id, :amount, 'NGN',
                    TIMESTAMPTZ '2026-10-01T00:00:00Z' + (:index * INTERVAL '1 day'),
                    :purpose, :source_ref, '{}'::jsonb
                )
                """
            ),
            {
                "agency_id": agency.id,
                "beneficiary_id": beneficiary.id,
                "amount": 1000 + index,
                "index": index,
                "purpose": f"Paged fuel tranche {index}",
                "source_ref": f"govspend:PAY-PAGE-{index}",
            },
        )
    paged = api_client.get(
        "/v1/payments",
        params={"agency_id": str(agency.id), "q": "Paged fuel", "limit": 2, "offset": 0},
    )
    assert paged.status_code == 200
    paged_body = paged.json()
    assert paged_body["count"] == 2
    assert paged_body["limit"] == 2
    assert paged_body["total"] == 3
    assert paged_body["total"] > paged_body["count"]

    filters = api_client.get("/v1/payments/filter-options")
    assert filters.status_code == 200
    filter_body = filters.json()
    agency_names = [row["name"] for row in filter_body["agencies"]]
    beneficiary_names = [row["name"] for row in filter_body["beneficiaries"]]
    assert agency_names == sorted(agency_names, key=str.casefold)
    assert beneficiary_names == sorted(beneficiary_names, key=str.casefold)
    assert "Federal Paying MDA" in agency_names
    assert "Payment Beneficiary Ltd" in beneficiary_names
    assert filter_body["source_prefixes"] == ["govspend:"]

    openapi = api_client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    assert "/v1/payments" in paths
    assert "/v1/payments/filter-options" in paths
    assert "/v1/payments/{payment_id}" in paths
    assert "/v1/payments/{payment_id}/provenance" in paths
