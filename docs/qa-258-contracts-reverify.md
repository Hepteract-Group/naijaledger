# #258 Contracts / tenders re-verify on `main`

**When:** Thursday 24 Dec 2026, 20:58 Europe/London  
**Issue:** [#258 chore: QA gate must open Explore Contracts + schema/tenders beyond health](https://github.com/Hepteract-Group/naijaledger/issues/258)  
**`main`:** `19d37a3266837ebdb4a0124a96f725b4164612a4` (includes merged #221 / PR #367)  
**Stack:** local-run Vite `:5173` PID 82407, engine `:8000` PID 63561. Not restarted.  
**Mode:** read-only `make qa-smoke`. No demo-load. No live Memgraph write.

This note records the 24 Dec 2026 run. It does not reuse earlier QA notes.

## Checklist coverage already on `main`

`docs/qa-gate-checklist.md` §2 requires schema/`tenders` not 5xx, journey/provenance 200, and 5xx copy that is not `make dev-engine`. §4 requires Contracts tab, first tender, and no false engine-down while health is 200. `web/e2e/smoke.spec.ts` opens Explore → Contracts → first tender and waits until provenance is present, missing, or unavailable.

## Command

```bash
make qa-smoke
```

Run from worktree `cursor/258-qa-contracts-gate-3905` at `b1ac941` against `http://127.0.0.1:5173` and `http://127.0.0.1:8000`. Local-run itself stayed on `19d37a3`.

## Two different “first” tenders

`GET /api/v1/tenders?limit=1` is the functional-script tender. On this run that id was `63a56082-3d35-4796-a45b-c078eb5643e5`.

Explore’s Contracts tab loads `limit=50` and sorts the page by title (`sort=name`). The first Contracts row can be a different record. On this run:

- API `limit=50` first item (API order): `e0d8e2a0-4722-405b-a458-492dac230ff9`
- UI first Contracts row after title sort: `2f0ee90d-b34f-49c2-9ddc-ca9a7323a20c` (“Conduct the risk assessment and landscape analysis for Kogi State Health Insurance Agency”)

Playwright clicks that UI first row. It does not open the `limit=1` functional-script id.

## Result

**PASS**

`make qa-smoke` exited 0. Functional smoke passed. Playwright Chrome: 2 passed in 5.2s. PIDs were unchanged after the run. Vite `:5173` and engine `/health` were still 200.

### Interactive observations

Recorded from a read-only Chrome walk of the same Contracts path immediately after `make qa-smoke`, because the Playwright reporter does not print row ids.

- Contracts list: loaded, 50 rows. Empty-state copy was not shown.
- UI first-row tender id: `2f0ee90d-b34f-49c2-9ddc-ca9a7323a20c`
- Opened URL: `/explore/tenders/2f0ee90d-b34f-49c2-9ddc-ca9a7323a20c?resource=tenders&sort=name&dir=asc&row=2f0ee90d-b34f-49c2-9ddc-ca9a7323a20c`
- Provenance after load: **present**. `Loading provenance…` was gone. Strip showed source “Kogi State e-Procurement — Awarded Contracts”, html, extracted, 100% confidence, fetched 2026-12-11.
- `GET /api/v1/tenders/2f0ee90d-b34f-49c2-9ddc-ca9a7323a20c/provenance` → 200, `status=present`, `edge_count=2`
- While `/health` was 200: no `Could not reach the API` and no `make dev-engine` on Explore, Contracts, or the opened tender.

### `make qa-smoke` output

```text
python3 scripts/qa_functional_smoke.py --web "http://127.0.0.1:5173" --engine "http://127.0.0.1:8000" --require-rows
OK    engine health: http://127.0.0.1:8000/health → 200
OK    vite proxy health: http://127.0.0.1:5173/api/health → 200
OK    primary API: http://127.0.0.1:5173/api/v1/sources → 200
OK    primary API: http://127.0.0.1:5173/api/v1/facets → 200
OK    primary API: http://127.0.0.1:5173/api/v1/map/states → 200
OK    primary API: http://127.0.0.1:5173/api/v1/graph/subgraph → 200
OK    primary API: http://127.0.0.1:5173/api/v1/stories → 200
OK    primary API: http://127.0.0.1:5173/api/v1/parties → 200
OK    primary API: http://127.0.0.1:5173/api/v1/tenders?limit=1 → 200
OK    tenders list: http://127.0.0.1:5173/api/v1/tenders?limit=1 → 200
OK    tenders list: first id 63a56082-3d35-4796-a45b-c078eb5643e5
OK    tender drill-down: http://127.0.0.1:5173/api/v1/tenders/63a56082-3d35-4796-a45b-c078eb5643e5 → 200
OK    tender drill-down: http://127.0.0.1:5173/api/v1/tenders/63a56082-3d35-4796-a45b-c078eb5643e5/journey → 200
OK    tender drill-down: http://127.0.0.1:5173/api/v1/tenders/63a56082-3d35-4796-a45b-c078eb5643e5/provenance → 200
OK    sources list: http://127.0.0.1:5173/api/v1/sources?limit=1 → 200
OK    source detail: http://127.0.0.1:5173/api/v1/sources/5f8c738e-1de9-45d1-939b-93d665913dc7 → 200

Functional smoke passed.
cd web && QA_WEB_URL="http://127.0.0.1:5173" pnpm test:e2e

> @naijaledger/web@0.1.0 test:e2e /Users/wale/Codes/2026/naijaledger-wt-258-qa-fix/web
> playwright test

Running 2 tests using 1 worker

  ✓  1 e2e/smoke.spec.ts:112:3 › Release 0.1 interactive smoke › landing, Explore Contracts, drill-down, Graph, Map, Stories (2.7s)
  ✓  2 e2e/smoke.spec.ts:186:3 › Release 0.1 interactive smoke › mobile menu reaches Explore (472ms)

  2 passed (5.2s)
```

The `limit=1` id above is the functional-script tender. Journey and provenance 200 on that id do not name the Explore first row.

### Network notes from the Contracts walk

```text
GET /health → 200 {"status":"ok","service":"naijaledger-engine","version":"0.1.0"}
GET /api/v1/tenders?limit=1 → 200, first id 63a56082-3d35-4796-a45b-c078eb5643e5
GET /api/v1/tenders?limit=50 → 200, 50 items, total 9503, first id e0d8e2a0-4722-405b-a458-492dac230ff9
UI Contracts: GET /api/v1/tenders?limit=50&offset=0 → 200
UI first row / opened tender: 2f0ee90d-b34f-49c2-9ddc-ca9a7323a20c
GET /api/v1/tenders/2f0ee90d-b34f-49c2-9ddc-ca9a7323a20c → 200
GET /api/v1/tenders/2f0ee90d-b34f-49c2-9ddc-ca9a7323a20c/journey → 200
GET /api/v1/tenders/2f0ee90d-b34f-49c2-9ddc-ca9a7323a20c/provenance → 200, status=present, edge_count=2
```

## Not in this note

This is the #258 baseline re-verify. It does not cut `v0.1.0`. It does not reload `naijaledger_demo`.
