# Spec 0059 — Budget Office quarterly implementation reports (archive)

- **Epic / Issue**: E2 / E3 / #330
- **Status**: In review
- **Author**: product-manager agent
- **Needs human decision?**: no — v1 is archive + provenance. Normalize of printed summary tables is a named follow-up, not a guess at MDA line amounts.

## 1. Problem

The Budget Office catalog seed and `catalog-load-budget` allowlist only Appropriation PDFs (`specs/0037-appropriation-budget-lines.md`). Quarterly budget implementation reports sit on a separate public tree and are not archived. Appropriation load does not cover execution reporting. Existing `budget_lines.released_amount` / `utilised_amount` are empty; these PDFs must not be used to invent those fields.

Derives from `SYSTEM_DESIGN.md` P1 (preserve first) and P2 (provenance). Evidence: project-store `docs/faac-and-quarterly-sources.md`, issue #330, and a 2026-12-18 (Europe/London) re-read of the public index, every year folder, and the 2026 Q1 PDF text layer.

This spec is separate from FAAC (`specs/0058-faac-monthly-disbursement.md`). Quarterly reports are Budget Office narrative plus summary tables. They are not monthly state allocations.

## 2. Scope & non-scope

- **In scope**
  - Seed one approved `ingest_role=catalog` source for the quarterly implementation index (do **not** reuse the existing Budget Office budget-documents URL).
  - Discover every year-folder link on that index (2009 through the newest year present). On 2026-12-18 the index linked 18 year folders. Year-folder slugs are irregular (`2026-budget-implementation-reports`, `2025-budget-implementation-report`, `2024-budget-implementation-report`, `2023-budget-implementation-reports`, …). Match same-origin children of the quarterly index, not a single slug pattern copied from appropriation years.
  - Archive year-folder HTML and every same-origin `/download` PDF on those folders. On 2026-12-18 those folders listed **63** unique same-origin `/download` URLs.
  - Include every PDF the year folder lists: titled Budget Implementation Reports, consolidated / annual packs, specialty packs (for example Unity Schools), and related notes listed on the same folder (for example the 2025 third-quarter macroeconomics and financial analysis). Tag `documents.meta.report_kind`.
  - Treat official misspellings on the portal (`IMPLIMENTATION`) as the same family when tagging.
  - Do not skip archive because a PDF is large. 2024 Q3 was ~34 MiB; 2024 consolidated was ~322 MiB and Unity Schools ~127 MiB on the 2026-12-17 HEAD probe. Archive is preservation. Do not apply an extract size gate to this archive path. Appropriation spec 0037 already records that byte length alone is not a skip.
  - `fetch_records` + content-hash MinIO keys. Idempotent re-fetch. Isolated DB first. Do not wipe `naijaledger_demo`.
  - Keep `is_budget_appropriation_candidate` unchanged so these PDFs never enter the appropriation mapper.
  - Static HTML parse only. Same-origin + `validate_probe_url`. Ignore third-party script hosts.
