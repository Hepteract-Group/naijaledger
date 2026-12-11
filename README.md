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
make docker-up        # Postgres, MinIO, Memgraph (see docker-compose.yml)
make bootstrap        # migrate + seed sources + MinIO archive bucket (no portal fetch)
# Optional — demo-ready Explore/Map/Graph (bounded network; safe to re-run):
make demo-load        # alias: make bootstrap-demo
# Or in one step after docker-up: DEMO_LOAD=1 make bootstrap
make dev-engine       # API on http://localhost:8000/health
make dev-web          # UI on http://localhost:5173 (or next free port); does NOT auto-load demo data
make lint typecheck test
```

### Demo data (Explore / Map / Graph non-empty)

Seed alone leaves tenders/map/graph empty. `make demo-load` (alias `bootstrap-demo`) is the **opt-in**, idempotent one-shot after seed: archive-init, bounded Ekiti portal-load (`MAX_ROWS` default 100), then graph-rebuild.

**Demo seed ≠ national coverage.** This loads a capped Ekiti sample so Explore/Map/Graph are non-empty locally. It is not all-state product coverage (see multi-state loaders / #189 / #198).

```bash
make demo-load                        # opt-in after docker-up / bootstrap
# Equivalent pieces (still available):
# make portal-load-ekiti MAX_ROWS=100
# make graph-rebuild
make portal-load-anambra MAX_ROWS=100 # Anambra awarded-contracts HTML (identity=legacy; #189)
make portal-load-osun MAX_ROWS=100    # Osun awarded-contracts HTML (identity=ocp; converges with OCP archive)
# optional denser load (skips states without an open licence record):
# make ocp-load MAX_RELEASES=20
# make graph-rebuild
```

`make docker-up` / `dev-web` / `dev-engine` never fetch portal data. Use `demo-load` (or `DEMO_LOAD=1 make bootstrap`) when you want a demo-ready DB/graph. The target refuses non-local `DATABASE_URL` hosts unless you set `DEMO_LOAD_ALLOW_REMOTE=1`.

Anambra live load (`make portal-load-anambra`) tries the DataTables API
(`POST /api/api-request.php`, `AwardContract.fetchAwardedContracts`), then falls back to
reshaping public `award_publication.php` into the awarded_contracts table shape for the
existing mapper — never invents amounts. Endpoint discovery:
`docs/learnings/2026-12-11-anambra-datatables-ajax-fetch.md`. Fixture tests cover mapper +
reshape without network.

Acceptance curls (with engine up):

```bash
curl -s 'http://localhost:8000/v1/tenders?limit=1'          # count/items > 0
curl -s 'http://localhost:8000/v1/map/states'               # ≥1 state with tender_count > 0
curl -s 'http://localhost:8000/v1/graph/subgraph?limit=10'  # available=true, nodes non-empty
```

Re-running `demo-load` / `portal-load-ekiti` / `portal-load-anambra` / `portal-load-osun` / `graph-rebuild` is safe (upsert + wipe/rebuild). Do not seed trap-host paths.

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
