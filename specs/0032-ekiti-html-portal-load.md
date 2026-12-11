# Spec 0032 — Ekiti HTML portal → finance load (vertical slice)

- **Epic / Issue**: ops / #147; extended by #230 / #236
- **Status**: Implemented
- **Author**: agent
- **Needs human decision?**: partial — Asset Range / Employee public exposure still `needs-info` on #230

## 1. Problem

Explore `/v1/parties` and `/v1/tenders` are empty until a leaf procurement source is
fetched and loaded. OCDS JSON normalizer exists; Ekiti publishes awards as a large HTML
table with OCIDs (not JSON packages). Portal Status / Publication Date / Class were on
the HTML table but previously dropped at extract.

## 2. Scope & non-scope

- **In scope**
  - Parse Ekiti `Home/Procurements` HTML table rows → OCDS release package.
  - Cap (`max_rows`) for first load.
  - Persist extraction + `load_normalized_release` with provenance.
  - CLI `naijaledger-portal-load` + `make portal-load-ekiti`.
  - Fixture tests (no live network in unit tests).
  - Portal **Status**, **Publication Date**, and **Class** → `tenders.meta` + public DTO.
  - Shared `normalize_portal_status` (adapter-generic; Ekiti vocab first).
- **Out of scope**
  - Generic HTML extractor for all state portals (shared helpers + per-source maps only).
  - Public Asset Range / Employee / Remark (blocked on #230 `needs-info`).
  - Inventing `tenders.method` from Ekiti HTML (no method column; JSON / DS1 later).
  - NOCOPO per-row JSON downloads.
  - Budget Office PDF → `budget_lines` (#146).
  - Published claims / review gate.

## 3. Design

```text
scrapling fetch Ekiti HTML → archive document
  → ekiti_html_to_ocds_package(max_rows)
  → create_extraction(payload=package)
  → normalize_ocds_document → load_normalized_release
```

Column mapping (sampled 2026-07-11 / 2026-12-11):

| Col | Header | Mapping |
| ---: | --- | --- |
| 1–5, 9, 12, 14 | title, entity, ocid, cost, contractor, year, award date, location | typed / existing |
| 6 | Class | `tenders.meta.portal_class` (portal descriptor, not CAC) |
| 7–8 | Asset Range / Employee | **not extracted** (privacy gate) |
| 10 | Status | `meta.status_raw` + `meta.status_display` |
| 11 | Remark | not extracted |
| 13 | Publication Date | `meta.publication_date` (ISO) |

NL extensions on synthetic tender: `nlStatusRaw`, `nlStatusDisplay`, `nlPublicationDate`,
`nlPortalClass` → copied in `_normalize_tender`.

Public DTO (`PublicTender`): `portal_status` (display preferred, else raw),
`publication_date`, `portal_class`. Documented as portal-declared.

Status fold (#236): Valid/valid/VALID → `Valid`; completed/COMPLETED → `Completed`;
Ongoing → `Ongoing`; unknown kept as raw only.

Adapter method_version: `ekiti-html-table-3`.

## 4. Acceptance criteria

- [x] Fixture HTML yields ≥2 OCIDs → release package → normalized tenders/awards.
- [x] DB load upserts parties + tenders; re-load is idempotent on ocid.
- [x] CLI/make target documented.
- [x] Unit tests fixture-only.
- [x] Fixture maps Status + Publication Date + Class; empty cells stay null/absent.
- [x] Public/UI reads them via DTO fields (OpenAPI descriptions); Explore Status /
  Publication date / Portal class slots.
- [x] Asset Range / Employee not stored (needs-info).

## 5. Risks

- Portal layout drift breaks column indices — fixture + versioned `method_version`.
- 9MB HTML fetch timeout — scrapling timeout settings; cap rows on load.
- Over-exposing contractor descriptors — Class labeled portal-only; Employee/Asset gated.

## 6. Open questions

- Should Asset Range / Employee be public on company cards or tender meta only? → #230
  `needs-info` (founder).
