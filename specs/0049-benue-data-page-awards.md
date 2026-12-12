# Spec 0049 — Benue all-awards `data-page-data` → finance load

- **Epic / Issue**: E5 / #191
- **Status**: Implemented
- **Author**: agent
- **Needs human decision?**: no

## 1. Problem

Benue was blocked on a stale bake-off note that the amount column was gone from the HTML
table. Empty-states source map (2026-12-11 Europe/London) found **204** awards in the page’s
embedded Inertia `data-page-data` JSON, each with `amount` + `contractor`. Explore → Benue is
still empty because no loader reads that JSON.

## 2. Scope & non-scope

- **In scope**
  - Parse `data-page-data` → awards array → OCDS package.
  - Upsert on publisher `id` as synthetic `ocds-nl-be-{id}` (documented; not a publisher OCID).
  - Amounts from JSON naira strings via `parse_naira_amount`; unparseable → null (never invent).
  - Seed already points at `https://procurement.benuestate.gov.ng/all-awards/`; approve + adapter
    + `portal-load-benue`.
- **Out of scope**
  - Scraping a second site for amounts (amounts are in the JSON).
  - `benue-eprocurement.be.gov.ng` (DNS fail this pass).
  - Inventing PDDL.

## 3. Design

```text
scrapling fetch Benue all-awards HTML → archive
  → extract_benue_awards(data-page-data)
  → benue_html_to_ocds_package
  → normalize_load (identity=legacy)
```

### Fields (probed 2026-12-11)

| JSON field | Canonical use |
| --- | --- |
| `id` | synthetic OCID suffix |
| `title` | tender title |
| `ministry` | buyer (optional — keep row when null if id/title/contractor present) |
| `contractor` | supplier |
| `amount` | naira decimal string → value; null if unparseable |
| `year` | fiscal year |
| `award_status` / `project_status` | both stored in tender meta when present; status display prefers award_status |
| `project_location` | LGA normalize when possible |

Oct 2026 bake-off HTML-table note is superseded: do **not** force null amounts.

## 4. Acceptance criteria

- [x] Fixture (no network) yields ≥2 releases with amounts.
- [x] Unparseable amount → null.
- [x] Re-load idempotent on `ocds-nl-be-{id}`.
- [x] Portal source `benue` in demo-load registry.

## 5. Risks

| Risk | Mitigation |
| --- | --- |
| Inertia payload shape drift | nested awards finder; method_version |
| Visible HTML table still amount-less | loader ignores table; JSON only |

## 6. Open questions

None blocking.
