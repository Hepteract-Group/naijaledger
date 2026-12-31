# Spec 0071 — Claim confidence scoring + graduated review thresholds

- **Epic / Issue**: E8 / #90 (works with E8.3 review queue #45 and E7 flags #40)
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — P3 stays mandatory; v1 thresholds are engineering defaults a later review may raise. This spec does not authorise publication.

## 1. Problem

The human-review queue (`review_decisions`, spec 0022) treats every verified story the same.
There is no per-claim confidence, so a well-sourced extracted figure and a weak OCR guess
hit the same gate with the same urgency. Reviewers cannot see why a claim looks strong or
weak, and the product has no recorded “we could not verify” outcome when the evidence is
too thin to assert.

Issue #90 asks for a composite score and three bands: high, mid, and low. The ticket’s
phrase “eligible for publish after gate” means a high-band claim may enter the existing
human queue. It does **not** mean auto-publish. Prime directive P3 and
`SYSTEM_DESIGN.md` §2 / §4.10 still require a human `approve_publish` before any public
claim. Spec 0009 already requires that gate for `inferred` / `ambiguous` facts.

This spec is the contract for scoring and routing. Specs for Admiralty source trust
(#93, in-flight spec 0080) and cross-source agreement (#89, in-flight spec 0077) are
**not** on `main` yet. This spec names the input shapes it will consume from those
tickets and does not wait for those specs to merge. If a later #93 or #89 spec uses
different column names, the implementation PR for #90 adds a thin adapter; the scoring
rules below stay the same.

## 2. Scope & non-scope

- **In scope**
  - A pure scorer: claim inputs → score, band, routing, and an auditable component
    breakdown.
  - A loader that fills those inputs from a spec 0021 `Claim`, including provenance
    edges, Admiralty grades, agreement, and live rule precision.
  - Composite inputs: extraction `derivation` / `confidence` (spec 0009), Admiralty
    reliability and credibility (#93), cross-source agreement (#89), and the precision
    of the anomaly rule that raised the claim (spec 0019), when the claim is rule-backed.
  - Graduated routing: high → enqueue as eligible for the human gate; mid → enqueue and
    flag for closer review; low → abstain and do not assert.
  - Persist the latest score so a later triage helper can show the breakdown.
  - Wire `enqueue_story_for_review` so the story band is the worst claim.
  - Fail closed when a required input is missing or out of range.
- **Out of scope**
  - Writing Admiralty columns or scoring sources (#93).
  - Building the corroboration / contradiction framework (#89).
  - Scoring `enqueue_narrative_for_review` or enhancer enqueue (specs 0038 / 0051).
    Those paths stay on today’s queue until a follow-up names them.
  - Changing `decide_review`, `approve_publish`, or `is_approved_for_publish` (spec 0022).
  - Changing `list_pending_reviews` FIFO order. Spec 0080 already keeps that helper in
    `created_at` order.
  - Admin UI for the queue (#102).
  - Public website copy, public API fields, or a “we could not verify” page.
  - Auto-tuning thresholds, live LLM judges (#91), or Memgraph reads.
  - Implementing this spec in the same PR.

## 3. Design

### 3.1 Invariant (P3)

```text
score_claim(...)            → ClaimConfidence   # never writes approve_publish
route high or mid           → enqueue pending    # human still decides
route low                   → abstain            # do not enqueue as a publishable claim
is_approved_for_publish     → unchanged          # only latest approve_publish is true
agent: / system: reviewer   → still cannot approve_publish
```

A high score never publishes. A human may still reject a high-band claim. A human may
still approve a mid-band claim after reading the evidence. Low-band claims are not
offered as facts.

`inferred` and `ambiguous` claims never auto-publish. They also cannot take the high
band. `inferred` routes to mid at best, unless a force-low rule in §3.6 already
applies. `ambiguous` routes to low.

### 3.2 What is scored

v1 scores a spec 0021 `Claim` on a `StoryDraft` (text + citations + optional
`source_flag_id`) and wires that score into `enqueue_story_for_review` only.

`enqueue_narrative_for_review` and enhancer enqueue (`enqueue_enhancer_for_review`)
stay on today’s path: they insert `pending` with no claim score, no band, and no
abstain. A later spec may extend this contract to those functions.

The same scorer may later score another publishable subject if a follow-up spec names
that subject. Canonical table rows shown on Explore are not re-labelled by this spec.

Story routing uses the **worst** claim:

| Claim bands on the story | Story band | Story routing |
| --- | --- | --- |
| every claim high | high | `eligible_after_gate` |
| no low, at least one mid | mid | `review` |
| any claim low, or zero claims | low | `abstain` |

Verification (spec 0021 / 0022) still runs first. A story that fails verification keeps
today’s `needs_more_evidence` path and is not scored into the pending publish queue.

### 3.3 Loader

`score_claim` is a pure function of a `ClaimScoreInput`. The loader at the edge fills
that input from Postgres. Tests may inject the input and do not need #93 or #89 tables.

**Provenance.** Resolve in this order:

1. If a citation carries `document_id`, load that document’s extraction. Use the
   matching `provenance_edges` row when one exists for the claim subject and that
   document.
2. Otherwise load `provenance_edges` for `claim.subject_type` / `claim.subject_id`.
3. If those are empty and `source_flag_id` is set, load the flag’s `subject_type` /
   `subject_id` and read that subject’s `provenance_edges`. Current narrative drafts
   cite `kind=flag` with `subject_id` and usually no `document_id`. Canonical finance
   subjects already have edges for `award`, `tender`, `contract`, `party`,
   `budget_line`, and `payment`.

When several edges apply, take the **weakest** derivation (`ambiguous` weaker than
`inferred` weaker than `extracted`) and the **minimum** `extraction_confidence`.
`provenance_complete` is true only when the resolved set supplies both `document_id`
and `extraction_id` on at least one edge (and page/region when that extraction
recorded them). A flag-backed claim whose subject has those edges is
`provenance_complete=true` even if every citation omitted `document_id`.

If no `document_id` or `extraction_id` can be resolved, derivation is missing and
provenance is incomplete.

**Admiralty.** Reliability is the source axis. Credibility is the claim or flag
subject axis.

- Load reliability from the cited sources. When provenance resolves a `fetch_records`
  row, prefer that fetch’s `source_reliability_grade` and
  `source_reliability_assessment_id` over the source’s current grade. A later source
  regrade must not rewrite capture-time trust. When several sources are cited, use
  the **weakest** reliability letter (`F` weakest, `A` strongest). Do not average.
- Load credibility from the claim subject, or from the flag subject when the claim
  has `source_flag_id` and no separate subject. Do not take the weakest credibility
  among cited sources.
- When #93 helpers exist, `trust_inputs_for_subject` is the preferred read. Until
  then the loader uses the same fields by name.

**Agreement.** Read the #89 status for the claim. Normalize before `score_claim`:
`None` or a missing row → `unscored`; `#89` `under_review` → `insufficient`.

**Rule precision.** Spec 0019 computes `BacktestReport.by_rule[].precision` in memory
and in the CLI. It does not persist a precision row. Missing persisted precision is
**not** score `0`.

The live v1 source is a re-run of the spec 0019 fixture backtest:
`run_backtest` on `naijaledger.anomaly.corpus` with the production rule list, then
`by_rule[].precision` for the flag’s `rule`. The loader may cache that report for
the process. If the rule is absent from that report — including later #89 rules
`cross_source_contradiction` and `cross_source_inconsistency`, which are not in the
0019 corpus — or the rule has no measured precision, leave `rule_precision` unset,
omit the component, forbid `high`, and allow `mid` when the remaining inputs clear
`MID_MIN`. A claim with no `source_flag_id` omits the component.

**Numeric guard.** `extraction_confidence` and `rule_precision` must be in `[0, 1]`.
A value outside that range fails closed: treat `extraction_confidence` as missing
(derivation `ambiguous`, confidence `0`) and treat `rule_precision` as missing
(omit the component, forbid `high`).

### 3.4 Inputs and fail-closed defaults

| Input | Source | Missing / unknown / unjudged |
| --- | --- | --- |
| `derivation`, `extraction_confidence` | spec 0009 on the resolved extraction / provenance edge | treat as `ambiguous`, confidence `0` |
| `reliability` A–F | #93 source axis; fetch snapshot when provenance resolves a fetch | leave unset; omit the component; forbid `high` |
| `credibility` 1–6 | #93 datum axis on the claim or flag subject | leave unset; omit the component; forbid `high` |
| `agreement` | #89 after loader normalize | `unscored`; omit the component; forbid `high` |
| `rule_precision` | spec 0019 fixture backtest, only when `source_flag_id` is set | omit the component; forbid `high`; do not score `0` |
| `provenance_complete` | P2: resolved `document_id` and `extraction_id`; page/region when the extraction recorded them | `false` |

Until #93 lands, live claims have no Admiralty codes, so the live scorer cannot emit
`high`. Until #89 lands, agreement is `unscored`, so the live scorer cannot emit
`high`. Those claims may still route `mid` / `review` when the remaining inputs clear
`MID_MIN`. That keeps today’s human queue usable and still blocks the high band.
Unit tests cover `high` with injected inputs.

**Unjudged Admiralty is unset.** Spec 0080 defines `F` as “reliability cannot be
judged” and `6` as “truth cannot be judged”. New sources default to `F`. New
subjects default to `6`. Migration backfill writes `F` and `6`. A missing
credibility row is read as `6`. Those grades, and any row with
`reliability_is_default` or `credibility_is_default`, are **unjudged**. Treat them
as unset: omit the component, forbid `high`, and allow `mid` when the remaining
inputs clear `MID_MIN`. Do not map `F` or `6` into the weakest-link min. Do not
force `low` from `F` or `6`. `F` is not a judged unreliable grade. `E` is
unreliable. `5` is improbable. A judged `E` or `5` stays in the min at `0.30` and
cannot clear `MID_MIN` on its own.

`sources.reliability_score` (0–1, spec 0001) is **not** an input. #90 waits for the
Admiralty axes in #93 rather than inventing a second mapping from that legacy number.

### 3.5 Component scores

Each applicable input maps to a component in `[0, 1]`. Mapping tables are constants in
one module so a test can pin them.

**Extraction** (spec 0009):

| derivation | component |
| --- | --- |
| `extracted` | `1.0` (spec 0009 already fixes confidence at `1.0`) |
| `inferred` | `min(extraction_confidence, 0.79)` so this component alone cannot clear the high floor |
| `ambiguous` | `min(extraction_confidence, 0.49)` so this component alone cannot leave the low band |

If `derivation=extracted` but stored confidence is not `1.0`, treat the row as
`ambiguous` (contract break, fail closed).

**Admiralty reliability** (#93), judged grades only: `A=1.00`, `B=0.85`, `C=0.70`,
`D=0.50`, `E=0.30`. Unjudged `F` is omitted, not `0.00`.

**Admiralty credibility** (#93), judged grades only: `1=1.00`, `2=0.85`, `3=0.70`,
`4=0.50`, `5=0.30`. Unjudged `6` is omitted, not `0.00`.

**Agreement** (#89):

| agreement | component |
| --- | --- |
| `corroborate` | `1.00` |
| `insufficient` | `0.55` |
| `unscored` | omit from the min; forbid `high` |
| `contradict` | omit from the min; routing is forced in §3.6 |

**Rule precision** (spec 0019): the measured per-rule precision from the live
fixture backtest, only when `source_flag_id` is set and the rule is present in
that report.

The stored breakdown keeps the Admiralty letter, the credibility number, both
assessment ids, both rationales, and the fetch-snapshot reliability assessment id
when a fetch was used. A mapped weight is a derived input. It does not replace
those grades.

### 3.6 Composite, caps, and bands

```text
composite = min(applicable component scores)
```

Weakest link, not a weighted average. A perfect extraction cannot hide a weak
Admiralty code or a low rule precision. Contradictions and missing or unjudged
trust or agreement are handled by the routing rules below, not by stuffing a fake
low number into the min. Every input is stored with its raw value, whether it
entered the min, and a rationale.

Force-low rules, applied first:

1. `derivation=ambiguous` → band `low`.
2. `provenance_complete=false` → band `low`.

Unjudged `F` or `6` is not a force-low rule.

If no force-low rule fired, map the composite to a candidate band, then apply caps:

| Candidate band | Composite | Routing if no cap changes it |
| --- | --- | --- |
| `high` | composite ≥ `HIGH_MIN` (default **0.80**) | `eligible_after_gate` |
| `mid` | composite ≥ `MID_MIN` (default **0.50**) and < `HIGH_MIN` | `review` |
| `low` | otherwise | `abstain` |

Caps, applied after the candidate band:

3. `agreement=contradict` → band `mid`, unless a force-low rule already fired.
   A contradiction always yields `mid` / `review` when provenance is complete and
   derivation is not `ambiguous`. It does not only block `high`. A weak remaining
   composite, including reliability `E` at `0.30`, still routes `mid` so a human
   sees the conflict. Force-low still wins: ambiguous derivation or incomplete
   provenance stays `low`.
4. `derivation=inferred` → band at most `mid`.
5. Missing or unjudged reliability, missing or unjudged credibility, missing
   rule precision on a flag-backed claim, or `agreement=unscored` → band at most
   `mid`.

If every component was omitted, composite is `0` and the band is `low`, unless step 3
already forced `mid` for a contradiction.

High also requires all of: `derivation=extracted`, judged reliability in `{A,B}`,
judged credibility in `{1,2}`, `agreement=corroborate`, `provenance_complete=true`,
and — if rule-backed — a loaded `rule_precision ≥ HIGH_MIN`. Those checks stay
explicit so a later mapping change cannot silently open the high band.

### 3.7 Queue behaviour

This path applies to `enqueue_story_for_review` only.

- **high / mid**, verification ok: `enqueue_review` pending, same as today. Copy the
  story score, band, routing, claim breakdown, and Admiralty audit fields into
  `review_decisions.meta`. If the latest decided row for this story is a
  `system:claim_confidence` abstain, a later high or mid rescore enqueues a new
  `pending` row. Spec 0022 already allows a new enqueue after a decide.
- **low**, verification ok: do **not** leave a `pending` row. If a `pending` row
  already exists, decide that row `needs_more_evidence` with
  `reviewer='system:claim_confidence'` and rationale `we could not verify`. If no
  pending row exists and the latest decided row is not already that abstain,
  insert the same decided row. A second low enqueue of the same story is
  idempotent: return the existing `system:claim_confidence` row and do not insert
  a duplicate. Spec 0022 already allows `system:` for `needs_more_evidence`. This
  row is not a public claim.
- **verification failed**: keep spec 0022 (`system:verification`). Do not score into
  pending.
- `list_pending_reviews` stays FIFO: `created_at` ascending, as spec 0022 and the
  in-flight spec 0080 require. This spec does not own that order.
- Add `list_pending_reviews_by_confidence_band`: same pending rows, sort `mid`
  first, then `high`, then `created_at` ascending. Mid needs closer human
  attention. High is still gated. Rows with no claim-confidence meta sort after
  scored rows, still by `created_at`. Spec 0080’s Admiralty triage helper is a
  separate read. This spec does not change it.
- Scoring, routing, and enqueue never call `decide_review(..., approve_publish)`.

### 3.8 Abstain wording

The stored rationale token is `we could not verify`. This spec does not add public UI.
A later publication spec may show that sentence. It must not invent a figure, a party,
or a verdict to fill the gap.

## 4. Data contracts / schemas

### 4.1 Constants

```python
HIGH_MIN = 0.80
MID_MIN = 0.50
SCORER_VERSION = "0071.2"
```

### 4.2 Python (functional)

```python
Derivation = Literal["extracted", "inferred", "ambiguous"]
Reliability = Literal["A", "B", "C", "D", "E", "F"]
Credibility = Literal[1, 2, 3, 4, 5, 6]
Agreement = Literal["corroborate", "contradict", "insufficient", "unscored"]
Band = Literal["high", "mid", "low"]
Routing = Literal["eligible_after_gate", "review", "abstain"]

class AdmiraltyAudit(BaseModel):
    reliability_grade: Reliability | None
    reliability_assessment_id: UUID | None
    reliability_rationale: str | None
    reliability_from_fetch: bool
    fetch_reliability_assessment_id: UUID | None
    credibility_grade: Credibility | None
    credibility_assessment_id: UUID | None
    credibility_rationale: str | None
    reliability_is_default: bool
    credibility_is_default: bool

class ClaimScoreInput(BaseModel):
    claim_id: UUID
    derivation: Derivation
    extraction_confidence: float
    reliability: Reliability | None
    credibility: Credibility | None
    reliability_is_default: bool
    credibility_is_default: bool
    agreement: Agreement  # loader already mapped None → unscored, under_review → insufficient
    rule_precision: float | None  # None when not rule-backed, or when the live backtest has no precision
    source_flag_id: UUID | None
    provenance_complete: bool
    admiralty_audit: AdmiraltyAudit

class ScoreComponent(BaseModel):
    name: str
    raw: str
    score: float | None  # null when the input is omitted from the min
    included_in_min: bool
    rationale: str

class ClaimConfidence(BaseModel):
    claim_id: UUID
    composite: float
    band: Band
    routing: Routing
    components: list[ScoreComponent]
    admiralty_audit: AdmiraltyAudit
    scorer_version: str

class StoryConfidence(BaseModel):
    composite: float  # minimum claim composite; 0 when there are no claims
    band: Band
    routing: Routing
    claims: list[ClaimConfidence]
    scorer_version: str

def load_claim_score_input(connection: Connection, claim: Claim) -> ClaimScoreInput: ...
def score_claim(data: ClaimScoreInput) -> ClaimConfidence: ...
def score_story(claims: list[ClaimScoreInput]) -> StoryConfidence: ...
def list_pending_reviews_by_confidence_band(
    connection: Connection, *, limit: int = 100
) -> list[ReviewDecision]: ...
```

`score_story` returns the worst claim band and the per-claim list. Empty `claims` →
story band `low`, routing `abstain`. Story `composite` is not stored as an average;
the story row in `claim_scores` uses the minimum claim composite.

`score_claim` has no I/O. `load_claim_score_input`, persistence, and enqueue live
in separate service modules. `score_claim` treats `reliability` `F`,
`reliability_is_default`, `credibility` `6`, and `credibility_is_default` as unset.

### 4.3 `claim_scores`

```sql
claim_scores (
  id uuid pk default gen_random_uuid(),
  subject_type text not null,          -- 'claim' | 'story'
  subject_id uuid not null,
  composite numeric(4,3) not null check (composite >= 0 and composite <= 1),
  band text not null check (band in ('high','mid','low')),
  routing text not null check (routing in ('eligible_after_gate','review','abstain')),
  components jsonb not null,           -- list of ScoreComponent
  admiralty_audit jsonb not null,      -- AdmiraltyAudit; empty object on the story row
  scorer_version text not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (subject_type, subject_id)
)
```

Re-score updates the row in place. The `components` blob and `admiralty_audit` are
the audit trail for that latest score. History of every rescore is out of scope
for v1.

CHECK: `band='high'` ⇒ `routing='eligible_after_gate'`; `band='mid'` ⇒
`routing='review'`; `band='low'` ⇒ `routing='abstain'`.

### 4.4 Consumed shapes (owned elsewhere)

This spec does not create these tables. It records the fields #90 will read.

**#93 (Admiralty)** — expected names from in-flight spec 0080; adapt if they differ:

- source reliability `A|B|C|D|E|F` plus assessment id and rationale
- datum credibility `1|2|3|4|5|6` plus assessment id and rationale
- `reliability_is_default` / `credibility_is_default`
- fetch snapshot `source_reliability_grade` / `source_reliability_assessment_id`
- `trust_inputs_for_subject`

**#89 (agreement)** — expected names from in-flight spec 0077; adapt if they differ:

- stored status `corroborate|contradict|insufficient|under_review`
- loader maps `under_review` to `insufficient` for this scorer
- which sources agreed or disagreed, magnitude, provenance on each side

**spec 0019**:

- live precision from re-running `run_backtest` on `naijaledger.anomaly.corpus`
- `BacktestReport.by_rule[].precision` for the flag’s `rule`
- no persisted precision table

## 5. Acceptance criteria (testable)

- [ ] `score_claim` is pure: same input yields the same `ClaimConfidence`; no DB,
      network, or Memgraph call.
- [ ] An injected input with `extracted`, judged reliability `A`, judged credibility
      `1`, `corroborate`, complete provenance, and no flag scores `high` /
      `eligible_after_gate`, composite ≥ `0.80`.
- [ ] The same strong input with `derivation=inferred` never scores `high` (cap at
      `mid` or `low`).
- [ ] `derivation=ambiguous` always scores `low` / `abstain`.
- [ ] `agreement=contradict` with otherwise strong inputs scores `mid` / `review`,
      never `high` and never `low` from the contradiction alone.
- [ ] `agreement=contradict` with reliability `E` (`0.30`) and otherwise complete
      inputs scores `mid` / `review`. The same inputs with `provenance_complete=false`
      stay `low`.
- [ ] Missing reliability, missing credibility, unjudged `F` / `6`, default
      `reliability_is_default` / `credibility_is_default`, or `agreement=unscored`
      cannot score `high`. With otherwise strong remaining inputs the band is `mid`.
- [ ] A verified claim whose Admiralty inputs are the #93 create or backfill
      defaults cannot score `high` and still routes `mid` / `review` when the other
      inputs are otherwise strong.
- [ ] Reliability `F` or credibility `6` does not force `low`. `provenance_complete=false`
      scores `low`.
- [ ] A rule-backed claim with loaded `rule_precision=0.40` cannot score `high`.
- [ ] A verified flag-backed claim whose rule precision is loaded from the spec 0019
      fixture backtest is scored with that precision. Missing persisted precision
      does not become `0` and does not by itself force `low`.
- [ ] A flag-backed claim whose rule is absent from the 0019 report omits
      `rule_precision`, cannot score `high`, and routes `mid` when the remaining
      inputs clear `MID_MIN`.
- [ ] A claim with no `source_flag_id` ignores `rule_precision` (component omitted).
- [ ] A verified flag-backed claim whose subject has `provenance_edges` with
      `document_id` and `extraction_id` is not force-`low` solely because the
      citation omitted `document_id`.
- [ ] Loader maps agreement `None` to `unscored` and `#89` `under_review` to
      `insufficient` before `score_claim`.
- [ ] `extraction_confidence` or `rule_precision` outside `[0, 1]` fails closed:
      extraction is treated as missing / ambiguous; rule precision is treated as
      missing and omitted.
- [ ] Composite equals the minimum of components with `included_in_min=true`.
      Contradict, unscored agreement, missing Admiralty codes, and unjudged `F` /
      `6` have `included_in_min=false`.
- [ ] Every component row stores `name`, `raw`, `included_in_min`, and a non-empty
      `rationale`. `score` is null only when `included_in_min` is false.
- [ ] Stored `admiralty_audit` keeps the letter, the number, both assessment ids,
      and both rationales. When provenance resolves a fetch, reliability comes from
      the fetch snapshot and `reliability_from_fetch` is true.
- [ ] Credibility is read from the claim or flag subject. Reliability is the
      weakest cited source letter. A weaker source does not change the subject
      credibility grade.
- [ ] `score_story` with one `low` claim and two `high` claims returns story band
      `low`. Empty claims return `low`.
- [ ] Migration creates `claim_scores` with the CHECKs and unique subject key.
- [ ] Verified story, all claims high or mid: `enqueue_story_for_review` still inserts
      `pending`; `meta` contains band, routing, and claim scores.
- [ ] Verified story, any claim low: no `pending` row remains; a
      `needs_more_evidence` row exists with `reviewer='system:claim_confidence'`
      and rationale `we could not verify`.
- [ ] A second low enqueue of the same story does not insert a second
      `system:claim_confidence` row.
- [ ] A story that is already `pending` and later scores `low` loses the pending
      row; the abstain row is the decided outcome.
- [ ] After a `system:claim_confidence` abstain, a later high or mid rescore
      enqueues a new `pending` row.
- [ ] `enqueue_narrative_for_review` still inserts `pending` with today’s meta and
      does not write a claim score or abstain.
- [ ] Scoring and routing never insert `approve_publish`. `is_approved_for_publish`
      stays false until a human `approve_publish`.
- [ ] `decide_review(..., approve_publish)` still rejects `agent:` and `system:`
      reviewers (spec 0022 regression).
- [ ] `list_pending_reviews` still returns pending rows in `created_at` order.
- [ ] `list_pending_reviews_by_confidence_band` returns mid-band pending stories
      before high-band ones, then `created_at`.
- [ ] Failed verification still records `system:verification` and does not enter
      pending via the scorer.

## 6. Risks & mitigations

- **Score treated as publication** — routing names say `eligible_after_gate`, not
  `publish`. Tests forbid scorer writes of `approve_publish`. Docs and review meta
  repeat P3.
- **#93 / #89 not merged** — live high band stays closed. Missing trust or agreement
  routes to mid review, so the existing queue still receives verified stories. Tests
  inject inputs. Adapter if names differ.
- **#93 default `F` / `6` read as unreliable** — unjudged grades are unset. They
  forbid `high` and still allow `mid`. `E` / `5` stay the judged weak grades.
- **Missing rule precision abstains today’s flag stories** — live precision comes
  from the spec 0019 fixture backtest. A missing persisted row is not `0`. A rule
  absent from that report omits the component and may still route `mid`.
- **Flag citations omit `document_id`** — the loader walks claim or flag subject
  `provenance_edges`. Force-low applies only when `document_id` or `extraction_id`
  cannot be resolved.
- **Thresholds feel arbitrary** — weakest-link min plus explicit high requirements.
  Constants live in one module. Raising `HIGH_MIN` is a later constant change, not a
  silent behaviour drift.
- **Contradiction hidden as abstain** — `contradict` always yields `mid` review
  unless a force-low rule already applied (ambiguous derivation or incomplete
  provenance).
- **Legacy `reliability_score` reused by mistake** — spec forbids it as an input.
- **Abstain read as a public verdict** — v1 stores an internal rationale only. Public
  copy is out of scope.
- **Queue order clash with #93** — `list_pending_reviews` stays FIFO. Band order
  lives on `list_pending_reviews_by_confidence_band`. Spec 0080 keeps its own
  Admiralty triage helper.
- **Narrative Stories path left unscored** — v1 names only `enqueue_story_for_review`.
  Narrative and enhancer enqueue stay on today’s path until a follow-up.

## 7. Open questions

None blocking. #93 and #89 may still choose storage names; #90 adapts at the loader.
Public “we could not verify” copy waits for a publication spec. Scoring for
`enqueue_narrative_for_review` waits for a follow-up. Human review remains
mandatory before any public claim.
