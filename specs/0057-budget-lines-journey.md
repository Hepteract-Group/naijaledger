# Spec 0057 — Public budget lines journey

- **Epic / Issue**: public web / #327 feat: public budget lines journey
- **Status**: Approved
- **Author**: agent
- **Needs human decision?**: no — founder accepted the journey on 2026-12-13
- **Accepted design note**: agent-store `docs/budget-lines-journey.md` (founder-accepted journey)
- **Later stored-amount list rule**: after spec 0066, default `GET /v1/budget-lines` returns only `status=active`, `document_role=authoritative`, `jurisdiction=federal` rows. Comparison and superseded rows stay readable by id and provenance.

## 1. Problem

Citizens cannot read the loaded federal budget lines. `/budget-lines` has no page. The Budget Office source page **Explore data** opens the contracts list. There is no stored link from a budget line to a contract. Spec 0037 loaded the lines and left the public read API and Explore UI as follow-up.

The founder accepted the journey: exploration stays on budget lines, and on payments for the same office when those payments exist. Same-office payments are not a funding claim. Title, lede, empty, error, and source-page copy follow the accepted design note above.

## 2. Scope & non-scope

- In scope: `GET /v1/budget-lines`, `GET /v1/budget-lines/{id}`, `GET /v1/budget-lines/{id}/provenance`; `/budget-lines` and `/budget-lines/{id}`; nav and footer links; Budget Office source-page **Explore the budget lines**; same-office payments control when payments exist; honesty copy; tests.
- Out of scope: parser correction (#325 / PR #326); wiping or reloading the live archive; inventing office names; contracts Explore, Graph, or Map from a line; archive PDF download; publishing a budget line as a public accusation.

## 3. Design

Reuse Payments/Explore: kicker, civic title, lede, control bar, table, kobo formatter, provenance strip. Record layout is spec 0065: `/budget-lines/{id}` is its own page, not a right-hand rail.

Office is the stored `parties.canonical_name` for `agency_id`. After #326 is on main and the documents are loaded again, that stored name is the printed MDA name. The page does not copy a name out of the code and does not rewrite a stored `0`. A stored office name `0` displays as `0`.

Unknown fields stay blank (`—`). Allocated amounts are kobo ÷ 100 plus currency (never show raw kobo as naira).

Default list order: newest `fiscal_year`, then office name A–Z, then `code`, then `id`. After spec 0066, the default list is the canonical year set in that spec: `status=active`, `document_role=authoritative`, `jurisdiction=federal`. A comparison or superseded row stays readable by id and provenance.

Filters live in the URL: `q`, `year`, `agency_id`, `jurisdiction`, `document`, `source_id`, `offset`. Page size 50. Next stays available while this page returned 50 rows. No archive-wide total. The office filter writes `agency_id` from a stored party name.

`document` matches a stored fetch-path slug, A–Z after **All documents**.

From a line:

- **Other lines for this office** → `/budget-lines?agency_id=`
- **Payments recorded for this office** → `/payments?agency_id=` only when `GET /v1/payments?agency_id=&limit=1` returns a row. Copy: **These payments are recorded for this office. The archive does not show that they were paid from this line.**
- Source name opens the in-app source page
- Public fetch URL opens the Budget Office file when provenance has it
- A line with more than one provenance edge shows every archived page (do not pick a favourite)

Budget Office source page, when that source has at least one budget line: replace **Explore data** with **Explore the budget lines** → `/budget-lines?source_id=`. Other sources keep **Explore data**, including a Budget Office source with zero lines.

No demo, sample, fixture, or seed wording. Never swap in substitute rows. Never keep a Live pill over a failed load. Empty and error copy match the accepted design note.

## 4. Data contracts / schemas

Public budget line:

- `id`, `fiscal_year`, `agency_id`, `agency_name` (stored party name or null if lookup fails)
- `code`, `description`
- `allocated_amount`, `revised_amount`, `released_amount`, `utilised_amount` (kobo or null)
- `currency`, `jurisdiction`, `region`
- `source_id`, `source_name` from the first provenance document when present — list Source label only. Stable order for that pick: earliest provenance edge (`created_at`, then edge `id`), then that edge's document
- `created_at`, `updated_at`
- no `meta`

List envelope: `{ items, limit, offset, count }`. `count` is this page length.

Query:

- `q` ILIKE on `code` or `description`
- `year` integer
- `agency_id`, `source_id` UUID
- `jurisdiction` `federal` | `state` | `lga`
- `document` fetch-path slug

Provenance: same subject-edge shape as payments, plus `page` when stored. Dedicated budget-line provenance route returns **every** edge for the line (ordered by `created_at`, then edge `id`). Zero edges → `status=missing`. Unknown id → HTTP 404 on detail and provenance.

Document slug: last meaningful path segment of the fetch URL, stripping a trailing `download`.

## 5. Acceptance criteria (testable)

- [ ] Nav and footer link **Budget lines** to `/budget-lines`
- [ ] List columns: Year, Office, Code, Description, Allocated, Source
- [ ] Office is stored party name. UI does not invent a name from the code. A stored office name `0` renders as `0`
- [ ] Allocated display is kobo ÷ 100 plus currency. Missing facts render as `—`. No invented amounts
- [ ] Filters send only the named query params. URL is shareable. Office control writes `agency_id` from a stored party
- [ ] Default order is newest year, office A–Z, then code, then `id`
- [ ] After spec 0066, the default list returns only `status=active`, `document_role=authoritative`, `jurisdiction=federal` rows. A comparison or superseded row remains readable by id and provenance
- [ ] Code opens `/budget-lines/{id}` with **This budget line** and provenance
- [ ] Unknown id: detail and provenance return HTTP 404; UI shows **This budget line is not in the archive.**
- [ ] Provenance returns every edge for the line; a line with two edges shows both pages
- [ ] **Other lines for this office** filters budget lines by `agency_id`
- [ ] Payments control is absent when that office has no payments, and present with the honesty sentence when it does
- [ ] Budget Office source page shows **Explore the budget lines** and does not show **Explore data** when that source has budget lines
- [ ] Sources without budget lines (including a Budget Office source with zero lines) keep **Explore data**
- [ ] Empty archive, filtered empty, and failed-load copy match the accepted design note; no substitute rows; no Live pill over a failed load
- [ ] No link from a budget line to `/explore`, `/graph`, or `/map`
- [ ] Forbidden words absent: demo, sample, fixture, seed
- [ ] API list/detail/provenance tests pass on an isolated database

## 6. Risks & mitigations

Funding implication: honesty sentence and no contracts path. Invented office names: stored name only. Live archive wipe: tests use an isolated database; browser check reads the live archive and does not delete rows.

## 7. Open questions

None. Founder accepted the exploration path on 2026-12-13.
