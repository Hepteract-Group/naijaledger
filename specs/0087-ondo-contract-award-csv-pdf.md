# Spec 0087 — Ondo contract-award CSV and PDF loader

- **Epic / Issue**: E4 / E5 / #201
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: yes — licence gate only. Only the founder signs `docs/licences` records. Later implementation must not seed, approve, or enable `https://bpp.on.gov.ng/` until a founder-signed record for that source is on `main`. Mapping, allowlist, and the CSV header facts below stay closed.

## 1. Problem

Ondo has no usable live Open Contracting Data Standard (OCDS) leaf in the source registry. `https://eprocurement.on.gov.ng/` timed out again on 2026-12-30 (connect timeout, 8 s). The Bureau of Public Procurement still publishes award CSVs and PDFs on `https://bpp.on.gov.ng/`. Explore has no Ondo award rows because no loader reads those files.

Derives from `docs/architecture/SYSTEM_DESIGN.md` P1 (archive before parse), P2 (provenance), and P3 (no unverified public claims), plus `docs/architecture/data-model.md` public-finance tables. Evidence: issue #201 probes (2026-10-01 and 2026-12-11) and a fresh read on 2026-12-30 (Europe/London).

This spec answers the ticket question: **do the CSV headers include contractor, amount, and ministry?** Yes. On the 2019 file the published headers are `CONTRACTORS' NAMES`, `CONTRACT PRICE`, and `PROCUREMENT ENTITY/CONTACT PERSON/PHONE`. Other CSVs use the same three logical fields under slightly different published spellings (tables below). No field in this spec was invented.

## 2. Scope & non-scope

- **In scope**
  - Later implementation may seed `https://bpp.on.gov.ng/` as an `ingest_role=catalog` source only after a founder-signed `docs/licences` record for that source is on `main`. Until that record is on `main`, later implementation must not seed, approve, or enable that URL. This spec PR does not seed, approve, or enable that source.
  - Discover same-origin award CSV and award PDF children. Allowlist by filename and by the explicit PDF URLs in §3. Ignore registration forms, vendor lists, threshold PDFs, and the OCDS-format request PDF.
  - Prefer CSV files. Use the April 2026 health PDF as the current-year PDF fixture. Include the SUBEB April 2026 PDF because the site menu links it and the `Contract-Awards` media search misses it.
  - Map published columns → OCDS release package → `normalize_ocds_document` → `load_normalized_release(identity="legacy")`.
  - Store amounts as integer kobo. Unparseable amounts stay null.
  - Provenance to the archived file, extraction, and PDF page or CSV row region.
  - Idempotent reload. Fixture tests with no live network. CI fixtures keep the published headers and the named malformed-price and date cells, and replace contact-person names, phone numbers, and street addresses with synthetic values. Each fixture states its source and licence. Do not commit the unredacted 2019 CSV or the award PDFs.
  - Quote the published reuse sentence in this spec. Do not treat an agent-written `docs/licences` file as signed.
- **Out of scope**
  - Fetching `eprocurement.on.gov.ng` until that host answers. No retry loop against the timed-out host.
  - Seeding `https://ondobppaocds.azurewebsites.net/` (already retired).
  - HTML award tables on pages such as `/2021-contract-awards/` (follow-up if CSV/PDF coverage is not enough).
  - Vendor registration CSVs and registration-form PDFs.
  - OCR of image-only PDFs in v1 (the request-form PDF has no text layer; it is not an award list).
  - Public claim publication, Explore UI changes, and graph writes in this spec PR.
  - Enabling a source, writing live Memgraph, or touching `naijaledger_demo`.
  - Agent-written or agent-signed `docs/licences` records. Only the founder signs those files.
  - Seeding, approving, or enabling `https://bpp.on.gov.ng/` before a founder-signed licence record for that source is on `main`.
  - Inventing OCIDs, ministries, contractors, or amounts the file does not print.

## 3. Design

