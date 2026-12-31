# Spec 0076 — Legal/FOI pipeline + pre-publication review workflow

- **Epic / Issue**: E12.4 / #63 (part of #12)
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — the 7 Jul 2026 comment on #63 records the product calls this spec uses. Counsel engagement is later ops, not a missing workflow decision.

This spec PR adds only `specs/0076-legal-foi-and-prepublication-review.md`. It does not edit `specs/README.md`.

## 1. Problem

NaijaLedger already archives sources, stores `review_decisions`, and publishes some
surfaces after a human `approve_publish`. It still has no written contract for:

1. Lawful acquisition when a source is closed, paywalled, login-gated, or silent.
2. Pre-publication review of every public claim.
3. Who may approve a claim in MVP, and which legal entity is named.

Without that contract, agents can scrape around a closed host, a non-founder string can
`approve_publish`, site-evidence photos can go public on an agent checklist alone, and
Freedom of Information (FOI) work stays as ad-hoc notes.

Derives from `SYSTEM_DESIGN.md` P3, §4.2, §5.5, and the threat-model row “Defamation /
legal pressure”; `ROADMAP.md` E12.4; `.cursor/rules/security-and-privacy.mdc`;
`.cursor/rules/provenance-and-verification.mdc`. Spec 0022 shipped the queue and
explicitly left legal/FOI out of scope.

