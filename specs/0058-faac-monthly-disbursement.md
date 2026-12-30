# Spec 0058 — FAAC monthly disbursement PDFs → `faac_allocations`

- **Epic / Issue**: E2 / E5 / #197
- **Status**: In review
- **Author**: product-manager agent; aligned 2026-12-30 to the signed licence note
- **Needs human decision?**: no — founder signed `docs/licences/faac-monthly-disbursement.md` as `human:founder-2026-12-30`. v1 uses the public OAGF FAAC PDFs only. NBS catalog 156 stays off until written agreement. Table is `faac_allocations`. Public UI stays a later design review.

## 1. Problem

Federation Account Allocation Committee (FAAC) monthly disbursement files are public, but they are not in the source registry. Appropriation `budget_lines` and GovSpend `payments` cannot hold a monthly statutory transfer to a state or the FCT. Thirty-plus states have no usable procurement rows; FAAC is the public file that already names every state.

Derives from `SYSTEM_DESIGN.md` P1–P3 (preserve, provenance, no unverified claims) and `data-model.md` public-finance tables. Evidence: issue #197 bake-off (2026-10-01), re-probe 2026-12-17, and a further catalog check on 2026-12-18 (Europe/London). Column headers below were read from the OAGF `Disbursement-June-2026.pdf` text layer on 2026-12-18.

Signed publisher decision: `docs/licences/faac-monthly-disbursement.md` (signed `human:founder-2026-12-30`). Use the public OAGF FAAC disbursement PDFs. Leave NBS catalog 156 off until NBS gives written agreement. This spec does not invent a reuse licence.

This spec is separate from quarterly Budget Office reports (`specs/0059-quarterly-budget-implementation.md`). The two sources do not share a row shape, a natural key, or a publisher.

## 2. Scope & non-scope

- **In scope**
  - Seed one approved `ingest_role=catalog` source: the OAGF FAAC index. Use `fetch_method=http` and a monthly cadence.
  - Discover every paginated OAGF catalog page. Archive every fetched OAGF FAAC catalog page, including `https://oagf.gov.ng/publications/faac-report/` and `/publications/faac-report/page/N/`, plus same-origin Disbursement PDF bytes, with `fetch_records` and content-hash MinIO keys before parse.
  - Walk WordPress pagination (`/publications/faac-report/page/N/`) until a page has no further FAAC disbursement child. Do not stop at the default `catalog_discovery_max_children` of 50; this catalog listed 86 PDFs on 2026-12-17 and still listed 2019 months on page 8 on 2026-12-18.
  - Normalize **printed** Table I federation-tier rows, Table II Federal Government / FCT-Abuja rows, and Table III state rows from an OAGF PDF into dedicated `faac_allocations`.
  - Store amounts as integer kobo. A printed dash is null. Parentheses are a printed negative. Thousands separators are stripped before kobo conversion.
  - Provenance edge `subject_type=faac_allocation` to document, extraction, and page.
  - Idempotent reload. A revised OAGF PDF for the same natural key updates stored amounts and rewires provenance to the new document and extraction. Isolated DB first. Do not wipe `naijaledger_demo`.
  - Fixture tests from a committed fixture PDF or a frozen letter-spaced extract. No live network in CI.