```text
catalog https://bpp.on.gov.ng/
  → same-origin children: homepage / menu links, award HTML index pages as
    link indexes only, and WP media search
    https://bpp.on.gov.ng/wp-json/wp/v2/media?search=Contract-Awards
    plus search=awards so the SUBEB PDF is not missed
  → allowlist CSV/PDF filenames
  → archive bytes + sha256 + fetch_records  (P1)
  → CSV: stdlib csv reader, header-based map
     PDF: table extract (Docling or frozen grids in tests)
  → ondo_award_rows_to_ocds_package
  → normalize + load (identity=legacy)
```

**Fetch posture.** TLS verify on. Same-origin only (`bpp.on.gov.ng`). `robots.txt` allows `/` and disallows `/wp-admin/`. No login. Pace requests. Do not call `eprocurement.on.gov.ng`.

**Licence gate.** The Bureau E-PPS Open Contracting Data Standard (OCDS) publication policy at `https://bpp.on.gov.ng/e-pps-ocds-publication-policy/` printed, on 2026-12-30, the sentence `data is accessible for wide re-use`. Quoting that sentence here is fine. It is not a signed licence record. No separate terms or privacy page was found (`/privacy-policy/`, `/terms/`, `/disclaimer/` returned 404). Only the founder signs `docs/licences` records. Agents must not write or sign that file. An agent-written file is not signed, even if it quotes the reuse sentence. Later implementation must not seed, approve, or enable `https://bpp.on.gov.ng/` until a founder-signed `docs/licences` record for that source is on `main`. Do not use `approved_by=human:issue-201` or any agent signature to turn the source on. Fixture tests may run without that record. Live fetch, catalog seed, and source approval may not.

**Why `search=Contract-Awards` is not enough.** On 2026-12-30 that query returned `X-WP-Total: 13`. One of the 13 is not an award list (`REQUEST-FOR-CONTRACT-AWARDS-INFORMATION-IN-OPEN-CONTRACTING-DATA-STANDARDS-OCDS-FORMAT.pdf`, image-only). The SUBEB PDF `Gov-April-Contracts-Awards-by-SUBEB.pdf` appears under `search=awards` (`X-WP-Total: 14`) and on the homepage menu. `search=CSV` also returns `2020-ODSG-Contract.csv`, which is an award CSV with a readable header. `search=CSV` also returns vendor-list CSVs; those stay off the allowlist.

### 3.1 Media search `Contract-Awards` (13 files, 2026-12-30)

| Filename | Kind | Rows / pages on 2026-12-30 | v1 action |
| --- | --- | --- | --- |
| `Contract-Awards-in-Health-April-2026.pdf` | PDF 1.7 | 8 award rows, 3 pages | Load |
| `2020-ODSG-Contract-Awards3.csv` | CSV | 8 | Load |
| `18-CONTRACT-AWARDS-IN-JUNE-2022-2022-06-23.csv` | CSV | 1 | Load |
| `16-CONTRACT-AWARDS-IN-MARCH-2022-2022-06-23.csv` | CSV | 3 | Load |
| `17-CONTRACT-AWARDS-IN-APRIL-2022-2022-06-23.csv` | CSV | 1 | Load |
| `15-CONTRACT-AWARDS-IN-NOVEMBER-2021-2022-06-23.csv` | CSV | 4 | Load |
| `14-2021-Contract-Awards-to-SMEs-2022-06-23.csv` | CSV | 25 | Load |
| `7-2019-Contract-Awards-2022-03-04.csv` | CSV | 97 | Load (header fixture) |
| `14-2021-Contract-Awards-to-SMEs-2022-03-04.csv` | CSV | 25 | Load; bytes identical to the 2022-06-23 SME file (`sha256` prefix `29729812f1c7fce4`) |
| `13-CONTRACT-AWARDS-AND-PROJECTS-EXECUTION-UNDER-COVID-19-BUDGET-2.csv-2022-03-04.csv` | CSV | 3 | Load |
| `11-CONTRACT-AWARDS-AND-PROJECTS-EXECUTION-UNDER-COVID-19-BUDGET-2022-03-04.csv` | CSV | 5 | Load |
| `9-CONTRACT-AWARDS-BY-ODSG-IN-2021-2022-03-04.csv` | CSV | 9 | Load |
| `REQUEST-FOR-CONTRACT-AWARDS-INFORMATION-IN-OPEN-CONTRACTING-DATA-STANDARDS-OCDS-FORMAT.pdf` | PDF, image-only | — | Ignore |

