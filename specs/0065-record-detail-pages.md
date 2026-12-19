# Spec 0065 — Table records open on their own page

- **Epic / Issue**: E10 / #341 spec: table rows open the record on its own page
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — Wale accepted the direction on 2026-12-18
- **Accepted design note**: Project store `docs/record-detail-redesign.md` (`/cursor/stores/bc-724fef5e-169a-4b83-96a1-2d0ef2ec75eb/docs/record-detail-redesign.md`). Wireframes under `media/record-detail-redesign/` are direction, not final pixels. Wireframe Sources labels that still say Source registry are stale; public copy is **Browse sources**.

## 1. Problem

A table row currently opens a detail rail on the same page. The record is taller than one screen. On Explore, opening a row does not change the URL, so the record cannot be shared. Pagination sits at the bottom of a long table while the record continues in a narrow column. Payments and Budget lines already have record URLs, then still draw that split.

Wale accepted one pattern on 2026-12-18: the identifying cell leaves the list and opens the record on its own page. Community sighting photos sit on the contract record. This spec is the contract for that change. Design note: accepted Project-store `docs/record-detail-redesign.md`. Live problem read: Explore Ekiti contracts, Payments, Budget lines.

This spec supersedes the right-hand detail rail in spec 0055 §3 and spec 0057 §3. List filters, amounts, provenance, and honesty copy in those specs stay. Later work that starts from 0055 or 0057 must use this record-page layout, not the old rail.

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

On People & orgs, Type is plain text. Only Name opens the record.

Compare checkboxes stay on the Explore list. Checking Compare does not open the record.

### 3.1 List pages

The list is for scanning, filtering, paging, and (Explore only) Compare.

- Explore contracts keep tabs, State / LGA / Year, filter, sort, Compare, the method honesty card, the table, and the numbered pager.
- Method honesty, method mix, org-type, and severity charts stay on the Explore list. They do not move onto the record page.
- Payments keep filters, table, and pager.
- Budget lines keep filters, table, and pager.
- People & orgs and Open questions keep their current list chrome, minus the detail rail.
- Nothing on the list requires scrolling past the pager to finish reading a record.
- The idle list does not show an empty detail column.

Existing list query keys stay, plus the restore keys named below:

- Explore: `resource`, `q`, `party_type`, `sort`, `dir`, `state`, `lga`, `year`, `offset`, `compare`, `row`
- Payments: `q`, `agency_id`, `beneficiary_id`, `source_ref_prefix`, `offset`, `row`
- Budget lines: `q`, `year`, `agency_id`, `jurisdiction`, `document`, `source_id`, `offset`, `row`

Explore Compare currently lives only in React state. Persist it as `compare`: a comma-separated list of at most two record ids, in selection order. Checking or unchecking Compare writes `compare` on the list URL. **Clear selection** deletes `compare` from the list URL. List load reads `compare` from the URL and does not clear it. Changing page, filters, or sort keeps `compare`. Changing `resource` clears `compare` and `row`. Unknown or duplicate ids in `compare` are ignored.

`row` is the opened record id, stored on the list URL so Back can restore the highlight. List load reads `row` and does not clear it. Changing page, filters, or sort keeps `row`. Highlight only when that id is on the current page.

### 3.2 Opening a record

Opening a row is a history push, not a replace.

1. Replace the current list history entry so its query includes `row={id}` and the current filters, `offset`, and Explore `compare`.
2. Push the record path with that same list query, including `row`.

Example: from `/explore?resource=tenders&state=EK&offset=50&compare={idA},{idB}`, opening the land-clearing title first rewrites the list entry to `/explore?resource=tenders&state=EK&offset=50&compare={idA},{idB}&row={id}`, then opens `/explore/tenders/{id}?resource=tenders&state=EK&offset=50&compare={idA},{idB}&row={id}`.

A shared record URL with no query still loads the record.

### 3.3 Back restores filters, page, and row/selection

Closed by Wale on 2026-12-18. After opening from a list, Back is the in-page Back link and the browser Back button. Both must land on the same list state.

In-page Back navigates to the rebuilt list URL. It does not call `history.back()`.

Back target:

- Rebuild the list path from the table above.
- Copy every list query key that was on the record URL, including `offset`, Explore `compare`, and `row`.
- If the record URL has no `row`, set `row` from the record path id.
- Do not invent filters, a page, or a Compare selection that were not on the record URL.

Row restore:

