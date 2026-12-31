# Spec 0089 — State OCDS portals: OpenAPI list + PackagesApi/{id} child fetch

- **Epic / Issue**: E5 / [#235 State OCDS portals: OpenAPI list + PackagesApi/{id} child fetch (Ekiti-first, portable)](https://github.com/Hepteract-Group/naijaledger/issues/235). Part of #3 / #5. Milestone v0.1b.
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — PDDL notice on the Ekiti homepage covers anonymous GET. Cap-for-first-PR is closed on the ticket. Public party `address` stays omitted until #232.

This spec PR writes the contract only. It does not implement the loader, change `catalog.py`, enable a source, write live Memgraph, or touch `naijaledger_demo`.

Spec [0032](0032-ekiti-html-portal-load.md) is the HTML `Home/Procurements` table load. This spec is the JSON path: `GET /openapi/Procurements` plus child `GET /openapi/PackagesApi/{ContractingProcessId}`.

Inventory base: `origin/main` at `f50da5ac68033e3532220a77856d552c91776677`. Live probe of the Ekiti reference host: 30 Dec 2026, about 23:44–23:52 Europe/London (UTC+0). Project notes: `docs/data-sourcer-findings.md` §§2–3, §7 DS1. Spec [0090](0090-state-awards-adapter-kit.md) already names the Ekiti OpenAPI path hooks; live fetch stays this spec. Spec [0088](0088-ocds-identity-backfill.md) is the shared-key rewrite contract; issue #208 is still open.

## 1. Problem

Ekiti already loads from the HTML awards table (spec 0032). That path has no procurement method column, cannot create `contracts` rows, and cannot store party `address`. The same host publishes anonymous OpenAPI GET JSON that carries method, category, listing status, and — when releases exist — Open Contracting Data Standard (OCDS) packages.

On 30 Dec 2026 the list returned HTTP 200, 2 802 rows (4 727 335 bytes). 1 360 rows had `NoOfPublishedReleases > 0`. 1 442 had zero published releases. `/openapi/Releases` returned HTTP 500. Swagger lists write routes (`POST /openapi/Post*`); those are out of scope.

The HTML-only adapter therefore leaves method, contract periods, and agency addresses blank even though the publisher already exposed them. #237 cannot persist package addresses until this package shape is named and the child fetch exists.

Derives from `docs/architecture/SYSTEM_DESIGN.md` §4.2–4.5 (fetch, archive, JSON ingest, OCDS normalize) and `.cursor/rules/provenance-and-verification.mdc`. Existing normalizer: `specs/0012-ocds-normalizer.md`. HTML listing fields: spec 0032.

## 2. Scope & non-scope

- **In scope** (the later implementation PR that satisfies this spec)
  - Lawful fetch and archive of the list JSON and of each child package JSON, before parse.
  - Portable source config: base URL, list path, package path template, releases deep-link template, field map. Ekiti is the first reference host.
  - Map every list row to a tender (and an award when a contractor name is present).
  - When `NoOfPublishedReleases > 0`, fetch `PackagesApi/{id}`, walk **every** release in the package, and create `contracts` only when a release actually contains contract objects.
  - Persist `contracting_process_id`, `portal_releases_url`, status, publication date, method, category, class / asset / employees / remark.
  - Persist `parties.address` when a package party provides a nonempty address. Public `/v1/parties` still omits `address` (spec 0023 / #232).
  - Idempotent reload on `ocid` / process id. Provenance edges.
  - Fixture tests. No live network in unit tests. Full uncapped load is the product default; optional CLI `--max-rows` is a smoke cap only.
- **Out of scope**
  - This spec PR: no loader, no catalog change, no source enable, no live fetch job, no Memgraph write, no `naijaledger_demo`.
  - Spec 0032 HTML table parse. The HTML seed URL stays.
  - Shared multi-state kit refactor (#239). This spec names the config seams #239 may wrap.
  - #237’s dedicated store-and-omit-address regression ticket. This spec still writes address when the package has it, because the OCDS load path already stores `parties.address`. #237 reuses the shape in §4.3.
  - Public DTO or UI change for address, method, or deep links.
  - Inventing PDFs. Empty `documents` arrays stay empty.
  - `GET /openapi/Releases` (HTTP 500 on 11 Dec 2026 and 30 Dec 2026).
  - Any `POST /openapi/Post*` route.
  - NOCOPO, TLS bypass, Corporate Affairs Commission (CAC) enrichment.
  - Enabling a second state host until a later probe confirms the same OpenAPI paths and a licence notice. Dead `*.azurewebsites.net` hosts from spec 0005 stay unseeded.

## 3. Design

```text
GET {base}/openapi/Procurements
  → archive bytes + fetch_record BEFORE parse
  → parse list rows (not an OCDS release package)
  → for each row with NoOfPublishedReleases > 0:
        GET {base}/openapi/PackagesApi/{ContractingProcessId}
          → archive bytes + fetch_record BEFORE parse
          → walk every release; do not trust only the last release
  → list row + optional package → OCDS release
  → create_extraction → normalize_ocds_document → load_normalized_release
```

The list payload is a JSON **array** of portal rows. It is not a release or a release package. `adapters._ocds_json_to_package` must not be pointed at `/openapi/Procurements`. A dedicated adapter builds releases from list rows, then overlays package facts.

`make fetch-sources` walks `http`, `scrapling`, and `playwright` only. Implementation uses a dedicated CLI (same pattern as GovSpend / OCP). Do not change the existing Ekiti HTML catalog URL in the spec PR. The later implementation PR may add a JSON leaf with `fetch_method=api` and `format=json`; it must not retire the HTML leaf in the same change unless a follow-up ticket says so.

### 3.1 Reference host (Ekiti)

| Item | Value observed 30 Dec 2026 |
| --- | --- |
| Base | `https://ocdsportal.azurewebsites.net` |
| List | `GET /openapi/Procurements` → JSON array |
| Package | `GET /openapi/PackagesApi/{id}` (`id` = `ContractingProcessId`, int32) |
| HTML deep link | `{base}/Home/Releases?ContractingProcessId={id}` |
| Licence | Homepage cites [Open Data Commons Public Domain Dedication and License (PDDL) v1.0](https://opendatacommons.org/licenses/pddl/1-0/) |
| Auth | none on the GETs above |
| TLS | verify on |

Join key is `ContractingProcessId`. There is no `/ocds/{ocid}` URL. List `Ocid` matched package `releases[].ocid` on the sampled processes.

Homepage PDDL covers anonymous GET of these public JSON routes. Implementation records that phrase in seed notes / a licence file if the repo’s then-current licence rule requires one. This spec PR does not add that file.

Fixed host allowlist in code. Callers do not pass a URL. Server-Side Request Forgery (SSRF): scheme + host check before GET.

### 3.2 List row → canonical fields

API spellings keep the publisher typos `ProcumentMethodName` and `ProcumentCategoryName`.

| List field | Canonical |
| --- | --- |
| `Ocid` | `tenders.ocid`. Skip the row if it does not match `ocds-…`. Keep `/` in the Open Contracting ID (OCID). |
| `ContractingProcessId` | `tenders.meta.contracting_process_id` (integer as stored). |
| — | `tenders.meta.portal_releases_url` = `{base}/Home/Releases?ContractingProcessId={id}` |
| `ProjectTitle` | `tender.title`. Empty title → store the `ocid`. Do not invent a title. |
| `ProcuringEntityName` or `MDA` | buyer / procuring-entity party. `MDA` is the publisher field for ministry / department / agency. |
| `ContractorName` or `ContractorDisplay` | supplier party. Empty → write the tender, write no award. |
| `ContractAmount` | naira → kobo via the existing major→minor path. `0` stays 0. Unparseable → null. Do not use `BudgetAmount` as the award value. |
| `ProcumentMethodName` | `tenders.method` via `map_procurement_method` after casefold (`Direct`→`direct`, `Open`→`open`, `Selective`→`selective`). Unknown → null; keep raw in `tenders.meta.procurementMethod`. |
| `ProcumentCategoryName` | `tenders.meta.procurement_category` |
| `ContractStatus` | `nlStatusRaw` / `meta.status_raw`; display via `normalize_portal_status` |
| `CreatedOn` or `CreatedOnDisplay` | `meta.publication_date` ISO date. Year outside 1990–2100 → null. |
| `AwardDate` | `awards.awarded_at` when parseable and year in range |
| `ProcurementYear` | `nlFiscalYear` |
| `Location` | `nlLga` when `normalize_lga` accepts it; else leave lga null. Store the raw location in meta only if a later ticket asks. |
| `OrganizationTypeText` | supplier `meta.portal_class` and tender `meta.portal_class` |
| `AssetRangeTitle` | supplier `meta.portal_asset_range` |
| `NoOfEmployee` | supplier `meta.portal_employee_count` as a decimal string (`"30"`, `"0"`). `0` is a published value. |
| `Remark` | `meta.portal_remark` when nonempty and not `~` / `-` / `—` / `n/a` |
| `nlStateCode` | from source config (`EK` for the Ekiti reference host) |

Do **not** persist `CreatedBy` or `LastUpdatedBy`. On 30 Dec 2026, 1 886 list rows carried those fields; sampled values were operator email addresses.

List row counts on 30 Dec 2026 (observational, not a product cap): method Direct 1 461 / Open 1 025 / Selective 316; status `Valid` 1 948, `valid` 849, `completed` 2, `COMPLETED` 1, `VALID` 1, `Ongoing` 1; 13 rows had `ContractAmount` 0.

### 3.3 Package child fetch

Fetch a package only when `NoOfPublishedReleases > 0`. A zero-release package on this host is a short object: `publishedDate` `0001-01-01T00:00:00Z` and `releases: []`. Do not create contracts from that object. Do not treat `publishedDate` year 0001 as a real date.

A package with releases is still often thin. In a 30 Dec 2026 scan of every multi-release process plus the 40 newest nonzero processes (239 ids; one id returned HTTP 500), only **4** packages contained any `contracts[]` object. The last release in a multi-release package is often a planning stub with empty `parties` / `awards` / `contracts`. Example: process `4081` has three releases; only release index 0 carries the contract.

Rules:

1. Walk every release. Collect contracts, awards, parties, and addresses from all of them.
2. Create a `contracts` row only when some release has a contract object **and** a supplier and agency can be resolved (§3.4).
3. A package with releases but no contract objects creates no `contracts` row.
4. Empty `documents` arrays stay empty. Do not invent a file URL.
5. Archive every fetched package, including empty and failed-after-retry bodies that still have bytes. A transport/HTTP failure records a skip for that process id and continues. One HTTP 500 on process `1259` occurred this pass.

Pacing uses `loader_pacing` (delay, backoff, concurrency). That is not a row cap. Product default is the full list and every package with published releases. Optional `--max-rows` is smoke-only.

On 429 / 5xx, retry with backoff. Stop the job on 401 / 403. Do not call write routes.

### 3.4 Supplier fill on package awards and contracts

Sampled package awards and contracts omitted `suppliers`. Example process `1150` (real award, not the UNDP demo): list contractor `Yeelda Integrated Services Limited`; package party `YEELDA INTEGRATED SERVICES LTD` with role `Payee` only; award and contract have no `suppliers`; contract `period` and `dateSigned` are present; `documents` is `[]`.

Current `normalize_ocds_release` skips an award with no suppliers and a contract with no supplier. Feeding a raw package into that function would drop the contract period.

The HTML adapter stores the listing contractor cell as the supplier. On current `main`, Ekiti HTML loads with `identity="legacy"`, and award lookup includes `supplier_id`. Get-or-create stays `(party_type, lower(canonical_name))`. Those two spellings are different party keys. The JSON path must use the list or HTML contractor name when that name is present, so HTML and JSON share one supplier party and one award.

Before normalize, resolve the supplier name for each award / contract:

1. If the list row has `ContractorName` or `ContractorDisplay`, or the HTML listing contractor name is already the stored supplier for that `ocid`, use that same string. Do this even when the package already has a `suppliers` array.
2. Only when that contractor name is absent, use package parties whose roles include `Supplier`, `Tenderer`, or `Payee` (case-insensitive).
3. If still none, skip that award/contract and record the skip. Do not invent a supplier name.

Copy the resolved supplier onto the OCDS `suppliers` array so the existing normalizer can emit the row. Same fill for awards so the rewritten `contracts.awardID` can link. Do not fuzzy-merge the package Payee spelling with the list contractor name. The package party name may stay in award or contract meta for debug; it is not the party key when the list or HTML contractor name is present.

### 3.5 Party roles and address

Live packages print roles with spaces: `Procuring entity`, `Review body`. Current `ocds.py` agency roles are `buyer` and `procuringentity` (no space) after `.lower()`. A raw package would type `"Procuring entity"` as `company`.

Implementation must treat these casefolded roles as agency: `buyer`, `procuringentity`, `procuring entity`, `payer`, `review body`. `Payee` on this host is the contractor; type it `company` unless a supplier role is also present.

Observed address object (Ekiti Bureau of Public Procurement (BPP), processes `4081` / `3133` / `3107` / `1150`):

```json
{
  "streetAddress": "Government House,\r\nOke-Bareke,\r\nAdo-Ekiti,",
  "locality": "Ado-Ekiti ",
  "region": "Ekiti State",
  "countryName": "Nigeria"
}
```

Persist `parties.address` only when the value is a dict and at least one string field is nonempty after strip. Empty `{}` is absent. Null-never-erases: do not overwrite a stored address with `{}` or null. #237 reuses this rule and the field names in §4.3. Public API still omits `address`.

### 3.6 Load identity and HTML coexistence

Stamp `source_kind=live_portal` on tender / award / contract meta, same as other live portal loads.

On `main` at inventory time, the Ekiti HTML adapter loads with `identity="legacy"` (`adapters.py`) and writes one award id `{ocid}-award`. Award lookup on that path is `(tender_id, meta->>'ocds_award_id', supplier_id)`. This JSON path uses that same identity argument, the same stored award id, and the §3.4 supplier name so HTML and JSON upsert one tender and one award per `ocid`. Same stored award id alone is not enough: a different supplier party still inserts a second award while lookup includes `supplier_id`. If a shared-key identity rewrite (#208 / spec 0088) has already landed when implementation starts, both paths must already be on those keys. Do not invent a third identity scheme. Tender uniqueness stays `tenders.ocid`. Spec 0088 does not rewrite award-id strings.

Sampled packages print publisher award ids that are small integers, not `{ocid}-award`: process `1150` award `"12"`; process `4081` awards `"19"` and `"20"`. Storing those integers as `meta.ocds_award_id` would leave the HTML row and the JSON row as two awards for one OCID. Rules:

1. The stored Ekiti award id is `{ocid}-award`, matching the HTML adapter.
2. Later implementation rewrites both `awards[].id` and `contracts[].awardID` to that stored `{ocid}-award` before load. Current `load_normalized_release` looks up `award_id_by_ocds[contract.award_ref]`, and `award_ref` is the publisher `awardID` (`"12"`, `"19"`). Leaving `awardID` as the publisher integer stores the contract with a null award link.
3. Keep each package `awards[].id` in award meta as `ocds_award_id_raw`, or as `ocds_award_ids_raw` when more than one publisher award id is present. Keep the publisher `contracts[].awardID` in contract meta as `ocds_award_id_raw` when it differs from the stored award id.
4. When a package has more than one award, write one stored award. Prefer the award whose publisher id equals a contract’s publisher `awardID`, chosen before that `awardID` is rewritten. If none match, use the earliest release’s award. List the other publisher award ids in the load summary. Do not create a second award row in this ticket. Process `4081` award `"20"` is `unsuccessful` and has no contract; award `"19"` is the contract-linked award.
5. A list-only award (contractor present, no package award) also uses `{ocid}-award`.

Contract ids on the same samples are publisher integers (`"10"`, `"16"`). HTML does not create contracts. While `identity="legacy"` is current, store the publisher contract id as other legacy loaders do, and keep the raw id in meta. If #208 has landed, namespace `{ocid}:{publisher_id}` with `ocds_contract_id_raw`.

The HTML loader and this JSON path share OCIDs. Reload must upsert the same tender. JSON may fill `method` and contracts that HTML left empty. JSON must not blank a stored HTML field with null.

Party names can differ by source (`YEELDA INTEGRATED SERVICES LTD` vs `Yeelda Integrated Services Limited`). Get-or-create stays `(party_type, lower(canonical_name))`. Do not fuzzy-merge in this ticket. Because those strings do not match, the JSON path must write the list or HTML contractor name whenever that name is present (§3.4). An HTML-then-JSON or JSON-then-HTML reload of the same Ekiti `ocid` then leaves one award row.

### 3.7 Portable config (seams for #239)

```python
from typing import TypedDict

class StateOcdsOpenApiConfig(TypedDict):
    source_id: str
    base_url: str                 # allowlisted host
    list_path: str                # "/openapi/Procurements"
    package_path_template: str    # "/openapi/PackagesApi/{id}"
    releases_url_template: str    # "{base}/Home/Releases?ContractingProcessId={id}"
    state_code: str               # "EK"
    field_map: dict[str, str]     # logical name → list JSON key
```

A second host is added by config only after a lawful probe confirms the same list + package paths. This spec does not name that second host.

Spec 0090’s kit config already records the same Ekiti hooks: `openapi_list_path` `/openapi/Procurements`, `openapi_package_path` `/openapi/PackagesApi/{id}`, `openapi_process_id_field` `ContractingProcessId`. Implementation may use this `TypedDict` or those kit fields. The path values stay the same. This spec PR does not edit 0090.

## 4. Data contracts / schemas

### 4.1 List payload

JSON array. One object per procurement. Required keys for a loadable row: `ContractingProcessId` (int), `Ocid` (string). Other keys observed on 30 Dec 2026 are listed in §3.2. Optional keys may be absent (`Remark`, `CreatedBy`, `FileReferenceNumber`).

### 4.2 Named package shape — `StateOcdsPackage`

#237 and later loaders reuse this name. Do not invent a second package type.

`StateOcdsPackage` is the JSON object returned by `GET /openapi/PackagesApi/{id}`:

| Field | Type | Notes |
| --- | --- | --- |
| `releases` | list of `StateOcdsRelease` | empty list = no published release |
| `publishedDate` | string | may be `0001-01-01T00:00:00Z` on empty packages |
| `version` | string | observed `"1.1"` when releases exist |
| `uri` | string | observed publisher site, not the package URL |
| `publisher` | object | `name`, `scheme`, `uid`, `uri` |
| `license` | string | observed as a site URL, **not** the PDDL URL. Do not treat this field as the licence record. |
| `publicationPolicy` | string | observed as a site URL |

Empty-package example (process `5549`, `NoOfPublishedReleases=0`):

```json
{"publishedDate": "0001-01-01T00:00:00Z", "releases": []}
```

### 4.3 `StateOcdsRelease` and `StateOcdsParty` (#237 reuse)

`StateOcdsRelease` fields used by this spec:

| Field | Use |
| --- | --- |
| `ocid` | join to the list row |
| `id`, `date`, `tag`, `initiationType` | provenance / debug; not identity |
| `parties` | list of `StateOcdsParty` |
| `buyer` | agency hint when present |
| `tender` | optional; may be absent on later releases |
| `awards` | may omit `suppliers` and `value` |
| `contracts` | may omit `suppliers`; may include `period`, `dateSigned`, `value`, `awardID`, `documents` |

`StateOcdsParty`:

| Field | Use |
| --- | --- |
| `id` | OCDS party id when present |
| `name` | required to emit a party |
| `roles` | list of strings; fold as §3.5 |
| `address` | dict or `{}`. Persist only when nonempty. Keys observed: `streetAddress`, `locality`, `region`, `countryName`. Also accept standard OCDS `postalCode` / `country` if a later package includes them. |
| `identifier`, `contactPoint` | do not require. Do not persist contact emails from these objects in v1. |

#237 reads `StateOcdsPackage.releases[].parties[]` where `address` is a nonempty dict, writes `parties.address`, and must not add `address` to public `/v1/parties`. #237 does not re-specify fetch, list mapping, or contract creation.

### 4.4 Contract object (when present)

Observed keys: `id`, `awardID`, `title`, `description`, `period`, `value`, `dateSigned`, `documents`, `milestones`, `amendments`. `status` may be null. `period` keys observed: `startDate`, `endDate`, `maxExtentDate`, `durationInDays`.

Map `dateSigned` → `contracts.signed_at`, `period` → `contracts.period`, `value.amount` → kobo. Store publisher contract id in `meta` using the identity rules in §3.6. Rewrite `contracts[].awardID` to the stored `{ocid}-award` so the contract links to that award.

### 4.5 Functions (implementation)

```python
def parse_procurements_list(data: bytes) -> list[dict]: ...
def package_url(config: StateOcdsOpenApiConfig, process_id: int) -> str: ...
def releases_page_url(config: StateOcdsOpenApiConfig, process_id: int) -> str: ...
def nonempty_party_address(address: object) -> dict | None: ...
def fill_missing_suppliers(release: dict, *, list_contractor: str | None) -> dict: ...
def list_row_and_package_to_release(
    row: dict,
    package: StateOcdsPackage | None,
    *,
    config: StateOcdsOpenApiConfig,
) -> dict: ...
```

Load summary: list rows read; packages fetched; packages empty; packages failed; contracts inserted; addresses written; skips.

## 5. Acceptance criteria (testable)

These apply to the later implementation PR, not this spec PR.

- [ ] Fixture list JSON (≥2 rows, including one `NoOfPublishedReleases=0` and one `>0`) maps `Ocid`, method, status, publication date, `contracting_process_id`, and `portal_releases_url`. Unit tests make no live HTTP call.
- [ ] `ProcumentMethodName` `Direct` / `Open` / `Selective` become `tenders.method` `direct` / `open` / `selective`. HTML-only Ekiti rows may still have null method.
- [ ] Status `valid` / `VALID` / `Valid` store raw and display `Valid` via `normalize_portal_status`.
- [ ] Empty package fixture (`releases: []`) creates no `contracts` row.
- [ ] Thin package fixture with releases and empty `contracts` creates no `contracts` row.
- [ ] Multi-release fixture whose **first** release has a contract with `period` and whose **last** release has `contracts: []` creates one `contracts` row with that period. A last-release-only walker fails this test.
- [ ] Contract fixture with missing `suppliers` still creates the contract when the list row contractor name is present, even if the package `Payee` spelling differs.
- [ ] When the list contractor name is absent, a `Payee` / `Supplier` / `Tenderer` party may supply the name. When the list contractor name is present, that list name is the stored supplier.
- [ ] Package party with the BPP-style nonempty `address` stores `parties.address`. Empty `{}` does not write `{}` and does not erase a stored address.
- [ ] Public `/v1/parties` JSON still omits `address` (spec 0023 regression).
- [ ] List fixture rows that include `CreatedBy` / `LastUpdatedBy` do not store those values on parties, tenders, or meta.
- [ ] Reload of the same fixtures does not create a second tender for the same `ocid`.
- [ ] A fixture whose package award id is a publisher integer still stores `meta.ocds_award_id` `{ocid}-award` and keeps the publisher id in `ocds_award_id_raw`.
- [ ] The same fixture rewrites `contracts[].awardID` to `{ocid}-award`. The stored contract `award_id` is not null.
- [ ] A multi-award fixture like process `4081` stores one award `{ocid}-award`, linked from the contract, and does not insert a second award for the unsuccessful publisher id.
- [ ] An HTML-then-JSON (or JSON-then-HTML) reload of the same Ekiti `ocid` leaves one award row. The fixture uses list contractor `Yeelda Integrated Services Limited` and package Payee `YEELDA INTEGRATED SERVICES LTD`. Both loads share that list contractor party. The Payee spelling does not create a second party or a second award.
- [ ] Reload of those fixtures still stores status and `tenders.method` for the sample OCIDs.
- [ ] Each loaded tender / award / contract has a provenance edge to the archived document and extraction.
- [ ] Loader requests only the allowlisted host. It does not call `/openapi/Releases` or any `POST /openapi/Post*` path.
- [ ] Default load is uncapped. `--max-rows` exists only as an optional smoke cap.
- [ ] Empty `documents` arrays do not create document URLs.
- [ ] Implementation tests do not open live Memgraph and do not use `naijaledger_demo`.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Treating the list JSON as an OCDS package | Dedicated list parser; do not reuse `_ocds_json_to_package` on `/openapi/Procurements`. |
| Last-release-only read drops contracts | Walk every release; fixture with a planning-stub last release. |
| Missing `suppliers` skips real contracts | Use the list or HTML contractor name when present; use package Payee / Supplier / Tenderer only when that name is absent; skip only if still unknown. |
| Package Payee spelling splits HTML and JSON awards | List contractor name wins. `identity="legacy"` award lookup includes `supplier_id`. No fuzzy-merge. |
| Rewriting only `awards[].id` leaves `contracts.award_id` null | Rewrite `contracts[].awardID` to `{ocid}-award` in the same step. |
| `"Procuring entity"` typed as company | Role fold includes the spaced form. |
| Empty `{}` address wipes a stored address | Persist only nonempty address dicts; null-never-erases. |
| Operator emails in `CreatedBy` | Drop those fields; do not store. |
| Over-fetch / rate limit | Pace with `loader_pacing`; retry 429/5xx; continue after a single package 500. |
| `/openapi/Releases` 500 | Do not depend on it. |
| Write APIs on the same swagger | GET only. |
| JSON load blanks HTML fields | Null-never-erases on shared `ocid`. |
| Package award id `"12"` splits from HTML `{ocid}-award` | Store `{ocid}-award`; keep publisher ids in raw meta. Spec 0088 does not rewrite award-id strings. |
| Licence field on the package is a site URL | Cite the homepage PDDL notice, not `package.license`. |
| Second state assumed without a probe | Config seams only; no second seed in this spec. |

## 7. Open questions

None blocking.

Settled:

- Cap for the first implementation PR: closed on the ticket as “bounded sample then expand”. Product default is still a full load; `--max-rows` is smoke-only, matching current portal-load CLI.
- Public address display stays #232.
- #237 reuses `StateOcdsPackage` / `StateOcdsRelease` / `StateOcdsParty` and the nonempty-address rule in §4.3.
- Ekiti HTML and JSON share stored award id `{ocid}-award`. Publisher package award ids stay in raw meta. Implementation rewrites both `awards[].id` and `contracts[].awardID` to that stored id.
- When the list or HTML contractor name is present, the JSON path uses that same supplier name. Package Payee / Supplier / Tenderer is used only when that contractor name is absent. No fuzzy-merge.
- Implementation stays parked until a later delivery pick. This PR is the spec only.
