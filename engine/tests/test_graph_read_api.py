"""Unit tests for graph read helpers and public subgraph API."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from fakes.graph_driver import FakeGraphDriver, FakeNode, party, rel, tender
from naijaledger.api.app import create_app
from naijaledger.api.v1.graph import get_memgraph_client
from naijaledger.graph.read import (
    clamp_subgraph_limit,
    display_name_for_node,
    fetch_subgraph,
    kind_for_labels,
    public_extra_props,
    public_node_from_bolt,
    unavailable_subgraph,
)


def test_kind_and_display_name() -> None:
    assert kind_for_labels(["Agency", "FinanceParty"]) == "party"
    assert kind_for_labels(["Tender"]) == "tender"
    assert kind_for_labels(["Award"]) == "award"
    assert kind_for_labels(["Contract"]) == "contract"
    assert kind_for_labels(["Other"]) is None
    assert display_name_for_node(["Tender"], {"id": "abc", "title": "Road"}) == "Road"
    assert display_name_for_node(["Award"], {"id": "abcdef12-xxxx"}) == "Award · abcdef12"


def test_clamp_subgraph_limit() -> None:
    assert clamp_subgraph_limit(None) == 80
    assert clamp_subgraph_limit(0) == 1
    assert clamp_subgraph_limit(999) == 200


def test_public_extra_props_allowlist_and_state_name() -> None:
    assert public_extra_props(
        {
            "id": "t1",
            "title": "Road",
            "party_type": "agency",
            "value_amount": 1000,
            "currency": "NGN",
            "state_code": "EK",
            "lga": "Ado-Ekiti",
            "fiscal_year": 2026,
            "ocid": "ocds-1",
        }
    ) == {
        "ocid": "ocds-1",
        "value_amount": 1000,
        "currency": "NGN",
        "state_code": "EK",
        "state_name": "Ekiti",
        "lga": "Ado-Ekiti",
        "fiscal_year": 2026,
    }
    assert public_extra_props({"id": "a1", "awarded_at": None, "value_amount": None}) == {}


def test_public_node_from_bolt_includes_award_finance_props() -> None:
    award = FakeNode(
        ["Award"],
        {
            "id": "aw1",
            "awarded_at": "2026-11-02",
            "value_amount": 37_500_000_000,
            "currency": "NGN",
        },
    )
    public = public_node_from_bolt(award)
    assert public is not None
    assert public["kind"] == "award"
    assert public["awarded_at"] == "2026-11-02"
    assert public["value_amount"] == 37_500_000_000
    assert public["currency"] == "NGN"


def test_fetch_subgraph_sample_with_fake_driver() -> None:
    agency = party("a1", "Works")
    road = tender("t1", "Road works", state_code="EK", ocid="ocds-1")
    road._props["value_amount"] = 5000
    road._props["currency"] = "NGN"
    road._props["fiscal_year"] = 2026
    driver = FakeGraphDriver([agency, road], [rel(agency, road, "ISSUED", 1)])

    doc = fetch_subgraph(driver, limit=10)
    assert doc["available"] is True
    assert doc["demo"] is False
    assert {n["id"] for n in doc["nodes"]} == {"a1", "t1"}
    assert doc["nodes"][0]["kind"] in {"party", "tender"}
    by_id = {n["id"]: n for n in doc["nodes"]}
    assert by_id["t1"]["value_amount"] == 5000
    assert by_id["t1"]["state_name"] == "Ekiti"
    assert "value_amount" not in by_id["a1"]
    assert len(doc["links"]) == 1
    assert doc["links"][0]["rel_type"] == "ISSUED"


def test_fetch_subgraph_ego_seed_with_fake_driver() -> None:
    agency = party("a1", "Works")
    road = tender("t1", "Road works")
    driver = FakeGraphDriver([agency, road], [rel(agency, road, "ISSUED", 7)])

    doc = fetch_subgraph(driver, seed_id="a1", limit=10)
    assert doc["id"] == "live-a1"
    assert {n["id"] for n in doc["nodes"]} == {"a1", "t1"}
    by_id = {n["id"]: n for n in doc["nodes"]}
    assert by_id["a1"]["kind"] == "party"
    assert by_id["t1"]["kind"] == "tender"
    assert by_id["t1"]["name"] == "Road works"
    assert len(doc["links"]) == 1
    assert doc["links"][0]["source"] == "a1"
    assert doc["links"][0]["target"] == "t1"
    assert doc["links"][0]["rel_type"] == "ISSUED"


def test_unavailable_subgraph_shape() -> None:
    doc = unavailable_subgraph()
    assert doc["available"] is False
    assert doc["nodes"] == []
    assert doc["links"] == []


@pytest.fixture
def graph_api_client() -> Generator[TestClient, None, None]:
    application = create_app()

    def _none() -> Generator[None, None, None]:
        yield None

    application.dependency_overrides[get_memgraph_client] = _none
    client = TestClient(application)
    yield client
    application.dependency_overrides.clear()


def test_openapi_graph_node_value_amount_is_kobo(graph_api_client: TestClient) -> None:
    spec = graph_api_client.get("/openapi.json").json()
    schema = spec["components"]["schemas"]["PublicGraphNode"]["properties"]["value_amount"]
    description = str(schema.get("description", "")).lower()
    if not description:
        for option in schema.get("anyOf", []):
            description = str(option.get("description", "")).lower() or description
    assert "kobo" in description or "minor units" in description


def test_graph_subgraph_unavailable(graph_api_client: TestClient) -> None:
    response = graph_api_client.get("/v1/graph/subgraph")
    assert response.status_code == 200
    body = response.json()
    assert body["available"] is False
    assert body["demo"] is False
    assert body["nodes"] == []
    assert body["links"] == []


def test_graph_subgraph_live_override() -> None:
    application = create_app()
    driver = FakeGraphDriver([party("a1", "Works")], [])
    fake_client = MagicMock()
    fake_client._driver = driver
    fake_client.driver = driver
    fake_client.close = MagicMock()

    def _client() -> Generator[Any, None, None]:
        yield fake_client

    application.dependency_overrides[get_memgraph_client] = _client
    client = TestClient(application)
    try:
        response = client.get("/v1/graph/subgraph", params={"limit": 10})
        assert response.status_code == 200
        body = response.json()
        assert body["available"] is True
        assert body["nodes"][0]["name"] == "Works"
        assert body["nodes"][0]["kind"] == "party"
    finally:
        application.dependency_overrides.clear()
