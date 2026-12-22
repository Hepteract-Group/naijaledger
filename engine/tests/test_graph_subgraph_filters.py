"""Spec 0061 subgraph filters, connected sample, and archive search."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from fakes.graph_driver import (
    FakeGraphDriver,
    award,
    contract,
    party,
    rel,
    tender,
)
from naijaledger.api.app import create_app
from naijaledger.api.v1.graph import get_memgraph_client
from naijaledger.graph.read import SearchStoreUnavailable, fetch_subgraph, like_contains_pattern
from naijaledger.graph.subgraph_filters import collapse_search_hits, collect_bounded_nodes


def _public(node_id: str, kind: str, name: str, **extra: Any) -> dict[str, Any]:
    return {"id": node_id, "kind": kind, "name": name, "labels": [kind], **extra}


def test_collect_prefers_connected_nodes_and_respects_limit() -> None:
    agency = _public("a1", "party", "Works")
    road = _public("t1", "tender", "Road", state_code="EK")
    nodes, links = collect_bounded_nodes(
        [{"start": agency, "end": road, "rel_type": "ISSUED", "rid": 1}],
        [agency, road],
        kinds=None,
        in_state_ids=None,
        limit=80,
    )
    assert {node["id"] for node in nodes} == {"a1", "t1"}
    assert links[0]["rel_type"] == "ISSUED"
    assert len(nodes) <= 80


def test_filter_before_limit_keeps_out_of_sample_records() -> None:
    relationships = []
    isolated = []
    for index in range(6):
        supplier = _public(f"s{index}", "party", f"Supplier {index}")
        lagos_award = _public(f"aw{index}", "award", f"Award {index}")
        isolated.extend([supplier, lagos_award])
        relationships.append(
            {
                "start": lagos_award,
                "end": supplier,
                "rel_type": "AWARDED_TO",
                "rid": index,
            }
        )
    ekiti_agency = _public("ek-agency", "party", "Ekiti Works")
    ekiti_tender = _public("ek-tender", "tender", "Ekiti road", state_code="EK")
    isolated.extend([ekiti_agency, ekiti_tender])
    relationships.append(
        {
            "start": ekiti_agency,
            "end": ekiti_tender,
            "rel_type": "ISSUED",
            "rid": 99,
        }
    )

    default_nodes, _default_links = collect_bounded_nodes(
        relationships,
        isolated,
        kinds=None,
        in_state_ids=None,
        limit=3,
    )
    default_ids = {node["id"] for node in default_nodes}
    assert "ek-tender" not in default_ids

    tender_nodes, _ = collect_bounded_nodes(
        relationships,
        isolated,
        kinds=frozenset({"tender"}),
        in_state_ids=None,
        limit=3,
    )
    assert any(node["id"] == "ek-tender" for node in tender_nodes)
    assert all(node["kind"] in {"tender", "party"} for node in tender_nodes)

    in_state = frozenset({"ek-tender", "ek-agency"})
    state_nodes, _ = collect_bounded_nodes(
        relationships,
        isolated,
        kinds=None,
        in_state_ids=in_state,
        limit=3,
    )
    assert any(node["id"] == "ek-tender" for node in state_nodes)


def test_kind_tender_is_not_a_party_sample() -> None:
    relationships = []
    isolated = []
    for index in range(4):
        agency = _public(f"p{index}", "party", f"Party {index}")
        isolated.append(agency)
    road = _public("t-road", "tender", "Road")
    issuer = _public("p-issuer", "party", "Issuer")
    isolated.extend([road, issuer])
    relationships.append({"start": issuer, "end": road, "rel_type": "ISSUED", "rid": 1})
    nodes, links = collect_bounded_nodes(
        relationships,
        isolated,
        kinds=frozenset({"tender"}),
        in_state_ids=None,
        limit=10,
    )
    kinds = {node["kind"] for node in nodes}
    assert "tender" in kinds
    assert nodes[0]["kind"] != "party" or any(node["kind"] == "tender" for node in nodes)
    assert all(link["rel_type"] == "ISSUED" for link in links)


def test_collapse_tender_title_journey() -> None:
    hits = [
        {"id": "t1", "kind": "tender", "name": "Road works"},
        {"id": "aw1", "kind": "award", "name": "Award · aw1"},
        {"id": "c1", "kind": "contract", "name": "Contract · c1"},
    ]
    remaining = collapse_search_hits(hits, {"aw1": "t1", "c1": "t1"})
    assert remaining == ["tender:t1"]


def test_default_sample_returns_stored_links() -> None:
    agency = party("a1", "Works")
    road = tender("t1", "Road works", state_code="EK", ocid="ocds-1")
    driver = FakeGraphDriver(
        [agency, road],
        [rel(agency, road, "ISSUED", 1)],
    )
    doc = fetch_subgraph(driver, limit=10)
    assert doc["available"] is True
    assert {node["id"] for node in doc["nodes"]} == {"a1", "t1"}
    assert doc["links"][0]["rel_type"] == "ISSUED"
    assert doc["links"][0]["rel_type"] != "OWNS"


def test_kind_and_state_query_before_limit_on_fake_driver() -> None:
    nodes = []
    relationships = []
    for index in range(6):
        supplier = party(f"s{index}", f"Supplier {index}")
        lagos_award = award(f"aw{index}")
        nodes.extend([supplier, lagos_award])
        relationships.append(rel(lagos_award, supplier, "AWARDED_TO", index))
    agency = party("ek-agency", "Ekiti Works")
    road = tender("ek-tender", "Ekiti road", state_code="EK")
    nodes.extend([agency, road])
    relationships.append(rel(agency, road, "ISSUED", 99))
    driver = FakeGraphDriver(nodes, relationships)

    default = fetch_subgraph(driver, limit=3)
    assert "ek-tender" not in {node["id"] for node in default["nodes"]}

    tenders = fetch_subgraph(driver, limit=3, kind=["tender"])
    assert "ek-tender" in {node["id"] for node in tenders["nodes"]}

    ekiti = fetch_subgraph(driver, limit=3, state="EK")
    ids = {node["id"] for node in ekiti["nodes"]}
    assert "ek-tender" in ids
    assert all(
        node.get("state_code") in {None, "EK"} or node["kind"] == "party" for node in ekiti["nodes"]
    )


def _query_is_bounded(query: str) -> bool:
    return "LIMIT" in query


def test_sample_and_seed_reads_use_bounded_bolt_queries() -> None:
    agency = party("a1", "Works")
    road = tender("t1", "Road works", state_code="EK")
    driver = FakeGraphDriver([agency, road], [rel(agency, road, "ISSUED", 1)])

    fetch_subgraph(driver, limit=10)
    sample_queries = [query for query, _params in driver.session().queries]
    assert sample_queries
    assert all(_query_is_bounded(query) for query in sample_queries)
    assert not any("nl:node_page" in query for query in sample_queries)

    driver.session().queries.clear()
    fetch_subgraph(driver, seed_id="a1", limit=10)
    seed_queries = [query for query, _params in driver.session().queries]
    assert seed_queries
    assert all(_query_is_bounded(query) for query in seed_queries)
    assert any("nl:seed" in query or "nl:ego" in query for query in seed_queries)
    assert not any("nl:rel_page" in query for query in seed_queries)
    assert not any("nl:node_page" in query for query in seed_queries)


def test_hub_seed_does_not_return_more_than_limit() -> None:
    hub = party("hub", "Hub agency")
    nodes = [hub]
    relationships = []
    for index in range(30):
        road = tender(f"t{index}", f"Road {index}")
        nodes.append(road)
        relationships.append(rel(hub, road, "ISSUED", index))
    driver = FakeGraphDriver(nodes, relationships)
    doc = fetch_subgraph(driver, seed_id="hub", limit=3)
    assert len(doc["nodes"]) <= 3
    ego_limits = [
        params.get("limit") for query, params in driver.session().queries if "nl:ego" in query
    ]
    assert ego_limits
    assert all(isinstance(limit, int) and limit <= 200 for limit in ego_limits)


def test_neighbour_kept_for_link_counts_toward_limit() -> None:
    issuer = party("p-issuer", "Issuer")
    road = tender("t-road", "Road")
    driver = FakeGraphDriver([issuer, road], [rel(issuer, road, "ISSUED", 1)])
    capped = fetch_subgraph(driver, kind=["tender"], limit=1)
    assert len(capped["nodes"]) == 1
    assert capped["nodes"][0]["id"] == "t-road"
    with_neighbour = fetch_subgraph(driver, kind=["tender"], limit=2)
    assert {node["id"] for node in with_neighbour["nodes"]} == {"t-road", "p-issuer"}
    assert len(with_neighbour["nodes"]) <= 2


def test_state_ek_inherits_award_and_contract_and_drops_lagos() -> None:
    ek_agency = party("ek-agency", "Ekiti Works")
    ek_tender = tender("ek-tender", "Ekiti road", state_code="EK")
    ek_award = award("ek-award")
    ek_contract = contract("ek-contract")
    lagos_supplier = party("la-supplier", "Lagos supplier")
    lagos_award = award("la-award")
    driver = FakeGraphDriver(
        [ek_agency, ek_tender, ek_award, ek_contract, lagos_supplier, lagos_award],
        [
            rel(ek_agency, ek_tender, "ISSUED", 1),
            rel(ek_tender, ek_award, "RESULTED_IN", 2),
            rel(ek_contract, ek_award, "FROM_AWARD", 3),
            rel(lagos_award, lagos_supplier, "AWARDED_TO", 4),
        ],
    )
    doc = fetch_subgraph(driver, state="EK", limit=20)
    ids = {node["id"] for node in doc["nodes"]}
    assert "ek-award" in ids
    assert "ek-contract" in ids
    assert "ek-tender" in ids
    assert "ek-agency" in ids
    assert "la-award" not in ids
    assert "la-supplier" not in ids


def test_state_and_search_queries_bind_labels_in_query_text() -> None:
    agency = party("ek-agency", "Ekiti Works")
    road = tender("ek-tender", "Ekiti road", state_code="EK")
    driver = FakeGraphDriver([agency, road], [rel(agency, road, "ISSUED", 1)])

    fetch_subgraph(driver, state="EK", limit=10)
    neighbour_queries = [
        query for query, _params in driver.session().queries if "nl:neighbours" in query
    ]
    assert neighbour_queries
    for query in neighbour_queries:
        assert "n:Agency" in query
        assert "(n:Agency OR n:Company" in query
        assert "m:Agency" not in query

    driver.session().queries.clear()
    fetch_subgraph(driver, q="Ekiti road")
    search_queries = [query for query, _params in driver.session().queries if "nl:search" in query]
    assert search_queries
    for query in search_queries:
        assert "WHERE (n:Agency OR n:Company" in query
        assert "AND (" in query


def test_party_paging_keeps_later_in_state_party() -> None:
    first = party("party-a", "First agency")
    second = party("party-b", "Second agency")
    nodes = [first, second]
    relationships = []
    for index in range(40):
        road = tender(f"ek-a-{index:02d}", f"Ekiti road {index}", state_code="EK")
        nodes.append(road)
        relationships.append(rel(first, road, "ISSUED", index))
    later = tender("ek-b", "Later Ekiti road", state_code="EK")
    nodes.append(later)
    relationships.append(rel(second, later, "ISSUED", 99))
    driver = FakeGraphDriver(nodes, relationships)
    doc = fetch_subgraph(driver, state="EK", limit=80)
    ids = {node["id"] for node in doc["nodes"]}
    assert doc["available"] is True
    assert "party-b" in ids
    assert "ek-b" in ids


def test_memgraph_search_pages_past_first_eighty_hits() -> None:
    nodes = [party(f"p{index:02d}", f"Warehouse {index}") for index in range(80)]
    late = tender("z-late", "Warehouse late tender")
    nodes.append(late)
    driver = FakeGraphDriver(nodes, [])
    doc = fetch_subgraph(driver, q="Warehouse")
    search_skips = [
        params.get("skip") for query, params in driver.session().queries if "nl:search" in query
    ]
    assert 0 in search_skips
    assert any(isinstance(skip, int) and skip >= 80 for skip in search_skips)
    assert doc["available"] is True
    assert doc["nodes"] == []
    assert len(doc.get("matches", [])) == 20


def test_like_contains_pattern_escapes_wildcards() -> None:
    assert like_contains_pattern("100%") == r"%100\%%"
    assert like_contains_pattern("a_b") == r"%a\_b%"
    assert like_contains_pattern(r"a\b") == r"%a\\b%"


def test_unknown_state_is_empty_live() -> None:
    driver = FakeGraphDriver([party("a1", "Works")], [])
    doc = fetch_subgraph(driver, state="NotAState")
    assert doc["available"] is True
    assert doc["nodes"] == []
    assert doc["links"] == []


def test_unique_tender_title_seeds_stored_links() -> None:
    agency = party("a1", "Works")
    road = tender("t1", "Unique flyover deck", state_code="EK")
    won = award("aw1")
    signed = contract("c1")
    driver = FakeGraphDriver(
        [agency, road, won, signed],
        [
            rel(agency, road, "ISSUED", 1),
            rel(road, won, "RESULTED_IN", 2),
            rel(signed, won, "FROM_AWARD", 3),
        ],
    )
    doc = fetch_subgraph(driver, q="Unique flyover deck")
    assert doc.get("matches") in (None, [])
    ids = {node["id"] for node in doc["nodes"]}
    assert "t1" in ids
    rels = {link["rel_type"] for link in doc["links"]}
    assert "ISSUED" in rels
    assert "RESULTED_IN" in rels


def test_multi_hit_search_returns_matches_without_expanding() -> None:
    driver = FakeGraphDriver(
        [
            tender("t1", "Market stall"),
            tender("t2", "Market road"),
        ],
        [],
    )
    doc = fetch_subgraph(driver, q="Market")
    assert doc["nodes"] == []
    assert doc["links"] == []
    assert {hit["id"] for hit in doc["matches"]} == {"t1", "t2"}


def test_search_store_failure_does_not_look_like_memgraph_down() -> None:
    driver = FakeGraphDriver(
        [party("a1", "Works")],
        [],
        search_error=RuntimeError("search down"),
    )
    try:
        fetch_subgraph(driver, q="Works")
        raise AssertionError("expected search failure")
    except SearchStoreUnavailable:
        pass


def test_out_of_filter_seed_is_empty() -> None:
    agency = party("a1", "Works")
    road = tender("t1", "Road", state_code="LA")
    driver = FakeGraphDriver([agency, road], [rel(agency, road, "ISSUED", 1)])
    doc = fetch_subgraph(driver, seed_id="t1", state="EK")
    assert doc["available"] is True
    assert doc["nodes"] == []


def test_unknown_seed_does_not_fall_back_to_sample() -> None:
    agency = party("a1", "Works")
    road = tender("t1", "Road", state_code="EK")
    driver = FakeGraphDriver([agency, road], [rel(agency, road, "ISSUED", 1)])
    doc = fetch_subgraph(driver, seed_id="missing")
    assert doc["nodes"] == []
    assert doc["links"] == []


def _client_for(driver: FakeGraphDriver) -> TestClient:
    application = create_app()
    fake_client = MagicMock()
    fake_client.driver = driver
    fake_client.close = MagicMock()

    def _override() -> Generator[Any, None, None]:
        yield fake_client

    application.dependency_overrides[get_memgraph_client] = _override
    return TestClient(application)


def test_api_rejects_unknown_kind_and_overlong_query() -> None:
    client = _client_for(FakeGraphDriver([party("a1", "Works")], []))
    try:
        unknown = client.get("/v1/graph/subgraph", params={"kind": "planet"})
        assert unknown.status_code == 422
        long_q = client.get("/v1/graph/subgraph", params={"q": "x" * 201})
        assert long_q.status_code == 422
        long_state = client.get("/v1/graph/subgraph", params={"state": "E" * 65})
        assert long_state.status_code == 422
        capped = client.get("/v1/graph/subgraph", params={"limit": 201})
        assert capped.status_code == 422
        cypher = client.get("/v1/graph/subgraph", params={"cypher": "MATCH (n) RETURN n"})
        assert cypher.status_code == 200
        openapi = client.get("/openapi.json").json()
        params = {
            item["name"] for item in openapi["paths"]["/v1/graph/subgraph"]["get"]["parameters"]
        }
        assert {"kind", "state", "q", "seed_id", "limit"} <= params
        assert "cypher" not in params
    finally:
        client.app.dependency_overrides.clear()


def test_api_search_unavailable_when_store_fails() -> None:
    client = _client_for(
        FakeGraphDriver([party("a1", "Works")], [], search_error=RuntimeError("nope"))
    )
    try:
        response = client.get("/v1/graph/subgraph", params={"q": "Works"})
        assert response.status_code == 200
        body = response.json()
        assert body["available"] is True
        assert body["search_unavailable"] is True
        assert body["nodes"] == []
        assert body["links"] == []
        assert body.get("matches", []) == []
    finally:
        client.app.dependency_overrides.clear()
