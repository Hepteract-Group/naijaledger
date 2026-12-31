# Spec 0098 — Ogun awards JSON API loader

- **Epic / Issue**: E2 / E5 / [#200 spec: Ogun awards JSON API loader](https://github.com/Hepteract-Group/naijaledger/issues/200). Part of #2 and #5.
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no for mapping. Founder reuse is decided (§7). Later implementation must not seed, approve, or enable the Ogun API until a founder-signed `docs/licences` record for that host is on `main`. Only the founder signs those records.

This spec PR writes the contract only. It does not implement the loader, change `catalog.py`, seed or enable a source, sign a licence, write live Memgraph, or touch `naijaledger_demo`. Spec [0041](0041-ocp-state-bulk-awards.md) still leaves #200 out because the API publishes no licence phrase. Spec [0090](0090-state-awards-adapter-kit.md) still lists #200 as an unseeded trap path. This spec PR does not edit those files and does not seed the Ogun host.

## 1. Problem

Ogun has no portal row in `catalog.py`. Explore has no Ogun award rows. The homepage `https://eprocurements.ogunstate.gov.ng/` is a JavaScript shell. The public UI at `https://eprocurements.ogunstate.gov.ng/open_data` renders the same award table the JSON API feeds.

The public leaf is `GET https://api.eprocurements.ogunstate.gov.ng/api/awards/data`. No login. Spec 0041 and the 2026-10-01 learning note left this path held because no licence or terms were published. On 31 December 2026 the founder decided: ingest and republish the public `/api/awards/data` rows. Do not wait for an explicit licence or FOI for this spec. Do not invent a signed `docs/licences` record. Do not email Ogun State.

A probe on 31 December 2026, about 11:48–11:52 Europe/London (UTC+0), reconfirmed the leaf. The JSON has no `licence`, `license`, or PDDL phrase. `GET /api/awards` still returns HTTP 401. `GET /api/get_awards` is public and paginated, but `company_name` on that list is an id or id-array, not a contractor name.

Derives from `docs/architecture/SYSTEM_DESIGN.md` P1 (archive before parse), P2 (provenance), P3 (no unverified public claims), §4.2–4.7, `docs/architecture/data-model.md`, `specs/0012-ocds-normalizer.md`, `specs/0040-govspend-payments.md` (`fetch_method=api`), and `.cursor/rules/provenance-and-verification.mdc`. Probe notes: `docs/learnings/2026-10-01-missing-state-procurement.md`.

## 2. Scope & non-scope

- **In scope** (the later implementation PR that satisfies this spec)
  - Fetch `GET https://api.eprocurements.ogunstate.gov.ng/api/awards/data` only.
  - Archive the JSON bytes and write a `fetch_record` before parse.
  - Map only fields present on that payload. Unknown or id-only party fields stay unresolved. Do not invent contractor names, ministry names, OCIDs, or amounts. When the ministry name cannot be resolved, store the buyer label `Unknown buyer`. Do not skip that row.
  - Convert mapped rows to an OCDS release package and load with `identity="legacy"`.
  - Upsert on the publisher award `id`. Printed `ocid` is not unique and is sometimes malformed.
  - When `procuring_entity` is a numeric id, use `mdas.name` when that object is present. When the ministry name cannot be resolved, store the buyer label `Unknown buyer`. Do not store `mdas` contact person, email, or phone. Do not skip the row.
  - When `company_name` is a numeric id or a JSON array of ids, write the tender and write no award. Do not store the id as a company name.
  - Convert naira amount strings with `Decimal` / `amount_to_kobo`. Never use binary float.
  - Fixture tests, no live network. Idempotent reload on publisher `id`.
  - Later implementation may fetch the public JSON to save fixtures and archive bytes before a founder-signed licence record is on `main`.
  - Later implementation may seed and enable the Ogun API only after a founder-signed `docs/licences` record for that host is on `main`.
- **Out of scope**
  - This spec PR: no loader code, no fixture commit, no `catalog.py` change, no source enable, no licence file, no live Memgraph write, no `naijaledger_demo`.
  - `GET /api/awards` (HTTP 401). Do not call it. Do not send credentials.
  - `GET /api/get_awards` as a load path. It is a check that the paginated list is not cleaner, not the source of rows.
  - `GET /api/open-document`. That endpoint returned 32 further 2021 rows on the 31 December 2026 probe. The founder decision covers `/api/awards/data` only.
  - Authenticated bidding endpoints, vendor registration, and login.
  - Resolving company ids through an unpublished lookup. `GET /api/companies` returned HTTP 404 on 31 December 2026. `companies` on every `/api/awards/data` row was null.
  - Inventing a contractor name from an id, from `/api/get_awards`, or from the HTML table.
  - Inventing a real ministry name when `mdas` is missing. The unresolved-buyer row is kept and stored with the label `Unknown buyer`.
  - Agent-written or agent-signed `docs/licences` records. Only the founder signs those files.
  - Seeding, approving, or enabling the Ogun host before a founder-signed licence record is on `main`.
  - Emailing Ogun State. Freedom of Information requests.
  - Treating the missing licence phrase as PDDL.
  - Full #239 adapter-kit migration.
  - Published claims / `review_decisions`.
  - Spec 0041 or spec 0090 edits. Those files still keep this leaf unseeded.

## 3. Design

```text
GET https://api.eprocurements.ogunstate.gov.ng/api/awards/data
  → archive JSON bytes + fetch_record BEFORE parse
  → require status true and data.awards a list
  → if data.total is present and disagrees with len(data.awards): record total_mismatch; load only rows present
  → for each award object:
       map fields (§3.2–3.5)
       ogun_awards_json_to_ocds_package
  → create_extraction → normalize_ocds_document
  → load_normalized_release(identity="legacy")
```

**Fetch posture.** TLS verify on. Host allowlist: `api.eprocurements.ogunstate.gov.ng` only. After each redirect, re-check the host. Callers do not pass a fetch URL. The collection URL is a constant in code. Send `User-Agent: NaijaLedger/ogun-awards`. One GET is enough for the published set observed so far. Use shared `loader_pacing` defaults, including `LOADER_MAX_RETRIES` (4 attempts per request, including the first) and the shared backoff on HTTP 429 or 5xx. This host does not override that retry count. On HTTP 401 or 403, fail closed. DNS failure is a failed fetch. Do not disable TLS verify. Do not call `/api/awards`.

`make fetch-sources` walks `http`, `scrapling`, and `playwright` only. Seed this source with `fetch_method=api` and `expected_cadence=None` so `enqueue_due_fetch_jobs` does not queue a `fetch_source` job the worker would reject (`unsupported fetch_method: api`). Loading is a dedicated command, same pattern as GovSpend (`specs/0040-govspend-payments.md`).

`robots.txt` on the API host returned HTTP 404 on 31 December 2026. That is not a published disallow. The later loader still uses only the fixed public awards URL.

On this Mac at 11:47 Europe/London the same morning, local DNS for `ogunstate.gov.ng` returned SERVFAIL / REFUSED. An independent HTTPS fetch of the same URL still returned the JSON. Later implementation treats a local DNS or HTTP failure as a failed fetch. It does not invent rows from an older probe.

### 3.1 Endpoint choice

| URL | 31 Dec 2026 | This loader |
| --- | --- | --- |
| `GET /api/awards/data` | HTTP 200 JSON. `data.awards` length 151. `data.total` 151. | load |
| `GET /api/get_awards` | HTTP 200. `total` 151, `last_page` 26, `per_page` 6. `company_name` is an id or `["1474"]`. | do not load |
| `GET /api/awards` | HTTP 401 `Unauthenticated` | do not call |
| `GET /api/open-document` | HTTP 200, 32 rows, different schema | out of scope |
| `GET /api/companies` | HTTP 404 | do not call |

Prefer `/api/awards/data`. The paginated list does not carry cleaner party names.

### 3.2 Observed payload (31 December 2026)

Envelope: `status` true, `message` `Monthly records retrieved successfully`, `data.awards`, `data.total`.

`data.total` equalled the list length (151). Award dates ran from 2019-07-24 to 2022-11-28. Publisher `id` values were unique integers (min 4, max 204).

Sample row `id` 63: `company_name` `EBENAK CABINET AND FURNITURE WORKS`, `contract_amount` `558000.00`, `description_of_contract` `RENOVATION`, `date_awarded` `2021-07-02`, `ocid` `ocds_a37654ocdsa37654 0000005`, `procuring_entity` `37`. Nested `mdas.name` was `MINISTRY OF HOUSING`. Nested `mdas` also carried a contact person, email, and phone. Those three fields are personal data. The later loader does not persist them. Fixtures used in tests omit them.

Counts on that payload:

| Observation | Count |
| --- | --- |
| Rows | 151 |
| Unique publisher `id` | 151 |
| Printed `ocid` matching `^ocds-[a-z0-9]+-.+` | 147 |
| Malformed printed `ocid` | 4 (`ocds_a37654ocdsa37654 0000005` three times; `ocds_a37654ocdsa37654 0000006` once) |
| Duplicate well-formed `ocid` | 1 value on 2 rows (`ocds-a37654-MOW-6588`, ids 130 and 133; different titles and amounts) |
| `procuring_entity` numeric id | 6 |
| Nested `mdas` object with `name` | 5 |
| Numeric `procuring_entity` and no `mdas.name` | 1 (id 62, `procuring_entity` `40`) |
| `company_name` plain or comma-separated name | 52 |
| `company_name` numeric id | 35 |
| `company_name` JSON array of numeric ids | 64 |
| `companies` non-null | 0 |
| Unparseable `contract_amount` | 0 |
| Zero `contract_amount` | 0 |

The public `/open_data` table showed the same id-only contractor cells. The ids are publisher output, not a parser bug.

### 3.3 Identity

`tenders.ocid` is unique. Printed Ogun `ocid` values are not a safe upsert key: four are malformed, and `ocds-a37654-MOW-6588` is shared by two different awards.

| Key | Rule |
| --- | --- |
| Publisher id | Integer `id` on the award object. Required. Missing or non-integer `id` skips the row and increments `skipped`. |
| `tenders.ocid` | Always `ocds-nl-og-{id}`. Prefix uses Ogun’s repo code `OG`. Set `meta.ocid_synthetic=true`. |
| Printed `ocid` | Store unchanged as `meta.publisher_ocid` when the field is a non-empty string. Do not rewrite a malformed value into a fake OCDS id. Do not invent a replacement OCID. Do not use the printed value as `tenders.ocid`. Later implementation extends the normalizer meta allowlist so `publisher_ocid` survives on `tenders.meta`. |
| `meta.publisher_award_id` | Decimal string of `id` (sample: `63`). This is the reload lookup. |
| `ocds_award_id` | `{ocid}:award:0` only when a supplier name is written. |
| Award lookup | `identity="legacy"` keys an award by `(tender_id, ocds_award_id, supplier_id)`. A drifted supplier string inserts a second award. This loader does not use `identity="ocp"`, which is the mode that updates the existing award when the supplier string drifts. |
| Reload | Same publisher `id` and the same supplier string → same synthetic OCID and the same award. Tender count does not rise. |
| Duplicate printed `ocid` | Both rows load. They have different publisher ids, so they get different synthetic OCIDs. |

Always using the synthetic OCID keeps malformed and duplicate printed OCIDs from colliding. Do not switch a later load onto the printed OCID. Do not invent a replacement OCID for a malformed printed value.

Load with `identity="legacy"`. There is no OCP Ogun archive to converge with.

`nlStateCode=OG`. `normalize_state_code("OG")` is the Ogun code in `engine/src/naijaledger/geo/nigeria_states.json`.

### 3.4 Procuring entity and `mdas`

`mdas` answers the ticket question. When `procuring_entity` is a numeric id and `mdas` is an object with a non-empty `name`, the buyer name is `mdas.name`. On the sample, `procuring_entity` `37` maps to `MINISTRY OF HOUSING`. When `mdas.id` is present, it matched the numeric `procuring_entity` on every nested object in this payload.

Rules:

- If `procuring_entity` is a non-empty string that is not all digits, use that printed string as the buyer name. Keep the printed case.
- If `procuring_entity` is all digits, use `mdas.name` only when `mdas` is an object and `name` is a non-empty string.
- If the ministry name cannot be resolved, store the tender and set the buyer name to the exact label `Unknown buyer`. Do not skip the row. Do not invent a real ministry name. Do not store a blank buyer and do not leave `tender.procuringEntity` omitted: `tenders.agency_id` is `NOT NULL`, and the current normalizer skips a tender with no resolvable buyer. Write `tender.procuringEntity.name` and the buyer party `canonical_name` as `Unknown buyer` so the later load can persist the tender. If the row also has a printed supplier name, write the award. Store the numeric `procuring_entity` on `meta.procuring_entity_id` when that field is all digits. Sample: id 62, `procuring_entity` `40`, `mdas` null. The same rule applies to any later row whose ministry name cannot be resolved. `Unknown buyer` is a loader label. It is not a published ministry name.
- Never copy `mdas.contact_person`, `mdas.email`, or `mdas.phone` into parties, meta, logs, or fixtures.
- Buyer naming uses `mdas.name` or a printed non-numeric `procuring_entity`. When the ministry name cannot be resolved, buyer naming uses the label `Unknown buyer`. Never use `mda_id` as a buyer name or as a substitute for `mdas.name`. Sample id 9: `procuring_entity` `31`, `mdas.id` 31, `mda_id` 30.
- `mda_id` is a publisher id. Store it on `meta.mda_id` when present. It is not a name. Later implementation extends the normalizer meta allowlist so `mda_id` survives on `tenders.meta`.

### 3.5 Supplier name

`company_name` is usable as a supplier name only when it is a non-empty string that is not an id.

Treat as unresolved (not a name) when, after trim:

- the string is all digits (`39`), or
- the string parses as a JSON array whose items are all numeric ids (`["595"]`, `["599","600"]`).

Unresolved supplier: write the tender, write no award, increment `supplier_unresolved`. Do not create a party named `39` or `["595"]`. Do not look up the id on another endpoint in this loader.

When the string is a printed name, store it as the supplier, including a comma-separated printed value such as `WOLEX, FEJOIS BRAND, SYLVIE E. OKEKE`. Do not split that string in v1. Empty `company_name` is also unresolved.

### 3.6 Amounts, dates, and title

- `contract_amount` is a naira decimal string. Parse with `Decimal(str(value))` then `amount_to_kobo`. Sample: `558000.00` naira → `55800000` kobo. Keep naira on the OCDS `value.amount`. Let the existing normalizer convert to kobo.
- Unparseable or empty amount → store null. Do not invent a figure. Zero is a published zero; store 0.
- `budgeted_amount` is not the award value. Store it on `meta.budgeted_amount` when it parses. Do not write it as `awards.value_amount`. Later implementation extends the normalizer meta allowlist so `budgeted_amount` survives on `tenders.meta`.
- `date_awarded` maps to `awards.awarded_at` when it parses as `YYYY-MM-DD`. Unparseable → null. Do not copy `tender_date`, `date_approved`, or `created_at` into award date.
- Title is `description_of_contract` after trim. Empty title stores the synthetic OCID, because `NormalizedTender.title` cannot be stored null. Do not invent a project name.
- `tender_id` is not unique (sample duplicates include `0000006`). Do not upsert on `tender_id`.

### 3.7 Licence gate

The API JSON publishes no licence or terms phrase. Spec 0041 recorded that. The founder decision on 31 December 2026 allows ingest and republish of the public `/api/awards/data` rows, with provenance. That decision is not a signed `docs/licences` record. This spec does not create or sign that record. Do not invent a PDDL claim.

Only the founder signs `docs/licences` records. Later implementation may fetch the public JSON to save fixtures and archive bytes. Later implementation must not insert the Ogun catalog row, must not set `approved_by` for it, and must not enable it, until a founder-signed record for `api.eprocurements.ogunstate.gov.ng` is on `main`. Do not rely on a missing `approved_by` to keep the host off: `apply_seed_catalog` auto-approves `leaf` and `catalog` rows. Do not use `approved_by=human:issue-200` or any agent signature to turn the host on.

Fixture tests may run without that record. Catalog seed, `approved_by`, and source enable may not, until that founder-signed record is on `main`.

### 3.8 Archive and provenance

Follow P1/P2: archive the `/api/awards/data` bytes and write a `fetch_records` row before parse. One successful GET is one document. Provenance for each loaded tender and award cites that `document_id`, the extraction, and a region that identifies the publisher award `id` and the request URL. Every loaded tender and award needs a `provenance_edge`.

A body that is not JSON, or whose `data.awards` is missing or not a list, is a failed fetch. Write no finance rows from it. HTTP 200 alone is not success.

If `data.total` is present and is not equal to `len(data.awards)`, increment `total_mismatch` and load only the rows present. Do not invent the missing rows.

Product default is the full published list. There is no product row cap. `max_rows` is a test / CLI cap only.

## 4. Data contracts / schemas

Implementation (not this spec PR):

- Seed, only after the licence gate: `SourceCreate` name `Ogun State e-Procurement — awards JSON`, jurisdiction `state`, region `Ogun`, category `procurement`, url `https://api.eprocurements.ogunstate.gov.ng/api/awards/data`, `fetch_method=api`, `format=json`, `ingest_role=leaf`, `expected_cadence=None`. This spec PR does not insert the seed.
- Adapter id: `ogun-awards-json`. Method version `ogun-awards-json-1`.
- Converter: `ogun_awards_json_to_ocds_package`.
- Allowed hosts: `api.eprocurements.ogunstate.gov.ng`.
- Output: OCDS release package consumed by `normalize_ocds_document` / `load_normalized_release(identity="legacy")`.
- CLI: `naijaledger-ogun-awards-load` plus `make ogun-awards-load`, only after the licence gate. A portal-load alias is allowed if the implementation keeps `fetch_method=api` and does not enqueue `fetch_source`.
- Load summary: inserted, updated, skipped, `supplier_unresolved`, `total_mismatch`.

OCDS release (one per kept publisher `id`):

- `ocid`: `ocds-nl-og-{id}`
- `tender.title` from `description_of_contract`, or the synthetic OCID when that field is empty
- `tender.procuringEntity` from §3.4. When the ministry name cannot be resolved, `tender.procuringEntity.name` is exactly `Unknown buyer`. Do not omit `tender.procuringEntity` on that row.
- `tender.nlStateCode` = `OG`
- `tender.value` only when `contract_amount` parses; `tender.value.amount` in naira
- `awards[0].id` = `{ocid}:award:0` when a supplier name is written
- `awards[0].date` when `date_awarded` parses
- `awards[0].value` only when `contract_amount` parses; `awards[0].value.amount` in naira
- parties: buyer from §3.4, including the `Unknown buyer` party when the ministry name cannot be resolved; supplier from §3.5 when a name exists
- `meta.ocid_synthetic` = true
- `meta.publisher_award_id` = string of `id`
- `meta.publisher_ocid` = printed `ocid` when present
- `meta.portal` = `ogun-awards-json`
- `meta.method_version` = `ogun-awards-json-1`
- `meta.procuring_entity_id` when the printed procuring entity is numeric
- `meta.mda_id` when `mda_id` is present
- `meta.budgeted_amount` when that field parses

Current `normalize_ocds_release` copies only an allowlist of release meta keys onto `tenders.meta`. That allowlist already includes `ocid_synthetic`, `publisher_award_id`, `portal`, and `method_version`. It does not include `publisher_ocid`, `procuring_entity_id`, `mda_id`, or `budgeted_amount`. Later implementation extends the allowlist so every meta key this spec requires actually survives on `tenders.meta`. Do not invent a replacement OCID to work around a dropped `publisher_ocid`.

Provenance: `method=json`, `derivation=extracted`, `confidence=1`. Region:

```json
{"publisher_award_id": "63", "url": "https://api.eprocurements.ogunstate.gov.ng/api/awards/data"}
```

Fixture files must contain at least two real public rows from `/api/awards/data`, including one named-supplier row and one id-only supplier row. Include award id 62, or another real row whose ministry name cannot be resolved, so the `Unknown buyer` path is tested. Strip `mdas.contact_person`, `mdas.email`, and `mdas.phone` before check-in. Do not invent cells.

## 5. Acceptance criteria (testable)

Spec PR (this change):

- [ ] This file exists at `specs/0098-ogun-awards-json-api.md` and follows `specs/TEMPLATE.md` sections.
- [ ] Spec records the 31 December 2026 founder decision: ingest and republish the public `/api/awards/data` rows. It does not wait for an explicit licence or FOI to write this spec. It does not invent a signed `docs/licences` record.
- [ ] Spec chooses `/api/awards/data`, states the upsert key (publisher `id` / synthetic `ocds-nl-og-{id}`), and states the malformed-`ocid` and numeric-`procuring_entity` rules.
- [ ] Spec says `mdas.name` is the ministry name when `procuring_entity` is numeric and `mdas` is present, and that contact person, email, and phone are not stored.
- [ ] Spec records the 31 December 2026 founder decision for award id 62 and any later unresolved ministry: store the exact buyer label `Unknown buyer`, do not invent a real ministry name, and do not skip the row.
- [ ] Spec forbids calling `/api/awards`.
- [ ] Spec forbids seeding, approving, or enabling the Ogun host until a founder-signed `docs/licences` record is on `main`.
- [ ] No engine, catalog, licence, or loader code in the spec PR. `catalog.py` is unchanged.

Implementation PR (later; not this spec PR):

- [ ] Fixture JSON from `/api/awards/data` loads at least two rows. No live network. Sample named row `id` 63 stores amount `55800000` kobo when that fixture amount is `558000.00`. Amount parse uses `Decimal`, not binary float.
- [ ] Re-load of the same fixture does not duplicate tenders. Lookup is publisher `id` / synthetic OCID `ocds-nl-og-{id}`.
- [ ] A fixture row with malformed `ocid` `ocds_a37654ocdsa37654 0000005` still loads, with `tenders.ocid` = `ocds-nl-og-{id}` and `tenders.meta.publisher_ocid` equal to the printed malformed string. The loader does not invent a replacement OCID.
- [ ] After `normalize_ocds_document` / `load_normalized_release`, `tenders.meta` still contains every meta key this spec requires: `ocid_synthetic`, `publisher_award_id`, `publisher_ocid`, `portal`, `method_version`, and, when present on the source row, `procuring_entity_id`, `mda_id`, and `budgeted_amount`. The test fails if any of those keys is dropped.
- [ ] Two fixture rows that share printed `ocid` `ocds-a37654-MOW-6588` write two tenders.
- [ ] Load uses `identity="legacy"`. Award lookup includes `supplier_id`. A second payload with the same publisher `id` and a drifted supplier string inserts a second award under that identity.
- [ ] A fixture row with `procuring_entity` `37` and `mdas.name` `MINISTRY OF HOUSING` stores that ministry name as the buyer. The stored party and meta do not contain the nested contact person, email, or phone.
- [ ] Buyer naming does not use `mda_id`. Fixture id 9 stores buyer from `mdas.name` for `procuring_entity` `31`, and stores `mda_id` `30` only on meta.
- [ ] A fixture row with numeric `procuring_entity` and no `mdas.name` writes a tender whose buyer party `canonical_name` is exactly `Unknown buyer`. The tender is stored. The row is not skipped. The stored buyer is not a real ministry name. Sample: id 62. If that fixture row has a printed supplier name, the award is stored.
- [ ] A fixture row whose `company_name` is `39` or `["595"]` writes a tender and zero awards. The loader does not create a party with that id string.
- [ ] Loader does not request `/api/awards`, `/api/get_awards`, `/api/open-document`, or `/api/companies`. A unit test fails if the fetch hook calls any of those paths.
- [ ] Load archives the JSON bytes and writes a `fetch_record` before parse.
- [ ] Each loaded tender and award has a `provenance_edge` whose region identifies the publisher award `id`.
- [ ] `data.total` disagreeing with list length increments `total_mismatch` and does not invent rows.
- [ ] Loaded tenders store `state_code` `OG`.
- [ ] Unparseable amounts stay null. No fabricated naira values.
- [ ] Unit tests use fixtures only. No live Memgraph. No `naijaledger_demo`.
- [ ] Later implementation may fetch the public JSON to save fixtures and archive bytes before the licence record exists.
- [ ] Until a founder-signed `docs/licences` record for `api.eprocurements.ogunstate.gov.ng` is on `main`, the implementation PR does not insert the Ogun catalog row, does not set `approved_by` for it, and does not enable it. `approved_by=human:issue-200` is not a signed licence record. A missing `approved_by` does not keep the host off.
- [ ] Seed uses `fetch_method=api` and `expected_cadence` null. Seeding it and calling `enqueue_due_fetch_jobs` queues no `fetch_source` job for that source id.
- [ ] Product default loads every row in `data.awards`. `max_rows` is allowed only as a test/CLI cap.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Loader calls `/api/awards` and stops on 401 | Fixed URL is `/api/awards/data`. Tests forbid the 401 path. |
| Paginated `/api/get_awards` used because it looks more official | Spec chooses `/api/awards/data`. Paginated `company_name` is an id. |
| Malformed or duplicate printed `ocid` collapses rows | Upsert on publisher `id`. Synthetic `ocds-nl-og-{id}`. Store printed `ocid` in meta. Extend the normalizer allowlist so `publisher_ocid` survives. Do not invent a replacement OCID. |
| Required meta keys dropped by the current allowlist | Later implementation extends the allowlist for every meta key this spec requires. Acceptance fails if a required key is missing after load. |
| `mda_id` used as a ministry name | Buyer naming uses `mdas.name` or a printed non-numeric `procuring_entity`. Store `mda_id` only as a publisher id. |
| Drifted supplier treated as an in-place award update | `identity="legacy"` keys awards by supplier. A drifted supplier string inserts a second award. |
| Numeric `procuring_entity` stored as a ministry name | Use `mdas.name` when present. Otherwise store the label `Unknown buyer`. Do not invent a real ministry name. Do not skip the row. |
| Unresolved buyer omitted, so the current normalizer skips the tender | Write `tender.procuringEntity.name` `Unknown buyer`. `tenders.agency_id` stays `NOT NULL`. No schema change in this spec. |
| Nested MDA email, phone, or contact person stored | Persist `mdas.name` only. Fixtures strip the personal fields. |
| Id-only `company_name` stored as a contractor | Unresolved supplier writes no award and no party named with the id. |
| Binary float rounds a naira string | `Decimal` then `amount_to_kobo`. |
| `data.total` drifts from the list | Load rows present. Record `total_mismatch`. Do not invent rows. |
| `/api/open-document` mixed into this load | Out of scope. Founder decision names `/api/awards/data`. |
| Host seeded with no signed licence record | Later implementation waits for a founder-signed `docs/licences` record on `main`. Do not insert the catalog row early. Do not rely on a missing `approved_by`. |
| Founder reuse decision treated as a signed licence file | Decision is recorded here. The signed record is a later founder-only gate. Agents must not sign. |
| Spec 0041 / 0090 still describe this leaf as held or unseeded | This spec PR does not seed it and does not edit those files. |
| Local DNS failure on `ogunstate.gov.ng` | Failed fetch. Do not invent rows from an older probe. |
| Stale 2019–2022 rows read as current awards | Coverage ends at the dates in the payload. Public claims still pass the human review gate. |

## 7. Decisions and open questions

### 7.1 Founder decision, 31 December 2026

Ingest and republish the public `/api/awards/data` rows. Do not wait for an explicit licence or FOI for this spec. Do not invent a signed `docs/licences` record. Do not email Ogun State.

Later implementation must not seed, approve, or enable the Ogun API until a founder-signed record for that host is on `main`. Fixture and archive fetches of the public JSON may run before that record exists.

Founder decision, 31 December 2026, unresolved buyer: for award id 62 and any later row whose ministry name cannot be resolved, store the exact buyer label `Unknown buyer`. Do not invent a real ministry name. Do not skip the row.

### 7.2 Closed by the 31 December 2026 probe

- Endpoint: `/api/awards/data`.
- `data.total` matched the list length (151).
- `mdas.name` carries the ministry name when `procuring_entity` is numeric and `mdas` is present.
- `/api/get_awards` does not carry cleaner party names.
- `/api/awards` is still HTTP 401.

### 7.3 Still open

- **Signed licence record (blocking for seed and enable, founder only).** Only the founder may sign a `docs/licences` record for `api.eprocurements.ogunstate.gov.ng`. Until that signed note is on `main`, later implementation must not seed, approve, or enable the host. Mapping in this spec stays as written.
- **Company-id lookup (non-blocking for this loader).** 99 of 151 rows on 31 December 2026 had an id-only `company_name`. This loader does not resolve those ids. A later ticket may add a public name lookup if one appears. Until then, those rows stay tenders without awards.
- **`/api/open-document` (out of scope).** 32 further 2021 rows. Not part of the founder decision recorded here.

Spec 0041’s “no licence” note and spec 0090’s trap-host list stay unchanged until a later docs PR after this spec is on `main`.
