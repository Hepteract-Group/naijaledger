"""Public graph subgraph endpoint (specs 0036, 0061)."""

from __future__ import annotations

import logging
from collections.abc import Generator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from neo4j.exceptions import Neo4jError
from sqlalchemy.engine import Connection

from naijaledger.api.deps import get_engine
from naijaledger.api.schemas import (
    PublicGraphDocument,
    PublicGraphFiltersApplied,
    PublicGraphLink,
    PublicGraphMatch,
    PublicGraphNode,
)
from naijaledger.graph.client import MemgraphClient
from naijaledger.graph.read import (
    SearchStoreUnavailable,
    clamp_subgraph_limit,
    fetch_subgraph,
    search_unavailable_subgraph,
    unavailable_subgraph,
)
from naijaledger.graph.subgraph_filters import (
    OverlongGraphQueryError,
    UnknownGraphKindError,
    assert_query_lengths,
    parse_kind_filters,
    trim_query_text,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["graph"])

_GRAPH_DESCRIPTION = (
    "Bounded read-only subgraph from the Memgraph finance projection. "
    "Accepts kind, state, q, seed_id, and limit. Filters apply before limit. "
    "No client Cypher. When Memgraph is unreachable, returns available=false "
    "with empty nodes/links (HTTP 200). Rel directions match the projection "
    "(e.g. FROM_AWARD is Contract→Award)."
)


def get_memgraph_client() -> Generator[MemgraphClient | None, None, None]:
    """Yield a live client, or None when Memgraph is unreachable."""
    client: MemgraphClient | None = None
    try:
        client = MemgraphClient.from_url()
        with client.driver.session() as session:
            session.run("RETURN 1")
    except Exception:
        if client is not None:
            client.close()
        yield None
        return
    try:
        yield client
    finally:
        client.close()


def _open_archive_connection(*, needed: bool) -> Connection | None:
    """Open Postgres only when state inheritance or archive search needs it."""
    if not needed:
        return None
    try:
        return get_engine().connect()
    except Exception:
        return None


@router.get(
    "/graph/subgraph",
    response_model=PublicGraphDocument,
    response_model_exclude_none=True,
    summary="Bounded live finance subgraph",
    description=_GRAPH_DESCRIPTION,
)
def get_graph_subgraph(
    client: Annotated[MemgraphClient | None, Depends(get_memgraph_client)],
    seed_id: Annotated[str | None, Query(max_length=128)] = None,
    limit: Annotated[int | None, Query(ge=1, le=200)] = None,
    kind: Annotated[list[str] | None, Query()] = None,
    state: Annotated[str | None, Query(max_length=64)] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> PublicGraphDocument:
    trimmed_q = trim_query_text(q)
    raw_state = state.strip() if isinstance(state, str) else state
    try:
        parse_kind_filters(kind)
        assert_query_lengths(q=q, state=state)
    except UnknownGraphKindError as exc:
        raise HTTPException(status_code=422, detail="unknown kind") from exc
    except OverlongGraphQueryError as exc:
        raise HTTPException(status_code=422, detail=f"{exc} too long") from exc

    if client is None:
        return _to_document(unavailable_subgraph(seed_id=seed_id))
    connection = _open_archive_connection(needed=bool(raw_state or trimmed_q))
    try:
        raw = fetch_subgraph(
            client.driver,
            seed_id=seed_id,
            limit=clamp_subgraph_limit(limit),
            kind=kind,
            state=raw_state,
            q=trimmed_q,
            connection=connection,
        )
    except SearchStoreUnavailable:
        if trimmed_q:
            return _to_document(
                search_unavailable_subgraph(
                    seed_id=seed_id, q=trimmed_q, kind=kind, state=raw_state
                )
            )
        logger.exception("Memgraph subgraph query failed")
        return _to_document(unavailable_subgraph(seed_id=seed_id))
    except (UnknownGraphKindError, OverlongGraphQueryError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Neo4jError:
        logger.exception("Memgraph subgraph query failed")
        return _to_document(unavailable_subgraph(seed_id=seed_id))
    finally:
        if connection is not None:
            connection.close()
    return _to_document(raw)


def _to_document(raw: dict[str, Any]) -> PublicGraphDocument:
    matches_raw = raw.get("matches")
    filters_raw = raw.get("filters_applied")
    return PublicGraphDocument(
        id=str(raw["id"]),
        title=str(raw["title"]),
        demo=bool(raw.get("demo", False)),
        available=bool(raw.get("available", True)),
        nodes=[PublicGraphNode(**node) for node in raw.get("nodes", [])],
        links=[PublicGraphLink(**link) for link in raw.get("links", [])],
        matches=(
            [PublicGraphMatch(**match) for match in matches_raw]
            if matches_raw is not None
            else None
        ),
        search_unavailable=raw.get("search_unavailable"),
        filters_applied=(
            PublicGraphFiltersApplied(**filters_raw) if isinstance(filters_raw, dict) else None
        ),
    )
