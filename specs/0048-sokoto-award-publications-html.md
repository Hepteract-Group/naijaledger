# Spec 0048 — Sokoto contract-award publications HTML → finance load

- **Epic / Issue**: E5 / #297
- **Status**: Implemented
- **Author**: agent
- **Needs human decision?**: no

## 1. Problem

Sokoto is empty in Explore → Contracts. Empty-states source map (2026-12-11 Europe/London) verified
the Due Process e-procure homepage publishes a contract-award table with naira amounts. No loader
or seed existed.

## 2. Scope & non-scope

- **In scope**
  - Parse homepage **CONTRACT AWARD PUBLICATIONS** table → OCDS release package.
  - Seed leaf + adapter + `portal-load-sokoto` / demo-load registry entry.
  - Fixture ≥2 rows; amounts via Decimal/`parse_naira_amount`; null if missing.
  - Stable synthetic upsert key `ocds-nl-so-{sha25616}` from entity+title+amount+date (same honesty
    as Lagos — **not** a publisher OCID).
  - Document coverage: homepage table only.
- **Out of scope**
  - Vendor login / tender notices table on the same page.
  - Inventing PDDL (none observed).
  - Claiming statewide historical completeness.

## 3. Design

```text
scrapling fetch Sokoto homepage → archive document
  → sokoto_html_to_ocds_package(max_rows)
  → create_extraction(payload=package)
  → normalize_ocds_document → load_normalized_release(identity="legacy")
```

### Columns (probed 2026-12-11)

| Field | Header |
| --- | --- |
| title | Project Name |
| entity | Procuring Entity |
| contractor | Contractor’s Name |
| amount | Project Price |
| award date | Date of Award (`11 Dec 2024` style) |
| duration | Contract Duration (often `—`; store only when real) |

10 award rows observed on the homepage this pass. The tender-notices table (Opening/Closing Date)
often precedes awards on the live homepage; the loader only parses rows under the award header and
clears the column map when a notice (or other) header appears. No archive/pagination URLs verified
— **coverage = homepage-award-table-only**.

## 4. Data contracts / schemas

- `tenders.state_code` = `SO`.
- Synthetic `ocid` prefix `ocds-nl-so-`; meta flags `ocid_synthetic=true`,
  `coverage=homepage-award-table-only` persist through the normalizer allowlist.
- Real contract durations land on `release.meta.contract_duration` (same path as Lagos); dashes dropped.
- Award id: `{ocid}:award:0`.

## 5. Acceptance criteria (testable)

- [x] Fixture HTML yields ≥2 releases; amounts parsed; unparseable → null.
- [x] Synthetic OCID stable across re-parse of the same row.
- [x] Re-load idempotent; no invented publisher OCIDs.
- [x] Catalog seeds homepage URL; portal-load source `sokoto`.
- [x] Spec/meta documents homepage-only coverage.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Older awards only on PDFs/archives | Coverage note; follow-up issue if archives found |
| Homepage layout drift | Header aliases + method_version |

## 7. Open questions

Are older awards on other URLs/PDFs? **Unknown** — not blocking. Follow-up if a stable archive
index appears.
