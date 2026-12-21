# Spec 0066 — Federal Appropriation stored-amount fixes

- **Epic / Issue**: E4/E5 / #348 #349 #350 #351 #352
- **Status**: Draft
- **Author**: agent
- **Needs human decision?**: no — founder choices of 21 Dec 2026 are recorded below; remaining issue questions are answered as design rules in this spec
- **Successor to**: mapping gaps left by `specs/0037-appropriation-budget-lines.md` and `specs/0056-printed-budget-amounts.md`

## 1. Problem

Federal `budget_lines.allocated_amount` values cannot be checked against the archived Appropriation PDFs, and no stored year sum is safe to show as Budget allocated.

A read-only check of the demo store on 19 Dec 2026 found five defects together:

1. Many stored amounts are 1,000 times the naira figure printed on the page (#348).
2. The printed LINE ITEM is often stored as the office name, and `description` is blank (#349).
3. Parent headings, TOTAL rows, and child lines are stored together, so adding every stored line counts the same printed money more than once (#350).
4. A v2 reload left v1 rows in place, because a changed synthetic code or office name inserts a new natural key (#351).
5. Bill lines and Act lines for the same year, and both 2025 Act PDFs, sit in the same stored year set (#352).

Amounts are stored in kobo. Display naira is that integer divided by 100. Spec 0037 converts printed naira with `amount_to_kobo`. Spec 0056 recovered skipped printed figures and MDA title offices. Neither spec stops these five defects.

Wale decided on 18 Dec 2026 to leave Budget allocated blank until the stored amounts are checked. He decided on 21 Dec 2026:

- For 2025, the authoritative PDF is the 2025 Appropriation Act, not the Appropriation Act as passed. Keep the as-passed PDF stored for comparison if it is already archived, and keep it out of any year sum.
- When Budget allocated is later shown, it counts the printed Appropriation Act total. Line rows are for drill-down only, after the mapper is fixed. Budget allocated stays blank until the stored amounts are fixed.
- For 2024 and 2026, do not invent a new Act-versus-bill rule beyond spec 0037, which already prefers Act.

This spec is the contract for the later mapper and reload work. It does not implement the mapper, reload a database, delete archived PDFs or fetch records, or publish a national total.

Proof used for the defect facts: GitHub issues #348–#352, and the 19 Dec 2026 stored-amount notes. Sample pages were also read as images: 2024 Act PDF pages 32, 632, 636, and 637; 2025 Act PDF page 732. The 19 Dec 2026 notes also record 2026 Act PDF page 32 STATE HOUSE as a 1× sample, and 2026 Act PDF page 930 DMO `EXPENDITURE` as a 1,000× sample. Stored `page` is the PDF page index, starting at 1. It is not always the printed footer.

## 2. Scope & non-scope

- **In scope**
  - Scale rule from a printed appropriation amount to stored kobo, including a real thousands header and a false `000` match.
  - Column map: printed MDA as agency, printed LINE ITEM or PROJECT NAME as description, printed CODE as code.
  - Row class for leaf, parent, and TOTAL rows, and the drill-down rule that those rows are not extra money.
  - Reload identity that survives a mapper-version change, and leftover-row handling that keeps provenance.
  - Authoritative document for each loaded federal year, including the 2025 choice.
  - Recorded scale, headers, row class, and document role, so a later check does not re-read every cell.
  - Testable acceptance criteria for the later implementation.
- **Out of scope**
  - Implementing the mapper or load path in this spec PR.
  - Reloading `naijaledger_demo` or any other database in this spec PR.
  - Deleting archived PDFs, fetch records, or documents.
  - Publishing Budget allocated, a year sum, or a cleaned national total.
  - Analytics UI work, except the rule that Budget allocated stays blank and, when later shown, is the printed Act total.
  - State budgets, payments, OCR Pass 2, and a public national-total API.
  - Dividing the current stored sums by 1,000, or dropping TOTAL, bill, or blank-description rows from today's table and publishing the remainder.
  - Deleting party rows whose names are leftover line-item labels.

## 3. Design

```text
Archived Appropriation PDF
  → classify document role for its fiscal year
  → if comparison-only: keep the PDF; do not write canonical year lines; a later comparison load may write document_role=comparison rows
  → if authoritative Act: Docling tables
  → find CODE / LINE ITEM / AMOUNT header, or CODE / PROJECT NAME / TYPE / AMOUNT header
  → map MDA title → agency, LINE ITEM or PROJECT NAME → description, CODE → code
  → scale only from the amount-column header
  → classify leaf | parent | total
  → upsert on source-row identity
  → mark earlier rows for that same document superseded
```

`method_version` for the later mapper is `budget-office-appropriation-3`.

### 3.1 Amount scale (#348)

Printed sample headers say `AMOUNT` or `ACT AMOUNT`. They do not say that the figures are in thousands. Sample pages store displayed naira equal to the printed naira on some rows and 1,000 times that figure on others. One page can hold both scales.

The live mapper multiplies by 1,000 when the joined header text contains `000` or `thousand`. That joined-header match is a plausible cause only. The 19 Dec 2026 notes did not confirm the trigger page by page. Some inflated 2026 Act pages have printed MDA codes that do not contain `000`, and some 1× pages do have codes that contain `000`. MDA codes such as `0220001001` and `0111001001` remain examples of why scale must ignore non-amount cells. Spec 0056 already finds the column-header row after an MDA title. Scale must not use the title row, and must not use any column except the amount header. Page-level Docling confirmation belongs in the later implementation log.

Rule:

1. Read the amount-column header cell only.
2. Scale `1_000` only when that cell names a thousands unit: `thousand`, `₦'000`, `'000`, or a header whose amount token is `000`.
3. Scale `1_000_000` only when that cell names a million unit.
4. Otherwise scale `1`. The printed figure is naira. Convert with `amount_to_kobo`.
5. `000` in an MDA code, a LINE ITEM, a year banner, or any non-amount header does not change the scale.
6. Do not rescale today's stored table in place. A later reload remaps from the PDF.

The six archived federal PDFs in the 19 Dec 2026 load print naira under `AMOUNT` / `ACT AMOUNT` on the sample pages. This spec records no real thousands header on those sample pages. The existing fixture `Amount (₦'000)` remains the thousands test. If a later extract finds an amount header that names thousands, that table uses scale `1_000`.

Do not treat a missing `×100` conversion, or a `100×` mismatch, as this defect. Those patterns were rare in the 19 Dec 2026 check.

The later implementation logs, for each mapped table: document id, page, detected amount header, scale applied, and line count. It also stores that scale on the row and on the extraction payload. Issue #170 asked for the unit on the row; this spec requires it.

Confirming the exact Docling header cell that fired on each inflated page is an implementation check. It does not block this spec. The rule above does not depend on that cell-by-cell confirmation.

### 3.2 Agency, description, and code (#349)

On the sample Act pages the printed columns are:

| Printed place | Stored field |
| --- | --- |
| MDA title row, organisation name | agency (`parties.canonical_name`) |
| `LINE ITEM` | `description` |
| `PROJECT NAME` on a project block | `description` |
| `CODE` | `code` when the cell is a printed code |
| `AMOUNT` / `ACT AMOUNT` | `allocated_amount` in kobo |

The MDA title row is not a line item. `EXPENDITURE`, `PERSONNEL COST`, `OVERHEAD COST`, and `TOTAL ALLOCATION` are line items. They are descriptions. They are not agencies.

If the header row is `CODE | LINE ITEM | AMOUNT`, there is no agency column on the item rows. The office comes from the MDA title above that header, as spec 0056 already requires. The default `Federal Government of Nigeria` is used only when the table prints no organisation name.

The cited sample pages also print a project block after the line-item table. On 2024 Act PDF pages 632 and 637, and on 2025 Act PDF page 732, that block prints `CODE | PROJECT NAME | TYPE | AMOUNT`. Map printed MDA as agency, `PROJECT NAME` as description, project `CODE` as code, and `AMOUNT` as allocated amount. `TYPE` (`NEW` / `ONGOING`) is not the description. A mapper that only reads `LINE ITEM` must not skip or mis-store those printed project rows.

Do not fill a blank description by copying the current agency name. The current agency name is often the line item.

A line-item label must not be upserted as an agency. Existing party rows with those names stay. This spec does not delete them.

Bill-details tables that print `MDA` keep the spec 0056 office rule: store the printed MDA name, not a personnel `0`.

The later implementation logs agency header, description header, and blank-description count. Confirming the exact Docling cells used on each sample table is an implementation check. The printed columns above are the contract.

### 3.3 Parent, TOTAL, and leaf rows (#350)

Store parent and TOTAL rows. Do not drop them. A reader checking a page needs the printed heading and the printed total, and provenance stays on the source page.

Classify every mapped row:

| Class | Printed examples on the sample pages |
| --- | --- |
| `leaf` | `21010101 SALARY`, `22020301 OFFICE STATIONERIES / COMPUTER CONSUMABLES`, a project line with an ERGP code and no later code that extends it |
| `parent` | `EXPENDITURE`, `PERSONNEL COST`, `OVERHEAD COST`, `CAPITAL EXPENDITURE`, `2101 SALARY`, `210101 SALARIES AND WAGES`, `2202 OVERHEAD COST`, `230101 PURCHASE OF FIXED ASSETS` |
| `total` | `TOTAL PERSONNEL`, `TOTAL OVERHEAD`, `TOTAL RECURRENT`, `TOTAL CAPITAL`, `TOTAL ALLOCATION` |

A row whose LINE ITEM starts with `TOTAL` is `total`. A heading is `parent` when its printed code is a prefix of a later printed code in the same MDA block, not only when the code is one of `2`, `21`, `22`, `23`, or `2301`. On 2024 Act PDF page 636, `2101 SALARY`, `210101 SALARIES AND WAGES`, and `21010101 SALARY` all print `845,131,167`. The nested salary headings are parents of the longer code. On 2024 Act PDF page 637, `230101 PURCHASE OF FIXED ASSETS - GENERAL` includes the later `23010108`, `23010112`, and `23010114` amounts. An item whose printed code is not a prefix of a later code in that MDA block, and that is not a TOTAL row, is `leaf`. An ERGP project code is `leaf` unless a later code in the same MDA block extends it. When the class is unclear, store the row, set class `unclassified`, and keep it out of any line sum.

On 2025 Act PDF page 732 the page prints NBET `EXPENDITURE`, `CAPITAL EXPENDITURE`, `TOTAL CAPITAL`, and `TOTAL ALLOCATION` all as `858,693,153,585`. Drill-down may show those labels. It must not present four copies of that printed total as four separate amounts of extra money.

On 2026 Act PDF pages 930–931, and on 2024 Act PDF pages 636–637, DMO `EXPENDITURE` includes the child personnel, overhead, and debt lines. Drill-down shows the parent and the children as a table. It does not add the parent amount to the child amounts. Nested salary or capital headings in the same MDA block follow the same rule: do not add `210101 SALARIES AND WAGES` to `21010101 SALARY`, and do not add `230101 PURCHASE OF FIXED ASSETS` to the later furniture, vehicle, and printer lines that sum to it.

Budget allocated, when it is later shown, is the printed total on the year's authoritative Appropriation Act, with document and page provenance. It is not a sum of stored lines, leaf lines, MDA totals, or parent totals plus children. This spec does not name that printed figure, and it does not publish it. If the Act prints no single total that can be cited, Budget allocated stays blank.

Until the stored amounts are fixed, Budget allocated stays blank. Specs 0060 and 0063 keep that blank. Line rows are for drill-down only, and only after the mapper is fixed. A later public figure uses the printed Act total in this section, not the earlier 0060/0063 wording that a later check could restore a sum of stored lines.

### 3.4 Reload identity and leftover rows (#351)

The current natural key is `(fiscal_year, agency_id, code, jurisdiction)`. `_stable_synthetic_code` hashes agency, description, and amount. A mapper fix changes those inputs, so a reload inserts a new row and leaves the old row.

Source-row identity for an appropriation line:

`(document_id, page, printed_mda_title, printed_code or empty, line_item or project_name, occurrence_index)`

`printed_mda_title` is the organisation name printed on the MDA title row. `line_item or project_name` is the printed `LINE ITEM`, or the printed `PROJECT NAME` on a project block. The cited sample pages print more than one MDA, and those MDAs reuse `CODE` `2` and `LINE ITEM` `EXPENDITURE` (2024 Act PDF pages 636–637; 2025 Act PDF page 732). `occurrence_index` is 0 for the first row with that printed MDA, page, code, and line item or project name, then 1, and so on. The identity does not include mapper version, synthetic code, the currently stored agency name, or amount. Today's stored office is often the line item, so the stored agency name is not a stable key. The printed MDA title is stable.

On reload of one authoritative document:

1. Treat current rows linked by provenance only to that `document_id` as earlier rows of that document. The first post-fix reload does not require those leftover rows to already carry `source_row_key` or the other new meta keys. A leftover row may have a blank `description` and the line-item text in the stored office name.
2. A leftover linked to both an authoritative document and a comparison document is not an earlier canonical row of the Act. The 19 Dec 2026 check found 55,987 lines linked to two documents, including 55,208 lines linked to both 2025 Act PDFs. Do not update that leftover in place as the canonical Act row. Do not mark it `superseded` on the Act remap. Mark it `document_role=comparison`, keep `status=active`, keep both provenance edges, and keep the comparison PDF archived. Write the remapped Act row as a separate canonical row. Comparison amounts stay on the comparison row, or are rewritten later from the archived comparison PDF.
3. Map the new rows.
4. Match an existing row by source-row identity when that leftover already has `source_row_key`.
5. On the first post-fix reload, if no `source_row_key` match exists and exactly one leftover linked only to this document already holds the remapped natural key `(fiscal_year, agency_id, code, jurisdiction)`, update that leftover in place and write `source_row_key`. Do not use this fallback for a leftover linked to both an authoritative document and a comparison document.
6. Update that row in place when a match exists.
7. Insert only when no match exists.
8. Mark unmatched earlier rows linked only to that same document `superseded`.
9. Keep superseded rows, their provenance edges, the source PDF, and the fetch record.
10. Exclude superseded rows from default budget-line lists and from any allocated sum.

Do not hard-delete `budget_lines` as the lasting fix. Do not delete archived PDFs or fetch records. A one-off manual delete in the demo database is not the fix.

A later reload of the 2026 Act must not leave both the v1 and v2 copies of the page 930 `EXPENDITURE` amount.

The display `code` may stay a printed code or a synthetic code. Reload identity does not use that display code when the printed code is missing.

### 3.5 Authoritative document (#352)

Spec 0037 prefers an Appropriation Act over a proposal or bill. The demo load did not follow that preference. This spec keeps that prefer-Act rule for 2024 and 2026. It does not add a new 2024 or 2026 Act-versus-bill rule.

| Year | Authoritative document | Comparison-only, if already archived |
| --- | --- | --- |
| 2024 | 2024 Appropriation Act | 2024 Appropriation Bill |
| 2025 | 2025 Appropriation Act | 2025 Appropriation Act as passed |
| 2026 | 2026 Appropriation Act details | 2026 Appropriation Bill details |

Canonical `budget_lines` for a year come only from that year's authoritative document. Comparison-only PDFs stay stored. They stay out of any year sum. They do not upsert into the canonical natural key, because that key has no document id and a bill amount would overwrite an Act amount.

The 2026 bill DMO total `15,912,269,247,310` and the 2026 Act DMO total `15,812,269,247,310` must not both sit in the 2026 allocated set used for a sum.

The later fix marks already stored bill and as-passed leftovers `document_role=comparison` even when those comparison PDFs are not remapped. An Act remap alone does not visit bill-only leftovers, because those leftovers are not earlier rows of the Act. Until that mark is written, unmarked leftovers stay out of the canonical year set and out of default `GET /v1/budget-lines`. Comparison leftovers keep `status=active` so they stay readable as comparison rows. They are not marked `superseded` merely because they came from a bill or as-passed PDF. `superseded` is the mark for an unmatched earlier row linked only to the same document after a remap. A leftover linked to both documents follows the dual-link rule in §3.4. Comparison rows stay linked to their source document. They are excluded from the canonical year set.

A later load of a comparison document may write `document_role=comparison` rows. It does not write canonical year lines. A later comparison read may open the comparison PDF or those comparison rows by id and provenance. This spec does not build that comparison UI.

### 3.6 What later work must not do

- Do not publish today's year sum, or any remainder after dropping outliers.
- Do not divide every stored amount by 1,000.
- Do not wipe a database to hide leftover rows.
- Do not delete archived PDFs or fetch records.
- Do not show Budget allocated until the stored amounts are fixed and the printed Act total can be cited.

## 4. Data contracts / schemas

`NormalizedBudgetLine` gains:

```python
row_class: Literal["leaf", "parent", "total", "unclassified"]
unit_scale: Literal[1, 1000, 1_000_000]
amount_header: str
source_document_id: UUID
source_row_key: str
document_role: Literal["authoritative", "comparison"]
```

`budget_lines.meta` stores:

| Key | Value |
| --- | --- |
| `unit_scale` | `1`, `1000`, or `1000000` |
| `amount_header` | detected amount-column header text |
| `row_class` | `leaf`, `parent`, `total`, or `unclassified` |
| `source_document_id` | authoritative or comparison document |
| `source_row_key` | identity in §3.4 |
| `document_role` | `authoritative` or `comparison` |
| `status` | `active` or `superseded` |
| `mapper_version` | `budget-office-appropriation-3` after the later fix |

Extraction payload stores `fiscal_year`, `line_count`, `skipped_rows`, and a per-table list of page, amount header, scale, agency header, description header, leaf count, parent count, and TOTAL count.

Canonical year set: `status=active`, `document_role=authoritative`, `jurisdiction=federal`. The public list `GET /v1/budget-lines` uses that set by default. Comparison and superseded rows stay readable by id (`GET /v1/budget-lines/{id}`) and by provenance. Any later allocated read also uses the canonical year set, and still must not sum those lines for Budget allocated.

Natural key `(fiscal_year, agency_id, code, jurisdiction)` stays. Uniqueness of that key applies only among rows with `status=active` and `document_role=authoritative`. A superseded row, or a comparison row, may keep the same year, agency, code, and jurisdiction without blocking the active canonical row. Reload matching uses `source_row_key` first when that key is present, so a changed synthetic code does not insert a second active row. On the first post-fix reload, if a leftover linked only to that document already holds the remapped natural key, update that leftover in place when it is the only such earlier row with that key, write `source_row_key` and the new meta, and mark any extra copies `superseded`. Do not update a dual-linked leftover in place as the canonical Act row. Do not fail the reload, and do not overwrite without that rule. Canonical year-set reads also require `document_role=authoritative`, so an unmarked leftover is not returned as a canonical line.

Printed naira `N` stores `allocated_amount = N * 100` when `unit_scale=1`. Sample checks:

| Source | Printed naira | Stored kobo after the fix |
| --- | ---: | ---: |
| 2024 Act PDF page 636, DMO `EXPENDITURE` | 8,272,658,252,119 | 827,265,825,211,900 |
| 2024 Act PDF page 632, `TOTAL ALLOCATION` | 184,210,111,530 | 18,421,011,153,000 |
| 2025 Act PDF page 732, NBET `TOTAL ALLOCATION` | 858,693,153,585 | 85,869,315,358,500 |
| 2026 Act PDF page 930, DMO `EXPENDITURE` | 15,812,269,247,310 | 1,581,226,924,731,000 |
| 2026 Act PDF page 32, STATE HOUSE HQTRS total | 43,191,309,690 | 4,319,130,969,000 |
| Fixture `Amount (₦'000)`, cell `100` | 100 thousand naira | 10,000,000 |

## 5. Acceptance criteria (testable)

These criteria bind the later implementation. This spec PR does not change mapper code or stored rows.

- [ ] A grid whose amount header is `AMOUNT` stores printed naira as kobo with scale `1`, including when an MDA title code contains `000`.
- [ ] A grid whose amount header is `Amount (₦'000)` still stores `100` as `10_000_000` kobo.
- [ ] Sample fixture rows for 2024 Act page 636 DMO `EXPENDITURE`, 2024 Act page 632 `TOTAL ALLOCATION`, 2025 Act page 732 NBET `TOTAL ALLOCATION`, and 2026 Act page 930 DMO `EXPENDITURE` store the printed naira figures in the table above, not 1,000 times those figures.
- [ ] The 2026 Act page 32 STATE HOUSE HQTRS 1× sample stays at the printed naira amount `43,191,309,690` after remap.
- [ ] Those sample rows store the printed LINE ITEM in `description` and the printed MDA in the agency name.
- [ ] A project-block fixture from 2024 Act page 637 or 2025 Act page 732 stores `PROJECT NAME` in `description`, the project `CODE` in `code`, and the printed MDA in the agency name.
- [ ] `EXPENDITURE` and `TOTAL ALLOCATION` are not stored as agency names.
- [ ] Parent and TOTAL rows on the 2025 Act page 732 fixture are stored with `row_class` `parent` or `total`, and a drill-down fixture does not treat the four NBET labels as four extra amounts.
- [ ] A 2024 Act pages 636–637 fixture does not add DMO `EXPENDITURE` to the child lines that sum to it.
- [ ] The same 2024 Act pages 636–637 fixture classifies nested salary or capital headings such as `210101 SALARIES AND WAGES` and `230101 PURCHASE OF FIXED ASSETS` as `parent`, and a drill-down fixture does not add those headings to the child lines that sum to them.
- [ ] Budget allocated is not computed by summing stored lines. When a later change shows it, the value is the printed total on the authoritative Act, with page provenance. Until stored amounts are fixed, the value stays blank.
- [ ] Reloading a fixture document updates the same source row when the mapper version, synthetic code, or office name changes, and marks unmatched earlier rows from that document `superseded`.
- [ ] Two MDAs on one fixture page that both print `CODE` `2` and `LINE ITEM` `EXPENDITURE` keep separate `source_row_key` values, because the printed MDA title is part of the identity.
- [ ] The first post-fix reload of a fixture document finds leftover rows by provenance `document_id` even when those leftovers have no `source_row_key`, then marks unmatched leftovers linked only to that document `superseded`.
- [ ] On that first reload, if a leftover linked only to that document already holds the remapped natural key, the reload updates that leftover in place instead of inserting a second active canonical row.
- [ ] A leftover linked to both an authoritative Act and a comparison PDF is marked `document_role=comparison`, is not updated in place as the canonical Act row, and keeps both provenance edges.
- [ ] After remap, an active canonical row can be stored when a superseded leftover already holds the same `(fiscal_year, agency_id, code, jurisdiction)`.
- [ ] After that reload, the 2026 Act page 930 `EXPENDITURE` sample is not two active rows, one per mapper version.
- [ ] Default `GET /v1/budget-lines` returns only `status=active`, `document_role=authoritative`, `jurisdiction=federal` rows. A comparison or superseded row remains readable by id and provenance.
- [ ] Superseded rows keep provenance to document, fetch, and page. Archived PDFs and fetch records are not deleted.
- [ ] 2025 canonical lines come from the 2025 Appropriation Act. The 2025 Appropriation Act as passed stays archived and stays out of the 2025 year set. Already stored as-passed lines are `document_role=comparison`, including when only the 2025 Act is remapped.
- [ ] 2024 and 2026 canonical lines come from the Act documents named in §3.5. Bill lines are not added to those year sets. Already stored bill lines are `document_role=comparison`, including when only the Act is remapped.
- [ ] The 2026 bill DMO total and the 2026 Act DMO total are not both in the 2026 allocated set used for a sum.
- [ ] Each mapped row stores `unit_scale`, `amount_header`, `row_class`, `source_row_key`, `document_role`, and `status`.
- [ ] Lint, typecheck, and tests pass on the later implementation, using an isolated database. This spec PR changes no mapper and reloads no database.

## 6. Risks & mitigations

- **False thousands scale.** An MDA code containing `000` must not scale the table. Read only the amount header.
- **In-place divide by 1,000.** Some rows already match at `1×`. Remap from the PDF.
- **Copying agency into description.** The stored agency is often the line item. Remap from the printed columns.
- **Dropping TOTAL rows.** That would lose printed page figures. Store them, classify them, and keep them out of any line sum.
- **Hard-deleting leftover rows.** Provenance and the evidentiary trail would break. Mark superseded and keep the PDF and fetch record.
- **Bill amount overwriting Act amount.** Canonical loads write only the authoritative document.
- **Publishing a remainder.** Today's stored sums mix all five defects. Leave Budget allocated blank.
- **Unclassified hierarchy.** Keep the row, do not invent a class, and keep it out of any line sum.
- **Negative surplus rows.** The 19 Dec 2026 check found negative allocated amounts, including printed surplus or deficit figures. A later allocated read must not treat those rows as extra appropriation. Classification of those rows can follow in the implementation if the sample pages print them; do not invent a sign.

## 7. Open questions

None blocking. Design answers for the questions that were open on the issues:

| Issue | Question | Answer in this spec |
| --- | --- | --- |
| #348 | Which Docling header text caused the 1,000× scale on each inflated table? | Not required to settle the rule. Scale uses only the amount-column header. Implementation logs that header. |
| #348 | Do any of the six archived PDFs print a real thousands header? | Sample pages print naira under `AMOUNT` / `ACT AMOUNT`. No real thousands header is recorded on those samples. The `Amount (₦'000)` fixture remains the thousands test. |
| #349 | Which Docling header cells were treated as agency and description on the sample tables? | Contract: MDA title is agency, `LINE ITEM` or `PROJECT NAME` is description, `CODE` is code. Implementation confirms Docling cells against that contract. |
| #350 | Store parent and TOTAL rows, or not store them? | Store them, classify them, use them for drill-down, and keep them out of any line sum. Budget allocated is the printed Act total. |
| #351 | Delete leftover rows, or keep and mark superseded? | Keep and mark superseded. Do not delete PDFs or fetch records. |
| #351 | What identity survives a synthetic-code or office-name change? | `(document_id, page, printed_mda_title, printed_code or empty, line_item or project_name, occurrence_index)`. |
| #352 | Keep bill lines stored, excluded from the year sum, or not loaded? | Keep the bill PDFs. Do not write bill lines into the canonical year set. Already stored bill lines stay linked to their source, are marked `document_role=comparison`, and stay out of any year sum. A later comparison load may write comparison rows. |
| #352 | For 2024 and 2026, is the Act authoritative beyond spec 0037? | No new rule. Spec 0037 prefers Act. Canonical 2024 lines come from the 2024 Appropriation Act. Canonical 2026 lines come from the 2026 Appropriation Act details. |

Founder answers already recorded: 2025 authoritative PDF is the 2025 Appropriation Act; keep the as-passed PDF for comparison and out of any year sum; Budget allocated, when later shown, is the printed Appropriation Act total; line rows are drill-down only after the mapper is fixed; Budget allocated stays blank until the stored amounts are fixed.
