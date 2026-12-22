# #258 Contracts / tenders re-verify on `main`

**When:** Tuesday 22 Dec 2026, about 14:20 Europe/London  
**Issue:** [#258 chore: QA gate must open Explore Contracts + schema/tenders beyond health](https://github.com/Hepteract-Group/naijaledger/issues/258)  
**`main`:** `19d37a3266837ebdb4a0124a96f725b4164612a4` (includes merged #221 / PR #367)  
**Stack:** local-run Vite `:5173` PID 82407, engine `:8000` PID 63561. Not restarted.  
**Mode:** read-only `make qa-smoke`. No demo-load. No live Memgraph write.

## Checklist coverage already on `main`

`docs/qa-gate-checklist.md` §2 requires schema/`tenders` not 5xx, journey/provenance 200, and 5xx copy that is not `make dev-engine`. §4 requires Contracts tab, first tender, and no false engine-down while health is 200. `web/e2e/smoke.spec.ts` opens Explore → Contracts → first tender and waits until provenance is present, missing, or unavailable.

## Command

```bash
make qa-smoke
```

Run from a worktree at `19d37a3` against `http://127.0.0.1:5173` and `http://127.0.0.1:8000`.

## Result

**PASS**

Functional:

- `GET /health` and `/api/health` → 200
- Primary routes 200: sources, facets, map states, graph subgraph, stories, parties, tenders
- `GET /api/v1/tenders?limit=1` → 200, first id `63a56082-3d35-4796-a45b-c078eb5643e5`
- Tender JSON, `/journey`, and `/provenance` → 200
- Source detail 200

Playwright Chrome, 2 passed in 4.0s:

- Landing → Enter the ledger → Contracts → first tender → Graph / Map / Stories / Sources
- Theme toggle, 404, missing story/source not-found
- Mobile Menu → Explore

PIDs were unchanged after the run.

## Not in this note

This is the #258 baseline re-verify. It does not cut `v0.1.0`. It does not reload `naijaledger_demo`.
