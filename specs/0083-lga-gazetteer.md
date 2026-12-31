# Spec 0083 — ADM2 LGA gazetteer for validated facet values

- **Epic / Issue**: E10 follow-up / #159 (succeeds spec 0034 / #151)
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — lawful ADM2 source and licence were confirmed on 2026-12-30 (see §3.1). Implementation still fails closed until a signed `docs/licences/` record exists. Signing that record is a later human act, not a missing source pick.

## 1. Problem

Explore, Sources, Map, and Graph already filter by `state`, `lga`, and `year` (`specs/0034-geo-year-facets.md`). Spec 0034 stored `tenders.lga` as trimmed portal free text and deferred an official ADM2 table. Portal strings drift (`ADO-EKITI` vs mixed case), `GET /v1/tenders?lga=` uses `ILIKE '%…%'`, and `GET /v1/facets` returns distinct free-text values capped at 200. Six Local Government Area (LGA) names in the confirmed source appear in more than one state, so a national free-text match can attach the wrong place.

Issue #159 asks for a seed table, a normalize match, and honest unknown handling. Do not invent LGA names. Keep the canonical match null when unmatched.

Derives from `docs/architecture/SYSTEM_DESIGN.md` §4.1–4.2 (registry, capture-and-archive) and §4.7 (canonical store), `docs/architecture/data-model.md` (`tenders`, provenance), and the ADM2 follow-up named in spec 0034 §2 and §7.

## 2. Scope & non-scope

- **In scope**
  - Seed a Postgres ADM2 gazetteer from the Common Operational Dataset — Administrative Boundaries (COD-AB) Nigeria XLSX named in §3.1. Names and P-codes come only from that file.
  - Capture-and-archive the XLSX (`fetch_records` + content hash) before parse. Provenance on each gazetteer row.
  - Map each COD-AB ADM1 name to an existing two-letter `state_code` via `engine/src/naijaledger/geo/nigeria_states.json` names and aliases.
  - Deterministic match of portal `tenders.lga` + `tenders.state_code` onto one gazetteer row. No fuzzy match. No invented aliases.
  - Keep the printed portal string. Write canonical match fields only on a unique in-state hit. Unmatched → those fields stay null.
  - `GET /v1/facets` LGA list: gazetteer `adm2_name` values only (validated). Sort A–Z. Drop the 200-row cap.
  - `GET /v1/tenders?lga=` matches the canonical P-code / gazetteer name, not substring `ILIKE`.
  - Attribution required by Creative Commons Attribution for Intergovernmental Organisations (CC BY-IGO).
  - Fixture tests from a trimmed extract of the archived XLSX. No live network in unit tests. Isolated test database. Do not write live Memgraph. Do not touch `naijaledger_demo`.
