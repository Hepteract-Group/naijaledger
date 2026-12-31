# Spec 0077 — Cross-source contradiction and corroboration framework

- **Epic / Issue**: E7 / #89
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — v1 keys, tolerances, flag rules, and the election reuse
  path are set below. Admiralty scores stay on #93. Claim-confidence thresholds stay on #90.

## 1. Problem

The anomaly engine can flag `budget_payment_mismatch` (spec 0018 / #41), which is one
hard-coded finance rule. The election design sketches `result_crosschecks` for EC8A vs
IReV vs collation (`data-model.md`, ROADMAP E11.1 / #55, E11.4 / #58). Public finance has
no general primitive for "the same claim, asserted by more than one source: corroborate,
or flag a contradiction."

Some canonical loaders already overwrite. `upsert_budget_line` updates `allocated_amount`
on the natural key. `_upsert_award` updates `value_amount` on the legacy identity path,
and a later live upsert can replace an earlier figure. On the OCP path,
`_pick_value(..., protect=True)` keeps the live figure when an archive reload arrives;
that protect case does not remove the need to keep both publishers' numbers. After an
overwrite path lands a second source, the first source's figure is gone from the
canonical row. Provenance edges still point at documents, but the competing numbers
are not kept as comparable assertions.

This spec defines that primitive for finance and elections, writes evidence into `flags`
(#40 / spec 0017), and leaves publication behind the human `review_decisions` gate (P3).
It derives from `SYSTEM_DESIGN.md` §4.9 (flags with evidence, never verdicts) and §4.13
(election cross-checks). Claim-confidence scoring (#90) consumes the agreement outputs
defined here. Source reliability and datum credibility stay on #93 (Admiralty Code
reliability A–F and credibility 1–6). This spec cites #93 by issue number and does not
wait for that spec to merge.

## 2. Scope & non-scope

- **In scope**
  - Persist per-source **claim assertions** so a later upsert cannot erase a competing figure.
  - A pure compare function: same `claim_key` + ≥2 independent assertions → `corroborate`,
    `contradict`, or `insufficient`. This spec defines those three `agreement` tokens
    for #90 to consume. Spec 0071 on open PR #383 already lists the same tokens.
  - Named finance **consistency** predicates across related claims: award vs contract,
    contract vs sum of linked payments, budget line vs agency-year payments.
  - Persist `claim_crosschecks` rows with agreeing/disagreeing sources, magnitude, and
    provenance ids.
  - Emit `flags` evidence for contradictions and consistency failures. Extend `ck_flags_rule`.
  - Record the budget-vs-payment comparison as a crosscheck row. Keep the existing
    `budget_payment_mismatch` flag rule as the only flag writer for that comparison in v1.
  - Election adapter: writes `claim_assertions` and `claim_crosschecks`. When
    `result_crosschecks` has the spec 0073 `check_kind` / `party_code` keys, #58 writes
    channel-compare values and `status`. If a #58 row exists, this adapter attaches
    claim-crosscheck ids, magnitudes, and provenance on `discrepancy` and does not
    replace a #58 `mismatch`. The adapter may write the `data-model.md` rollup only
    while those 0073 keys are absent. Inequality and `overvote` stay on #58.
    Do not add a second election discrepancy store.
  - Loader hooks for the v1 finance claim fields listed in §3.4.
  - Idempotent runner. Isolated test database only.
- **Out of scope**
  - Admiralty A–F / 1–6 scoring (#93).
  - Composite claim-confidence and publish / flag / abstain thresholds (#90).
  - Election schema, INEC seed, OCR, inequality rules `votes ≤ accredited ≤ registered`,
    and observer sampling (#55, #57, #58, #59). Inequality and `overvote` stay on #58.
  - Changing `budget_payment_mismatch` thresholds or deleting that rule.
  - Portal HTML ↔ DB amount integrity (`amount_crosscheck`); that checks ingest fidelity,
    not two independent publishers.
  - Public API, UI, stories, or auto-publish.
  - Memgraph reads or writes. Live `naijaledger_demo` writes.
  - Fuzzy claim matching or new entity resolution. Missing join keys skip the compare.

## 3. Design

### 3.1 Invariant

A crosscheck is a recorded comparison. A flag is a hypothesis. Neither is a published
claim. `status=corroborate` does not enqueue or approve `review_decisions`. Humans still
gate every public fact.

### 3.2 Why assertions exist

Do not compare only the surviving canonical column. History rows stay.

Finance compare uses the latest assertion per `source_id` for a `claim_key`.
Independence for finance matches the #93 draft rule, cited here so the two specs can
land in either order: two finance assertions are independent only when they have
distinct registry `source_id` values **and** distinct document `sha256` values. Two
documents from the same registry source are one source. The same bytes mirrored at a
second URL are not independent. A re-fetch of the same source updates that source's
latest assertion; it does not create a second independent vote.

Official election channels are different. `ec8a_photo`, `irev`, and `collation` are
channel identities, not registry sources. IReV and collation are both INEC
publications and may share one `sources` row. For those channels, two assertions are
independent when they have distinct channel values **and** distinct document `sha256`
values, even when `documents.source_id` is the same INEC row. Election compare uses
the latest assertion per channel, not per `source_id`. Two sheets from the same
channel remain one channel.

### 3.3 Run flow

```text
loader writes canonical row + provenance_edge
  → record_claim_assertion(...)          # same transaction as the load
run_claim_crosschecks(connection)
  → group latest assertions by claim_key
  → compare_assertions(...)              # pure
  → run named consistency predicates     # pure over canonical snapshots
  → upsert claim_crosschecks
  → project election rows into result_crosschecks when that table exists
  → upsert flags for contradict / failed consistency
     (skip a new flag when budget_payment_mismatch already covers the same subject)
```

`compare_assertions` takes no connection. The runner is the only writer.

### 3.4 v1 claim keys (same claim, N sources)

Skip the key when a required join field is null. Do not invent an OCID, payment identity,
or agency match.

| claim_key pattern | Value | Join that must exist |
| --- | --- | --- |
| `award:{ocid}:{ocds_award_id}:value_amount` | kobo integer | `tenders.ocid` and `awards.meta.ocds_award_id` |
| `contract:{ocid}:{ocds_award_id}:value_amount` | kobo integer | contract linked to that award |
| `budget_line:{jurisdiction}:{fiscal_year}:{agency_id}:{code}:{field}` | kobo integer | canonical natural key; `field` ∈ `allocated_amount`, `revised_amount`, `released_amount`, `utilised_amount` |
| `election:{election_id}:pu:{polling_unit_id}:party:{party_code}:votes` | integer votes | election tables from #55 |

Budget-line rows with `meta.document_role=comparison` (spec 0066) still emit assertions
against the same natural key, for history. Same-claim budget compare, and
`budget_payment_sum` subjects, use only lines with explicit `status=active` and
`document_role=authoritative`, matching the live `budget_payment_mismatch` loader.
Unmarked rows are not included. A comparison-role figure is not a second publisher
of the canonical Act claim.

Payments: v1 has no cross-source payment identity (`source_ref` is unique per feed).
Payments enter consistency predicates only.

Election observer N-way sampling and the "minimum 3 independent captures" rule stay on
#59. Official-channel compare uses the three `polling_unit_results.source` values
`ec8a_photo`, `irev`, and `collation`.

### 3.5 Compare rules

For numeric claims, two values **agree** when they are equal in the stored unit (kobo or
votes). No relative band in v1. Ingest is responsible for unit conversion (portal
`amount_crosscheck` already requires exact kobo after `amount_to_kobo`).

| Condition | crosscheck `status` |
| --- | --- |
| Fewer than 2 independent assertions with a non-null value | `insufficient` |
| ≥2 independent assertions and every pair agrees | `corroborate` |
| ≥2 independent assertions and any pair disagrees | `contradict` |
| Mixed `currency` on money claims | `insufficient` (do not convert FX) |
| Election: EC8A and/or collation present, IReV absent | still compare present channels; election projection may set `missing_irev` (§3.8) |

`magnitude_abs` = max pairwise absolute difference among latest independent values.
`magnitude_rel` = `magnitude_abs / max(abs(values))`, or `0` when the max is 0.

Null values are not assertions.

### 3.6 Consistency predicates (related claims)

These are not the same field. They write `claim_crosschecks.kind=consistency`.

| predicate_id | Subjects | Fail when | Flag |
| --- | --- | --- | --- |
| `award_contract_value` | award + linked contract, same currency | both values set and not equal | `cross_source_inconsistency` on the `contract` |
| `contract_payments_sum` | contract + payments with that `contract_id` | sum(payments.amount) > contract.value_amount | `cross_source_inconsistency` on the `contract` |
| `budget_payment_sum` | authoritative active `budget_line` + NGN payments for same `agency_id` and `paid_at` year | same test as spec 0018 `budget_payment_mismatch` (10% over utilised, else allocated) | **no new flag**; keep `budget_payment_mismatch` |

Under-spend is not a v1 consistency failure. Missing contract value or missing award link
skips the predicate.

### 3.7 Flags

Add two rule ids: `cross_source_contradiction`, `cross_source_inconsistency`.

- Same-claim `contradict` → one open flag, rule `cross_source_contradiction`,
  subject = the canonical finance row when one exists (`award` / `contract` /
  `budget_line`), else `claim_crosscheck` with `subject_id=claim_crosschecks.id`.
- Consistency fail (except `budget_payment_sum`) → `cross_source_inconsistency`.
- Severity: `high` when `magnitude_rel ≥ 0.10` or the predicate is a sum overflow;
  otherwise `medium`.
- Evidence always includes `summary` plus the payload in §4.3.
- Reuse spec 0017 sticky dismiss / confirm behaviour.
- Do not insert `review_decisions`.

A `corroborate` result writes a `claim_crosschecks` row and **does not** open a flag.

### 3.8 Election reuse of `result_crosschecks`

`result_crosschecks` is not on `main` yet. #55 owns that table. This spec does not create it.

When `result_crosschecks` has the spec 0073 `check_kind` / `party_code` keys, #58
writes channel-compare values and `status`. This adapter writes `claim_assertions`
and `claim_crosschecks`. If a #58 channel row already exists, the adapter attaches
claim-crosscheck ids, magnitudes, and provenance on `discrepancy` and does not
replace a #58 `mismatch`. Inequality results and `overvote` stay on #58. The
adapter does not invent inequality rules and does not change `overvote`.

The adapter may write the `data-model.md` rollup only while those 0073 keys are
absent. On that rollup path, the adapter writes channel columns, `discrepancy`,
and mapped `status`, and leaves any existing `overvote` unchanged.

When the table exists, the election adapter:

1. Build vote assertions from election result rows (one latest row per channel +
   `party_code`). Channel identity is `polling_unit_results.source` on the
   `data-model.md` sketch. If spec 0073 has landed, read channel identity from
   `polling_unit_result_sheets.source` instead.
2. Run `compare_assertions` per party, using the election-channel independence rule
   in §3.2.
3. If `result_crosschecks` has `check_kind` / `party_code` (unmerged spec 0073),
   do not write channel-compare values or `status`. If #58 already wrote a row for
   `ec8a_vs_irev`, `ec8a_vs_collation`, or `irev_vs_collation` (per `party_code`),
   attach claim-crosscheck ids, magnitudes, and provenance on that row's
   `discrepancy`. Do not insert a duplicate 0073 row. Otherwise, while those 0073
   keys are absent, upsert **one** rollup row per
   `(polling_unit_id, election_id)` using the sketched columns: `ec8a_value`,
   `irev_value`, `collation_value`, `overvote`, `discrepancy`, `status`.
4. On the rollup path, channel columns store the vote total across parties for that
   channel when every party row for that channel is present; otherwise null.
5. `discrepancy` holds per-party crosscheck ids, magnitudes, and provenance.
6. On the rollup path, map status:
   - any party `contradict` → `mismatch`
   - else IReV missing and at least one other channel present → `missing_irev`
   - else every compared party `corroborate` → `match`
   - else `under_review` only if a human set it; the runner does not auto-clear
     `under_review`
   On the 0073 path, leave #58 `status` unchanged.

This spec does not wait for 0073 to merge. The 0073 branch is an adapter rule, not a
schema this PR creates.

If `result_crosschecks` is absent, the runner skips the election adapter and still
runs finance compares. Implementation tests for the mapper use an in-memory fixture
shaped like `data-model.md`; they do not require #55 to have merged.

A finance `claim_crosschecks` row is the general N-way record. Election projection
**reuses** `result_crosschecks` as the PU rollup the election module already named.
Do not duplicate that rollup into a second election table.

### 3.9 Downstream consumers (names only)

#90 reads, per claim. This spec defines the tokens; spec 0071 on PR #383 already
named the same `agreement` values:

- `agreement`: `corroborate` \| `contradict` \| `insufficient`
- which sources agreed or disagreed, `magnitude_abs` / `magnitude_rel`, provenance
  on each assertion
- `independent_source_count`, `agreeing_source_count`, `crosscheck_id`

`under_review` maps to `insufficient` for #90 until a human clears it.

#93 owns Admiralty writes. When #93 tables exist, a later implementation may call
`record_datum_credibility` using #93's rubric. This runner does not invent A–F or
1–6 grades and does not read `sources.reliability_score`.

### 3.10 Loader hooks (implementation)

Call `record_claim_assertion` in the same transaction as the canonical write, from:

- `_upsert_award` on the OCDS / OCP / HTML award load paths
- the contract upsert on those same load paths
- `budget_load.upsert_budget_line` for each non-null amount field
- election result load, once #55 exists

Each assertion stores `document_id`, `extraction_id`, `provenance_edge_id` when known.
An assertion without a document id is rejected.

## 4. Data contracts / schemas

### 4.1 `claim_assertions`

```text
claim_assertions(
  id uuid pk,
  claim_key text not null,
  field text not null,
  value_numeric bigint null,          -- kobo or votes
  value_text text null,               -- unused in v1; reserved
  currency text null,
  source_id uuid not null REFERENCES sources(id),
  document_id uuid not null REFERENCES documents(id),
  extraction_id uuid null REFERENCES extractions(id),
  provenance_edge_id uuid null REFERENCES provenance_edges(id),
  subject_type text null,             -- award|contract|budget_line|polling_unit_result
  subject_id uuid null,
  channel text null,                  -- election: ec8a_photo|irev|collation
  asserted_at timestamptz not null,
  meta jsonb null,
  created_at, updated_at
)
CREATE INDEX ix_claim_assertions_key ON claim_assertions (claim_key, source_id, asserted_at DESC);
```

No hard delete. Finance compare uses the latest row per `(claim_key, source_id)`.
Election channel compare uses the latest row per `(claim_key, channel)`.

### 4.2 `claim_crosschecks`

```text
claim_crosschecks(
  id uuid pk,
  claim_key text not null,
  kind text not null CHECK (kind IN ('same_claim', 'consistency')),
  predicate_id text null,             -- set when kind=consistency
  status text not null CHECK (status IN (
    'corroborate', 'contradict', 'insufficient', 'under_review'
  )),
  independent_source_count int not null,
  agreeing_source_count int not null,
  magnitude_abs bigint null,
  magnitude_rel numeric(12,6) null,
  unit text not null,                 -- kobo|votes
  evidence jsonb not null CHECK (evidence ? 'summary'),
  subject_type text null,
  subject_id uuid null,
  created_at, updated_at
)
CREATE UNIQUE INDEX uq_claim_crosschecks_key_kind
  ON claim_crosschecks (claim_key, kind, COALESCE(predicate_id, ''));
```

### 4.3 Flag evidence payload

```json
{
  "summary": "Award value differs across 2 sources by 150000 kobo",
  "crosscheck_id": "…",
  "claim_key": "award:ocds-…:1:value_amount",
  "kind": "same_claim",
  "status": "contradict",
  "agreement": "contradict",
  "independent_source_count": 2,
  "agreeing_source_count": 0,
  "magnitude_abs": 150000,
  "magnitude_rel": 0.03,
  "unit": "kobo",
  "sources_agree": [],
  "sources_disagree": ["…", "…"],
  "assertions": [
    {
      "source_id": "…",
      "document_id": "…",
      "value": 5000000,
      "provenance_edge_id": "…",
      "derivation": "extracted",
      "confidence": 1.0
    }
  ]
}
```

`derivation` and `confidence` are copied from the provenance edge when present (spec 0009).
They are not recomputed.

### 4.4 Python

```python
class ClaimAssertion(BaseModel):
    claim_key: str
    field: str
    value_numeric: int | None
    currency: str | None
    source_id: UUID
    document_id: UUID
    document_sha256: str
    extraction_id: UUID | None = None
    provenance_edge_id: UUID | None = None
    subject_type: str | None = None
    subject_id: UUID | None = None
    channel: str | None = None
    asserted_at: datetime
    derivation: str | None = None
    confidence: float | None = None

class CrosscheckResult(BaseModel):
    claim_key: str
    kind: Literal["same_claim", "consistency"]
    predicate_id: str | None
    status: Literal["corroborate", "contradict", "insufficient", "under_review"]
    independent_source_count: int
    agreeing_source_count: int
    magnitude_abs: int | None
    magnitude_rel: float | None
    unit: Literal["kobo", "votes"]
    evidence: dict[str, Any]

def compare_assertions(
    claim_key: str,
    assertions: Sequence[ClaimAssertion],
    *,
    unit: Literal["kobo", "votes"],
) -> CrosscheckResult: ...

def record_claim_assertion(connection: Connection, assertion: ClaimAssertion) -> UUID: ...

def run_claim_crosschecks(connection: Connection) -> CrosscheckRunResult: ...

def project_result_crosschecks(
    connection: Connection,
    *,
    election_id: UUID,
) -> int: ...
```

`project_result_crosschecks` returns 0 and writes nothing when `result_crosschecks`
is missing.

### 4.5 `flags.rule` CHECK

Extend `ck_flags_rule` to include `cross_source_contradiction` and
`cross_source_inconsistency`. Leave existing ids unchanged.

## 5. Acceptance criteria (testable)

- [ ] Migration creates `claim_assertions` and `claim_crosschecks` with the CHECKs and
      unique index in §4. Isolated test DB only.
- [ ] `record_claim_assertion` rejects a row with null `document_id`.
- [ ] `_upsert_award` persists a `claim_assertions` row in the same transaction as the
      award write.
- [ ] The contract upsert on the OCDS / OCP / HTML load paths persists a
      `claim_assertions` row in the same transaction as the contract write.
- [ ] `upsert_budget_line` persists a `claim_assertions` row for each non-null amount
      field in the same transaction as the budget-line write.
- [ ] A rolled-back finance load leaves no `claim_assertions` row.
- [ ] Two loads of the same award key from two `source_id`s keep two latest assertions
      after the canonical `awards.value_amount` has been overwritten.
- [ ] `compare_assertions` returns `corroborate` when two independent sources assert the
      same kobo value; `contradict` when they differ by 1 kobo; `insufficient` with one
      source.
- [ ] Same `source_id`, two documents, different values: still one independent source
      (latest value); status `insufficient` if no other source exists.
- [ ] Two `source_id`s that share the same document `sha256` are not independent;
      status stays `insufficient`.
- [ ] IReV and collation from one INEC `source_id`, different document `sha256`, party
      votes 100 vs 99 → same-claim `contradict` and mapper `mismatch`.
- [ ] A comparison-role budget row with a different `allocated_amount` does not by
      itself make the authoritative active claim `contradict`.
- [ ] Mixed currency → `insufficient`, no flag.
- [ ] Same-claim `contradict` upserts one open `flags` row with rule
      `cross_source_contradiction` and evidence containing `summary`, `agreement`,
      `sources_disagree`, `magnitude_abs`, and assertion `document_id`s.
- [ ] Same-claim `corroborate` writes `claim_crosschecks` and inserts **zero** flags.
- [ ] `award_contract_value` mismatch flags `cross_source_inconsistency` on the contract.
- [ ] `contract_payments_sum` overflow flags `cross_source_inconsistency`; under-sum does not.
- [ ] `budget_payment_sum` writes a consistency crosscheck and does **not** insert
      `cross_source_inconsistency`; existing `budget_payment_mismatch` behaviour is unchanged.
- [ ] Sticky dismiss: after `dismiss_flag`, re-running the crosscheck runner does not
      reopen the same `(rule, subject_type, subject_id)`.
- [ ] Runner inserts zero `review_decisions` rows.
- [ ] Election mapper: agreeing EC8A and collation with IReV absent maps to
      `missing_irev`; any party vote `contradict` maps to `mismatch`; full agreement maps
      to `match`. Per-party detail is in `discrepancy`. No second election discrepancy table.
- [ ] When `result_crosschecks` has `check_kind` / `party_code`, the adapter writes
      `claim_assertions` / `claim_crosschecks` and reads channel identity from
      `polling_unit_result_sheets.source`. It does not write channel-compare values
      or `status`. If a #58 row exists for `ec8a_vs_irev`, `ec8a_vs_collation`, or
      `irev_vs_collation` per `party_code`, the adapter attaches claim-crosscheck
      ids, magnitudes, and provenance on `discrepancy` and does not replace a #58
      `mismatch`.
- [ ] While those 0073 keys are absent, the adapter may write the `data-model.md`
      rollup. It does not write inequality results or change an existing `overvote`
      value.
- [ ] When `result_crosschecks` is absent, `project_result_crosschecks` is a no-op and
      finance compares still run.
- [ ] Inserting the new rule ids succeeds; an unknown rule id still fails `ck_flags_rule`.

## 6. Risks & mitigations

- **Canonical overwrite hides conflict** — assertions are written in the load transaction;
  compare never trusts the surviving column alone.
- **False joins** — skip when OCID / `ocds_award_id` / budget natural key is missing.
- **Duplicate budget flags** — budget-vs-payment stays on `budget_payment_mismatch`.
- **Election schema lag** — adapter no-ops until #55 lands; mapper tests use fixtures.
- **Shared INEC source_id** — official channels stay independent by channel + `sha256`.
- **Two writers of `result_crosschecks`** — on the 0073 keys path, #58 writes
  channel-compare values and `status`; this adapter attaches `discrepancy`. The
  adapter writes the `data-model.md` rollup only while those keys are absent.
  #58 writes inequality / `overvote`.
- **#93 / #90 field drift** — this spec defines `agreement` tokens and publishes
  agreement counts; #93 and #90 own scores and thresholds.
- **Bill vs Act budget rows** — comparison-role assertions are kept for history and
  excluded from same-claim compare.
- **Flag CHECK churn** — one migration adds two rule ids.
- **PII in election observer refs** — assertions store `source_id` and document ids, not
  raw observer identity (`observer_ref` stays hashed per `data-model.md`).

## 7. Open questions

None blocking.

Follow-ups, not this ticket: migrate `budget_payment_mismatch` onto the consistency
runner; payment-level cross-source identity; #90 scoring weights; #93 credibility from
`agreeing_source_count`; public flag views.