- The restore id is `row` on the list URL, or the record path id when `row` is absent.
- After the list page loads, if that id is on the restored page, mark that row as the current row and scroll it into view.
- Payments and Budget lines use the same row highlight. They have no Compare selection.

Explore selection restore:

- Restore Compare checks from `compare` on the list URL.
- Restore the current-row highlight for the record that was open.
- If `compare` is absent, Compare stays empty.

Shared record URL with no list query:

- The in-page Back link goes to the default list for that table (`resource` set on Explore), with `row` set to the opened id.
- Do not invent filters or Compare checks.
- If the opened id is on that default first page, highlight that row.
- Browser Back on a shared URL with no prior list visit follows the browser history. The in-page Back link is the restore path.

Missing or malformed id:

- Use the per-table sentence:
  - Contracts: **This contract is not in the archive.**
  - People & orgs: **This person or organisation is not in the archive.**
  - Open questions: **This open question is not in the archive.**
  - Payments: **This payment is not in the archive.**
  - Budget lines: **This budget line is not in the archive.**
- Keep a Back link that still restores the list query from the record URL when present.

### 3.4 Record page shape

Same header shape on every record: Back link, kicker, title, short lede, facts, related blocks, then provenance where a public provenance read exists.

- Unknown fields stay blank (`—` or **Not in this archive yet**, matching the current slot). Do not fill a blank from a nearby sentence.
- Amounts stay kobo ÷ 100 plus currency.
- Tender, party, payment, and budget-line records keep the existing provenance strip at the bottom and show every stored edge.
- Flag records keep the current hypothesis copy: **Automated open question — needs human review before any claim.** There is no public flag provenance route. Do not invent a provenance strip for flags.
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
- One gallery for the tender. When more than one award has published photos, label each photo with the stored supplier name for that award. If the supplier name is blank, leave that label blank.
- Empty, including zero awards, only after the awards read and each published-sightings read succeed: **No community sightings yet.**
- If the journey/awards read fails, or any `GET /v1/awards/{award_id}/site-evidence` read fails, show **Not available yet**. Do not use the empty sentence, and do not claim zero sightings.
- Quiet line: **Community photos are soft sightings, not a completion verdict.**
- With published photos: gallery of those photos. Show date and caption only when stored. Show the award `place_address` only when stored. Show capture coordinates only when both `capture_lat` and `capture_lng` are stored. Do not invent a pin.
- When published sightings exist, keep the existing soft count label (`{n} community sightings`). Soft label only. Never **verified complete**.
- Photo provenance stays with the photos. The portal citation stays with the contract.
- Upload is not on this page.
- Never show `device_hash`.
- Gallery images load only from `GET /v1/site-evidence/{evidence_id}/photo`. Do not fetch photo bytes by `document_id`.

The public sightings list returns `document_id` and does not return image bytes. Later implementation adds a public photo read (see §4) that serves only `published_sighting` rows. If the photo read fails, leave the image slot blank and keep the stored caption/date/place.

### 3.6 Sources link

Each of these five record pages has one Sources link, labelled **Browse sources**, to `/sources`.

Do not label that link **Source registry**. Do not show both labels.

Map, Graph, and Stories keep their current Sources copy. Those surfaces are out of scope.

## 4. Data contracts / schemas

Record load uses existing public reads:

- Tender: `GET /v1/tenders/{id}`, `GET /v1/tenders/{id}/journey`, `GET /v1/tenders/{id}/provenance`
- Party: `GET /v1/parties/{id}` plus party provenance
- Flag: `GET /v1/flags/{id}` (no public provenance read)
- Payment: `GET /v1/payments/{id}` plus payment provenance; contract lookup when `contract_id` is stored
- Budget line: `GET /v1/budget-lines/{id}` plus budget-line provenance
- Sightings list: `GET /v1/awards/{award_id}/site-evidence`

Unknown or malformed id on those detail routes is treated as not in the archive. HTTP 404 and HTTP 422 both show the missing-id sentence.

Public sighting JSON stays:

`id`, `award_id`, `document_id`, `caption`, `capture_lat`, `capture_lng`, `capture_at`, `created_at`

New public photo read, later implementation. This published-only sighting photo route is the exception to spec 0023’s deferred public archive-byte serving. Other public archive-byte routes stay deferred.

`GET /v1/site-evidence/{evidence_id}/photo`