### 3.2 Extra allowlisted files missed by that search

| URL | Why it is in scope |
| --- | --- |
| `https://bpp.on.gov.ng/wp-content/uploads/2026/04/Gov-April-Contracts-Awards-by-SUBEB.pdf` | Ticket names the education-board PDF. Menu link. 6 pages, serials 1–81. |
| `https://bpp.on.gov.ng/wp-content/uploads/2022/08/2020-ODSG-Contract.csv` | Award CSV found by `search=CSV`. Header includes job title, contract price, contractor, procurement entity. 19 data rows. |

### 3.3 Ignore list (filename / URL)

- Any filename containing `Registration-Form`, `REGISTERED-VENDORS`, `Vendor-List`, `Approved-Threshold`, `REQUEST-FOR-CONTRACT-AWARDS`.
- `/registered-awards/` (HTTP 200; no award table on 2026-12-30).
- `Goods.pdf`, `Works.pdf`.
- Off-origin law PDFs on `bvm.jbj.mybluehost.me`.

A later media hit whose filename contains `CONTRACT-AWARD` or `Contract-Awards` and ends in `.csv` or `.pdf` may load only after the header/table matches a required-column set in §4. Unknown headers → skip the file, do not guess columns.

### 3.4 CSV header read (required by #201)

File read: `https://bpp.on.gov.ng/wp-content/uploads/2022/03/7-2019-Contract-Awards-2022-03-04.csv`  
HTTP 200, `text/csv`, 29,633 bytes, UTF-8 with or without BOM, comma-separated, 10 columns, 97 data rows. Read with `utf-8-sig`. The 30 Dec 2026 cache of this file starts with `S/NO` and has no BOM.

Published header, exact spelling:

```text
S/NO,JOB TITLE,JOB LOCATION,CONTRACT PRICE,DATE OF AWARD,DURATION,CONTRACTORS' NAMES,ADDRESSES,DESCRIPTION OF JOB,PROCUREMENT ENTITY/CONTACT PERSON/PHONE
```

Example published row 1 (contact phone omitted here): job title `CONSTRUCTION OF FLYOVER ACROSS SAGAMU - BENIN EXPRESSWAY`, location `ORE`, contract price `5,047,246,197.78`, date `7/1/2019`, contractor cell `"CRANEBURG NIG LTD "` including the published quotes and trailing space, procurement entity cell begins `MINISTRY OF WORKS & INFRASTRUCTURES`.

That file **does** include contractor, amount, and ministry/procuring-entity columns.

### 3.5 Other published CSV headers (do not collapse these into the 2019 names)

| File | Published header |
| --- | --- |
| `2020-ODSG-Contract-Awards3.csv` | `S/N,Job Title,Job Location/Full Address,Contract Price,Date of Award,Duration,Contractor Name & Full Address,Description of Job,Procurement Entity/Contact Person/Phone` |
| `2020-ODSG-Contract.csv` | `S/N,Job Title,Job Location/Full Address, Contract Price ,Date of Award,Duration,Contractor Name & Full Address,Description of Job,Procurement Entity/Contact Person/Phone` plus five empty trailing header cells |
| June 2022 / March 2022 / April 2022 / November 2021 / 2021 ODSG CSVs | `SN,PROJECT TITLE,JOB LOCATION/FULL ADDRESS,CONTRACT PRICE   N,DATE OF AWARD,DURATION,CONTRACTOR NAME AN FULL ADDRESS,DESCRIPTION OF JOB,PROCUREMENT ENTITY/CONTACT PERSON/PHONE` |
| SME 2021 CSVs | `S/N,JOB TITLE,JOB LOCATION/FULL ADDRESS,CONTRACT PRICE,DATE OF AWARD,DURATION,CONTRACTOR NAME AND FULL ADDRESS,DESCRITION OF JOB,PROCUREMENT ENTITY/CONTACT PERSON/PHONE,` (trailing empty column; `DESCRITION` is the published spelling) |
| COVID-budget CSVs | `S/N,Job Title,Job Location/Full Address,Contract Price,Date of Award,Duration,Contractor Name & Full Address,Description of Job,Procurement Entity/Contact Person/Phone,` |