- **Out of scope**
  - Writing FAAC rows as `payments`, `budget_lines`, tenders, awards, or contracts.
  - Table IV local-government council rows (printed, follow-up). Ecology detail tables after Table IV (follow-up).
  - Seeding or fetching NBS microdata catalog 156, including ZIP / PDF / XLSX children, until NBS gives written agreement (`docs/licences/faac-monthly-disbursement.md`).
  - Using NBS files as a v1 canonical mapper or archive path.
  - Ministry of Finance FAAC download pages until a real disbursement leaf appears.
  - GIFMIS, Open Treasury, `gifmis.gov.ng`, PFM login, or any bypass (#331).
  - Public FAAC pages, nav, or `GET /v1/faac-allocations` (design before frontend).
  - Inventing a missing month, a missing state, or a figure the table does not print.
  - Auto-publishing commentary, rankings, or “shortfall” claims.

## 3. Design

```text
OAGF catalog https://oagf.gov.ng/publications/faac-report/
  → archive catalog HTML (page 1 and /page/N/) with fetch_records + content-hash keys
  → paginate page/2 … last
  → child PDF under https://oagf.gov.ng/wp-content/uploads/…/Disbursement-*.pdf
  → archive PDF bytes → documents

archived OAGF PDF
  → table extract (Docling or frozen grids in tests)
  → collapse letter-spaced glyphs ("A BIA" → "ABIA")
  → read allocation month and share month from the printed table title
  → map Table I / II / III printed columns → NormalizedFaacAllocation
  → upsert faac_allocations + provenance_edges
```

**Source roles.** OAGF is the statutory publisher and the only v1 host. NBS states that FAAC data is “provided statutorily by OAGF, and reported by NBS.” Redistribution of NBS materials needs NBS written agreement. v1 does not seed or fetch catalog 156. A month OAGF no longer lists stays unloaded until a later signed decision.

**Month identity.** Catalog titles follow the **share** month (`Disbursement June, 2026`). The June 2026 sample PDF prints the **allocation** month as May 2026, shared in June 2026. The natural key uses the allocation year and month printed in the table title. If those months cannot be read, skip the document. Do not infer the allocation month from the filename.

**FCT.** Table III lists serial 1 Abia through 36 Zamfara. FCT-Abuja is printed on Table II (and again on the LGC summary). Load FCT from Table II. Do not invent an FCT row on Table III.

**Letter-spacing.** A naive text dump can split names. The mapper reassembles glyphs before matching a beneficiary. After reassembly, `beneficiary_name` keeps the printed letters (`ABIA` stays `ABIA`; do not rewrite to title case). A name that still cannot be read is skipped, not guessed.

**Catalog allowlist.** A child is in scope when the URL is same-origin on `oagf.gov.ng`, the path ends in `.pdf`, and the catalog title or filename contains `Disbursement`. Do not broaden `is_budget_appropriation_candidate`. Do not request `microdata.nigerianstat.gov.ng` or `nigerianstat.gov.ng`.

**Fetch posture.** TLS verify on. Pace requests. Same-origin only on the OAGF host. robots.txt on OAGF allows general crawl and disallows `/wp-admin/`. No login. No expired-TLS exception. Do not seed or fetch NBS catalog 156. Archive every fetched catalog HTML page before parse, matching the signed note `docs/licences/faac-monthly-disbursement.md`.

**Size.** FAAC PDFs observed so far are a few megabytes. Archive is not skipped for byte length. If a later FAAC file exceeds a new `faac_pdf_max_bytes` extract gate, archive still succeeds and extract records a skip.

**Reload.** Upsert on the natural key. If OAGF republishes a revised PDF for the same allocation month, overwrite the stored amount fields from the new extract and set `document_id` / page to the new document. The current `provenance_edges` row for that `faac_allocation` must cite the new `document_id` and the new `extraction_id`. Do not leave the previous extraction as current provenance.

## 4. Data contracts / schemas

New table `faac_allocations` (implementation PR also updates `docs/architecture/data-model.md`):

```text
faac_allocations(
  id uuid pk,
  allocation_year int not null,          -- printed "for the month of"
  allocation_month int not null CHECK (allocation_month BETWEEN 1 AND 12),
  share_year int null,                   -- printed "shared in"
  share_month int null CHECK (share_month IS NULL OR share_month BETWEEN 1 AND 12),
  table_id text not null CHECK (table_id IN ('I','II','III')),
  beneficiary_kind text not null CHECK (beneficiary_kind IN (
    'federation_tier','fgn_component','state','fct'
  )),
  beneficiary_name text not null,        -- printed letters after glyph reassembly
  serial_no int null,
  lga_count int null,                    -- Table III "No. of LGCs" when printed
  statutory_kobo bigint null,
  derivation_kobo bigint null,           -- Table III 13% derivation net
  gross_total_kobo bigint null,
  deduction_kobo bigint null,            -- Table II total deduction; signed if printed in parentheses
  net_statutory_kobo bigint null,
  vat_kobo bigint null,
  ecology_kobo bigint null,
  total_gross_kobo bigint null,
  total_net_kobo bigint null,
  currency text not null default 'NGN',
  jurisdiction text not null CHECK (jurisdiction IN ('federal','state','fct')),
  region text null,                      -- state or FCT name when the row is that place
  document_id uuid not null REFERENCES documents(id),
  page int null,
  created_at, updated_at,
  UNIQUE (allocation_year, allocation_month, table_id, beneficiary_kind, lower(beneficiary_name))
)
```

**Money parse (before `amount_to_kobo`).** `amount_to_kobo` uses `Decimal(str(amount))` and rejects a string that still contains a thousands comma or surrounding parentheses. The FAAC cell parser must therefore, in order:

1. Trim whitespace.
2. Treat a cell that is only `-` or blank as null. Do not store `0` for a dash.
3. If the remaining text is wrapped in parentheses, record a negative sign and strip the parentheses.
4. Strip thousands separators (`,`).
5. Pass the resulting plain decimal string (with optional leading `-`) to `amount_to_kobo`.
6. If the cell still cannot be parsed, skip the row with `amount_unreadable`. Do not invent a figure.

Printed naira on the June 2026 PDF use two decimal places.

```python
NormalizedFaacAllocation(
  allocation_year: int,
  allocation_month: int,
  share_year: int | None,
  share_month: int | None,
  table_id: Literal["I", "II", "III"],
  beneficiary_kind: Literal["federation_tier", "fgn_component", "state", "fct"],
  beneficiary_name: str,
  serial_no: int | None,
  lga_count: int | None,
  statutory_kobo: int | None,
  derivation_kobo: int | None,
  gross_total_kobo: int | None,
  deduction_kobo: int | None,
  net_statutory_kobo: int | None,
  vat_kobo: int | None,
  ecology_kobo: int | None,
  total_gross_kobo: int | None,
  total_net_kobo: int | None,
  jurisdiction: Literal["federal", "state", "fct"],
  region: str | None,
  page: int | None,
)
```

Unmapped printed columns stay unloaded. Do not fold an unmapped column into a mapped field. Fields that a table does not print stay null.

### Printed column → field map

Headers below are the June 2026 OAGF PDF. Match by printed header text after glyph reassembly, not by column index alone. If a later month changes a header so it no longer matches this map, skip that table with `table_missing` until `method_version` is bumped.

**Table I** — `Summary of Gross Revenue Allocation…`

| Printed column | Field | Notes |
| --- | --- | --- |
| S/n | `serial_no` | |
| Beneficiaries | `beneficiary_name` | `beneficiary_kind=federation_tier`. `jurisdiction=federal`. |
| Statutory | `statutory_kobo` | |
| Value Added Tax (VAT) | `vat_kobo` | A printed dash is null. |
| Total | `total_gross_kobo` | Printed Total is Statutory + VAT on this table. |

Load printed beneficiary rows, including `FGN (see Table II)`, `State (see Table III)`, `LGCs (see Table IV)`, `13% Derivation Fund`, and other printed deduction / transfer lines. Do not load the printed `TOTAL` row.

**Table II** — `Summary of Gross Revenue Allocation to FGN…`

| Printed column | Field | Notes |
| --- | --- | --- |
| S/n | `serial_no` | |
| Beneficiaries | `beneficiary_name` | Printed FGN component rows: `beneficiary_kind=fgn_component`, `jurisdiction=federal`. Printed `FCT-Abuja`: `beneficiary_kind=fct`, `jurisdiction=fct`, `region=FCT`. |
| Gross Statutory Allocation | `statutory_kobo` | |
| Total Deduction | `deduction_kobo` | Parentheses store a negative kobo value. |
| Net Statutory Allocation | `net_statutory_kobo` | |
| Value Added Tax | `vat_kobo` | |
| Total | `total_net_kobo` | Printed Total is Net Statutory Allocation + VAT on the June 2026 sample. |

Do not load the printed `Total` row as a component.

**Table III** — `Distribution of Revenue Allocation to State Governments…`

Printed column numbers on the June 2026 PDF:

| # | Printed column | Field |
| --- | --- | --- |
| 1 | S/n | `serial_no` |
| 2 | Beneficiaries | `beneficiary_name`; `beneficiary_kind=state`; `jurisdiction=state`; `region` = printed state name |
| 3 | No. of LGCs | `lga_count` |
| 4 | Statutory Allocation | `statutory_kobo` |
| 5 | 13% Share of Derivation (Net) | `derivation_kobo` |
| 6 | Gross Total | `gross_total_kobo` |
| 7 | External Debt | unloaded |
| 8 | Contractual Obligation (ISPO) | unloaded |
| 9 | Other Deductions | unloaded |
| 10 | Net Statutory Allocation | `net_statutory_kobo` |
| 11 | TOTAL Share of Ecology | `ecology_kobo` |
| 12 | Transfer of 50% Share of Ecology to NDDC/HYPPADEC | unloaded |
| 13 | Net Share of Ecology | unloaded |
| 14 | Gross VAT Allocation | `vat_kobo` |
| 15 | VAT Deduction | unloaded |
| 16 | Net VAT Allocation | unloaded |
| 17 | Total Gross Amount | `total_gross_kobo` |
| 18 | Total Net Amount | `total_net_kobo` |

Load the 36 state rows. Do not load the printed totals row as a state. `deduction_kobo` stays null on Table III; External Debt, ISPO, and Other Deductions stay unloaded rather than summed into that field.

**Sources to seed**

| name | url | format | ingest_role | fetch_method | expected_cadence | category | jurisdiction |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OAGF — FAAC monthly disbursement reports | `https://oagf.gov.ng/publications/faac-report/` | html | catalog | http | 30 days | budget | federal |

Do not seed NBS catalog 156. The signed licence note is `docs/licences/faac-monthly-disbursement.md`. Implementation follows that note. Do not invent a reuse licence. Enabling the OAGF source is a later implementation step; this spec refresh does not turn a source on.

**Skip reasons:** `month_unreadable`, `table_missing`, `beneficiary_unreadable`, `amount_unreadable`.

**Provenance.** Each loaded row has a `provenance_edges` record with `subject_type=faac_allocation`, `subject_id` of the allocation row, `document_id`, `extraction_id`, and `page` when known.

## 5. Acceptance criteria (testable)

- [ ] Catalog fixture HTML for OAGF page 1 yields at least one `Disbursement-*.pdf` URL; pagination fixture yields the next page URL.
- [ ] A pagination fixture archives every fetched OAGF FAAC catalog HTML page, including `/publications/faac-report/` and `/publications/faac-report/page/N/`, with `fetch_records` and content-hash keys, as well as the same-origin Disbursement PDFs.
- [ ] Discovery follows pagination until no further FAAC child; a 50-child default cap does not drop later months.
- [ ] Seeded FAAC source is OAGF only. It uses `fetch_method=http` and `expected_cadence` of 30 days. Catalog seed and fetch tests assert that NBS catalog 156 is absent and that no `microdata.nigerianstat.gov.ng` or `nigerianstat.gov.ng` URL is requested.
- [ ] NBS catalog 156 is not seeded, fetched, or archived in v1.
- [ ] `is_budget_appropriation_candidate` remains false for a FAAC disbursement title and URL.
- [ ] Implementation commits either the June 2026 OAGF PDF fixture or a frozen extract that still contains letter-spaced names. Tests do not depend on a live download.
- [ ] Frozen Table I grid yields the printed `FGN (see Table II)`, `State (see Table III)`, and `LGCs (see Table IV)` rows; Statutory, VAT, and Total map to `statutory_kobo`, `vat_kobo`, and `total_gross_kobo`.
- [ ] Frozen Table III grid yields Abia and Zamfara rows; printed names match after letter-space collapse; amounts are integer kobo; External Debt / ISPO / Other Deductions are not stored in `deduction_kobo`.
- [ ] Frozen Table II grid yields the FCT-Abuja row. Table III fixture does not invent an FCT row.
- [ ] A printed dash stores null, not zero. A thousands-separated cell such as `1,234.56` converts to kobo. A parenthetical deduction stores a negative kobo value.
- [ ] Allocation month comes from the printed table title, not from the share-month filename.
- [ ] Upsert on the natural key is idempotent. Reload does not duplicate rows.
- [ ] Reload of a revised OAGF PDF for the same natural key updates stored amounts and rewires `document_id` plus the provenance `document_id` and `extraction_id` to the new document and extraction.
- [ ] Each loaded row has a `provenance_edges` row with `subject_type=faac_allocation`, `document_id`, `extraction_id`, and `page` when known.
- [ ] Loader writes zero `payments` and zero `budget_lines` rows.
- [ ] Unreadable month or beneficiary skips with a recorded reason. No invented figure.
- [ ] Fetch tests use fixtures only. TLS verify stays on. No GIFMIS / Open Treasury / NBS catalog URL is requested.
- [ ] Lint, typecheck, and tests pass.

## 6. Risks & mitigations

- **Letter-spaced PDF text** — table extractor plus fixture that asserts Abia and Zamfara after collapse, while stored names keep printed letters.
- **Two loaders mapping the same PDF differently** — the printed-column map above is the contract; unmapped columns stay unloaded.
- **Mixing with payments** — dedicated table; loader tests assert `payments` count unchanged.
- **Share month vs allocation month** — key on printed allocation month; skip if unread.
- **NBS redistribution terms** — v1 seeds and fetches OAGF only. NBS catalog 156 stays off until written agreement. Canonical rows never mix NBS bytes into `faac_allocations`.
- **Catalog HTML weight / pagination** — raise the child cap for this source; pace GETs.
- **Table layout drift across years** — skip unrecognized headers; bump `method_version` when the mapper widens.
- **Stale provenance after a revised PDF** — reload rewires the current edge to the new document and extraction.
- **Public claim risk** — this spec loads archive records only. Any later public page shows printed figures with provenance, not accusations. Stories still need `review_decisions`.

## 7. Open questions

None blocking v1.

Follow-ups (not this spec): Table IV LGC rows; NBS catalog 156 after written agreement; public FAAC journey after founder design review; LGA ecology tables; Table III deduction sub-columns.
