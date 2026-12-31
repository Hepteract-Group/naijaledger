# Spec 0086 — Ebonyi awarded-contracts HTML → finance load

- **Epic / Issue**: E5 / #199 (also E2 seed leaf). Part of #5 and #2.
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: yes — live-leaf licence gate only. Mapping,
  identity, and the 2026-12-30 probe facts in this spec stay closed. Only the
  founder signs `docs/licences` records. The live leaf stays off until a signed
  record for that leaf is on `main`.

## 1. Problem

Ebonyi already has an Open Contracting Partnership (OCP) Data Registry archive
(publication 86, PDDL — `specs/0041-ocp-state-bulk-awards.md` and
`docs/licences/ocp-state-ebonyi.md`). The live portal leaf
`https://ebonyieprocure.eb.gov.ng/award_contract_.php` is not in `catalog.py`.
Explore can show archive rows for Ebonyi; it cannot refresh them from the live
awards table.

This spec is the contract for that live loader. It follows the Osun live-HTML
pattern in `specs/0044-osun-awarded-contracts-html.md` and the archive-convergence
identity rules in spec 0041 §3.1. Derives from `docs/architecture/SYSTEM_DESIGN.md`
§4.2–4.7 (fetch, archive, normalize, canonical store) and
`.cursor/rules/provenance-and-verification.mdc`.

Probe of the live leaf and its DataTables endpoint: 2026-12-30, about 23:43–23:47
Europe/London (UTC+0). The 2026-10-01 probe in
`docs/learnings/2026-10-01-missing-state-procurement.md` recorded about 705 award
rows on the same URL. This pass counted 698 API rows.

## 2. Scope & non-scope

- **In scope**
  - Fetch the live Ebonyi awarded-contracts leaf and the public DataTables JSON
    that fills its empty table.
  - Map only fields printed on that table / in that JSON.
  - Convert mapped rows to an OCDS release package and load with
    `identity="ocp"` so live rows converge with the OCP archive.
  - Later implementation may seed and enable the live HTML leaf only after a
    founder-signed `docs/licences` record for that leaf is on `main`. Until that
    record is on `main`, the later implementation must not seed or enable the
    live leaf. The existing OCP bulk URL stays a separate approved source gated
    by `docs/licences/ocp-state-ebonyi.md`.
  - Fixture tests (≥2 OCIDs, no live network). Idempotent reload.
  - CLI / make target (`portal-load-ebonyi` or shared `--source ebonyi`).
- **Out of scope**
  - This spec PR: no loader code, no catalog change, no source enable, no live
    Memgraph write, no `naijaledger_demo`.
  - Tender notices and other Ebonyi pages.
  - `https://ebonyieprocure.eb.gov.ng/award_publication.php` (separate publication
    table; columns include phone number and email address).
  - `https://ebonyieprocure.eb.gov.ng/awarded_contracts.php` (different page; no
    OCDS rows on 2026-12-30).
  - `contract_view.php` detail crawl (the table links returned HTTP 404 on
    2026-12-30).
  - Excel / PDF export acts on the same API.
  - Full #239 adapter kit.
  - OCP bulk download itself (already 0041).
  - Inventing a PDDL phrase for the live portal. None was printed on the awards
    page.
  - Agent-written or agent-signed `docs/licences` records. Only the founder
    signs those files.
  - Seeding or enabling the live leaf before a founder-signed live-leaf
    licence record is on `main`.
  - Published claims.

## 3. Design

```text
GET  https://ebonyieprocure.eb.gov.ng/award_contract_.php
     → archive HTML shell (empty <tbody>; not a row source)
POST https://ebonyieprocure.eb.gov.ng/admin/api/api-request.php
     act=AwardContract.fetchAwardedContracts
     → archive JSON bytes + fetch record BEFORE parse
  → unescape / strip HTML in each cell; keep printed text
  → ebonyi_rows_to_ocds_package(max_rows)
  → create_extraction(payload=package)
  → normalize_ocds_document → load_normalized_release(identity="ocp")
```

