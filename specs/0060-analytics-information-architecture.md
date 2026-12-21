# Spec 0060 — Analytics information architecture

- **Epic / Issue**: #336 epic: Analytics journeys / #337 spec: Analytics journeys pack / #345 feat: Analytics Overview with blank Budget allocated
- **Status**: Draft
- **Author**: product-manager agent
- **Needs human decision?**: no — founder accepted collapse of Graph and Map, labelled tender totals, and default charts first on 2026-12-18. On the same night Wale accepted the revised screens as direction and decided Budget allocated stays blank until the stored federal amounts are checked.

## 1. Problem

A reader can list contracts, payments, and budget lines. They cannot yet analyse them. Graph (`/graph`) and Map (`/map`) are separate thin pictures. Graph filters do not query the archive (spec 0036 deferred geo; live check 2026-12-18). Map columns are hard to read. There is no combined public analysis page.

`SYSTEM_DESIGN.md` §4.12 asks for graph viz, 3D maps, and figures that cite sources. Spec 0028 named Apache ECharts as the later chart path. Founder accepted one Analytics surface on 2026-12-18.

Depends on: spec 0063 (aggregates) for charts; spec 0061 for Connections; spec 0062 for state pages; spec 0064 for the builder.

## 2. Scope & non-scope

- In scope:
  - Public nav item **Analytics** replacing separate **Graph** and **Map** items.
  - Routes and redirects listed in §3.
  - National overview: filters, honest totals, labelled map, default charts, View dropdown.
  - Civic copy and honesty rules for every total.
  - Map and Connections as views inside Analytics (map encoding; Connections behaviour is spec 0061).
  - Name Apache ECharts for default charts. Do not add the package in the spec PR.