Header matching is case-insensitive after trim and whitespace collapse. Keep the published typo aliases (`CONTRACTOR NAME AN FULL ADDRESS`, `DESCRITION OF JOB`). Do not rewrite publisher headers in stored extracts.

On files that combine contractor name and address in one cell, store that whole cell as the supplier name. Do not invent a split. On the 2019 file, `CONTRACTORS' NAMES` maps to supplier and `ADDRESSES` goes to release meta only.

The procurement-entity cell often also prints a contact person and phone. Store the published cell as the buyer name. Do not invent a ministry string by stripping the contact. Public drill-down of contact phones stays under the existing #232 gate; this loader is store-only.

### 3.6 PDF columns read 2026-12-30

Health PDF title line: `CONTRACT AWARDS BY ODSG IN APRIL 2026`. Text-layer headers (line breaks collapsed):

`SN | PROJECT TITLE/DESCRIPTION | JOB LOCATION/FULL ADDRESS | CONTRACT PRICE N | DATE OF AWARD | DURATION | CONTRACTOR NAME, FULL ADDRESS & PHONE NUMBER | BRIEF DESCRIPTION OF JOB | PROCUREMENT ENTITY/CONTACT PERSON/PHONE`

Example: essential commodities, `53,240,933.75`, `15/04/2026`, Meditrust Nigeria Limited. Matches the 2026-10-01 ticket note.

SUBEB PDF title line: `ONDO STATE UNIVERSAL BASIC EDUCATION BOARD (JANUARY - MARCH 2026)`. Headers:

`SN | PROJECT TITLE/DESCRIPTION | JOB LOCATION/FULL ADDRESS | CONTRACT PRICE N | DATE OF AWARD | DURATION | CONTRACTOR NAME, FULL ADDRESS & PHONE NUMBER | BRIEF DESCRIPTION OF JOB | PROCUREMENT ENTITY/CONTACT PERSON/PHONE`

Example: classroom construction, `67,063,667.35`, `13/04/2026`, ABIMLAW NIG LTD.

v1 PDF path uses table extract. If required headers cannot be read, skip the document. Do not fall back to OCR in this ticket.

### 3.7 Amounts, dates, identity

- A well-formed naira cell is optional `₦` or `N`, then digits with standard thousands groups of three, and at most two decimal places. Parse that cell with the existing `parse_naira_amount` after trim. Thousands separators are stripped. Then `amount_to_kobo`. `5,047,246,197.78` naira → `504724619778` kobo.
- Reject any other grouping. Store a null amount. Keep the raw string. Do not repair it. The later Ondo mapper must reject an ill-grouped cell before calling `parse_naira_amount`. Named reject fixtures: `15,757,878,54.80` (2019 CSV row 5) and `25,327,70.79` (2019 CSV row 22, `RENOVATION OF 6 CLASSROOMS`). Current `parse_naira_amount` accepts those strings and returns `1575787854.8` and `2532770.79`. The rows still load.
- Fail closed (amount null, row still loads) for published malformed price `469,296,632.93k` (2021 CSV). The current parser already returns null for that string. Do not repair it.
- Current `parse_portal_date` does not accept ordinal, month-only, or dotted Ondo date forms. Slash dates `15/04/2026`, `23/4/2026`, `13/5/2020`, and `7/1/2019` already parse. The Ondo mapper must still parse the published forms below, without guessing a missing day or month:
  - ordinal dates, case-insensitively, including `7TH JANUARY, 2019`, `1ST JULY 2019`, `28TH JANUARY 2019`, and `25th March 2021`
  - dotted dates `19.01.2021` stores `2021-01-19`, and `01.06.2022` stores `2022-06-01`
  - slash dates `15/04/2026`, `23/4/2026`, `13/5/2020`
  - slash and dotted dates are day/month/year (publisher also prints `13/5/2020` and `23RD MARCH, 2020`)