- **Out of scope**
  - ADM1 or ADM2 polygon GeoJSON, map extrusions, or simplification (#163).
  - ADM3 ward seed. COD-AB notes say Admin level 3 is operational and partial.
  - GRID3, geoBoundaries, GADM, OpenStreetMap, or any second gazetteer in v1.
  - Filtering parties, flags, awards, or payments by LGA join.
  - Election polling-unit hierarchy (E11).
  - Rewriting portal adapters to emit P-codes.
  - Public claim publication. Gazetteer names are reference labels, not findings.
  - Hand-typed LGA lists, Wikipedia lists, or agent-authored alias tables.

## 3. Design

```text
Signed docs/licences/cod-ab-nga-adm2.md
  → GET COD-AB XLSX (fail closed if record missing or licence phrase drifts)
  → archive bytes + fetch_records + documents
  → parse sheet nga_admin2 only
  → lga_gazetteer (774 rows expected for this release)
  → match tenders with state_code + printed lga
  → tenders.lga_pcode / lga_canonical set or left null
  → GET /v1/facets lgas = distinct lga_canonical
  → GET /v1/tenders?lga= canonical name or P-code
```

### 3.1 Lawful source and licence (looked up 2026-12-30)

Primary source for v1: Humanitarian Data Exchange (HDX) dataset **Nigeria - Subnational Administrative Boundaries**, package `cod-ab-nga`.

| Field | Value read |
| --- | --- |
| Dataset page | https://data.humdata.org/dataset/cod-ab-nga |
| HDX CKAN | `GET https://data.humdata.org/api/3/action/package_show?id=cod-ab-nga` |
| Package id | `81ac1d38-f603-4a98-804d-325c658599a3` |
| Publisher | OCHA Field Information Services Section (FISS) |
| Dataset source line | Office for the Surveyor General of the Federation of Nigeria (OSGOF), Ehealth, United Nations Cartographic Section (UNCS) |
| HDX `license_id` | `cc-by-igo` |
| Licence phrase as read | Creative Commons Attribution for Intergovernmental Organisations (CC BY-IGO) |
| Licence URL as read | http://creativecommons.org/licenses/by/3.0/igo/legalcode |
| HDX metadata_modified | 2026-12-18T15:27:07 (UTC) |
| Name file for v1 | `nga_admin_boundaries.xlsx` |
| XLSX resource | https://data.humdata.org/dataset/81ac1d38-f603-4a98-804d-325c658599a3/resource/3da76c47-38dd-4888-93bf-d84e57a3129e/download/nga_admin_boundaries.xlsx |
| XLSX bytes / sha256 on 2026-12-30 | 348560 / `351abf10f64b0c868efd85ba7f9d913895ab06246ae36f63d7e77105eec5cc44` |

CC BY-IGO allows share and adapt for any purpose, including commercial, if attribution is given, a licence link is provided, and changes are indicated. The licensor must not be presented as endorsing NaijaLedger.

File check on 2026-12-30 (lookup only; this spec PR does not commit the XLSX):

- Sheets include `nga_admin1` (37 data rows) and `nga_admin2` (774 data rows).
- `nga_admin2` headers used: `adm2_pcode`, `adm2_name`, `adm2_name1`, `adm2_name2`, `adm2_name3`, `adm1_pcode`, `adm1_name`, `version`, `updated`, `valid_from`, `valid_to`.
- 774 unique `adm2_pcode` values; 774 unique `(adm1_name, adm2_name)` pairs; no empty ADM2 name or P-code; no same-state duplicate names.
- Six `adm2_name` values occur in more than one ADM1. Match must be scoped by state.
- `adm2_name1` / `adm2_name2` / `adm2_name3` were empty on every ADM2 row in this file. v1 does not invent replacement aliases.
- ADM1 includes `Federal Capital Territory`, which already maps to `FC` through the existing alias `federal capital territory`.

HDX caveats to keep: the ADM2 feature named Bakassi (`NG009005` in the caveat text; store the P-code the XLSX prints) is noted as uninhabited in COD-PS. Seed the row if the XLSX prints it. Do not drop or rename it.

COD-AB methodology on HDX: Nigeria ADM0–ADM2 boundaries from OSGOF, reviewed with ward inputs. This spec treats that published COD-AB list as the v1 gazetteer. It does not claim a separate National Population Commission legal gazette.

### 3.2 Sources checked and not used in v1

| Source | Licence read | Why not v1 |
| --- | --- | --- |
| GRID3 NGA Operational LGA Boundaries, https://www.arcgis.com/home/item.html?id=2bb616a49ee84f409427cc2143787113 | Creative Commons Attribution 4.0 International (CC BY 4.0), read from the ArcGIS item `licenseInfo` on 2026-12-30 | Lawful, 774 operational polygons. Not the COD-AB P-coded name table. Polygons belong with #163 if ever used. |
| geoBoundaries gbOpen NGA ADM2, https://www.geoboundaries.org/api/current/gbOpen/NGA/ADM2/ | CC BY 4.0; `boundarySource` GRID3; `admUnitCount` 774; buildDate Nov 06, 2026 | Republication of GRID3. Extra hop. Same operational geometry family. |
| GADM, https://gadm.org/license.html | Academic and other non-commercial use only. Redistribution or commercial use needs prior permission. | Not lawful for this open product without GADM permission. Do not download. |
| HDX GeoJSON / SHP / Geodatabase of the same COD-AB package | Same CC BY-IGO as the XLSX | Same names, plus geometry. v1 needs names and P-codes only. |

If a later HDX release changes the licence id away from `cc-by-igo`, or the live phrase is no longer CC BY-IGO, skip the fetch (`skip_reason=licence_mismatch`) and do not seed.

### 3.3 Licence record gate

Implementation adds `docs/licences/cod-ab-nga-adm2.md` with: publication URL, XLSX download URL, licence phrase as read, date read, signer. Until that signed file exists, the loader records `skip_reason=no_licence_record` and does not download. This spec PR does not sign the record and does not enable a catalog source.

### 3.4 Seed rules

1. Parse only `nga_admin2`. Ignore polygon sheets and ADM3.
2. One gazetteer row per `adm2_pcode`.
3. `name` = printed `adm2_name`, trimmed. Do not rewrite spelling.
4. `state_code` = `normalize_state_code(adm1_name)`. If any ADM2 row’s `adm1_name` does not map, abort the seed. Do not guess a code.
5. Store printed `adm1_name` and `adm1_pcode` beside the mapped code.
6. Copy non-empty `adm2_name1`–`adm2_name3` into `name_alt` only when the file actually prints them. Empty stays empty.
7. Expected row count for the 2026-12-18 HDX release is 774. A different count is allowed only when a later signed fetch of the same dataset prints a different ADM2 row count. Unit tests use a trimmed fixture and expect one row per fixture P-code. A full-file seed check, when run, expects 774 for this release.
8. Re-seed is idempotent on `adm2_pcode`. A changed printed name updates the row and rewires provenance. Do not delete a P-code that disappeared; set `retired_at` and stop matching new tenders to it.
9. Do not commit the full XLSX. Commit a small fixture extract whose names and P-codes are copied from the archived file.

### 3.5 Match rules

Input: `state_code` and printed `lga` after existing `normalize_lga` (trim, collapse space, drop pure `… state` labels).

Normalize key: Unicode casefold; collapse whitespace; treat hyphen and space as the same separator; strip a trailing `lga` token if present. Do not strip other words. Do not stem. Do not fuzzy-match.

Match only gazetteer rows with the same `state_code` and `retired_at` IS NULL.

A hit requires exactly one row whose `name` or a stored `name_alt` equals the normalize key.

| Result | `tenders.lga` (printed) | `lga_pcode` | `lga_canonical` |
| --- | --- | --- | --- |
| Unique in-state hit | unchanged | gazetteer P-code | gazetteer `name` |
| No hit, missing state, or two hits | unchanged | null | null |
| Printed LGA empty / dropped by `normalize_lga` | null | null | null |

Never write a gazetteer name that the file did not print. Never copy a name from another state because the string matched there.

Run match after tender upsert and as a backfill over existing rows. Isolated DB first. Do not rebuild the live graph as part of this ticket. Graph projection may keep copying `tenders.lga` (printed) until a later ticket.

### 3.6 Facets and filters

- `GET /v1/facets` `lgas`: distinct non-null `tenders.lga_canonical`, optionally scoped by `?state=`. Sort by casefold label. No `LIMIT 200`.
- Unmatched printed strings stay off that list. They are not validated facet values.
- When `lgas` is empty, FacetBar may keep the current free-text “LGA contains…” input. That input is unmatched search, not a validated value. Substring search on printed `tenders.lga` is allowed only for that free-text path.
- When the user picks a validated facet value, `GET /v1/tenders?lga=` equals `lga_canonical` or `lga_pcode` after the same normalize key. No substring match on that path.
- URL param stays `lga`. Prefer writing the gazetteer `name` into the URL when the pick came from the validated list.
- Attribution: `GET /v1/facets` includes `lga_gazetteer` metadata (source title, publisher, licence, dataset URL). Explore shows a short credit when validated LGA options are present. Do not imply OCHA or OSGOF endorsement.

## 4. Data contracts / schemas

```sql
CREATE TABLE lga_gazetteer (
  pcode text PRIMARY KEY,              -- adm2_pcode, e.g. NGA.###.### as printed
  name text NOT NULL,                  -- adm2_name as printed
  name_alt text[] NOT NULL DEFAULT '{}',
  state_code text NOT NULL,            -- EK, LA, FC, …
  adm1_pcode text NOT NULL,
  adm1_name text NOT NULL,             -- as printed
  source_document_id uuid NOT NULL REFERENCES documents(id),
  source_version text NULL,
  valid_from date NULL,
  valid_to date NULL,
  retired_at timestamptz NULL,
  created_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL
);
CREATE INDEX ix_lga_gazetteer_state_name ON lga_gazetteer (state_code, lower(name));

ALTER TABLE tenders ADD lga_pcode text NULL REFERENCES lga_gazetteer(pcode);
ALTER TABLE tenders ADD lga_canonical text NULL;
CREATE INDEX ix_tenders_lga_pcode ON tenders (lga_pcode) WHERE lga_pcode IS NOT NULL;
```

`tenders.lga` stays the printed portal string from spec 0034.

Provenance: each `lga_gazetteer` row gets a `provenance_edges` row (`subject_type=lga_gazetteer`) to the archived XLSX document and the XLSX extraction. Tender match provenance stays on the tender’s existing portal document; the match method is recorded on the tender (`meta.lga_match` = `gazetteer_v1` or `unmatched`).

```python
def normalize_lga_key(raw: str) -> str: ...

def match_lga(
    *,
    state_code: str | None,
    printed_lga: str | None,
    rows: tuple[GazetteerRow, ...],
) -> LgaMatch:
    """Unique in-state hit or unmatched. Never invents a name."""
```

```ts
// GET /v1/facets
{
  states: { code: string; name: string }[];
  years: number[];
  lgas: string[]; // gazetteer names only
  lga_gazetteer: {
    title: string;
    publisher: string;
    licence: "CC BY-IGO";
    dataset_url: string;
  } | null; // null when the table is empty
}
```

Catalog seed (implementation, after the signed licence record): one source, `format=xlsx`, `fetch_method=http`, URL = the XLSX download in §3.1, jurisdiction `federal`, category `other`. Status stays `proposed` until the licence record is signed, then a human may approve it.

## 5. Acceptance criteria (testable)

- [ ] Loader refuses to download when `docs/licences/cod-ab-nga-adm2.md` is missing (`skip_reason=no_licence_record`).
- [ ] Loader refuses to seed when the live HDX licence id is not `cc-by-igo`.
- [ ] Successful fetch writes `fetch_records` and archives bytes before parse; sha256 is stored.
- [ ] Seed from the pinned fixture writes one row per fixture `adm2_pcode` and maps every fixture `adm1_name` to a known `state_code`, including Federal Capital Territory → `FC`.
- [ ] Seed aborts if any fixture ADM1 name cannot be mapped. No partial gazetteer commit.
- [ ] Fixture names and P-codes are copied from the COD-AB extract. Tests do not invent LGA names.
- [ ] Unique in-state match sets `lga_pcode` and `lga_canonical` to the gazetteer values and leaves printed `tenders.lga` unchanged.
- [ ] Same printed name with the wrong `state_code` does not match. Cross-state duplicate names stay unmatched unless the state agrees.
- [ ] Unknown printed LGA leaves `lga_pcode` and `lga_canonical` null.
- [ ] Match is not fuzzy: a one-letter typo stays unmatched.
- [ ] `GET /v1/facets?state=` returns only gazetteer names for matched tenders in that state, A–Z, with no 200-row cap.
- [ ] `GET /v1/tenders?lga=` with a validated name returns only tenders whose `lga_canonical` matches; unmatched printed strings are excluded.
- [ ] Facets payload includes CC BY-IGO attribution when the gazetteer is loaded.
- [ ] Re-seed of the same fixture does not duplicate P-codes.
- [ ] Unit tests use the isolated test database. They do not open live Memgraph or `naijaledger_demo`.

## 6. Risks & mitigations

- Portal strings that are towns, wards, or “HQ” will stay unmatched. Facet lists get shorter. That is honest.
- COD-AB names can differ from a portal’s printed spelling. Only hyphen/space/case folding is allowed. Extra aliases wait for a printed source column.
- Six names repeat across states. State-scoped match is mandatory.
- HDX file updates can change a printed name or add a P-code. Re-fetch, re-seed, re-match. Do not hand-edit names.
- CC BY-IGO attribution missing on a public facet list would breach the licence. Attribution is part of the API contract.
- Existing `ILIKE` clients that relied on substring LGA search will see fewer hits on validated picks. Free-text fallback remains only when no validated list is available.
- Live graph still shows printed `tenders.lga` until a later projection ticket. Spec 0068 isolation rules still apply: tests must not rebuild `bolt://localhost:7687`.

## 7. Open questions

None blocking. The ADM2 source and licence for v1 are confirmed in §3.1.

Implementation still needs a signed `docs/licences/cod-ab-nga-adm2.md` before the first download. That is the standing licence-record gate, not an unconfirmed source.

Non-blocking follow-ups: ADM2 polygons (#163); ward gazetteer; graph projection of `lga_canonical`.
