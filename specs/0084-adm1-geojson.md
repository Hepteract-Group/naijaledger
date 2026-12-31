# Spec 0084 — Vendored simplified ADM1 GeoJSON for polygon map extrusions

- **Epic / Issue**: E10 follow-up / #163 (follows #143, specs 0030 and 0035)
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — source and licence phrases below were read on 2026-12-30.
  Implementation still must add a founder-signed `docs/licences/` record
  (`Signed by: human:founder-…`) before the GeoJSON is committed. Agents must not sign
  that record. This spec does not sign it and does not invent a licence.

## 1. Problem

`/map` extrudes live state aggregates as centroid `ColumnLayer` disks (specs 0030 and 0035).
Users cannot see state shapes. Specs 0030 and 0035 left first-level administrative
(ADM1) polygons out because no GeoJSON was in the repo. SYSTEM_DESIGN §4.12 asks for 3D
extrusions per state by contract volume or anomaly density.

#163 asks for a vendored simplified ADM1 GeoJSON, with licensing, simplification, and
`GeoJsonLayer` wiring specified before build.

## 2. Scope & non-scope

- **In scope**
  - Pin and vendor one Nigeria ADM1 polygon file for the 36 states plus the Federal
    Capital Territory (FCT).
  - Record the licence phrases as read, then simplify for the web map.
  - Join polygons to existing `StateMetric` rows by the two-letter codes in
    `engine/src/naijaledger/geo/nigeria_states.json`.
  - Replace metric-mode `ColumnLayer` on `/map` with extruded `GeoJsonLayer`.
  - Keep coverage-mode `ScatterplotLayer`, live `/v1/map/states`, facets, metric toggle,
    ranking, and the detail panel.
  - Show boundary attribution on `/map`.
  - Fail closed to the current columns if the vendored file is missing or invalid.
  - Tests for the GeoJSON contract, the join, layer choice, and attribution.
