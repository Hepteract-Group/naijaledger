"""Memgraph / Bolt graph client (E6.4)."""

from __future__ import annotations

import os
from collections.abc import Sequence
from typing import Any, Protocol
from urllib.parse import urlparse

from neo4j import Driver, GraphDatabase

from naijaledger.graph.plan import GraphNode, GraphPlan, GraphRel

LIVE_MEMGRAPH_URL = "bolt://localhost:7687"
DEFAULT_MEMGRAPH_URL = LIVE_MEMGRAPH_URL
ISOLATED_TEST_MEMGRAPH_URL = "bolt://127.0.0.1:17687"
LIVE_MEMGRAPH_PORT = 7687
_BOLT_SCHEMES = frozenset({"bolt", "bolt+s", "bolt+ssc", "neo4j", "neo4j+s", "neo4j+ssc"})
_FINANCE_LABELS = (
    "Agency",
    "Company",
    "Person",
    "FinanceParty",
    "Tender",
    "Award",
    "Contract",
)


class GraphClient(Protocol):
    def wipe_finance_projection(self) -> None: ...

    def apply_plan(self, plan: GraphPlan) -> None: ...

    def rebuild_from_plan(self, plan: GraphPlan) -> None: ...

    def count_nodes(self, labels: Sequence[str] | None = None) -> int: ...

    def close(self) -> None: ...


class MemgraphClient:
    def __init__(self, driver: Driver) -> None:
        self._driver = driver

    @property
    def driver(self) -> Driver:
        return self._driver

    @classmethod
    def from_url(cls, url: str | None = None) -> MemgraphClient:
        resolved = resolve_api_memgraph_url(url)
        driver = GraphDatabase.driver(resolved, auth=None)
        return cls(driver)

    def close(self) -> None:
        self._driver.close()

    def wipe_finance_projection(self) -> None:
        # Labels are code constants only — never interpolate user/DB strings into Cypher.
        with self._driver.session() as session:
            for label in _FINANCE_LABELS:
                session.run(f"MATCH (n:{label}) DETACH DELETE n")

    def apply_plan(self, plan: GraphPlan) -> None:
        with self._driver.session() as session:
            for node in plan.nodes:
                _create_node(session, node)
            for rel in plan.relationships:
                _create_rel(session, rel)

    def rebuild_from_plan(self, plan: GraphPlan) -> None:
        """Wipe + apply in one write transaction so a mid-failure rolls back."""

        def _work(tx: Any) -> None:
            for label in _FINANCE_LABELS:
                tx.run(f"MATCH (n:{label}) DETACH DELETE n")
            for node in plan.nodes:
                labels = ":".join(node.labels)
                tx.run(
                    f"MERGE (n:{labels} {{id: $id}}) SET n += $props",
                    id=node.properties["id"],
                    props=node.properties,
                )
            for rel in plan.relationships:
                tx.run(
                    f"""
                    MATCH (a:{rel.start_label} {{id: $start_id}})
                    MATCH (b:{rel.end_label} {{id: $end_id}})
                    MERGE (a)-[r:{rel.rel_type}]->(b)
                    SET r += $props
                    """,
                    start_id=str(rel.start_id),
                    end_id=str(rel.end_id),
                    props=rel.properties,
                )

        with self._driver.session() as session:
            session.execute_write(_work)

    def count_nodes(self, labels: Sequence[str] | None = None) -> int:
        target = labels or ("FinanceParty", "Tender", "Award", "Contract")
        total = 0
        with self._driver.session() as session:
            for label in target:
                result = session.run(f"MATCH (n:{label}) RETURN count(n) AS c")
                record = result.single()
                if record is not None:
                    total += int(record["c"])
        return total


def _create_node(session: Any, node: GraphNode) -> None:
    labels = ":".join(node.labels)
    session.run(
        f"MERGE (n:{labels} {{id: $id}}) SET n += $props",
        id=node.properties["id"],
        props=node.properties,
    )


def _create_rel(session: Any, rel: GraphRel) -> None:
    session.run(
        f"""
        MATCH (a:{rel.start_label} {{id: $start_id}})
        MATCH (b:{rel.end_label} {{id: $end_id}})
        MERGE (a)-[r:{rel.rel_type}]->(b)
        SET r += $props
        """,
        start_id=str(rel.start_id),
        end_id=str(rel.end_id),
        props=rel.properties,
    )


def _env_url(name: str) -> str | None:
    raw = os.environ.get(name)
    if raw is None:
        return None
    stripped = raw.strip()
    return stripped or None


def effective_bolt_port(url: str) -> int:
    """Bolt port from the URI. Omitted port means 7687."""
    parsed = urlparse(url)
    if parsed.port is not None:
        return parsed.port
    if parsed.scheme in _BOLT_SCHEMES:
        return LIVE_MEMGRAPH_PORT
    msg = f"unsupported Memgraph URI (need bolt/neo4j scheme): {url!r}"
    raise ValueError(msg)


def is_live_memgraph_url(url: str) -> bool:
    """True when the effective Bolt port is the live local-run graph (7687)."""
    try:
        return effective_bolt_port(url) == LIVE_MEMGRAPH_PORT
    except ValueError:
        return False


def resolve_api_memgraph_url(url: str | None = None) -> str:
    """API / client default: explicit arg, env, then live localhost:7687."""
    return url or _env_url("MEMGRAPH_URL") or _env_url("MEMGRAPH_URI") or DEFAULT_MEMGRAPH_URL


def resolve_test_memgraph_url() -> str:
    """Isolated test graph. Never returns a live port-7687 URI."""
    resolved = _env_url("MEMGRAPH_TEST_URI") or ISOLATED_TEST_MEMGRAPH_URL
    if is_live_memgraph_url(resolved):
        raise ValueError(
            f"Engine tests refuse live Memgraph URI {resolved!r}; use {ISOLATED_TEST_MEMGRAPH_URL}"
        )
    return resolved


def resolve_rebuild_memgraph_url() -> str:
    """Rebuild target. Requires an explicit MEMGRAPH_URL or MEMGRAPH_URI."""
    resolved = _env_url("MEMGRAPH_URL") or _env_url("MEMGRAPH_URI")
    if resolved is None:
        raise ValueError(
            "Graph rebuild refused the live default "
            f"{LIVE_MEMGRAPH_URL}. Set MEMGRAPH_URI explicitly "
            f"(live rebuild: MEMGRAPH_URI={LIVE_MEMGRAPH_URL})."
        )
    return resolved


def running_in_ci() -> bool:
    ci = (os.environ.get("CI") or "").strip().lower()
    return ci in {"1", "true", "yes"} or bool(_env_url("GITHUB_ACTIONS"))


def isolated_test_graph_configured() -> bool:
    return _env_url("MEMGRAPH_TEST_URI") is not None


def memgraph_reachable(url: str) -> bool:
    """Probe an explicit Bolt URI. Never defaults to the live graph on 7687."""
    client: MemgraphClient | None = None
    try:
        client = MemgraphClient.from_url(url)
        with client._driver.session() as session:
            session.run("RETURN 1")
        return True
    except Exception:
        return False
    finally:
        if client is not None:
            client.close()
