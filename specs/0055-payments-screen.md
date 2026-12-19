# Spec 0055 — Public payments screen

- **Epic / Issue**: public web / #318 Public payments screen
- **Status**: Approved
- **Author**: agent
- **Needs human decision?**: no (founder accepted the design on 2026-12-12)

## 1. Problem

Citizens can already read payments from `GET /v1/payments`, but the web app has no page for that trail. Explore answers who is in the archive. Payments answer who paid, who received the money, how much left, what the source said it was for, and where the record came from.

The founder accepted `docs/payments-screen-design.md` (Project store) on 2026-12-12: own nav page, listed columns and filters, shareable detail with the existing provenance strip.

## 2. Scope & non-scope

- In scope: `/payments` list, `/payments/{id}` detail + provenance, nav and footer links, honesty copy, tests.
- Out of scope: new API fields, true archive totals, state/year filters, Graph/Map/Explore journey wiring, publishing any payment as a public accusation, archive download.

## 3. Design

Reuse Explore’s kicker, civic title, lede, control bar, table, kobo formatter, and provenance strip. Record layout is spec 0065: `/payments/{id}` is its own page, not a right-hand rail.

List order stays the API order (`paid_at` descending, blanks last). Page size 50. Numbered pagination uses API `total` (Page N of M + jump links). Filters live in the URL (`q`, `agency_id`, `beneficiary_id`, `source_ref_prefix`, `offset`).

Paid by / Paid to / Source options come from `GET /v1/payments/filter-options` (distinct values from stored payments only). Dropdowns sort A–Z with All… first. Never invent organisations or sources.

Party names on rows come from `GET /v1/parties/{id}`. Failed lookup stays blank. Do not show party UUIDs as names.

When `source_ref` starts with `govspend:`, credit **BudgIT GovSpend** (only if that prefix exists in the archive).

No demo, sample, fixture, or seed wording. Never swap in sample payments. Never keep a Live pill over a failed load.

## 4. Data contracts / schemas

Payment row (spec 0023): `id`, `contract_id`, `agency_id`, `beneficiary_id`, `amount` (kobo), `currency`, `paid_at`, `purpose`, `source_ref`, `created_at`, `updated_at`.

List envelope: `{ items, limit, offset, count, total }`. `count` is this page length; `total` is the filtered archive size for numbered pages.

Contract lookup `GET /v1/contracts/{id}` may show `status` and `signed_at` when those values exist.

Provenance: `GET /v1/payments/{id}/provenance`. Reuse `ProvenanceStrip`. This route does not offer an archive download.

## 5. Acceptance criteria (testable)

- [ ] Nav and footer link **Payments** to `/payments`
- [ ] Columns: Paid, Amount, Purpose, Paid by, Paid to, Source
- [ ] Amount is kobo ÷ 100 plus currency code
- [ ] Missing facts render as `—` (or stay blank in the table). No invented names or totals
- [ ] GovSpend `source_ref` shows **BudgIT GovSpend**
- [ ] Filters send only `q`, `agency_id`, `beneficiary_id`, `source_ref_prefix`; URL is shareable
- [ ] Paid by / Paid to / Source list real stored values (A–Z, All first); no invented orgs/sources
- [ ] Pager shows page count and numbered jumps from API `total`
- [ ] Purpose opens `/payments/{id}` with **This payment** and the provenance strip
- [ ] Unknown id: **This payment is not in the archive.**
- [ ] Empty / error copy matches the accepted design. No Live pill on a failed load
- [ ] Forbidden words absent: demo, sample, fixture, seed

## 6. Risks & mitigations

Invented totals or names: blank slots and tests. Amount 100× error: reuse `formatAmountFromKobo`. Demo fallback: payments page never loads fixtures.

## 7. Open questions

None. Founder accepted own nav page, columns, filters, and detail + provenance.