- **Out of scope**
  - ADM2 / LGA polygons (#159 is the LGA gazetteer, not this ticket).
  - Runtime fetch of boundaries from geoBoundaries, GRID3, HDX, or any other host.
  - A new public geo API. `/v1/map/states` stays the aggregate source.
  - Changing tender `state_code` assignment or inventing state names.
  - Election polling-unit maps.
  - Time animation, clustering, heatmaps, or a second map library.
  - Survey-grade or “official Office of the Surveyor General of the Federation
    (OSGOF) cadastral” claims. GRID3 describes these as operational state boundaries.
  - Signing `docs/licences/` in this spec PR. No GeoJSON lands in this spec PR.

## 3. Design

### 3.1 Licensing (read 2026-12-30)

Vendor only a source whose reuse phrase was read. Do not invent a licence. Do not treat a
search snippet as a licence.

**Chosen v1 source:** geoBoundaries gbOpen Nigeria ADM1, derived from
Geo-Referenced Infrastructure and Demographic Data for Development (GRID3).

Phrases as read on 2026-12-30:

| Record | URL | Phrase as read |
| --- | --- | --- |
| geoBoundaries gbOpen NGA ADM1 API | https://www.geoboundaries.org/api/current/gbOpen/NGA/ADM1/ | `boundaryLicense`: `Creative Commons Attribution 4.0 International (CC BY 4.0)`. `boundarySource`: `GRID3`. `admUnitCount`: `37`. `boundaryYearRepresented`: `2022`. `buildDate`: `Nov 02, 2026`. `licenseSource` points at the GRID3 dataset. |
| Geo-Referenced Infrastructure and Demographic Data for Development (GRID3) ArcGIS item `c41532b720504f4799fe20438b7e3b7f` (`GRID3 NGA - Operational State Boundaries`) | https://www.arcgis.com/sharing/rest/content/items/c41532b720504f4799fe20438b7e3b7f?f=json | `licenseInfo`: `The data is licensed under a Creative Commons Attribution 4.0 International License, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0) and specified in legal code (https://creativecommons.org/licenses/by/4.0/legalcode).` `accessInformation`: `eHealth Africa and Proxy Logics. 2020. Nigeria Operational State Boundaries. Geo-Referenced Infrastructure and Demographic Data for Development (GRID3). https://grid3.gov.ng/.` |
| geoBoundaries site licence note | https://www.geoboundaries.org/ | `gbOpen is available under licenses compatible with CC-BY 4.0 or ODbL. Attribution to geoBoundaries is required.` Also: `Place the name “geoBoundaries” and a link to www.geoboundaries.org prominently on the page that uses the data.` |
| CC BY 4.0 deed | https://creativecommons.org/licenses/by/4.0/ | `Share — copy and redistribute the material in any medium or format for any purpose, even commercially.` `Adapt — remix, transform, and build upon the material for any purpose, even commercially.` `Attribution — You must give appropriate credit, provide a link to the license, and indicate if changes were made.` |

Pinned download URLs from that API response (snapshot
`1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc`):

- Full: `https://www.geoboundaries.org/data/snapshots/1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/gbOpen/NGA/ADM1/geoBoundaries-NGA-ADM1.geojson`
- Publisher simplified: `https://www.geoboundaries.org/data/snapshots/1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc/gbOpen/NGA/ADM1/geoBoundaries-NGA-ADM1_simplified.geojson`

Read-only inspection of those files on 2026-12-30 (not committed):

| File | Bytes | gzip -9 | Features | Vertices | SHA-256 |
| --- | --- | --- | --- | --- | --- |
| Full | 2,301,348 | 900,281 | 37 | 53,761 | `8ee6ff535c6b56ff4455dd45c851bde96b91870255a1176c55457dfb4b4fc8d7` |
| Publisher simplified | 827,862 | 332,114 | 37 | 19,288 | `ce63e840c76dad76699fa9e3eb6981366119daf63cad89dac8512b32381fee0a` |

Both files are `FeatureCollection` in CRS84, all rings closed, no holes, 37 `Polygon`
features. Properties are `shapeName`, `shapeISO`, `shapeID`, `shapeGroup`, `shapeType`.
Every `shapeISO` is `NG-` plus a code that already exists in `nigeria_states.json`,
including `NG-FC`. Publisher `shapeName` for FCT is `Abuja Federal Capital Territory`.
Product copy keeps `FCT` from `nigeria_states.json`.

**Rejected for v1, with the phrase as read:**

| Source | Why not v1 |
| --- | --- |
| GADM, https://gadm.org/license.html | `The data are freely available for academic use and other non-commercial use. Redistribution or commercial use is not allowed without prior permission.` |
| Natural Earth 10m admin-1, https://www.naturalearthdata.com/about/terms-of-use/ | Phrase as read on 2026-12-31: `All versions of Natural Earth raster + vector map data found on this website are in the public domain.` Usable, but it is a global 1:10m layer. v1 uses the GRID3 / geoBoundaries Nigeria ADM1 file whose 37 units already match our codes. |
| United Nations Second Administrative Level Boundaries (UN SALB) via geoBoundaries API docs | API docs: `Non-commercial use under the UN SALB Terms of Use. Changes to geometry or source content require the contributor’s consent.` Simplifying would change geometry. |
| OpenStreetMap via geoBoundaries API docs | `Open Database License (ODbL) 1.0` share-alike on adapted databases. v1 avoids that extra duty while a Creative Commons Attribution 4.0 (CC BY 4.0) Nigeria ADM1 file is available. |
| Humanitarian Data Exchange (HDX) Common Operational Dataset for Administrative Boundaries (COD-AB) Nigeria | HDX pages returned HTTP 403 in this spec session. No COD-AB licence phrase was read here, so this spec does not adopt that file. |

**Implementation gate.** Before any GeoJSON is committed, the implementation PR adds
`docs/licences/nigeria-adm1-geojson.md` with: publication URL, download URL, licence phrase
as read, date read, and `Signed by: human:founder-…` in the same form as existing licence
notes. Agents must not sign that record. CODEOWNERS already requires `@CaduceusInc` on
`/docs/licences/`. An unsigned note, or a note signed by an agent, does not unlock vendoring.
If the live GRID3 or geoBoundaries phrase is no longer CC BY 4.0, stop and do not vendor.
Do not substitute another source without updating this spec.

CC BY 4.0 duties on `/map`: credit GRID3 and geoBoundaries, link the licence, say that the
file was simplified and that properties were rewritten for this product.

### 3.2 Simplification

The full 2.3 MB file is too heavy for `/map`. The publisher simplified file is still
828 KB with 12 decimal places. v1 vendors a further simplified GeoJSON, not the raw
download.

Rules:

1. Start from the pinned **full** snapshot above, after the licence record exists.
   Keep the publisher simplified snapshot only as a size reference.
2. Simplify with topology preserved so shared state borders stay coincident. Independent
   per-polygon simplification is not allowed.
3. After simplify: exactly 37 features; every `nigeria_states.json` code present once;
   rings closed; coordinates rounded to 5 decimal places; CRS WGS84 lon/lat.
4. Size budget for the vendored file: **≤ 400 KiB uncompressed** and **≤ 150 KiB gzip**.
   If the first pass misses the budget, tighten simplification until it fits, without
   dropping a state or opening a hole at a shared border.
5. Rewrite properties to the contract in §4. Drop unused publisher fields from the
   vendored file. Keep `shapeID` in the sidecar provenance, not as a UI label.
6. Record in `web/public/geo/nga-adm1.meta.json`: source URLs, input SHA-256, output
   SHA-256, tool and parameters, feature count, byte sizes, date built.
7. A checked-in script rebuilds the vendored file from a local copy of the pinned
   download. `/map` never downloads boundaries at runtime.

The vendored polygons are display geometry. They are not survey evidence and they are
not a published claim about a contract.

### 3.3 GeoJsonLayer wiring

`@deck.gl/layers` is already a web dependency. `GeoJsonLayer` is the polygon path.

```text
pinned GRID3/geoBoundaries ADM1
  → licence record
  → simplify + rewrite properties
  → web/public/geo/nga-adm1.geojson
  → MapPage fetch (same origin)
  → join GeoJSON features to StateMetric[] by state_code
  → NigeriaMap GeoJsonLayer (metric mode)
  → click polygon → existing detail panel
```

`NigeriaMap` today builds `ColumnLayer` in metric mode and `ScatterplotLayer` in coverage
mode (`web/src/components/NigeriaMap.tsx`). `/map` is still the live route on `main`.
Change metric mode on `NigeriaMap` so any later Analytics map view that reuses that
component gets the same polygons.

Metric mode:

- `new GeoJsonLayer({ id: "state-polygons", data, extruded: true, pickable: true, stroked: true, filled: true, wireframe: false })`
- `getElevation`: look up `StateMetric` by `feature.properties.state_code`, then
  `elevationForMetric(row, metric, ceiling)` so live kobo and demo ints keep the current
  height scale.
- `getFillColor`: same `columnFillColor` / `metricIntensity` path as columns, including
  the selected gold.
- `getLineColor`: a light outline so neighbouring states stay readable.
- `updateTriggers` include `metric`, `ceiling`, and `selectedId`.
- Focus facet: keep only the focused `state_code` in the layer data, same as columns.
- Click: read `state_code` from the picked feature, then `onSelect` the matching
  `StateMetric`. Empty click clears selection when no focus is set.
- Tooltip: same metric tooltip as today, using the joined `StateMetric`, not
  `shapeName`.

Coverage mode stays `ScatterplotLayer` at centroids. Do not extrude polygons while the
archive is empty.

Load:

- Place the file at `web/public/geo/nga-adm1.geojson` (Vite `public/`). Fetch
  `/geo/nga-adm1.geojson` from the web origin when `/map` mounts.
- Join in a pure helper. A feature whose `state_code` is missing from the metric rows
  still draws, with metric values treated as 0.
- If the file is missing, the fetch fails, or the file fails the §4 checks, keep
  `ColumnLayer` and show a short civic note that state outlines could not be loaded.
  Do not invent polygons.

`GET /v1/map/states` does not change. Centroids stay for camera fly-to and coverage
markers.

### 3.4 Attribution and copy

`NigeriaMap` currently sets `attributionControl={false}`. Basemap attribution can stay
as it is. Boundary attribution is a visible `/map` footnote, not hover-only:

`State outlines: GRID3 Nigeria Operational State Boundaries, via geoBoundaries. CC BY 4.0. Simplified for this map. Properties rewritten for this product.`

Link GRID3 (`https://grid3.gov.ng/` or the dataset URL recorded in the licence note),
geoBoundaries (`https://www.geoboundaries.org/`), and
`https://creativecommons.org/licenses/by/4.0/`. Say that the outlines were simplified and
that properties were rewritten.

Public copy stays civic. Do not use the Nigerian coat of arms. Do not call the outlines
survey-grade. Flags remain hypotheses; polygon height is still tender value or open-flag
density from spec 0035.

## 4. Data contracts / schemas

Vendored GeoJSON (`web/public/geo/nga-adm1.geojson`):

```ts
type Adm1FeatureProperties = {
  state_code: string; // "LA", "FC", … matches nigeria_states.json
  name: string;       // product name from nigeria_states.json, e.g. "FCT"
};

type Adm1Feature = {
  type: "Feature";
  properties: Adm1FeatureProperties;
  geometry:
    | { type: "Polygon"; coordinates: number[][][] }
    | { type: "MultiPolygon"; coordinates: number[][][][] };
};

type Adm1Collection = {
  type: "FeatureCollection";
  features: Adm1Feature[]; // length 37
};
```

Sidecar (`web/public/geo/nga-adm1.meta.json`):

```ts
type Adm1Meta = {
  source: "geoBoundaries gbOpen NGA ADM1 / GRID3";
  source_api: string;
  download_url: string;
  input_sha256: string;
  output_sha256: string;
  licence: "Creative Commons Attribution 4.0 International (CC BY 4.0)";
  simplified: true;
  simplify_tool: string;
  simplify_parameters: string;
  feature_count: 37;
  bytes: number;
  gzip_bytes: number;
  built_on: string; // YYYY-MM-DD
  shape_ids: Record<string, string>; // state_code → publisher shapeID
};
```

Join:

```ts
function stateCodeFromShapeISO(shapeISO: string): string | null;
// "NG-LA" → "LA"; unknown or non NG- prefix → null

function joinAdm1Metrics(
  collection: Adm1Collection,
  rows: readonly StateMetric[],
): Adm1Collection; // properties.state_code matched to StateMetric.id
```

`stateCodeFromShapeISO` runs at vendor time. The committed file already stores
`state_code`. The web join uses `properties.state_code`.

Licence note fields match `docs/licences/README.md`: publication URL, licence phrase as
read, date read, signer. The signer line must be `Signed by: human:founder-…`. Agents
must not sign.

No Postgres migration. No Memgraph write. No change to `PublicMapState`.

## 5. Acceptance criteria (testable)

- [ ] Implementation PR adds `docs/licences/nigeria-adm1-geojson.md` whose licence phrase
      matches the GRID3 / geoBoundaries CC BY 4.0 phrases in §3.1, with URL and date read,
      and with `Signed by: human:founder-…`. Agents must not sign that record. No GeoJSON
      is committed without that founder-signed file. If the live GRID3 or geoBoundaries
      phrase is no longer CC BY 4.0, stop and do not vendor.
- [ ] `web/public/geo/nga-adm1.geojson` is a FeatureCollection of 37 features whose
      `state_code` set equals the 37 codes in `nigeria_states.json`.
- [ ] Every geometry is Polygon or MultiPolygon with closed rings; coordinates are
      lon/lat; FCT is present as `FC` with product name `FCT`.
- [ ] Simplification is topology-preserving: shared state borders stay coincident after
      simplify and coordinate rounding. Independent per-polygon simplification is rejected.
      The national-zoom visual check in §6 still applies.
- [ ] Vendored file is ≤ 400 KiB and gzip ≤ 150 KiB; sidecar SHA-256 matches the file.
- [ ] `/map` metric mode uses `GeoJsonLayer` with `extruded: true` when the file loads.
- [ ] Elevation and fill still follow `elevationForMetric` / `columnFillColor` for the
      active metric, including selected state and relative national ceiling.
- [ ] Clicking a polygon selects that state in the existing detail panel; focus facet
      still filters to one state.
- [ ] Coverage mode still uses centroid scatter markers, not extruded polygons.
- [ ] If the GeoJSON file is missing, the request fails, or the file fails the §4
      contract (invalid JSON, wrong feature count, or a bad `state_code` set), `/map`
      keeps `ColumnLayer` and shows the outlines-unavailable note. Do not invent polygons.
- [ ] `/map` shows the §3.4 attribution with working links to GRID3 or the recorded
      dataset, geoBoundaries, and CC BY 4.0.
- [ ] The web app does not request geoBoundaries, GRID3, or HDX hosts for boundaries.
- [ ] `/v1/map/states` response shape is unchanged.
- [ ] `pnpm --filter @naijaledger/web lint typecheck test` pass.
- [ ] No Mapbox token. No coat of arms.

## 6. Risks & mitigations

- **Licence drift.** Re-read GRID3 and geoBoundaries phrases at vendor time. If they are
  no longer CC BY 4.0, stop.
- **Attribution hidden.** `/map` currently turns off the MapLibre attribution control.
  Boundary credit is a required footnote, not only a map control.
- **Gaps after simplify.** Topology-preserving simplify; visual check at national zoom
  that shared borders still meet.
- **FCT name mismatch.** Join on `NG-FC` → `FC`. Display `FCT` from `nigeria_states.json`.
- **Operational vs official borders.** Copy says GRID3 operational outlines. Do not claim
  OSGOF survey lines.
- **Bundle weight.** Serve GeoJSON as a static file, not a JS import. Enforce the size
  budget in tests.
- **WebGL in jsdom.** Keep mocking `NigeriaMap` in route tests; unit-test join, budget,
  and a layer-id helper.
- **Demo vs live.** Polygon height uses the same live/demo `StateMetric` rows as columns.
  Existing demo / waiting banners stay.

## 7. Open questions

None blocking. Licence phrases for the chosen source were read on 2026-12-30. The
implementation PR still needs a founder-signed `docs/licences/` record
(`Signed by: human:founder-…`) before vendoring. Agents must not sign that record.
ADM2 polygons stay out of this ticket.
