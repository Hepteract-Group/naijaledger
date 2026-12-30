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
(#93) and cross-source agreement (#89) are **not** on `main` yet. This spec names the
input shapes it will consume from those tickets and does not wait for those specs to
merge. If a later #93 or #89 spec uses different column names, the implementation PR
for #90 adds a thin adapter; the scoring rules below stay the same.

## 2. Scope & non-scope

- **In scope**
  - A pure scorer: claim inputs → score, band, routing, and an auditable component
    breakdown.
  - Composite inputs: extraction `derivation` / `confidence` (spec 0009), Admiralty
    reliability and credibility (#93), cross-source agreement (#89), and the precision
    of the anomaly rule that raised the claim (spec 0019), when the claim is rule-backed.
  - Graduated routing: high → enqueue as eligible for the human gate; mid → enqueue and
    flag for closer review; low → abstain and do not assert.
  - Persist the latest score so the review queue can sort and show the breakdown.
  - Wire story enqueue (`enqueue_story_for_review`) so the story band is the worst claim.
  - Fail closed when a required input is missing.
- **Out of scope**
  - Writing Admiralty columns or scoring sources (#93).
  - Building the corroboration / contradiction framework (#89).
  - Changing `decide_review`, `approve_publish`, or `is_approved_for_publish` (spec 0022).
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
band. `inferred` routes to mid at best, unless a force-low rule in §3.5 already
applies. `ambiguous` routes to low.

### 3.2 What is scored

v1 scores a spec 0021 `Claim` on a `StoryDraft` (text + citations + optional
`source_flag_id`). The same scorer may later score another publishable subject if a
follow-up spec names that subject. Canonical table rows shown on Explore are not
re-labelled by this spec.

Story routing uses the **worst** claim:

| Claim bands on the story | Story band | Story routing |
| --- | --- | --- |
| every claim high | high | `eligible_after_gate` |
| no low, at least one mid | mid | `review` |
| any claim low, or zero claims | low | `abstain` |

Verification (spec 0021 / 0022) still runs first. A story that fails verification keeps
today’s `needs_more_evidence` path and is not scored into the pending publish queue.

### 3.3 Inputs and fail-closed defaults

The scorer is a pure function of a `ClaimScoreInput`. Loaders at the edge fill that
input from Postgres. Tests inject the input and do not need #93 or #89 tables.

| Input | Source | Missing / unknown |
| --- | --- | --- |
| `derivation`, `extraction_confidence` | spec 0009 on the cited extraction / provenance edge | treat as `ambiguous`, confidence `0` |
| `reliability` A–F | #93 source axis | leave unset; omit the component; forbid `high` |
| `credibility` 1–6 | #93 datum axis | leave unset; omit the component; forbid `high` |
| `agreement` | #89: `corroborate` \| `contradict` \| `insufficient` | treat as `unscored`; omit the component; forbid `high` |
| `rule_precision` | spec 0019 per-rule precision in `[0,1]` | if `source_flag_id` is set: treat as `0`; if the claim is not rule-backed: omit |
| `provenance_complete` | P2: `document_id` and `extraction_id`; page/region when the extraction recorded them | `false` |

Until #93 lands, live claims have no Admiralty codes, so the live scorer cannot emit
`high`. Until #89 lands, agreement is `unscored`, so the live scorer cannot emit
`high`. Those claims may still route `mid` / `review` when the remaining inputs clear
`MID_MIN`. That keeps today’s human queue usable and still blocks the high band.
Unit tests cover `high` with injected inputs.

An explicit Admiralty `F` or `6` is a judged “cannot be relied on / cannot be judged”
value. That is different from a missing code. `F` or `6` forces band `low`.

`sources.reliability_score` (0–1, spec 0001) is **not** an input. #90 waits for the
Admiralty axes in #93 rather than inventing a second mapping from that legacy number.

When a claim cites more than one source, use the **weakest** reliability and the
**weakest** credibility among those sources. Do not average.

### 3.4 Component scores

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

**Admiralty reliability** (#93): `A=1.00`, `B=0.85`, `C=0.70`, `D=0.50`, `E=0.30`, `F=0.00`.

**Admiralty credibility** (#93): `1=1.00`, `2=0.85`, `3=0.70`, `4=0.50`, `5=0.30`, `6=0.00`.

**Agreement** (#89):

| agreement | component |
| --- | --- |
| `corroborate` | `1.00` |
| `insufficient` | `0.55` |
| `unscored` | omit from the min; forbid `high` |
| `contradict` | omit from the min; routing is forced in §3.5 |

**Rule precision** (spec 0019): the measured per-rule precision, only when
`source_flag_id` is set. A rule with no measured precision scores `0`.

### 3.5 Composite, caps, and bands

```text
composite = min(applicable component scores)
```

Weakest link, not a weighted average. A perfect extraction cannot hide a weak
Admiralty code or a low rule precision. Contradictions and missing trust or agreement
are handled by the routing rules below, not by stuffing a fake low number into the
min. Every input is stored with its raw value, whether it entered the min, and a
rationale.

Force-low rules, applied first:

1. `derivation=ambiguous` → band `low`.
2. `provenance_complete=false` → band `low`.
3. reliability `F` or credibility `6` → band `low`.

If no force-low rule fired, map the composite to a candidate band, then apply caps:

| Candidate band | Composite | Routing if no cap changes it |
| --- | --- | --- |
| `high` | composite ≥ `HIGH_MIN` (default **0.80**) | `eligible_after_gate` |
| `mid` | composite ≥ `MID_MIN` (default **0.50**) and < `HIGH_MIN` | `review` |
| `low` | otherwise | `abstain` |

Caps, applied after the candidate band:

4. `agreement=contradict` → band `mid` (human must see the conflict). Never `high`.
5. `derivation=inferred` → band at most `mid`.
6. Missing reliability, missing credibility, or `agreement=unscored` → band at most
   `mid`.

If every component was omitted, composite is `0` and the band is `low`, unless step 4
already forced `mid` for a contradiction.

High also requires all of: `derivation=extracted`, reliability in `{A,B}`, credibility
in `{1,2}`, `agreement=corroborate`, `provenance_complete=true`, and — if rule-backed —
`rule_precision ≥ HIGH_MIN`. Those checks stay explicit so a later mapping change
cannot silently open the high band.

### 3.6 Queue behaviour

- **high / mid**, verification ok: `enqueue_review` pending, same as today. Copy the
  story score, band, routing, and claim breakdown into `review_decisions.meta`.
- **low**, verification ok: do **not** insert `pending`. Insert a decided
  `needs_more_evidence` row with `reviewer='system:claim_confidence'` and rationale
  `we could not verify`. Spec 0022 already allows `system:` for
  `needs_more_evidence`. This row is not a public claim.
- **verification failed**: keep spec 0022 (`system:verification`). Do not score into
  pending.
- `list_pending_reviews` order becomes: `mid` first, then `high`, then `created_at`
  ascending. Mid needs closer human attention. High is still gated.
- Scoring, routing, and enqueue never call `decide_review(..., approve_publish)`.

### 3.7 Abstain wording

The stored rationale token is `we could not verify`. This spec does not add public UI.
A later publication spec may show that sentence. It must not invent a figure, a party,
or a verdict to fill the gap.

## 4. Data contracts / schemas

### 4.1 Constants

```python
HIGH_MIN = 0.80
MID_MIN = 0.50
SCORER_VERSION = "0071.1"
```

### 4.2 Python (functional)

```python
Derivation = Literal["extracted", "inferred", "ambiguous"]
Reliability = Literal["A", "B", "C", "D", "E", "F"]
Credibility = Literal[1, 2, 3, 4, 5, 6]
Agreement = Literal["corroborate", "contradict", "insufficient", "unscored"]
Band = Literal["high", "mid", "low"]
Routing = Literal["eligible_after_gate", "review", "abstain"]

class ClaimScoreInput(BaseModel):
    claim_id: UUID
    derivation: Derivation
    extraction_confidence: float
    reliability: Reliability | None
    credibility: Credibility | None
    agreement: Agreement | None
    rule_precision: float | None  # required meaning only when source_flag_id is set
    source_flag_id: UUID | None
    provenance_complete: bool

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
    scorer_version: str

class StoryConfidence(BaseModel):
    composite: float  # minimum claim composite; 0 when there are no claims
    band: Band
    routing: Routing
    claims: list[ClaimConfidence]
    scorer_version: str

def score_claim(data: ClaimScoreInput) -> ClaimConfidence: ...
def score_story(claims: list[ClaimScoreInput]) -> StoryConfidence: ...
```

`score_story` returns the worst claim band and the per-claim list. Empty `claims` →
story band `low`, routing `abstain`. Story `composite` is not stored as an average;
the story row in `claim_scores` uses the minimum claim composite.

`score_claim` has no I/O. Persistence and enqueue live in a separate service module.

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
  scorer_version text not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (subject_type, subject_id)
)
```

Re-score updates the row in place. The `components` blob is the audit trail for that
latest score. History of every rescore is out of scope for v1.

CHECK: `band='high'` ⇒ `routing='eligible_after_gate'`; `band='mid'` ⇒
`routing='review'`; `band='low'` ⇒ `routing='abstain'`.

### 4.4 Consumed shapes (owned elsewhere)

This spec does not create these tables. It records the fields #90 will read.

**#93 (Admiralty)** — expected, names may be adapted:

- source reliability `A|B|C|D|E|F` plus a non-empty rationale
- datum credibility `1|2|3|4|5|6` plus a non-empty rationale

**#89 (agreement)** — expected, names may be adapted:

- `agreement`: `corroborate|contradict|insufficient`
- which sources agreed or disagreed, magnitude, provenance on each side

**spec 0019**:

- `BacktestReport.by_rule[].precision` for the flag’s `rule`

## 5. Acceptance criteria (testable)

- [ ] `score_claim` is pure: same input yields the same `ClaimConfidence`; no DB,
      network, or Memgraph call.
- [ ] An injected input with `extracted`, reliability `A`, credibility `1`,
      `corroborate`, complete provenance, and no flag scores `high` /
      `eligible_after_gate`, composite ≥ `0.80`.
- [ ] The same strong input with `derivation=inferred` never scores `high` (cap at
      `mid` or `low`).
- [ ] `derivation=ambiguous` always scores `low` / `abstain`.
- [ ] `agreement=contradict` with otherwise strong inputs scores `mid` / `review`,
      never `high` and never `low` from the contradiction alone.
- [ ] Missing reliability, missing credibility, or `agreement=unscored` cannot score
      `high`. With otherwise strong remaining inputs the band is `mid`.
- [ ] Reliability `F`, credibility `6`, or `provenance_complete=false` scores `low`.
- [ ] A rule-backed claim with `rule_precision=0.40` cannot score `high`.
- [ ] A claim with no `source_flag_id` ignores `rule_precision` (component omitted).
- [ ] Composite equals the minimum of components with `included_in_min=true`.
      Contradict, unscored agreement, and missing Admiralty codes have
      `included_in_min=false`.
- [ ] Every component row stores `name`, `raw`, `included_in_min`, and a non-empty
      `rationale`. `score` is null only when `included_in_min` is false.
- [ ] `score_story` with one `low` claim and two `high` claims returns story band
      `low`. Empty claims return `low`.
- [ ] Migration creates `claim_scores` with the CHECKs and unique subject key.
- [ ] Verified story, all claims high or mid: `enqueue_story_for_review` still inserts
      `pending`; `meta` contains band, routing, and claim scores.
- [ ] Verified story, any claim low: no `pending` row; a `needs_more_evidence` row
      exists with `reviewer='system:claim_confidence'` and rationale
      `we could not verify`.
- [ ] Scoring and routing never insert `approve_publish`. `is_approved_for_publish`
      stays false until a human `approve_publish`.
- [ ] `decide_review(..., approve_publish)` still rejects `agent:` and `system:`
      reviewers (spec 0022 regression).
- [ ] `list_pending_reviews` returns mid-band pending stories before high-band ones.
- [ ] Failed verification still records `system:verification` and does not enter
      pending via the scorer.

## 6. Risks & mitigations

- **Score treated as publication** — routing names say `eligible_after_gate`, not
  `publish`. Tests forbid scorer writes of `approve_publish`. Docs and review meta
  repeat P3.
- **#93 / #89 not merged** — live high band stays closed. Missing trust or agreement
  routes to mid review, so the existing queue still receives verified stories. Tests
  inject inputs. Adapter if names differ.
- **Thresholds feel arbitrary** — weakest-link min plus explicit high requirements.
  Constants live in one module. Raising `HIGH_MIN` is a later constant change, not a
  silent behaviour drift.
- **Contradiction hidden as abstain** — `contradict` forces mid review so a human sees
  the conflict, unless a force-low rule already applies (ambiguous, missing
  provenance, or Admiralty `F` / `6`).
- **Legacy `reliability_score` reused by mistake** — spec forbids it as an input.
- **Abstain read as a public verdict** — v1 stores an internal rationale only. Public
  copy is out of scope.
- **Queue starvation of high-band items** — mid sorts first; high remains in the same
  pending list. A later admin UI (#102) can add filters.

## 7. Open questions

None blocking. #93 and #89 may still choose storage names; #90 adapts at the loader.
Public “we could not verify” copy waits for a publication spec. Human review remains
mandatory before any public claim.
