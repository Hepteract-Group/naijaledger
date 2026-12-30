# 2026-12-24 — QA evidence notes must name the UI tender

- **Date**: 2026-12-24 (Europe/London)
- **Issue**: [#258](https://github.com/Hepteract-Group/naijaledger/issues/258)
- **Follow-up**: [#370](https://github.com/Hepteract-Group/naijaledger/issues/370)
- **Recorded walk**: [`docs/qa-258-contracts-reverify.md`](../qa-258-contracts-reverify.md)

#258 closed after a Contracts/tenders re-verify on `main`. This note keeps that rule for later QA evidence notes.

## Three different tender ids

On the same stack, three ids can differ:

- `GET /api/v1/tenders?limit=1` is the functional-script tender.
- The API `limit=50` first item is the first record in API order.
- Explore loads `limit=50` and sorts by title, so the first Contracts row can be a different record.

A later walk must not treat `GET /api/v1/tenders?limit=1` as the Explore Contracts first row.

## What a QA evidence note must name

A QA evidence note must name the tender the UI actually opened.

Playwright “2 passed” does not print that UI id. Journey and provenance 200 on the `limit=1` functional-script tender do not name the Explore first row.

The recorded 24 Dec 2026 walk is in [`docs/qa-258-contracts-reverify.md`](../qa-258-contracts-reverify.md). The written smoke path is in [`docs/qa-smoke.md`](../qa-smoke.md).