- Both SME CSVs print `25th March 2021` on all 25 data rows. That form must store `2021-03-25`.
- `MARCH, 2019` has no day → `award_date` null. Do not invent `2019-03-01`.
- No publisher OCID, contract number, or OCDS id appears in these files. Synthetic OCID: `ocds-nl-on-{sha256(title|amount_raw|contractor|award_date|source_filename)[:16]}`. Include `source_filename` so two published lists do not silently merge. Byte-identical SME files still collapse at document hash. The prefix uses Ondo’s repo code `ON`.
- `nlStateCode=ON`. Ondo in `engine/src/naijaledger/geo/nigeria_states.json` is `ON`. `normalize_state_code("ON")` stores `ON`. `OD` is not a repo state code and `normalize_state_code("OD")` returns null. Fiscal year from a parsed award date when present.
- Duration, location, description, and the 2019 address cell go to release meta. They are not invented into amount or title.

Reload upserts on that OCID. A second load of the same fixture must not add tenders.

## 4. Data contracts / schemas

Implementation (not this spec PR):

- Seed: `SourceCreate` name `Ondo State Bureau of Public Procurement — award files`, jurisdiction `state`, region `Ondo`, category `procurement`, url `https://bpp.on.gov.ng/`, `fetch_method=http`, `format=html`, `ingest_role=catalog`. Later implementation must not insert this seed, must not set `approved_by` for it, and must not enable it, until a founder-signed `docs/licences` record for that source is on `main`. This spec PR does not insert the seed.
- Adapter id: `ondo-award-csv-pdf`. Catalog-load source key `ondo`. Formats `csv` and `pdf`.
- Converter: `ondo_award_rows_to_ocds_package`. Method version `ondo-award-csv-pdf-1`.
- Required logical fields: `title`, `amount`, `contractor`, `entity`. Missing required header → no releases from that file.
- Output: OCDS release package consumed by the existing normalizer. `identity="legacy"` (no OCP Ondo bulk in spec 0041). Each release stamps `tender.nlStateCode` as `ON`. The stored `tenders.state_code` must be `ON`.
- Provenance: every loaded tender/award cites `document_id`, `extraction_id`, and page (PDF) or row index (CSV). Each loaded tender and award has a `provenance_edge` with those fields.
- CI fixtures: keep published headers and the named malformed-price and date cells. Replace contact-person names, phone numbers, and street addresses with synthetic values. State source and licence on the fixture. Do not commit the unredacted 2019 CSV or the award PDFs.
- CLI: `naijaledger-catalog-load --source ondo` plus a `make catalog-load-ondo` target. Load summary: inserted, updated, skipped.
- Startup registry: add the source only in a later implementation PR, and only after a founder-signed `docs/licences` record for that source is on `main`. Not in this spec PR.
- Licence record: only the founder writes and signs it. This spec quotes the reuse sentence in §3. Agents must not create, edit, or sign `docs/licences/ondo-bpp-awards.md` or any other licence file for this source. Presence of an unsigned or agent-written file does not authorise seed, approval, or enable.

CSV column map (version `ondo-award-csv-pdf-1`):

| Logical | Header aliases (normalized) |
| --- | --- |
| title | `job title`, `project title`, `project title/description` |
| amount | `contract price`, `contract price n` |
| contractor | `contractors' names`, `contractor name & full address`, `contractor name and full address`, `contractor name an full address`, `contractor name, full address & phone number` |
| entity | `procurement entity/contact person/phone` |
| award_date | `date of award` |
| location | `job location`, `job location/full address` |
| duration | `duration` |
| description | `description of job`, `descrition of job`, `brief description of job` |
| address | `addresses` (2019 CSV only) |
| serial | `s/no`, `s/n`, `sn` (not part of the OCID) |

## 5. Acceptance criteria (testable)

These criteria bind the **implementation** PR. This spec PR only has to make them concrete.

