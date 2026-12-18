# Spec 0064 — Chart builder and PDF/JSON export

- **Epic / Issue**: #336 epic: Analytics journeys / #337 spec: Analytics journeys pack
- **Status**: Draft
- **Author**: product-manager agent
- **Needs human decision?**: no — founder accepted Graphic Walker, Apache ECharts, pdfmake, and JSON download of the filtered query on 2026-12-18. Builder is public, with default charts first.

## 1. Problem

Analysts cannot drag fields onto a canvas, and the public site cannot download a created report as PDF or the filtered data as JSON. Partner export is token-gated and is a different product. Default Analytics charts (spec 0060) must exist so civic readers are not forced into the builder.

## 2. Scope & non-scope

- In scope:
  - Public **Build a chart** lens at `/analytics?view=build`. `/analytics/build` redirects there.
  - Graphic Walker (`@kanaries/graphic-walker`, Apache-2.0) as the builder.
  - Apache ECharts stays the default-chart library (spec 0060), not a requirement inside Graphic Walker.
  - Datasets limited to spec 0063 aggregates or capped extracts.
  - Statistical note: n, sum or median where the chart uses them, blank count.
  - pdfmake (MIT) PDF of the current report.
  - JSON download of the same filtered query result.
  - Name these packages only. Do not add them in the spec PR.
- Out of scope:
  - Adding packages in the spec PR.
  - Shipping full payments or budget-line tables to the browser.
  - Opening partner `/export` to anonymous users.
  - Spend categories.
  - Server-side Chromium / Playwright PDF.
  - Saving private user accounts. v1 reports are the current session / URL, not a login product.

## 3. Design

```text
Default Analytics charts (ECharts, spec 0060)
        ↓ optional
/analytics?view=build  → Graphic Walker
        ↓
Download PDF (pdfmake)    Download JSON (filtered query)
```

Layout direction (wireframe): left dataset and fields; centre drop zones and chart plus reading note; right filters, Download PDF, Download JSON.

Datasets the builder may offer:

- Analytics series / overview aggregates (spec 0063)
- Capped Explore-style extracts already paged by public list APIs (page-sized, not the full archive)

Payments and budget lines: aggregates or a hard row cap. Never the full 400k+ tables.

Civic reader path: Overview default charts work with the builder unused.

PDF contents:

- Title, filters, time the archive was read
- Each chart as an image, reading note under it
- Table behind the chart, or “first N rows”
- Footer: source names, and “blank means not in the archive”
- No claim that a payment funded a budget line unless the data stores that link
- No unpublished contribution amounts
- A published reviewed contribution, if exported, is labelled as a reviewed contribution and is not written as official state money spent
- No coat of arms

JSON contents:

- Same filters
- Rows or aggregates used to draw
- Nulls left null
- Header: dataset, filters, generated time, source note

JSON is a download of the filtered public query, not a new bulk dump.

## 4. Data contracts / schemas

Packages named for the later implementation PR (do not add now):

| Package | Licence | Role |
| --- | --- | --- |
| `@kanaries/graphic-walker` | Apache-2.0 | Drag-and-drop builder |
| `echarts` (Apache ECharts) | Apache-2.0 | Default Analytics charts |
| `pdfmake` | MIT | PDF report |

JSON download envelope:

```ts
type AnalyticsExportJson = {
  dataset: string;
  filters: Record<string, string | null>;
  generated_at: string;  // ISO time
  source_note: string;
  caption: string;
  rows: Array<Record<string, string | number | null>>;
};
```

Row cap for any builder extract: 500 unless the payload is an aggregate with ≤200 groups.

PDF and JSON use the same filter object as the on-screen query.

## 5. Acceptance criteria (testable)

- [ ] `/analytics` Overview still shows default charts when the reader never opens the builder.
- [ ] `/analytics?view=build` is reachable without login. `/analytics/build` redirects there.
- [ ] Builder datasets are aggregates or capped extracts. A test proves the payments dataset request uses a limit or an aggregate route, not an unbounded list.
- [ ] PDF includes title, filters, reading note, blank-means-missing footer, and no funding claim.
- [ ] JSON includes filters, nulls as null, and the same rows or aggregates as the chart query.
- [ ] JSON download does not call partner export and does not require a partner token.
- [ ] Unpublished state-spend contributions are absent from PDF and JSON.
- [ ] A published reviewed contribution in an export is labelled as a reviewed contribution, with the source named, and is not labelled official state money spent.
- [ ] Spec PR names Graphic Walker, ECharts, and pdfmake and does not add them to `package.json`.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Graphic Walker loads 467k payments in the browser | Aggregates and caps |
| PDF read as a published accusation | Archive facts and sources only |
| Bundle size | Code-split the builder route in the implementation PR |
| Partner export opened by mistake | Separate public download of the filtered query |

## 7. Open questions

None blocking. Founder accepted the named packages and public builder with default charts first.
