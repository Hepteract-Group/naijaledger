# Spec 0058 — FAAC monthly disbursement PDFs → `faac_allocations`

- **Epic / Issue**: E2 / E5 / #197
- **Status**: In review
- **Author**: product-manager agent
- **Needs human decision?**: no — table choice, source hosts, and not-a-payment rule are set below. Public UI stays a later design review.

## 1. Problem

Federation Account Allocation Committee (FAAC) monthly disbursement files are public, but they are not in the source registry. Appropriation `budget_lines` and GovSpend `payments` cannot hold a monthly statutory transfer to a state or the FCT. Thirty-plus states have no usable procurement rows; FAAC is the public file that already names every state.

Derives from `SYSTEM_DESIGN.md` P1–P3 (preserve, provenance, no unverified claims) and `data-model.md` public-finance tables. Evidence: issue #197 bake-off (2026-10-01), re-probe 2026-12-17, and a further catalog check on 2026-12-18 (Europe/London).

This spec is separate from quarterly Budget Office reports (`specs/0059-quarterly-budget-implementation.md`). The two sources do not share a row shape, a natural key, or a publisher.

## 2. Scope & non-scope

- **In scope**
  - Seed two approved `ingest_role=catalog` sources: OAGF FAAC index (primary) and NBS microdata catalog 156 (lawful mirror / structured republish).
  - Discover every paginated OAGF catalog page and every NBS catalog download. Archive child PDF / ZIP / XLSX bytes with `fetch_records` and content-hash MinIO keys before parse.
  - Walk WordPress pagination (`/publications/faac-report/page/N/`) until a page has no further FAAC disbursement child. Do not stop at the default `catalog_discovery_max_children` of 50; this catalog listed 86 PDFs on 2026-12-17 and still listed 2019 months on page 8 on 2026-12-18.
  - Normalize **printed** Table I federation-tier rows, Table II Federal Government / FCT-Abuja rows, and Table III state rows from an OAGF PDF into dedicated `faac_allocations`.
  - Store amounts as integer kobo. A printed dash is null. Parentheses are a printed negative.
  - Provenance edge `subject_type=faac_allocation` to document, extraction, and page.
  - Idempotent reload. Isolated DB first. Do not wipe `naijaledger_demo`.
  - Fixture tests from frozen table grids (or a committed fixture PDF). No live network in CI.
