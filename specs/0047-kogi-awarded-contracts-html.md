# Spec 0047 — Kogi awarded-contracts HTML → finance load

- **Epic / Issue**: E5 / #296
- **Status**: Implemented
- **Author**: agent
- **Needs human decision?**: no

## 1. Problem

Kogi is empty in Explore → Contracts. Empty-states source map (2026-12-11 Europe/London) verified
`https://eproc.bpp.kg.gov.ng/award_contract_.php` returns a static HTML awards table with OCDS ids
and amounts (~255 OCIDs). No loader or seed leaf existed.

## 2. Scope & non-scope

- **In scope**
  - Parse Kogi `award_contract_.php` HTML → OCDS release package.
  - Seed leaf + adapter + `portal-load-kogi` / demo-load registry entry.
  - Fixture ≥2 rows; amounts via `parse_naira_amount` (null if unparseable); idempotent upsert on `ocid`.
  - Provenance through the shared normalize/load path (`identity="legacy"` — no OCP archive for Kogi).
- **Out of scope**
  - Authenticated e-tender flows.
  - Inventing a PDDL licence (none observed on the page).
  - Playwright (static HTML is enough this pass).

## 3. Design

```text
scrapling fetch Kogi awards HTML → archive document
  → kogi_html_to_ocds_package(max_rows)
  → create_extraction(payload=package)
  → normalize_ocds_document → load_normalized_release(identity="legacy")
```

### Column layout (probed 2026-12-11)

Header: SNO, OCID ID, Procuring Entity, Project Title, Contract Amount, Release Date, Status,
Contractor/Supplier, Budget Year, Award Date.

Live body rows are mixed: most include Status (10 cells); some omit it (9 cells). Loader
(`kogi-html-awarded-contracts-2`) branches on row width after header detect. Status is blank only
when that cell is absent — never invented.

| Field | 9-cell (Status absent) | 10-cell (Status present) |
| --- | --- | --- |
| ocid | col 1 | col 1 |
| entity | col 2 | col 2 |
| title | col 3 | col 3 |
| amount | col 4 → naira; null if unparseable | col 4 |
| publication date | col 5 (Release Date) | col 5 |
| status | absent | col 6 |
| contractor | col 6 | col 7 |
| budget year | col 7 | col 8 |
| award date | col 8 | col 9 |

Table is complete in one HTML response (255 OCID rows; no pagination detected).

## 4. Data contracts / schemas

- Same OCDS package → normalize → load path as Anambra HTML.
- `tenders.state_code` = `KO`.
- Award id: `{ocid}:award:0` for the single-award HTML row.

## 5. Acceptance criteria (testable)

- [x] Fixture HTML (no live network) yields ≥2 OCIDs → release package.
- [x] Unparseable amounts stay null (never invented).
- [x] Re-load idempotent on `ocid`.
- [x] Catalog seeds the awards URL; adapter + portal-load source `kogi`.
- [x] Status not invented when body omits the Status cell.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Header/body Status misalignment | Branch on row width; fixture covers 9- and 10-cell rows |
| Portal later fills Status via AJAX | method_version bump; re-probe |

## 7. Open questions

None blocking. Pagination question from #296 closed: single static HTML response this pass.
