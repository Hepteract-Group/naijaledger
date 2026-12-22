# Release 0.1 interactive smoke

Walk this path against the live local app. Default URLs: UI `http://127.0.0.1:5173/`, engine `http://127.0.0.1:8000/health`.

This smoke is read-only. It does not start, stop, migrate, or reload the stack.

## Command

With the local stack already up:

```bash
make qa-smoke
```

That runs `scripts/qa_functional_smoke.py --require-rows` and the Playwright suite in `web/e2e/smoke.spec.ts` (system Chrome).

Override targets when needed:

```bash
QA_WEB_URL=http://127.0.0.1:5173 QA_ENGINE_URL=http://127.0.0.1:8000 make qa-smoke
```

If demo data is not loaded yet, run the functional script without `--require-rows` and record that Explore, Map, and Graph may be empty. Prefer a re-run after demo load.

## Written path

1. `GET /health` on the engine → 200.
2. `GET /api/health` through Vite → 200.
3. Primary API routes return 200, not 5xx or 429: sources, facets, map states, graph subgraph, stories, parties, tenders.
4. After demo load, `GET /api/v1/tenders?limit=1` has at least one row. Open that tender’s JSON, journey, and provenance.
5. Open `/`. Brand **NaijaLedger** is in the hero. Click **Enter the ledger**.
6. On Explore, open **Contracts**. The list loads, or the page shows honest empty copy. There is no `Could not reach the API` / `make dev-engine` banner while health is 200.
7. Open the first contract. The record page shows provenance (present, missing, or unavailable — never invented). Wait until `Loading provenance…` is gone.
8. Visit Graph, Map, Stories, and Sources. Confirm each destination URL and heading. Open one source if the list is non-empty.
9. Toggle theme once.
10. At ~390px width, open **Menu** and go to Explore.
11. Open `/this/is/broken` and confirm the 404 page **This trail ends here**.
12. Open a missing story id and a missing source id. Confirm **Story not found** and **Source not found**, not a blank shell.

## Empty states

An empty list with honest copy is a pass before demo load. A 5xx, a false engine-down banner, or a blank shell is a fail.

## Failures

File a GitHub bug with `.github/ISSUE_TEMPLATE/story.md`, type `bug`, and a `priority:p0` / `priority:p1` / `priority:p2` label. Do not paste secrets from `.env` into the issue.

## Five QA gates

The pre-merge checklist is [`docs/qa-gate-checklist.md`](qa-gate-checklist.md). How those gates can move into CI later is [`docs/qa-ci-plan.md`](qa-ci-plan.md). The post-#221 Contracts/tenders baseline on `main` is [`docs/qa-258-contracts-reverify.md`](qa-258-contracts-reverify.md).
