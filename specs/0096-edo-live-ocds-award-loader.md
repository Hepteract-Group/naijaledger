# Spec 0096 — Edo live OCDS award-page loader

- **Epic / Issue**: E2 / E5 / [#411 spec: Edo live OCDS award-page loader](https://github.com/Hepteract-Group/naijaledger/issues/411)
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: yes — live-leaf licence gate only. Mapping,
  identity, and the 2026-12-31 probe facts in this spec stay closed. Only the
  founder signs `docs/licences` records. The live leaf stays off until a signed
  record for that leaf is on `main`.

This spec PR writes the contract only. It does not implement the loader, seed,
approve, or enable a source, sign a licence, write live Memgraph, or touch
`naijaledger_demo`.

## 1. Problem

Edo already has an Open Contracting Partnership (OCP) Data Registry archive
(publication 102, PDDL — `specs/0041-ocp-state-bulk-awards.md` and
`docs/licences/ocp-state-edo.md`). That archive is a different path. This spec
does not fetch publication 102.

Spike [#202 spike: find a live Edo award page](https://github.com/Hepteract-Group/naijaledger/issues/202)
recorded no live award URL on 2026-10-01. Spec 0090 listed that spike as a trap
and forbade seeding it while no award page answered.

A read-only re-probe on 31 Dec 2026, about 04:06–04:09 Europe/London (UTC+0),
found a live award leaf:

`https://e-procurement.edostate.gov.ng/ocds`

HTTP 200. HTML table columns: OCID, MDA, Project, Amount, Published Date,
Actions (JSON). Contractor is not on the list. It is on the JSON child, for
example `https://e-procurement.edostate.gov.ng/ocds/20/json`.

Explore can show archive rows for Edo. It cannot refresh them from this live
leaf. This spec is the contract for that live loader.

Derives from `docs/architecture/SYSTEM_DESIGN.md` §4.2–4.7 (fetch, archive,
normalize, canonical store), `docs/architecture/data-model.md`,
`specs/0012-ocds-normalizer.md`, spec 0041 §3.1 identity, and
`.cursor/rules/provenance-and-verification.mdc`.

## 2. Scope & non-scope

- **In scope** (the later implementation PR that satisfies this spec)
  - Fetch the live Edo `/ocds` list pages and each same-origin JSON child linked
    from those rows.
  - Map only fields printed on that table or in that JSON. Unknown fields stay
    null. Do not invent the pagination row that was missing on 2026-12-31.
  - Convert mapped rows to an OCDS release package and load with
    `identity="ocp"` so live rows can converge with the OCP archive on OCID.
  - Later implementation may seed and enable the live leaf only after a
    founder-signed `docs/licences` record for that leaf is on `main`. Until that
    record is on `main`, later implementation must not seed, approve, or enable
    the live leaf. The existing OCP bulk URL stays a separate approved source
    gated by `docs/licences/ocp-state-edo.md`.
  - Fixture tests (list HTML + JSON child; no live network). Idempotent reload.
  - CLI / make target (`portal-load-edo` or shared `--source edo`).
- **Out of scope**
  - This spec PR: no loader code, no catalog change, no source enable, no
    licence file, no live Memgraph write, no `naijaledger_demo`.
  - Fetching OCP publication 102.
  - Seeding or fetching as sources: `edostateocds.cloudware.ng`,
    `eprocurement.edostate.gov.ng`, `edpms.edostate.gov.ng`. Those hosts timed
    out or did not resolve on 2026-12-31.
  - Following the JSON `license` / `publicationPolicy` URL onto the timed-out
    host `eprocurement.edostate.gov.ng`.
  - Homepage `/` vendor-registration shell (Inertia/JS; no award table).
  - Inventing contractor, award date, amount, OCID, or the missing pagination
    row.
  - Agent-written or agent-signed `docs/licences` records. Only the founder
    signs those files.
  - Reusing `docs/licences/ocp-state-edo.md` as permission to ingest the live
    leaf. That record covers publication 102 only.
  - Published claims.
  - Full #239 adapter kit.

## 3. Design

```text
GET  https://e-procurement.edostate.gov.ng/robots.txt
GET  https://e-procurement.edostate.gov.ng/ocds
     → archive HTML + fetch record BEFORE parse
  → read printed table rows and JSON child hrefs
  → follow ?page=N while the archived page still contains award rows
GET  each same-origin JSON child linked from those rows
     sample: /ocds/20/json
     → archive that child as its own document + fetch record BEFORE parse
  → extract the OCDS 1.1 JSON object from the HTML “OCDS JSON View” page
  → one extraction per child document
  → edo_live_rows_to_ocds_package for that OCID
  → normalize_ocds_document → load_normalized_release(identity="ocp")
     award and contractor provenance cite the child document, not the list HTML
```

`robots.txt` on 2026-12-31 returned HTTP 200 with `User-agent: *` and an empty
`Disallow:`. `/ocds`, `/ocds/20/json`, and `/ocds?page=2` were allowed. TLS
verify stays on. No login. Pace requests: at least one second between requests
on this host. Identifying User-Agent is enough; the 2026-12-31 pass did not
need a browser User-Agent.

The list page is the catalog leaf. The JSON child is the award payload, because
contractor and award id live there. Follow JSON links printed on the list. Do
not guess `/ocds/{n}/json` from the OCID, and do not invent a child id.

A static GET of homepage `/` is not a row source. On 2026-12-31 that URL was
HTTP 200, title `EDPPA - eRegistration`, with Ziggy route `ocds.index` →
`ocds` and no award table.

### 3.1 Identity (spec 0041 §3.1)

Live Edo loads **must** call `load_normalized_release(..., identity="ocp")`.
Default `"legacy"` would double-count when the supplier string drifts and would
replace `meta` wholesale, wiping `ocp_retrieved_on`.

| Key | Rule |
| --- | --- |
| `tenders.ocid` | The OCID printed on the list and in the JSON child, unchanged. Sample: `ocds-fmoaoq-edsg-629462`. |
| `ocds_award_id` | Prefer the award `id` printed in the JSON child. Sample: `ocds-fmoaoq-edsg-629462-award`. If that id is missing, emit `{ocid}:award:0` for a single-award row. Never insert an award with a null `ocds_award_id`. Spec 0088 records that `{ocid}:award:0` does not match an archive `{ocid}-award` row. Keep the printed id first so a live child that prints `{ocid}-award` can converge with the OCP Edo archive. |
| `ocds_contract_id` | The 2026-12-31 JSON sample recorded no contract object in the probe notes. If a later child prints a contract id, store the namespaced form `{ocid}:{publisher_id}` (spec 0041). If a contract row is written and no id is printed, emit `{ocid}:contract:0`. Do not invent a publisher contract id. |
| Award lookup | `(tender_id, ocds_award_id)` — not supplier. A drifted company string updates the existing award. |
| Parties | Same get-or-create path as `load_normalized_release`: `party_type` + `lower(canonical_name)` after strip. |
| `source_kind` | Live load stamps `live_portal` on tender / award / contract meta. |
| Null / meta | Null-never-erases. `meta` shallow-merge. Live non-null beats archive non-null. A live load that omits `ocp_retrieved_on` leaves that key in place. |
| `state_code` | Stamp `tender.nlStateCode` = `ED`. Edo in `nigeria_states.json` is `ED`. |

If the list OCID and the JSON child OCID disagree, write neither row for that
pair, increment `ocid_mismatch`, and leave any already-stored tender unchanged.

### 3.2 Observed list fields (2026-12-31)

Page 1 HTML table columns: **OCID, MDA, Project, Amount, Published Date,
Actions (JSON)**.

Eight data rows were in the HTML `tbody`. Pagination text said “Showing 1 to 10
of 11 results”. Page 2 (`/ocds?page=2`) returned HTTP 200 with an empty
`<tbody>` and “Showing 11 to 11 of 11 results”. Contractor is **not** on the
list table.

Sample list row:

- OCID `ocds-fmoaoq-edsg-629462`
- MDA `EDO STATE UNIVERSAL BASIC EDUCATION BOARD`
- Project `RENOVATION AND REVAMPING OF UHIELE PRIMARY SCHOOL, UHIELE-EKPOMA, EDO CENTRAL, ESAN WEST (PHASE 2, LOT 1)`
- Amount `435,444,393.00`
- Published Date `2025-03-20 10:30:00`

Other page-1 OCIDs recorded on that pass: `ocds-fmoaoq-edsg-253466`,
`253409`, `375556`, `892836`, `701964`, `825548`, `032172`. Newest published
dates on that page are March 2026.

| List column | Canonical use |
| --- | --- |
| OCID | Discovery key. Skip the row if the text does not match `ocds-…`. |
| MDA | Fallback buyer / procuring entity only when the JSON child omits buyer. Prefer the JSON buyer when both are present. |
| Project | Fallback tender title only when the JSON child omits title. Prefer the JSON title when both are present. Empty title → store the `ocid` as title, because `NormalizedTender.title` is a required `str` and cannot be stored null. Do not invent a project name. |
| Amount | List amount is a cross-check, not the award payload. Canonical amount comes from the JSON award value, then JSON tender value. Parse naira with `parse_naira_amount`. Unparseable → null. Do not invent a figure. |
| Published Date | `tender.nlPublicationDate` when parseable. Observed shape: `YYYY-MM-DD HH:MM:SS`. Store it as a publication stamp. Award date comes from the JSON child. |
| Actions (JSON) | Same-origin child URL for that row. Follow the printed href. |

Store printed strings. Do not rewrite case.

### 3.3 Observed JSON child fields (2026-12-31)

`GET https://e-procurement.edostate.gov.ng/ocds/20/json` returned HTTP 200.
OCDS 1.1 JSON sat inside an HTML “OCDS JSON View” page. Implementation must
extract the JSON object from that page. The HTML view is the wrapper around
that JSON.

Release `ocds-fmoaoq-edsg-629462`:

| Field | Value on 2026-12-31 |
| --- | --- |
| `ocid` | `ocds-fmoaoq-edsg-629462` |
| buyer / procuring entity | EDO STATE UNIVERSAL BASIC EDUCATION BOARD |
| tender value | 435444393 NGN |
| procurement method | `limited` / `RESTRICTED TENDERING` |
| award id | `ocds-fmoaoq-edsg-629462-award` |
| award status | `active` |
| award date | `null` |
| award value | 435444393 NGN |
| supplier | INTER FLASH UNIQUE LIMITED (id `16`) |
| `license` | URL on timed-out host `eprocurement.edostate.gov.ng` |
| publisher | Edo State Public Procurement Agency |

| JSON field | Canonical use |
| --- | --- |
| `ocid` | Must match the list OCID for that child. |
| buyer / procuring entity | Buyer party. |
| tender title | Tender title when present. |
| tender / award `value.amount` | Naira. Store integer kobo (`435444393` NGN → `43544439300` kobo). Prefer award value. If award value is absent, use tender value. Unparseable → null. Zero is a published zero; store 0. |
| procurement method | Store the printed method when present. Do not invent a method. |
| award `id` | `ocds_award_id`. |
| award `status` | Store printed status as raw. Do not invent a display vocabulary. |
| award `date` | `awards.awarded_at` when parseable. **Null stays null.** Do not copy Published Date into award date. |
| supplier | Supplier party. Empty supplier → write the tender, write no award. Do not invent a contractor. |
| `license` | Do not fetch. Record that the URL was unread. |

### 3.4 Pagination gap

On 2026-12-31 the portal claimed 11 results and served 8 list rows. Page 2 was
empty. Implementation must:

- Load only award rows present in archived list HTML and successfully fetched
  JSON children.
- Not invent the missing row, a synthetic OCID, or a placeholder contractor.
- Record `pagination_claimed` from the printed pagination text when present,
  `rows_present` from archived list rows, and increment `pagination_mismatch`
  when those counts disagree or a claimed page has an empty table.
- Treat an empty later page as the end of readable rows. Do not fabricate the
  remainder.

Optional `max_rows` is a test / CLI cap only. The product default is every
award row actually present on the live pages.

### 3.5 Amounts, dates, and nulls

- Amount `435,444,393.00` and JSON `435444393` NGN are the same published
  figure on the sample. Store kobo from the JSON number when the JSON parses.
- If list amount and JSON amount both parse and disagree, store a null amount
  for that OCID, increment `amount_mismatch`, and still write the tender when
  OCID, title, and buyer are otherwise usable. Do not pick a winner by page
  order. Do not invent a figure.
- Award date `null` stores null `awarded_at`.
- Published Date `2025-03-20 10:30:00` may store `nlPublicationDate` when it
  parses. It must not fill `awarded_at`.
- Unparseable dates stay null. Do not substitute another date.

### 3.6 Fetch, archive, provenance

Follow P1/P2: archive list HTML and each JSON-child body, and write a
`fetch_records` row, before parse. Each JSON child is its own archived
document. Do not fold several children into one document. The catalog URL
stays the HTML leaf `https://e-procurement.edostate.gov.ng/ocds`.

Award and contractor provenance must cite that child’s `document_id`, its
extraction, the child URL or fetch id, and the `ocid`. Contractor provenance
must not cite only the list HTML: the list does not print contractor. List
HTML may still be archived for discovery. Tender fields that exist only on the
list may cite the list document. Every loaded tender and award needs a
`provenance_edge`.

If a JSON child returns HTTP 200 with no extractable OCDS object, that child is
a failed fetch. Do not invent contractor or award id from the list. The list
does not print contractor.

Keep `OCP Data Registry — Edo awards` unchanged. Dedicated portal-load fetch
must read `/ocds` and the JSON children. A GET of `/` yields zero awards.

### 3.7 Licence gate

The JSON `license` and `publicationPolicy` fields pointed at
`https://eprocurement.edostate.gov.ng/epps/viewInfo.do?section=statistics&selectedItem=viewInfo.do?section=statistics`.
That host timed out on 2026-12-31. Licence text was unread. Do not invent a
licence phrase. Do not fetch that URL as part of this loader: the host is a
named timeout host and is out of scope.

`docs/licences/ocp-state-edo.md` is signed for publication 102 only. It does
not authorize `https://e-procurement.edostate.gov.ng/ocds`.

Founder rule: only the founder signs `docs/licences` records. A source stays
off until a signed record for that source is on `main`. Later implementation
must not seed the live leaf, must not set `approved_by` for it, and must not
enable it, until that signed note is on `main`. Do not use
`approved_by=human:issue-411` or any agent signature to turn the leaf on.
Fixture tests may run without that record. Live fetch against the public leaf
for fixture capture is a later implementation concern; catalog seed, source
approval, and enable may not happen before the signed record.

This spec PR does not create or sign that record.

## 4. Data contracts / schemas

Implementation (not this spec PR):

- Seed, only after the licence gate: `SourceCreate` name
  `Edo State Public Procurement Agency — live OCDS awards`, jurisdiction
  `state`, region `Edo`, category `procurement`, url
  `https://e-procurement.edostate.gov.ng/ocds`, `fetch_method=http`,
  `format=html`, `ingest_role=leaf`. This spec PR does not insert the seed.
- Adapter id: `edo-live-ocds-awards`. Method version `edo-live-ocds-awards-1`.
- Converter: `edo_live_rows_to_ocds_package`.
- Output: OCDS release package consumed by `normalize_ocds_document` /
  `load_normalized_release(identity="ocp")`.
- `tender.nlStateCode` = `ED`.
- Amounts stored as integer kobo.
- Provenance: each JSON child is archived as its own document. Award and
  contractor provenance cite that child `document_id`, its `extraction_id`,
  the child URL or fetch id, and the `ocid`. Contractor provenance must not
  cite only the list HTML.
- Load summary: inserted, updated, skipped, plus `pagination_claimed`,
  `rows_present`, `pagination_mismatch`, `ocid_mismatch`, `amount_mismatch`.
- CLI: `naijaledger-portal-load --source edo` plus a `make portal-load-edo`
  target.
- Startup registry: add the source only in a later implementation PR, and only
  after a founder-signed `docs/licences` record for that leaf is on `main`.
- Licence record: only the founder writes and signs it. Agents must not
  create, edit, or sign `docs/licences/edo-live-ocds.md` or any other licence
  file for this leaf.

OCDS release (one per kept OCID), sample mapping:

- `ocid`: `ocds-fmoaoq-edsg-629462`
- `tender.title`: printed project / JSON title
- `tender.procuringEntity`: printed MDA / JSON buyer
- `tender.value.amount`: 435444393 when that JSON value is the archived figure
- `tender.procurementMethod`: printed method when present
- `tender.nlPublicationDate`: `2025-03-20` or the parsed published timestamp
- `awards[0].id`: `ocds-fmoaoq-edsg-629462-award`
- `awards[0].date`: null on the 2026-12-31 sample
- `awards[0].value.amount`: 435444393 when present
- `awards[0].suppliers[0].name`: `INTER FLASH UNIQUE LIMITED`
- parties: buyer from entity, supplier from JSON supplier

## 5. Acceptance criteria (testable)

These apply to the implementation PR, not this spec PR.

- [ ] Fixture (saved list HTML + saved JSON-child HTML/JSON; no live network)
      yields the sample OCID `ocds-fmoaoq-edsg-629462` with supplier
      `INTER FLASH UNIQUE LIMITED` and amount `43544439300` kobo.
- [ ] Reload is idempotent on `ocid`. Tender count does not rise.
- [ ] Load uses `identity="ocp"`. A second payload with the same award id and
      a different supplier string updates one award; it does not insert a
      second award.
- [ ] Award date null on the JSON child stores null `awarded_at`. Published
      Date is not copied into award date.
- [ ] Empty supplier writes a tender and zero awards for that OCID.
- [ ] Unparseable amounts stay null. No fabricated naira values.
- [ ] A fixture whose list amount and JSON amount disagree stores a null
      amount and increments `amount_mismatch`.
- [ ] A fixture whose pagination claims more rows than the archived tables
      contain writes only the rows present and increments
      `pagination_mismatch`. The missing row is not invented.
- [ ] List OCID and JSON child OCID disagreement writes neither row for that
      pair and increments `ocid_mismatch`.
- [ ] JSON child fetch archives bytes before parse. Each JSON child is its
      own document. A list-only fixture with no JSON child loads zero
      contractors.
- [ ] Loaded tenders store `state_code` `ED`.
- [ ] Empty title stores the `ocid` as title because `NormalizedTender.title`
      cannot be stored null. The loader does not invent a project name.
- [ ] Award and contractor provenance cite the archived JSON child
      `document_id`, its extraction, the child URL or fetch id, and the
      `ocid`. A fixture fails if contractor provenance cites only the list
      HTML document.
- [ ] Until a founder-signed `docs/licences` record for the live Edo `/ocds`
      leaf is on `main`, the implementation PR does not seed that URL, does
      not set `approved_by` for it, and does not enable it.
      `approved_by=human:issue-411` is not a signed licence record.
      `docs/licences/ocp-state-edo.md` does not satisfy this gate.
- [ ] Implementation does not fetch OCP publication 102.
- [ ] Implementation does not seed or fetch as sources
      `edostateocds.cloudware.ng`, `eprocurement.edostate.gov.ng`, or
      `edpms.edostate.gov.ng`.
- [ ] Unit tests do not call the live portal.
- [ ] CLI / make target documented. Method versioned in code.
- [ ] Homepage `/` is not used as an award row source.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Loader reads the registration homepage and finds no awards | Catalog leaf is `/ocds`; `/` is out of scope |
| Contractor invented from the list | List has no contractor; contractor comes only from the JSON child |
| Contractor provenance cites the list HTML | Each JSON child is its own document; award and contractor edges cite that child |
| Fallback `{ocid}:award:0` fails to match archive `{ocid}-award` | Keep the printed JSON award id first; record the mismatch if a later child omits the id |
| Null award date filled from Published Date | Award date stays null when the JSON date is null |
| Missing pagination row invented to match “11 results” | Load only rows present; record `pagination_mismatch` |
| Guessed `/ocds/{n}/json` URLs | Follow printed JSON hrefs only |
| Double-count against OCP publication 102 | Same `ocid`; printed award id; `identity="ocp"` |
| Archive overwrite of a fresher live amount | `source_kind=live_portal`; live beats archive under `identity="ocp"` |
| Timeout licence host fetched or seeded | Named timeout hosts stay out of scope; do not follow the licence URL |
| Live leaf seeded or enabled with no signed licence note | Later implementation must not seed or enable until a founder-signed `docs/licences` record for the live leaf is on `main` |
| Agent reuses the OCP archive licence for the live leaf | OCP record covers publication 102 only; only the founder signs licence records |
| HTML JSON view parsed as a table | Extract the OCDS JSON object from the child page |

## 7. Open questions

- **Licence gate (blocking, founder only).** The live JSON licence URL sits on
  `eprocurement.edostate.gov.ng`, which timed out on 2026-12-31. Licence text
  was unread. Only the founder may sign a `docs/licences` record for
  `https://e-procurement.edostate.gov.ng/ocds`. Until that signed note is on
  `main`, later implementation must not seed, approve, or enable that leaf.
  Mapping, identity, and probe facts in this spec stay as written.
- **Pagination gap (non-blocking for the spec; blocking for inventing rows).**
  Page 2 returned an empty table while pagination said 11 results. A later
  probe may explain the gap. Until then, implementation loads only rows
  present and does not invent the missing row.

The live URL question on #202 is closed by the 2026-12-31 probe. OCP
publication 102 remains a separate signed archive path.
