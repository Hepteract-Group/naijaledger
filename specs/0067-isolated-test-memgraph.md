# Spec 0067 — Isolated test Memgraph and live-graph rebuild guard

- **Epic / Issue**: E6 / #359
- **Status**: Draft
- **Author**: agent
- **Needs human decision?**: no — the four connection decisions were recorded on #359 on 21 Dec 2026
- **Successor to**: the Memgraph connection defaults in `specs/0016-graph-projection.md`

## 1. Problem

Engine tests and a default local graph rebuild can wipe the live finance graph
that the local-run Graph page serves on `bolt://localhost:7687`.

On 21 Dec 2026, QA for PR #356 ran engine tests while the process could reach
that live graph. `test_rebuild_finance_graph_idempotent` wipes the finance
projection and writes fixture nodes (`Graph Agency`, `Graph Supplier`,
`Graph Tender`, and an award). After that run the live graph held those four
fixture nodes. The live graph was later rebuilt from `naijaledger_demo`. This
ticket does not reload that database.

`MemgraphClient.from_url` defaults to `bolt://localhost:7687` when
`MEMGRAPH_URL` and `MEMGRAPH_URI` are unset. The rebuild test currently calls
`memgraph_reachable()` with that default, then opens a client from
`MEMGRAPH_URI`. A default `make test` with live Memgraph up is enough to
replace the live projection.

Derives from `SYSTEM_DESIGN.md` graph projection (rebuildable from Postgres)
and #359.

## 2. Scope & non-scope

- **In scope**
  - Isolated test graph URI `bolt://127.0.0.1:17687`.
  - Engine tests that connect to Memgraph, especially wipe/rebuild tests.
  - Default local `naijaledger-graph-rebuild` / `make graph-rebuild`.
  - Explicit live rebuild when `MEMGRAPH_URI` (or `MEMGRAPH_URL`) is set to
    the live URI.
  - Local-run engine API keeps `bolt://localhost:7687`.
  - CI skip when no isolated graph is configured.
  - Docs: `.env.example`, this spec, a pointer from spec 0016, local compose
    notes for the isolated graph.
- **Out of scope**
  - Reloading `naijaledger_demo`.
  - Changing restored live graph contents.
  - Changing Postgres canonical data.
  - Moving the local-run engine API off port 7687.
  - Adding a Memgraph service to CI.
  - Publishing public claims.

## 3. Design

Three connection roles stay separate:

| Role | URI | Who uses it |
| --- | --- | --- |
| Live local-run graph | `bolt://localhost:7687` | Engine API. Explicit operator rebuild. |
| Isolated test graph | `bolt://127.0.0.1:17687` | Engine tests that need Memgraph. |
| CI | no Memgraph | Rebuild integration test may skip. |

### 3.1 Live URI matching

A URI is the live graph when its Bolt port is `7687`, including
`bolt://localhost:7687`, `bolt://127.0.0.1:7687`, and `bolt://[::1]:7687`.
Tests must not open a session to any of those URIs.

### 3.2 Tests

- Tests resolve Memgraph from `MEMGRAPH_TEST_URI` when set, otherwise
  `bolt://127.0.0.1:17687`.
- Tests ignore `MEMGRAPH_URI` / `MEMGRAPH_URL` when those point at the live
  graph. A copied `.env` with `MEMGRAPH_URI=bolt://localhost:7687` must not
  send tests to port 7687.
- If the resolved test URI is a live URI (port 7687), the test fails. It does
  not connect.
- On a local run (`CI` unset), a missing isolated graph fails the rebuild
  test. It does not skip, and it does not fall back to port 7687.
- In CI, the rebuild test may skip only when no isolated graph is configured
  (no `MEMGRAPH_TEST_URI`, and the default isolated URI is not reachable).
  CI must not turn red solely because CI has no Memgraph.
- If CI has `MEMGRAPH_TEST_URI` set, the test uses that URI and fails when it
  is unreachable. It still must not connect to port 7687.
- `memgraph_reachable()` used by tests must probe the isolated test URI, not
  the client default.
- `test_graph_neighbors_unreachable_ok_false` must not probe the live graph.

### 3.3 Default rebuild vs explicit live rebuild

- `MemgraphClient.from_url()` keeps the API default `bolt://localhost:7687`
  after `MEMGRAPH_URL` / `MEMGRAPH_URI`. The local-run API is unchanged.
- The rebuild CLI does **not** use that default. If neither `MEMGRAPH_URL` nor
  `MEMGRAPH_URI` is set in the process environment, rebuild exits non-zero
  and names the live URI it refused.
- An operator rebuilds the live graph only by setting the URI explicitly:

  ```bash
  MEMGRAPH_URI=bolt://localhost:7687 make graph-rebuild
  ```

- `make demo-load` / `bootstrap` / `local-up` rebuild the live local-run graph
  after source loads. Those Makefile targets export
  `MEMGRAPH_URI=bolt://localhost:7687` so startup still fills the graph the
  API serves. That export is the explicit live rebuild, not a silent default.