A static GET of the leaf is not enough. On 2026-12-30 the HTML was HTTP 200,
37182 bytes, table `#contractTable`, empty `<tbody>`, zero `ocds-` strings.
Inline JS sets `API_URL = "admin/api/api-request.php"` and DataTables
`serverSide: true` with `act=AwardContract.fetchAwardedContracts`.

Unlike Anambra (`docs/learnings/2026-12-11-anambra-datatables-ajax-fetch.md`):

| URL | 2026-12-30 result |
| --- | --- |
| `POST /admin/api/api-request.php` | HTTP 200 JSON, `recordsTotal=698`. Works with or without the page `PHPSESSID`. |
| `POST /api/api-request.php` | HTTP 404 |
| Excel export GET on the admin API | HTTP 200, empty body. Do not use. |

`robots.txt` allows `/` and disallows only `/cgi-bin/`. No login. No access code
was required on this pass. If a later probe gets 401/403, fail closed. Do not
credential-stuff, and do not fall back to `award_publication.php`.

Collect every DataTables page until the archived payload covers `recordsTotal`,
or request `length` ≥ `recordsTotal` (length 698 and length 5000 both returned
all 698 rows this pass). If the collected row count cannot cover `recordsTotal`,
stop and record a fetch failure. Do not load a partial table as if it were
complete.

Optional `max_rows` is a test / CLI cap only. The product default is the full
published set.

### 3.1 Identity (spec 0041 §3.1, same as Osun 0044)

Live Ebonyi loads **must** call `load_normalized_release(..., identity="ocp")`.
Default `"legacy"` would double-count when the supplier string drifts and would
replace `meta` wholesale, wiping `ocp_retrieved_on`.

| Key | Rule |
| --- | --- |
| `tenders.ocid` | The OCID printed in the OCID ID cell, unchanged (including `/`). Same string the OCP file uses for that contract. |
| `ocds_award_id` | Portal does not print a separate award id. Emit `{ocid}:award:0` for the single-award HTML/API row. |
| `ocds_contract_id` | Portal does not print a contract id. If a contract row is written, emit `{ocid}:contract:0`. Do not invent a publisher contract id. Prefer the archive file’s namespaced publisher id when both sources cover the same `ocid`. |
| Award lookup | `(tender_id, ocds_award_id)` — not supplier. A drifted company string updates the existing award. |
| Contract lookup | `(agency_id, ocds_contract_id)` — not supplier. |
| Parties | Same get-or-create path as `load_normalized_release`: `party_type` + `lower(canonical_name)` after strip. |
| `source_kind` | Live load stamps `live_portal` on tender / award / contract meta. |
| Null / meta | Null-never-erases. `meta` shallow-merge. Live non-null beats archive non-null. A live load that omits `ocp_retrieved_on` leaves that key in place. |

The Osun HTML mapper today emits awards and no `contracts[]`. Ebonyi v1 may do
the same. If a later change writes contracts, the namespaced id rule above is
mandatory.

### 3.2 Observed columns (2026-12-30)

HTML `<thead>` and the PDF-export header list in the same page:

`SNO`, `OCID ID`, `Procuring Entity`, `Project Title`, `Contract Amount`,
`Release Date`, `Status`, `Contractor/Supplier`, `Budget Year`, `Award Date`.

Each DataTables `data[]` row is 10 cells. Each cell is a one-element list. Cells
1–3 wrap `<a href="contract_view.php?id=…">`. Cell 6 wraps `<span>`. Cell 0
(`SNO`) is a bare serial number with no HTML. Amounts arrive as the HTML entity
`&#x20a6;` plus digits, or as the `₦` character plus digits. On the 698-row
payload, 255 amount cells used `&#x20a6;` and 443 already used `₦`. Unescape,
then strip tags, then map. `parse_naira_amount` on an unescaped `&#x20a6;…`
string returns null, so unescape is required before parse. Do not keep markup
in canonical fields.

