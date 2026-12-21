# Spec 0068 — Isolated test Memgraph and live-graph rebuild guard

- **Epic / Issue**: E6 / #359
- **Status**: Implemented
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

Bolt also treats an omitted port as `7687`. `bolt://localhost`,
`bolt://127.0.0.1`, and `bolt://[::1]` still open the live graph.

In-process API tests can open the same live graph. `get_memgraph_client`
calls `MemgraphClient.from_url()` with no URL. `test_api_hardening.py`
requests `/v1/graph/subgraph` without overriding that dependency, so pytest
opens `bolt://localhost:7687`. Those calls are read-only, but engine tests
still must not open port 7687.

Derives from `SYSTEM_DESIGN.md` graph projection (rebuildable from Postgres)
and #359.

## 2. Scope & non-scope

- **In scope**
  - Isolated test graph URI `bolt://127.0.0.1:17687`.
  - A separate Memgraph instance and a separate data volume for that graph.
  - Engine tests that connect to Memgraph, especially wipe/rebuild tests.
  - In-process API tests, including `get_memgraph_client`.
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

Resolve the Bolt port before any other check. If the URI omits the port, the
effective port is `7687`. A URI is the live graph when that effective port is
`7687`, including:

- `bolt://localhost:7687`, `bolt://127.0.0.1:7687`, `bolt://[::1]:7687`
- `bolt://localhost`, `bolt://127.0.0.1`, `bolt://[::1]`

Tests must reject a live URI before any session opens. Matching uses the
effective port, not only the hostname `localhost` and not only an explicit
`:7687` suffix.

### 3.2 Tests

- Tests resolve Memgraph from `MEMGRAPH_TEST_URI` when set, otherwise
  `bolt://127.0.0.1:17687`.
- Tests ignore `MEMGRAPH_URI` / `MEMGRAPH_URL` when those point at the live
  graph. A copied `.env` with `MEMGRAPH_URI=bolt://localhost:7687` must not
  send tests to port 7687.
- If the resolved test URI is a live URI (effective port 7687, including an
  omitted port), the test fails. It does not connect.
- On a local run (`CI` unset), a missing isolated graph fails the rebuild
  test. It does not skip, and it does not fall back to port 7687.
- In CI, the rebuild test may skip only when no isolated graph is configured
  (no `MEMGRAPH_TEST_URI`, and the default isolated URI is not reachable).
  CI must not turn red solely because CI has no Memgraph.
- If CI has `MEMGRAPH_TEST_URI` set, the test uses that URI and fails when it
  is unreachable. It still must not connect to port 7687.
- Every Memgraph call in engine tests must pass the resolved test URI.
  That includes `MemgraphClient.from_url(...)` and `memgraph_reachable(...)`.
  Test code must not call those helpers with no URL. The no-arg client
  default stays for the local-run API process only.
- In-process API tests count as engine tests. They must not use the no-arg
  live default. `get_memgraph_client` currently calls
  `MemgraphClient.from_url()` with no URL, and
  `test_api_hardening.py` hits `/v1/graph/subgraph` without overriding that
  dependency. Pytest must override `get_memgraph_client`, or that dependency
  must be pointed at the isolated test URI, so pytest never opens port 7687.
- `test_graph_neighbors_unreachable_ok_false` must not probe the live graph.
- Engine tests must not open port 7687. The check that a default engine test
  run left the live graph unchanged is a local QA / regression step outside
  the engine suite. An automated pytest that snapshots live counts would
  itself open 7687.

### 3.3 Default rebuild vs explicit live rebuild

- `MemgraphClient.from_url()` keeps the API default `bolt://localhost:7687`
  after `MEMGRAPH_URL` / `MEMGRAPH_URI`. The local-run API is unchanged.
- The rebuild CLI does **not** use that default. It resolves the rebuild URI
  first. If neither `MEMGRAPH_URL` nor `MEMGRAPH_URI` is set in the process
  environment, rebuild exits non-zero, names the live URI it refused, and
  does not probe Memgraph.
- When a rebuild URI is set, rebuild probes only that resolved URI. It must
  not call `memgraph_reachable()` or `MemgraphClient.from_url()` with no
  argument, because those still default to the live graph.
- An operator rebuilds the live graph only by setting the URI explicitly:

  ```bash
  MEMGRAPH_URI=bolt://localhost:7687 make graph-rebuild
  ```

