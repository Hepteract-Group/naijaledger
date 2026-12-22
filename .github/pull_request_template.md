## Summary
Closes #

What changed and **why** (focus on the why).

## Spec
Which spec does this satisfy? `specs/NNNN-...md` (or N/A + reason)

## How verified
- [ ] lint
- [ ] typecheck
- [ ] tests
- [ ] acceptance criteria met

## QA gate
See `docs/qa-gate-checklist.md`. Docs-only PRs may run the smoke subset (health + one web route).

- Regression: pass | fail
- Functional: pass | fail
- Frontend design: pass | fail
- Interactive automation: pass | fail (tool: Playwright Chrome / manual)
- Performance: pass | fail | watch
- Bugs filed: none | #N …
- Waiver: none | needs-human + reason

## Rollback
How to revert this safely if needed.

## Contributor checklist (outside contributors and forks)
A maintainer reviews and merges outside PRs. Self-merge never applies to them.
- [ ] Linked issue is agreed with a maintainer (`Closes #`)
- [ ] Spec referenced above, or this is a small fix and I say so
- [ ] Every new datum carries provenance (source document, page or region, fetch record)
- [ ] No secrets and no personal data in code, fixtures, or logs
- [ ] New data source has a signed `docs/licences/` record (or no new source)
- [ ] `make lint typecheck test` run locally
- [ ] Every commit is signed off (`git commit -s`, DCO)

## Merge review (required before self-merge, in-org agents only)
- Reviewer model: <!-- e.g. grok-4.7-xhigh -->
- Implementer model: <!-- e.g. composer / session -->
- Verdict: <!-- approve | approve-with-fixes (fixed in <sha>) | block → needs-human -->
- Review comment: <!-- required: URL of PR comment with the full structured report -->

Trivial skip only if ≤20 lines, docs/comments only, and no `.cursor/rules` / `AGENTS.md` /
workflow / code changes — then write `merge-review: skipped (trivial)` instead.

## Merge eligibility (per AGENTS.md)
- [ ] CI green
- [ ] Reversible, low/medium risk (no public-claim publication, secrets, destructive migration, or `needs-human`)
- [ ] Trail is clear
- [ ] Merge review attested (or trivial skip)
If any box is unchecked → label `needs-human` and request review.
