# Spec 0097 — Delta project-detail HTML loader

- **Epic / Issue**: E4 / E5 / [#204 spec: Delta project-detail HTML loader](https://github.com/Hepteract-Group/naijaledger/issues/204). Part of #4 and #5.
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: yes — licence gate only. Only the founder signs `docs/licences` records. Later implementation must not seed, approve, or enable `https://www.contracts.deltappc.dl.gov.ng/projects` until a founder-signed record for that host is on `main`. Mapping, Referer fetch, CNO identity, and the contract-sum rule below stay closed.

This spec PR writes the contract only. It does not implement the loader, change `catalog.py`, seed or enable a source, sign a licence, write live Memgraph, or touch `naijaledger_demo`. Spec [0090](0090-state-awards-adapter-kit.md) still lists this leaf as unseeded. This spec PR does not edit that file and does not seed the Delta host.

## 1. Problem

Delta has no portal row in `catalog.py` and no Open Contracting Partnership bulk file in spec [0041](0041-ocp-state-bulk-awards.md). Explore has no Delta award rows.

The public list is `https://www.contracts.deltappc.dl.gov.ng/projects`. Award fields live on encrypted `/projects/eyJ…` detail pages. On 11 Dec 2026 those detail URLs returned HTTP 403, so a spec could not name a printed id (`docs/learnings/2026-12-11-weak-portal-reprobe.md`). A later probe on 31 Dec 2026, about 04:06–04:09 Europe/London, found that the same detail URLs return HTTP 200 when the GET carries `Referer: https://www.contracts.deltappc.dl.gov.ng/projects`. A light re-check the same morning, about 04:12–04:23 Europe/London, confirmed the list, the Referer rule, the printed fields, and the missing rendered contract sum.

The rows are not Open Contracting Data Standard (OCDS) records. No OCID is printed. Detail links use opaque Laravel-encrypted slugs, so the later loader must follow links from the list. It must not guess URLs.

Derives from `docs/architecture/SYSTEM_DESIGN.md` P1 (archive before parse), P2 (provenance), and P3 (no unverified public claims).

## 2. Scope & non-scope

- **In scope**
  - Later implementation fetches the public projects list, paginates `?page=N`, and follows only same-host detail links taken from those list pages.
  - Later implementation may fetch the public list and detail pages to save fixtures and archive bytes before a founder-signed licence record is on `main`.
  - Detail GETs send a list `Referer`. A bare detail GET is not the public navigation path.
  - Map only fields visible on the rendered page after HTML comments are stripped.
  - Printed **CNO Reference** is the publisher id. There is no printed OCID.
  - Later loader leaves contract sum **null** when the rendered page does not show it. HTML comments are not a published amount. Do not invent amounts.
  - Convert mapped rows to an OCDS release package and load with `identity="legacy"`.
  - Fixture tests, no live network. Idempotent reload on the CNO-derived synthetic OCID.
  - Later implementation may seed and enable the Delta host only after a founder-signed `docs/licences` record for that host is on `main`.
- **Out of scope**
  - This spec PR: no loader code, no fixture commit, no `catalog.py` change, no source enable, no live Memgraph write, no `naijaledger_demo`.
  - Guessing or decrypting detail URLs.
  - Treating HTML comments as published fields, including a commented contract sum.
  - Inventing OCIDs, amounts, contractors, ministries, or dates the rendered page does not print.
  - `/projects/…/feedback/create` and other non-detail children of a project URL.
  - Login, bulk download, or Freedom of Information.
  - Agent-written or agent-signed `docs/licences` records. Only the founder signs those files.
  - Seeding, approving, or enabling the Delta host before a founder-signed licence record is on `main`.
  - Full #239 adapter-kit migration.
  - Published claims / `review_decisions`.
  - Spec 0090 edits. That kit still treats this leaf as unseeded.

## 3. Design

```text
GET https://www.contracts.deltappc.dl.gov.ng/projects
  → paginate https://www.contracts.deltappc.dl.gov.ng/projects?page=N
  → collect same-host /projects/eyJ… detail hrefs (not /feedback/…)
  → GET each detail URL with Referer set to the list page that linked it
  → archive each list page and each detail page as its own document + fetch_record BEFORE parse
  → strip HTML comments; map only rendered text
  → delta_detail_html_to_ocds_package
  → create_extraction → normalize_ocds_document
  → load_normalized_release(identity="legacy") against that detail document_id
```

**Fetch posture.** TLS verify on. Host allowlist: `www.contracts.deltappc.dl.gov.ng` only. After each redirect, re-check the host. `robots.txt` on 31 Dec 2026 was HTTP 200 with `User-agent: *` and an empty `Disallow:`. `/projects` and `/projects/…` are allowed. No login. Send `User-Agent: NaijaLedger/delta-projects`. Pace later fetches to stay within 30 requests per minute: wait at least two seconds between requests on this host. The list response advertised `x-ratelimit-limit: 30`. A 31 Dec 2026 re-check saw `x-ratelimit-remaining` drop by one on each list and detail GET, then reset after about 65 seconds. On HTTP 429, wait for the rate-limit window before the single retry. On HTTP 5xx, wait and retry that request once. On HTTP 401, or on HTTP 403 after the required list Referer was sent, fail closed. Do not credential-stuff. Do not disable TLS verify.

Callers do not pass a fetch URL. Every URL comes from the catalog leaf or from a href on an archived list page. Fixture and archive fetches of those public pages may run before the licence gate. Seed, `approved_by`, and enable stay gated.

### 3.1 List page (31 Dec 2026 re-check)

| Observation | Value |
| --- | --- |
| URL | `https://www.contracts.deltappc.dl.gov.ng/projects` |
| Status | HTTP 200 |
| Count | heading **Projects (508)**; filter **All projects (508)** |
| Cards on page 1 | 12 `project-card`s |
| Pagination | `?page=2` … `?page=43` |
| Card fields | status (sample: `Completed`), title, Location (LGA), Year, Progress |
| Missing on cards | contractor, Date Awarded, CNO Reference, contract sum, OCID |
| Detail hrefs | encrypted `/projects/eyJ…` |

On the 31 Dec 2026 list page, each card’s first encrypted `/projects/eyJ…` href is `/feedback/create`. The detail href is the next link. The later loader collects only same-host detail hrefs taken from the list. It does not fetch `/feedback/create` URLs as project details.

The later loader still has to follow list links. Page 2 on the re-check was HTTP 200 with 12 cards. Stop pagination when a page adds no new detail hrefs, or when the collected unique detail count covers the printed project count. If the collected count cannot cover the printed count, record a fetch failure. Do not load a partial list as if it were complete.

Product default is the full published set. There is no product row cap. `max_rows` is a test / CLI cap only.

List cards are not an award source. Contractor, award date, and CNO Reference are on the detail page.

### 3.2 Detail fetch

A detail URL taken from the list, requested without a list `Referer`, returned HTTP 403 LiteSpeed “403 Forbidden” on the 31 Dec 2026 re-check. The same URL with `Referer: https://www.contracts.deltappc.dl.gov.ng/projects` returned HTTP 200. Referer, not User-Agent, was the difference on the earlier same-morning probe.

The later loader sends the list URL that contained the href as `Referer`. For page 1 that value is `https://www.contracts.deltappc.dl.gov.ng/projects`. For a later list page it is that page’s URL, including `?page=N`. Do not treat a 403 on a bare detail GET as “the leaf is gone”.

Encrypted slugs can change between visits. Identity is the printed CNO Reference, not the slug.

### 3.3 Rendered detail fields

Parse the HTML **after** comments are stripped. A label or amount that exists only inside `<!-- … -->` is not rendered and is not mapped.

Visible on the 31 Dec 2026 sample detail (Eweri / Isoko North), after comments were stripped:

| Printed label | Canonical use | Sample rendered value |
| --- | --- | --- |
| Ministry/MDA | Buyer / procuring entity | `MINISTRY OF PRIMARY EDUCATION` |
| CNO Reference | Publisher id. Upsert input. **Not** an OCID. | `DSPPC/CNO/1267/` |
| Date Awarded | `awards.awarded_at` via `parse_portal_date` | `23/08/2024` → `2024-08-23` (`%d/%m/%Y` already parses) |
| Contractor | Supplier | `EKO MENA GLOBAL SERVICES` |
| Year | `nlFiscalYear` | `2024` |
| Expected Completion | printed field; later implementation extends the normalizer allowlist so this value persists | `15/11/2024` |
| Location (LGA) | `nlLga` | `Isoko North` |
| Category | printed field; later implementation extends the normalizer allowlist so this value persists | `Works` |

A second detail page on the earlier 31 Dec probe printed CNO Reference `DSPPC/CNO/1199`, Date Awarded `05/06/2024`, and a contractor name. Those two CNO strings differ. Keep the printed CNO, including a trailing slash when the page prints one. Do not drop or invent punctuation.

Take title from the detail `h1` so the stored title comes from the provenance document. Use the list-card title only when the detail `h1` is missing, and cite the list document in that case. Do not store `Project Description` as the title. The first `h2` on the 31 Dec sample detail page is `Project Description`. Empty title stores the printed CNO as title because `NormalizedTender.title` cannot be stored null, and `_normalize_tender` skips a tender with no title. Do not invent a project name.

Keep printed status, progress, Expected Completion, and Category. Map status to `nlStatusRaw` and `nlStatusDisplay`. `normalize_portal_status` may set display only when it already returns a label. Do not invent a display vocabulary. Current `normalize_ocds_release` copies only an allowlist of release meta keys, so unnamed keys such as Expected Completion, Category, and list-card progress are dropped. Later implementation extends that allowlist for those other printed fields. A later acceptance test fails if any of those printed fields is silently dropped.

No OCID is printed. Store printed strings. Do not rewrite case.

### 3.4 Contract sum stays null unless the rendered page shows it

On both 31 Dec 2026 readable detail pages, **Contract Sum was not on the rendered page**. After comments were stripped, neither `Contract Sum` nor `₦` remained. A naira figure was present only inside HTML comments.

Rules for the later loader:

- If the rendered page, after comments are stripped, does not show a contract sum, store **null**. Leave `tender.value` and `awards[].value` absent.
- Do **not** treat HTML comments as a published amount.
- Do **not** invent an amount from the October 2026 learning note, from a comment, or from any other unpublished source.
- If a later page does render a contract sum, parse that visible string with `parse_naira_amount` and keep OCDS `tender.value.amount` and `awards[].value.amount` in naira. Let the existing normalizer convert to kobo. Unparseable visible text stays null. Never invent or repair a figure.

The October ticket sample that named a contract sum is stale for the current rendered page. Fixture tests must prove that a detail fixture whose amount exists only in comments stores a null amount. A fixture of today’s HTML can still pass with a null amount; that does not prove the naira-then-kobo path.

### 3.5 Identity

There is no publisher OCID. Synthetic OCID, same honesty as Sokoto / Lagos:

`ocds-nl-de-{sha256(cno_reference)[:16]}`

`cno_reference` is the printed CNO after trim, unchanged otherwise. Prefix uses Delta’s repo code `DE`. Set `meta.ocid_synthetic=true`. Store the printed CNO as `meta.publisher_award_id` so the normalizer allowlist keeps it.

| Key | Rule |
| --- | --- |
| `tenders.ocid` | Synthetic id above. Never copy an encrypted slug. Never invent a publisher OCID. |
| `ocds_award_id` | `{ocid}:award:0` when contractor is non-empty. |
| Award lookup | `(tender_id, ocds_award_id)`. A drifted contractor string updates the existing award. |
| Reload | Same CNO → same OCID. Tender count does not rise. |
| Missing CNO | Skip the row. Increment `skipped`. Do not fall back to the encrypted URL. |
| Duplicate CNO, disagreeing contractor or date | Write neither row for that CNO on this run. Increment `duplicate_cno_conflict`. Leave any already-stored tender unchanged. |

Empty contractor writes a tender and zero awards. Do not invent a contractor.

`nlStateCode=DE`. `normalize_state_code("DE")` is the Delta code in `engine/src/naijaledger/geo/nigeria_states.json`.

Load with `identity="legacy"`. There is no OCP Delta archive to converge with.

### 3.6 Licence gate

The list footer prints “Privacy Policy” and “Terms Of Use” with `href="#"`. No terms page was fetched. No `docs/licences` record for this host is on `main`. Do not invent a licence phrase.

Only the founder signs `docs/licences` records. Agents must not write or sign that file. Later implementation may fetch the public list and detail pages to save fixtures and archive bytes. Later implementation must not insert the Delta catalog row, must not set `approved_by` for it, and must not enable it, until a founder-signed record for that host is on `main`. Do not rely on a missing `approved_by` to keep the host off: `apply_seed_catalog` auto-approves `catalog` rows. Do not use `approved_by=human:issue-204` or any agent signature to turn the host on.

Fixture tests may run without that record. Catalog seed, `approved_by`, and source enable may not, until that founder-signed record is on `main`.

This spec PR does not create or sign that record. Spec 0090 still lists **#204 spec: Delta project-detail HTML loader** as an unseeded trap path. This spec PR does not change `catalog.py`.

### 3.7 Archive and provenance

Follow P1/P2: archive each list page and each detail page as its own document, and write `fetch_records` rows, before parse. Do not concatenate list and detail bytes into one document. Current `load_ocds_package` stamps one `document_id` onto every release in a package, so a later loader that loads every release against the list document would cite the list page for CNO, contractor, and Date Awarded.

Load each kept CNO against that detail `document_id` and extraction. Provenance for each loaded tender and award cites the detail `document_id`, `extraction_id`, and a region that identifies the CNO Reference and the detail URL or fetch id. Do not stamp list-page provenance onto award fields. The one exception is a title taken from the list card because the detail `h1` is missing: that title cites the list document. Every loaded tender and award still needs a `provenance_edge`.

## 4. Data contracts / schemas

Implementation (not this spec PR):

- Seed, only after the licence gate: `SourceCreate` name `Delta State Public Procurement Commission — projects`, jurisdiction `state`, region `Delta`, category `procurement`, url `https://www.contracts.deltappc.dl.gov.ng/projects`, `fetch_method=scrapling`, `format=html`, `ingest_role=catalog` (list is an index; award fields are on detail children). This spec PR does not insert the seed. Later implementation must not insert that catalog row until the founder-signed licence record is on `main`. A missing `approved_by` does not keep the host off, because `apply_seed_catalog` auto-approves catalog rows.
- Adapter id: `delta-project-detail-html`. Portal-load source key `delta`.
- Converter: `delta_detail_html_to_ocds_package`. Method version `delta-project-detail-html-1`.
- Allowed hosts: `www.contracts.deltappc.dl.gov.ng`.
- Output: OCDS release package consumed by the existing normalizer. `identity="legacy"`.
- Amount: OCDS `value.amount` stays in naira from `parse_naira_amount` when a rendered contract sum parses. The existing normalizer converts to kobo. Null when the rendered sum is absent or unparseable. Comments never supply the amount.
- CLI: `naijaledger-portal-load --source delta` plus `make portal-load-delta`, only after the licence gate.
- Load summary: inserted, updated, skipped, pages fetched, `duplicate_cno_conflict`.

OCDS release (one per kept CNO):

- `ocid`: `ocds-nl-de-{sha256(cno)[:16]}`
- `tender.title` from the detail `h1`, or from the list card only when that `h1` is missing
- `tender.procuringEntity` from Ministry/MDA
- `tender.nlStateCode` = `DE`
- `tender.nlFiscalYear` from Year
- `tender.nlLga` from Location (LGA)
- `tender.nlStatusRaw` and `tender.nlStatusDisplay` from printed status, when present
- `tender.value` only when a rendered contract sum parses; `tender.value.amount` in naira
- `awards[0].id` = `{ocid}:award:0` when contractor is non-empty
- `awards[0].date` when Date Awarded parses
- `awards[0].value` only when a rendered contract sum parses; `awards[0].value.amount` in naira
- parties: buyer from MDA, supplier from contractor
- `meta.ocid_synthetic` = true
- `meta.publisher_award_id` = printed CNO Reference
- `meta.portal` = `delta-project-detail-html`
- `meta.method_version` = `delta-project-detail-html-1`
- Printed Expected Completion, Category, and list-card progress persist after later implementation extends the normalizer allowlist

## 5. Acceptance criteria (testable)

Spec PR (this change):

- [ ] This file exists at `specs/0097-delta-project-detail-html.md` and follows `specs/TEMPLATE.md` sections.
- [ ] Spec names the list URL, the Referer rule, visible fields, CNO Reference as the printed id, and the commented contract-sum caveat.
- [ ] Spec says the later loader leaves contract sum null when the rendered page does not show it, and that HTML comments are not a published amount.
- [ ] Spec forbids seeding, approving, or enabling the Delta host until a founder-signed `docs/licences` record is on `main`.
- [ ] No engine, catalog, licence, or loader code in the spec PR. `catalog.py` is unchanged.

Implementation PR (later; not this spec PR):

- [ ] List fixture describes `https://www.contracts.deltappc.dl.gov.ng/projects` with encrypted detail hrefs and `/feedback/create` hrefs. Guessed `/projects/…` URLs are rejected. The loader does not fetch `/feedback/create` URLs as project details. It collects only same-host detail hrefs taken from the list.
- [ ] Detail fixture test maps Ministry/MDA, CNO Reference, Date Awarded, Contractor, and Year. When a rendered contract sum is present, OCDS `tender.value.amount` and `awards[].value.amount` stay in naira from `parse_naira_amount`, and the stored amount is kobo after the existing normalizer.
- [ ] A detail fixture whose contract sum exists only inside HTML comments stores a **null** amount. The test fails if the mapper reads the comment.
- [ ] Printed status maps to `nlStatusRaw` and `nlStatusDisplay`. Printed progress, Expected Completion, and Category persist. The test fails if any of those printed fields is silently dropped.
- [ ] Title comes from the detail `h1`. List-card title is used only when the detail `h1` is missing, and that case cites the list document. `Project Description` is not stored as the title. Empty title stores the printed CNO.
- [ ] Re-load of the same CNO does not duplicate tenders.
- [ ] Loader follows list links only. Detail GET without the list Referer is not the success path. A unit test asserts the fetch hook sets the list Referer.
- [ ] Later fetches wait at least two seconds between requests on this host so the pace stays within 30 requests per minute. On HTTP 429, the single retry waits for the rate-limit window. Product load stays uncapped.
- [ ] Missing CNO skips the row. Encrypted slug is not used as `ocid`.
- [ ] Printed CNO `DSPPC/CNO/1267/` keeps its trailing slash in `publisher_award_id`.
- [ ] Empty contractor writes a tender and zero awards.
- [ ] Each detail page is archived as its own document. Each kept CNO is loaded against that detail `document_id` and extraction. Each loaded tender and award has a `provenance_edge` whose region identifies the CNO and the detail URL or fetch id. Award fields are not stamped with list-page provenance.
- [ ] Unit tests use fixtures. No live network in CI. No live Memgraph. No `naijaledger_demo`.
- [ ] Later implementation may fetch the public list and detail pages to save fixtures and archive bytes before the licence record exists.
- [ ] Until a founder-signed `docs/licences` record for the Delta host is on `main`, the implementation PR does not insert the Delta catalog row, does not set `approved_by` for it, and does not enable it. `approved_by=human:issue-204` is not a signed licence record. A missing `approved_by` does not keep the host off.
- [ ] Product default loads every published detail page. A list that cannot cover the printed project count records a fetch failure. `max_rows` is allowed only as a test/CLI cap. There is no product row cap.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Bare detail GET returns 403 and looks like a dead leaf | Require list Referer; 403 without Referer is expected |
| Opaque slugs change | Upsert on printed CNO, not on the slug |
| Commented contract sum stored as if published | Strip comments first; null when the rendered page does not show the sum; fixture proves comments are ignored |
| Kobo written into OCDS `value.amount` | Keep naira in the OCDS package; let the existing normalizer convert to kobo |
| Invented October sample amount | Spec forbids inventing amounts; October learning-note figure is not a current rendered field |
| 508 detail fetches trip the host rate limit | At least two seconds between requests; stay within 30 requests per minute; on 429 wait for the rate-limit window; product load stays uncapped |
| Partial pagination loaded as complete | Fail closed when unique details cannot cover the printed count |
| `/feedback/create` treated as a project | List fixture includes those hrefs; loader does not fetch them as project details |
| Award fields cited to the list page | Archive each detail page as its own document; load each kept CNO against that detail `document_id` |
| Printed status, progress, Expected Completion, or Category dropped | Map status to `nlStatusRaw` / `nlStatusDisplay`; extend the normalizer allowlist for the other printed fields; tests fail if those fields are dropped |
| Host seeded with no signed licence | Later implementation waits for a founder-signed `docs/licences` record on `main`; do not insert the catalog row early; do not rely on a missing `approved_by` |
| Spec 0090 still lists this leaf unseeded | This spec PR does not seed it and does not edit `catalog.py` |

## 7. Open questions

- **Licence gate (blocking, founder only).** Footer terms links are `href="#"`. No terms page was read. Only the founder may sign a `docs/licences` record for `www.contracts.deltappc.dl.gov.ng`. Until that signed note is on `main`, later implementation must not seed, approve, or enable the Delta host. Fixture and archive fetches of the public list and detail pages may run before that record exists. Mapping, Referer fetch, CNO identity, and the null contract-sum rule in this spec stay as written.

The ticket question “what stable id is printed on the detail page?” is closed: **CNO Reference**. No OCID is printed.
