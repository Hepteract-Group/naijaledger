# Spec 0045 — Lagos award-register PDF → finance load

- **Epic / Issue**: E4/E5 / #192
- **Status**: Implemented
- **Author**: agent (NAI-45)
- **Needs human decision?**: no

## 1. Problem

Lagos PPA publishes monthly award registers as PDFs linked from
`https://www.lagosppa.gov.ng/registered-awards/`. Catalog link-discovery
(`specs/0008-catalog-link-discovery.md`) already archives children. There is no
row normalizer, so Explore has no Lagos awards.

Live probe 2026-12-11 Europe/London: `AWARD-REGISTER-NOVEMBER-2025.pdf` (13 pp,
`%PDF-1.7`) has Docling tables with headers
`SN | MDA | PROJECT DESCRIPTION | AMOUNT | CONTRACTOR | CONTRACT DURATION | CLASS | DATE OF REGISTRATION OF LETTER OF AWARD IN PPA`.
Example row: LASCPA / tyre repairs / ₦14,854,000 / YASNIC GLOBAL LIMITED /
11/03/2025 — matches July audit + bake-off #186.

## 2. Scope & non-scope

- **In scope**
  - Allowlist child filenames matching `AWARD-REGISTER` (case-insensitive).
  - Map PDF table rows → OCDS release package → `load_normalized_release`.
  - Stable synthetic OCID from hash of (MDA, project, amount, contractor, date).
  - Provenance via document + extraction; page when Docling supplies it.
  - Fixture/table test ≥2 rows; idempotent re-load.
  - Ops CLI + startup registry opt-in (`naijaledger-catalog-load --source lagos`).
- **Out of scope**
  - Other Lagos downloads (manuals, annual reports).
  - HTML-only awards pages.
  - Inventing OCIDs from the portal (none published) beyond the documented hash.

## 3. Design

```text
fetch Lagos catalog HTML → discover AWARD-REGISTER-*.pdf children
  → for each archived PDF:
       Docling tables (or frozen row fixture in tests)
       → lagos_award_rows_to_ocds_package
       → normalize_ocds_document → load_normalized_release(identity=legacy)
```

Column map (version `lagos-award-register-1`):

| Logical field | Header (normalized) |
| --- | --- |
| entity | `mda` |
| title | `project description` |
| amount | `amount` |
| contractor | `contractor` |
| award_date | `date of registration…` (tolerates OCR line-break in header) |
| duration | `contract duration` (stored in release meta only; not invented into amount) |

Unparseable amounts → null. Never invent naira values.

Idempotent key: `ocds-nl-la-{sha256(mda|title|amount_raw|contractor|date)[:16]}`.

## 4. Data contracts / schemas

- Adapter: `lagos-award-register` on catalog URL, `formats={"pdf"}`, `load_kind=ocds`.
- Output: OCDS release package consumed by existing normalizer.
- `nlStateCode=LA`; fiscal year from registration date when parseable.

## 5. Acceptance criteria (testable)

- [x] Extracted-table fixture yields ≥2 releases with synthetic OCIDs.
- [x] Re-load is idempotent on OCID (no duplicate tenders).
- [x] Unparseable amounts stay null.
- [x] Non-`AWARD-REGISTER` PDFs are not selected by the catalog-load allowlist.
- [x] CLI / make target + startup registry entry documented.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Header OCR drift (`REGISTRATI ON`) | Normalize whitespace; match prefix `date of registr` |
| Month layout drift | Fail closed when required headers missing; bump `method_version` |
| Docling cost/time | Ops CLI; unit tests use frozen rows |

## 7. Open questions

None blocking. PDF path for months that fail Docling → follow-up OCR story.
