"""Read-only Memgraph subgraph helpers for the public graph API (specs 0036, 0061)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal, Protocol

from sqlalchemy import text
from sqlalchemy.engine import Connection

from naijaledger.finance.geo import normalize_state_code, state_name_for_code
from naijaledger.graph.subgraph_filters import (
    ALLOWED_REL_TYPE_SET,
    ALLOWED_REL_TYPES,
    archive_text_matches,
    assert_query_lengths,
    collapse_search_hits,
    collect_bounded_nodes,
    node_matches_filters,
    ordered_search_matches,
    parse_kind_filters,
    relationship_is_candidate,
    seed_id_from_collapsed_key,
    trim_query_text,
)

GraphNodeKind = Literal["party", "tender", "award", "contract"]

_DEFAULT_LIMIT = 80
_MAX_LIMIT = 200
_SEARCH_HIT_CAP = 80
_LINK_CAP = 800
_HOP_CAP = 400
_NEIGHBOUR_PAGE = 40

_SEED_LABEL_FILTER = (
    "seed:Agency OR seed:Company OR seed:Person OR seed:Tender OR seed:Award OR seed:Contract"
)
_NODE_LABEL_FILTER = "n:Agency OR n:Company OR n:Person OR n:Tender OR n:Award OR n:Contract"
_START_LABEL_FILTER = "a:Agency OR a:Company OR a:Person OR a:Tender OR a:Award OR a:Contract"
_END_LABEL_FILTER = "b:Agency OR b:Company OR b:Person OR b:Tender OR b:Award OR b:Contract"
_NEIGHBOR_LABEL_FILTER = "m:Agency OR m:Company OR m:Person OR m:Tender OR m:Award OR m:Contract"
_NEIGHBOUR_N_LABEL_FILTER = "n:Agency OR n:Company OR n:Person OR n:Tender OR n:Award OR n:Contract"

# Additive public fields already on /v1/tenders and /v1/awards — no PII.
_PUBLIC_NODE_PROP_KEYS = (
    "ocid",
    "value_amount",
    "currency",
    "awarded_at",
    "state_code",
    "state_name",
    "lga",
    "fiscal_year",
)


class SearchStoreUnavailable(Exception):
    """Archive search failed while Memgraph itself is reachable."""


class BoltDriver(Protocol):
    def session(self) -> Any: ...


def clamp_subgraph_limit(limit: int | None) -> int:
    if limit is None:
        return _DEFAULT_LIMIT
    return max(1, min(int(limit), _MAX_LIMIT))


def kind_for_labels(labels: list[str]) -> GraphNodeKind | None:
    label_set = set(labels)
    if label_set & {"Agency", "Company", "Person", "FinanceParty"}:
        return "party"
    if "Tender" in label_set:
        return "tender"
    if "Award" in label_set:
        return "award"
    if "Contract" in label_set:
        return "contract"
    return None


def display_name_for_node(labels: list[str], props: dict[str, Any]) -> str:
    for key in ("name", "title", "status", "ocid"):
        value = props.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    kind = kind_for_labels(labels)
    node_id = str(props.get("id", ""))
    short = node_id[:8] if node_id else "?"
    if kind == "award":
        return f"Award · {short}"
    if kind == "contract":
        return f"Contract · {short}"
    if kind == "tender":
        return f"Tender · {short}"
    if kind == "party":
        return f"Party · {short}"
    return short


def _node_props(node: Any) -> dict[str, Any]:
    if node is None:
        return {}
    try:
        return dict(node)
    except TypeError:
        return {key: node[key] for key in node.keys()}


def _node_labels(node: Any) -> list[str]:
    labels = getattr(node, "labels", None)
    if labels is None:
        return []
    return list(labels)


def _normalize_public_prop(key: str, value: Any) -> Any:
    if value is None:
        return None
    if key == "awarded_at":
        if isinstance(value, datetime):
            return value.date().isoformat()
        if isinstance(value, date):
            return value.isoformat()
        text_value = str(value).strip()
        return text_value[:10] if text_value else None
    if key in {"value_amount", "fiscal_year"}:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
    if key in {"ocid", "currency", "state_code", "state_name", "lga"}:
        text_value = str(value).strip()
        return text_value or None
    return value


def public_extra_props(props: dict[str, Any]) -> dict[str, Any]:
    """Project allowlisted finance fields; omit blanks; resolve state_name when possible."""
    extra: dict[str, Any] = {}
    for key in _PUBLIC_NODE_PROP_KEYS:
        if key not in props:
            continue
        normalized = _normalize_public_prop(key, props.get(key))
        if normalized is not None:
            extra[key] = normalized
    if "state_name" not in extra:
        code = extra.get("state_code")
        if isinstance(code, str):
            resolved = state_name_for_code(code)
            if resolved:
                extra["state_name"] = resolved
    return extra


def public_node_from_bolt(node: Any) -> dict[str, Any] | None:
    props = _node_props(node)
    node_id = props.get("id")
    if node_id is None:
        return None
    labels = _node_labels(node)
    kind = kind_for_labels(labels)
    if kind is None:
        return None
    public: dict[str, Any] = {
        "id": str(node_id),
        "labels": labels,
        "name": display_name_for_node(labels, props),
        "kind": kind,
    }
    public.update(public_extra_props(props))
    if kind == "party":
        canonical = props.get("canonical_name")
        if (
            isinstance(canonical, str)
            and canonical.strip()
            and public["name"].startswith("Party ·")
        ):
            public["name"] = canonical.strip()
    return public


def fetch_subgraph(
    driver: BoltDriver,
    *,
    seed_id: str | None = None,
    limit: int | None = None,
    kind: list[str] | None = None,
    state: str | None = None,
    q: str | None = None,
    connection: Connection | None = None,
) -> dict[str, Any]:
    """Return a GraphDocument-shaped dict from Memgraph.

    Raises on Bolt errors so callers can mark ``available: false``.
    Search-store failures raise ``SearchStoreUnavailable``.
    """
    kinds = parse_kind_filters(kind)
    trimmed_q = trim_query_text(q)
    raw_state = trim_query_text(state)
    assert_query_lengths(q=trimmed_q if trimmed_q is not None else q, state=raw_state or state)
    capped = clamp_subgraph_limit(limit)
    normalised_state = normalize_state_code(raw_state) if raw_state else None
    filters_applied = _filters_applied(
        kinds=kinds,
        state=normalised_state,
        q=trimmed_q,
        seed_id=seed_id,
    )

    if raw_state and normalised_state is None:
        return _live_document(
            doc_id="live-empty",
            title="Live finance graph",
            nodes=[],
            links=[],
            filters_applied=filters_applied,
        )

    with driver.session() as session:
        state_index = (
            _StateIndex(session, state_code=normalised_state, connection=connection)
            if normalised_state
            else None
        )

        if seed_id:
            return _seeded_document(
                session,
                seed_id=seed_id,
                kinds=kinds,
                state_index=state_index,
                limit=capped,
                filters_applied=filters_applied,
            )

        if trimmed_q:
            try:
                hits, tender_ids = _search_archive(
                    session,
                    query=trimmed_q,
                    connection=connection,
                )
            except SearchStoreUnavailable:
                raise
            except Exception as exc:
                raise SearchStoreUnavailable("archive search failed") from exc
            remaining = collapse_search_hits(hits, tender_ids)
            if not remaining:
                return _live_document(
                    doc_id="live-search",
                    title="Live finance graph",
                    nodes=[],
                    links=[],
                    matches=[],
                    filters_applied=filters_applied,
                )
            if len(remaining) > 1:
                return _live_document(
                    doc_id="live-search",
                    title="Live finance graph",
                    nodes=[],
                    links=[],
                    matches=ordered_search_matches(hits),
                    filters_applied=filters_applied,
                )
            chosen = seed_id_from_collapsed_key(remaining[0])
            return _seeded_document(
                session,
                seed_id=chosen,
                kinds=kinds,
                state_index=state_index,
                limit=capped,
                filters_applied=filters_applied,
            )

        nodes, links = _bounded_sample(
            session,
            kinds=kinds,
            state_index=state_index,
            limit=capped,
        )
        return _live_document(
            doc_id="live-sample",
            title="Live finance graph",
            nodes=nodes,
            links=links,
            filters_applied=filters_applied,
        )


def unavailable_subgraph(*, seed_id: str | None = None) -> dict[str, Any]:
    return {
        "id": f"unavailable-{seed_id}" if seed_id else "unavailable",
        "title": "Memgraph unavailable",
        "demo": False,
        "available": False,
        "nodes": [],
        "links": [],
    }


def search_unavailable_subgraph(
    *,
    seed_id: str | None = None,
    q: str | None = None,
    kind: list[str] | None = None,
    state: str | None = None,
) -> dict[str, Any]:
    kinds = None
    try:
        kinds = parse_kind_filters(kind)
    except Exception:
        kinds = None
    return {
        "id": "search-unavailable",
        "title": "Archive search unavailable",
        "demo": False,
        "available": True,
        "nodes": [],
        "links": [],
        "matches": [],
        "search_unavailable": True,
        "filters_applied": _filters_applied(
            kinds=kinds,
            state=normalize_state_code(state) if state else None,
            q=trim_query_text(q),
            seed_id=seed_id,
        ),
    }


def like_contains_pattern(query: str) -> str:
    """Literal contains pattern: escape LIKE wildcards in the reader query."""
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _filters_applied(
    *,
    kinds: frozenset[GraphNodeKind] | None,
    state: str | None,
    q: str | None,
    seed_id: str | None,
) -> dict[str, Any]:
    return {
        "kind": sorted(kinds) if kinds else None,
        "state": state,
        "q": q,
        "seed_id": seed_id,
    }


def _live_document(
    *,
    doc_id: str,
    title: str,
    nodes: list[dict[str, Any]],
    links: list[dict[str, Any]],
    filters_applied: dict[str, Any],
    matches: list[dict[str, Any]] | None = None,
    search_unavailable: bool = False,
) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "id": doc_id,
        "title": title,
        "demo": False,
        "available": True,
        "nodes": nodes,
        "links": links,
        "filters_applied": filters_applied,
    }
    if matches is not None:
        doc["matches"] = matches
    if search_unavailable:
        doc["search_unavailable"] = True
    return doc


def _page_size(limit: int) -> int:
    return max(20, min(max(limit, 1) * 2, _MAX_LIMIT))


def _ids_in_state(
    state_index: _StateIndex | None,
    nodes: list[dict[str, Any]],
) -> frozenset[str] | None:
    if state_index is None:
        return None
    return state_index.ids_for(nodes)


class _StateIndex:
    """Resolve in-state membership from bounded hop reads, not a full projection dump."""

    def __init__(
        self,
        session: Any,
        *,
        state_code: str,
        connection: Connection | None,
    ) -> None:
        self._session = session
        self._state_code = state_code
        self._cache: dict[str, bool] = {}
        self._postgres_ids = (
            _postgres_inherited_ids(connection, state_code) if connection is not None else set()
        )

    def ids_for(self, nodes: list[dict[str, Any]]) -> frozenset[str]:
        self._resolve(nodes)
        return frozenset(node_id for node_id, ok in self._cache.items() if ok)

    def _resolve(self, nodes: list[dict[str, Any]]) -> None:
        pending = [node for node in nodes if str(node["id"]) not in self._cache]
        if not pending:
            return
        for node in pending:
            node_id = str(node["id"])
            if node_id in self._postgres_ids:
                self._cache[node_id] = True
                continue
            if node["kind"] == "tender":
                self._cache[node_id] = str(node.get("state_code") or "").upper() == self._state_code
        award_ids = [
            str(node["id"])
            for node in pending
            if node["kind"] == "award" and str(node["id"]) not in self._cache
        ]
        if award_ids:
            self._resolve_awards(award_ids)
        contract_ids = [
            str(node["id"])
            for node in pending
            if node["kind"] == "contract" and str(node["id"]) not in self._cache
        ]
        if contract_ids:
            self._resolve_contracts(contract_ids)
        party_nodes = [
            node
            for node in pending
            if node["kind"] == "party" and str(node["id"]) not in self._cache
        ]
        if party_nodes:
            self._resolve_parties(party_nodes)
        for node in pending:
            self._cache.setdefault(str(node["id"]), False)

    def _resolve_awards(self, award_ids: list[str]) -> None:
        skip = 0
        while True:
            rows = list(
                self._session.run(
                    """
                    /* nl:award_tenders */
                    MATCH (t:Tender)-[r:RESULTED_IN]-(a:Award)
                    WHERE a.id IN $ids
                    RETURN a.id AS award_id, t.id AS tender_id,
                           t.state_code AS state_code, t AS tender
                    SKIP $skip
                    LIMIT $limit
                    """,
                    ids=award_ids,
                    skip=skip,
                    limit=_HOP_CAP,
                )
            )
            for record in rows:
                award_id = str(record["award_id"])
                tender = public_node_from_bolt(record["tender"])
                state_code = record.get("state_code")
                in_state = (
                    str(state_code or "").upper() == self._state_code
                    or str(record["tender_id"]) in self._postgres_ids
                    or (
                        tender is not None
                        and str(tender.get("state_code") or "").upper() == self._state_code
                    )
                )
                if in_state:
                    self._cache[award_id] = True
                    self._cache[str(record["tender_id"])] = True
                else:
                    self._cache.setdefault(award_id, False)
            if len(rows) < _HOP_CAP:
                break
            skip += _HOP_CAP
        for award_id in award_ids:
            self._cache.setdefault(award_id, False)

    def _resolve_contracts(self, contract_ids: list[str]) -> None:
        skip = 0
        award_for_contract: dict[str, str] = {}
        while True:
            rows = list(
                self._session.run(
                    """
                    /* nl:contract_awards */
                    MATCH (c:Contract)-[r:FROM_AWARD]-(a:Award)
                    WHERE c.id IN $ids
                    RETURN c.id AS contract_id, a.id AS award_id, a AS award
                    SKIP $skip
                    LIMIT $limit
                    """,
                    ids=contract_ids,
                    skip=skip,
                    limit=_HOP_CAP,
                )
            )
            awards: list[dict[str, Any]] = []
            for record in rows:
                contract_id = str(record["contract_id"])
                award_id = str(record["award_id"])
                award_for_contract[contract_id] = award_id
                public_award = public_node_from_bolt(record["award"])
                if public_award is not None:
                    awards.append(public_award)
            if awards:
                self._resolve(awards)
            if len(rows) < _HOP_CAP:
                break
            skip += _HOP_CAP
        for contract_id in contract_ids:
            linked_award = award_for_contract.get(contract_id)
            inherited = bool(linked_award and self._cache.get(linked_award)) or (
                contract_id in self._postgres_ids
            )
            self._cache[contract_id] = inherited

    def _resolve_parties(self, party_nodes: list[dict[str, Any]]) -> None:
        # Page each party on its own. A shared SKIP over a shrinking id list
        # can skip the next party's neighbours after an earlier party resolves.
        for node in party_nodes:
            party_id = str(node["id"])
            if party_id in self._cache:
                continue
            self._cache[party_id] = self._party_has_in_state_neighbour(party_id)

    def _party_has_in_state_neighbour(self, party_id: str) -> bool:
        skip = 0
        while True:
            rows = list(
                self._session.run(
                    f"""
                    /* nl:neighbours */
                    MATCH (p)-[r]-(n)
                    WHERE p.id IN $ids
                      AND type(r) IN $rel_types
                      AND ({_NEIGHBOUR_N_LABEL_FILTER})
                    RETURN p.id AS id, n
                    ORDER BY n.id
                    SKIP $skip
                    LIMIT $limit
                    """,
                    ids=[party_id],
                    rel_types=list(ALLOWED_REL_TYPES),
                    skip=skip,
                    limit=_NEIGHBOUR_PAGE,
                )
            )
            neighbours: list[dict[str, Any]] = []
            for record in rows:
                public = public_node_from_bolt(record["n"])
                if public is not None:
                    neighbours.append(public)
            non_party = [item for item in neighbours if item["kind"] != "party"]
            if non_party:
                self._resolve(non_party)
            if any(self._cache.get(str(item["id"])) for item in non_party):
                return True
            if len(rows) < _NEIGHBOUR_PAGE:
                return False
            skip += len(rows)


def _bounded_sample(
    session: Any,
    *,
    kinds: frozenset[GraphNodeKind] | None,
    state_index: _StateIndex | None,
    limit: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not _has_allowlisted_rel(session):
        return _isolated_sample(session, kinds=kinds, state_index=state_index, limit=limit)

    page_size = _page_size(limit)
    skip = 0
    candidate_rels: list[dict[str, Any]] = []
    matching_ids: dict[str, dict[str, Any]] = {}
    while True:
        page = _rel_page(session, skip=skip, limit=page_size)
        if not page:
            break
        skip += len(page)
        endpoints = _neighbour_nodes(page)
        in_state_ids = _ids_in_state(state_index, endpoints)
        for rel in page:
            if relationship_is_candidate(
                rel["start"], rel["end"], kinds=kinds, in_state_ids=in_state_ids
            ):
                candidate_rels.append(rel)
                for endpoint in (rel["start"], rel["end"]):
                    if node_matches_filters(endpoint, kinds=kinds, in_state_ids=in_state_ids):
                        matching_ids[str(endpoint["id"])] = endpoint
        if len(matching_ids) >= limit:
            break
        if len(page) < page_size:
            break

    in_state_ids = _ids_in_state(state_index, _neighbour_nodes(candidate_rels))
    nodes, _unused_links = collect_bounded_nodes(
        candidate_rels,
        [],
        kinds=kinds,
        in_state_ids=in_state_ids,
        limit=limit,
    )
    links = _links_among(session, [str(node["id"]) for node in nodes])
    return nodes, links


def _isolated_sample(
    session: Any,
    *,
    kinds: frozenset[GraphNodeKind] | None,
    state_index: _StateIndex | None,
    limit: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    page_size = _page_size(limit)
    skip = 0
    isolated: list[dict[str, Any]] = []
    while len(isolated) < limit:
        page = _node_page(session, skip=skip, limit=page_size)
        if not page:
            break
        skip += len(page)
        in_state_ids = _ids_in_state(state_index, page)
        for node in page:
            if node_matches_filters(node, kinds=kinds, in_state_ids=in_state_ids):
                isolated.append(node)
                if len(isolated) >= limit:
                    break
        if len(page) < page_size:
            break
    return isolated[:limit], []


def _seeded_document(
    session: Any,
    *,
    seed_id: str,
    kinds: frozenset[GraphNodeKind] | None,
    state_index: _StateIndex | None,
    limit: int,
    filters_applied: dict[str, Any],
) -> dict[str, Any]:
    empty = _live_document(
        doc_id=f"live-{seed_id}",
        title=f"Neighborhood of {seed_id}",
        nodes=[],
        links=[],
        filters_applied=filters_applied,
    )
    seed = _fetch_seed(session, seed_id)
    if seed is None:
        return empty
    in_state_ids = _ids_in_state(state_index, [seed])
    if not node_matches_filters(seed, kinds=kinds, in_state_ids=in_state_ids):
        return empty

    page_size = _page_size(limit)
    skip = 0
    neighbourhood: list[dict[str, Any]] = []
    while True:
        page_rels, _page_links = _ego_page(session, seed_id=seed_id, skip=skip, limit=page_size)
        if not page_rels:
            break
        skip += len(page_rels)
        neighbourhood.extend(page_rels)
        neighbour_nodes = [
            seed,
            *[node for node in _neighbour_nodes(neighbourhood) if node["id"] != seed["id"]],
        ]
        in_state_ids = _ids_in_state(state_index, neighbour_nodes)
        nodes, kept_links = collect_bounded_nodes(
            neighbourhood,
            neighbour_nodes,
            kinds=kinds,
            in_state_ids=in_state_ids,
            limit=limit,
        )
        if seed["id"] not in {node["id"] for node in nodes}:
            nodes = [seed, *nodes][:limit]
            kept_ids = {node["id"] for node in nodes}
            kept_links = [
                link
                for link in kept_links
                if link["source"] in kept_ids and link["target"] in kept_ids
            ]
        if len(nodes) >= limit or len(page_rels) < page_size:
            return _live_document(
                doc_id=f"live-{seed_id}",
                title=f"Neighborhood of {seed_id}",
                nodes=nodes[:limit],
                links=kept_links,
                filters_applied=filters_applied,
            )

    neighbour_nodes = [
        seed,
        *[node for node in _neighbour_nodes(neighbourhood) if node["id"] != seed["id"]],
    ]
    in_state_ids = _ids_in_state(state_index, neighbour_nodes)
    nodes, kept_links = collect_bounded_nodes(
        neighbourhood,
        neighbour_nodes if neighbourhood else [seed],
        kinds=kinds,
        in_state_ids=in_state_ids,
        limit=limit,
    )
    if seed["id"] not in {node["id"] for node in nodes}:
        nodes = [seed, *nodes][:limit]
        kept_ids = {node["id"] for node in nodes}
        kept_links = [
            link for link in kept_links if link["source"] in kept_ids and link["target"] in kept_ids
        ]
    return _live_document(
        doc_id=f"live-{seed_id}",
        title=f"Neighborhood of {seed_id}",
        nodes=nodes[:limit],
        links=kept_links,
        filters_applied=filters_applied,
    )


def _neighbour_nodes(relationships: list[dict[str, Any]]) -> list[dict[str, Any]]:
    nodes: dict[str, dict[str, Any]] = {}
    for rel in relationships:
        nodes[str(rel["start"]["id"])] = rel["start"]
        nodes[str(rel["end"]["id"])] = rel["end"]
    return list(nodes.values())


def _has_allowlisted_rel(session: Any) -> bool:
    result = session.run(
        f"""
        /* nl:rel_exists */
        MATCH (a)-[r]->(b)
        WHERE type(r) IN $rel_types
          AND ({_START_LABEL_FILTER})
          AND ({_END_LABEL_FILTER})
        RETURN type(r) AS rel_type
        LIMIT 1
        """,
        rel_types=list(ALLOWED_REL_TYPES),
    )
    return any(True for _record in result)


def _rel_page(session: Any, *, skip: int, limit: int) -> list[dict[str, Any]]:
    result = session.run(
        f"""
        /* nl:rel_page */
        MATCH (a)-[r]->(b)
        WHERE type(r) IN $rel_types
          AND ({_START_LABEL_FILTER})
          AND ({_END_LABEL_FILTER})
        RETURN a, b, type(r) AS rel_type, id(r) AS rid
        ORDER BY type(r), a.id, b.id
        SKIP $skip
        LIMIT $limit
        """,
        rel_types=list(ALLOWED_REL_TYPES),
        skip=skip,
        limit=limit,
    )
    return _relationships_from_records(result)


def _links_among(session: Any, node_ids: list[str]) -> list[dict[str, Any]]:
    if not node_ids:
        return []
    result = session.run(
        f"""
        /* nl:rel_among */
        MATCH (a)-[r]->(b)
        WHERE type(r) IN $rel_types
          AND a.id IN $ids
          AND b.id IN $ids
          AND ({_START_LABEL_FILTER})
          AND ({_END_LABEL_FILTER})
        RETURN a, b, type(r) AS rel_type, id(r) AS rid
        ORDER BY type(r), a.id, b.id
        LIMIT $limit
        """,
        rel_types=list(ALLOWED_REL_TYPES),
        ids=node_ids,
        limit=_LINK_CAP,
    )
    links: list[dict[str, Any]] = []
    seen: set[str] = set()
    for rel in _relationships_from_records(result):
        source = str(rel["start"]["id"])
        target = str(rel["end"]["id"])
        rel_type = str(rel["rel_type"])
        link_id = f"{rel_type}:{source}:{target}:{rel['rid']}"
        if link_id in seen:
            continue
        seen.add(link_id)
        links.append(
            {
                "id": link_id,
                "source": source,
                "target": target,
                "rel_type": rel_type,
            }
        )
    return links


def _node_page(session: Any, *, skip: int, limit: int) -> list[dict[str, Any]]:
    result = session.run(
        f"""
        /* nl:node_page */
        MATCH (n)
        WHERE {_NODE_LABEL_FILTER}
        RETURN n
        ORDER BY n.id
        SKIP $skip
        LIMIT $limit
        """,
        skip=skip,
        limit=limit,
    )
    nodes: list[dict[str, Any]] = []
    for record in result:
        public = public_node_from_bolt(record["n"])
        if public is not None:
            nodes.append(public)
    return nodes


def _fetch_seed(session: Any, seed_id: str) -> dict[str, Any] | None:
    result = session.run(
        f"""
        /* nl:seed */
        MATCH (seed {{id: $id}})
        WHERE {_SEED_LABEL_FILTER}
        RETURN seed
        LIMIT 1
        """,
        id=seed_id,
    )
    for record in result:
        return public_node_from_bolt(record["seed"])
    return None


def _ego_page(
    session: Any,
    *,
    seed_id: str,
    skip: int,
    limit: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    result = session.run(
        f"""
        /* nl:ego */
        MATCH (seed {{id: $id}})
        WHERE {_SEED_LABEL_FILTER}
        MATCH (seed)-[r]-(m)
        WHERE {_NEIGHBOR_LABEL_FILTER}
        RETURN seed, r, m,
               startNode(r) AS start_n, endNode(r) AS end_n,
               type(r) AS rel_type, id(r) AS rid
        ORDER BY type(r), startNode(r).id, endNode(r).id
        SKIP $skip
        LIMIT $limit
        """,
        id=seed_id,
        skip=skip,
        limit=limit,
    )
    relationships: list[dict[str, Any]] = []
    links: list[dict[str, Any]] = []
    for record in result:
        if record["r"] is None or record["m"] is None:
            continue
        start = public_node_from_bolt(record["start_n"])
        end = public_node_from_bolt(record["end_n"])
        rel_type = str(record["rel_type"])
        if start is None or end is None or rel_type not in ALLOWED_REL_TYPE_SET:
            continue
        relationships.append(
            {"start": start, "end": end, "rel_type": rel_type, "rid": record["rid"]}
        )
        links.append(
            {
                "id": f"{rel_type}:{start['id']}:{end['id']}:{record['rid']}",
                "source": start["id"],
                "target": end["id"],
                "rel_type": rel_type,
            }
        )
    return relationships, links


def _relationships_from_records(result: Any) -> list[dict[str, Any]]:
    relationships: list[dict[str, Any]] = []
    for record in result:
        start = public_node_from_bolt(record["a"])
        end = public_node_from_bolt(record["b"])
        if start is None or end is None:
            continue
        relationships.append(
            {
                "start": start,
                "end": end,
                "rel_type": str(record["rel_type"]),
                "rid": record["rid"],
            }
        )
    return relationships


def _postgres_inherited_ids(connection: Connection, state_code: str) -> set[str]:
    ids: set[str] = set()
    try:
        award_rows = connection.execute(
            text(
                """
                SELECT a.id
                FROM awards a
                JOIN tenders t ON t.id = a.tender_id
                WHERE t.state_code = :state
                """
            ),
            {"state": state_code},
        )
        ids.update(str(row[0]) for row in award_rows)
        contract_rows = connection.execute(
            text(
                """
                SELECT c.id
                FROM contracts c
                JOIN awards a ON a.id = c.award_id
                JOIN tenders t ON t.id = a.tender_id
                WHERE t.state_code = :state
                """
            ),
            {"state": state_code},
        )
        ids.update(str(row[0]) for row in contract_rows)
        tender_rows = connection.execute(
            text("SELECT id FROM tenders WHERE state_code = :state"),
            {"state": state_code},
        )
        ids.update(str(row[0]) for row in tender_rows)
    except Exception:
        return set()
    return ids


def _search_archive(
    session: Any,
    *,
    query: str,
    connection: Connection | None,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    hits: dict[str, dict[str, Any]] = {}

    def add_hit(node: dict[str, Any]) -> None:
        hits[str(node["id"])] = {
            "id": str(node["id"]),
            "kind": node["kind"],
            "name": node["name"],
        }

    try:
        cypher_hits = _search_memgraph(session, query)
    except Exception as exc:
        raise SearchStoreUnavailable("memgraph search failed") from exc
    for node in cypher_hits:
        add_hit(node)

    matching_tender_ids = {
        str(node["id"])
        for node in cypher_hits
        if node["kind"] == "tender"
        and (
            archive_text_matches(str(node.get("name") or ""), query)
            or archive_text_matches(str(node.get("ocid") or ""), query)
        )
    }
    tender_ids = _expand_tender_journeys(session, matching_tender_ids, add_hit)

    if connection is not None:
        try:
            postgres_hits = _search_postgres(connection, query)
            for hit in postgres_hits:
                hits[str(hit["id"])] = hit
            postgres_tenders = {str(hit["id"]) for hit in postgres_hits if hit["kind"] == "tender"}
            tender_ids.update(_expand_tender_journeys(session, postgres_tenders, add_hit))
        except Exception as exc:
            if not hits:
                raise SearchStoreUnavailable("postgres search failed") from exc

    return list(hits.values()), tender_ids


def _expand_tender_journeys(
    session: Any,
    tender_ids: set[str],
    add_hit: Any,
) -> dict[str, str]:
    mapping: dict[str, str] = {}
    if not tender_ids:
        return mapping
    award_rows = list(
        session.run(
            """
            /* nl:tender_awards */
            MATCH (t:Tender)-[r:RESULTED_IN]-(a:Award)
            WHERE t.id IN $ids
            RETURN t.id AS tender_id, a AS award
            LIMIT $limit
            """,
            ids=list(tender_ids),
            limit=_HOP_CAP,
        )
    )
    award_ids: list[str] = []
    for record in award_rows:
        award_node = public_node_from_bolt(record["award"])
        if award_node is None:
            continue
        tender_id = str(record["tender_id"])
        award_id = str(award_node["id"])
        mapping[award_id] = tender_id
        award_ids.append(award_id)
        add_hit(award_node)
    if not award_ids:
        return mapping
    contract_rows = list(
        session.run(
            """
            /* nl:award_contracts */
            MATCH (c:Contract)-[r:FROM_AWARD]-(a:Award)
            WHERE a.id IN $ids
            RETURN c.id AS contract_id, a.id AS award_id, c AS contract
            LIMIT $limit
            """,
            ids=award_ids,
            limit=_HOP_CAP,
        )
    )
    for record in contract_rows:
        contract_node = public_node_from_bolt(record.get("contract"))
        award_id = str(record["award_id"])
        linked_tender = mapping.get(award_id)
        if contract_node is None or linked_tender is None:
            continue
        mapping[str(contract_node["id"])] = linked_tender
        add_hit(contract_node)
    return mapping


def _search_memgraph(session: Any, query: str) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    skip = 0
    while True:
        result = session.run(
            f"""
            /* nl:search */
            MATCH (n)
            WHERE ({_NODE_LABEL_FILTER})
              AND (
                toLower(coalesce(n.name, '')) CONTAINS $q
                OR toLower(coalesce(n.canonical_name, '')) CONTAINS $q
                OR toLower(coalesce(n.title, '')) CONTAINS $q
                OR toLower(coalesce(n.ocid, '')) CONTAINS $q
                OR toLower(toString(n.id)) CONTAINS $q
              )
            RETURN n
            ORDER BY n.id
            SKIP $skip
            LIMIT $limit
            """,
            q=query.casefold(),
            skip=skip,
            limit=_SEARCH_HIT_CAP,
        )
        records = list(result)
        for record in records:
            public = public_node_from_bolt(record["n"])
            if public is not None:
                nodes.append(public)
        if len(records) < _SEARCH_HIT_CAP:
            break
        skip += len(records)
    return nodes


def _search_postgres(connection: Connection, query: str) -> list[dict[str, Any]]:
    pattern = like_contains_pattern(query)
    hits: list[dict[str, Any]] = []
    party_rows = connection.execute(
        text(
            """
            SELECT id, canonical_name
            FROM parties
            WHERE merged_into_id IS NULL
              AND canonical_name ILIKE :pattern ESCAPE '\\'
            """
        ),
        {"pattern": pattern},
    )
    for row in party_rows:
        hits.append({"id": str(row[0]), "kind": "party", "name": str(row[1])})
    tender_rows = connection.execute(
        text(
            """
            SELECT id, title, ocid
            FROM tenders
            WHERE title ILIKE :pattern ESCAPE '\\' OR ocid ILIKE :pattern ESCAPE '\\'
            """
        ),
        {"pattern": pattern},
    )
    tender_ids: list[str] = []
    for row in tender_rows:
        tender_ids.append(str(row[0]))
        hits.append({"id": str(row[0]), "kind": "tender", "name": str(row[1] or row[2] or row[0])})
    if tender_ids:
        award_rows = connection.execute(
            text(
                """
                SELECT a.id, t.title
                FROM awards a
                JOIN tenders t ON t.id = a.tender_id
                WHERE t.id::text = ANY(:tender_ids)
                """
            ),
            {"tender_ids": tender_ids},
        )
        for row in award_rows:
            hits.append({"id": str(row[0]), "kind": "award", "name": f"Award · {str(row[0])[:8]}"})
        contract_rows = connection.execute(
            text(
                """
                SELECT c.id
                FROM contracts c
                JOIN awards a ON a.id = c.award_id
                JOIN tenders t ON t.id = a.tender_id
                WHERE t.id::text = ANY(:tender_ids)
                """
            ),
            {"tender_ids": tender_ids},
        )
        for row in contract_rows:
            hits.append(
                {"id": str(row[0]), "kind": "contract", "name": f"Contract · {str(row[0])[:8]}"}
            )
    award_id_rows = connection.execute(
        text("SELECT id FROM awards WHERE id::text ILIKE :pattern ESCAPE '\\'"),
        {"pattern": pattern},
    )
    for row in award_id_rows:
        hits.append({"id": str(row[0]), "kind": "award", "name": f"Award · {str(row[0])[:8]}"})
    contract_id_rows = connection.execute(
        text("SELECT id FROM contracts WHERE id::text ILIKE :pattern ESCAPE '\\'"),
        {"pattern": pattern},
    )
    for row in contract_id_rows:
        hits.append(
            {"id": str(row[0]), "kind": "contract", "name": f"Contract · {str(row[0])[:8]}"}
        )
    return hits
