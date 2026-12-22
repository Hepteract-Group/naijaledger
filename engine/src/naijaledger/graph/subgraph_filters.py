"""Pure subgraph filter, sample, and search-collapse helpers (spec 0061)."""

from __future__ import annotations

from typing import Any, Literal

GraphNodeKind = Literal["party", "tender", "award", "contract"]

ALLOWED_KINDS: tuple[GraphNodeKind, ...] = ("award", "contract", "party", "tender")
ALLOWED_KIND_SET = frozenset(ALLOWED_KINDS)
ALLOWED_REL_TYPES: tuple[str, ...] = (
    "AWARDED_TO",
    "CONTRACTED",
    "FROM_AWARD",
    "ISSUED",
    "RESULTED_IN",
    "SUPPLIED",
)
ALLOWED_REL_TYPE_SET = frozenset(ALLOWED_REL_TYPES)
KIND_MATCH_ORDER: tuple[GraphNodeKind, ...] = ("award", "contract", "party", "tender")

_MAX_Q_LEN = 200
_MAX_STATE_LEN = 64
_MAX_MATCHES = 20


class UnknownGraphKindError(ValueError):
    """Raised when a kind query value is not an allowed graph kind."""


class OverlongGraphQueryError(ValueError):
    """Raised when q or state exceeds the public length cap."""


def _as_kind(value: str) -> GraphNodeKind | None:
    if value == "party":
        return "party"
    if value == "tender":
        return "tender"
    if value == "award":
        return "award"
    if value == "contract":
        return "contract"
    return None


def parse_kind_filters(raw: list[str] | None) -> frozenset[GraphNodeKind] | None:
    if not raw:
        return None
    parsed: list[GraphNodeKind] = []
    for value in raw:
        kind = _as_kind(value.strip())
        if kind is None:
            raise UnknownGraphKindError(value)
        parsed.append(kind)
    return frozenset(parsed) if parsed else None


def trim_query_text(raw: str | None) -> str | None:
    if raw is None:
        return None
    text = raw.strip()
    return text or None


def assert_query_lengths(*, q: str | None, state: str | None) -> None:
    if q is not None and len(q) > _MAX_Q_LEN:
        raise OverlongGraphQueryError("q")
    if state is not None and len(state) > _MAX_STATE_LEN:
        raise OverlongGraphQueryError("state")


def node_matches_kind(node: dict[str, Any], kinds: frozenset[GraphNodeKind] | None) -> bool:
    if kinds is None:
        return True
    return node.get("kind") in kinds


def node_matches_state(node_id: str, in_state_ids: frozenset[str] | None) -> bool:
    if in_state_ids is None:
        return True
    return node_id in in_state_ids


def node_matches_filters(
    node: dict[str, Any],
    *,
    kinds: frozenset[GraphNodeKind] | None,
    in_state_ids: frozenset[str] | None,
) -> bool:
    return node_matches_kind(node, kinds) and node_matches_state(str(node["id"]), in_state_ids)


def relationship_is_candidate(
    start: dict[str, Any],
    end: dict[str, Any],
    *,
    kinds: frozenset[GraphNodeKind] | None,
    in_state_ids: frozenset[str] | None,
) -> bool:
    if kinds is None and in_state_ids is None:
        return True
    return node_matches_filters(
        start, kinds=kinds, in_state_ids=in_state_ids
    ) or node_matches_filters(end, kinds=kinds, in_state_ids=in_state_ids)


def neighbour_may_preserve_link(
    neighbour: dict[str, Any],
    *,
    kinds: frozenset[GraphNodeKind] | None,
    in_state_ids: frozenset[str] | None,
) -> bool:
    """Kind may yield a neighbour of another type; state still has to match."""
    del kinds
    return node_matches_state(str(neighbour["id"]), in_state_ids)


