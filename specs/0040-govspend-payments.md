# Spec 0040 — BudgIT GovSpend payments ingest

- **Epic / Issue**: E5 / #179 (source choice on #172, 2026-10-01). Load tracker: #286.
- **Status**: Draft (awaiting remaining founder decisions, §8)
- **Author**: agent
- **Needs human decision?**: yes — see §8. Label the PR `needs-human` until those answers exist.

This file is the refresh of spec 0040. The October draft lives only on open PR [#188 spec: GovSpend payments ingest (#179)](https://github.com/Hepteract-Group/naijaledger/pull/188). That PR is labelled `needs-human`. This refresh is written from `origin/main`. It does not rewrite the #188 branch. It does not open a second numbered GovSpend spec.

## 1. Problem

Open Treasury is retired and unreachable (expired TLS, request timeout). Federal `payments` cannot feed `budget_payment_mismatch` from the official file. The 2026-10-01 spike (`docs/learnings/2026-10-01-federal-payments-sources.md`) found one public leaf: BudgIT GovSpend. GovSpend is a civic secondary archive of Federal Open Treasury reporting. It is not Open Treasury, and it is not Nigeria Open Contracting Portal (NOCOPO) / Open Contracting Partnership (OCP) publication 64.

Later facts this refresh records:

| Fact | Record |
| --- | --- |
| Founder chose GovSpend as the interim federal payments source | #172, 2026-10-01 |
| Founder accredited use: credit BudgIT; no other restrictions stated | #179 comment and #286, 2026-12-11 |
| Partnership email is not required before load; send only if the founder asks | #179 (closed) and #286 |
| Loader already on `main` | `engine/src/naijaledger/finance/govspend_load.py`, CLI `naijaledger-govspend-load`, `make govspend-load` |
| Uncapped local load recorded | #286 comments, 2026-12-11 / 2026-12-12 Europe/London. Pages 1–4680 contiguous. 467,830 `govspend:*` payments. This spec pass does not re-run that load. |
| Signed licence record | **Absent.** `docs/licences/govspend.md` is not on `main`. Accreditation is not a signed licence record. |

Probe of `GET https://app.govspend.ng/api/payments/?page=1` on 2026-10-01 returned HTTP 200, JSON, about 100 rows, `last: 4680`. A 2026-12-11 re-probe found the same public list API. The download UI at `https://www.govspend.ng/download/` offers CSV/XLS/XLSX/ODS/JSON. `POST /api/payments/download/` still returned 500. The working path remains the paginated GET.

## 2. Scope & non-scope

- **In scope**
  - Keep one approved source: BudgIT GovSpend federal payments, `ingest_role=leaf`, `category=payments`, `fetch_method=api`, `format=json`.
  - Paginate the public JSON list, archive each page before parse, map rows into `payments` with provenance.
  - Credit BudgIT GovSpend on every loaded row.
  - Fail closed until a signed `docs/licences/govspend.md` exists (§4.4). No file, no new load.
  - Fixture tests. No live network in unit tests.
  - CLI default is uncapped. `--max-pages` / `MAX_PAGES` is an optional smoke cap only.
- **Out of scope**
  - Signing, drafting, or committing `docs/licences/govspend.md` in this spec PR.
  - Implementing the licence gate or changing the loader in this spec PR. Implementation stays on #179 / #286 after this spec is on `main` and the remaining §8 answers exist.
  - Sending email to BudgIT.
  - Calling `/api/payments/download/` or other download endpoints.
  - Linking a payment to a `contracts` row.
  - Fuzzy match of payer names onto Budget Office agency names.
  - Federation Account Allocation Committee (FAAC) monthly PDFs.
  - A Freedom of Information request to the Office of the Accountant-General of the Federation.
  - Re-opening Open Treasury.
  - NOCOPO / OCP publication 64 procurement load.
  - Deleting or rewriting rows already stored from the 2026-12-12 local load.

## 3. Design

Lawful fetch path: public list API only.

```text
require signed docs/licences/govspend.md
  → if missing or unparseable: fail no_licence_record, do not fetch
GET https://app.govspend.ng/api/payments/?page=N
  → archive page bytes + fetch_record before parse
  → parse JSON page (skip invalid rows)
  → upsert parties + payments on source_ref=govspend:{payment_no}
  → provenance_edge to the archived page
  → continue until last page, empty page, optional smoke cap, or stop condition
```

`make fetch-sources` walks `http`, `scrapling`, and `playwright` only. Seed this source with `fetch_method=api` and `expected_cadence=None` so `enqueue_due_fetch_jobs` does not queue a `fetch_source` job the worker would reject (`unsupported fetch_method: api`). Loading is the dedicated command, same pattern as the Ekiti portal load (`specs/0032-ekiti-html-portal-load.md`).

The collection URL is a constant in code, not a caller-supplied URL. Follow only `https://app.govspend.ng/api/payments…` next links. Reject foreign hosts, credentials, odd ports, and path escape (`..`, encoded dots).

**Politeness.** The 2026-10-01 probe saw `Cache-Control: max-age=900` and no rate-limit headers. The request-spacing interval is undecided (§8.2 item 5). Do not silently drop the ticket rule. Stop immediately on HTTP 401 or 403. On 429 or 5xx, retry with backoff; if retries fail, record the failed page. Do not call download paths.

**Current loader on `main` (facts, not new work):**

| Item | On `main` today |
| --- | --- |
| Entry | `run_govspend_load` / `naijaledger-govspend-load` / `make govspend-load` |
| Default cap | Uncapped (`--max-pages` omitted). Smoke cap optional. |
| Resume | Default resume after the contiguous archived prefix (`documents.meta.page`, `export_source=download_page_api`) |
| Refresh | `--refresh` re-walks from page 1 and upserts on `source_ref` |
| Pacing | Shared `loader_pacing` (`LOADER_REQUEST_DELAY_S` default 0.25, concurrency default 6) |
| Timeout | HTTP client timeout 60s |
| Source seed | Loader creates and approves the source if missing (`approved_by=human:founder-accreditation-2026-12-11`). Not in `catalog.py`. |
| Licence check | **None.** The loader does not read `docs/licences/govspend.md`. |
| Amount parse | `response.json()` then `amount_to_kobo` (`Decimal(str(amount))`) |
| Reload | Existing `source_ref` is overwritten in place. No `content_hash` / `pending_change`. |
| Attribution string | `Payment data: BudgIT GovSpend (govspend.ng), derived from Federal Open Treasury reporting.` |
| Next-URL guard | `normalize_govspend_next_url` |
| Startup | `demo_load_registry` registers `govspend-payments` |

A later implementation PR must close the gaps between that loader and this contract. This spec PR does not change the loader.

**Uncapped load already recorded.** #286 recorded an uncapped local load on 2026-12-12 Europe/London: 4680 archived pages, 467,830 `govspend:*` payments, 54,389 GovSpend parties, 561,530 payment provenance edges. Treat that as a historical operator run. It does not create `docs/licences/govspend.md`. It does not authorise a further load while the signed record is missing. This spec pass does not touch that local database.

## 4. Data contracts / schemas

### 4.1 Source seed

| Field | Value |
| --- | --- |
| name | BudgIT GovSpend federal payments |
| jurisdiction | `federal` |
| category | `payments` |
| url | `https://app.govspend.ng/api/payments/` |
| fetch_method | `api` |
| format | `json` |
| ingest_role | `leaf` |
| expected_cadence | `None` (CLI load, not scheduled) |
| approved_by | `human:founder-accreditation-2026-12-11` |

The loader on `main` creates this row on first successful source ensure. A later catalog seed, if added, must set the same `approved_by` and must leave July sources at `human:decision-brief-2026-07-07`.

### 4.2 Page envelope

```json
{
  "current": 1,
  "last": 4680,
  "next": "https://app.govspend.ng/api/payments/?page=2",
  "previous": null,
  "results": [
    {
      "date": "2026-06-19",
      "payment_no": "1001450327-1",
      "payer_code": "0145001001",
      "organization_name": "PUBLIC COMPLAINTS COMMISSION",
      "beneficiary_name": "MANASIK TRAVEL AGENCY LTD",
      "amount": 22996722.0,
      "description": "…"
    }
  ]
}
```

`amount` is a JSON number in naira, not kobo. Parse money so the naira token is not rounded through a binary float before kobo conversion. Store integer kobo, `currency=NGN`, half-up. `22996722.0` naira is `2299672200` kobo. `1.005` naira is `101` kobo when the token is read as `Decimal`.

### 4.3 Row mapping

| GovSpend field | Canonical |
| --- | --- |
| `payment_no` | `payments.source_ref = "govspend:" + payment_no` |
| `date` | `payments.paid_at` as UTC midnight (`YYYY-MM-DD`) |
| `amount` | `payments.amount` in integer kobo |
| `description` | `payments.purpose` |
| `organization_name` | `parties` row, `party_type=agency`. `payments.agency_id` |
| `payer_code` | `payments.meta.payer_code`. Do not overwrite an existing agency's `parties.identifiers` with a later code. |
| `beneficiary_name` | `parties` row when the name is non-blank. `payments.beneficiary_id`. Blank name → `beneficiary_id` null. Party type for beneficiaries is an open founder question (§8.2 item 4). |
| — | `payments.contract_id` stays null |
| — | `payments.meta.attribution` = the accreditation credit line in §3 |
| — | `payments.meta.source_kind` = `govspend` |
| — | page identity on the payment meta and on the archived document (`meta.page`) |

Skip a row (count it, do not fail the page) when `payment_no` is blank, `organization_name` is blank, `amount` is not a number, or `date` is not a usable `YYYY-MM-DD`.

Payments use `source_ref`. They do not go through `load_normalized_release`. Issue #208 (Open Contracting Data Standard identity backfill) does not apply to payments.

Provenance: archive the page bytes first. `method=json`, `derivation=extracted`, `confidence=1`, `subject_type=payment`, `region={"payment_no": "<payment_no>"}`. Reloading a page writes a new extraction and new provenance edges. Provenance stays append-only.

Reload behaviour when a stored payment's fields change is **not decided** (§8.2). Until the founder answers, a later implementation must not silently treat in-place overwrite as approved. The loader on `main` currently overwrites. That is a gap, not a decision.

### 4.4 Licence gate (fail closed)

Before any new GovSpend fetch or load, a human must have signed `docs/licences/govspend.md`.

Required fields, in the same markdown shape `parse_licence_record` (`finance/ocp_registry.py`) already reads:

```markdown
- **Publication URL**: https://app.govspend.ng/api/payments/
- **Licence phrase as read**: <phrase as read, or "none published">
- **Date read**: YYYY-MM-DD
- **Signed by**: human:founder-YYYY-MM-DD
```

The load path used by `run_govspend_load`, `naijaledger-govspend-load`, and startup `govspend-payments` must refuse to run when the file is missing, unreadable, missing any required field, or unparseable. Error code: `no_licence_record`. No network request. No archive write. No `payments` write.

`Signed by` must match `^human:(founder|legal)-\d{4}-\d{2}-\d{2}$`. `agent:*` is not a signature.

This spec does not create the file. This spec does not sign it. Founder accreditation on 2026-12-11 is recorded as a use decision. It is not a substitute for the signed record. Until that record exists on `main`, treat GovSpend as not cleared for a new load.

The loader does not auto-detect a Public Domain Dedication or Open Database License. It only checks that a human documented the reuse decision.

### 4.5 Functions (loader on `main`)

```text
normalize_govspend_next_url(raw_next, *, current_url) -> str | None
run_govspend_load(engine, *, minio_client, bucket, max_pages=None, ...) -> GovSpendLoadSummary
naijaledger-govspend-load [--max-pages N] [--refresh] [--no-resume]
```

`GovSpendLoadSummary` reports pages fetched, inserted, updated, skipped, resume point, last page, mode, and failed pages. A later gate adds the licence check on the shared load path used by `run_govspend_load`, `naijaledger-govspend-load`, and startup `govspend-payments`, before that path opens HTTP.

## 5. Acceptance criteria (testable)

These criteria are the contract for the later implementation PR. This spec PR does not implement them.

- [ ] If `docs/licences/govspend.md` is missing, the load path fails with `no_licence_record` before any GovSpend HTTP request, archive write, or `payments` write.
- [ ] If the licence file is unreadable, missing any required field other than `Signed by` (`Publication URL`, `Licence phrase as read`, or `Date read`), or unparseable, the load path fails with `no_licence_record` before any GovSpend HTTP request, archive write, or `payments` write.
- [ ] If the licence file is present but `Signed by` is missing, unsigned, or not `human:(founder|legal)-YYYY-MM-DD`, the load path fails closed the same way.
- [ ] The licence check sits on the path used by `run_govspend_load`, `naijaledger-govspend-load`, and startup `govspend-payments`. The gate stays fail-closed until a founder-signed `docs/licences/govspend.md` is on `main`. Agents must not sign.
- [ ] Fixture page bytes are parsed so each `amount` token is a `Decimal` (or an equivalent token-preserving parse) before kobo conversion. The current `response.json()` then `amount_to_kobo` path on `main` does not meet §4.2.
- [ ] Fixture page with valid rows loads `payments` with `source_ref=govspend:{payment_no}`, agency parties, and one provenance edge per payment. Amount `22996722.0` naira becomes `2299672200` kobo. `1.005` naira becomes `101` kobo.
- [ ] A successful fixture page writes archive bytes and a `fetch_record` before extraction. Each payment provenance edge points at that archived document.
- [ ] Each loaded row carries the §3 attribution string and `meta.payer_code`. Provenance has `confidence=1` and `region={"payment_no": "<payment_no>"}`.
- [ ] Reload of the same fixture does not insert a second payment for the same `source_ref`. A new extraction and new provenance edges are written. Provenance stays append-only on reload.
- [ ] A page whose JSON object has no `results` list fails that page with a clear error and writes no payments from it.
- [ ] A blank `payment_no`, blank `organization_name`, non-numeric `amount`, or invalid `date` is skipped and counted.
- [ ] Blank `beneficiary_name` leaves `beneficiary_id` null.
- [ ] CLI default `--max-pages` is unset (uncapped). `--max-pages N` remains an optional smoke cap. Unit tests do not call the network.
- [ ] Loader does not request any `/download` path.
- [ ] Next links off `https://app.govspend.ng/api/payments` are rejected.
- [ ] Stop on HTTP 401 or 403.
- [ ] The GovSpend source is never enqueued by `enqueue_due_fetch_jobs`.
- [ ] Change-on-reload behaviour matches the founder answer in §8.2 item 2 once that answer exists. Until then, no implementation PR may treat overwrite as decided.

## 6. Risks & mitigations

- **Secondary source.** GovSpend is mined from Open Treasury. Mitigation: attribution on every row; say it is secondary; keep Open Treasury retired until its TLS is fixed.
- **Missing signed licence.** Accreditation and a prior local load are not a signed record. Mitigation: fail closed on `no_licence_record`. Do not sign the file in an agent PR.
- **Loader already ran without the licence file.** Mitigation: record the #286 counts as history. Do not treat them as clearance for a new load.
- **Name mismatch.** Payer strings may not equal Budget Office agency names. Mitigation: no fuzzy match in this spec unless the founder later asks for it (§8.2 item 4).
- **Float money.** JSON numbers can arrive as binary floats. Mitigation: Decimal parse, then half-up to kobo.
- **Beneficiary typing.** A person paid directly may be stored as `company` if that shortcut is accepted. Mitigation: leave the type rule as an open founder question.
- **No published data licence page.** 2026-12-11 probe: no `/terms`, `/privacy`, or `/license` on govspend.ng. Mitigation: signed human record; stop on 401/403.
- **Change detection.** In-place overwrite loses the previous stored amount. Keeping the old row blocks a real correction until review. Mitigation: founder decides (§8.2 item 2). Do not guess.
- **Layout drift.** A missing `results` list must fail the page with a clear error rather than writing zero rows silently.
- **Pacing vs the 1 second ticket rule.** `main` uses shared loader pacing (default 0.25s between request starts, with concurrency). #179 still says at least 1 second between pages. Mitigation: leave the interval as an open question (§8.2 item 5). Do not silently drop the ticket rule.

## 7. Open questions

See §8. Closed items are listed there so they are not reopened.

## 8. Founder decisions

### 8.1 Already recorded (do not reopen)

1. **Source choice.** BudgIT GovSpend is the interim federal payments source (#172, 2026-10-01).
2. **Accreditation.** Founder greenlit use with accreditation on 2026-12-11: credit BudgIT; no other restrictions stated (#179, #286).
3. **Partnership email.** Do not send unless the founder asks for an email trail (#179 closed; #286).
4. **Fetch path.** Use paginated `GET https://app.govspend.ng/api/payments/?page=N`. Do not depend on the broken download POST.

### 8.2 Still open (needs-human)

1. **Signed licence record.** Create and sign `docs/licences/govspend.md` with the §4.4 fields. Until that file exists on `main`, new loads fail closed. This spec does not sign it. Accreditation does not replace it.
   - Decision needed: sign the record (or refuse GovSpend reuse). Agents must not sign.

2. **Change detection on reload.** When a later page changes a stored payment's amount or other mapped fields, should the loader overwrite the stored row, or keep it and flag the change for human review?
   - October draft default was fail-safe (do not overwrite; store `meta.pending_change`).
   - Loader on `main` overwrites in place.
   - Founder has not confirmed either rule.

3. **Further uncapped loads after the signed record exists.** An uncapped local load is already recorded on #286. After `docs/licences/govspend.md` is signed, may operators and startup run the same uncapped loader again, or does a further full walk need a new explicit go-ahead?
   - The October draft treated full backfill as a separate sign-off after a 2-page sample. That sample-cap plan is stale. The remaining question is whether any new full load still needs a fresh founder go-ahead.

4. **v1 party and payer shortcuts.**
   - Type every non-blank beneficiary as `party_type=company`, including a person paid directly?
   - Leave payer-name matching onto Budget Office agencies for a later story?
   - Loader on `main` already types every beneficiary as `company` and does no payer-name match. Founder has not confirmed those shortcuts on the spec.

5. **Request spacing.** #179 requires at least 1 second between pages. `main` uses shared loader pacing (default 0.25s between request starts, concurrency 6). Which interval is the contract?

6. **Who may authorise a further full load**, if §8.2 item 3 still requires a go-ahead: founder only, or a technical lead after reviewing stored rows?

Label this PR `needs-human` until the open items above are confirmed. Do not merge on agent authority while they remain open.
