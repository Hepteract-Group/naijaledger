from datetime import UTC, date, datetime
from uuid import uuid4

from naijaledger.finance.models import Party
from naijaledger.graph.plan import plan_finance_projection


def _party(
    *,
    name: str,
    party_type: str = "company",
    merged_into_id=None,
) -> Party:
    now = datetime.now(tz=UTC)
    return Party(
        id=uuid4(),
        party_type=party_type,  # type: ignore[arg-type]
        canonical_name=name,
        aliases=[],
        identifiers={},
        address=None,
        merged_into_id=merged_into_id,
        meta=None,
        created_at=now,
        updated_at=now,
    )


def test_plan_emits_agency_company_and_edges() -> None:
    agency = _party(name="Ministry", party_type="agency")
    company = _party(name="Supplier Co", party_type="company")
    tender_id = uuid4()
    award_id = uuid4()
    contract_id = uuid4()

    plan = plan_finance_projection(
        parties=[agency, company],
        tenders=[
            {
                "id": tender_id,
                "ocid": "ocds-1",
                "agency_id": agency.id,
                "title": "Widgets",
                "value_amount": 37_500_000_000,
                "currency": "NGN",
                "state_code": "EK",
                "lga": "Ado-Ekiti",
                "fiscal_year": 2026,
            }
        ],
        awards=[
            {
                "id": award_id,
                "tender_id": tender_id,
                "supplier_id": company.id,
                "value_amount": 37_500_000_000,
                "currency": "NGN",
                "awarded_at": date(2026, 11, 2),
            }
        ],
        contracts=[
            {
                "id": contract_id,
                "award_id": award_id,
                "agency_id": agency.id,
                "supplier_id": company.id,
                "status": "active",
            }
        ],
        canonical_ids={agency.id: agency.id, company.id: company.id},
    )

    labels = {tuple(node.labels) for node in plan.nodes}
    assert ("Agency", "FinanceParty") in labels
    assert ("Company", "FinanceParty") in labels
    assert ("Tender",) in labels
    rel_types = {rel.rel_type for rel in plan.relationships}
    assert {"ISSUED", "RESULTED_IN", "AWARDED_TO", "CONTRACTED", "SUPPLIED", "FROM_AWARD"} <= (
        rel_types
    )

    tender_node = next(node for node in plan.nodes if node.labels == ["Tender"])
    assert tender_node.properties["value_amount"] == 37_500_000_000
    assert tender_node.properties["currency"] == "NGN"
    assert tender_node.properties["state_code"] == "EK"
    assert tender_node.properties["state_name"] == "Ekiti"
    assert tender_node.properties["lga"] == "Ado-Ekiti"
    assert tender_node.properties["fiscal_year"] == 2026

    award_node = next(node for node in plan.nodes if node.labels == ["Award"])
    assert award_node.properties["awarded_at"] == "2026-11-02"
    assert award_node.properties["value_amount"] == 37_500_000_000
    assert award_node.properties["currency"] == "NGN"


def test_plan_skips_merged_party_nodes_and_resolves_fk() -> None:
    survivor = _party(name="Acme Surviving", party_type="company")
    merged = _party(name="Acme Old", party_type="company", merged_into_id=survivor.id)
    agency = _party(name="Agency", party_type="agency")
    tender_id = uuid4()
    award_id = uuid4()

    plan = plan_finance_projection(
        parties=[survivor, merged, agency],
        tenders=[
            {
                "id": tender_id,
                "ocid": None,
                "agency_id": agency.id,
                "title": "T",
            }
        ],
        awards=[
            {
                "id": award_id,
                "tender_id": tender_id,
                "supplier_id": merged.id,
            }
        ],
        contracts=[],
        canonical_ids={
            survivor.id: survivor.id,
            merged.id: survivor.id,
            agency.id: agency.id,
        },
    )

    party_ids = {node.properties["id"] for node in plan.nodes if "FinanceParty" in node.labels}
    assert str(survivor.id) in party_ids
    assert str(merged.id) not in party_ids

    awarded = [rel for rel in plan.relationships if rel.rel_type == "AWARDED_TO"]
    assert len(awarded) == 1
    assert awarded[0].end_id == survivor.id


def test_plan_leaves_blank_award_and_tender_finance_props_empty() -> None:
    agency = _party(name="Agency", party_type="agency")
    company = _party(name="Supplier", party_type="company")
    tender_id = uuid4()
    award_id = uuid4()

    plan = plan_finance_projection(
        parties=[agency, company],
        tenders=[
            {
                "id": tender_id,
                "ocid": None,
                "agency_id": agency.id,
                "title": "Blank money tender",
                "value_amount": None,
                "currency": None,
                "state_code": None,
                "lga": None,
                "fiscal_year": None,
            }
        ],
        awards=[
            {
                "id": award_id,
                "tender_id": tender_id,
                "supplier_id": company.id,
                "value_amount": None,
                "currency": None,
                "awarded_at": None,
            }
        ],
        contracts=[],
        canonical_ids={agency.id: agency.id, company.id: company.id},
    )

    tender_node = next(node for node in plan.nodes if node.labels == ["Tender"])
    assert tender_node.properties["value_amount"] is None
    assert tender_node.properties["state_name"] is None

    award_node = next(node for node in plan.nodes if node.labels == ["Award"])
    assert award_node.properties["awarded_at"] is None
    assert award_node.properties["value_amount"] is None
