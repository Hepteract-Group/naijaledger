# Spec 0061 — Connections reads and filters

- **Epic / Issue**: #336 epic: Analytics journeys / #337 spec pack / #167 bug: Graph filters do not query the archive
- **Status**: Draft
- **Author**: product-manager agent
- **Needs human decision?**: no — founder accepted Connections as a view inside Analytics, and procurement-only links until ownership data exists

## 1. Problem

Spec 0036 shipped `GET /v1/graph/subgraph?seed_id=&limit=`. The live Graph page loads `{limit:80}` with no seed, kind, or state. On 2026-12-18 that call returned 80 People & orgs and 0 links. Memgraph held stored procurement relationships (`ISSUED`, `AWARDED_TO`, `RESULTED_IN`, `SUPPLIED`, `CONTRACTED`, `FROM_AWARD`). Kind chips only dimmed nodes already drawn. The State dropdown only copied the state name into search. Search only looked at loaded nodes.

This spec extends 0036. It is the contract for fixing #167 and for the Connections lens in spec 0060.

## 2. Scope & non-scope

- In scope:
  - Subgraph reads that accept `kind`, `state`, `q`, and `seed_id`.
  - A default sample that prefers a connected procurement slice when one exists.
  - Archive search for a starting record, not only nodes already on the canvas.
  - Kind and state filters that change the query.
  - Draw stored procurement links only, with the relationship name on the line.
  - Honest missing layers: signed deal, payment, ownership.
- Out of scope:
  - Ownership, directors, shared address, or any `party_relationships` edges (table had 0 rows).
  - Client-supplied Cypher.
  - Browser → Bolt.
  - Projecting payments or budget lines into the graph (later, if asked).
  - Implementing the fix in the spec PR.

## 3. Design

```text
Connections lens
  → search queries the archive (Postgres names/titles → ids)
  → GET /v1/graph/subgraph?kind=&state=&q=&seed_id=&limit=
  → Postgres may seed Memgraph neighbourhoods when state or text is set
  → canvas draws returned nodes and stored links
```

Default with no seed: return a bounded connected slice (nodes that have at least one allowed relationship), not the first N parties with no edges. If the projection is reachable and has no relationships, return nodes with empty links and say so.

Kind filter values: `party` (People & orgs), `tender` (Contracts), `award` (Awards), `contract` (Signed deals). Multi-select allowed. Empty / All means every allowed kind.

State filter: keep nodes whose stored `state_code` matches, or parties attached to a matching tender/award/contract in the 1-hop neighbourhood. Do not only seed search text.

Search `q`: query the archive. A hit becomes `seed_id`. Local-only search of the current canvas is not enough.

Unavailable Memgraph: keep spec 0036 `available: false`, empty nodes/links, HTTP 200. The Connections lens shows that unavailable or empty live state. It must not fall back to the labelled demo fixture used by the old Graph page.

Missing layers stay visible as blanks: no signed deal, no payment link (`payments.contract_id` was 0), no ownership.

## 4. Data contracts / schemas

Extend spec 0036 query:

```text
GET /v1/graph/subgraph
  seed_id?: string
  limit?: int          # default 80, max 200 (unchanged cap)
  kind?: party|tender|award|contract   # repeatable
  state?: string       # two-letter code
  q?: string           # archive search; max length 200
```

Response remains `PublicGraphDocument`. Additive fields allowed:

```ts
type PublicGraphDocument = {
  id: string;
  title: string;
  demo: false;
  available: boolean;
  nodes: PublicGraphNode[];
  links: PublicGraphLink[];
  filters_applied?: {
    kind?: string[];
    state?: string | null;
    q?: string | null;
    seed_id?: string | null;
  };
};
```

Allowed `rel_type` values remain the stored procurement set. The API must not emit invented ownership types.

Archive search may use existing public list reads (`GET /v1/tenders`, parties, awards) plus id seed into subgraph. A dedicated search route is allowed if list reads cannot find signed deals (`GET /v1/contracts` list was absent; detail by id exists).

## 5. Acceptance criteria (testable)

- [ ] Default subgraph with no seed returns at least one stored link when the projection contains relationships.
- [ ] `kind=tender` returns tender nodes (and their allowed neighbours as needed to keep links), not a dimmed party sample.
- [ ] `state=EK` returns nodes tied to Ekiti stored `state_code`, and does not only change search text.
- [ ] `q` matching a stored contract title can seed a neighbourhood that includes stored `ISSUED` / `RESULTED_IN` links when those exist.
- [ ] Kind chips / filters change the request, not only canvas opacity.
- [ ] Response links use stored `rel_type` values only. No ownership edges.
- [ ] Limit stays capped at 200. No client Cypher param.
- [ ] Unreachable Memgraph still returns `available: false`, empty nodes/links, HTTP 200.
- [ ] Connections UI shows the live unavailable or empty state. No demo/sample/fixture graph is substituted.
- [ ] Spec PR adds no implementation.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Readers think missing links mean no relationship | Show stored links; blank missing layers |
| State filter on parties with no geo | Include parties via attached procurement records |
| Hairball | Keep the 200 cap; start from search |
| Postgres and Memgraph disagree | Postgres seeds; Memgraph expands; empty is honest |

## 7. Open questions

None blocking. Connections stay procurement-only until ownership data exists.
