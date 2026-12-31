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
| Operating entity | Hepteract Group (UK) |
| Published-findings liability | Artificial Synapse Media |
| Legal counsel | To be engaged (later ops) |
| FOI | In-house first; legal partner later |
| Pre-publication review | Founder-only for MVP; best-effort SLA |
| Review scope | All public claims |

This spec records those calls as the MVP contract. It is not legal advice. Counsel
review of letters, refusals, and published wording stays later ops.

`SYSTEM_DESIGN.md` §5.5 still says a legal partner owns the FOI pipeline. The 7 Jul
comment supersedes that for MVP: FOI is in-house first. The implementation PR that
lands this spec also updates §5.5 to match. This spec PR changes only the spec file.

## 2. Scope & non-scope

- **In scope**
  - Named entities and liability labels used in operator copy and FOI drafts.
  - Classification of every current public surface as a public claim, a labelled
    hypothesis, or an attributed source record.
  - Founder-only `approve_publish` (and founder-only retraction) for MVP.
  - Publication checklist stored on the review row.
  - Queue behaviour: best-effort SLA, no timeout auto-approve.
  - Site-evidence public sightings enter the same founder gate.
  - Retraction of a published story so it leaves the public Stories API.
  - In-house FOI / access-request case table, event log, draft letter, founder
    approval before any send, statutory clock fields, and ingest of received files
    through the existing archive path.
  - Closed-source stop: fetch jobs that hit login, paywall, 401/403 on a needed
    leaf, or robots/ToS closure open or attach an FOI/access case and stop.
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
| Partner export (`specs/0025`) | Same public DTOs. No extra findings. |

A surface that cannot be classified stays unpublished until a spec names its class.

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

- Allowed for `story` and `site_evidence` in MVP.
- Sets the public row so public reads omit it (`stories.retracted_at`;
  `site_evidence.status='retracted'`). Public lists treat `retracted` as unpublished.
- A decided `review_decisions` row is not enough by itself. Retraction is a
  separate audited action with reviewer, rationale, and timestamp.
- Archive bytes and provenance stay. No hard delete of evidentiary rows.

`GET /v1/stories/{id}` and slug reads return 404 after retraction.

### 3.7 Closed sources and the FOI path

Lawful public fetch stays the first path. When a needed record is not lawfully
fetchable:

```text
closed / paywalled / login / robots or ToS stop / no public leaf
  → do not fetch around the control
  → open or attach foi_cases row (status=draft)
  → agent or operator drafts the letter
  → founder approve_send
  → human sends outside the product (email or post) and records sent
  → track clock, response, files
  → received files enter archive as fetch_method=manual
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

Agents may create `draft` and edit the draft body. Agents may not
`approve_send`, mark `sent`, or close a case as granted.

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

naijaledger-foi create|draft|approve-send|record-sent|record-event|attach-document|list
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
```

### 4.2 `review_decisions` (existing) — MVP tighten

No decision-enum change. `decide_review` adds:

- founder allowlist for `approve_publish`, `reject`, `needs_more_evidence`
  (except `system:verification` + `needs_more_evidence` on failed story verify)
- checklist + non-empty rationale on `approve_publish` for public-claim subject types:
  `story`, `site_evidence`, `state_spend_contribution`, `foi_public_note`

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
Agent `recommend_publish` leaves status `submitted` or sets `hold_escalate` until
founder approval — implementation must not write `published_sighting` from the
agent path.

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

`event_type` includes: `created`, `draft_updated`, `approve_send`, `sent`,
`acknowledged`, `extended`, `transferred`, `response_received`, `file_archived`,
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
def update_foi_draft(connection, case_id: UUID, *, draft_body: str, actor: str) -> FoiCase: ...
def approve_foi_send(connection, case_id: UUID, *, reviewer: str) -> FoiCase: ...
def record_foi_sent(connection, case_id: UUID, *, actor: str, sent_at, channel: str,
                    institution_received_at=None) -> FoiCase: ...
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
founder approval going forward.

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
- [ ] `approve_publish` raises for `human:alice`, `agent:narrative`, and `system:worker`.
- [ ] `approve_publish` raises when `publication_checklist` is missing or any item is false; row stays `pending`.
- [ ] SLA age is returned on pending list; a helper that “expires” old pending rows does not approve them.
- [ ] Story public GET omits a row after founder retract; archive/document rows remain.
- [ ] Agent site-evidence `recommend_publish` enqueues `subject_type='site_evidence'` and leaves the row unpublished.
- [ ] Founder `approve_publish` on that review sets `published_sighting`; public list then includes it.
- [ ] Public flag payload/copy still labels the row a hypothesis.
- [ ] Public tender/award/payment GET still returns attributed stored rows without a per-row review.
- [ ] Creating an FOI case stores `draft`; `approve_foi_send` with a non-founder reviewer fails.
- [ ] `record_foi_sent` fails unless status is `approved_to_send`.
- [ ] No FOI function performs HTTP send or SMTP.
- [ ] `statutory_due_at` is received_at+7 days when receipt is known, else sent_at+7 days with `clock_basis='sent_at_proxy'`.
- [ ] `mark_foi_deemed_refused_if_due` sets `deemed_refused` and creates no public story or `foi_public_note`.
- [ ] Attaching a received file writes `fetch_records` + archive document; source is not auto-approved.
- [ ] Fetch/enhancer path that classifies a URL as login/paywall/closed opens or returns an FOI/access draft and does not retry with credentials.
- [ ] Public `/v1/` has no FOI case list or draft body.
- [ ] FOI draft renderer includes `Hepteract Group UK` and the requested records; it does not include unpublished findings.
- [ ] Settings default names match §3.1.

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
| Closed-source pressure to scrape | Fetch stop + FOI case is the only path. No credential or TLS bypass in this spec. |
| `SYSTEM_DESIGN.md` §5.5 still says legal partner owns FOI | Implementation PR updates §5.5 to in-house first. This spec PR does not edit architecture docs. |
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