- [ ] Spec records the 2019 CSV header from the live file, including contractor, amount, and procurement-entity columns.
- [ ] Allowlist unit test accepts the §3.1 / §3.2 award filenames and rejects a registration-form PDF, a vendor-list CSV, and the OCDS request PDF.
- [ ] Fixture test loads at least two rows from a redacted copy of `7-2019-Contract-Awards-2022-03-04.csv` that keeps the published header. Stored amounts are kobo (`5,047,246,197.78` → `504724619778`).
- [ ] Re-load of that fixture does not duplicate tenders.
- [ ] Fixtures of published prices `15,757,878,54.80` and `25,327,70.79` each store a null amount and keep that raw string. The later mapper rejects those cells even though current `parse_naira_amount` returns `1575787854.8` and `2532770.79`. Price `469,296,632.93k` also stores a null amount.
- [ ] Loaded Ondo tenders store `state_code` `ON`. A release stamped `nlStateCode=OD` would store a null `state_code` and is not allowed.
- [ ] Date `MARCH, 2019` stores a null award date. Date `7TH JANUARY, 2019` stores `2019-01-07`. Date `25th March 2021` stores `2021-03-25`. Ordinal dates parse case-insensitively.
- [ ] Published dotted date `19.01.2021` stores `2021-01-19`. Published dotted date `01.06.2022` stores `2022-06-01`.
- [ ] Health-PDF fixture (frozen table or redacted extract) yields the Meditrust row with amount kobo `5324093375` and award date `2026-04-15`.
- [ ] Each loaded tender and award has a `provenance_edge` with `document_id`, `extraction_id`, and PDF page or CSV row index.
- [ ] CI fixtures keep published headers and the named malformed-price and date cells, replace contact-person names, phone numbers, and street addresses with synthetic values, and state source and licence. The unredacted 2019 CSV and the award PDFs are not committed.
- [ ] Loader and discovery tests never request `eprocurement.on.gov.ng`.
- [ ] Unit tests use fixtures. No live network in CI.
- [ ] Until a founder-signed `docs/licences` record for `https://bpp.on.gov.ng/` is on `main`, the implementation PR does not seed that URL, does not set `approved_by` for it, and does not enable it. An agent-written licence file does not satisfy this gate. `approved_by=human:issue-201` is not a signed licence record.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| `Contract-Awards` media search misses 2026 SUBEB PDF and `2020-ODSG-Contract.csv` | Also search `awards` / `CSV`, read homepage menu links, and pin the SUBEB URL |
| Registration or request PDFs parsed as awards | Filename ignore list; required award headers |
| Header spelling drift (`AN` vs `AND`, extra spaces, trailing empty columns) | Alias table in §4; skip file if required headers missing |
| Malformed naira strings | Reject any grouping other than thousands of three, including `15,757,878,54.80` and `25,327,70.79`, even though current `parse_naira_amount` accepts those strings. Null amount for `469,296,632.93k`. Keep the raw string. Never repair |
| Unredacted publisher fixtures committed | CI fixtures redact contact names, phones, and street addresses. Do not commit the unredacted 2019 CSV or the award PDFs |
| SME ordinal date `25th March 2021` left null | Parse ordinal dates case-insensitively, including that SME form |
| Dotted dates such as `19.01.2021` left null | Parse dotted day/month/year dates. `19.01.2021` stores `2021-01-19`. `01.06.2022` stores `2022-06-01` |
| Combined contractor+address or entity+phone cells | Store published cell; do not invent a split |
| Contact phones in published cells | Store with the source row; public display stays behind #232 |
| Duplicate SME uploads | Document sha256 dedup; OCID includes filename for non-identical lists |
| Dead eprocurement host | Catalog is `bpp.on.gov.ng` only; no fetch of the timed-out host |
| PDF table extract merges wrapped rows | Fail closed / skip row when required cells missing; fixture uses frozen grids in unit tests |
| Ondo stamped as `OD` instead of repo code `ON` | Stamp `nlStateCode=ON` so `normalize_state_code` stores `state_code` `ON` |
| Source seeded, approved, or enabled with no founder-signed licence note | Later implementation must not seed, approve, or enable until that signed record is on `main` |
| Agent writes or signs a licence file, or treats a quoted reuse sentence as a signature | Only the founder signs. Quote the sentence in this spec. Do not treat an agent-written file as signed |

## 7. Open questions

- **Licence gate (blocking, founder only).** Only the founder may sign a `docs/licences` record for `https://bpp.on.gov.ng/`. Until that signed note is on `main`, later implementation must not seed, approve, or enable that source. Quoting `data is accessible for wide re-use` in this spec does not sign the record. Mapping, allowlist, and the CSV header facts in this spec stay as written.

The ticket question on CSV headers is closed by §3.4. HTML award pages, OCR, and the live OCDS host remain follow-ups, not v1 blockers.
