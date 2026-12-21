# Spec 0063 — Analytics aggregate API

- **Epic / Issue**: #336 epic: Analytics journeys / #337 spec: Analytics journeys pack / #345 feat: Analytics Overview with blank Budget allocated
- **Status**: Draft
- **Author**: product-manager agent
- **Needs human decision?**: no — founder accepted labelled tender totals, blank official state money spent, reviewed contributions shown separately, no invented categories, and LGA as stored on Ekiti and Benue only. On 2026-12-18 Wale also decided Budget allocated stays blank until the stored federal amounts are checked.

## 1. Problem

There is no `/v1/analytics/*`. Map exposes `GET /v1/map/states` with `contract_volume` = sum of tender values. Payments and budget-line lists cannot answer national or state analysis without shipping large tables to the browser. Analytics pages (specs 0060, 0062, 0064) need bounded aggregates over stored fields only.

## 2. Scope & non-scope

- In scope:
  - Public read aggregates by state, year, agency, supplier, and record type.
  - Nulls for unknown money-in, official state spend, state budget, and LGA outside EK/BE.
  - Published reviewed contributions as a separate list on the state read (spec 0062). They do not fill `money_spent_kobo`.
  - Tender totals named as tender totals in field captions / OpenAPI text.
  - Federal budget allocated as its own national field, left null until the stored federal amounts are checked.
  - National payments recorded as its own field.
  - Award counts by stored supplier name.
  - LGA-as-stored groups only for `EK` and `BE`.
- Out of scope:
  - Spend-category fields or inferred categories from description/purpose text.
  - Parsing payment purpose into state or LGA.
  - Partner token export.
  - Shipping full payment or budget tables.
  - Implementing routes in the spec PR.

## 3. Design

Postgres remains the source of truth. Aggregates are computed in the engine. The web never downloads 400k+ payment or budget rows to draw a default chart.

Filters: `state`, `year`, `record_type`, `compare`, `compare_state`. Unknown state code → 404. Filters that the underlying table cannot honour (payments by state) do not invent a join; the response leaves that metric null and sets `unavailable_reason` on the matching `honesty` row.

Year field per metric:

| Metric | Year field | Blank year |
| --- | --- | --- |
| Tender totals | `tenders.fiscal_year` | Excluded from a year filter; counted in `tender_blank_year_count` |
| Payments recorded | year of `payments.paid_at` | Excluded from a year filter; counted in `payments_blank_year_count` |
| Federal allocated | While the figure stays blank, year filter uses `budget_lines.fiscal_year` only for the blank-year count. When a later change shows the printed Act total, year is that Act's fiscal year, not a sum over `budget_lines`. | Excluded from a year filter; counted in `federal_allocated_blank_year_count` |
| Award count | year of `awards.awarded_at` when present | Excluded from a year filter; counted in `award_blank_year_count` |
| Signed-deal count | year of `contracts.signed_at` when a public count exists | Excluded from a year filter; counted in `signed_deal_blank_year_count` when the count is public |

State filter on overview:

| Metric | When `state` is set |
| --- | --- |
| Money in | stays null |
| Federal allocated | null. National reason: the stored federal amounts are being checked. When `state` is set, reason also notes that loaded budget lines are federal. |
| Tender totals | sum for that `state_code` |
| Payments recorded | null, reason: payments have no state |
| Award count | count of awards whose tender `state_code` matches, via `awards.tender_id` → `tenders.state_code`. Awards whose tender has no stored state are excluded and counted in `award_blank_state_count` |
| Signed-deal count | same join through `contracts.award_id` → `awards.tender_id` → `tenders.state_code` when a public count exists; otherwise remains null. Missing tender state is excluded and counted in `signed_deal_blank_state_count` when the count is public |

`record_type` uses the table in spec 0060. Metrics outside the selected type are null with a reason.

Awards have no stored state column. Do not invent a state from supplier address or party name. Signed deals have no stored state column either; use the same tender join when a public count is returned.

`record_type` query values match spec 0060: `all`, `contracts`, `awards`, `signed_deals`, `payments`, `budget_lines`. Default is `all`.

Compare: `none` returns one overview. `previous_year` without `year` is rejected with HTTP 400. With `year` set it returns `compare_overview` for `year - 1`. `another_state` without `state` or without `compare_state` is rejected with HTTP 400. With both codes set it returns `compare_overview` for `compare_state`. Both sides use the same `year` and `record_type`. A side with no rows stays null. Do not invent zeros.

