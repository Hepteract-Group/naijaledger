# Specs

Spec-driven development for NaijaLedger. Specs are the contract between the design docs
(`../docs/architecture/`) and the code.

- Copy `TEMPLATE.md` to `NNNN-short-slug.md` (zero-padded, incrementing).
- Follow the flow in `.cursor/rules/spec-driven.mdc`.
- A spec is ready when its acceptance criteria are concrete enough to write tests from.

| Spec | Title | Epic | Status |
|------|-------|------|--------|
| 0001 | Source Registry schema | E2 | Draft (example) |
| 0060 | Analytics information architecture | #336 | Draft |
| 0061 | Connections reads and filters | #336 | Draft |
| 0062 | State analytics pages and money-spent contributions | #336 | Draft |
| 0063 | Analytics aggregate API | #336 | Draft |
| 0064 | Chart builder and PDF/JSON export | #336 | Draft |

If PR #335 lands first, rebase this index so 0058 and 0059 appear above these rows.
