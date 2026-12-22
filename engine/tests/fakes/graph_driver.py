"""In-memory Bolt stand-in for subgraph read tests."""

from __future__ import annotations

from typing import Any


class FakeNode:
    def __init__(self, labels: list[str], props: dict[str, Any]) -> None:
        self.labels = labels
        self._props = props

    def __iter__(self):
        return iter(self._props.items())

    def keys(self):
        return self._props.keys()

    def __getitem__(self, key: str) -> Any:
        return self._props[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self._props.get(key, default)


class FakeGraphSession:
    def __init__(
        self,
        nodes: list[FakeNode],
        relationships: list[dict[str, Any]],
        *,
        search_error: Exception | None = None,
    ) -> None:
        self._nodes = {str(node["id"]): node for node in nodes}
        self._relationships = relationships
        self._search_error = search_error

    def __enter__(self) -> FakeGraphSession:
        return self

    def __exit__(self, *_args: object) -> bool:
        return False

    def run(self, query: str, **params: Any) -> list[dict[str, Any]]:
        text = " ".join(str(query).split())
        if "MATCH (a)-[r]->(b)" in text:
            return [
                {
                    "a": rel["start"],
                    "b": rel["end"],
                    "rel_type": rel["rel_type"],
                    "rid": rel["rid"],
                }
                for rel in self._relationships
            ]
        if "MATCH (seed" in text:
            return self._ego(str(params.get("id", "")))
        if "CONTAINS" in text:
            if self._search_error is not None:
                raise self._search_error
            needle = str(params.get("q", "")).casefold()
            hits = []
            for node in self._nodes.values():
                haystacks = [
                    str(node.get("name") or ""),
                    str(node.get("canonical_name") or ""),
                    str(node.get("title") or ""),
                    str(node.get("ocid") or ""),
                    str(node.get("id") or ""),
                ]
                if any(needle in value.casefold() for value in haystacks if value):
                    hits.append({"n": node})
            return hits
        if "MATCH (n)" in text:
            return [{"n": node} for node in self._nodes.values()]
        return []

    def _ego(self, seed_id: str) -> list[dict[str, Any]]:
        seed = self._nodes.get(seed_id)
        if seed is None:
            return []
        rows: list[dict[str, Any]] = []
        for rel in self._relationships:
            start = rel["start"]
            end = rel["end"]
            if str(start["id"]) != seed_id and str(end["id"]) != seed_id:
                continue
            neighbour = end if str(start["id"]) == seed_id else start
            rows.append(
                {
                    "seed": seed,
                    "r": object(),
                    "m": neighbour,
                    "start_n": start,
                    "end_n": end,
                    "rel_type": rel["rel_type"],
                    "rid": rel["rid"],
                }
            )
        if not rows:
            rows.append(
                {
                    "seed": seed,
                    "r": None,
                    "m": None,
                    "start_n": None,
                    "end_n": None,
                    "rel_type": None,
                    "rid": None,
                }
            )
        return rows


class FakeGraphDriver:
    def __init__(
        self,
        nodes: list[FakeNode],
        relationships: list[dict[str, Any]],
        *,
        search_error: Exception | None = None,
    ) -> None:
        self._session = FakeGraphSession(nodes, relationships, search_error=search_error)

    def session(self) -> FakeGraphSession:
        return self._session


def party(node_id: str, name: str) -> FakeNode:
    return FakeNode(["Agency", "FinanceParty"], {"id": node_id, "name": name})


def tender(
    node_id: str,
    title: str,
    *,
    state_code: str | None = None,
    ocid: str | None = None,
) -> FakeNode:
    props: dict[str, Any] = {"id": node_id, "title": title}
    if state_code is not None:
        props["state_code"] = state_code
    if ocid is not None:
        props["ocid"] = ocid
    return FakeNode(["Tender"], props)


def award(node_id: str) -> FakeNode:
    return FakeNode(["Award"], {"id": node_id})


def contract(node_id: str, status: str = "signed") -> FakeNode:
    return FakeNode(["Contract"], {"id": node_id, "status": status})


def rel(start: FakeNode, end: FakeNode, rel_type: str, rid: int) -> dict[str, Any]:
    return {"start": start, "end": end, "rel_type": rel_type, "rid": rid}
