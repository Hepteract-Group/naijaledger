# Spec 0061 — Connections reads and filters

- **Epic / Issue**: #336 epic: Analytics journeys / #167 bug: Graph filters do not query the archive
- **Status**: In review
- **Author**: agent (refresh for #167; original pack author: product-manager agent)
- **Needs human decision?**: no — founder accepted Connections as a view inside Analytics, procurement-only links until ownership data exists, and the Kind dropdown rule on 2026-12-18
- **Extends**: `specs/0036-live-graph-api.md`

## 1. Problem

Spec 0036 shipped `GET /v1/graph/subgraph?seed_id=&limit=` and left geo-aware seeds as a follow-up. The live Graph page still loads `{limit:80}` with no seed, kind, or state.

On 2026-12-18 that call returned 80 People & orgs and 0 links. Memgraph held stored procurement relationships (`ISSUED`, `RESULTED_IN`, `AWARDED_TO`, `FROM_AWARD`, `CONTRACTED`, `SUPPLIED`). The sample query takes the first N labelled nodes. That slice is parties with no edges between them.

Kind chips only dim nodes already on the canvas. The State dropdown writes `?state=` and copies the state name into search. The page then says “State filter seeds search”. Search only looks at the loaded nodes. Asking the same API for a stored tender as `seed_id` does return `ISSUED` / `RESULTED_IN` links. Graph never asks that way.

This spec is the contract for fixing #167. Spec 0060 still owns the later Analytics Connections layout, Graph/Map nav collapse, and `/graph` redirect.

Derives from `SYSTEM_DESIGN.md` graph viz and spec 0036.

## 2. Scope & non-scope

- In scope:
  - `GET /v1/graph/subgraph` accepts `kind`, `state`, `q`, `seed_id`, and `limit`.
  - Default sample prefers a connected procurement slice when relationships exist.
  - Kind and state filters change the query and the returned nodes.
  - Archive search for a starting record. Canvas-only search is not enough.
  - Graph page (`/graph`) sends those params, refetches when they change, and stops treating State as search text.
  - Draw stored procurement links only. No invented edges.
  - Honest empty and unavailable states on a filtered live read.
  - Same query contract for the later Connections lens in spec 0060.
- Out of scope:
  - Implementing API or UI in this spec PR.
  - Left-to-right Connections layout, missing-layer slots, Analytics View dropdown, Graph/Map nav collapse, and `/graph` redirect (spec 0060).
  - Allocation-journey CTA and award prioritisation for a seeded tender (#231).
  - Year or LGA graph filters.
  - Ownership, directors, shared address, or any `party_relationships` edges.
  - Client-supplied Cypher. Browser → Bolt.
  - Projecting payments or budget lines into the graph.
  - Rebuilding or wiping the live Memgraph projection.

## 3. Design

```text
Graph page / later Connections lens
  → GET /v1/graph/subgraph?kind=&state=&q=&seed_id=&limit=
  → engine allowlisted Cypher on Memgraph (read-only)
  → optional Postgres read only to resolve q or inherited state
  → PublicGraphDocument with stored nodes and links
```

The public graph read stays HTTP 200 with `available: false` when Memgraph is unreachable (spec 0036). Adding `state` or `q` must not make the route depend on Postgres for the unfiltered default sample.

### 3.1 Parameter precedence

Apply in this order:

1. `seed_id` — 1-hop neighbourhood of that id, then apply `kind` and `state` to the neighbourhood. Always keep the seed node if it exists and matches the allowlisted labels.
2. Else `q` — archive search (see §3.5).
3. Else default connected sample (see §3.2), then apply `kind` and `state`.

Unknown `seed_id`: `available: true`, empty nodes and links. Do not fall back to the default sample.

`limit` stays default 80, hard cap 200.

### 3.2 Default connected sample

With no `seed_id` and no `q`, do not `MATCH (n) … LIMIT`. Start from stored relationships whose type is in the allowlist and whose endpoints have allowlisted labels. Collect unique endpoint nodes until `limit` nodes, then emit the stored links among those nodes.

Order is stable for a given projection: relationship type, then start id, then end id. Tests may assert the rule; they must not depend on Memgraph’s unordered node scan.

If the projection is reachable, has finance nodes, and has no allowlisted relationships, return a bounded node sample and empty links. Do not invent edges.

### 3.3 Kind

Values: `party` (People & orgs), `tender` (Contracts), `award` (Awards), `contract` (Signed deals). Repeatable. Empty or omitted means every allowed kind.

Unknown kind → HTTP 422.

A kind filter keeps nodes of the requested kinds. Include a neighbour of another kind only when that neighbour shares a stored allowlisted link with a kept node. The result must not be the unfiltered party sample with other kinds dimmed.

Graph today uses multi-select chips. Those chips must change the request. When the Connections lens ships, Kind is a dropdown: All kinds first, then A–Z Awards, Contracts, People & orgs, Signed deals. All kinds omits `kind`.

### 3.4 State

`state` is a two-letter code or a known state name. Normalise with `normalize_state_code`. If the value is present and cannot be normalised, return `available: true`, empty nodes and links. Do not guess a state.

A node is in-state when:

- it is a Tender whose stored `state_code` matches; or
- it is an Award or Contract that reaches a matching Tender through stored `RESULTED_IN` / `FROM_AWARD` hops; or
- it is a party with at least one 1-hop allowlisted neighbour that is in-state.

Awards and contracts are not projected with `state_code` (spec 0016). Inherit through the tender. Do not copy a party’s other-state work into an Ekiti filter.

Tenders with null `state_code` are out of a state filter. Postgres may be used to resolve inherited state when Memgraph hops are incomplete. Postgres is read-only. If Postgres is unavailable, Memgraph hops still apply; do not invent a state.

### 3.5 Archive search (`q`)

Trim `q`. Empty after trim means omitted. Max length 200.

Search public archive fields the projection or Postgres already stores:

- party `name` / `canonical_name`
- tender `title` and `ocid`
- award or contract: related tender title, or the record id

Case-insensitive contains. Return up to 20 `matches` (`id`, `kind`, `name`), ordered by kind then name then id.

- One match and no `seed_id`: expand that match as the seed, then apply `kind` and `state`.
- Several matches and no `seed_id`: return `matches` and empty `nodes`/`links`. Do not silently pick one hit. The Graph page lists the hits; choosing a hit sets `seed_id`. `kind` and `state` apply after that seed is chosen.
- Zero matches: `available: true`, empty nodes and links, empty `matches`.

`GET /v1/tenders` has no `q`. `GET /v1/awards` has no title search. There is no public `GET /v1/contracts` list. The subgraph `q` (or a dedicated `GET /v1/graph/search`) must cover tenders, awards, parties, and signed deals. Client-side list stitching is not enough.

If both `seed_id` and `q` are sent, `seed_id` wins for expansion. `q` may still be echoed in `filters_applied`.

### 3.6 Links and honesty

Emit only stored allowlisted `rel_type` values: `ISSUED`, `RESULTED_IN`, `AWARDED_TO`, `FROM_AWARD`, `CONTRACTED`, `SUPPLIED`. Drop any other type. Never emit ownership types.

Graph page, filtered live empty result: show an honest empty live state. Do not swap in the labelled demo fixture.

Graph page, Memgraph unavailable: keep the spec 0036 demo fallback until spec 0060 replaces Graph. The later Connections lens must not substitute that demo.

### 3.7 Tests and live graph

Engine tests that talk to Memgraph use the isolated graph in spec 0068 (`bolt://127.0.0.1:17687`) or a fake driver. They must not open `bolt://localhost:7687`. Do not rebuild the live projection to prove this spec.

## 4. Data contracts / schemas

```text
GET /v1/graph/subgraph
  seed_id?: string          # max 128, unchanged
  limit?: int               # default 80, max 200
  kind?: party|tender|award|contract   # repeatable
  state?: string            # code or known name; max 64
  q?: string                # archive search; max 200
```

No `cypher` query param.

```ts
type PublicGraphMatch = {
  id: string;
  kind: "party" | "tender" | "award" | "contract";
  name: string;
};

type PublicGraphDocument = {
  id: string;
  title: string;
  demo: false;
  available: boolean;
  nodes: PublicGraphNode[];   // spec 0036
  links: PublicGraphLink[];   // spec 0036; rel_type allowlisted
  matches?: PublicGraphMatch[];
  filters_applied?: {
    kind?: string[];
    state?: string | null;    // normalised code when accepted
    q?: string | null;
    seed_id?: string | null;
  };
};
```

`matches` is omitted or empty when `q` is omitted. `filters_applied` is additive.

OpenAPI for `/v1/graph/subgraph` lists the new params.

Graph page request mapping:

| Control | Query |
| --- | --- |
| First load, no URL state | `limit=80` (connected sample) |
| Kind chips | repeat `kind` for each enabled kind; all four enabled may omit `kind` |
| State facet | `state=<code>`; do not copy the state name into search |
| Search submit | `q=<text>` |
| Search hit or selected node as start | `seed_id=<id>` |

URL `state` remains shareable. Changing State or Kind refetches. Remove the “State filter seeds search” note.

## 5. Acceptance criteria (testable)

Implementation PR, not this spec PR:

- [ ] Default `GET /v1/graph/subgraph` with no seed returns at least one stored allowlisted link when the projection contains such relationships.
- [ ] Default sample is not the first N parties with 0 links when relationships exist.
- [ ] `kind=tender` returns tender nodes, plus neighbours only as needed to keep stored links. It is not a dimmed party sample.
- [ ] `state=EK` returns nodes tied to stored Ekiti `state_code` (direct or inherited). Graph State does not only seed search text.
- [ ] Unknown `state` returns `available: true` and empty nodes/links.
- [ ] `q` matching a stored tender title can seed a neighbourhood that includes stored `ISSUED` / `RESULTED_IN` links when those exist.
- [ ] Several `q` hits return `matches` and do not silently expand one hit.
- [ ] Graph Kind chips (or the later Kind dropdown) change the subgraph request, not only canvas opacity.
- [ ] Graph search queries the archive, not only nodes already drawn.
- [ ] Response links use stored allowlisted `rel_type` values only. No ownership edges.
- [ ] `limit` stays capped at 200. No client Cypher param.
- [ ] Unreachable Memgraph still returns `available: false`, empty nodes/links, HTTP 200.
- [ ] Filtered live empty Graph result does not swap in the demo fixture.
- [ ] Engine tests do not open live Memgraph port 7687.
- [ ] This spec PR adds no API or UI implementation.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Readers think missing links mean no relationship | Default sample starts from stored links; empty stays empty |
| State filter on parties or awards with no geo props | Inherit through stored tender hops |
| Hairball | Keep the 200 cap; start from search or a seed |
| Postgres and Memgraph disagree | Memgraph is the link source; Postgres is a read-only seed helper; empty is honest |
| Tests wipe the live graph | Spec 0068 isolated graph / fake driver only |
| Graph demo hides a true empty filter | Filtered empty live state stays live and empty |

## 7. Open questions

None blocking. Connections stay procurement-only until ownership data exists. Year and LGA graph filters can follow later. Spec 0060 still owns the Connections layout and Graph redirect.