Human decision recorded on #63, 7 Jul 2026
([comment](https://github.com/Hepteract-Group/naijaledger/issues/63#issuecomment-4902685932)):

| Topic | Recorded call |
| --- | --- |
| Operating entity | Hepteract Group (UK) — prose for the 7 Jul call. Stored value is `Hepteract Group UK` (§3.1). |
| Published-findings liability | Artificial Synapse Media |
| Legal counsel | To be engaged (later ops) |
| FOI | In-house first; legal partner later |
| Pre-publication review | Founder-only for MVP; best-effort SLA |
| Review scope | All public claims |

This spec records those calls as the MVP contract. It is not legal advice. Counsel
review of letters, refusals, and published wording stays later ops.

`SYSTEM_DESIGN.md` §5.5 still says a legal partner owns the FOI pipeline. The 7 Jul
comment supersedes that for MVP: FOI is in-house first. Provenance rule P3 still
says nothing is surfaced publicly as fact without `approve_publish`. The
implementation PR that lands this spec updates §5.5 to in-house first, and updates
the P3 sentences in `SYSTEM_DESIGN.md` and
`.cursor/rules/provenance-and-verification.mdc` to the reading in §3.2. This spec
PR changes only the spec file.

## 2. Scope & non-scope

- **In scope**
  - Named entities and liability labels used in operator copy and FOI drafts.
  - Classification of every current public surface as a public claim, a labelled
    hypothesis, an attributed source record, or operator copy.
  - Founder-only `approve_publish` (and founder-only retraction) for MVP.
  - Publication checklist stored on the review row.
  - Queue behaviour: best-effort SLA, no timeout auto-approve.
  - Site-evidence public sightings enter the same founder gate.
  - Retraction of every MVP public-claim subject type so public list, detail, and
    slug reads omit the row.
  - In-house FOI / access-request case table, event log, draft letter, founder
    approval before any send, statutory clock fields, and ingest of received files
    through the existing archive path.
  - Closed-source stop: login, paywall, robots/ToS closure, and a needed leaf that
    is actually closed open or attach an FOI/access case and stop. A bot-challenge
    or 403 on an otherwise public URL stays on the existing lawful fetch path.
  - Operator CLI for the review queue and FOI cases (Make/CLI, same pattern as jobs).
  - Tests listed in §5.
- **Out of scope**
  - Engaging counsel, signing a retainer, or filing court papers.
  - Creating a Nigerian legal entity (`SYSTEM_DESIGN.md` §5.5 “consider” remains open).
  - Binding `reviewer` to a login session or DB role (#126).
  - Full internal admin portal (#102).
  - Partnership outreach and media MoUs (#64 / E12.5).
  - Per-row founder review of every Explore tender, award, payment, or budget line.
  - A public FOI tracker page.
  - Auto-sending email, WhatsApp, or portal forms.
  - Scraping, credential stuffing, TLS bypass, or paywall evasion.
  - Live Memgraph writes, `naijaledger_demo` loads, or enabling a new source.
  - Implementing this spec in the spec PR.

## 3. Design

### 3.1 Recorded entities

Operator docs, FOI drafts, and publication `meta` use these strings exactly:

| Field | Value |
| --- | --- |
| `operating_entity` | `Hepteract Group UK` |
| `published_findings_liability` | `Artificial Synapse Media` |
| `foi_owner_mvp` | `in_house` |
| `publication_reviewer_mvp` | founder-only |

Public Stories and other published claims keep citing sources. They do not need a
new liability banner in MVP unless a later founder copy decision adds one.

FOI and access-request drafts name Hepteract Group UK as the applicant. They do
not invent a company number, registered address, or Nigerian entity.

### 3.2 What counts as a public claim

The 7 Jul scope is **all public claims**. This spec classifies current surfaces so
the gate is testable.

**Public claim** — NaijaLedger’s own finding, conclusion, accusation, verification,
interpretation, or soft public assertion. Every public claim needs founder
`approve_publish` before it is shown as public.

| Surface | `subject_type` | Gate |
| --- | --- | --- |
| Stories (narrative, enhancer, scrolly) | `story` | Founder `approve_publish` (already required; tighten reviewer) |
| Reviewed state-spend contribution (spec 0062) | `state_spend_contribution` | Founder `approve_publish` |
| Community sighting photo | `site_evidence` | Agent checklist may recommend; founder `approve_publish` before `published_sighting` |
| Any public sentence that an FOI case was sent, refused, or granted | `foi_public_note` | Founder `approve_publish` |
| Any new public surface that interprets records | named on that surface’s spec | Founder `approve_publish` |

**Labelled hypothesis** — public, but copy must keep the hypothesis label. Not a
NaijaLedger finding. Founder review is required before a hypothesis is rewritten
as a story or other claim.

| Surface | Rule |
| --- | --- |
| Open `flags` on API, Explore, Graph, Map | Stay hypotheses (`specs/0017`, `specs/0023`). Public copy keeps “Hypothesis”. |

**Attributed source record** — a stored field copied from an archived document and
shown with source name, fetch time, and provenance. Displaying that copy is not a
NaijaLedger finding. Source approval and licence notes still apply
(`docs/licences/`). Changing, combining, or captioning those fields into a
conclusion makes a public claim.

| Surface | Rule |
| --- | --- |
| Tenders, awards, contracts, payments, budget lines, parties, sources, analytics totals drawn only from stored rows | Public after ingest + provenance. No per-row `review_decisions`. |
| Graph and Map attributed nodes (parties, tenders, awards, contracts) | Same attributed-record rule. No per-row `review_decisions`. |
| Partner export (`specs/0025`) | Same public DTOs. No extra findings. |

**Operator copy** — landing, methodology, and status pages. These pages stay public.
They are not NaijaLedger findings about a record. A new claim sentence on those
pages still needs founder `approve_publish`.

P3’s publication gate applies to NaijaLedger public claims. Labelled hypotheses
keep their labels. Attributed stored rows stay public after ingest, provenance, and
source rules. Do not put every Explore row on the founder queue. The implementation
PR updates the P3 sentences in `SYSTEM_DESIGN.md` and
`.cursor/rules/provenance-and-verification.mdc` to this reading.

A **new** surface that no spec has classified stays unpublished until a spec names
its class. Surfaces already classified in this spec, including landing, methodology,
status, Graph, Map, Explore, Stories, and the public API reads they use, stay up.

### 3.3 Founder-only review (MVP)

Reuse `review_decisions` (spec 0022). Tighten who may decide.

Settings:

```text
publication_founder_reviewers: list[str]
```

Default allowlist (exact match after strip):

- `human:founder`
- `human:founder-2026-12-12` (already used on published Stories)

MVP `approve_publish` succeeds only when `reviewer` is on that allowlist.
`agent:` and `system:` remain forbidden. Other `human:` strings (`human:alice`)
fail in MVP.

`reject` and `needs_more_evidence` also require a founder allowlist reviewer in
MVP. `system:verification` may still record `needs_more_evidence` on a failed
story verification (spec 0022). Agents still enqueue `pending` only.

Best-effort SLA:

- `list_pending_reviews` returns `created_at` and age in seconds.
- No job, timeout, or SLA miss may call `approve_publish`.
- A stale queue stays pending. Fail closed.

Until #126, this remains a service-layer allowlist, same class of guard as spec
0022. Document that a raw SQL insert can still forge a row. Application code and
tests enforce the allowlist.

Existing tests that `approve_publish` with `human:alice` or `human:bob` are
updated to a founder allowlist reviewer.

### 3.4 Publication checklist

`approve_publish` for a public claim requires `rationale` and
`meta.publication_checklist` with every item `true`:

| Key | Meaning |
| --- | --- |
| `claims_cite_evidence` | Every public sentence maps to a stored document or record |
| `provenance_complete` | Source, fetch, and hash (and page/region when the extractor has them) |
| `nonpartisan_framing` | No party targeting; civic wording |
| `no_unnecessary_pii` | No extra personal data |
| `licence_or_public_record_ok` | Source may be shown under its licence note or as an attributed public record |
| `not_a_hypothesis_as_verdict` | Flags and sightings keep their soft/hypothesis labels |

Missing checklist, missing key, or any `false` → `ReviewPermissionError`. The row
stays `pending`.

On successful `approve_publish`, `decide_review` persists
`meta.publication_checklist` and the rationale on that decided row. A later read
of the row returns the stored checklist. Validating the checklist only in memory
is not enough.

### 3.5 Site evidence

Spec 0054 let an agent checklist write `published_sighting`. Under this spec:

```text
upload → submitted
  → agent checklist → reject | hold_escalate | recommend_publish
  → recommend_publish enqueues review_decisions
       subject_type='site_evidence', subject_id=site_evidence.id
  → founder approve_publish → status=published_sighting
  → founder reject → status=rejected
  → founder needs_more_evidence → stays hold_escalate
```

`hold_escalate` stays off the public list until a founder decision.
`recommend_publish` is not public. Existing `published_sighting` rows already on
`main` stay public. The K=3 badge still counts only `published_sighting` rows.

Public copy stays “Community sightings”, never “verified complete”.

### 3.6 Retraction

Founder-only. `retract_published_claim(connection, subject_type, subject_id, reviewer, rationale)`:

- Allowed for every MVP public-claim subject type: `story`, `site_evidence`,
  `state_spend_contribution`, and `foi_public_note`.
- `reviewer` must be on `publication_founder_reviewers`. Other `human:` strings,
  `agent:`, and `system:` fail.
- Sets the public row so public reads omit it (`stories.retracted_at`;
  `site_evidence.status='retracted'`; `state_spend_contributions.status='retracted'`;
  `foi_public_notes.status='retracted'`). Public lists treat `retracted` as unpublished.
- A decided `review_decisions` row is not enough by itself. Retraction is a
  separate audited action with reviewer, rationale, and timestamp.
- Archive bytes and provenance stay. No hard delete of evidentiary rows.

After retraction, public list reads omit the row. Detail and slug reads return 404:
`GET /v1/stories/{id}`, `GET /v1/stories/by-slug/{slug}`, site-evidence list and photo,
the published contribution on the state analytics read, and the public FOI-note
read if one exists.

### 3.7 Closed sources and the FOI path

Lawful public fetch stays the first path.

**Stop and open FOI/access.** Login, paywall, robots/ToS closure, and a needed
leaf that is actually closed (no public URL, or the record is not available
without credentials) open or attach an FOI/access draft. The job does not retry
with credentials, a new TLS bypass, or a scrape-around of the control.

**Stay on the lawful fetch path.** A bot-challenge or HTTP 403 on an otherwise
public URL stays on the existing lawful fetch path (`specs/0004` Scrapling
impersonation; `specs/0070` keeps that path and does not widen TLS). That
response does not open an FOI case by itself. Live news ingest treats HTTP 403
as a failed fetch and opens no FOI case. The founder NOCOPO
`HTTP_INSECURE_TLS_HOSTS` allowlist stays. This spec adds no new TLS bypass.

```text
login / paywall / robots or ToS stop / needed leaf actually closed
  → do not fetch around the control
  → open or attach foi_cases row (status=draft)
  → agent or operator drafts the letter
  → founder approve_send
  → human sends outside the product (email or post) and records sent
  → track clock, response, files
  → received files enter archive as fetch_method=manual

bot-challenge or 403 on an otherwise public URL
  → existing lawful fetch path (specs 0004 / 0070)
  → do not open FOI by itself
  → news HTTP 403 → failed fetch; no FOI case
```

Public page with unclear reuse terms stays on the `docs/licences/` path. FOI is
for records we cannot lawfully download, not a substitute for a missing licence
note.

FOI Act 2011 clocks used for tracking (not as legal advice):

- s.4: 7 days after the institution receives the application, grant or written refusal.
- s.6: one extension of up to 7 days, with notice.
- s.7(4): silence past the limit is deemed refusal.
- s.20: court review window is 30 days after denial or deemed denial. MVP records
  the date. It does not file.

For state institutions, drafts may cite SC/614/2018 (Osakwe & Ors v. EDOSACA) as
recorded in `docs/learnings/2026-10-01-missing-state-procurement.md`. The founder
edits the draft before send.

Clock start:

- If `institution_received_at` is known, statutory due = that timestamp + 7 days.
- If unknown, store `clock_basis='sent_at_proxy'` and due = `sent_at` + 7 days.
  Operator UI/CLI labels the proxy. Do not invent a receipt date.

MVP never auto-marks a public claim from an FOI outcome.

### 3.8 FOI case lifecycle

```text
draft
  → awaiting_founder_send     (draft body present)
  → approved_to_send          (founder approve_send)
  → sent                      (human records send; product does not transmit)
  → acknowledged | extended | transferred
  → granted | partial | refused | deemed_refused
  → appealed                  (optional; founder records; counsel later)
  → referred_to_counsel       (later ops; no integration)
  → closed
```

Agents may create `draft` and edit the draft body while status is `draft` or
`awaiting_founder_send`. Agents may not `approve_send`, mark `sent`, or close a
case as granted.

After `approved_to_send`, `update_foi_draft` fails. The approved letter stays
frozen. To change the letter, the case must return to `draft`
(`return_foi_case_to_draft`), which clears `founder_reviewer` and
`founder_approved_send_at`. The founder must `approve_send` again before a human
may record send. Letter B cannot replace approved letter A while the case stays
`approved_to_send`.

`approve_foi_send` succeeds only when `reviewer` is on
`publication_founder_reviewers`. `record_foi_sent` succeeds only for a `human:`
actor, and only after `approved_to_send`. `agent:` and `system:` fail. The
product still does not transmit.

`referred_to_counsel` is a status only. Counsel engagement is later ops.

### 3.9 Received FOI files

When files arrive:

1. Operator supplies bytes (upload or local path). No URL fetch of a closed portal.
2. Write-once archive + `fetch_records` with `fetch_method=manual`.
3. `documents` row keyed by sha256.
4. Source stays `proposed` until a founder approves ingest for that source.
5. Extraction and load follow existing P1/P2 jobs. Public claims drawn from those
   files still pass §3.2.

### 3.10 Operator surface (MVP)

No public write routes. No public FOI list.

CLI (argparse, same style as `naijaledger-jobs`):

```text
naijaledger-review list-pending
naijaledger-review decide --id … --decision approve_publish|reject|needs_more_evidence --reviewer … --rationale …
naijaledger-review retract --subject-type … --subject-id … --reviewer … --rationale …

naijaledger-foi create|draft|return-draft|approve-send|record-sent|record-event|attach-document|list
```

Make targets wrap those CLIs. #102 may later add an admin UI over the same
functions.

### 3.11 Invariant

```text
Public claim → founder approve_publish → then public
Hypothesis → labelled public; never a verdict
Attributed source record → provenance + source rules; no per-row claim review
Closed source → FOI/access case; no scrape-around
FOI send → founder approve_send, then human send outside the product
SLA miss → stays pending
Agent / system / non-founder human → cannot approve_publish in MVP
```

## 4. Data contracts / schemas

### 4.1 Settings

```python
publication_founder_reviewers: tuple[str, ...]  # default ("human:founder", "human:founder-2026-12-12")
operating_entity: str  # "Hepteract Group UK"
published_findings_liability: str  # "Artificial Synapse Media"
foi_owner_mvp: str  # "in_house"
```

### 4.2 `review_decisions` (existing) — MVP tighten

No decision-enum change. `decide_review` adds:

- founder allowlist for `approve_publish`, `reject`, `needs_more_evidence`
  (except `system:verification` + `needs_more_evidence` on failed story verify)
- checklist + non-empty rationale on `approve_publish` for public-claim subject types:
  `story`, `site_evidence`, `state_spend_contribution`, `foi_public_note`
- on successful `approve_publish`, persist `meta.publication_checklist` and
  `rationale` on the decided row

`is_approved_for_publish` stays the latest-decided-row rule from spec 0022.
Retracted subjects return False even if an older `approve_publish` exists.

### 4.3 `stories.retracted_at`

```sql
ALTER TABLE stories
  ADD COLUMN retracted_at timestamptz NULL,
  ADD COLUMN retracted_by text NULL,
  ADD COLUMN retract_rationale text NULL;
-- public reads: retracted_at IS NULL
```

### 4.4 `site_evidence.status`

Add `retracted`. Public lists remain `status = 'published_sighting'` only.
Public photo reads require `published_sighting`. After founder retract, list and
photo reads omit the row.
Agent `recommend_publish` leaves status `submitted` or sets `hold_escalate` until
founder approval — implementation must not write `published_sighting` from the
agent path.

### 4.4.1 `state_spend_contributions.status`

Add `retracted`. Public `reviewed_contributions` stays `status = 'published'`
only. After founder retract, the contribution leaves that list. The quarantine
row and provenance stay.

### 4.4.2 `foi_public_notes`

```sql
foi_public_notes (
  id uuid pk default gen_random_uuid(),
  case_id uuid not null references foi_cases(id),
  body text not null,
  status text not null check (status in ('published', 'retracted')),
  retracted_at timestamptz null,
  retracted_by text null,
  retract_rationale text null,
  created_at timestamptz not null default now()
);
-- public reads: status = 'published'
```

A row is written only after founder `approve_publish` on
`subject_type='foi_public_note'`. MVP has no public FOI list. If a public note
read exists, retract makes list and detail omit the row or return 404.

### 4.5 `foi_cases`

```sql
foi_cases (
  id uuid pk default gen_random_uuid(),
  title text not null,
  case_kind text not null check (case_kind in ('foi', 'access_request')),
  jurisdiction text not null check (jurisdiction in ('federal', 'state', 'lga')),
  region text null,
  institution_name text not null,
  institution_contact text null,          -- operator-only; never public API
  legal_basis text not null,              -- 'foi_act_2011' | 'access_request' | 'partnership'
  related_source_id uuid null references sources(id),
  status text not null check (status in (
    'draft', 'awaiting_founder_send', 'approved_to_send', 'sent',
    'acknowledged', 'extended', 'transferred',
    'granted', 'partial', 'refused', 'deemed_refused',
    'appealed', 'referred_to_counsel', 'closed'
  )),
  draft_body text null,
  drafted_by text null,
  founder_reviewer text null,
  founder_approved_send_at timestamptz null,
  sent_at timestamptz null,
  sent_channel text null,                 -- 'email' | 'post' | 'portal' | 'other'
  institution_received_at timestamptz null,
  clock_basis text null check (clock_basis in ('institution_received_at', 'sent_at_proxy')),
  statutory_due_at timestamptz null,
  extension_due_at timestamptz null,
  closed_at timestamptz null,
  close_reason text null,
  meta jsonb null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
```

### 4.6 `foi_case_events`

Append-only.

```sql
foi_case_events (
  id uuid pk default gen_random_uuid(),
  case_id uuid not null references foi_cases(id),
  event_type text not null,
  actor text not null,
  note text null,
  document_id uuid null references documents(id),
  occurred_at timestamptz not null default now(),
  meta jsonb null
);
```

`event_type` includes: `created`, `draft_updated`, `returned_to_draft`, `approve_send`,
`sent`, `acknowledged`, `extended`, `transferred`, `response_received`, `file_archived`,
`deemed_refused`, `appealed`, `referred_to_counsel`, `closed`.

### 4.7 Functions

```python
def is_founder_reviewer(reviewer: str, allowlist: tuple[str, ...]) -> bool: ...

def decide_review(...) -> ReviewDecision:
    # existing signature; MVP adds allowlist + checklist

def retract_published_claim(
    connection, subject_type: str, subject_id: UUID, *, reviewer: str, rationale: str
) -> None: ...

def enqueue_site_evidence_for_review(connection, evidence_id: UUID) -> ReviewDecision: ...

def create_foi_case(connection, data: FoiCaseCreate) -> FoiCase: ...
def update_foi_draft(connection, case_id: UUID, *, draft_body: str, actor: str) -> FoiCase:
    # fails unless status is draft or awaiting_founder_send
    ...
def return_foi_case_to_draft(connection, case_id: UUID, *, actor: str) -> FoiCase:
    # from approved_to_send: status=draft; clear founder_reviewer and
    # founder_approved_send_at. founder approve_send is required again.
    ...
def approve_foi_send(connection, case_id: UUID, *, reviewer: str) -> FoiCase:
    # reviewer must be on publication_founder_reviewers
    ...
def record_foi_sent(connection, case_id: UUID, *, actor: str, sent_at, channel: str,
                    institution_received_at=None) -> FoiCase:
    # actor must start with human:; status must be approved_to_send
    ...
def record_foi_event(connection, case_id: UUID, event: FoiEventCreate) -> FoiCaseEvent: ...
def attach_foi_document(connection, case_id: UUID, document_id: UUID, *, actor: str) -> FoiCaseEvent: ...
def mark_foi_deemed_refused_if_due(connection, *, now) -> list[UUID]:
    # operator/job helper; sets deemed_refused; publishes nothing
```

Draft letter helper (pure):

```python
def render_foi_draft(
    *,
    institution_name: str,
    jurisdiction: str,
    records_requested: str,
    applicant: str = "Hepteract Group UK",
    cite_sc_614_2018: bool,
) -> str: ...
```

The helper fills a plain request: applicant, records sought, preferred electronic
copy, FOI Act 2011. It does not send.

### 4.8 Public API

No new public FOI routes. Stories public reads add `retracted_at IS NULL`.
Site-evidence public reads stay `published_sighting` only, which now also requires
founder approval going forward. Public contribution reads stay `published` only.
Retracted public claims are omitted from list reads; detail and slug reads return
404.

### 4.9 FOI draft minimum fields

- Applicant: Hepteract Group UK
- Institution name
- Records requested (plain language, machine-readable copy asked when relevant)
- Statement that the request is under the Freedom of Information Act 2011 when
  `case_kind='foi'`
- Optional SC/614/2018 sentence for state `foi` cases
- No accusation, no unpublished finding, no personal data beyond what the request needs

## 5. Acceptance criteria (testable)

- [ ] `approve_publish` succeeds for `reviewer='human:founder'` with checklist and rationale.
- [ ] `approve_publish` succeeds for `reviewer='human:founder-2026-12-12'` with checklist and rationale.
- [ ] `approve_publish` raises for `human:alice`, `agent:narrative`, and `system:worker`.
- [ ] `approve_publish` raises when `publication_checklist` is missing or any item is false; row stays `pending`.
- [ ] Successful `approve_publish` stores `meta.publication_checklist` and rationale on the decided row; a later read returns that checklist.
- [ ] SLA age is returned on pending list; a helper that “expires” old pending rows does not approve them.
- [ ] After founder story retract, public story list omits the row, `GET /v1/stories/{id}` and `GET /v1/stories/by-slug/{slug}` return 404, and archive/document rows remain.
- [ ] After founder site-evidence retract, public sighting list and photo omit the row; archive bytes remain.
- [ ] After founder retract of a published `state_spend_contribution`, the state analytics read omits that contribution; the quarantine row remains.
- [ ] After founder retract of a published `foi_public_note`, public reads omit the note; the FOI case and archive stay.
- [ ] `retract_published_claim` fails for `human:alice`, `agent:narrative`, and `system:worker`.
- [ ] Agent site-evidence `recommend_publish` enqueues `subject_type='site_evidence'` and leaves the row unpublished.
- [ ] Founder `approve_publish` on that review sets `published_sighting`; public list then includes it.
- [ ] Public flag payload/copy still labels the row a hypothesis.
- [ ] Public tender/award/payment GET still returns attributed stored rows without a per-row review.
- [ ] Landing, methodology, and status pages stay public after this gate is implemented.
- [ ] Creating an FOI case stores `draft`; `approve_foi_send` with a non-founder reviewer fails, and succeeds only for a `publication_founder_reviewers` reviewer.
- [ ] After `approve_foi_send`, `update_foi_draft` fails; `return_foi_case_to_draft` then founder `approve_send` is required before send can be recorded.
- [ ] `record_foi_sent` fails unless status is `approved_to_send`.
- [ ] `record_foi_sent` succeeds for a `human:` actor after `approved_to_send`; `agent:` and `system:` fail.
- [ ] No FOI function performs HTTP send or SMTP.
- [ ] `statutory_due_at` is received_at+7 days when receipt is known, else sent_at+7 days with `clock_basis='sent_at_proxy'`.
- [ ] `mark_foi_deemed_refused_if_due` sets `deemed_refused` and creates no public story or `foi_public_note`.
- [ ] Attaching a received file writes `fetch_records` + archive document; source is not auto-approved.
- [ ] Fetch/enhancer path that classifies a URL as login or paywall opens or returns an FOI/access draft and does not retry with credentials.
- [ ] A robots or ToS stop on a needed leaf opens or returns an FOI/access draft and does not scrape around the control.
- [ ] A needed leaf that is actually closed opens or returns an FOI/access draft and does not retry with credentials, a new TLS bypass, or scrape-around.
- [ ] A bot-challenge or HTTP 403 on an otherwise public URL stays on the existing lawful fetch path and does not open an FOI case by itself.
- [ ] News ingest HTTP 403 is a failed fetch and opens no FOI case.
- [ ] This spec adds no host to `HTTP_INSECURE_TLS_HOSTS`; the existing founder NOCOPO allowlist is unchanged.
- [ ] Public `/v1/` has no FOI case list or draft body.
- [ ] FOI draft renderer includes `Hepteract Group UK` and the requested records; it does not include unpublished findings.
- [ ] Settings defaults for `publication_founder_reviewers`, `operating_entity`, `published_findings_liability`, and `foi_owner_mvp` match §3.1 and §4.1.

Each item maps to at least one automated test in the implementation PR.
Docs-only checks for this spec PR: spec file exists, follows `specs/TEMPLATE.md`,
and cites #63 plus the 7 Jul 2026 comment.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Founder allowlist is spoofable until #126 | Same documented service-layer limit as spec 0022. #126 remains the auth bind. MVP still rejects non-allowlist strings. |
| Founder-only review becomes a publish bottleneck | Best-effort SLA; queue age visible; no auto-approve. Attributed source records stay on the ingest path so Explore does not wait on per-row review. |
| Site-evidence behaviour changes from spec 0054 | Spec 0054 remains the capture/moderation contract. This spec adds the founder publish gate required by the 7 Jul “all public claims” call. Existing published sightings stay up. |
| FOI drafts treated as legal advice | Spec says they are operator drafts. Counsel engagement is later ops. Founder edits before send. |
| Clock proxy misread as a legal finding | `clock_basis` stored and labelled. Deemed refusal is an internal case status, not a public claim. |
| Correspondence or contact data leaks | `institution_contact` and draft bodies stay off the public API. Logs omit contact. |
| Closed-source pressure to scrape | Login, paywall, robots/ToS, and an actually closed leaf open an FOI/access draft. No credential retry, scrape-around, or new TLS bypass. A public-page 403 stays on the existing lawful fetch path. |
| `SYSTEM_DESIGN.md` §5.5 still says legal partner owns FOI | Implementation PR updates §5.5 to in-house first. This spec PR does not edit architecture docs. |
| P3 wording still reads as if every public row needs `approve_publish` | Implementation PR updates the P3 sentences in `SYSTEM_DESIGN.md` and `.cursor/rules/provenance-and-verification.mdc` to the §3.2 reading. Attributed Explore rows stay off the founder queue. |
| Spec number collision | This file is `0076`. Do not use `0069`. If `main` or another open PR already holds `0076` at merge time, renumber then. |

## 7. Open questions

None blocking.

Later, not MVP:

- Counsel engagement and who signs FOI appeals (ops).
- Whether to form a Nigerian legal entity (`SYSTEM_DESIGN.md` §5.5).
- Session-bound reviewer identity (#126).
- Admin portal screens (#102).
- A public FOI activity page (would itself be a public claim).
- Expanding founder review to additional human reviewers after MVP.
