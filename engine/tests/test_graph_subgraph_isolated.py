"""Isolated Memgraph checks for Graph state and archive search (specs 0061, 0068)."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest

from naijaledger.graph.client import (
    MemgraphClient,
    is_live_memgraph_url,
    isolated_test_graph_configured,
    memgraph_reachable,
    resolve_test_memgraph_url,
    running_in_ci,
)
from naijaledger.graph.read import fetch_subgraph

_NONSENSE_Q = "zzzxqnotarealquery364"
_UNIQUE_TITLE = "PR364 unique flyover deck"
_PREFIX = "pr364r2-"
_AGENCY_ID = f"{_PREFIX}agency"
_TENDER_ID = f"{_PREFIX}tender"
_AWARD_ID = f"{_PREFIX}award"
_CONTRACT_ID = f"{_PREFIX}contract"
_FIXTURE_IDS = (_AGENCY_ID, _TENDER_ID, _AWARD_ID, _CONTRACT_ID)


def _isolated_memgraph_url() -> str:
    try:
        url = resolve_test_memgraph_url()
    except ValueError as exc:
        pytest.fail(str(exc))
    if is_live_memgraph_url(url):
        pytest.fail(f"Engine tests refuse live Memgraph URI {url!r}")
    if memgraph_reachable(url):
        return url
    if running_in_ci() and not isolated_test_graph_configured():
        pytest.skip(
            "CI has no isolated Memgraph configured "
            f"(refusing live bolt://localhost:7687; tried {url})"
        )
    pytest.fail(
        f"Isolated Memgraph at {url} is not reachable. "
        "Refusing to fall back to bolt://localhost:7687."
    )


def _delete_fixture(session: Any) -> None:
    session.run(
        "MATCH (n) WHERE n.id IN $ids DETACH DELETE n",
        ids=list(_FIXTURE_IDS),
    )


def _seed_fixture(session: Any) -> None:
    _delete_fixture(session)
    session.run(
        """
        CREATE (agency:Agency:FinanceParty {id: $agency_id, name: $agency_name})
        CREATE (tender:Tender {id: $tender_id, title: $title, state_code: 'EK'})
        CREATE (award:Award {id: $award_id})
        CREATE (contract:Contract {id: $contract_id, status: 'signed'})
        CREATE (agency)-[:ISSUED]->(tender)
        CREATE (tender)-[:RESULTED_IN]->(award)
        CREATE (contract)-[:FROM_AWARD]->(award)
        """,
        agency_id=_AGENCY_ID,
        agency_name="PR364 Ekiti Works",
        tender_id=_TENDER_ID,
        title=_UNIQUE_TITLE,
        award_id=_AWARD_ID,
        contract_id=_CONTRACT_ID,
    )


@pytest.fixture
def isolated_client() -> Generator[MemgraphClient, None, None]:
    client = MemgraphClient.from_url(_isolated_memgraph_url())
    try:
        with client.driver.session() as session:
            _seed_fixture(session)
        yield client
    finally:
        with client.driver.session() as session:
            _delete_fixture(session)
        client.close()


def test_isolated_state_ek_returns_inherited_award(isolated_client: MemgraphClient) -> None:
    sample = fetch_subgraph(isolated_client.driver, state="EK", limit=20)
    assert sample["available"] is True
    tender_doc = fetch_subgraph(
        isolated_client.driver,
        seed_id=_TENDER_ID,
        state="EK",
        limit=20,
    )
    assert tender_doc["available"] is True
    tender_ids = {node["id"] for node in tender_doc["nodes"]}
    assert _TENDER_ID in tender_ids
    assert _AWARD_ID in tender_ids
    assert _AGENCY_ID in tender_ids
    contract_doc = fetch_subgraph(
        isolated_client.driver,
        seed_id=_CONTRACT_ID,
        state="EK",
        limit=20,
    )
    assert contract_doc["available"] is True
    assert _CONTRACT_ID in {node["id"] for node in contract_doc["nodes"]}


def test_isolated_known_state_without_rows_stays_live_empty(
    isolated_client: MemgraphClient,
) -> None:
    doc = fetch_subgraph(isolated_client.driver, state="LA", limit=20)
    assert doc["available"] is True
    fixture_ids = set(_FIXTURE_IDS)
    assert fixture_ids.isdisjoint({node["id"] for node in doc["nodes"]})


def test_isolated_nonsense_query_returns_no_matches(isolated_client: MemgraphClient) -> None:
    doc = fetch_subgraph(isolated_client.driver, q=_NONSENSE_Q)
    assert doc["available"] is True
    assert doc["nodes"] == []
    assert doc["links"] == []
    assert doc.get("matches", []) == []


def test_isolated_unique_tender_title_seeds_stored_links(
    isolated_client: MemgraphClient,
) -> None:
    doc = fetch_subgraph(isolated_client.driver, q=_UNIQUE_TITLE)
    assert doc["available"] is True
    assert doc.get("matches") in (None, [])
    ids = {node["id"] for node in doc["nodes"]}
    assert _TENDER_ID in ids
    rels = {link["rel_type"] for link in doc["links"]}
    assert "ISSUED" in rels
    assert "RESULTED_IN" in rels
