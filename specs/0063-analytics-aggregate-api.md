# Spec 0063 — Analytics aggregate API

- **Epic / Issue**: #336 epic: Analytics journeys / #337 spec: Analytics journeys pack
- **Status**: Draft
- **Author**: product-manager agent
- **Needs human decision?**: no — founder accepted labelled tender totals, blank official state money spent, reviewed contributions shown separately, no invented categories, and LGA as stored on Ekiti and Benue only

## 1. Problem

There is no `/v1/analytics/*`. Map exposes `GET /v1/map/states` with `contract_volume` = sum of tender values. Payments and budget-line lists cannot answer national or state analysis without shipping large tables to the browser. Analytics pages (specs 0060, 0062, 0064) need bounded aggregates over stored fields only.

## 2. Scope & non-scope

- In scope:
  - Public read aggregates by state, year, agency, supplier, and record type.
  - Nulls for unknown money-in, official state spend, state budget, and LGA outside EK/BE.
  - Published reviewed contributions as a separate list on the state read (spec 0062). They do not fill `money_spent_kobo`.
  - Tender totals named as tender totals in field captions / OpenAPI text.
  - Federal budget allocated as its own national field.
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
| Federal allocated | `budget_lines.fiscal_year` | Excluded from a year filter; counted in `federal_allocated_blank_year_count` |
| Award count | year of `awards.awarded_at` when present | Excluded from a year filter; counted in `award_blank_year_count` on series reads |

State filter on overview:

| Metric | When `state` is set |
| --- | --- |
| Money in | stays null |
| Federal allocated | null, reason: loaded budget lines are federal |
| Tender totals | sum for that `state_code` |
| Payments recorded | null, reason: payments have no state |

`record_type` uses the table in spec 0060. Metrics outside the selected type are null with a reason.

`record_type` query values match spec 0060: `all`, `contracts`, `awards`, `signed_deals`, `payments`, `budget_lines`. Default is `all`.

Compare: `none` returns one overview. `previous_year` requires `year` and returns `compare_overview` for `year - 1`. `another_state` requires `compare_state` and returns `compare_overview` for that state. A side with no rows stays null. Do not invent zeros.

Sums use stored kobo integers. Null amounts are omitted from the sum and counted in `blank_amount_count`.

Tender totals: `SUM(tenders.value_amount)` where `state_code` matches, same rule as spec 0035 `contract_volume`. OpenAPI and response captions say tender totals.

Federal allocated: `SUM(budget_lines.allocated)` on `jurisdiction=federal`. Some descriptions are TOTAL lines. The response includes `federal_allocated_sum_kobo` labelled as the sum of stored allocated amounts, plus `federal_total_like_description_count` for lines whose description contains `TOTAL` (case-insensitive). Do not present the sum as a cleaned national budget until a later spec excludes totals.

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
  tender_blank_year_count: number;
  payments_blank_year_count: number;
  federal_allocated_blank_year_count: number;
  source_families: string[];  // e.g. tender records, BudgIT GovSpend payments, federal budget lines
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
    source_url: string;
    source_label: string;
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

Row caps: supplier lists default 50, max 200. Series groups max 200 keys; remainder omitted with `truncated: true` if needed.

## 5. Acceptance criteria (testable)

- [ ] Overview tender totals equal `SUM(tenders.value_amount)` for the same filter as map `contract_volume`.
- [ ] Overview captions include **tender totals** for that metric.
- [ ] `payments_recorded_kobo` is null when `state` is set, with a reason that payments have no state.
- [ ] `federal_allocated_sum_kobo` is null when `state` is set, with a reason that loaded budget lines are federal.
- [ ] Year filter uses `tenders.fiscal_year`, payment `paid_at` year, `budget_lines.fiscal_year`, and `awards.awarded_at` year as named above. Blank-year rows are excluded and counted.
- [ ] `record_type=payments` nulls tender totals; `record_type=contracts` nulls payments recorded. Other record types follow the spec 0060 table: metrics outside the selected type are null with a reason.
- [ ] `money_in_kobo` stays null when `state` is set.
- [ ] `compare=previous_year` with `year=2024` returns `compare_overview` for 2023 when that year has data. `compare=previous_year` without `year` is rejected or ignored with a reason. `compare=another_state` without `compare_state` is rejected.
- [ ] A series with more than 200 groups omits the remainder and sets `truncated: true`.
- [ ] Overview `source_families` names the archive source family for each shown total.
- [ ] State `money_spent_kobo`, `money_in_kobo`, `state_allocated_kobo`, and `lga_spend_kobo` are null, including after a reviewed contribution is published.
- [ ] `reviewed_contributions` is empty until a human publishes a contribution, then lists amount, named source, and the caption that it is not official money spent.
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
| State filter silently ignored on payments | Null + reason |
| Browser aggregation of 467k payments | Server aggregates only |

## 7. Open questions

None blocking. Wait for reviewed spend categories before adding a category dimension.
