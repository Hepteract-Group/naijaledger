# Spec 0036 — Live Memgraph graph read API

- **Epic / Issue**: E10.4 follow-up / #141
- **Status**: Implemented
- **Author**: agent
- **Needs human decision?**: no — no user Cypher.
- **Follow-up**: spec 0061 supersedes the geo/search-seed deferral. Tender
  nodes already carry `state_code` (spec 0016, #262). Graph State must query
  the archive; it must not only seed search text.
- **Money**: graph node `value_amount` is integer kobo, same as other public
  money fields (`ValueAmountKobo`).

## 1. Problem

`/graph` is fixture-only (spec 0029). Without a public read API over the E6.4
Memgraph projection, the page cannot leave demo mode.

## 2. Scope & non-scope

- **In scope**
  - `GET /v1/graph/subgraph` — read-only bounded subgraph shaped as
    `GraphDocument` (web canvas contract).
  - Optional `seed_id` (ego 1-hop) and `limit` (hard-capped).
  - Later `kind`, `state`, and `q` params: spec 0061.
  - Soft degrade when Memgraph is unreachable (`available: false`).
  - Web: prefer live API; demo fixture fallback when unavailable / fetch error.
  - Allowlisted labels only; no client-supplied Cypher.
  - Additive tender/award finance props on public nodes when present (#262).
- **Out of scope**
  - Year filtering in Memgraph (year may still appear on node props).
  - Geo filtering and Graph State as a real archive query: superseded by
    spec 0061. The old “facet seeds search text” behaviour is the #167 bug.
  - Write routes, full-graph dump, Sigma.js scale-up.
  - Separate `/neighbors` HTTP (UI uses subgraph links).
  - Browser → Bolt.

## 3. Design

```text
Memgraph finance projection (spec 0016)
  → GET /v1/graph/subgraph(?seed_id=&limit=&kind=&state=&q=)  # kind/state/q: spec 0061
  → GraphPage → toForceGraphData (unchanged)
```

Unavailable: HTTP 200 with `available: false`, empty nodes/links — web falls
back to demo (same honesty pattern as map offline).

Empty-but-reachable projection: `available: true`, empty nodes — web shows
live empty state (not demo fiction).

## 4. Data contracts

```ts
type PublicGraphNode = {
  id: string;
  labels: string[];
  name: string;   // name | title | status | kind+short id
  kind: "party" | "tender" | "award" | "contract";
  // Additive finance props when present on the Memgraph node (#262):
  ocid?: string | null;
  value_amount?: number | null;  // kobo
  currency?: string | null;
  awarded_at?: string | null;    // ISO date
  state_code?: string | null;
  state_name?: string | null;    // resolved when code is known (e.g. Ekiti)
  lga?: string | null;
  fiscal_year?: number | null;
};

type PublicGraphLink = {
  id: string;
  source: string;
  target: string;
  rel_type: string;  // directed as stored (e.g. FROM_AWARD: Contract→Award)
};

type PublicGraphDocument = {
  id: string;
  title: string;
  demo: false;
  available: boolean;
  nodes: PublicGraphNode[];
  links: PublicGraphLink[];
};
```

Query: `seed_id?: string`, `limit?: int` (default 80, max 200).
Spec 0061 adds `kind`, `state`, and `q`. Those params constrain the archive
query before `limit`.

## 5. Acceptance criteria

- [x] `GET /v1/graph/subgraph` returns `PublicGraphDocument` without needing Postgres.
- [x] Fake/unreachable client → `available: false`, empty nodes/links, HTTP 200.
- [x] Seeded fake driver with nodes+edges → correct kinds, names, directed links.
- [x] Rejects / ignores client Cypher (no such param).
- [x] GraphPage prefers live when `available` and non-empty; demo on error/`available: false`.
- [x] Live empty projection shows non-demo empty banner (not illustrative fixture).
- Spec 0061 restates that any live empty Graph result, filtered or not, stays live and empty. Current GraphPage still swaps the labelled sample when `available: true` and `nodes` is empty; the #167 implementation must close that gap. Demo fallback stays only for unreachable Memgraph or fetch error until spec 0060.
- [x] Engine + web lint/typecheck/tests pass.

## 6. Risks

- Large projections truncated by `limit` — documented; seed_id for focus.
- Award nodes lack display names in projection — synthesized labels.
- `FROM_AWARD` direction differs from demo fixture — canvas treats links as undirected for UX.

## 7. Open questions

None blocking. Spec 0061 is the contract for `kind`, `state`, `q`, a connected default sample, and Graph State as an archive query (#167).