def sort_relationships(
    relationships: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    return sorted(
        relationships,
        key=lambda rel: (str(rel["rel_type"]), str(rel["start"]["id"]), str(rel["end"]["id"])),
    )


def collect_bounded_nodes(
    relationships: list[dict[str, Any]],
    isolated_nodes: list[dict[str, Any]],
    *,
    kinds: frozenset[GraphNodeKind] | None,
    in_state_ids: frozenset[str] | None,
    limit: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Collect matching nodes before applying ``limit``. Never invent edges."""
    ordered = sort_relationships(
        [rel for rel in relationships if str(rel.get("rel_type")) in ALLOWED_REL_TYPE_SET]
    )
    selected: dict[str, dict[str, Any]] = {}

    def add(node: dict[str, Any]) -> None:
        node_id = str(node["id"])
        if node_id in selected or len(selected) >= limit:
            return
        selected[node_id] = node

    candidates = [
        rel
        for rel in ordered
        if relationship_is_candidate(
            rel["start"], rel["end"], kinds=kinds, in_state_ids=in_state_ids
        )
    ]

    if candidates:
        for rel in candidates:
            if len(selected) >= limit:
                break
            for endpoint in (rel["start"], rel["end"]):
                if node_matches_filters(endpoint, kinds=kinds, in_state_ids=in_state_ids):
                    add(endpoint)
        for rel in candidates:
            if len(selected) >= limit:
                break
            start_kept = str(rel["start"]["id"]) in selected
            end_kept = str(rel["end"]["id"]) in selected
            if (
                start_kept
                and not end_kept
                and neighbour_may_preserve_link(rel["end"], kinds=kinds, in_state_ids=in_state_ids)
            ):
                add(rel["end"])
            elif (
                end_kept
                and not start_kept
                and neighbour_may_preserve_link(
                    rel["start"], kinds=kinds, in_state_ids=in_state_ids
                )
            ):
                add(rel["start"])
    else:
        for node in sorted(isolated_nodes, key=lambda item: str(item["id"])):
            if node_matches_filters(node, kinds=kinds, in_state_ids=in_state_ids):
                add(node)

    kept_ids = set(selected)
    links: list[dict[str, Any]] = []
    seen: set[str] = set()
    for rel in ordered:
        source = str(rel["start"]["id"])
        target = str(rel["end"]["id"])
        if source not in kept_ids or target not in kept_ids:
            continue
        rel_type = str(rel["rel_type"])
        if rel_type not in ALLOWED_REL_TYPE_SET:
            continue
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
    return list(selected.values()), links


def collapse_search_hits(
    hits: list[dict[str, Any]],
    tender_id_by_record: dict[str, str],
) -> list[str]:
    """Return remaining journey/record keys after tender-title collapse."""
    remaining: list[str] = []
    seen: set[str] = set()
    for hit in hits:
        kind = str(hit["kind"])
        hit_id = str(hit["id"])
        if kind == "tender":
            key = f"tender:{hit_id}"
        elif kind in {"award", "contract"}:
            tender_id = tender_id_by_record.get(hit_id)
            key = f"tender:{tender_id}" if tender_id else f"{kind}:{hit_id}"
        else:
            key = f"{kind}:{hit_id}"
        if key in seen:
            continue
        seen.add(key)
        remaining.append(key)
    return remaining


def seed_id_from_collapsed_key(key: str) -> str:
    return key.split(":", 1)[1]


def ordered_search_matches(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    kind_rank: dict[str, int] = {kind: index for index, kind in enumerate(KIND_MATCH_ORDER)}
    ordered = sorted(
        hits,
        key=lambda hit: (
            kind_rank.get(str(hit["kind"]), 99),
            str(hit["name"]).casefold(),
            str(hit["id"]),
        ),
    )
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for hit in ordered:
        hit_id = str(hit["id"])
        if hit_id in seen:
            continue
        seen.add(hit_id)
        deduped.append({"id": hit_id, "kind": hit["kind"], "name": hit["name"]})
        if len(deduped) >= _MAX_MATCHES:
            break
    return deduped


def archive_text_matches(haystack: str | None, needle: str) -> bool:
    if not haystack:
        return False
    return needle.casefold() in haystack.casefold()
