# Spec 0061 — Connections reads and filters

- **Epic / Issue**: #336 epic: Analytics journeys / #167 bug: Graph filters do not query the archive
- **Status**: In review
- **Author**: agent (refresh for #167; original pack author: product-manager agent)
- **Needs human decision?**: no — founder accepted Connections as a view inside Analytics, procurement-only links until ownership data exists, and the Kind dropdown rule on 2026-12-18
- **Extends**: `specs/0036-live-graph-api.md`
- **Supersedes**: spec 0036 geo/search-seed deferral. Graph State must query the archive.

## 1. Problem

Spec 0036 shipped `GET /v1/graph/subgraph?seed_id=&limit=` and left geo-aware seeds as a follow-up. The live Graph page still loads `{limit:80}` with no seed, kind, or state.

On 2026-12-18 that call returned 80 People & orgs and 0 links. Memgraph held stored procurement relationships (`ISSUED`, `RESULTED_IN`, `AWARDED_TO`, `FROM_AWARD`, `CONTRACTED`, `SUPPLIED`). The sample query takes the first N labelled nodes. That slice is parties with no edges between them.

Kind chips only dim nodes already on the canvas. The State dropdown writes `?state=` and copies the state name into search. The page then says “State filter seeds search”. Search only looks at the loaded nodes. Asking the same API for a stored tender as `seed_id` does return `ISSUED` / `RESULTED_IN` links. Graph never asks that way.

This spec is the contract for fixing #167. Spec 0060 still owns the later Analytics Connections layout, Graph/Map nav collapse, and `/graph` redirect.

Derives from `SYSTEM_DESIGN.md` graph viz and spec 0036.

## 2. Scope & non-scope

- In scope:
  - `GET /v1/graph/subgraph` accepts `kind`, `state`, `q`, `seed_id`, and `limit`.
  - `kind` and `state` constrain the archive query before `limit`.
  - Default sample prefers a connected procurement slice when relationships exist.
  - Kind and state filters change the returned nodes, including records outside the unfiltered default sample.
  - Archive search on subgraph `q`. Canvas-only search is not enough.
  - Graph page (`/graph`) sends those params, refetches when they change, and stops treating State as search text.
  - Draw stored procurement links only. No invented edges.
  - Honest empty and unavailable states on a live read.
  - Same query contract for the later Connections lens in spec 0060.
- Out of scope:
  - Implementing API or UI in this spec PR.
  - A dedicated `GET /v1/graph/search` route for #167.
  - Left-to-right Connections layout, missing-layer slots, Analytics View dropdown, Graph/Map nav collapse, and `/graph` redirect (spec 0060).
  - Allocation-journey CTA and award prioritisation for a seeded tender (#231).
  - Click-to-reseed of the canvas.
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

The public graph read stays HTTP 200 with `available: false` when Memgraph is unreachable (spec 0036). Adding `state` must not make the unfiltered default sample depend on Postgres.

### 3.1 Parameter precedence

Apply in this order:

1. `seed_id` — 1-hop neighbourhood of that id. Apply `kind` and `state` to the seed and the neighbourhood (see §3.3 and §3.4).
2. Else `q` — archive search (see §3.5). Then apply `kind` and `state` to the chosen seed neighbourhood.
3. Else connected sample (see §3.2), with `kind` and `state` applied while collecting, before `limit`.

Unknown `seed_id`: `available: true`, empty nodes and links. Do not fall back to the default sample.

`limit` stays default 80, hard cap 200.

Over-length `q` (more than 200 characters) or `state` (more than 64 characters) → HTTP 422. Unknown `kind` → HTTP 422.

### 3.2 Connected sample and filter-before-limit

With no `seed_id` and no `q`, do not `MATCH (n) … LIMIT`. Start from stored relationships whose type is in the allowlist and whose endpoints have allowlisted labels.

When `kind` or `state` is set, a relationship is a candidate when at least one endpoint satisfies those filters. Keep those candidates **before** filling `limit`. Do not collect an unfiltered `limit` slice and then drop nodes. Collect matching nodes first. Keep collecting until `limit` matching nodes are chosen, or until the filtered candidate set is exhausted.

Matching nodes that satisfy `kind` and `state` have priority. A neighbour of another kind, kept only to preserve a stored link, counts toward `limit`. Add such a neighbour only while the node count is still below `limit`. Emit a link only when both endpoints are in the returned node set. Never return more than `limit` nodes.

Unfiltered order is stable for a given projection: relationship type, then start id, then end id. Filtered collection uses the same order among candidates that already match the filters. Tests may assert the rule; they must not depend on Memgraph’s unordered node scan.

If the projection is reachable, has finance nodes, and has no allowlisted relationships, return a bounded node sample that still honours `kind` and `state`, with empty links. Do not invent edges.

A later test must use a fixture with more connected nodes than `limit`, where at least one matching in-state record and one matching in-kind record are absent from the unfiltered default sample. Those records must still appear when `state` or `kind` is applied.

### 3.3 Kind

Values: `party` (People & orgs), `tender` (Contracts), `award` (Awards), `contract` (Signed deals). Repeatable. Empty or omitted means every allowed kind.

Unknown kind → HTTP 422.

A kind filter keeps nodes of the requested kinds. Include a neighbour of another kind only when that neighbour shares a stored allowlisted link with a kept node, and only if that neighbour still fits under `limit` (§3.2). The result must not be the unfiltered party sample with other kinds dimmed.

If `seed_id` is set and the seed’s kind is not in the requested `kind` list, return `available: true`, empty nodes and links. Do not keep an out-of-kind seed.

Graph today uses multi-select chips. Those chips must change the request. When the Connections lens ships, Kind is a dropdown: All kinds first, then A–Z Awards, Contracts, People & orgs, Signed deals. All kinds omits `kind`.

### 3.4 State

`state` is a two-letter code or a known state name. Normalise with `normalize_state_code`. If the value is present and longer than 64 characters → HTTP 422. If it is present, within length, and cannot be normalised, return `available: true`, empty nodes and links. Do not guess a state.

A node is in-state when:

- it is a Tender whose stored `state_code` matches; or
- it is an Award or Contract that reaches a matching Tender through stored `RESULTED_IN` / `FROM_AWARD` hops; or
- it is a party with at least one 1-hop allowlisted neighbour that is in-state.

Awards and contracts are not projected with `state_code` (spec 0016). Inherit through the tender. A contract with no stored `FROM_AWARD` hop cannot inherit state and is out of a state filter. Do not copy a party’s other-state work into an Ekiti filter.

Tenders with null `state_code` are out of a state filter. Postgres may be used to resolve inherited state when Memgraph hops are incomplete. Postgres is read-only. If Postgres is unavailable, Memgraph hops still apply; do not invent a state.

If `seed_id` is set and the seed is not in-state, return `available: true`, empty nodes and links. Do not keep an out-of-state seed.

`kind` and `state` combine: a node must satisfy every filter that is set.

### 3.5 Archive search (`q`)

Trim `q`. Empty after trim means omitted. Longer than 200 characters → HTTP 422.

Graph search for #167 uses one path only: `GET /v1/graph/subgraph?q=`. Do not add `GET /v1/graph/search` for this issue.

Search public archive fields the projection or Postgres already stores:

- party `name` / `canonical_name`
- tender `title` and `ocid`
- award or contract: related tender title, or the record id

Case-insensitive contains.

**Tender-title journey collapse.** Awards and contracts have no titles of their own. A tender title or `ocid` match also hits that tender’s stored awards (`RESULTED_IN`) and signed deals (`FROM_AWARD` from those awards). Those hits belong to one journey. Collapse them to one seed: the tender id.

After collapse:

- One remaining journey or record, and no `seed_id`: expand that seed, then apply `kind` and `state`. A unique tender title whose tender already has stored `ISSUED` / `RESULTED_IN` links must return those links. Do not show a picker for that case.
- Several remaining journeys or unrelated records (two tenders, or a party plus a tender), and no `seed_id`: return `matches` and empty `nodes`/`links`. Do not silently pick one hit. The Graph page lists the hits. Choosing a hit sends `seed_id`. `kind` and `state` apply after that seed is chosen.
- Zero matches: `available: true`, empty nodes and links, empty `matches`.

`matches` lists the pre-collapse hits for a multi-hit response, up to 20, ordered by kind, then name, then id. Kind order is the API kind value A–Z: `award`, `contract`, `party`, `tender`.

`GET /v1/tenders` has no `q`. `GET /v1/awards` has no title search. There is no public `GET /v1/contracts` list. Subgraph `q` must cover tenders, awards, parties, and signed deals. Client-side list stitching is not enough.

If the store used for `q` is unavailable while Memgraph is reachable, fail closed without looking like Memgraph is down: HTTP 200, `available: true`, empty `nodes`, `links`, and `matches`, and `search_unavailable: true`. Do not return the unfiltered sample as if search succeeded. Graph must show an honest search-unavailable state. It must not treat this result as Memgraph down, and it must not swap in the labelled demo fixture.

If Memgraph itself is unreachable, keep spec 0036: `available: false`. That is the only Graph demo-fallback case, besides a fetch error.

If both `seed_id` and `q` are sent, `seed_id` wins for expansion. `q` may still be echoed in `filters_applied`. The seed keep rules in §3.3 and §3.4 still apply.

### 3.6 Links and honesty

Emit only stored allowlisted `rel_type` values: `ISSUED`, `RESULTED_IN`, `AWARDED_TO`, `FROM_AWARD`, `CONTRACTED`, `SUPPLIED`. Drop any other type. Never emit ownership types.

Any live Graph result with `available: true` and empty `nodes`, filtered or not, stays live and empty. Do not swap in the labelled demo fixture. That includes a search-store failure (`search_unavailable: true`).

Graph page, Memgraph unavailable (`available: false`) or fetch error: keep the spec 0036 demo fallback until spec 0060 replaces Graph. Search-store failure is not that case. The later Connections lens must not substitute that demo.

### 3.7 Graph selection and search hits

A canvas click selects the node in the current document. It does not send `seed_id` and does not refetch.

A search-hit choice, or another explicit “start from this record” control, sends `seed_id` and redraws the returned neighbourhood.

### 3.8 Tests and live graph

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

No `cypher` query param. No `GET /v1/graph/search` for #167.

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
  search_unavailable?: boolean;  # true only when q was sent and the search store failed while Memgraph is reachable
  filters_applied?: {
    kind?: string[];
    state?: string | null;    // normalised code when accepted
    q?: string | null;
    seed_id?: string | null;
  };
};
```

`matches` is omitted or empty when `q` is omitted, and when a unique collapsed journey auto-seeds. `search_unavailable` is omitted or false unless `q` was sent and the search store failed while Memgraph is reachable. `filters_applied` is additive.

OpenAPI for `/v1/graph/subgraph` lists the new params.

Graph page request mapping:

| Control | Query |
| --- | --- |
| First load, no URL state | `limit=80` (connected sample) |
| Kind chips | repeat `kind` for each enabled kind; all four enabled may omit `kind` |
| State facet | refetch with `state=<code>`; do not copy the state name into search |
| Search submit | `q=<text>` on `/v1/graph/subgraph` |
| Search hit | `seed_id=<id>` |
| Canvas click | select only; no new subgraph request |

URL `state` remains shareable. Changing State or Kind refetches. Remove the “State filter seeds search” note.

## 5. Acceptance criteria (testable)

Implementation PR, not this spec PR:

- [ ] Default `GET /v1/graph/subgraph` with no seed returns at least one stored allowlisted link when the projection contains such relationships.
- [ ] Default sample is not the first N parties with 0 links when relationships exist.
- [ ] `kind` and `state` constrain collection before `limit`. A fixture larger than `limit` has at least one in-state record and one in-kind record absent from the unfiltered default sample; `state=EK` still returns the Ekiti record, and `kind=tender` still returns the tender.
- [ ] `kind=tender` returns tender nodes, plus neighbours only as needed to keep stored links. It is not a dimmed party sample.
- [ ] `state=EK` returns nodes tied to stored Ekiti `state_code` (direct or inherited).
- [ ] Graph State refetch sends `state=` and does not copy the state name into search.
- [ ] Unknown `state` returns `available: true` and empty nodes/links. `state` longer than 64 characters returns HTTP 422.
- [ ] `q` equal to a stored tender title, on a tender that already has stored `ISSUED` / `RESULTED_IN` links, seeds that tender and returns those links. It does not treat the tender plus its award and contract as a multi-hit picker.
- [ ] `q` longer than 200 characters returns HTTP 422.
- [ ] Several remaining `q` journeys return `matches` and do not silently expand one hit. Those hits appear on Graph. Choosing one sends `seed_id` and redraws stored links.
- [ ] Graph Kind chips (or the later Kind dropdown) change the subgraph request, not only canvas opacity.
- [ ] Graph search queries the archive through `/v1/graph/subgraph?q=`, not only nodes already drawn.
- [ ] Canvas click selects the node and does not send `seed_id`.
- [ ] Out-of-filter `seed_id` returns `available: true` and empty nodes/links.
- [ ] Neighbour nodes kept to preserve links count toward `limit`. The response never exceeds `limit` nodes.
- [ ] Response links use stored allowlisted `rel_type` values only. No ownership edges.
- [ ] `limit` stays capped at 200. No client Cypher param.
- [ ] Unreachable Memgraph still returns `available: false`, empty nodes/links, HTTP 200.
- [ ] Unavailable archive search store, with Memgraph reachable, returns `available: true`, empty nodes/links/matches, and `search_unavailable: true`. It does not fall back to the unfiltered sample.
- [ ] Graph shows an honest search-unavailable state for that result and does not swap in the demo fixture.
- [ ] Any live empty Graph result, filtered or not, stays live and empty. Demo fallback remains only for unreachable Memgraph (`available: false`) or fetch error.
- [ ] Engine tests do not open live Memgraph port 7687.
- [ ] This spec PR adds no API or UI implementation.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Filters reshape only the first sample | Apply `kind` and `state` before `limit`; fixture larger than `limit` |
| Readers think missing links mean no relationship | Default sample starts from stored links; empty stays empty |
| State filter on parties or awards with no geo props | Inherit through stored tender hops |
| Tender-title search blocked by award and contract hits | Collapse one tender journey to the tender seed |
| Hairball | Keep the 200 cap; start from search or a seed |
| Postgres and Memgraph disagree | Memgraph is the link source; Postgres is a read-only seed helper; empty is honest |
| Tests wipe the live graph | Spec 0068 isolated graph / fake driver only |
| Graph demo hides a true empty live result | Any live empty Graph result stays live and empty |
| Search-store failure looks like Memgraph down | `available: true` plus `search_unavailable`; no demo swap |

## 7. Open questions

None blocking. Connections stay procurement-only until ownership data exists. Year and LGA graph filters can follow later. Spec 0060 still owns the Connections layout and Graph redirect.