- **Out of scope**
  - Writing `budget_lines`, `payments`, or FAAC rows from these PDFs.
  - Filling `released_amount` or `utilised_amount` on appropriation lines.
  - Inferring MDA capital releases from narrative. The 2026 Q1 report states that MDA 2026 capital implementation was zero as at 31 March 2026 and prints no per-MDA capital table in that quarter.
  - v1 table normalize of printed summary tables (Tables 3.4, 3.8, 3.9 and peers). Those tables use mixed units (₦ billion, percent, USD in narrative). A follow-up spec may load **printed** aggregate rows into a dedicated table. It still must not invent figures.
  - GIFMIS, Open Treasury, or any blocked host (#331).
  - Public quarterly pages (design before frontend).
  - Broadening the existing Budget Office budget-documents discovery (`is_budget_office_index`) to this tree.

## 3. Design

```text
index https://budgetoffice.gov.ng/index.php/resources/internal-resources/reports/quarterly-budget-implementation
  → year-folder HTML (all folders linked from the index; recent years first)
  → /download PDF children
  → archive bytes, fetch_records, documents
  → documents.meta.report_kind + year + quarter when the title prints them
  → stop. No normalize_load in v1.
```

**Why a second catalog source.** The live Budget Office source URL is the appropriation documents index. Mixing quarterly downloads onto that source would share discovery rules (`catalog_subdir_max` default 3; appropriation year-path regex) and risk the appropriation allowlist. A second seed keeps both trails auditable.

**Year-folder expansion.** Default `catalog_subdir_max=3` is too small: the index links every year from 2009 to the current year (18 folders on 2026-12-18). This source expands **all** year folders found on the index.

**Child download cap.** Default `catalog_discovery_max_children=50` is too small. A walk that stops at 50 would drop about 13 of the 63 unique `/download` URLs listed on 2026-12-18. This source must not apply that default. Either walk every listed same-origin `/download` with no child cap, or set a source-specific cap strictly greater than the live cross-year download count at run time. If a cap is used and the live count exceeds it, discovery must raise or continue; it must not silently drop files. Pacing is not a file cap.

**Title allowlist vs folder membership.** v1 archives every same-origin `/download` on a quarterly year folder. `report_kind`:

| `report_kind` | Title / path cue |
| --- | --- |
| `quarterly_bir` | “Budget Implementation Report” or `IMPLIMENTATION`, and a quarter cue (`Q1`, `First Quarter`, …) |
| `consolidated_bir` | consolidated / fourth-quarter-and-consolidated |
| `specialty_bir` | Unity Schools or another named specialty pack on this tree |
| `related_macro` | macroeconomics / financial analysis listed on the same year folder |
| `other_quarterly_folder` | any other PDF on the folder; still archived |

**2026 Q1 PDF (text layer, 52 pages, read 2026-12-18).** Cover, foreword, preface, contents. Tables include key assumptions, federation revenue performance, distributable federation revenue, FGN revenue inflows, and FGN expenditure and fiscal account. Amount columns on Table 3.9 are printed in ₦ billion, with budget, quarterly, prior-year quarter, current quarter, variance, and percent. Section 3.10.6 is narrative about MDA capital vote utilization. There is no appropriation `code` column to join to `budget_lines`.

**Appropriation path.** `catalog-load-budget` `budget` source stays on the budget-documents URL. Quarterly PDFs must fail `is_budget_appropriation_candidate`.

**Fetch posture.** TLS verify on. Pace. No login. `budgetoffice.gov.ng/robots.txt` returned 404 on 2026-12-18; still stay on public document URLs. Do not execute page JavaScript.

## 4. Data contracts / schemas

No new canonical finance table in v1.

**Source seed**

| field | value |
| --- | --- |
| name | Budget Office of the Federation — Quarterly Budget Implementation Reports |
| url | `https://budgetoffice.gov.ng/index.php/resources/internal-resources/reports/quarterly-budget-implementation` |
| jurisdiction | federal |
| category | budget |
| format | html |
| fetch_method | http |
| ingest_role | catalog |
| expected_cadence | 90 days |

Child `documents.meta`:

```json
{
  "discovery": {
    "catalog_url": "https://budgetoffice.gov.ng/index.php/resources/internal-resources/reports/quarterly-budget-implementation/2026-budget-implementation-reports",
    "parent_document_id": "uuid-of-year-page-or-index",
    "parent_fetch_id": "uuid",
    "kind": "budget_office_quarterly_year_page"
  },
  "report_kind": "quarterly_bir",
  "fiscal_year": 2026,
  "quarter": 1
}
```

`fiscal_year` and `quarter` are set only when the catalog title or download path prints them. Otherwise null. Do not guess a quarter from upload order.

Skip / log reasons for operators: `off_origin`, `not_download`, `http_error`, `empty_body`. Size is not a skip for archive.

A listed file can be refused by the portal. On 2026-12-27 the 2023 first, second and third quarter downloads redirected to the portal login page, and the 2022 third quarter download returned HTTP 404. The loader does not follow the login redirect. It records a failed fetch with `login_required`, `not_pdf`, `redirected_away`, `portal_error`, `too_many_redirects`, or one of the reasons above, archives nothing for that URL, and tries it again on the next run. On 2026-12-30 the whole portal returned its crash page with HTTP 200. An index that lists no year folders is therefore recorded as a failed fetch, `no_year_folders`. The licence note is signed. The seed still stays `proposed` until a maintainer records `approved_by` on the catalog entry.

Implementation adds a `docs/licences/` note for this public Budget Office tree.

Follow-up normalize contract (not built here): printed table rows only; unit as printed; dedicated table; provenance to page; never `budget_lines`.

## 5. Acceptance criteria (testable)

- [ ] Index fixture HTML yields year-folder URLs whose paths sit under `/quarterly-budget-implementation/` and are not limited to three folders. A fixture that lists 18 year folders discovers all 18.
- [ ] A discovery fixture whose year folders together list more than 50 same-origin `/download` URLs archives every listed file, including at least one download from a year other than the newest folder. The default cap of 50 must not drop a late or old file.
- [ ] 2026 year-folder fixture yields the Q1 and Q2 2026 `/download` URLs.
- [ ] 2025 year-folder fixture yields both implementation-report downloads and the macroeconomics analysis download.
- [ ] 2024 year-folder fixture yields quarterly reports plus consolidated and Unity Schools downloads.
- [ ] A misspelled `IMPLIMENTATION` title is still archived and tagged.
- [ ] Child fetch archives a PDF document with sha256, `fetch_records`, and `documents.meta.report_kind`.
- [ ] Re-fetch of the same URL is idempotent (no duplicate successful child work beyond content-hash document dedup).
- [ ] A PDF larger than 25 MiB is still archived on this path.
- [ ] `is_budget_appropriation_candidate("2026 Q1 Budget Implementation Report", quarterly_url)` is false.
- [ ] Existing `catalog-load-budget` appropriation tests still pass.
- [ ] Quarterly load writes zero `budget_lines`, zero `payments`, and zero `faac_allocations`.
- [ ] Off-origin hrefs are not fetched.
- [ ] CI uses fixture HTML only. No live network. TLS verify on. No GIFMIS URL.
- [ ] Lint, typecheck, and tests pass.

## 6. Risks & mitigations

- **Oversized consolidated PDFs** — archive with a long timeout; do not skip for size. Extract, if added later, may still gate.
- **Mistaking a BIR for an Appropriation Act** — separate source URL; appropriation candidate unchanged.
- **Irregular year slugs** — discover links from the index HTML; do not hardcode one slug template.
- **Default discovery caps** — this source expands all year folders and all listed downloads. A 50-child default is a spec failure for this source.
- **Narrative mistaken for a line amount** — v1 writes no finance rows.
- **Compromised third-party scripts on the portal HTML** — parse hrefs only; never fetch off-origin script URLs.
- **Public claim risk** — archive only. Do not publish the report’s conclusions as NaijaLedger findings. Stories still need human review.

## 7. Open questions

None blocking v1 archive.

Follow-ups: printed summary-table normalize (₦ billion aggregates, dedicated table); public document list on the source page after design review; chunked read for 300 MiB files if archive tooling needs it.
