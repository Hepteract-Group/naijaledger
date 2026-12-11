# Spec 0050 — Adamawa projects list HTML → finance load

- **Epic / Issue**: E5 / #190
- **Status**: Implemented
- **Author**: agent
- **Needs human decision?**: no — ₦0 rule decided from detail+list probe 2026-12-11

## 1. Problem

Adamawa Explore is empty. Seed points at `https://ocdsbpp.adamawastate.gov.ng/projects`.
Bake-off left an open question on ₦0 list amounts. Probe 2026-12-11: list and detail both
publish `₦0` alongside non-zero figures — treat zeros as **publisher-recorded**, not missing.

## 2. Scope & non-scope

- **In scope**
  - Parse list **cards** (not a table): OCID from href, title, procuring entity, amount, date, status.
  - Paginate `?page=N` until a page adds no new OCIDs (659 / 74 pages probed).
  - Store amount 0 as 0 kobo; unparseable → null; never invent.
  - Fixture ≥2 rows including a zero amount; idempotent on `ocid`.
  - Adapter + `portal-load-adamawa` + demo-load registry.
- **Out of scope**
  - Detail-page crawls for contractor (list has no contractor — awards array empty in v1).
  - Alternate hosts (`ocds.bpp.ad.gov.ng` DNS fail this pass).

## 3. Design

```text
for page in 1..N:
  GET /projects?page=N (page 1 = seed URL)
  extract card HTML; stop when no new ocds-adamawa-* hrefs
combine cards → archive HTML
  → adamawa_html_to_ocds_package
  → normalize_load (identity=legacy)
```

### ₦0 rule

`parse_naira_amount("₦0") == 0.0` → write tender value 0. Do **not** skip or null zeros.

### Contractor

Absent on list → `awards: []`. Follow-up may enrich from detail pages.

## 4. Acceptance criteria

- [x] Fixture includes ₦0 and non-zero; both load; zero not dropped.
- [x] Re-load idempotent on publisher OCID.
- [x] Pagination helper stops on empty new-OCID page.
- [x] Coverage documented as list cards (no contractor).

## 5. Risks

| Risk | Mitigation |
| --- | --- |
| 74 pages / rate limits | 1s delay between pages; User-Agent identified |
| Truncated titles on cards | Store as published; detail enrich later |

## 6. Open questions

None blocking.
