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


def _page(rows: list[Any], params: dict[str, Any]) -> list[Any]:
    skip = int(params.get("skip") or 0)
    limit = params.get("limit")
    sliced = rows[skip:]
    if limit is None:
        return sliced
    return sliced[: int(limit)]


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
        self.queries: list[tuple[str, dict[str, Any]]] = []

    def __enter__(self) -> FakeGraphSession:
        return self

    def __exit__(self, *_args: object) -> bool:
        return False

    def run(self, query: str, **params: Any) -> list[dict[str, Any]]:
        text = " ".join(str(query).split())
        self.queries.append((text, dict(params)))
        if "nl:rel_exists" in text:
            return self._rel_exists()
        if "nl:rel_page" in text:
            return self._rel_page(params)
        if "nl:rel_among" in text:
            return self._rel_among(params)
        if "nl:seed" in text:
            return self._seed(str(params.get("id", "")))
        if "nl:ego" in text:
            return self._ego(str(params.get("id", "")), params)
        if "nl:search" in text:
            return self._search(params)
        if "nl:node_page" in text:
            return self._node_page(params)
        if "nl:award_tenders" in text:
            return self._award_tenders(params)
        if "nl:contract_awards" in text:
            return self._contract_awards(params)
        if "nl:award_contracts" in text:
            return self._award_contracts(params)
        if "nl:tender_awards" in text:
            return self._tender_awards(params)
        if "nl:neighbours" in text:
            return self._neighbours(params)
        return []

    def _ordered_rels(self) -> list[dict[str, Any]]:
        return sorted(
            self._relationships,
            key=lambda rel: (
                str(rel["rel_type"]),
                str(rel["start"]["id"]),
                str(rel["end"]["id"]),
            ),
        )

    def _rel_row(self, rel: dict[str, Any]) -> dict[str, Any]:
        return {
            "a": rel["start"],
            "b": rel["end"],
            "rel_type": rel["rel_type"],
            "rid": rel["rid"],
        }

    def _rel_exists(self) -> list[dict[str, Any]]:
        for rel in self._relationships:
            return [{"rel_type": rel["rel_type"]}]
        return []

    def _rel_page(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        return [self._rel_row(rel) for rel in _page(self._ordered_rels(), params)]

    def _rel_among(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        ids = {str(item) for item in params.get("ids") or []}
        rows = [
            rel
            for rel in self._ordered_rels()
            if str(rel["start"]["id"]) in ids and str(rel["end"]["id"]) in ids
        ]
        return [self._rel_row(rel) for rel in _page(rows, params)]

    def _seed(self, seed_id: str) -> list[dict[str, Any]]:
        seed = self._nodes.get(seed_id)
        if seed is None:
            return []
        return [{"seed": seed}]

    def _ego(self, seed_id: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        seed = self._nodes.get(seed_id)
        if seed is None:
            return []
        rows: list[dict[str, Any]] = []
        for rel in self._ordered_rels():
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
        return _page(rows, params)

    def _search(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        if self._search_error is not None:
            raise self._search_error
        needle = str(params.get("q", "")).casefold()
        hits = []
        for node in sorted(self._nodes.values(), key=lambda item: str(item["id"])):
            haystacks = [
                str(node.get("name") or ""),
                str(node.get("canonical_name") or ""),
                str(node.get("title") or ""),
                str(node.get("ocid") or ""),
                str(node.get("id") or ""),
            ]
            if any(needle in value.casefold() for value in haystacks if value):
                hits.append({"n": node})
        return _page(hits, params)

    def _node_page(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        nodes = sorted(self._nodes.values(), key=lambda item: str(item["id"]))
        return [{"n": node} for node in _page(nodes, params)]

    def _award_tenders(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        ids = {str(item) for item in params.get("ids") or []}
        rows: list[dict[str, Any]] = []
        for rel in self._relationships:
            if rel["rel_type"] != "RESULTED_IN":
                continue
            start = rel["start"]
            end = rel["end"]
            award = end if "Award" in end.labels else start
            tender_node = start if "Tender" in start.labels else end
            if str(award["id"]) in ids and "Award" in award.labels:
                rows.append(
                    {
                        "award_id": str(award["id"]),
                        "tender_id": str(tender_node["id"]),
                        "state_code": tender_node.get("state_code"),
                        "tender": tender_node,
                    }
                )
        return _page(rows, params)

    def _contract_awards(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        ids = {str(item) for item in params.get("ids") or []}
        rows: list[dict[str, Any]] = []
        for rel in self._relationships:
            if rel["rel_type"] != "FROM_AWARD":
                continue
            start = rel["start"]
            end = rel["end"]
            contract_node = start if "Contract" in start.labels else end
            award_node = end if "Award" in end.labels else start
            if str(contract_node["id"]) in ids and "Contract" in contract_node.labels:
                rows.append(
                    {
                        "contract_id": str(contract_node["id"]),
                        "award_id": str(award_node["id"]),
                        "award": award_node,
                        "contract": contract_node,
                    }
                )
        return _page(rows, params)

    def _award_contracts(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        ids = {str(item) for item in params.get("ids") or []}
        rows: list[dict[str, Any]] = []
        for rel in self._relationships:
            if rel["rel_type"] != "FROM_AWARD":
                continue
            start = rel["start"]
            end = rel["end"]
            contract_node = start if "Contract" in start.labels else end
            award_node = end if "Award" in end.labels else start
            if str(award_node["id"]) in ids and "Award" in award_node.labels:
                rows.append(
                    {
                        "contract_id": str(contract_node["id"]),
                        "award_id": str(award_node["id"]),
                        "award": award_node,
                        "contract": contract_node,
                    }
                )
        return _page(rows, params)

    def _tender_awards(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        ids = {str(item) for item in params.get("ids") or []}
        rows: list[dict[str, Any]] = []
        for rel in self._relationships:
            if rel["rel_type"] != "RESULTED_IN":
                continue
            start = rel["start"]
            end = rel["end"]
            tender_node = start if "Tender" in start.labels else end
            award_node = end if "Award" in end.labels else start
            if str(tender_node["id"]) in ids:
                rows.append(
                    {
                        "tender_id": str(tender_node["id"]),
                        "award": award_node,
                    }
                )
        return _page(rows, params)

    def _neighbours(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        ids = {str(item) for item in params.get("ids") or []}
        rows: list[dict[str, Any]] = []
        for rel in self._ordered_rels():
            start = rel["start"]
            end = rel["end"]
            if str(start["id"]) in ids:
                rows.append({"id": str(start["id"]), "n": end})
            if str(end["id"]) in ids:
                rows.append({"id": str(end["id"]), "n": start})
        return _page(rows, params)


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
