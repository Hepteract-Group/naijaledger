# QA gate checklist (pre-merge)

Run this before a PR that changes product UI, public API, routing, or local boot. Failures become GitHub bugs with `priority:*` labels. Do not merge a red gate unless a human waives it with `needs-human` and a written reason.

Companion docs: [`docs/qa-smoke.md`](qa-smoke.md), [`docs/qa-ci-plan.md`](qa-ci-plan.md), [`docs/qa-258-contracts-reverify.md`](qa-258-contracts-reverify.md).

## When it applies

- Every PR that changes `web/**`, `engine/src/naijaledger/api/**`, public UX copy, routing, or Compose/dev run paths that affect local product boot.
- Docs-only / rules-only / pure engine-non-API changes: run the **smoke subset** (health + one web route) unless the PR claims UI impact.

## Gate sections

### 1. Regression

- [ ] Existing CI green: engine ruff/mypy/pytest, web lint/typecheck/vitest, compose config (`.github/workflows/ci.yml`).
- [ ] No new flaky skips without an issue link.
- [ ] Revert path documented in the PR (rollback note).

### 2. Functional

- [ ] Engine `GET /health` → 200.
- [ ] Vite proxy `GET /api/health` → 200 when web is up.
- [ ] Schema ready: `GET /api/v1/tenders` is not a 5xx. Health 200 with a missing `tenders` table is a fail.
- [ ] Primary data routes respond without unexpected 5xx: `/api/v1/sources`, `/facets`, `/map/states`, `/graph/subgraph`, `/stories`, `/parties`, `/tenders` (empty 200 is OK before demo load).
- [ ] After demo load: `GET /api/v1/tenders?limit=1` → 200 with at least one item.
- [ ] Drill-down on a known tender id: `/journey` and `/provenance` → 200. Honest empty or missing payloads are OK.
- [ ] Deep links: unknown path shows Not Found; missing story/source IDs show dedicated not-found, not a blank shell.
- [ ] No `/v1` HTTP 429 during a normal primary-nav click-through on the default local env.
- [ ] Error copy: 429 is not “start the engine”; HTTP 5xx is not `make dev-engine`; the engine hint is only for a true connection failure.

`make qa-smoke` covers the HTTP rows, the click path in [`docs/qa-smoke.md`](qa-smoke.md), and the missing story/source not-found walks.

### 3. Frontend design quality

- [ ] Brand “NaijaLedger” remains a hero-level signal on landing (not nav-only).
- [ ] First viewport: brand + one headline + short lede + CTA group + dominant visual.
- [ ] No Inter/Roboto/Arial/system-only stacks on branded surfaces.
- [ ] No Nigerian coat of arms.
- [ ] DEMO / empty / error states use civic plain language; no raw status codes in citizen banners.
- [ ] Dark/light theme both usable on landing + one interior page.
- [ ] Mobile (~390px): header Menu works; primary CTA reachable; no horizontal overflow on landing/explore.

### 4. Interactive product automation

Must actually use the product. Health-only is not enough.

- [ ] Open the local UI.
- [ ] Click the primary CTA into Explore.
- [ ] Open the Contracts tab. A tender list loads, or the page shows honest empty copy. No false engine-down banner while `/health` is 200.
- [ ] Open the first Contracts row. Expect provenance present, missing, or unavailable — never invented.
- [ ] Visit Graph, Map, Stories, Sources; confirm each heading; open one source detail if listed.
- [ ] Toggle theme once.
- [ ] On mobile viewport, open Menu and navigate once.
- [ ] Hit `/this/is/broken` and confirm 404 UX.
- [ ] Open a missing story id and a missing source id; confirm dedicated not-found pages.
- [ ] Capture screenshots when anything fails.

Until CI owns browser smoke (Phase B in [`docs/qa-ci-plan.md`](qa-ci-plan.md)), attach a short pass/fail note on the PR.

### 5. Performance

Until numeric budgets land in CI:

- [ ] Cold landing feels interactive within a few seconds on a local Mac.
- [ ] Interior route transitions after warm cache stay snappy.
- [ ] No sustained main-thread lock when opening Map/Graph.
- [ ] Record obvious regressions in a bug issue with before/after notes.

## Severity → action

| Severity | Meaning | Action |
| --- | --- | --- |
| P0 | Product unusable or data/safety break | File `priority:p0` bug; block merge |
| P1 | Major path broken or misleading | File `priority:p1` bug; block merge for UI/API PRs that touch the area |
| P2 / note | Polish, empty-data expected, minor clip | Note in the QA report; issue only if reproducible |

Use `.github/ISSUE_TEMPLATE/story.md`, set **Type** to `bug`, and add labels `bug`, `story`, `priority:p*`, and the right `area:*`.

## Sign-off block (paste on PR)

```markdown
## QA gate
- Regression: pass | fail
- Functional: pass | fail
- Frontend design: pass | fail
- Interactive automation: pass | fail (tool: Playwright Chrome / manual)
- Performance: pass | fail | watch
- Bugs filed: none | #N …
- Waiver: none | needs-human + reason
```
