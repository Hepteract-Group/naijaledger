# Spec 0078 — LLM extraction / agent evaluation harness

- **Epic / Issue**: E8 / [#91 LLM extraction/agent evaluation harness](https://github.com/Hepteract-Group/naijaledger/issues/91)
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — live LLM eval stays env-gated; CI default is a stub judge with no network. The 1 Nov 2026 outsider comment on #91 is advice, not a product decision.

## 1. Problem

Pass-2 OCR already emits `inferred` extractions. Narrative and verification agents already draft cited stories (specs 0020–0022). Vision-LLM is a cost-gated no-op. Live match adjudication (#114) and news paraphrase (#255) are still unwired. Quality today is eyeballed.

Issue #91 asks for a harness that:

1. Traces LLM and agent calls (inputs, outputs, cost, latency).
2. Scores faithfulness: does an `inferred` extraction or a drafted claim match its cited source region?
3. Uses a **decorrelated** judge (different model family from the producer under test).
4. Runs on a fixed eval set in CI, with an optional nightly live pass, so regressions show up before publication.

This derives from `SYSTEM_DESIGN.md` §4.4 (extraction), §4.10 (agents; P3 human gate), and §5.4 (observability). Spec 0009 already requires provenance and `derivation` / `confidence`. Spec 0021 verification is structural citation hygiene only; it does not check that the cited region supports the claim text. Spec 0019 is the existing labelled-corpus pattern for regression gates.

A comment on #91 dated 1 Nov 2026 suggested a narrow yes/no judge, logging model family, and dual-model agreement from a SimpleQA post-hoc analysis. That comment is **advice**. This spec keeps the ticket’s decorrelated-judge requirement. It does **not** adopt dual-model agreement as a v1 gate.

## 2. Scope & non-scope

- **In scope**
  - A labelled fixture corpus of public-finance snippets (no observer / tipster PII).
  - Eval subjects: `inferred` / `ambiguous` extraction fields, and story-claim text against cited evidence.
  - A `FaithfulnessJudge` protocol with a **stub** default for CI (no network).
  - An optional **live** LLM judge behind env flags and keys. Missing keys skip; they do not fail default CI.
  - Decorrelation: a live judge whose model family equals the producer family is refused.
  - Call traces for producer and judge runs: redacted inputs, outputs, latency, token/cost when the provider returns them, model id, and model family.
  - A pytest gate and a CLI that print a JSON report.
  - A nightly workflow that runs the live path only when secrets and flags are present; otherwise skip.
  - Docs: this spec, `specs/README.md`, `.env.example`.
- **Out of scope**
  - Implementing live vision-LLM extraction (still the spec 0009 hook).
  - Wiring the live match adjudicator (#114) or the paraphrase job (#255). The harness can score those outputs later with the same contracts.
  - Claim-confidence scoring and publish/flag/abstain routing (#90).
  - Full E12.2 observability (#61): correlation IDs, `/metrics`, alerts. This spec only records eval-call traces.
  - Changing production `verify_story` (spec 0021) or the `review_decisions` gate (spec 0022).
  - Auto-publishing, writing `approve_publish`, or treating a judge verdict as a public claim.
  - Dual-model agreement as a pass/fail gate.
  - Live portal scrapes, Memgraph writes, `naijaledger_demo`, or enabling sources.
  - Implementing this spec in the spec PR.

## 3. Design

### 3.1 Invariants

```text
eval run → traces + faithfulness report
        → NEVER review_decisions.approve_publish
        → NEVER public API / stories publication
        → NEVER treat judge output as a verified fact
```

Human `review_decisions` remains the publication gate (P3). Eval scores are operator signals.

Default CI uses the stub judge. Live LLM eval is off unless env says otherwise.

### 3.2 Flow

```text
fixed corpus (gold labels)
  → load EvalCase
  → obtain subject output
       CI: fixture producer output, or local OCR / template narrative
       live (env-gated): optional live producer if that path exists and keys are set
  → record producer CallTrace
  → judge.faithfulness(subject, cited_region) → FaithfulnessVerdict
  → record judge CallTrace
  → score verdicts against gold
  → EvalReport (pass/fail vs floors)
```

Cited evidence is the fixture’s `cited_text` (page or region text). Current OCR blocks often have `region=None`; page-level `cited_text` is enough for v1. A later OCR bbox can tighten the region without changing the judge contract.

### 3.3 Faithfulness task (v1)

The judge answers one question:

> Does this cited region support this field or claim? `supported` | `not_supported` | `abstain`

Extraction subject: a field name plus claimed value (amount, party name, date) against `cited_text`.

Claim subject: claim text against the concatenated cited evidence for that claim.

`abstain` is for empty citation, empty claim, judge parse failure, or a decorrelation refusal. Abstain is not a silent pass.

Gold labels on the corpus are `supported` or `not_supported`. The stub judge is scored against those labels. A stub that always returns `supported` fails the false-support floor.

### 3.4 Stub judge (CI default)

Deterministic, no network:

- Normalise whitespace and case.
- Extraction: `supported` iff the normalised claimed value appears in `cited_text`.
- Claim: `supported` iff every required token listed on the case appears in `cited_text`. Tokens are fixture data, not inferred by an LLM.
- Empty citation or empty claim → `abstain`.

Family id: `stub`.

### 3.5 Live judge (env-gated)

Live eval runs only when **all** of these hold:

- `NAIJALEDGER_LIVE_EVAL=true`
- `NAIJALEDGER_EVAL_JUDGE=llm`
- a judge model id is set (`EVAL_JUDGE_MODEL`)
- a judge API key is set (`EVAL_JUDGE_API_KEY`, else `LLM_API_KEY`)

Otherwise the live path **skips** with a recorded reason. Default `make test` / PR CI never requires keys.

The live judge prompt contains only: the task sentence above, the field or claim, and `cited_text`. No credentials, no extra document dump, no observer PII.

Parse a structured verdict. API or parse failure → `abstain` plus error on the trace. Never invent `supported`.

Producer family and judge family are resolved from a pinned map of model-id prefix → family (`openai`, `anthropic`, `google`, `xai`, `local`, `tesseract`, `template`, `stub`, `unknown`). An `unknown` family on a live run fails closed for that case (`abstain` + error).

**Decorrelation rule:** if `judge_family == producer_family` and neither family is `stub`, refuse the live judge for that case. Record the refusal. Do not fall back to same-family grading.

OCR producer family is `tesseract`. Template narrative family is `template`. Those are already different from a hosted LLM judge.

### 3.6 Tracing

Every producer call and every judge call writes a `CallTrace`. v1 keeps traces in the eval report (JSON / JSONL). No new Postgres table in v1. Persistence and request-wide correlation IDs belong with #61.

Redact API keys and bearer tokens. Store `prompt_sha256` plus a truncated prompt preview (cap 500 characters) and a truncated output preview (cap 500 characters). Cost and token counts are null when the provider does not return them.

### 3.7 Corpus (v1)

Package module `naijaledger.eval.corpus` (same pattern as `naijaledger.anomaly.corpus`). Fixtures are synthetic public-finance text. No live fetch.

The corpus MUST include:

- ≥1 OCR / inferred extraction case whose gold is `supported`.
- ≥1 extraction case whose gold is `not_supported` (claimed value absent from `cited_text`).
- ≥1 story-claim case whose gold is `supported`.
- ≥1 story-claim case whose gold is `not_supported`.
- ≥1 case with empty citation (expected judge `abstain`; excluded from accuracy, counted in abstain stats).

Recorded vision-LLM or future live-producer outputs may appear as fixture `producer_output` so the harness can score them without calling a model.

### 3.8 Metrics and floors

```text
labelled = cases with gold in {supported, not_supported}
correct  = judge verdict == gold
accuracy = correct / |labelled|     # 1.0 if labelled is empty (must not happen in v1 corpus)
false_support = count(gold=not_supported AND verdict=supported) / count(gold=not_supported)
```

Engineering gates (a later review may raise them):

- Overall accuracy ≥ **0.80**
- False-support rate ≤ **0.10**
- Each subject kind (`extraction`, `claim`) with ≥1 labelled case has accuracy ≥ **0.50**

Empty-citation cases must `abstain`. They do not enter accuracy.

### 3.9 CI and nightly

- PR CI / `make test`: stub judge only. No secrets. Pytest asserts `report.passed`.
- Nightly workflow: if live eval is not fully configured, the job **succeeds** with skip. If live eval ran and floors fail, the job **fails**. Nightly failure does not unpublish anything.
- Explicit local live run (`NAIJALEDGER_LIVE_EVAL=true` with missing keys) exits non-zero. Silent skip is only for default CI and the unconfigured nightly job.

### 3.10 CLI

```text
naijaledger-extraction-eval [--json] [--live]
→ default: stub judge
→ --live: honour the live-eval env gate
→ exit 0 if the stub run passed, or if nightly/default CI skipped live eval because it was not configured
→ exit 1 if floors fail, or if `--live` was requested and keys/flags are missing
```

No DB required for the fixture corpus.

## 4. Data contracts / schemas

No new tables in v1.

```python
SubjectKind = Literal["extraction", "claim"]
VerdictLabel = Literal["supported", "not_supported", "abstain"]
GoldLabel = Literal["supported", "not_supported"]

class EvalCase(BaseModel):
    id: str
    subject_kind: SubjectKind
    producer_id: str                 # e.g. ocr, narrative, fixture
    producer_family: str
    field_name: str | None = None    # extraction
    claimed_value: str               # field value or claim text
    cited_text: str
    required_tokens: list[str] = []  # stub claim check
    gold: GoldLabel | None           # None ⇒ expect abstain (empty citation)
    producer_output: dict[str, Any] | None = None

class FaithfulnessVerdict(BaseModel):
    label: VerdictLabel
    rationale: str
    judge_id: str                    # stub | llm:<model>
    judge_family: str

class CallTrace(BaseModel):
    run_id: UUID
    case_id: str
    role: Literal["producer", "judge"]
    model_id: str
    model_family: str
    prompt_sha256: str
    prompt_preview: str              # ≤500 chars, secrets redacted
    output_preview: str              # ≤500 chars
    latency_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    error: str | None = None

class CaseResult(BaseModel):
    case_id: str
    gold: GoldLabel | None
    verdict: FaithfulnessVerdict
    traces: list[CallTrace]

class KindScore(BaseModel):
    subject_kind: SubjectKind | Literal["*"]
    labelled: int
    correct: int
    accuracy: float
    false_support_rate: float

class EvalReport(BaseModel):
    judge_id: str
    live: bool
    skipped: bool
    skip_reason: str | None
    cases: list[CaseResult]
    overall: KindScore
    by_kind: list[KindScore]
    abstain_ok: bool
    passed: bool
    min_accuracy: float
    max_false_support: float

class FaithfulnessJudge(Protocol):
    def judge(self, case: EvalCase) -> FaithfulnessVerdict: ...

def load_corpus() -> list[EvalCase]: ...
def resolve_family(model_id: str) -> str: ...
def run_eval(
    cases: list[EvalCase],
    judge: FaithfulnessJudge,
    *,
    live: bool = False,
) -> EvalReport: ...
```

Env (document in `.env.example`; placeholders only):

```text
NAIJALEDGER_LIVE_EVAL=false
NAIJALEDGER_EVAL_JUDGE=stub
EVAL_JUDGE_MODEL=
EVAL_JUDGE_API_KEY=
LLM_API_KEY=
LLM_MODEL=
```

`VISION_LLM_ENABLED` stays false by default (spec 0009). This harness does not turn it on.

## 5. Acceptance criteria (testable)

- [ ] `load_corpus` returns cases covering extraction and claim, including ≥1 `supported`, ≥1 `not_supported`, and ≥1 empty-citation case per the corpus rules in §3.7.
- [ ] Stub judge returns `supported` when the claimed extraction value appears in `cited_text`, and `not_supported` when it does not (unit tests).
- [ ] Stub judge returns `abstain` for empty `cited_text` or empty `claimed_value`.
- [ ] `run_eval` with the stub judge on the fixture corpus returns `passed=True` at the §3.8 floors.
- [ ] A deliberate false-support stub (always `supported`) fails the false-support floor.
- [ ] Default pytest / CI does not open a network LLM client (assert via stub default and no key requirement).
- [ ] Live judge path with `NAIJALEDGER_LIVE_EVAL` unset or false does not call a provider.
- [ ] Live judge path with flags on and keys missing: default CI skips; explicit `--live` exits non-zero.
- [ ] Live judge with the same family as the producer refuses and records `abstain` (unit test with fake families; no network).
- [ ] Live judge parse/API failure yields `abstain`, never `supported`.
- [ ] Each judged case writes producer and judge `CallTrace` rows with model id, family, latency, and redacted previews; API keys never appear in the report.
- [ ] `resolve_family` maps pinned prefixes; unknown live model id fails closed.
- [ ] CLI exits 0 on the stub corpus and prints JSON with `--json`.
- [ ] Harness writes no `review_decisions` row and does not call publication helpers.
- [ ] Nightly workflow skips successfully when live eval is not configured (workflow file + documented skip).
- [ ] `.env.example` documents the eval flags with placeholders only.

## 6. Risks & mitigations

- **Judge hallucination / self-grading** — live judge must be a different family; same-family is refused; parse failure abstains; stub is CI source of truth.
- **Cost and secret leak** — live eval off by default; keys only in env; traces redact secrets and cap previews.
- **PII in prompts** — corpus is synthetic public-finance text; live prompts send only `cited_text` and the claimed field/claim. Election observer data stays out of this corpus (spec 0009 PII note).
- **Stub too weak vs real documents** — v1 is a regression gate, like spec 0019. A later issue can add curated archived snippets after volume exists.
- **OCR `region=None`** — v1 cites page `cited_text`. Tight bboxes are a follow-up, not a blocker.
- **Nightly flake from provider outage** — provider errors abstain; floors apply only when the live run actually started. Unconfigured nightly skips.
- **Scope creep into #61 / #90 / #114 / #255** — this spec measures and traces eval calls only.

## 7. Open questions

None blocking.

Recorded as non-decisions / later work:

- The 1 Nov 2026 outsider comment is advice. Dual-model agreement is **not** a v1 gate. A later experiment may compare two families; that would be a new spec change, not an implicit adoption of the comment.
- Which hosted provider and key Wale provisions for live eval (same ops gap as #255). Live eval stays env-gated until then.
- Whether production traces later store full prompts. v1 eval reports keep hash + preview only. Full request-wide tracing is #61.
- Numeric floors are engineering defaults and may be raised after the first live nightly runs.
