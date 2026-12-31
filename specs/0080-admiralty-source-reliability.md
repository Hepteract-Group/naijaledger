# Spec 0080 — Admiralty Code two-axis source reliability

- **Epic / Issue**: E2 / #93 (Part of #2)
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — #93 asks for an auditable A–F × 1–6 model. This spec
  records the storage, rubric, and fail-closed defaults. It does not publish grades and
  does not assign letter grades to live publishers.
- **Successor to**: the `reliability_score` 0–1 placeholder in
  `specs/0001-source-registry-schema.md` and `docs/architecture/data-model.md` `sources`.

## 1. Problem

`sources.reliability_score` is a numeric 0–1 field. New rows default to `0`. There is no
rationale, no actor, and no history. Downstream work cannot tell an unassessed source
from a source judged unreliable.

Claim-confidence scoring (#90) and the human review queue (#45 / spec 0022) need a
principled trust signal. Extraction `derivation` / `confidence` (spec 0009) measure how
a value was parsed. They do not measure how dependable the origin is, or how well a
given datum is corroborated.

#93 asks for the Admiralty Code two-axis model:

- **Source reliability A–F**: how dependable the origin is.
- **Datum credibility 1–6**: how well-corroborated a given claim or record is.

Every score must be auditable. A letter or number with no rationale is not allowed.

This derives from `SYSTEM_DESIGN.md` §4.1 (Source Registry), P2 (provenance), P3
(human gate), and P7 (nonpartisan credibility). Related, not owned here: #89
(corroboration framework) and #90 (claim confidence). This spec is the Admiralty
contract those tickets consume.

## 2. Scope & non-scope

- **In scope**
  - Canonical Admiralty grades on `sources` (reliability) and on data subjects
    (credibility).
  - Append-only assessment tables. Current grade always points at one assessment row.
  - Required rationale, actor, rubric version, and evidence summary on every assessment.
  - Fetch-time snapshot of the source reliability that applied when bytes were captured.
  - Compatibility rule for `reliability_score`: derived from the letter, not written
    by callers.
  - Internal read helpers that #90 and the review queue consume.
  - Review-queue ordering by the two axes, without changing P3.
  - Migration backfill: existing rows become **F** and **6** with a recorded system
    rationale. No invented A/B grades for real publishers.
  - Implementation PR updates `data-model.md`, `SYSTEM_DESIGN.md` §4.1, and spec 0001
    so they name the Admiralty fields. This spec PR does not change those files.
- **Out of scope**
  - Composite claim-confidence formula and publish/flag/abstain thresholds (#90).
  - N-way corroboration engine (#89). This spec stores credibility and accepts later
    writes from #89; it does not implement the matcher.
  - Auto-grading catalog sources as A because they are official portals.
  - Public API or public UI display of grades, rationales, or `reliability_score`.
    Spec 0023 already omits `reliability_score` from `PublicSource`.
  - Admin portal screens (#102).
  - Memgraph projection of grades (spec 0016). Postgres stays canonical (P6).
  - Changing `health_status`. Health is reachability. Reliability is origin
    dependability. A healthy portal can still be D.
  - Changing extraction `derivation` / `confidence`.
  - Seeding or enabling sources. Assigning a live publisher a grade other than F is
    a later operator action with a recorded rationale, not this spec.
  - Writing the live Memgraph graph, or loading `naijaledger_demo`.

## 3. Design

The two axes stay independent. A reliable source can emit a weakly corroborated datum.
A weakly rated source can emit a datum that later independent evidence confirms.

```text
sources.reliability A–F     = origin dependability (current + history)
subject credibility 1–6     = corroboration of one datum (current + history)
fetch_records snapshot      = reliability that applied at capture time
#90 / review queue          = read the letters, numbers, and rationales
review_decisions            = still the only publish gate (P3)
```

### 3.1 Scale (normative meanings)

Use these meanings in assessments and tests. Do not invent extra letters or numbers.

**Source reliability** (origin, not one document):

| Grade | Meaning |
| --- | --- |
| A | Completely reliable |
| B | Usually reliable |
| C | Fairly reliable |
| D | Not usually reliable |
| E | Unreliable |
| F | Reliability cannot be judged |

**Datum credibility** (one subject, not the source as a whole):

| Grade | Meaning |
| --- | --- |
| 1 | Confirmed by other independent sources |
| 2 | Probably true |
| 3 | Possibly true |
| 4 | Doubtful |
| 5 | Improbable |
| 6 | Truth cannot be judged |

Independence for grade **1**: at least two distinct `source_id` values and two distinct
document `sha256` values. The same bytes mirrored at a second URL are not independent.
Two pages from the same source row are not independent.

### 3.2 Defaults (fail closed)

| Event | Grade | Actor | Rationale (stored, not implied) |
| --- | --- | --- | --- |
| New `sources` row | F | `system:source-create` | `New source; reliability has not been judged.` |
| Migration backfill of existing sources | F | `system:admiralty-backfill` | `Admiralty adoption; previous reliability_score was {value}.` The number is recorded. It is not mapped onto A–E. |
| New credibility subject | 6 | `system:credibility-default` | `No corroboration assessment yet.` |
| Migration backfill of existing subjects listed in §4 | 6 | `system:admiralty-backfill` | `No corroboration assessment at Admiralty adoption.` |

Grade **F** is not grade **E**. Unjudged is not unreliable. `reliability_score = 0` after
this change means F (unjudged or mapped F), not a silent “bad source” verdict.

No code path may set A–E or 1–5 because a portal is official, a category is `budget`,
or extraction `confidence` is `1.0`.

### 3.3 Assessment write path

All grade changes go through `record_source_reliability` or `record_datum_credibility`.
Direct `UPDATE` of the denormalized grade columns is rejected in tests.

Each write:

1. Validates the grade against the scale.
2. Requires a non-empty `assessed_by`.
3. Requires `rationale` of at least 16 characters after strip.
4. Requires `evidence.summary` of at least 16 characters after strip.
5. Requires `rubric_version` (v1 is `admiralty-v1`).
6. Inserts an append-only assessment row. Previous rows stay.
7. Updates the subject’s current grade and `*_assessment_id` to the new row.
8. For sources, sets `reliability_score` from the published mapping in §4.4.

Human assessments (`assessed_by` not starting with `agent:` or `system:`) become
current. An `agent:` write may become current only when the current assessment is
also `agent:` or `system:`, or when there is no current assessment.

When a human grade is current:

- default `record_*` raises `TrustAssessmentLockedError` for an `agent:` actor
- `as_proposal=True` still inserts the agent row with `is_current = false`

`system:` may write only F or 6, and only for create/backfill defaults. Default
rows store `evidence.summary` equal to the same rationale text.

Rationale and `evidence.summary` on default rows meet the 16-character minimum.

### 3.4 Reliability is not health, and not extraction confidence

- `health_status` stays the fetch/monitor signal (spec 0001).
- Spec 0009 `derivation` / `confidence` stay parser signals.
- Admiralty reliability answers “how dependable is this origin?”
- Admiralty credibility answers “how well is this datum corroborated?”

#90 may combine these later. #93 does not collapse them into one number as the stored
truth.

### 3.5 Fetch snapshot

`create_fetch_record` copies the source’s current reliability onto the new
`fetch_records` row:

- `source_reliability_grade`
- `source_reliability_assessment_id`

Later source regrades do not rewrite old fetch rows. Historical claims keep the
reliability that applied when the bytes were captured. Credibility is not snapshotted
on the fetch: corroboration happens after capture.

If a source has no current assessment, fetch insert fails. Defaults in §3.2 make that
state unreachable after migration.

### 3.6 Review queue

Keep `list_pending_reviews` behaviour for callers that need the old FIFO list.

Add `list_pending_reviews_for_triage`:

- Same pending rows.
- Each item includes `ReviewTrust` from §4.7.
- Sort: weakest cited source reliability first (`F` before `E` … `A`), then weakest
  datum credibility (`6` before `5` … `1`), then `created_at` ascending.

If a pending subject has no resolvable source, treat reliability as **F** and record
that gap in `ReviewTrust.notes`. If it has no credibility assessment, treat
credibility as **6**.

This ordering does not approve, reject, or publish anything.

### 3.7 Contract for #90

Spec 0071 (`specs/0071-claim-confidence-scoring.md`) is the claim-confidence
contract that consumes this Admiralty model. #90 reads `trust_inputs_for_subject`.
It must keep the letter, the number, both assessment ids, both rationales,
`reliability_is_default`, and `credibility_is_default` in any stored confidence
audit payload. It may map **judged** grades only: reliability **A–E** and
credibility **1–5**, and only as a derived input. Unjudged **F** and **6** are
omitted from that mapping, not scored as `0.00`. #90 must not use `0.000` for
**F** or **6** as a scorer input. It must not persist a weight as a replacement
for the Admiralty grades. The §4.4 table is only the derived
`sources.reliability_score` compatibility mapping. It is not a #90 scorer table.

**F** means reliability cannot be judged. **6** means truth cannot be judged.
That is true for create/backfill defaults and for a later recorded **F** or **6**.
#90 must treat **F** and **6** as unjudged: omit those components, forbid the
high band, and do not force the low band solely because the stored letter is
**F** or the stored number is **6**. `reliability_is_default` and
`credibility_is_default` stay in the audit payload so a reviewer can tell a
system default from a later recorded assessment. Judged **E** and judged **5**
remain the weak grades.

#90 still cannot auto-publish. P3 stays on `review_decisions`.

### 3.8 Public surface

`GET /v1/sources` and other public DTOs stay as spec 0023. They do not gain
`reliability_grade`, credibility, rationale, assessment id, or `reliability_score`.
Publishing a grade about a named public body is a later product decision.

### 3.9 Docs the implementation PR must update

- `docs/architecture/data-model.md`: replace `reliability_score` 0–1 as the trust
  signal with Admiralty fields; keep `reliability_score` as derived.
- `docs/architecture/SYSTEM_DESIGN.md` §4.1: name `reliability_grade` beside the
  registry fields.
- `specs/0001-source-registry-schema.md`: note that 0080 supersedes the 0–1 score as
  the canonical reliability signal.

## 4. Data contracts / schemas

Enums / constrained types (Postgres):

- `source_reliability_grade`: `A|B|C|D|E|F`
- credibility grades: `smallint` with `CHECK (grade BETWEEN 1 AND 6)`

Alembic: next revision after `0016_budget_line_canonical`. Additive. Down migration
drops the new tables, enums, and columns. It does not delete `sources`,
`fetch_records`, or canonical finance rows.

### 4.1 `sources` (current reliability)

Add:

| Column | Type | Notes |
| --- | --- | --- |
| `reliability_grade` | `source_reliability_grade` | NOT NULL, default `F` |
| `reliability_assessment_id` | uuid | NOT NULL after backfill; FK to `source_reliability_assessments.id` |

Keep `reliability_score numeric(4,3) NOT NULL`. After migration it is derived (§4.4).
`SourceUpdate` no longer accepts `reliability_score`.

`create_source` writes the source row, the default F assessment, and the pointer
in one transaction. The foreign key may be deferred until commit so the source
insert can precede the assessment insert.

### 4.2 `source_reliability_assessments` (append-only)

```text
id uuid pk
source_id uuid not null references sources(id)
grade source_reliability_grade not null
previous_grade source_reliability_grade null  -- null only on the first row
rationale text not null
assessed_by text not null
assessed_at timestamptz not null default now()
rubric_version text not null
evidence jsonb not null  -- must contain summary: string
is_current bool not null
created_at timestamptz not null default now()
```

Partial unique index: one `is_current = true` row per `source_id`.
Index: `(source_id, assessed_at DESC)`.

No `updated_at` mutation of grade, rationale, actor, or evidence. Superseding a
grade inserts a new row and flips `is_current` on the previous current row. That
flag flip is the only allowed update.

### 4.3 `datum_credibility_assessments` (append-only)

```text
id uuid pk
subject_type text not null
subject_id uuid not null
grade smallint not null check (grade between 1 and 6)
previous_grade smallint null check (previous_grade is null or between 1 and 6)
rationale text not null
assessed_by text not null
assessed_at timestamptz not null default now()
rubric_version text not null
evidence jsonb not null  -- must contain summary: string
is_current bool not null
created_at timestamptz not null default now()
```

Allowed `subject_type` in v1:

`extraction`, `party`, `tender`, `award`, `contract`, `payment`, `budget_line`

Election subjects (`polling_unit_result`) wait until #55 lands a schema contract.

Partial unique index: one current row per `(subject_type, subject_id)`.
Index: `(subject_type, subject_id, assessed_at DESC)`.

v1 does not add denormalized credibility columns on every finance table. Current
credibility is the current assessment row. Missing row is a bug after backfill /
create hooks; readers still treat missing as **6** and must not invent 1–5.

Create hooks:

- Successful `extractions` insert with `ok = true` writes default **6** if none exists.
- Canonical load of a v1 finance subject writes default **6** if none exists.

### 4.4 Derived `reliability_score` mapping

Stored for backward compatibility with spec 0001. Not independently writable.

| Grade | `reliability_score` |
| --- | --- |
| A | `1.000` |
| B | `0.800` |
| C | `0.600` |
| D | `0.400` |
| E | `0.200` |
| F | `0.000` |

This table exists only to keep `sources.reliability_score` derived and readable.
**F** maps to `0.000` here solely as that derived compatibility value. It is not
a judgment that the source is unreliable, and it is not a claim-confidence
weight. Spec 0071 / #90 must not read this table as scorer input, and must not
map **F** or **6** to `0.000` in the weakest-link minimum. Spec 0071 maps judged
grades **A–E** and **1–5** only. Unjudged **F** and **6** stay omitted, not
`0.00`, and do not force low. #90 still stores the Admiralty letter and the
credibility integer as the trust signal.

There is no credibility-to-`0–1` weight table in this spec. Credibility stays
the integer grade **1–6**. Spec 0071 owns the claim-confidence weights for
judged credibility **1–5**. Grade **6** stays unjudged and is omitted.

### 4.5 `fetch_records` snapshot columns

| Column | Type | Notes |
| --- | --- | --- |
| `source_reliability_grade` | `source_reliability_grade` | NOT NULL after backfill |
| `source_reliability_assessment_id` | uuid | NOT NULL after backfill; FK to the assessment current at capture, or the backfill assessment for old rows |

Old fetch rows: backfill from the source’s backfill assessment (F). Do not invent
historical letter grades.

### 4.6 Evidence JSON

```json
{
  "summary": "Official gazette PDF matches the archived OCP release for this award id.",
  "source_ids": [],
  "document_ids": [],
  "fetch_record_ids": [],
  "extraction_ids": [],
  "flag_ids": [],
  "notes": null
}
```

`summary` is required. Id arrays may be empty on F/6 default rows. For grades A–E
or 1–5, at least one id array must be non-empty, except a human reliability
assessment whose `summary` cites the publisher role and the source URL in text.
Grade **1** requires at least two `source_ids` and two `document_ids`. The service
loads those documents and rejects the write unless the `sha256` values are
distinct.

### 4.7 Function signatures

Functional. No classes unless a Pydantic model is required at the API/schema edge.

```python
ReliabilityGrade = Literal["A", "B", "C", "D", "E", "F"]
CredibilityGrade = Literal[1, 2, 3, 4, 5, 6]

RUBRIC_VERSION = "admiralty-v1"

def reliability_score_for_grade(grade: ReliabilityGrade) -> Decimal: ...

def record_source_reliability(
    connection: Connection,
    source_id: UUID,
    *,
    grade: ReliabilityGrade,
    rationale: str,
    assessed_by: str,
    evidence: dict[str, object],
    as_proposal: bool = False,
) -> SourceReliabilityAssessment: ...

def record_datum_credibility(
    connection: Connection,
    subject_type: str,
    subject_id: UUID,
    *,
    grade: CredibilityGrade,
    rationale: str,
    assessed_by: str,
    evidence: dict[str, object],
    as_proposal: bool = False,
) -> DatumCredibilityAssessment: ...

def current_source_reliability(
    connection: Connection, source_id: UUID
) -> SourceReliabilityAssessment: ...

def current_datum_credibility(
    connection: Connection, subject_type: str, subject_id: UUID
) -> DatumCredibilityAssessment | None: ...

def list_source_reliability_history(
    connection: Connection, source_id: UUID
) -> list[SourceReliabilityAssessment]: ...

def list_datum_credibility_history(
    connection: Connection, subject_type: str, subject_id: UUID
) -> list[DatumCredibilityAssessment]: ...

def trust_inputs_for_subject(
    connection: Connection, subject_type: str, subject_id: UUID
) -> TrustInputs: ...

def list_pending_reviews_for_triage(
    connection: Connection, *, limit: int = 100
) -> list[PendingReviewTrust]: ...
```

`TrustInputs` fields:

- `reliability_grade`, `reliability_assessment_id`, `reliability_rationale`
- `credibility_grade`, `credibility_assessment_id`, `credibility_rationale`
- `fetch_reliability_grade` and `fetch_reliability_assessment_id` when a fetch
  snapshot is resolvable from provenance; otherwise the current source grade
- `reliability_is_default` true when the current reliability assessment actor is
  `system:source-create` or `system:admiralty-backfill`
- `credibility_is_default` true when the current credibility assessment actor is
  `system:credibility-default` or `system:admiralty-backfill`
- `notes` for missing links

When a subject cites several sources, `TrustInputs.reliability_grade` is the
**weakest** cited current grade (`F` weakest, `A` strongest). The helper also
returns the per-source list so #90 can show the spread. The combined grade is the
weakest cited letter.

`ReviewTrust` fields: `reliability_grade`, `credibility_grade`, `notes`.
`PendingReviewTrust` is the pending `review_decisions` row plus `ReviewTrust`.

Pydantic records may wrap these rows. Service functions stay plain.

### 4.8 Actor strings

Same prefix convention as spec 0022:

- human: any non-empty string that does not start with `agent:` or `system:`
- agent: `agent:<name>`
- system: `system:<name>`

## 5. Acceptance criteria (testable)

- [ ] Migration adds `source_reliability_grade`, assessment tables, source current
      columns, and fetch snapshot columns. Down migration removes only those objects.
- [ ] New `create_source` leaves `reliability_grade = F`, a current assessment with
      actor `system:source-create`, the §3.2 rationale, and `reliability_score = 0`.
- [ ] Existing sources after upgrade are F with a `system:admiralty-backfill`
      assessment whose rationale is
      `Admiralty adoption; previous reliability_score was {value}.`
      No existing source is A–E solely because of the migration.
- [ ] `record_source_reliability` rejects a missing rationale, a rationale shorter
      than 16 characters, a missing `evidence.summary`, an unknown grade, and an
      empty `assessed_by`.
- [ ] A successful reliability write inserts a new history row, leaves the previous
      row readable, sets `previous_grade`, and updates the source pointer so
      `sources.reliability_grade` matches the current assessment.
- [ ] `SourceUpdate` cannot set `reliability_score`. The stored score equals
      `reliability_score_for_grade(current grade)` after every current-grade change.
- [ ] An `agent:` write does not change the current grade when the current
      assessment is human. With `as_proposal=True` the agent row is stored and
      `is_current` stays on the human row.
- [ ] `system:` cannot write A–E or 1–5.
- [ ] `create_fetch_record` stores the source’s current reliability grade and
      assessment id. A later source regrade does not change that fetch row.
- [ ] Successful extraction insert and canonical finance load write credibility **6**
      when no current assessment exists. They do not write 1–5 from extraction
      `confidence`.
- [ ] `record_datum_credibility` grade **1** fails unless evidence has at least two
      `source_ids` and two `document_ids` whose documents have distinct `sha256`
      values.
- [ ] `trust_inputs_for_subject` returns letter, number, assessment ids,
      rationales, `reliability_is_default`, and `credibility_is_default`. For a
      multi-source subject it returns the weakest reliability grade. A freshly
      created source reports `reliability_is_default = true`. After a human
      reliability write, that flag is false. A new credibility subject reports
      `credibility_is_default = true` until a non-default assessment is current.
- [ ] `list_pending_reviews` still returns pending rows in `created_at` order.
- [ ] `list_pending_reviews_for_triage` orders weaker reliability, then weaker
      credibility, then `created_at`. A pending item with no source link sorts as F.
- [ ] Triage ordering does not insert `approve_publish` and does not change
      `review_decisions`.
- [ ] `GET /v1/sources` and `GET /v1/sources/{id}` JSON still omit
      `reliability_score`, `reliability_grade`, credibility fields, rationales, and
      assessment ids.
- [ ] Unit tests cover the grade→score mapping, including F → `0.000` and A →
      `1.000`. That mapping is the derived `sources.reliability_score` only.
      Tests must not treat `0.000` as a #90 scorer input for F or 6.
- [ ] Implementation updates `data-model.md`, `SYSTEM_DESIGN.md` §4.1, and spec 0001
      as in §3.9.
- [ ] Lint, typecheck, and tests pass. Engine tests do not write the live Memgraph
      graph on port 7687 (spec 0068). This work does not load `naijaledger_demo`.

## 6. Risks & mitigations

- **A 0–1 score looks precise and hides the reason** — letters and integers are
  canonical; every current grade points at a rationale row; `reliability_score` is
  derived only.
- **Default `0` is read as “unreliable”** — F means cannot be judged; E is the
  unreliable grade; UI/docs must use the Admiralty meanings.
- **Official portal auto-rated A** — forbidden. Migration and create default to F.
  A–E requires a recorded assessment.
- **Agent overwrites a human grade** — human current grade locks agent applies;
  proposals stay in history.
- **Fetch history rewritten after a regrade** — snapshot columns on `fetch_records`
  are immutable after insert.
- **Credibility 1 from duplicate mirrors** — independence requires distinct
  `source_id` and distinct document `sha256`.
- **#90 stores only a blended weight** — `TrustInputs` requires grades, ids,
  rationales, and the default flags; #90 must keep them in its audit payload.
- **F/6 treated as a judged fail** — F and 6 mean cannot be judged. #90 omits
  them, forbids high, and does not force low. It must not map F or 6 to
  `0.000`. Derived `reliability_score` F → `0.000` is compatibility storage
  only. E and 5 stay the judged weak grades. Default flags stay in the audit
  payload.
- **Public rating of named agencies** — public DTOs omit grades until a later
  publication decision.
- **Queue sort mistaken for publication** — triage helper is read-only; P3 unchanged.
- **Health or extraction confidence reused as Admiralty** — separate fields; tests
  assert extraction confidence 1.0 does not set credibility 1.

## 7. Open questions

None blocking.

Deferred, not guessed here:

- Whether public pages may later show Admiralty grades (needs a publication call).
- Election `polling_unit_result` credibility, after #55.
- #89 matcher details, and #90 composite weights. Spec 0071 owns those weights
  for judged grades. This spec does not publish a #90 weight for F or 6.
- Operator UI for writing assessments (#102).