| Index | Header | Canonical use |
| --- | --- | --- |
| 0 | SNO | Display index only. Not an identity. |
| 1 | OCID ID | `ocid`. Skip the row if the text does not match `ocds-…`. |
| 2 | Procuring Entity | Buyer / procuring entity. |
| 3 | Project Title | Tender title. Empty title → store the `ocid` as title (same as Osun `title or ocid`). Do not invent a project name. |
| 4 | Contract Amount | Naira via `parse_naira_amount` after unescape. Cells arrive as `&#x20a6;` or `₦`. Unparseable → null. Do not invent a figure. |
| 5 | Release Date | Portal publication stamp → `nlPublicationDate` when parseable. Observed shapes: `YYYY-MM-DDTHH:MM:SS` and `YYYY-MM-DDTHH:MM`. |
| 6 | Status | Store `nlStatusRaw` as the printed Status. Set `nlStatusDisplay` only when `normalize_portal_status` returns a label. Leave display unset for `Active` and `Planning Stage`. Do not invent a display vocabulary. Observed values: `Active` (685), `Planning Stage` (13). |
| 7 | Contractor/Supplier | Supplier. Empty → write the tender, write no award. Do not invent a contractor. |
| 8 | Budget Year | Fiscal year via `_year_from_text` (first `19xx`/`20xx` token). Empty or no year token → null. Observed values include `2025`, `2018 Budget`, `2019 Budgetary provision`, `Ebonyi State 2023 Budget`. |
| 9 | Award Date | `awards.awarded_at` when parseable. Observed shape: `YYYY-MM-DD HH:MM:SS`. Empty → null. |

Counts on the 698-row payload: 697 distinct OCIDs; 45 amounts were a bare `₦`
with no digits; 6 amounts were `₦0`; 13 contractors empty; 9 titles empty; 9
budget years empty; 17 award dates empty.

Issue #199 example, still present this pass:

- OCID `ocds-zinqhl-136314-EB/HLT/EP004-NG`
- Procuring entity `MINISTRY OF HEALTH`
- Title `PROCUREMENT OF LAB EQUIPMENT FOR BASIC VIROLOGY RESEARCH LAB SETUP`
- Amount `₦1400000000`
- Contractor `EUSLAR CONSULTANCY SERVICES LTD`

Store printed strings. Do not rewrite case.

Every OCID this pass started with `ocds-zinqhl-`. 663 of 698 OCIDs contained `/`.
Keep the slash. Do not URL-decode a different identifier than the printed text.

### 3.3 Amounts, zeros, and bad dates

- `₦0` is a published zero. Store 0. Do not drop the row.
- Bare `₦` has no digits. `parse_naira_amount` returns null. Store null. Never
  invent a figure.
- Amounts with commas or kobo (`₦112,000,000.00`, `₦1665117079.93`) parse as
  printed.
- Fixture amount `&#x20a6;13965398010` stores `13965398010` after unescape.
  Unparseable amounts stay null. Do not invent a figure.
- One award date this pass was `0001-02-20 13:00:00`. `parse_portal_date` would
  currently accept year 0001. Treat a parsed award or release date whose year is
  outside 1990–2100 as unparseable → null. Do not substitute another date.

### 3.4 Duplicate OCID

One OCID appeared twice: `ocds-zinqhl-001993/EB/PWR/EP021/2020/NG`. Same entity,
title, and amount `₦85339950`. Contractors differed (`BRAKARE LIGHT UP NIG. LTD`
with award date `2020-08-21 03:58:40`, and `AGELINK NETWORK LIMITED` with an
empty award date).

Within one archived payload:

- Identical mapped rows for the same `ocid` collapse to one release.
- If two rows for the same `ocid` disagree on contractor or parsed amount, write
  neither row for that `ocid` on this run, increment `duplicate_ocid_conflict`,
  and leave any already-stored tender unchanged.
- Do not merge the two contractor strings. Do not pick a winner by DataTables
  order.

### 3.5 Fetch, archive, provenance

Follow P1/P2: archive the API JSON bytes and write a `fetch_records` row before
parse. The catalog URL stays the HTML leaf so adapter routing has a stable
source URL. The evidentiary body for rows is the JSON. Provenance region should
identify the `ocid` (and the leaf URL or fetch id). Every loaded tender and
award needs a `provenance_edge`.

`www.ebonyieprocure.eb.gov.ng/award_contract_.php` served the same empty shell.
If a later implementation seeds the leaf after the licence gate below, use the
non-`www` URL from the ticket.