- 200 with the archived image bytes and the stored content type when the row is `published_sighting` and the archive object exists
- 404 when the id is unknown, the row is `submitted`, `rejected`, or `hold_escalate`, or the bytes are missing
- Unpublished and unknown ids use the same 404. Do not distinguish them in the public body
- Never serve unpublished photos
- Never return `device_hash` in the body or in an error payload
- No public bytes route keyed by `document_id`
- No signed URL that bypasses this published-only check

URL helpers, later implementation, are pure functions:

- `listHrefWithRow(listPath, search, rowId)` writes `row` onto the list query
- `recordHref(listPath, recordPath, search)` copies the list query, including `row`, onto the record path
- `listHrefFromRecord(listPath, search, recordId)` rebuilds the list URL for Back and sets `row` from `search.row` or `recordId`
- `parseCompareIds(value)` returns at most two UUID strings
- `parseRowId(value)` returns one UUID string or null

`compare` and `row` are list-query keys, not API fields.

## 5. Acceptance criteria (testable)

- [ ] Explore contract title opens `/explore/tenders/{id}` and the Explore list has no detail rail
- [ ] Explore party name opens `/explore/parties/{id}`; Type does not open the record; Explore open-question rule opens `/explore/flags/{id}`
- [ ] Payment purpose opens `/payments/{id}` with no split list+rail; budget-line code opens `/budget-lines/{id}` with no split list+rail
- [ ] Opening a row replaces the list history entry with `row={id}`, then pushes the record URL with the current list query, including `offset`, Explore `compare`, and `row`
- [ ] After opening from a list, in-page Back and browser Back restore the same filters, the same `offset` page, Explore `compare` checks, and a current-row highlight and scroll for the record that was open, including from page 2 of a filtered list
- [ ] List load keeps `compare` and `row` from the URL. Changing page, filters, or sort keeps them. Changing Explore `resource` clears them. **Clear selection** removes `compare` from the list URL
- [ ] A shared record URL with no query still loads the record; in-page Back goes to the default list with `row` set and does not invent filters or Compare checks
- [ ] Missing or malformed id shows the per-table not-in-archive sentence and keeps Back
- [ ] Flag record keeps the hypothesis sentence and does not invent a provenance strip
- [ ] Explore method honesty, method mix, org-type, and severity charts stay on the list
- [ ] Contract record shows Community sightings after Award and before Contract / Provenance
- [ ] After awards and published sightings load successfully, zero published sightings render **No community sightings yet.** and **Community photos are soft sightings, not a completion verdict.**
- [ ] If the awards read or a published-sightings read fails, the sightings block shows **Not available yet** and does not claim zero sightings
- [ ] Published photos render in that block from `GET /v1/site-evidence/{id}/photo`; caption, date, award place, and capture coordinates appear only when stored; more than one award labels photos by stored supplier name; the page never says **verified complete**
- [ ] Record page has no upload control
- [ ] `GET /v1/site-evidence/{id}/photo` returns bytes and the stored content type only for `published_sighting`; `submitted`, `rejected`, `hold_escalate`, unknown id, and missing archive object return 404; responses never include `device_hash`; there is no public bytes route keyed by `document_id`
- [ ] Each of the five record pages has one Sources link labelled **Browse sources** and does not show **Source registry**
- [ ] Unknown fields stay blank; no coat of arms; civic copy
- [ ] Map and Graph selection panels are unchanged
- [ ] Unit tests cover the URL helpers, Compare parse, row parse, and sightings empty/gallery copy
- [ ] UI tests cover the five record routes, no list rail, Back restore of filters/page/compare/row, Clear selection removing `compare`, shared-URL Back, missing id, sightings block order and copy, failed sightings load showing **Not available yet**, no upload control, and one **Browse sources** link
- [ ] API tests cover the published-only photo read on an isolated database

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Back drops Ekiti filters or page 2 | Copy the full list query onto the record URL and rebuild Back from that query |
| Browser Back loses the opened row | Write `row` onto the list history entry before pushing the record |
| Compare checks vanish because they were React state | Persist `compare` on the list URL and keep it across list loads |
| Sightings read as completion | Soft copy only; never **verified complete** |
| Unpublished photo leaked | Photo read 404 unless `published_sighting`; no `document_id` bytes route |
| Spec PR accidentally ships UI | This PR is spec and README only |

## 7. Open questions

None. Wale closed the pattern, the Explore path, the Sources label, sightings placement, and Back restore of filters, page, and row/selection on 2026-12-18.
