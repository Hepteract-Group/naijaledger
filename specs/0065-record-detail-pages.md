# Spec 0065 — Table records open on their own page

- **Epic / Issue**: E10 / #341 spec: table rows open the record on its own page
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — Wale accepted the direction on 2026-12-18
- **Accepted design note**: Project store `docs/record-detail-redesign.md` (`/cursor/stores/bc-724fef5e-169a-4b83-96a1-2d0ef2ec75eb/docs/record-detail-redesign.md`). Wireframes under `media/record-detail-redesign/` are direction, not final pixels.

## 1. Problem

A table row currently opens a detail rail on the same page. The record is taller than one screen. On Explore, opening a row does not change the URL, so the record cannot be shared. Pagination sits at the bottom of a long table while the record continues in a narrow column. Payments and Budget lines already have record URLs, then still draw that split.

Wale accepted one pattern on 2026-12-18: the identifying cell leaves the list and opens the record on its own page. Community sighting photos sit on the contract record. This spec is the contract for that change. Design note: accepted Project-store `docs/record-detail-redesign.md`. Live problem read: Explore Ekiti contracts, Payments, Budget lines.

This spec supersedes the right-hand detail rail in spec 0055 §3 and spec 0057 §3. List filters, amounts, provenance, and honesty copy in those specs stay.

## 2. Scope & non-scope

- **In scope**
  - Own-page records for Explore contracts, Explore people/orgs, Explore open questions, Payments, and Budget lines
  - Routes: `/explore/tenders/{id}`, `/explore/parties/{id}`, `/explore/flags/{id}`; keep `/payments/{id}` and `/budget-lines/{id}`
  - List pages keep table, filters, and pager, and drop the detail rail
  - Back restores the same filters, the same page, and the row/selection from before the record opened (closed decision)
  - Contract-record Community sightings block; published photos only; empty copy **No community sightings yet.**
  - One Sources link on these record pages, labelled **Browse sources**, href `/sources`
  - Public read of published sighting photo bytes, so the gallery can show stored photos
  - Tests for routing, Back restore, blank honesty, sightings copy, and the photo read
- **Out of scope**
  - Frontend implementation in this spec PR
  - Photo upload UI on the record or the list
  - Map or Graph canvas selection panels
  - Changing Sources index/detail pages
  - Shorter Explore URLs such as `/tenders/{id}`
  - Publishing a sighting as proof a contract is finished
  - Coat of arms; invented amounts, names, photos, or completion

## 3. Design

One rule: click the identifying cell, leave the list, read the record on its own page.

| Table | Open from | Record path | List path |
| --- | --- | --- | --- |
| Explore · Contracts | Title | `/explore/tenders/{id}` | `/explore?resource=tenders` |
| Explore · People & orgs | Name | `/explore/parties/{id}` | `/explore?resource=parties` |
| Explore · Open questions | Rule | `/explore/flags/{id}` | `/explore?resource=flags` |
| Payments | Purpose | `/payments/{id}` | `/payments` |
| Budget lines | Code | `/budget-lines/{id}` | `/budget-lines` |

Compare checkboxes stay on the Explore list. Checking Compare does not open the record.

### 3.1 List pages

The list is for scanning, filtering, paging, and (Explore only) Compare.

- Explore contracts keep tabs, State / LGA / Year, filter, sort, Compare, the method honesty card, the table, and the numbered pager.
- Payments keep filters, table, and pager.
- Budget lines keep filters, table, and pager.
- People & orgs and Open questions keep their current list chrome, minus the detail rail.
- Nothing on the list requires scrolling past the pager to finish reading a record.
- The idle list does not show an empty detail column.

Existing list query keys stay:

- Explore: `resource`, `q`, `party_type`, `sort`, `dir`, `state`, `lga`, `year`, `offset`
- Payments: `q`, `agency_id`, `beneficiary_id`, `source_ref_prefix`, `offset`
- Budget lines: `q`, `year`, `agency_id`, `jurisdiction`, `document`, `source_id`, `offset`

