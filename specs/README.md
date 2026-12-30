# Specs

Spec-driven development for NaijaLedger. Specs are the contract between the design docs
(`../docs/architecture/`) and the code.

- Copy `TEMPLATE.md` to `NNNN-short-slug.md` (zero-padded, incrementing).
- Follow the flow in `.cursor/rules/spec-driven.mdc`.
- A spec is ready when its acceptance criteria are concrete enough to write tests from.

| Spec | Title | Epic | Status |
|------|-------|------|--------|
| 0001 | Source Registry schema | E2 | Draft (example) |
| 0058 | FAAC monthly disbursement PDFs → `faac_allocations` | E2/E5 / #197 | In review |
| 0059 | Budget Office quarterly implementation reports (archive) | E2/E3 / #330 | In review |
| 0060 | Analytics information architecture | #336 | Draft |
| 0061 | Connections reads and filters | #336 / #167 | In review |
| 0062 | State analytics pages and money-spent contributions | #336 | Draft |
| 0063 | Analytics aggregate API | #336 | Draft |
| 0064 | Chart builder and PDF/JSON export | #336 | Draft |
| 0065 | Table records open on their own page | E10 | In review |
| 0066 | Federal Appropriation stored-amount fixes | E4/E5 / #348–#352 | Draft |
| 0067 | Analytics payments time series | #336 / #355 | Approved |
| 0069 | Vendored simplified ADM1 GeoJSON for polygon map extrusions | E10 / #163 | In review |