Keep `OCP Data Registry — Ebonyi awards` unchanged. Dedicated portal-load fetch
must POST the admin API; a scrapling GET of the leaf alone yields zero rows.

No licence phrase (`licence`, `license`, `PDDL`, `Creative Commons`) appeared on
the awards HTML on 2026-12-30. Do not invent one. The OCP archive remains gated
by `docs/licences/ocp-state-ebonyi.md`. That record covers publication 86 only.
It does not authorize the live leaf.

Founder rule: only the founder signs `docs/licences` records. A source stays off
until a signed record for that source is on `main`. Later implementation must
not seed the live leaf, must not set `approved_by` for it, and must not enable
it, until that signed note is on `main`. Do not use
`approved_by=human:issue-199` or any agent signature to turn the leaf on.

## 4. Data contracts / schemas

DataTables success envelope observed 2026-12-30:

```json
{
  "draw": 1,
  "recordsTotal": 698,
  "recordsFiltered": 698,
  "data": [
    [
      [1],
      ["<a href=\"contract_view.php?id=ocds-zinqhl-129188-EB/IDC/EP001-NG\">ocds-zinqhl-129188-EB/IDC/EP001-NG</a>"],
      ["<a href=\"contract_view.php?id=ocds-zinqhl-129188-EB/IDC/EP001-NG\">MINISTRY OF INFRASTRUCTURAL DEVELOPMENT FOR CONCESSION</a>"],
      ["<a href=\"contract_view.php?id=ocds-zinqhl-129188-EB/IDC/EP001-NG\">CONSTRUCTION OF  NWEZENYI FLYOVER AND ANCILLARY ROAD, IN IZZI LOCAL GOVERNMENT AREA, EBONYI STATE</a>"],
      ["&#x20a6;13965398010"],
      ["2025-09-01T14:19:55"],
      ["<span class=\"text-success\">Active</span>"],
      ["KOTON OKENWA LTD"],
      ["2025"],
      ["2026-01-23 16:33:29"]
    ]
  ]
}
```

POST body fields the page sends: `act`, `filterBy`, `mda`, `startDate`,
`endDate`, plus DataTables `draw` / `start` / `length`. Unfiltered load uses
empty `mda` / dates and `filterBy=release_date`.

OCDS release (one per kept `ocid`):

- `ocid`: printed OCID
- `tender.title`, `tender.procuringEntity`, `tender.value` when amount parses
- `tender.nlStateCode` = `EB`
- `tender.nlFiscalYear` when a year token exists
- `tender.nlStatusRaw` as the printed Status when Status is present.
  `tender.nlStatusDisplay` only when `normalize_portal_status` returns a label.
  Leave display unset for `Active` and `Planning Stage`. Do not invent a
  display vocabulary.
- `tender.nlPublicationDate` when Release Date parses and year is in range
- `awards[0].id` = `{ocid}:award:0` when contractor is non-empty
- `awards[0].value` when amount parses (including 0)
- `awards[0].date` when Award Date parses and year is in range
- parties: buyer from entity, supplier from contractor
- load path: `normalize_ocds_document` → `load_normalized_release(identity="ocp")`

Load summary includes inserted / updated / skipped, plus
`duplicate_ocid_conflict` and the API `recordsTotal`.

Header map is versioned in code (`method_version`). Detect columns by header
name, not by copying Ekiti indices.

## 5. Acceptance criteria (testable)

These apply to the implementation PR, not this spec PR.

- [ ] Fixture (saved DataTables JSON or HTML rendered from that JSON; no live
      network) yields ≥2 OCIDs → tenders/awards loaded.
- [ ] Reload is idempotent on `ocid`. Tender count does not rise.
- [ ] Load uses `identity="ocp"`. A second payload with the same
      `{ocid}:award:0` and a different supplier string updates one award; it
      does not insert a second award.
- [ ] Amount `₦0` stores 0. Bare `₦` stores null. No fabricated naira values.
- [ ] Fixture amount `&#x20a6;13965398010` stores `13965398010` after unescape.
      Unparseable amounts stay null. Do not invent a figure.
- [ ] Empty Project Title stores the printed `ocid` as title and does not invent
      a project name.