State page year: `GET /v1/analytics/states/{code}?year=` filters tender totals, tender count, LGA-as-stored groups, and supplier award counts with `tenders.fiscal_year`. Blank-year tender rows are excluded. Award year still uses `awards.awarded_at` when that field is present. Do not apply a payment or budget year to a state page figure that those tables cannot honour.

Sums use stored kobo integers. Null amounts are omitted from the sum and counted in `blank_amount_count`.

Tender totals: `SUM(tenders.value_amount)` where `state_code` matches, same rule as spec 0035 `contract_volume`. OpenAPI and response captions say tender totals.

Federal allocated: `federal_allocated_sum_kobo` stays null until the stored federal amounts are checked. Do not return the stored `SUM(budget_lines.allocated_amount)` on the public overview, series, or state reads. The honesty caption is “The stored federal amounts are being checked.” Counts such as `federal_allocated_blank_count` and `federal_total_like_description_count` may still be returned. When a later change shows Budget allocated, spec 0066 requires the printed total on that year's authoritative Appropriation Act, with page provenance. The later year of that figure is the Act year. It is not a sum over `budget_lines`, even if the JSON field stays named `federal_allocated_sum_kobo`. Until then, do not present a stored federal allocated total.

Signed-deal count: there is no public signed-deal list (`GET /v1/contracts` list was absent). Until a public count exists, `signed_deal_count` is null with reason “no public signed-deal list”. Do not count contracts in the browser. If a later public aggregate can count stored `contracts` rows, year uses `contracts.signed_at`.

No category dimension.

## 4. Data contracts / schemas

```text
GET /v1/analytics/overview?state=&year=&record_type=&compare=&compare_state=
GET /v1/analytics/states
GET /v1/analytics/states/{code}?year=
GET /v1/analytics/series?metric=&group_by=&state=&year=&record_type=
```

```ts
type AnalyticsHonesty = {
  metric: string;
  caption: string;          // civic label, e.g. "Tender totals"
  unavailable_reason: string | null;
};

type AnalyticsOverview = {
  money_in_kobo: number | null;
  federal_allocated_sum_kobo: number | null;
  federal_allocated_blank_count: number;
  federal_total_like_description_count: number;
  tender_totals_kobo: number | null;
  tender_count: number;
  tender_blank_amount_count: number;
  payments_recorded_kobo: number | null;     // national; null if state filter set
  payments_recorded_unavailable_reason: string | null;
  award_count: number | null;
  award_blank_year_count: number;
  award_blank_state_count: number;
  signed_deal_count: number | null;
  signed_deal_unavailable_reason: string | null;
  signed_deal_blank_year_count: number;
  signed_deal_blank_state_count: number;
  tender_blank_year_count: number;
  payments_blank_year_count: number;
  federal_allocated_blank_year_count: number;
  source_families: string[];  // e.g. tender records, award records, BudgIT GovSpend payments, federal budget lines
  compare: "none" | "previous_year" | "another_state";
  compare_overview: AnalyticsOverview | null;  // nested row uses compare=none and compare_overview=null
  honesty: AnalyticsHonesty[];
};

type AnalyticsState = {
  code: string;
  name: string;
  money_in_kobo: null;
  money_spent_kobo: null;  // official slot; stays null until the archive stores a state spend figure
  reviewed_contributions: Array<{
    id: string;
    amount_kobo: number;
    source_url: string | null;  // required unless source_label is set
    source_label: string;  // named source; at least one of source_url or source_label
    caption: string;  // "Reviewed contribution. Not the official state money-spent total."
  }>;
  state_allocated_kobo: null;
  tender_totals_kobo: number | null;
  tender_count: number;
  lga_as_stored: Array<{ lga: string; tender_count: number; tender_totals_kobo: number | null }> | null;
  lga_spend_kobo: null;
  suppliers: Array<{ supplier_id: string; name: string; award_count: number }>;
};

type AnalyticsSeries = {
  metric: "tender_totals" | "payments_recorded" | "federal_allocated" | "award_count";
  group_by: "state" | "year" | "agency" | "supplier" | "paid_month";
  points: Array<{ key: string; label: string; value: number | null; n: number }>;
  n: number;
  blank_count: number;
  truncated: boolean;
  caption: string;
};
```

