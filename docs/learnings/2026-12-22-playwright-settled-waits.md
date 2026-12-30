# 2026-12-22 — Playwright settled waits

- **Date**: 2026-12-22 (Europe/London)
- **Issue**: [#221](https://github.com/Hepteract-Group/naijaledger/issues/221)
- **Follow-up**: [#368](https://github.com/Hepteract-Group/naijaledger/issues/368)
- **Smoke walk**: [`docs/qa-smoke.md`](../qa-smoke.md)

#221 closed after the interactive smoke learned a false-pass. This note keeps that rule for later Playwright and UI smoke.

## The false-pass

Playwright `toHaveCount(0)` and `locator.count()` succeed immediately when the matching nodes are not in the DOM yet. A page that has not loaded looks the same as a page that finished loading with zero matches.

A click-through that only checks the engine-down banner is absent can pass on a stuck page. The banner is also absent before the app has rendered.

A heading named `Provenance` is not proof that provenance loaded. The heading can be on screen while the strip still says `Loading provenance…`.

## What to wait for

Wait for a settled heading, list, empty copy, or error copy. Then assert. Do not treat `toHaveCount(0)` / `count()` as loaded.

For a contract record, wait until `Loading provenance…` is gone and the strip shows provenance present, missing, or unavailable.

The current smoke waits live in `web/e2e/smoke.spec.ts`. The written walk is in [`docs/qa-smoke.md`](../qa-smoke.md).