- Out of scope:
  - Implementing frontend or engine in the spec PR.
  - Adding npm or Python packages.
  - Chart builder internals (spec 0064).
  - Spend-category taxonomy.
  - ADM1 polygons (#163) as a blocker. Labels and a ranking beside the map are enough for v1.
  - Inventing money-in, state spend, LGA names, or ownership links.

## 3. Design

```text
Nav: Analytics  →  /analytics
/graph          →  redirect /analytics?view=connections
/map            →  redirect /analytics?view=map
/analytics/states/:code  →  state page (spec 0062)
/analytics?view=build    →  chart builder (spec 0064); canonical builder URL
/analytics/build         →  redirect /analytics?view=build
```

Views on `/analytics` are chosen from a **View** dropdown. Options sort A–Z: Build a chart, Connections, Map, Overview. There is no All view. Overview is the default. The current view stays selected. View and filters live in the URL.

Home and Explore links that currently open `/graph` or `/map` go to the matching Analytics view. Old URLs still redirect.

Page title direction: **Follow the public money**. No coat of arms. Dropdowns: **All** first, then A–Z for names and years. Year lists All years first, then years A–Z. Overview with no year defaults to 2026. View has no All option.

### 3.1 National overview

Filters: State, Year, Record type, Compare. Record type values: All records, then A–Z: Awards, Budget lines, Contracts, Payments, Signed deals (`record_type` = `all` | `awards` | `budget_lines` | `contracts` | `payments` | `signed_deals`). Compare values: None (default), then Another state, Previous year. Another state also writes `compare_state`.

Record type changes which totals stay on screen. A metric that the selected type cannot honour goes blank with a reason. It does not keep a leftover number from another type.

| Record type | Stays | Goes blank |
| --- | --- | --- |
| All | Every total that has data, under the state and year rules in spec 0063 | Metrics the archive cannot answer |
| Contracts | Tender totals, tender count, tender charts | Payments recorded, federal allocated, money in |
| Awards | `award_count` and award charts from spec 0063 | Tender totals, payments recorded, federal allocated |
| Signed deals | `signed_deal_count` when a public count exists; otherwise blank with “no public signed-deal list” | Tender totals presented as signed-deal value |
| Payments | National payments recorded | Tender totals, federal allocated; state-filtered payments stay blank |
| Budget lines | Budget allocated stays blank while the stored federal amounts are checked | Tender totals, payments recorded |

Award count and signed-deal count are record-type figures, not a fifth money total. They come from spec 0063 `GET /v1/analytics/overview`.

Compare draws two sides only when both sides have data for the metric. If one side is blank, that side stays blank. Do not invent a zero for a missing year or state.

- None: one set of totals and charts.
- Previous year: requires a selected Year. Compares that year with the year before, using the year field for each metric in spec 0063. If Year is All, the page does not send `compare=previous_year`; Previous year stays unused and the page says a year must be chosen. The API rejects `compare=previous_year` without `year`.
- Another state: requires a selected State and `compare_state`. Both sides use the same year and record type. Tender totals and other state-capable metrics show both states. Payments recorded stay blank for both sides, with the reason that payments have no state. If State is All, Another state stays unused and the page says a state must be chosen. The API rejects `compare=another_state` without `state` or without `compare_state`.

Four totals, each with a caption that names the record and the archive source family (tender records, BudgIT GovSpend payments, federal budget lines). Do not invent a document page for an aggregate. When Budget allocated is later shown, that figure cites the authoritative Appropriation Act document and page named by spec 0066. That citation is the printed Act page. It is not an invented page for a sum of stored lines.

| Slot | What the number is | Live status (18 Dec 2026) |
| --- | --- | --- |
| Money in | Receipts or allocations into states | Blank until FAAC or other receipt figures are loaded (#197) |
| Budget allocated | When later shown, the printed total on that year's authoritative Appropriation Act (spec 0066). Not a sum of stored line rows. | Blank until the stored federal amounts are checked. Caption: The stored federal amounts are being checked. Do not print the stored federal allocated sum. State pages leave this blank because loaded lines are federal. |
| Tender totals | `SUM(tenders.value_amount)` for the filter | Present where amounts exist. Caption: **tender totals**, not contract value as cash paid, not payments. |
| Payments recorded | Sum of stored payment amounts for the filter | National figure present. Not a state figure. Caption: recorded payments, not “this budget funded that payment”. |

A labelled state map of tender totals, with the ranking beside it. Click a state → `/analytics/states/{code}`.

Default charts: bar of states by tender totals; payments by paid month as the time series in spec 0067. Spec 0060 named Apache ECharts for later default charts. Spec 0067 draws the accepted payments chart in SVG and does not add that package. Each chart has a one- or two-sentence reading note: what was counted, what a blank means, what the number is not, and the archive source family. The payments note says point.

Default charts ship before the builder is required for a civic reader.

### 3.2 Map view

Keep MapLibre and deck.gl. Improve encoding: every state is identifiable without hover (label or ranking). Caption still says tender totals. Year filter uses stored `tenders.fiscal_year`. States with tenders and zero stored value (Abia, Ebonyi, Enugu on 18 Dec 2026) show the record count, not an empty-looking zero with no explanation.

Open-flag density may stay as a secondary metric. Live open-flag count was 0; the view must not invent flags.

### 3.3 Honesty copy

- Tender totals may stand in for the old “contract value” slot only when the page says **tender totals**.
- A recorded payment is not a funding claim unless a source stores that link.
- Payments have no state column. National payment totals must not be copied onto a state page as money spent.
- A human-accepted contributed amount appears on the state page only as a reviewed contribution, with the source named. It is not the official state money-spent total.
- Unknown stays blank (`—`). Never invent.
- Budget allocated stays blank until the stored federal amounts are checked. Do not print the stored federal allocated sum.

## 4. Data contracts / schemas

URL:

```text
/analytics?view=overview|map|connections|build&state=&year=&record_type=&compare=&compare_state=
/analytics/states/{code}
/graph  →  302 or client replace to /analytics?view=connections (preserve `state` and `year` when present)
/map    →  302 or client replace to /analytics?view=map (preserve `state` and `year` when present)
/analytics/build → /analytics?view=build
```

`compare` is `none` | `previous_year` | `another_state`. `compare=previous_year` requires `year`. `compare_state` is a two-letter code. `compare=another_state` requires both `state` and `compare_state`.

State code is a two-letter code from `finance/geo.py`. Unknown code → not-found copy, not a guessed state.

Overview reads spec 0063 `GET /v1/analytics/overview`. Map may keep `GET /v1/map/states` until 0063 exposes the same tender-total field; both must use the same sum rule.

Chart library name only in this spec: Apache ECharts (Apache-2.0). Implementation PR adds the package.

## 5. Acceptance criteria (testable)

These apply to the later implementation PR, not to the spec PR.

- [ ] Nav shows **Analytics** and does not show separate **Graph** or **Map** items.
- [ ] `/graph` lands on Connections inside Analytics; `/map` lands on Map inside Analytics. `/map?state=EK&year=2024` keeps those filters.
- [ ] `/analytics` default view is Overview, with a View dropdown whose options sort A–Z: Build a chart, Connections, Map, Overview. State / Year / Record type / Compare filters put All first where All exists. Year lists All years first, then years A–Z. Overview with no year defaults to 2026.
- [ ] Payments by paid month follows spec 0067: line and area, ₦ billion axis, full stored naira amounts on a year slice, All years year ticks without 87 printed labels, missing months break the line.
- [ ] Budget allocated stays blank until the stored federal amounts are checked. The public page and overview read do not print the stored federal allocated sum. The caption says the stored federal amounts are being checked.
- [ ] Record type Payments hides tender totals and shows payments recorded, or a blank with a reason. Record type Contracts hides payments recorded.
- [ ] Record type Awards shows `award_count` from the overview read and hides tender totals, payments recorded, and federal allocated. Record type Signed deals shows `signed_deal_count` when the overview returns a public count; otherwise the slot is blank with “no public signed-deal list”.
- [ ] Compare Previous year with Year 2024 draws 2024 and 2023 only when both sides have data. The page does not request Previous year while Year is All. Compare Another state requires a selected State and a second state code.
- [ ] Each public total names its archive source family. No invented document page. While Budget allocated stays blank, the page does not invent an Act page for it. When a later change shows Budget allocated, the figure cites the authoritative Act document and page from spec 0066.
- [ ] Tender-total figures are labelled **tender totals** and are not labelled cash paid or money spent.
- [ ] Money in is blank when no receipt figures are loaded.
- [ ] National payments recorded is labelled as recorded payments, not as state spend.
- [ ] Clicking a state opens `/analytics/states/{code}`.
- [ ] Each default chart has a reading note covering count, blanks, what the number is not, and the archive source family.
- [ ] Map states remain identifiable without relying on hover alone.
- [ ] No coat of arms. No demo/sample/fixture wording on a failed live load.
- [ ] Home and Explore links that used to open `/graph` or `/map` open the matching Analytics view.
- [ ] Spec PR itself adds no frontend files and no new packages.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Readers treat tender totals as cash paid | Caption on every total |
| Old bookmarks to `/graph` and `/map` break | Redirects |
| Map still unreadable | Labels plus ranking; polygons later |
| Federal allocated shown as state budget | National caption says federal; state slot blank |
| Implausible stored federal allocated sum printed as a public total | Budget allocated stays blank until the stored amounts are checked |

## 7. Open questions

None blocking. Founder accepted: collapse Graph and Map; tender totals with that label; default charts first; ECharts for defaults; View dropdown; Budget allocated stays blank until the stored federal amounts are checked.