- [ ] Empty contractor writes a tender and zero awards for that `ocid`.
- [ ] Printed Status is stored as `nlStatusRaw`. `nlStatusDisplay` is set only
      when `normalize_portal_status` returns a label, and stays unset for
      `Active` and `Planning Stage`. No invented display vocabulary.
- [ ] Award date `0001-02-20 13:00:00` stores null `awarded_at`.
- [ ] Conflicting duplicate OCID fixture writes neither contractor for that
      `ocid` and increments `duplicate_ocid_conflict`.
- [ ] Printed OCID with `/` is stored unchanged.
- [ ] Until a founder-signed `docs/licences` record for the live Ebonyi awards
      leaf is on `main`, the implementation PR does not seed that URL, does not
      set `approved_by` for it, and does not enable it. After that record is on
      `main`, catalog seeds `https://ebonyieprocure.eb.gov.ng/award_contract_.php`
      (`ingest_role=leaf`, `format=html`) and leaves the OCP Ebonyi bulk URL in
      place. `approved_by=human:issue-199` is not a signed licence record.
- [ ] Live fetch archives the admin API JSON before parse. A GET-only HTML
      fixture with an empty `<tbody>` loads zero awards.
- [ ] Product default loads every published row (`recordsTotal`). A payload that
      cannot cover `recordsTotal` records a fetch failure and writes no partial
      table. `max_rows` is allowed only as a test/CLI cap.
- [ ] Each loaded tender and award has a `provenance_edge` whose region
      identifies the `ocid` (and the leaf URL or fetch id).
- [ ] Unit tests do not call the live portal.
- [ ] CLI / make target documented. Column map versioned in code.
- [ ] `award_publication.php` is not fetched by this loader.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Implementer scrapes the empty HTML shell and loads nothing | Spec requires the admin DataTables POST; acceptance criterion for empty `<tbody>` |
| Anambra path copied blindly (`/api/api-request.php`) | Ebonyi admin path returned 200; `/api/` returned 404 on 2026-12-30 |
| Double-count against OCP publication 86 | Same `ocid`; `{ocid}:award:0`; `identity="ocp"`; party get-or-create |
| Archive overwrite of a fresher live amount | `source_kind=live_portal`; live beats archive under `identity="ocp"` |
| `award_publication.php` used as fallback | Out of scope; that page prints phone and email |
| Duplicate OCID with two contractors | Fail closed; do not merge names |
| Bare `₦` or year-0001 date stored as a real value | Null; never invent |
| Portal later requires an access code | Fail closed; no credential stuffing |
| Layout / JSON cell-shape drift | Versioned fixture from 2026-12-30; `method_version` |
| Product load stops at DataTables `pageLength` 10 | Product default covers `recordsTotal`; partial table is a fetch failure |
| Entity-encoded amount stored as null | Unescape `&#x20a6;` before `parse_naira_amount`; fixture `&#x20a6;13965398010` stores `13965398010` |
| Invented `nlStatusDisplay` for `Active` / `Planning Stage` | Store raw Status; display only when `normalize_portal_status` returns a label |
| Loaded tender or award missing provenance | Each loaded tender and award needs a `provenance_edge` |
| Live leaf seeded or enabled with no signed licence note | Later implementation must not seed or enable until a founder-signed `docs/licences` record for the live leaf is on `main` |
| Agent invents a PDDL phrase or reuses the OCP archive record for the live leaf | Page printed no licence phrase; OCP record covers publication 86 only; only the founder signs licence records |

## 7. Open questions

- **Licence gate (blocking, founder only).** The live awards page printed no
  licence phrase on 2026-12-30. Only the founder may sign a `docs/licences`
  record for that leaf. Until that signed note is on `main`, later
  implementation must not seed or enable
  `https://ebonyieprocure.eb.gov.ng/award_contract_.php`. Mapping, identity,
  and probe facts in this spec stay as written.

`contract_view.php` links 404’d on this pass, so v1 does not depend on detail
pages. If those pages later publish a real award id or contract id, a follow-up
can prefer that printed id over `{ocid}:award:0` / `{ocid}:contract:0`.