Explore Compare currently lives only in React state. Persist it as `compare`: a comma-separated list of at most two record ids, in selection order. Checking or unchecking Compare writes `compare` on the list URL. Changing `resource` clears `compare`. Unknown or duplicate ids in `compare` are ignored.

### 3.2 Opening a record

Opening a row navigates to the record path and copies the current list query string, including `offset` when it is set and `compare` when Explore has a selection.

Example: from `/explore?resource=tenders&state=EK&offset=50&compare={idA},{idB}`, the land-clearing title opens `/explore/tenders/{id}?resource=tenders&state=EK&offset=50&compare={idA},{idB}`.

A shared record URL with no query still loads the record.

### 3.3 Back restores filters, page, and row/selection

Closed by Wale on 2026-12-18. Back is the in-page Back link and the browser Back button. Both must land on the same list state.

Back target:

- Rebuild the list path from the table above.
- Copy every list query key that was on the record URL.
- Do not invent filters, a page, or a Compare selection that were not on the record URL.

Row restore:

- The opened record id is the row to restore.
- After the list page loads, if that id is on the restored page, mark that row as the current row and scroll it into view.
- Payments and Budget lines use the same row highlight. They have no Compare selection.

Explore selection restore:

- Restore Compare checks from `compare` on the list URL.
- Restore the current-row highlight for the record that was open.
- If `compare` is absent, Compare stays empty.

Shared record URL with no list query:

- The in-page Back link goes to the default list for that table (`resource` set on Explore).
- Do not invent filters or Compare checks.
- If the opened id is on that default first page, highlight that row.
- Browser Back on a shared URL with no prior list visit follows the browser history. The in-page Back link is the restore path.

Missing id:

- Say the record is not in the archive.
- Keep a Back link that still restores the list query from the record URL when present.

### 3.4 Record page shape

Same header shape on every record: Back link, kicker, title, short lede, facts, related blocks, then provenance.

- Unknown fields stay blank (`—` or **Not in this archive yet**, matching the current slot). Do not fill a blank from a nearby sentence.
- Amounts stay kobo ÷ 100 plus currency.
- Provenance sits at the bottom, using the existing strip. Show every stored edge.
- Civic public copy. No coat of arms. No demo, sample, fixture, or seed wording.
- Open questions stay labelled as a hypothesis that needs human review before any claim.
- Payments and Budget lines keep their current related-journey links and honesty sentences from specs 0055 and 0057.

Back link labels:

- Contracts: **Back to contracts**
- People & orgs: **Back to people & orgs**
- Open questions: **Back to open questions**
- Payments: **Back to payments**
- Budget lines: **Back to budget lines**

### 3.5 Community sightings

Sightings belong only on the contract record, in their own block after Award and before Contract / Provenance.

- Not inside the award line. Not on the list. Not on Payments, Budget lines, people, or open questions.
- Load published sightings with `GET /v1/awards/{award_id}/site-evidence` for each award on that tender.
- Empty, including zero awards: **No community sightings yet.**
- Quiet line: **Community photos are soft sightings, not a completion verdict.**
- With published photos: gallery of those photos. Show date and caption only when stored. Show place only when stored.
- Soft label only. Never **verified complete**. The K=3 corroborated state may keep the existing soft **Community sightings** label.
- Photo provenance stays with the photos. The portal citation stays with the contract.
- Upload is not on this page.
- Never show `device_hash`.

The public sightings list returns `document_id` and does not return image bytes. Later implementation adds a public photo read (see §4) that serves only `published_sighting` rows. If the photo read fails, leave the image slot blank and keep the stored caption/date/place.

### 3.6 Sources link

Each of these five record pages has one Sources link, labelled **Browse sources**, to `/sources`.

