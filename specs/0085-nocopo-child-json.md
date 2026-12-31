# Spec 0085 — NOCOPO Open-Data per-row JSON child fetch + normalize

- **Epic / Issue**: E3 / E5 / [#173 NOCOPO Open-Data per-row JSON child fetch + normalize](https://github.com/Hepteract-Group/naijaledger/issues/173)
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — founder already allowed fetch of `nocopo.bpp.gov.ng` with certificate verify off for that host only. Live per-row JSON is the route. Open Contracting Partnership (OCP) publication 64 stays on [#238 blocked: NOCOPO live JSON remains #173 (TLS); OCP publication 64 load only after licence record](https://github.com/Hepteract-Group/naijaledger/issues/238).

This spec PR writes the contract only. It does not implement the loader, enable or re-seed the source, write live Memgraph, or touch `naijaledger_demo`.

## 1. Problem

Nigeria Open Contracting Portal (NOCOPO) `/Open-Data` is already seeded as a Playwright leaf (`specs/0005-state-ocds-portal-audit.md`, `specs/0039-federal-discovery-rescope.md`). Fetch today archives the HTML shell. The Open Contracting Data Standard (OCDS) package for each row is a separate download. Spec 0008 left those child JSON actions out of catalog href discovery. Spec 0039 recorded the same gap and filed #173.

Without the child packages, federal procurement rows never reach `parties` / `tenders` / `awards` / `contracts`. Archiving the table HTML is not enough: the rendered table has no award payload, and many rows are planning-only.

Derives from `docs/architecture/SYSTEM_DESIGN.md` §4.2–4.5 (capture, archive, JSON extract, OCDS normalize), `docs/architecture/data-model.md` (fetch records, documents, provenance), `specs/0012-ocds-normalizer.md`, and `specs/0033-normalize-load-jobs.md`.

Live probe on 2026-12-30 (Europe/London), certificate verify off for `nocopo.bpp.gov.ng` only:

| Check | Result |
| --- | --- |
| TLS | `CN=*.bpp.gov.ng`, `notAfter=Sep 13 23:59:59 2026 GMT`. Verify-on fetch fails (`unable to get local issuer certificate` on this Mac; the leaf is also past `notAfter`). |
| `/Open-Data` HTML | HTTP 200 with verify off. Static HTML has the table shell and `downloadJSON`, but no `tbody` rows. Playwright renders 10 rows per page. |
| Table count | DataTables info: `Showing 1 to 10 of 99,421 entries (filtered from 99,447 total entries)`. |
| List handler | `PublishedRecordHandler.ashx` returns DataTables JSON after a same-origin `/Open-Data` cookie session (`iTotalRecords=99447`, `iTotalDisplayRecords=99421`). Bare GET with no session returned HTTP 500. OCID lives in `MDA_Code`. First-page `pb_Budget_Amount` values were `0.0`. Handler `Content-Type` is `text/html`. |
| Broken Download button | `downloadJSON(ocid)` navigates to `/downloadJson.ashx?ty=1&ocid=…`, which 302s to `/downloads.aspx?file=Exported/JSON/NocopoJson….json`. Followed body length was **0** for the July sample OCID. HTTP 200 + empty body is not a package. Current `persist_fetch_capture` would treat that 200 as `ok` unless the child path rejects empty bytes. |
| Working per-row JSON | `GET /ocdsjson.ashx?ocid={ocid}` returns an OCDS 1.1 release package with `Content-Type: text/html`. Sample planning OCID `ocds-gyl66f-0517018034-000001`: 1 882 bytes, one release, `tag=["planning"]`, no `tender`. Sample awarded OCID `ocds-gyl66f-521049001-00065`: 5 081 bytes, tender title, `procurementMethod=open`, one award, supplier `Air Separation limited`. Unknown OCID returns `{}` (2 bytes). |
| Selected-row zip | `/ocdsjson.ashx?d=1&ocid={ocid}` returns a zip whose member is the same per-row package. |
| Bulk zip | `/ocdsjson.ashx?ocid=all` returns `all….zip` (15 766 241 bytes) containing one `all….json` (220 149 760 bytes, 108 424 releases, 98 866 distinct OCIDs, 89 985 releases with no `tender`). Same publisher packages, not one document per OCID. |
| Licence page | `https://nocopo.bpp.gov.ng/license` states: Bureau of Public Procurement publishes the contract data using the ODC Public Domain Dedication and Licence (ODCPDDL). Package `license` field is `http://nocopo.bpp.gov.ng/license`. |
| `robots.txt` | Disallows `/admin/`, DNN internals, and similar. Does not disallow `/Open-Data`, `/PublishedRecordHandler.ashx`, or `/ocdsjson.ashx`. |

The July 2026 sample title from spec 0005 is still the first table row. That title is HTML listing text. The matching per-row package on 2026-12-30 is planning-only and has no tender object. Canonical rows must come from the JSON package, not from the table cells.

## 2. Scope & non-scope

- **In scope** (the later implementation PR that satisfies this spec)
  - Keep the existing seed URL `https://nocopo.bpp.gov.ng/Open-Data`, `fetch_method=playwright`, `format=html`. Do not add a second NOCOPO seed.
  - After a successful Open-Data HTML archive, discover every listed OCID from the same-origin list handler, then fetch one child JSON package per OCID from `/ocdsjson.ashx?ocid={ocid}`.
  - Archive HTML, each list-handler page, and each child JSON **before** parse. Write `fetch_records` and content-hash MinIO objects (P1).
  - Classify child packages and list-handler pages as `format=json` even when the host sends `Content-Type: text/html`.
  - Treat HTTP 200 with an empty child body as a failed fetch. Do not rely on `fetch_ok(status)` alone.
  - Normalize each archived child package with the existing OCDS path (`normalize_ocds_document` → `load_ocds_package`) and write provenance edges (P2).
  - Use the load identity that `main` already uses for NOCOPO JSON at implementation time (`legacy` today; shared OCDS keys if #208 has already landed). Do not invent a third identity mode.
  - TLS: reuse `HTTP_INSECURE_TLS_HOSTS` / `Settings.http_insecure_tls_hosts`. Certificate verify is off only for the exact host `nocopo.bpp.gov.ng`. Every other host keeps verify on.
  - Pace child fetches. Product default is the full discovered OCID set. Resume by re-requesting children and skipping normalize when the content hash is unchanged.
  - Fail closed when `docs/licences/nocopo-open-data.md` is missing, or when the live `/license` phrase is no longer PDDL.
  - Fixture tests. No live network in unit tests.
  - Keep the existing Playwright HTML archive path working.
- **Out of scope**
  - Implementing this spec in the spec PR.
  - Enabling, approving, or re-seeding the source as part of writing the spec. The implementation PR also does not change source approval; an operator load is a later step.
  - OCP publication 64, `data.open-contracting.org`, or any OCP bulk substitute (#238).
  - Using `/downloadJson.ashx` as the child URL while that endpoint returns empty files.
  - Using the bulk `ocid=all` zip as the v1 canonical archive. Per-row packages stay one document per OCID so provenance points at that OCID’s bytes.
  - Mapping Open-Data HTML table cells, or list-handler fields such as `pi_Project_Title` / `pb_Budget_Amount`, into finance rows.
  - Inventing a tender, award, amount, or supplier when the package has none.
  - Public API or UI changes. Publication stays behind the human review gate (P3).
  - Widening insecure TLS to `bpp.gov.ng`, `www.nocopo.bpp.gov.ng`, or any other host.
  - Writing live Memgraph. Loading `naijaledger_demo`.
  - Changing catalog href discovery for Lagos / Jigawa / Budget Office / NEITI.

## 3. Design

```text
Playwright GET https://nocopo.bpp.gov.ng/Open-Data
  TLS verify off only for host nocopo.bpp.gov.ng
  dismiss licence/alert modal if present
  archive HTML + fetch_record
        │
        ▼
same-origin list: PublishedRecordHandler.ashx
  cookie session from the Open-Data fetch; page with iDisplayStart / iDisplayLength
  archive each page body as format=json
  collect distinct MDA_Code values that look like OCIDs
        │
        ▼
for each OCID (paced, resumable, no product row cap):
  GET https://nocopo.bpp.gov.ng/ocdsjson.ashx?ocid={ocid}
  follow redirects only while the host stays nocopo.bpp.gov.ng
  reject empty body, "{}", non-JSON, or package whose releases do not carry that ocid
  archive JSON bytes as format=json + fetch_record
  documents.meta.discovery = parent Open-Data document/fetch + ocid
        │
        ▼
normalize_load on each child JSON document
  generic ocds-json adapter (source URL is still the Open-Data leaf)
  normalize_ocds_document → load_ocds_package
  planning-only release: archive + skip tender write; do not copy HTML title
```

`make fetch-sources` already walks Playwright sources. The implementation extends the NOCOPO Playwright fetch so a successful HTML archive continues into list discovery and child JSON fetch. Catalog href extraction is the wrong tool: Download is `onclick="downloadJSON('…')"`, not an `href`.

Playwright HTML fetch already sets `ignore_https_errors` when the URL host is allowlisted, and already refuses a final host that leaves the allowlist. Child HTTP fetches must call `create_http_client(..., url=child_url)` (or equivalent hostname allowlist). `create_http_client()` with no URL keeps verify on and cannot fetch this host while the certificate is expired.

Do not apply `catalog_discovery_max_children` (default 50) to this source. That cap would drop almost the whole federal list. Optional smoke caps may exist on a CLI flag; they are not the product default.

Do not skip a child URL merely because an older successful `fetch_record` exists. A planning package can later become an award package. Re-request the child. If the sha256 matches the last archived document, skip normalize. If the hash changed, archive the new bytes and load them.

On HTTP 429 or 5xx, wait and retry that request with the existing loader backoff. Stop the run on 401 or 403. One failed OCID does not invent a row; record the error and continue.

Licence modal: keep `dismiss_nocopo_license_modal`. On 2026-12-30 the Open-Data render showed no `#adroitAlert` modal. If a later render shows a notice, dismiss the close control already handled in code. Do not store credentials. There is no login on this path.

### 3.1 Why `/ocdsjson.ashx?ocid=` is the per-row path

#173 asks for per-row JSON packages. The table Download button is the human control, but on 2026-12-30 it produced empty files. The same portal publishes a working per-OCID OCDS package at `/ocdsjson.ashx?ocid={ocid}`. That URL is same-origin, needs no login, and returns the package for one OCID. Selected-row zip (`d=1`) is the same package inside a zip; v1 fetches the unzipped per-OCID JSON URL.

If a later probe shows `/downloadJson.ashx` returning a non-empty package whose `ocid` matches, the implementation may accept that body only after the same JSON / OCID checks. Until then, do not treat an empty Download redirect as success.

### 3.2 Planning-only packages

A large share of live rows are planning releases. The existing normalizer already skips a release with no tender object (`no tender object`) and writes no award. Keep that behaviour. Still archive the JSON. Still upsert buyer/procuring-entity parties when the package names them. Do not copy `pi_Project_Title` from the list handler onto `tenders.title`.

### 3.3 Identity and money

Load through `load_ocds_package`. Money uses spec 0012: naira major units × 100 → kobo. Missing amounts stay null. List-handler `pb_Budget_Amount` of `0.0` is not an award value.

Award and contract identity follow whatever `main` requires for NOCOPO JSON when the implementation lands. Spec 0041 currently documents NOCOPO as `identity="legacy"`. #208 may replace that with shared keys. This spec does not freeze the legacy supplier-in-key rule past that migration.

### 3.4 Licence gate

Live NOCOPO is the publisher. OCP publication 64 is a different host and a different ticket.

Before the first child load, the implementation PR adds `docs/licences/nocopo-open-data.md` with publication URL, licence phrase as read, date read, and signer, matching `docs/licences/README.md`. The 2026-12-30 phrase is the ODCPDDL sentence on `/license`. The loader re-reads `/license` (or the package `license` URL on the same host) and fail-closes if the PDDL phrase is absent. A missing licence file is `no_licence_record`: archive may still run for HTML, but finance load does not.

This spec PR does not add that licence file and does not load rows.

### 3.5 What this spec PR does not do

No engine code, no seed change, no source status change, no live fetch job, no Memgraph write, no `naijaledger_demo` connection.

## 4. Data contracts / schemas

### 4.1 URLs (constants, same origin)

| Role | URL |
| --- | --- |
| Seed / parent HTML | `https://nocopo.bpp.gov.ng/Open-Data` |
| List handler | `https://nocopo.bpp.gov.ng/PublishedRecordHandler.ashx` |
| Per-row package | `https://nocopo.bpp.gov.ng/ocdsjson.ashx?ocid={ocid}` |
| Licence | `https://nocopo.bpp.gov.ng/license` |
| Forbidden v1 child | `https://nocopo.bpp.gov.ng/downloadJson.ashx?ty=1&ocid={ocid}` while it returns empty bodies |
| Out of scope bulk | `https://nocopo.bpp.gov.ng/ocdsjson.ashx?ocid=all` |
| Out of scope mirror | OCP publication 64 |

`{ocid}` is URL-encoded. Only OCIDs discovered from the list handler (or from a fixture of that handler) are requested. Callers do not pass an arbitrary URL.

### 4.2 List-handler page

Observed keys: `iTotalRecords`, `iTotalDisplayRecords`, `aaData`. Each `aaData` row includes `MDA_Code` (OCID), `pi_Project_Title`, `DatePublished`, `pi_Package_Number`, `pi_Lot_Number`, `pb_BudgetYear`.

Walk `iDisplayStart` until it is `>= iTotalDisplayRecords`. Distinct non-empty `MDA_Code` values are the child OCID set. A row with a blank `MDA_Code` is skipped and counted.

Bare handler GET without cookies from `/Open-Data` returned HTTP 500 on 2026-12-30. After fetching `/Open-Data` into the same cookie jar, the handler returned HTTP 200 JSON, including `iDisplayStart=10`. Discovery uses that Open-Data session (Playwright on the product path), or an equivalent fixture in tests. List-handler bodies are JSON even though `Content-Type` is `text/html`.

### 4.3 Child package

Successful body is a JSON object:

```text
uri, version, publishedDate, releases[], publisher, license, publicationPolicy
```

`releases` is a non-empty list. The implementation checks that at least one release `ocid` equals the requested OCID. Extra releases for that same OCID stay in the package; `normalize_ocds_document` already walks `releases`. A body of `{}`, `[]`, HTML, or zero bytes is a failed child fetch.

Store `documents.format = json`. Store `documents.meta`:

```json
{
  "discovery": {
    "catalog_url": "https://nocopo.bpp.gov.ng/Open-Data",
    "parent_document_id": "uuid-of-opendata-html",
    "parent_fetch_id": "uuid",
    "kind": "nocopo_ocds_package",
    "ocid": "ocds-…"
  }
}
```

Handler pages use `kind: "nocopo_list_page"` and the same parent ids.

### 4.4 TLS allowlist

Already on `main`:

```text
Settings.http_insecure_tls_hosts default ["nocopo.bpp.gov.ng"]
exact host match only
```

Child fetch, list fetch, licence re-read, and Playwright HTML fetch all use that allowlist. Redirect `Location` hosts must pass the same exact-host check. `validate_probe_url` still runs (scheme + host present; localhost blocked).

Log a warning when verify is off, as `create_http_client` already does. Do not add a global verify-off switch.

### 4.5 Normalize / load

```python
# existing
normalize_ocds_document(package) -> list[NormalizedRelease]
load_ocds_package(connection, package, *, document_id, method_version, identity=...)
adapter_for_source(source_url=NOCOPO_OPEN_DATA, document_format="json")
# returns GENERIC_JSON_ADAPTER today when format is json
```

HTML Open-Data documents stay `format=html` and have no finance adapter. `normalize_load` on the HTML document remains a skip (`no_adapter`). Child JSON documents are the load inputs.

`method_version` for this path: `nocopo-ocds-json-1` (or the generic adapter version if the implementation keeps `ocds-json-1` and pins NOCOPO fixtures against it). A mapper change bumps the version so idempotent jobs re-run.

### 4.6 Fetch summary

Each NOCOPO run logs: rows listed, distinct OCIDs, child JSON archived, children skipped (hash unchanged / planning-only load skip / empty body / OCID mismatch), TLS or HTTP errors.

### 4.7 Licence record (implementation PR)

```markdown
# Licence record — NOCOPO Open Data

- **Publication URL**: https://nocopo.bpp.gov.ng/Open-Data
- **Licence URL**: https://nocopo.bpp.gov.ng/license
- **Licence phrase as read**: ODC Public Domain Dedication and Licence (ODCPDDL)
- **Date read**: <implementation date>
- **Signed by**: <human signer>
- **Decision**: Ingest and republish allowed under this record. OCP publication 64 is not covered here.
```

## 5. Acceptance criteria (testable)

Spec PR:

- [ ] `specs/0085-nocopo-child-json.md` exists, names #173, and records the live per-row URL `/ocdsjson.ashx?ocid={ocid}`.
- [ ] Spec states OCP publication 64 is out of scope and stays on #238.
- [ ] Spec states TLS verify off is exact host `nocopo.bpp.gov.ng` only.
- [ ] This spec PR changes spec text only. It does not implement fetch/load, enable the source, write Memgraph, or touch `naijaledger_demo`.

Implementation PR (later):

- [ ] Fixture Open-Data HTML plus fixture list-handler pages yield at least two OCIDs. Each OCID produces one archived child document with `format=json` and `meta.discovery.ocid`.
- [ ] A fixture child whose `Content-Type` is `text/html` but whose body is the OCDS package is stored as `format=json` and selected by the JSON adapter.
- [ ] Awarded fixture package loads parties, tender, and award through `load_ocds_package`. Reload of the same bytes does not duplicate the tender (`ocid` unique).
- [ ] Planning-only fixture (July sample shape: `tag=["planning"]`, no `tender`) archives, writes no tender and no award, and does not copy a table title into `tenders`.
- [ ] Empty body, `{}`, non-JSON, and OCID mismatch each record a failed child fetch and write no finance rows for that OCID. HTTP 200 alone is not success for a child.
- [ ] HTML Open-Data archive still succeeds. Existing Playwright NOCOPO HTML test still passes. `normalize_load` on that HTML document does not invent finance rows.
- [ ] Child HTTP client disables TLS verify only when the request host is exactly `nocopo.bpp.gov.ng`. A request to any other host keeps verify on. Redirect off that host is refused.
- [ ] Product discovery is not truncated by `catalog_discovery_max_children=50`. A fixture list larger than 50 OCIDs is fully walked when no smoke cap is set.
- [ ] A second fetch of an unchanged child hash skips normalize. A changed package hash archives a new document and loads it.
- [ ] Missing `docs/licences/nocopo-open-data.md`, or a live licence page without the PDDL phrase, fail-closes finance load (`no_licence_record` / `licence_not_pddl`).
- [ ] Implementation does not request `data.open-contracting.org` or publication 64.
- [ ] Implementation does not use `/downloadJson.ashx` as a successful child while fixtures still model empty bodies.
- [ ] Unit tests use fixtures only. No live network. Tests do not open live Memgraph or `naijaledger_demo`.
- [ ] Existing NOCOPO HTML Playwright tests and TLS allowlist tests still pass.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Download button URL looks official but returns empty files | Child URL is `/ocdsjson.ashx?ocid=`. Empty body is a failed fetch, not a document. |
| Host labels JSON as `text/html`, so format inference stores HTML and skips the JSON adapter | Force `format=json` for validated NOCOPO child packages and list-handler pages. |
| Empty HTTP 200 currently counts as `fetch_ok` | Child fetch fails closed on zero-length bodies before archive-as-success. |
| HTML table titles get loaded as tenders | Finance rows come only from archived child JSON. Planning-only packages write no tender. |
| 50-child catalog cap drops the federal list | NOCOPO child fetch ignores that cap. Smoke caps stay optional. |
| Skip-if-URL-already-fetched freezes planning rows | Re-request children; skip normalize only on unchanged sha256. |
| `create_http_client()` without URL keeps TLS verify on and fails | Pass the child URL / host into the allowlist client. |
| Insecure TLS spreads past NOCOPO | Exact-host allowlist already on `main`. Tests pin subdomain rejection. |
| OCP publication 64 used as a shortcut | Out of scope. Tests assert that host is not requested. |
| ~99k child GETs overload the portal | Pace with existing loader delay/concurrency. Resume. No row cap as product default. |
| List handler 500 without an Open-Data cookie session | Discover OCIDs after the Open-Data fetch, using that session. |
| Licence page changes | Re-read `/license` and fail closed if PDDL is gone. |
| Planning packages counted as coverage | Summary reports archived JSON separately from tenders/awards written. |

## 7. Open questions

None blocking.

Settled for this spec:

- Route is live NOCOPO per-row JSON, not OCP publication 64.
- Founder TLS exception is verify off for `nocopo.bpp.gov.ng` only.
- Working per-row package URL on 2026-12-30 is `/ocdsjson.ashx?ocid={ocid}`.
- `/downloadJson.ashx` is not a successful child path while it returns empty bodies.
- Bulk `ocid=all` is recorded and left unused for v1 provenance.
- This spec PR does not implement, enable the source, or merge itself.
