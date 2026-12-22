# NaijaLedger

**An open civic-accountability data platform for Nigeria.**

NaijaLedger makes public information *undeniable, durable, and legible*. It ingests public data,
preserves it, connects the dots, surfaces anomalies with evidence, and tells the story visually —
with every published claim traceable to a source document.

Two product surfaces share one engine:

1. **Public-finance transparency** — budgets, procurement/contracting, and payments: captured,
   normalized (OCDS), entity-resolved, graphed, and checked for red flags.
2. **Election-results verification** — polling-unit result sheets captured at source, cross-checked
   against official portals, and preserved in a tamper-evident record.

## Principles

- **Preservation-first.** Government transparency sources rot; we archive them the moment we can
  reach them (write-once + content hash).
- **Provenance everywhere.** Every datum links to its source document, page, and fetch record.
- **Human-in-the-loop for publication.** AI proposes; a human verifies before anything is published
  as fact. We do not publish unverified accusations.
- **Open & nonpartisan.** Open code and methodology; lawful data acquisition; not affiliated with
  any party or candidate. Openness is our security model.

## Status

Early. The **design is the source of truth** and lives in
[`docs/architecture/`](docs/architecture/SYSTEM_DESIGN.md). The system is built incrementally by AI
agents following the loop and spec-driven workflow in [`AGENTS.md`](AGENTS.md).

## Repository layout

```
/engine   Python 3.11+ (uv, FastAPI, Alembic, ruff, mypy)
/web      TypeScript + React (Vite, pnpm, eslint, prettier)
/specs    Spec-driven development contracts
/docs     Architecture and design
```

## Local development

Prerequisites: [uv](https://docs.astral.sh/uv/), [pnpm](https://pnpm.io/), Make.

```bash
make install          # uv sync + pnpm install
make local-up         # docker-up + bootstrap (migrate/seed/archive + all-sources startup load)
# Equivalent pieces: make docker-up && make bootstrap
# Escape hatch: SKIP_DEMO_LOAD=1 make bootstrap
make demo-load        # re-run registry load (alias: bootstrap-demo)
make demo-load-list   # readiness table, no fetch
make dev-engine       # API on http://localhost:8000/health
make dev-web          # UI on http://localhost:5173 (or next free port)
make lint typecheck test
make qa-smoke         # read-only smoke against a running local stack
```

### Startup data (Explore / Map / Graph non-empty)

**Local startup triggers the load.** `make bootstrap` (and `make local-up`) runs `demo-load` after migrate/seed/archive. Escape hatch: `SKIP_DEMO_LOAD=1 make bootstrap`.

`make demo-load` runs the **startup registry** (`demo_load_registry.py` / `naijaledger-demo-load`): every ready HTML portal leaf, then OCP + GovSpend CLIs when installed, then graph-rebuild. Product default is **uncapped**. Optional smoke overrides only: `MAX_ROWS` / `MAX_RELEASES` / `MAX_PAGES`. Shared HTTP pacing/backoff/concurrency lives in `loader_pacing.py` + `LOADER_*` (see #290 / resume stack). Loads **resume by default** (GovSpend page checkpoint; OCP skips already-archived pubs); pass `--refresh` to re-walk. Target ≤30 min wall-clock via `LOADER_CONCURRENCY` + RateGate. Pacing ≠ capping rows.

**Not national coverage.** Lagos (#192) and Jigawa (#193) still need loaders. New sources opt in via the registry / `PORTAL_SOURCES`, not a Makefile state list.

```bash
make local-up                         # founder / local-run one-command data plane + load
make demo-load                        # re-run registry load (idempotent)
make demo-load-list                   # readiness table, no fetch
make portal-load-ekiti
make portal-load-anambra              # Anambra awarded-contracts HTML (identity=legacy; #189/#246)
make portal-load-osun                 # Osun awarded-contracts HTML (identity=ocp; converges with OCP archive)
make ocp-load                         # OCP state pubs (incl. founder-unlocked Oyo/Plateau; skips already-loaded)
make govspend-load                    # full GovSpend pagination (accredited; resumes by default)
# Default graph-rebuild refuses bolt://localhost:7687. Live rebuild is explicit:
# MEMGRAPH_URI=bolt://localhost:7687 make graph-rebuild
# Engine tests use the isolated graph bolt://127.0.0.1:17687, never port 7687.
# docker compose --profile test up -d memgraph-test
# Smoke-test caps only when needed:
# MAX_ROWS=20 make portal-load-ekiti
# MAX_RELEASES=20 make ocp-load
# MAX_PAGES=2 make govspend-load
# Force re-walk (still deduped upserts):
# cd engine && uv run naijaledger-govspend-load --refresh
# cd engine && uv run naijaledger-ocp-load --refresh
```

Bare `make docker-up` / `dev-web` / `dev-engine` do not fetch by themselves — the load runs on `bootstrap` / `local-up` (or `demo-load`). The target refuses non-local `DATABASE_URL` hosts unless you set `DEMO_LOAD_ALLOW_REMOTE=1`.

Anambra live load (`make portal-load-anambra`) tries the DataTables API
(`POST /api/api-request.php`, `AwardContract.fetchAwardedContracts`), then falls back to
reshaping public `award_publication.php` into the awarded_contracts table shape for the
existing mapper — never invents amounts. Endpoint discovery:
`docs/learnings/2026-12-11-anambra-datatables-ajax-fetch.md`. Fixture tests cover mapper +
reshape without network.

Acceptance curls (with engine up):

```bash
curl -s 'http://localhost:8000/v1/tenders?limit=1'          # count/items > 0
curl -s 'http://localhost:8000/v1/map/states'               # ≥1 state with tender_count > 0 (expect EK+AN+OS)
curl -s 'http://localhost:8000/v1/graph/subgraph?limit=10'  # available=true, nodes non-empty
# Place column / state mix:
# curl -s 'http://localhost:8000/v1/tenders?limit=200' | jq '[.items[].state_code] | group_by(.) | map({state:.[0], n:length})'
```

Re-running `local-up` / `bootstrap` / `demo-load` / per-source portal-load / `graph-rebuild` is safe (upsert + wipe/rebuild). Do not seed trap-host paths.

Copy `.env.example` to `.env` for local overrides. OpenAPI → TS types: `make generate-api` (engine must be running).

Public `/v1` rate limit defaults to **300 requests/minute** per client (enough for SPA primary-nav + React StrictMode). Older `.env` files that still set `API_RATE_LIMIT_PER_MINUTE=60` will 429 on normal browsing — bump to `300` or set `API_RATE_LIMIT_ENABLED=false` for local debugging.

- [System design](docs/architecture/SYSTEM_DESIGN.md)
- [Data model](docs/architecture/data-model.md)
- [Roadmap (epics → issues)](docs/architecture/ROADMAP.md)
- [Specs](specs/)

## Tech (planned)

Python engine (ingestion, extraction, entity resolution, agents) · PostgreSQL (canonical) · MinIO
(WORM archive) · Memgraph (graph) · FastAPI · TypeScript + React/Vite web · MapLibre + deck.gl.

## License

See [LICENSE](LICENSE).

---

> NaijaLedger is a transparency and accountability project. It operates lawfully and nonpartisanly, and
> is not a tool for evasion, anonymity, or targeting individuals.