`lga_as_stored` is `null` unless `code` is `EK` or `BE`. LGA keys are stored text after the existing light `normalize_lga` trim, not gazetteer names.

`GET /v1/analytics/states` returns every known state code.

Series `group_by=paid_month` is national payments only. A state filter on that series returns empty points and an unavailable reason.

Series `metric=award_count` with `group_by=state` groups by `tenders.state_code` through `awards.tender_id`. Awards whose tender has no stored state are omitted from state groups and counted in `blank_count`. Do not group awards by supplier address.

Row caps: supplier lists default 50, max 200. Series groups max 200 keys; remainder omitted with `truncated: true` if needed.

## 5. Acceptance criteria (testable)

- [ ] Overview tender totals equal `SUM(tenders.value_amount)` for the same filter as map `contract_volume`.
- [ ] Overview captions include **tender totals** for that metric.
- [ ] `payments_recorded_kobo` is null when `state` is set, with a reason that payments have no state.
- [ ] `federal_allocated_sum_kobo` is null on the national overview, including when no state is set. The honesty reason says the stored federal amounts are being checked. The public response does not include the stored federal allocated sum.
- [ ] `federal_allocated_sum_kobo` is also null when `state` is set, with a reason that loaded budget lines are federal.
- [ ] Year filter uses `tenders.fiscal_year`, payment `paid_at` year, `awards.awarded_at` year, and `contracts.signed_at` year when a public signed-deal count exists. Blank-year rows are excluded and counted. Federal allocated stays null while the stored amounts are checked; a year filter does not reveal a stored federal allocated sum. When a later change shows Budget allocated, that figure is the printed Act total for the Act year, not a sum over `budget_lines`.
- [ ] State page `year` filters tender totals and LGA-as-stored groups with `tenders.fiscal_year`. Supplier award counts use `awards.awarded_at` year when that field is present.
- [ ] `record_type=payments` nulls tender totals; `record_type=contracts` nulls payments recorded. `record_type=awards` returns `award_count` and nulls tender totals, payments recorded, and federal allocated. `record_type=signed_deals` returns `signed_deal_count` when a public count exists; otherwise `signed_deal_count` is null with reason “no public signed-deal list”. Other record types follow the spec 0060 table: metrics outside the selected type are null with a reason.
- [ ] `money_in_kobo` stays null when `state` is set.
- [ ] Award counts with `state` set use `awards.tender_id` → `tenders.state_code`. Awards with a missing tender state are excluded and counted.
- [ ] Series `metric=award_count&group_by=state` uses the same tender join. It does not invent a state from the supplier.
- [ ] `compare=previous_year` with `year=2024` returns `compare_overview` for 2023 when that year has data. `compare=previous_year` without `year` is HTTP 400. `compare=another_state` without `state` or without `compare_state` is HTTP 400. Both compare sides use the same year and record type.
- [ ] A series with more than 200 groups omits the remainder and sets `truncated: true`.
- [ ] Overview `source_families` names the archive source family for each shown total.
- [ ] State `money_spent_kobo`, `money_in_kobo`, `state_allocated_kobo`, and `lga_spend_kobo` are null, including after a reviewed contribution is published.
- [ ] `reviewed_contributions` is empty until a human publishes a contribution, then lists amount, named source (`source_url`, `source_label`, or both), and the caption that it is not official money spent. `source_url` may be null when only a title is public.
- [ ] Unpublished contributions are absent from the public state read.
- [ ] `lga_as_stored` is non-null only for EK and BE in fixture data that has LGA text; other codes return null.
- [ ] Supplier `name` equals stored party `canonical_name`.
- [ ] No response field is a spend category.
- [ ] Series for payments does not require downloading the payment table to the client.
- [ ] Unknown state code → 404.
- [ ] Spec PR adds no implementation.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| `contract_volume` name reused as cash | New caption; keep the sum rule documented |
| Double-counted budget TOTAL lines | Expose `federal_total_like_description_count`; do not claim a cleaned total |
| Implausible stored federal allocated sum published as Budget allocated | Keep `federal_allocated_sum_kobo` null until the stored amounts are checked |
| State filter silently ignored on payments | Null + reason |
| Browser aggregation of 467k payments | Server aggregates only |

## 7. Open questions

None blocking. Wait for reviewed spend categories before adding a category dimension.
