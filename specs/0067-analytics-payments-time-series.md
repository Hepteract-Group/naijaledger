# Spec 0067 — Analytics payments time series

- **Epic / Issue**: #336 / #355
- **Status**: Approved
- **Author**: agent
- **Needs human decision?**: no

## 1. Problem

Overview draws payments by paid month as vertical bars. Each bar stacks the paid month and the full naira amount under the column, and those lines collide. The live series holds 87 stored months. Year 2025 still collides on 11 stored months. A civic reader needs one readable time series, with filters that keep a slice presentable.

Wale accepted this layout on 21 Dec 2026. The Project store proposal is `docs/analytics-payments-chart-labels.md`. This spec is the contract for the implementation. Spec 0060 still names a bar or line of payments by paid date; this spec names the accepted drawing.

## 2. Scope & non-scope

- In scope:
  - Payments recorded by paid month on `/analytics` Overview.
  - Default Year 2026.
  - Line and area, ₦ billion axis, year-slice full naira labels, All years card rules.
  - Missing-month gaps, civic reading note, blank Budget allocated.
  - Year dropdown: All years first, then years A–Z.
- Out of scope:
  - Appropriation amount fixes (#348 and related).
  - Publishing Budget allocated.
  - Chart builder, Map, Connections.
  - Inventing months, amounts, or document pages.
  - Writing `naijaledger_demo` during the build. Editing the local-run checkout before merge.

## 3. Design

One visual. No companion table. No horizontal bar rows. No panning strip.

The chart reads the existing public series `GET /v1/analytics/series?metric=payments_recorded&group_by=paid_month`. It does not download payment rows.

**Default Year.** Overview with no `year` query draws Year 2026, the latest year with stored paid months in the accepted read. Choosing All years writes `year=all` and does not fall back to 2026. Choosing a year writes that year.

**Drawing.** Horizontal axis is paid month. Vertical axis is recorded payments in ₦ billion. The line and area follow stored month totals. Axis ticks are a scale of the same stored amounts.

**One year chosen.** Each stored point shows the full stored naira amount, in the same naira format as the rest of Overview. When neighbouring amounts would collide, labels stagger with a short leader to the point. Year 2025 is that case. A valley label sits off the stroke, below the low point when that keeps the amount readable. The line must not cross a printed amount. Year-slice amounts use CSS-pixel type so they stay readable on a card about 360px wide, without a panning strip. On 390px, 375px, and 360px viewports the payments card keeps enough width for those amounts. Those amounts stay uncrossed on those viewports. Each full naira amount stays horizontal, 12px, and next to its own month. A leader does not make a far-away amount acceptable. On that narrow year slice, rotated paid-month labels stay clear of the axis caption.

**All years.** The same time series stays in the card. The card shows the line, the ₦ billion axis, and year ticks. It does not print 87 full naira labels. A point shows its full stored amount on focus or hover, next to that point.

**Missing months.** The axis runs from the first stored month to the last stored month in the returned series. A calendar month in that span with no stored paid-month row is omitted. The line breaks. The chart does not draw that month as zero, and it does not invent a month or an amount. A missing month at the start of a year slice means the line starts at the first stored month.

**Honesty.** The civic reading note stays and says point. Budget allocated stays blank. Payments stay national. Record type Payments still shows this chart. A State filter still blanks payments, because stored payments have no state.

**Year list.** All years first, then years A–Z. Other Overview dropdowns keep All first, then A–Z.

This chart is SVG in the implementation. Spec 0060 named Apache ECharts for later default charts. This slice does not add that package.

## 4. Data contracts / schemas

Series points keep the current shape: `key` is `YYYY-MM`, `value` is kobo or null, `n` is the row count.

URL:

| Query | Meaning |
| --- | --- |
| no `year` | Overview Year 2026 |
| `year=2026` | Year 2026 |
| `year=all` | All years |
| `year=2025` | Year 2025 |

Client helpers:

- `parseAnalyticsFilters` maps a missing year to `2026`, and `year=all` to All years.
- `paymentsChartModel` builds calendar slots, line segments, axis ticks, year ticks, and label rows from stored points only.

## 5. Acceptance criteria (testable)

- [ ] `/analytics` with no year selects 2026 and requests year 2026 on overview and payments series reads.
- [ ] Choosing All years from the default 2026 control writes `year=all`, requests the unfiltered payments series, and does not fall back to 2026.
- [ ] Payments recorded by paid month is a line and area with a ₦ billion axis. The old vertical bar list is gone.
- [ ] A year slice prints the full stored naira amount on each stored point. Eleven 2025 points keep every stored amount, with valley labels off the stroke.
- [ ] Year-slice amounts stay readable on a card about 360px wide, and on live 390px, 375px, and 360px viewports. Each full naira amount stays horizontal, 12px, and next to its own month. The chart does not use a panning strip. Rotated paid-month labels stay clear of the axis caption.
- [ ] All years prints year ticks and does not print a full naira label on every point. Focus or hover shows that point’s full stored amount next to the point.
- [ ] A missing month between two stored months breaks the line and is not drawn as zero.
- [ ] The reading note says point. Budget allocated stays blank.
- [ ] Year options are All years, then years A–Z.
- [ ] Record type Payments still shows the chart. A State filter still blanks payments.
- [ ] Lint, typecheck, and tests pass.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| All years prints colliding full naira labels | Year ticks on the card; full amount on focus or hover |
| Missing month drawn as zero | Omit the month and break the line |
| All years URL collapses back to the 2026 default | `year=all` is a distinct filter |
| Readers treat the ₦ billion axis as a second set of figures | Point labels and hover use the stored naira amount |

## 7. Open questions

None blocking. Founder accepted the 21 Dec 2026 layout.