Do not label that link **Source registry**. Do not show both labels.

Map, Graph, and Stories keep their current Sources copy. Those surfaces are out of scope.

## 4. Data contracts / schemas

Record load uses existing public reads:

- Tender: `GET /v1/tenders/{id}`, `GET /v1/tenders/{id}/journey`, `GET /v1/tenders/{id}/provenance`
- Party: `GET /v1/parties/{id}` plus party provenance
- Flag: `GET /v1/flags/{id}`
- Payment: `GET /v1/payments/{id}` plus payment provenance; contract lookup when `contract_id` is stored
- Budget line: `GET /v1/budget-lines/{id}` plus budget-line provenance
- Sightings list: `GET /v1/awards/{award_id}/site-evidence`

Unknown id on those detail routes stays HTTP 404.

Public sighting JSON stays:

`id`, `award_id`, `document_id`, `caption`, `capture_lat`, `capture_lng`, `capture_at`, `created_at`

New public photo read, later implementation:

`GET /v1/site-evidence/{evidence_id}/photo`

- 200 with the archived image bytes and the stored content type when the row is `published_sighting` and the archive object exists
- 404 when the id is unknown, the row is not published, or the bytes are missing
- Never serve `submitted`, `rejected`, or `hold_escalate`
- Never return `device_hash`
- No signed URL that bypasses this published-only check

URL helpers, later implementation, are pure functions:

- `recordHref(listPath, recordPath, search)` copies the list query onto the record path
- `listHrefFromRecord(listPath, search)` rebuilds the list URL for Back
- `parseCompareIds(value)` returns at most two UUID strings
- `rowRestoreId` is the record path id

`compare` is a list-query key, not an API field.

## 5. Acceptance criteria (testable)

- [ ] Explore contract title opens `/explore/tenders/{id}` and the Explore list has no detail rail
- [ ] Explore party name opens `/explore/parties/{id}` and Explore open-question rule opens `/explore/flags/{id}`
- [ ] Payment purpose opens `/payments/{id}` with no split list+rail; budget-line code opens `/budget-lines/{id}` with no split list+rail
- [ ] Opening a row copies the current list query onto the record URL, including `offset` and Explore `compare` when set
- [ ] In-page Back and browser Back restore the same filters, the same `offset` page, Explore `compare` checks, and a current-row highlight for the record that was open
- [ ] A shared record URL with no query still loads the record; Back goes to the default list and does not invent filters or Compare checks
- [ ] Missing id shows that the record is not in the archive and keeps Back
- [ ] Contract record shows Community sightings after Award and before Contract / Provenance
- [ ] Zero published sightings render **No community sightings yet.** and **Community photos are soft sightings, not a completion verdict.**
- [ ] Published photos render in that block; caption, date, and place appear only when stored; the page never says **verified complete**
- [ ] Record page has no upload control
- [ ] `GET /v1/site-evidence/{id}/photo` returns bytes only for `published_sighting` and 404 otherwise
- [ ] Each of the five record pages has one Sources link labelled **Browse sources** and does not show **Source registry**
- [ ] Unknown fields stay blank; no coat of arms; civic copy
- [ ] Map and Graph selection panels are unchanged
- [ ] Unit tests cover the URL helpers, Compare parse, row-restore id, and sightings empty/gallery copy
- [ ] API tests cover the published-only photo read on an isolated database

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Back drops Ekiti filters or page 2 | Copy the full list query onto the record URL and rebuild Back from that query |
| Compare checks vanish because they were React state | Persist `compare` on the list URL |
| Sightings read as completion | Soft copy only; never **verified complete** |
| Unpublished photo leaked | Photo read 404 unless `published_sighting` |
| Spec PR accidentally ships UI | This PR is spec and README only |

## 7. Open questions

None. Wale closed the pattern, the Explore path, the Sources label, sightings placement, and Back restore of filters, page, and row/selection on 2026-12-18.
