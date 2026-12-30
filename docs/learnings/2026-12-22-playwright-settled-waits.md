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

A page title visible during `Loading …` is not settled. These titles stay on screen while the body is still loading:

- `Follow a trail` while `Loading contracts…`
- `Who connects to whom` while `Loading connections…`
- `Where the money lands` while `Loading the map…`
- `Stories` while `Loading stories…`
- `Sources` while `Loading sources…`

Wait for the list, empty copy, error copy, or other settled body copy as well.

For a contract record, the provenance strip must be on screen and show `.provenance-strip__body`, `Provenance missing`, or `Provenance not available yet`. Absence of `Loading provenance…` is not enough. While the contract page is still `Loading contract…`, the strip is not mounted, so that loading string is already absent.

The current smoke waits live in `web/e2e/smoke.spec.ts`. The written walk is in [`docs/qa-smoke.md`](../qa-smoke.md).
