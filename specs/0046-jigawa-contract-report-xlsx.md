# Spec 0046 — Jigawa contract-report XLSX → finance load

- **Epic / Issue**: E4/E5 / #193
- **Status**: Implemented
- **Author**: agent (NAI-45)
- **Needs human decision?**: no — spreadsheet chosen as first format (issue preference).

## 1. Problem

Jigawa Due Process publishes award reports under
`https://dueprocess.jigawastate.gov.ng/contracts` → `/storage/contracts/reports/`.
Bake-off #186 saw `.xlsx` and `.pdf`. Catalog discovery archives children; no row
normalizer exists. Issue #193 still has `needs-info` on whether the spreadsheet
has amount/contractor/ministry — **resolved by live sample 2026-12-11**.

Live probe 2026-12-11 Europe/London (Q2 2026 Health & Basic Education XLSX):

- Sheet 0 `General Info` = template guide (skip).
- Data sheet e.g. `2nd Quater 2026 award by Ed & H` with header row:

  `Name of Procuring Entity | Project Title | Project Description | Project Approval Year | … | Award Date | Contract No. | Duration | Award Amount | Name of Contractors/ Suppliers | Address… | STATUS`

- Example: Min of Health / Supply of Hospital Equipment at Hadejia General Hospital… /
  Contract `JEC/9/2026/VOL.I/6` / Award Amount `9155055.79` /
  AA Aljazzeera Import & Export Services Ltd — matches July PDF sample amount.

## 2. Scope & non-scope

- **In scope**
  - Prefer `.xlsx` children (issue design note). PDF reports deferred.
  - Header-based column map; skip guide sheets and section banner rows.
  - Map → OCDS package → load; idempotent on Contract No. (or hash fallback).
  - Fixture ≥2 rows; CLI + startup registry.
- **Out of scope**
  - Staff login areas.
  - PDF quarterly report path (follow-up if XLSX disappears).
  - Other states.

## 3. Design

```text
fetch Jigawa catalog → discover .xlsx under /storage/contracts/reports/
  → openpyxl read (data_only)
  → for each sheet with required headers:
       jigawa_award_rows_to_ocds_package
  → normalize + load (identity=legacy)
```

Column map (version `jigawa-contract-xlsx-1`):

| Logical | Header aliases |
| --- | --- |
| entity | name of procuring entity |
| title | project title |
| description | project description |
| year | project approval year |
| award_date | award date |
| contract_no | contract no. / contract no |
| amount | award amount |
| contractor | name of contractors/ suppliers / name of contractors |

Idempotent OCID: `ocds-nl-ji-{slug(contract_no)}` when Contract No. present;
else `ocds-nl-ji-{sha256(entity|title|amount|contractor|date)[:16]}`.

Unparseable amounts → null. Never invent fields (address stored in release meta
only when present).

## 4. Data contracts / schemas

- Adapter: `jigawa-contract-xlsx` on catalog URL, `formats={"xlsx"}`, `load_kind=ocds`.
- `nlStateCode=JI`; fiscal year from approval year or award date.

## 5. Acceptance criteria (testable)

- [x] Spec chooses XLSX first and names columns (this document).
- [x] Fixture workbook loads ≥2 award rows with non-null OCIDs.
- [x] Re-load does not duplicate tenders.
- [x] Guide / banner rows skipped; required-header miss → no releases.
- [x] CLI / make + startup registry entry.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Repeated header blocks mid-sheet | Re-detect header rows; skip non-data |
| Typos in sheet titles (`Quater`) | Do not key off sheet name; use headers |
| Amounts without commas | `parse_naira_amount` + plain float path |

## 7. Open questions

None blocking. PDF twin files remain archived but not normalized until a follow-up.
`needs-info` on #193 can close: columns confirmed from live XLSX.
