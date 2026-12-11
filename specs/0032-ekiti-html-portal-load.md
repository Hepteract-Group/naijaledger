# Spec 0032 — Ekiti HTML portal → finance load (vertical slice)

- **Epic / Issue**: ops / #147; extended by #230 / #236
- **Status**: Implemented
- **Author**: agent
- **Needs human decision?**: no — founder cleared Class/Asset/Employee as public (2026-12-11)

## 1. Problem

Explore `/v1/parties` and `/v1/tenders` are empty until a leaf procurement source is
fetched and loaded. OCDS JSON normalizer exists; Ekiti publishes awards as a large HTML
table with OCIDs (not JSON packages). Portal Status / Publication Date / Class / Asset /
Employee were on the HTML table but previously dropped at extract.

## 2. Scope & non-scope

- **In scope**
  - Parse Ekiti `Home/Procurements` HTML table rows → OCDS release package.
  - Cap (`max_rows`) for first load.
  - Persist extraction + `load_normalized_release` with provenance.
  - CLI `naijaledger-portal-load` + `make portal-load-ekiti`.
  - Fixture tests (no live network in unit tests).
  - Portal **Status**, **Publication Date**, **Remark** → `tenders.meta` + public DTO where useful.
  - Portal **Class**, **Asset Range**, **Employee** → supplier `parties.meta` + public party DTO
    (company cards). Also Class mirrored on tender meta for journey.
  - Shared `normalize_portal_status` (adapter-generic; Ekiti vocab first).
  - Multi-state: header aliases on Osun/Anambra; blank when column absent.
- **Out of scope**
  - Inventing values when cells empty.
  - Treating portal Class/Employee as CAC beneficial ownership.
  - Inventing `tenders.method` from Ekiti HTML (no method column; JSON / DS1 later).
  - Creating contracts rows without portal objects.

## 3. Design

```text
scrapling fetch portal HTML → archive document
  → *_html_to_ocds_package(max_rows)
  → create_extraction(payload=package)
  → normalize_ocds_document → load_normalized_release
```

Ekiti column mapping (sampled 2026-07-11 / 2026-12-11):

| Col | Header | Mapping |
| ---: | --- | --- |
| 1–5, 9, 12, 14 | title, entity, ocid, cost, contractor, year, award date, location | typed / existing |
| 6 | Class | supplier `meta.portal_class` + tender `meta.portal_class` |
| 7 | Asset Range | supplier `meta.portal_asset_range` |
| 8 | No of Employee | supplier `meta.portal_employee_count` (raw string) |
| 10 | Status | tender `meta.status_raw` + `status_display` |
| 11 | Remark | tender `meta.portal_remark` (skip `~` / empty) |
| 13 | Publication Date | tender `meta.publication_date` (ISO) |

Public DTOs:

- `PublicTender`: `portal_status`, `publication_date`, `portal_class`
- `PublicParty`: `portal_class`, `portal_asset_range`, `portal_employee_count`

UI: Explore company card shows Class / Asset range / Employees when present, `—` when blank.
Tender detail keeps Portal status / Publication date / Portal class.

Status fold (#236): Valid → `Valid`; completed → `Completed`; Ongoing → `Ongoing`; unknown raw.

Adapter method_versions: `ekiti-html-table-4`, `osun-html-awarded-contracts-3`,
`anambra-html-table-2`. Party meta shallow-merges on upsert so descriptors survive
cross-state reloads that only carry roles.

## 4. Acceptance criteria

- [x] Fixture HTML yields ≥2 OCIDs → release package → normalized tenders/awards.
- [x] DB load upserts parties + tenders; re-load is idempotent on ocid.
- [x] CLI/make target documented.
- [x] Unit tests fixture-only.
- [x] Status + Publication Date + Class + Asset + Employee (+ Remark when non-empty).
- [x] Public/UI reads them via DTO fields; company card shows contractor descriptors.
- [x] Empty cells stay null/absent; multi-state blank-if-absent.

## 5. Risks

- Portal layout drift — fixture + versioned `method_version` + header aliases.
- Over-reading descriptors as CAC — labeled portal-declared in OpenAPI + UI copy.

## 6. Open questions

None blocking.