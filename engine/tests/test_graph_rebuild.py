import os

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.finance.models import PartyCreate
from naijaledger.finance.service import create_party
from naijaledger.graph.client import (
    MemgraphClient,
    isolated_test_graph_configured,
    memgraph_reachable,
    resolve_test_memgraph_url,
    running_in_ci,
)
from naijaledger.graph.rebuild import rebuild_finance_graph


def _isolated_memgraph_url() -> str:
    try:
        url = resolve_test_memgraph_url()
    except ValueError as exc:
        pytest.fail(str(exc))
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


@pytest.fixture
def isolated_memgraph_url() -> str:
    """Resolve the isolated graph before any Alembic fixture runs."""
    return _isolated_memgraph_url()


@pytest.fixture
def graph_rebuild_db(isolated_memgraph_url: str, request: pytest.FixtureRequest) -> Connection:
    # Request db_connection only after the isolated check succeeds. Sibling
    # fixture params can still run Alembic first; getfixturevalue cannot.
    return request.getfixturevalue("db_connection")


def test_rebuild_finance_graph_idempotent(
    isolated_memgraph_url: str, graph_rebuild_db: Connection
) -> None:
    agency = create_party(
        graph_rebuild_db,
        PartyCreate(party_type="agency", canonical_name="Graph Agency"),
    )
    company = create_party(
        graph_rebuild_db,
        PartyCreate(party_type="company", canonical_name="Graph Supplier"),
    )
    tender_id = graph_rebuild_db.execute(
        text(
            """
            INSERT INTO tenders (
                ocid, agency_id, title, value_amount, currency,
                state_code, lga, fiscal_year
            )
            VALUES (
                'ocds-graph-1', :agency_id, 'Graph Tender', 1000, 'NGN',
                'EK', 'Ado-Ekiti', 2026
            )
            RETURNING id
            """
        ),
        {"agency_id": agency.id},
    ).scalar_one()
    award_id = graph_rebuild_db.execute(
        text(
            """
            INSERT INTO awards (
                tender_id, supplier_id, value_amount, currency, awarded_at
            )
            VALUES (
                :tender_id, :supplier_id, 1000, 'NGN', DATE '2026-11-02'
            )
            RETURNING id
            """
        ),
        {"tender_id": tender_id, "supplier_id": company.id},
    ).scalar_one()

    client = MemgraphClient.from_url(isolated_memgraph_url)
    try:
        first = rebuild_finance_graph(graph_rebuild_db, client)
        second = rebuild_finance_graph(graph_rebuild_db, client)
        assert first.nodes == second.nodes
        assert first.relationships == second.relationships
        assert client.count_nodes(("FinanceParty", "Tender", "Award")) >= 3
        with client.driver.session() as session:
            tender = session.run(
                "MATCH (n:Tender {id: $id}) RETURN n",
                id=str(tender_id),
            ).single()
            award = session.run(
                "MATCH (n:Award {id: $id}) RETURN n",
                id=str(award_id),
            ).single()
        assert tender is not None
        assert award is not None
        tender_props = dict(tender["n"])
        award_props = dict(award["n"])
        assert tender_props["value_amount"] == 1000
        assert tender_props["state_code"] == "EK"
        assert tender_props["state_name"] == "Ekiti"
        assert tender_props["lga"] == "Ado-Ekiti"
        assert tender_props["fiscal_year"] == 2026
        assert award_props["value_amount"] == 1000
        assert award_props["awarded_at"] == "2026-11-02"
    finally:
        client.close()


def test_rebuild_helper_does_not_read_live_memgraph_uri(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MEMGRAPH_URI", "bolt://localhost:7687")
    monkeypatch.delenv("MEMGRAPH_TEST_URI", raising=False)
    assert resolve_test_memgraph_url() == "bolt://127.0.0.1:17687"
    assert os.environ["MEMGRAPH_URI"] == "bolt://localhost:7687"


def test_missing_isolated_graph_fails_locally(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("MEMGRAPH_TEST_URI", raising=False)
    monkeypatch.setattr(
        "test_graph_rebuild.memgraph_reachable",
        lambda _url: False,
    )
    with pytest.raises(pytest.fail.Exception, match="bolt://127.0.0.1:17687"):
        _isolated_memgraph_url()


def test_missing_isolated_graph_skips_in_ci_when_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CI", "true")
    monkeypatch.delenv("MEMGRAPH_TEST_URI", raising=False)
    monkeypatch.setattr(
        "test_graph_rebuild.memgraph_reachable",
        lambda _url: False,
    )
    with pytest.raises(pytest.skip.Exception, match="no isolated Memgraph"):
        _isolated_memgraph_url()


def test_ci_fails_when_isolated_graph_is_configured_but_down(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("MEMGRAPH_TEST_URI", "bolt://127.0.0.1:17687")
    monkeypatch.setattr(
        "test_graph_rebuild.memgraph_reachable",
        lambda _url: False,
    )
    with pytest.raises(pytest.fail.Exception, match="bolt://127.0.0.1:17687"):
        _isolated_memgraph_url()
