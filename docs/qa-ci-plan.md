# QA → GitHub Actions plan

Mirror the five pre-merge gates into CI over time. Do not put a full browser rewrite into the first smoke PR.

Current CI (`.github/workflows/ci.yml`): engine lint/type/tests, web lint/type/vitest, compose config. No browser e2e, no Lighthouse budgets, no visual regression.

## Principles

1. Keep unit CI fast on every PR. Put heavy browser jobs on `main` or labelled PRs first.
2. The Mac local stack remains the interactive environment until Actions e2e is trusted.
3. No secrets in logs.
4. Fail closed on P0/P1 product gates once the check exists.
5. Prefer the in-repo Playwright suite (`make qa-smoke`) over ad-hoc scripts.

## Phase A — Document + local script (this change)

- Written smoke path: [`docs/qa-smoke.md`](qa-smoke.md)
- Checklist: [`docs/qa-gate-checklist.md`](qa-gate-checklist.md)
- Local command: `make qa-smoke` (functional HTTP + Playwright with system Chrome)
- CI: `pnpm typecheck` includes `web/e2e` and `web/playwright.config.ts`. Browser smoke stays local until Phase B.

## Phase B — Optional browser smoke in Actions

- Workflow job `web-e2e` on `workflow_dispatch` and PRs labelled `needs-e2e` / `area:web`.
- Start engine + Vite preview, run `web/e2e`, upload traces on failure.
- `continue-on-error: true` for a short period, then require it for `area:web`.

## Phase C — Required gate on web/API PRs

- Path filters: `web/**`, `engine/src/naijaledger/api/**`, OpenAPI, Compose ports.
- Stable check name, for example `Web e2e smoke`.
- Keep design review human. Automate only objective rules.

## Phase D — Performance budgets

- Warn-only timings first. Calibrate on CI hardware before failing the build.

## Phase E — Visual regression (optional, last)

- Screenshots for landing, Explore, Map, Graph, Stories, 404.
- Human still owns brand and motion quality.

## Mapping gate → CI

| Gate section | Today | Later |
| --- | --- | --- |
| Regression | Existing `ci.yml` | Keep |
| Functional | `make qa-smoke` HTTP checks | Phase B/C |
| Frontend design quality | Human checklist | Human remains; Phase E partial |
| Interactive automation | Playwright local | Phase B → C |
| Performance | Manual watch | Phase D |

## Explicit non-goals for now

- Full cross-browser matrix before Chromium/Chrome smoke is stable.
- Replacing human design review.
- Running source crawlers as product e2e.
