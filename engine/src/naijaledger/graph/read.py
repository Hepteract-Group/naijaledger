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
    seed_id_from_collapsed_key,
    trim_query_text,
)

GraphNodeKind = Literal["party", "tender", "award", "contract"]

_DEFAULT_LIMIT = 80
_MAX_LIMIT = 200

_SEED_LABEL_FILTER = (
    "seed:Agency OR seed:Company OR seed:Person OR seed:Tender OR seed:Award OR seed:Contract"
)
_NODE_LABEL_FILTER = "n:Agency OR n:Company OR n:Person OR n:Tender OR n:Award OR n:Contract"
_START_LABEL_FILTER = "a:Agency OR a:Company OR a:Person OR a:Tender OR a:Award OR a:Contract"
_END_LABEL_FILTER = "b:Agency OR b:Company OR b:Person OR b:Tender OR b:Award OR b:Contract"
_NEIGHBOR_LABEL_FILTER = "m:Agency OR m:Company OR m:Person OR m:Tender OR m:Award OR m:Contract"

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
        relationships = _fetch_relationships(session)
        isolated_nodes = _fetch_nodes(session)
        in_state_ids = (
            _in_state_ids(
                relationships,
                isolated_nodes,
                state_code=normalised_state,
                connection=connection,
            )
            if normalised_state
            else None
        )

        if seed_id:
            return _seeded_document(
                session,
                seed_id=seed_id,
                kinds=kinds,
                in_state_ids=in_state_ids,
                limit=capped,
                filters_applied=filters_applied,
            )

        if trimmed_q:
            try:
                hits, tender_ids = _search_archive(
                    session,
                    query=trimmed_q,
                    nodes=isolated_nodes,
                    relationships=relationships,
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
                in_state_ids=in_state_ids,
                limit=capped,
                filters_applied=filters_applied,
            )

        nodes, links = collect_bounded_nodes(
            relationships,
            isolated_nodes,
            kinds=kinds,
            in_state_ids=in_state_ids,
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


def _filters_applied(
    *,
    kinds: frozenset[GraphNodeKind] | None,
    state: str | None,
    q: str | None,
    seed_id: str | None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "kind": sorted(kinds) if kinds else None,
        "state": state,
        "q": q,
        "seed_id": seed_id,
    }
    return payload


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


def _seeded_document(
    session: Any,
    *,
    seed_id: str,
    kinds: frozenset[GraphNodeKind] | None,
    in_state_ids: frozenset[str] | None,
    limit: int,
    filters_applied: dict[str, Any],
) -> dict[str, Any]:
    seed, neighbourhood, links = _ego_records(session, seed_id=seed_id)
    empty = _live_document(
        doc_id=f"live-{seed_id}",
        title=f"Neighborhood of {seed_id}",
        nodes=[],
        links=[],
        filters_applied=filters_applied,
    )
    if seed is None:
        return empty
    if not node_matches_filters(seed, kinds=kinds, in_state_ids=in_state_ids):
        return empty
    nodes, kept_links = collect_bounded_nodes(
        neighbourhood,
        [seed, *[node for node in _neighbour_nodes(neighbourhood) if node["id"] != seed["id"]]],
        kinds=kinds,
        in_state_ids=in_state_ids,
        limit=limit,
    )
    if seed["id"] not in {node["id"] for node in nodes}:
        nodes = [seed, *nodes][:limit]
        kept_ids = {node["id"] for node in nodes}
        kept_links = [
            link
            for link in links
            if link["source"] in kept_ids
            and link["target"] in kept_ids
            and link["rel_type"] in ALLOWED_REL_TYPE_SET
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


def _fetch_relationships(session: Any) -> list[dict[str, Any]]:
    result = session.run(
        f"""
        MATCH (a)-[r]->(b)
        WHERE type(r) IN $rel_types
          AND ({_START_LABEL_FILTER})
          AND ({_END_LABEL_FILTER})
        RETURN a, b, type(r) AS rel_type, id(r) AS rid
        ORDER BY type(r), a.id, b.id
        """,
        rel_types=list(ALLOWED_REL_TYPES),
    )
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


def _fetch_nodes(session: Any) -> list[dict[str, Any]]:
    result = session.run(
        f"MATCH (n) WHERE {_NODE_LABEL_FILTER} RETURN n ORDER BY n.id",
    )
    nodes: list[dict[str, Any]] = []
    for record in result:
        public = public_node_from_bolt(record["n"])
        if public is not None:
            nodes.append(public)
    return nodes


def _ego_records(
    session: Any,
    *,
    seed_id: str,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], list[dict[str, Any]]]:
    result = session.run(
        f"""
        MATCH (seed {{id: $id}})
        WHERE {_SEED_LABEL_FILTER}
        OPTIONAL MATCH (seed)-[r]-(m)
        WHERE m IS NULL OR ({_NEIGHBOR_LABEL_FILTER})
        RETURN seed, r, m,
               startNode(r) AS start_n, endNode(r) AS end_n,
               type(r) AS rel_type, id(r) AS rid
        """,
        id=seed_id,
    )
    seed: dict[str, Any] | None = None
    relationships: list[dict[str, Any]] = []
    links: list[dict[str, Any]] = []
    for record in result:
        public_seed = public_node_from_bolt(record["seed"])
        if public_seed is not None:
            seed = public_seed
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
    return seed, relationships, links


def _in_state_ids(
    relationships: list[dict[str, Any]],
    nodes: list[dict[str, Any]],
    *,
    state_code: str,
    connection: Connection | None,
) -> frozenset[str]:
    in_state: set[str] = set()
    for node in nodes:
        if node["kind"] == "tender" and str(node.get("state_code") or "").upper() == state_code:
            in_state.add(str(node["id"]))
    tender_ids = set(in_state)
    award_ids: set[str] = set()
    for rel in relationships:
        if rel["rel_type"] == "RESULTED_IN" and str(rel["start"]["id"]) in tender_ids:
            award_ids.add(str(rel["end"]["id"]))
        if rel["rel_type"] == "RESULTED_IN" and str(rel["end"]["id"]) in tender_ids:
            award_ids.add(str(rel["start"]["id"]))
    in_state.update(award_ids)
    for rel in relationships:
        if rel["rel_type"] != "FROM_AWARD":
            continue
        start_id = str(rel["start"]["id"])
        end_id = str(rel["end"]["id"])
        if start_id in award_ids:
            in_state.add(end_id)
        if end_id in award_ids:
            in_state.add(start_id)
    if connection is not None:
        in_state.update(_postgres_inherited_ids(connection, state_code))
    for rel in relationships:
        start = rel["start"]
        end = rel["end"]
        if start["kind"] == "party" and str(end["id"]) in in_state:
            in_state.add(str(start["id"]))
        if end["kind"] == "party" and str(start["id"]) in in_state:
            in_state.add(str(end["id"]))
    return frozenset(in_state)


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
    nodes: list[dict[str, Any]],
    relationships: list[dict[str, Any]],
    connection: Connection | None,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    tender_ids = _tender_ids_by_record(relationships)
    hits: dict[str, dict[str, Any]] = {}

    def add_hit(node: dict[str, Any]) -> None:
        hits[str(node["id"])] = {
            "id": str(node["id"]),
            "kind": node["kind"],
            "name": node["name"],
        }

    node_by_id = {str(node["id"]): node for node in nodes}
    try:
        cypher_hits = _search_memgraph(session, query)
    except Exception as exc:
        raise SearchStoreUnavailable("memgraph search failed") from exc
    for node in cypher_hits:
        add_hit(node)
        node_by_id[str(node["id"])] = node
    for node in node_by_id.values():
        if _node_matches_query(node, query):
            add_hit(node)

    matching_tenders = [
        node
        for node in node_by_id.values()
        if node["kind"] == "tender"
        and (
            archive_text_matches(str(node.get("name") or ""), query)
            or archive_text_matches(str(node.get("ocid") or ""), query)
        )
    ]
    matching_tender_ids = {str(node["id"]) for node in matching_tenders}
    for rel in relationships:
        start = rel["start"]
        end = rel["end"]
        if rel["rel_type"] == "RESULTED_IN":
            tender = start if start["kind"] == "tender" else end
            award = end if end["kind"] == "award" else start
            if str(tender["id"]) in matching_tender_ids and award["kind"] == "award":
                add_hit(award)
        if rel["rel_type"] == "FROM_AWARD":
            award = start if start["kind"] == "award" else end
            contract = end if end["kind"] == "contract" else start
            award_tender = tender_ids.get(str(award["id"]))
            if award_tender in matching_tender_ids and contract["kind"] == "contract":
                add_hit(contract)

    if connection is not None:
        try:
            for hit in _search_postgres(connection, query):
                hits[str(hit["id"])] = hit
        except Exception as exc:
            if not hits:
                raise SearchStoreUnavailable("postgres search failed") from exc

    return list(hits.values()), tender_ids


def _node_matches_query(node: dict[str, Any], query: str) -> bool:
    fields = (
        str(node.get("name") or ""),
        str(node.get("ocid") or ""),
        str(node.get("id") or ""),
    )
    return any(archive_text_matches(field, query) for field in fields)


def _search_memgraph(session: Any, query: str) -> list[dict[str, Any]]:
    result = session.run(
        f"""
        MATCH (n)
        WHERE {_NODE_LABEL_FILTER}
          AND (
            toLower(coalesce(n.name, '')) CONTAINS $q
            OR toLower(coalesce(n.canonical_name, '')) CONTAINS $q
            OR toLower(coalesce(n.title, '')) CONTAINS $q
            OR toLower(coalesce(n.ocid, '')) CONTAINS $q
            OR toLower(toString(n.id)) CONTAINS $q
          )
        RETURN n
        """,
        q=query.casefold(),
    )
    nodes: list[dict[str, Any]] = []
    for record in result:
        public = public_node_from_bolt(record["n"])
        if public is not None:
            nodes.append(public)
    return nodes


def _search_postgres(connection: Connection, query: str) -> list[dict[str, Any]]:
    pattern = f"%{query}%"
    hits: list[dict[str, Any]] = []
    party_rows = connection.execute(
        text(
            """
            SELECT id, canonical_name
            FROM parties
            WHERE merged_into_id IS NULL
              AND canonical_name ILIKE :pattern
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
            WHERE title ILIKE :pattern OR ocid ILIKE :pattern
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
        text("SELECT id FROM awards WHERE id::text ILIKE :pattern"),
        {"pattern": pattern},
    )
    for row in award_id_rows:
        hits.append({"id": str(row[0]), "kind": "award", "name": f"Award · {str(row[0])[:8]}"})
    contract_id_rows = connection.execute(
        text("SELECT id FROM contracts WHERE id::text ILIKE :pattern"),
        {"pattern": pattern},
    )
    for row in contract_id_rows:
        hits.append(
            {"id": str(row[0]), "kind": "contract", "name": f"Contract · {str(row[0])[:8]}"}
        )
    return hits


def _tender_ids_by_record(relationships: list[dict[str, Any]]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    award_to_tender: dict[str, str] = {}
    for rel in relationships:
        if rel["rel_type"] != "RESULTED_IN":
            continue
        start = rel["start"]
        end = rel["end"]
        if start["kind"] == "tender" and end["kind"] == "award":
            award_to_tender[str(end["id"])] = str(start["id"])
            mapping[str(end["id"])] = str(start["id"])
        elif end["kind"] == "tender" and start["kind"] == "award":
            award_to_tender[str(start["id"])] = str(end["id"])
            mapping[str(start["id"])] = str(end["id"])
    for rel in relationships:
        if rel["rel_type"] != "FROM_AWARD":
            continue
        start = rel["start"]
        end = rel["end"]
        award_id = str(start["id"] if start["kind"] == "award" else end["id"])
        contract_id = str(start["id"] if start["kind"] == "contract" else end["id"])
        tender_id = award_to_tender.get(award_id)
        if tender_id:
            mapping[contract_id] = tender_id
    return mapping