- `make demo-load` / `bootstrap` / `local-up` rebuild the live local-run graph
  after source loads. Local startup rebuilds through `naijaledger-demo-load`,
  which calls `graph_rebuild_main([])` in process. Prefer demo-load itself
  setting `MEMGRAPH_URI=bolt://localhost:7687` before rebuild, so both
  `make demo-load` and `uv run naijaledger-demo-load` keep working. That
  explicit URI is the live rebuild, not a silent default.
- Direct `make graph-rebuild` does not inject a URI. Without an explicit env
  var it refuses.

### 3.4 Isolated graph process

Default `docker compose up` still starts only the live Memgraph on 7687.
That live service keeps volume `memgraph_data` and Bolt host port 7687.
Leave host port 7444 as it is today. The live service must not publish
host port 17687.

An optional compose profile `test` starts a second Memgraph instance. That
test instance uses a separate data volume, not `memgraph_data`. It publishes
host `127.0.0.1:17687` and must not bind host ports 7687 or 7444. A test
service that also published 7444 would collide with the live service.

Publishing 17687 on the live container, or sharing `memgraph_data` with the
test graph, would let the rebuild test wipe the live finance graph while
still using port 17687.

Tests may also use an already-running isolated container on host port 17687,
as long as that container is a separate instance with separate storage.
This ticket does not start or stop the live graph on 7687.

## 4. Data contracts / schemas

```python
LIVE_MEMGRAPH_URL = "bolt://localhost:7687"
ISOLATED_TEST_MEMGRAPH_URL = "bolt://127.0.0.1:17687"
LIVE_MEMGRAPH_PORT = 7687

def effective_bolt_port(url: str) -> int: ...  # omitted port -> 7687
def is_live_memgraph_url(url: str) -> bool: ...
def resolve_api_memgraph_url(url: str | None = None) -> str: ...
def resolve_test_memgraph_url() -> str: ...
def resolve_rebuild_memgraph_url() -> str: ...  # raises / returns error if unset
```

- `effective_bolt_port`: the URI port if present, otherwise `7687`.
- `is_live_memgraph_url`: true when `effective_bolt_port(url)` is `7687`.
- `resolve_api_memgraph_url`: explicit arg, else `MEMGRAPH_URL`, else
  `MEMGRAPH_URI`, else `LIVE_MEMGRAPH_URL`. Used by `MemgraphClient.from_url`
  and the API. Engine tests must not call the no-arg form.
- `resolve_test_memgraph_url`: `MEMGRAPH_TEST_URI` if set, else
  `ISOLATED_TEST_MEMGRAPH_URL`. Raises if the result is a live URI, including
  omitted-port loopback URIs.
- `resolve_rebuild_memgraph_url`: `MEMGRAPH_URL` or `MEMGRAPH_URI` only.
  Raises if both are unset. Does not default to the live URI. Rebuild
  resolves this before any probe.

Env:

| Variable | Meaning |
| --- | --- |
| `MEMGRAPH_URI` | Live API URI. Also the explicit rebuild target. |
| `MEMGRAPH_URL` | Alias already read by the client. Same rebuild rule. |
| `MEMGRAPH_TEST_URI` | Isolated graph for tests. Default `bolt://127.0.0.1:17687`. |

Compose:

| Service | Bolt host port | Other host ports | Volume |
| --- | --- | --- | --- |
| Live `memgraph` | `7687` | keep `7444` as today; must not publish `17687` | `memgraph_data` |
| Test Memgraph (`test` profile) | `17687` | must not bind `7687` or `7444` | separate volume, e.g. `memgraph_test_data` |

## 5. Acceptance criteria (testable)

- [ ] Isolated test graph URI is `bolt://127.0.0.1:17687`. Engine tests do not
      use `bolt://localhost:7687`.
- [ ] Unit tests: an omitted Bolt port is treated as 7687. Test URI
      resolution rejects `bolt://localhost`, `bolt://127.0.0.1`, and
      `bolt://[::1]` before any session opens. The same rejection applies to
      those hosts with an explicit `:7687`.
- [ ] Unit tests: test URI resolution returns `bolt://127.0.0.1:17687` when
      `MEMGRAPH_TEST_URI` is unset, even if `MEMGRAPH_URI` is
      `bolt://localhost:7687`. Resolution never returns a live URI for tests.
      A live `MEMGRAPH_TEST_URI` is rejected.
- [ ] Engine tests pass the resolved test URI into every Memgraph call.
      They do not call `MemgraphClient.from_url()` or `memgraph_reachable()`
      with no URL. The no-arg client default remains for the local-run API
      process only.