- `make graph-rebuild` does not inject a URI. Without an explicit env var it
  refuses.

### 3.4 Isolated graph process

Default `docker compose up` still starts only the live Memgraph on 7687.
An optional compose profile `test` starts a second Memgraph published as
`127.0.0.1:17687`. Tests may also use an already-running isolated container
on that port. This ticket does not start or stop the live graph on 7687.

## 4. Data contracts / schemas

```python
LIVE_MEMGRAPH_URL = "bolt://localhost:7687"
ISOLATED_TEST_MEMGRAPH_URL = "bolt://127.0.0.1:17687"

def is_live_memgraph_url(url: str) -> bool: ...
def resolve_api_memgraph_url(url: str | None = None) -> str: ...
def resolve_test_memgraph_url() -> str: ...
def resolve_rebuild_memgraph_url() -> str: ...  # raises / returns error if unset
```

- `resolve_api_memgraph_url`: explicit arg, else `MEMGRAPH_URL`, else
  `MEMGRAPH_URI`, else `LIVE_MEMGRAPH_URL`. Used by `MemgraphClient.from_url`
  and the API.
- `resolve_test_memgraph_url`: `MEMGRAPH_TEST_URI` if set, else
  `ISOLATED_TEST_MEMGRAPH_URL`. Raises if the result is a live URI.
- `resolve_rebuild_memgraph_url`: `MEMGRAPH_URL` or `MEMGRAPH_URI` only.
  Raises if both are unset. Does not default to the live URI.

Env:

| Variable | Meaning |
| --- | --- |
| `MEMGRAPH_URI` | Live API URI. Also the explicit rebuild target. |
| `MEMGRAPH_URL` | Alias already read by the client. Same rebuild rule. |
| `MEMGRAPH_TEST_URI` | Isolated graph for tests. Default `bolt://127.0.0.1:17687`. |

## 5. Acceptance criteria (testable)

- [ ] Isolated test graph URI is `bolt://127.0.0.1:17687`. Engine tests do not
      use `bolt://localhost:7687`.
- [ ] Unit tests: test URI resolution returns `bolt://127.0.0.1:17687` when
      `MEMGRAPH_TEST_URI` is unset, even if `MEMGRAPH_URI` is
      `bolt://localhost:7687`. Resolution never returns a port-7687 URI for
      tests. A live `MEMGRAPH_TEST_URI` is rejected.
- [ ] Unit tests: default rebuild resolution refuses an unset URI and does not
      return `bolt://localhost:7687`. Explicit `MEMGRAPH_URI=bolt://localhost:7687`
      is accepted for rebuild.
- [ ] If the isolated graph at `bolt://127.0.0.1:17687` is missing on a local
      run, the graph rebuild test fails. It does not fall back to port 7687.
- [ ] Local graph rebuilds cannot target the live graph by default. The default
      rebuild path refuses `bolt://localhost:7687`.
- [ ] An operator may rebuild the live graph only when `MEMGRAPH_URI` is set
      explicitly to `bolt://localhost:7687`.
- [ ] The local-run engine API keeps `bolt://localhost:7687`.
- [ ] CI still has no Memgraph. The rebuild test may skip in CI only when no
      isolated graph is configured. It never connects to port 7687. CI does not
      turn red solely because CI has no Memgraph.
- [ ] A default `make test` / engine pytest run, with live local Memgraph up on
      7687, leaves that live graph unchanged (node count, relationship count,
      and no fixture titles `Graph Agency` / `Graph Tender`).
- [ ] Graph rebuild integration talks only to `bolt://127.0.0.1:17687` when
      that graph is up.
- [ ] Lint, typecheck, and tests pass.
- [ ] `.env.example` documents the live API URI, the isolated test URI, and
      the explicit live rebuild command.

## 6. Risks & mitigations

- **Another test run replaces the live finance graph** — tests never resolve
  to port 7687; live `MEMGRAPH_URI` is ignored by tests.
- **Default rebuild change breaks an intentional live restore** — explicit
  `MEMGRAPH_URI=bolt://localhost:7687` still rebuilds live.
- **Default rebuild change breaks local-run startup** — `demo-load` /
  `bootstrap` / `local-up` export the live URI explicitly.
- **Failing closed in CI would turn today's skip into a red check** — skip in
  CI only when no isolated graph is configured.
- **`localhost` vs `127.0.0.1` on port 7687** — live matching uses port 7687,
  not only the hostname `localhost`.

## 7. Open questions

None. The four questions on #359 are answered:

1. Isolated test graph URI is `bolt://127.0.0.1:17687`. Tests must not use
   `bolt://localhost:7687`.
2. Live rebuild is allowed only when `MEMGRAPH_URI` is set explicitly to
   `bolt://localhost:7687`. The default rebuild path refuses that live URI.
3. The local-run engine API keeps `bolt://localhost:7687`.
4. CI still has no Memgraph. The rebuild test may skip in CI only when no
   isolated graph is configured, and it must never connect to port 7687.