- **Out of scope**
  - Writing FAAC rows as `payments`, `budget_lines`, tenders, awards, or contracts.
  - Table IV local-government council rows (printed, follow-up). Ecology detail tables after Table IV (follow-up).
  - NBS XLSX as the v1 canonical mapper (archive the files; map later).
  - Ministry of Finance FAAC download pages until a real disbursement leaf appears.
  - GIFMIS, Open Treasury, `gifmis.gov.ng`, PFM login, or any bypass (#331).
  - Public FAAC pages, nav, or `GET /v1/faac-allocations` (design before frontend).
  - Inventing a missing month, a missing state, or a figure the table does not print.
  - Auto-publishing commentary, rankings, or “shortfall” claims.

## 3. Design

```text
OAGF catalog https://oagf.gov.ng/publications/faac-report/
  → paginate page/2 … last
  → child PDF under https://oagf.gov.ng/wp-content/uploads/…/Disbursement-*.pdf
  → archive → documents

NBS catalog https://microdata.nigerianstat.gov.ng/index.php/catalog/156
  → ZIP / PDF / XLSX children
  → archive only in v1

archived OAGF PDF
  → table extract (Docling or frozen grids in tests)
  → collapse letter-spaced glyphs ("A BIA" → "ABIA")
  → read allocation month and share month from the printed table title
  → map Table I / II / III → NormalizedFaacAllocation
  → upsert faac_allocations + provenance_edges
```

**Source roles.** OAGF is the statutory publisher. NBS states that FAAC data is “provided statutorily by OAGF, and reported by NBS.” When both hosts have the same allocation month, canonical rows come from the OAGF PDF. NBS bytes stay archived for a later structured mapper and for a month OAGF no longer lists.

**Month identity.** Catalog titles follow the **share** month (`Disbursement June, 2026`). The June 2026 sample PDF prints the **allocation** month as May 2026, shared in June 2026. The natural key uses the allocation year and month printed in the table title. If those months cannot be read, skip the document. Do not infer the allocation month from the filename.

**FCT.** Table III lists serial 1 Abia through 36 Zamfara. FCT-Abuja is printed on Table II (and again on the LGC summary). Load FCT from Table II. Do not invent an FCT row on Table III.

**Letter-spacing.** A naive text dump splits names. The mapper reassembles glyphs before matching a beneficiary. A name that still cannot be read is skipped, not guessed.

**Catalog allowlist.** A child is in scope when the URL path ends in `.pdf` and the catalog title or filename contains `Disbursement` (OAGF), or when the NBS catalog lists a FAAC disbursement ZIP/PDF/XLSX. Do not broaden `is_budget_appropriation_candidate`.

**Fetch posture.** TLS verify on. Pace requests. Same-origin only. robots.txt on OAGF allows general crawl and disallows `/wp-admin/`. No login. No expired-TLS exception.

**Size.** FAAC PDFs observed so far are a few megabytes. Do not reuse `budget_pdf_max_bytes` as a silent skip for archive. If a later FAAC file exceeds a new `faac_pdf_max_bytes` extract gate, archive still succeeds and extract records a skip.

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
  beneficiary_name text not null,        -- printed name, not rewritten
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

Money conversion: printed naira with optional thousands separators and two decimal places → `amount_to_kobo` (kobo). A cell that is only `-` or blank → null. Do not store `0` for a dash.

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

**Table I (sample columns on the June 2026 share PDF):** Beneficiaries; Statutory; Value Added Tax (VAT); Total. Load printed beneficiary rows (FGN, State, LGCs, 13% Derivation Fund, and other printed deduction / transfer lines). `beneficiary_kind=federation_tier`. `jurisdiction=federal`.

**Table II:** S/n; Beneficiaries; Gross Statutory Allocation; Total Deduction; Net Statutory Allocation; Value Added Tax; Total. Load printed FGN component rows. The printed `FCT-Abuja` row uses `beneficiary_kind=fct`, `jurisdiction=fct`, `region=FCT`.

**Table III:** S/n; Beneficiaries; No. of LGCs; Statutory Allocation; 13% Share of Derivation (Net); Gross Total; External Debt; Contractual Obligation (ISPO); Other Deductions; Net Statutory Allocation; ecology columns; Gross VAT; VAT Deduction; Net VAT; Total Gross Amount; Total Net Amount. Load the 36 state rows. `beneficiary_kind=state`. `jurisdiction=state`. `region` is the printed state name. Do not load the printed Total row as a state.

v1 stores the headline printed amounts named on `NormalizedFaacAllocation`. On Table III, `ecology_kobo` is the printed **TOTAL Share of Ecology** cell. External-debt, ISPO, other-deduction, ecology-transfer, net-ecology, and VAT-deduction sub-columns stay unloaded rather than folded into another field.

**Sources to seed**

| name | url | format | ingest_role | category | jurisdiction |
| --- | --- | --- | --- | --- | --- |
| OAGF — FAAC monthly disbursement reports | `https://oagf.gov.ng/publications/faac-report/` | html | catalog | budget | federal |
| NBS — FAAC disbursement microdata | `https://microdata.nigerianstat.gov.ng/index.php/catalog/156` | html | catalog | budget | federal |

Implementation adds a `docs/licences/` note: public download, no login, licence phrase as read (or “no reuse-licence phrase found”).

**Skip reasons:** `month_unreadable`, `table_missing`, `beneficiary_unreadable`, `amount_unreadable`, `not_oagf_primary`.

## 5. Acceptance criteria (testable)

- [ ] Catalog fixture HTML for OAGF page 1 yields at least one `Disbursement-*.pdf` URL; pagination fixture yields the next page URL.
- [ ] Discovery follows pagination until no further FAAC child; a 50-child default cap does not drop later months.
- [ ] NBS catalog fixture yields at least one FAAC ZIP or XLSX URL; those children archive and do not write `faac_allocations` in v1.
- [ ] `is_budget_appropriation_candidate` remains false for a FAAC disbursement title and URL.
- [ ] Frozen Table III grid yields Abia and Zamfara rows; printed names match after letter-space collapse; amounts are integer kobo.
- [ ] Frozen Table II grid yields the FCT-Abuja row. Table III fixture does not invent an FCT row.
- [ ] A printed dash stores null, not zero. A parenthetical deduction stores a negative kobo value.
- [ ] Allocation month comes from the printed table title, not from the share-month filename.
- [ ] Upsert on the natural key is idempotent. Reload does not duplicate rows.
- [ ] Each loaded row has a `provenance_edges` row with `subject_type=faac_allocation`, `document_id`, and `page` when known.
- [ ] Loader writes zero `payments` and zero `budget_lines` rows.
- [ ] Unreadable month or beneficiary skips with a recorded reason. No invented figure.
- [ ] Fetch tests use fixtures only. TLS verify stays on. No GIFMIS / Open Treasury URL is requested.
- [ ] Lint, typecheck, and tests pass.

## 6. Risks & mitigations

- **Letter-spaced PDF text** — table extractor plus fixture that asserts `Abia` and `Zamfara`.
- **Mixing with payments** — dedicated table; loader tests assert `payments` count unchanged.
- **Share month vs allocation month** — key on printed allocation month; skip if unread.
- **NBS and OAGF double-count** — v1 canonical load is OAGF-only; NBS is archive.
- **Catalog HTML weight / pagination** — raise the child cap for this source; pace GETs.
- **Table layout drift across years** — skip unrecognized headers; bump `method_version` when the mapper widens.
- **Public claim risk** — this spec loads archive records only. Any later public page shows printed figures with provenance, not accusations. Stories still need `review_decisions`.

## 7. Open questions

None blocking v1.

Follow-ups (not this spec): Table IV LGC rows; NBS XLSX mapper; public FAAC journey after founder design review; LGA ecology tables.