- [ ] In-process API tests count as engine tests. They must not use the
      no-arg live default. Pytest overrides `get_memgraph_client`, or that
      dependency is pointed at the isolated test URI, so pytest never opens
      port 7687. `test_api_hardening.py` must not hit live 7687 through
      `/v1/graph/subgraph`.
- [ ] Unit tests: default rebuild resolution refuses an unset URI and does not
      return `bolt://localhost:7687`. Explicit `MEMGRAPH_URI=bolt://localhost:7687`
      is accepted for rebuild. An unset rebuild exits without probing
      Memgraph. A set rebuild probes only the resolved URI.
- [ ] If the isolated graph at `bolt://127.0.0.1:17687` is missing on a local
      run, the graph rebuild test fails. It does not fall back to port 7687.
- [ ] Local graph rebuilds cannot target the live graph by default. The default
      rebuild path refuses `bolt://localhost:7687`.
- [ ] An operator may rebuild the live graph only when `MEMGRAPH_URI` is set
      explicitly to `bolt://localhost:7687`.
- [ ] Demo-load itself sets `MEMGRAPH_URI=bolt://localhost:7687` before
      rebuild, so both `make demo-load` and `uv run naijaledger-demo-load`
      keep working. Direct `make graph-rebuild` still refuses when the URI
      is unset.
- [ ] The local-run engine API keeps `bolt://localhost:7687`.
- [ ] The isolated graph is a separate Memgraph instance with a separate data
      volume. The live service keeps Bolt host port 7687, leaves 7444 as it
      is today, and does not publish host port 17687. The test service does
      not bind host ports 7687 or 7444.
- [ ] CI still has no Memgraph. The rebuild test may skip in CI only when no
      isolated graph is configured. It never connects to port 7687. CI does not
      turn red solely because CI has no Memgraph.
- [ ] Engine tests do not open port 7687. Checking that a default
      `make test` / engine pytest run left the live graph unchanged (node
      count, relationship count, and no fixture titles `Graph Agency` /
      `Graph Tender`) is a local QA / regression step outside the engine
      suite.
- [ ] Graph rebuild integration talks only to `bolt://127.0.0.1:17687` when
      that graph is up.
- [ ] Lint, typecheck, and tests pass.
- [ ] `.env.example` documents the live API URI, the isolated test URI, and
      the explicit live rebuild command.

## 6. Risks & mitigations

- **Another test run replaces the live finance graph** — tests never resolve
  to port 7687; omitted Bolt ports count as 7687; live `MEMGRAPH_URI` is
  ignored by tests; every test Memgraph call passes the resolved test URI.
- **In-process API tests still open live 7687** — override
  `get_memgraph_client`, or point that dependency at the isolated test URI.
  Keep the no-arg live default for the local-run API process only.
- **Default rebuild change breaks an intentional live restore** — explicit
  `MEMGRAPH_URI=bolt://localhost:7687` still rebuilds live.
- **Default rebuild change breaks local-run startup** — demo-load itself
  sets `MEMGRAPH_URI=bolt://localhost:7687` before rebuild, so both
  `make demo-load` and `uv run naijaledger-demo-load` keep working. Direct
  `make graph-rebuild` still refuses when unset.
- **Unset rebuild still probes live 7687** — resolve the rebuild URI first;
  if unset, exit without probing.
- **Port 17687 still reaches live storage** — separate Memgraph instance and
  separate volume; live service keeps Bolt host port 7687 and must not
  publish 17687; leave 7444 as it is today; test service must not bind host
  ports 7687 or 7444.
- **Failing closed in CI would turn today's skip into a red check** — skip in
  CI only when no isolated graph is configured.
- **A live-graph-unchanged pytest would open 7687** — keep that check outside
  the engine suite.
- **`localhost` vs `127.0.0.1`, and omitted ports** — live matching uses the
  effective Bolt port 7687, including when the port is omitted.

## 7. Open questions

None. The four questions on #359 are answered:

1. Isolated test graph URI is `bolt://127.0.0.1:17687`. Tests must not use
   `bolt://localhost:7687`.
2. Live rebuild is allowed only when `MEMGRAPH_URI` is set explicitly to
   `bolt://localhost:7687`. The default rebuild path refuses that live URI.
3. The local-run engine API keeps `bolt://localhost:7687`.
4. CI still has no Memgraph. The rebuild test may skip in CI only when no
   isolated graph is configured, and it must never connect to port 7687.
