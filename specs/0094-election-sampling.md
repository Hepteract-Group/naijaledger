# Spec 0094 — Statistical sampling and N-way corroboration (E11.5)

- **Epic / Issue**: E11.5 / #59 (part of #11)
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — the 7 Jul 2026 comment on #59 records YIAGA-style statistical sampling as the backbone, a minimum of **3** independent captures for flagged PU results, the NaijaLedger polling-unit list as the sample frame, and human review always for election discrepancies. Live `target_n` is an operator input stored on the draw. This spec does not invent a national sample size.

This spec PR adds this file only. It does not implement the draw, corroboration, review enqueue, or a live election run. It does not edit `specs/README.md`.

## 1. Problem

E11 can seed polling units, capture EC8A photos, OCR figures, and write cross-checks, and still lack a credible results backbone. Census-scale crowd capture is easy to game. A convenience set of polling units is not a check on an announced contest total. `SYSTEM_DESIGN.md` §4.13 and §9 name the mitigation: statistically representative sampling in the YIAGA “Watching the Vote” style, plus N-way corroboration, with crowd capture layered on later.

Issue #59 is that backbone. Spec 0073 (PR #391, `specs/0073-election-schema-inec-pu-seed.md`) already named the election store this story must reuse: `elections`, `polling_units`, `polling_unit_result_sheets`, `polling_unit_results`, `result_crosschecks`. Sampling reads `polling_units.id`, `polling_units.inec_code`, and `polling_units.state_code`. Cross-check rows live on `result_crosschecks` as 0073 defines them. A later #58 spec may add cross-check detail. This spec does not wait for that merge, and it does not invent a parallel discrepancy table.

Derives from `SYSTEM_DESIGN.md` §4.13, §9 (Sybil / fake reports), P3 (human gate), ROADMAP E11.5, and the 7 Jul 2026 decision on #59.

## 2. Scope & non-scope

- **In scope** (the later implementation PR that satisfies this spec)
  - Freeze a sample frame from live `polling_units` rows for one `elections.id`.
  - Draw a stratified random sample keyed by `polling_units.id`, with `inec_code` and `state_code` snapshotted at draw time.
  - Persist the draw so the same seed and frame reproduce the same units, using the pinned shuffle in §3.5.
  - Count independent `ec8a_photo` captures per `(polling_unit_id, election_id)`.
  - Require **K=3** independent captures before a flagged PU result counts as corroborated.
  - Read `result_crosschecks` rows for that election. Treat every election discrepancy as a human-review item.
  - Enqueue `review_decisions` as `pending` for discrepancies and for any sample estimate. Never write `approve_publish` from this path.
  - Re-run the corroboration pass when `result_crosschecks` rows are inserted or changed.
  - Fixture tests on an isolated database. No row cap on the frame once the geography is in scope.
- **Out of scope**
  - Implementing this spec in the spec PR.
  - Election schema and INEC seed (#55 / spec 0073), capture app (#56), OCR (#57), and the cross-check writer (#58). This story reads those tables. It does not replace them.
  - Inventing table or column names that 0073 already reserved. Parallel names such as `pu_results`, `ec8a_rows`, `observer_captures`, or a second discrepancy store are out of contract.
  - Choosing a live YIAGA-scale `target_n` for a national contest. That number is stored on the draw when an operator runs it.
  - Observer accreditation workflow, capture-app UX, and OCR.
  - Public API, public UI, stories, or any published estimate.
  - Auto-publish of a match, a corroborated discrepancy, a sample estimate, or a contest total.
  - Live Memgraph write. Writing `naijaledger_demo`.
  - National frame beyond the geographies already seeded on `polling_units`.
  - Census-scale crowd capture as the backbone. Crowd sheets may exist; they do not replace the sample.

## 3. Design

### 3.1 Decisions already recorded (7 Jul 2026)

| Decision | Contract |
| --- | --- |
| Methodology | YIAGA-style statistical sampling is the backbone. |
| Corroboration | Minimum **3** independent captures for flagged PU results. Constant `K = 3`. |
| Sample frame | NaijaLedger `polling_units` (data-backed). Not a third-party list. |
| Publication | Human review always for election discrepancies. No auto-publish. |

Pilot geography stays the 0073 seed: Lagos `LA`, Anambra `AN`, FCT `FC`, Kano `KN`, until a later seed widens `polling_units`.

### 3.2 Reuse 0073 names

Later writers already have a contract in spec 0073 §3.7 and §4.8. This spec follows it.

| This story | Reads | Writes |
| --- | --- | --- |
| Frame and draw | `polling_units.id`, `polling_units.inec_code`, `polling_units.state_code`, plus `lga_code`, `registered_voters`, and `seed_document_id` for allocation and provenance; `elections.id`, `elections.jurisdiction`, `elections.state_code` | `election_samples`, `election_sample_units` |
| Captures | `polling_unit_result_sheets` (`source`, `document_id`, `observer_ref`, `capture_path`, `on_device_sha256`, `status`, `retracted_at`) | nothing on the sheet tables |
| Figures | `polling_unit_results` (`sheet_id`, `party_code`, `votes`) | nothing on the vote tables |
| Discrepancies | `result_crosschecks` (`id`, `polling_unit_id`, `election_id`, `check_kind`, `party_code`, `ec8a_value`, `irev_value`, `collation_value`, `overvote`, `discrepancy`, `status`) | `review_decisions` pending rows only |

Sampling may add its own sample tables, as 0073 §3.7 already allowed. Those tables are keyed by `polling_units.id`. They are not a second copy of results or cross-checks.

If `result_crosschecks` is empty because #58 has not written rows yet, the draw and the K=3 count still run. Discrepancy enqueue runs when rows exist. A later insert or status change on `result_crosschecks` must still enqueue the pending review in §3.7. Implementation tests insert fixture `result_crosschecks` rows in the 0073 shape. They do not wait for a #58 spec to merge.

### 3.3 Flow

```text
elections row + live polling_units
  → freeze frame (polling_units.id, inec_code, state_code, …)
  → allocate target_n across LGA strata
  → draw election_sample_units (deterministic given seed)
  → count independent ec8a_photo captures per PU
  → flagged PU: corroborated only when independent_capture_count >= 3
  → read result_crosschecks for the election
  → discrepancy? enqueue review_decisions pending
  → sample estimate, if computed, also enqueue pending
  → never approve_publish
```

Public claims stay behind `review_decisions.approve_publish` (spec 0022). A `match` on `result_crosschecks` is not a publication. A corroborated K=3 result is not a publication.

### 3.4 Sample frame

The frame for one sample is the set of `polling_units` rows that:

1. have `retracted_at IS NULL`
2. belong to the contest geography:
   - `elections.jurisdiction = 'federal'`: every live PU in the current seed. v1 seed `state_code IN ('LA','AN','FC','KN')`.
   - `elections.jurisdiction = 'state'`: live PUs whose `state_code` equals `elections.state_code`. A null `elections.state_code` on a state contest fails closed.
3. have a parseable `inec_code` already stored in the 0073 hyphen form `NN-NN-NN-NNN`

Do not invent polling units, coordinates, or `registered_voters`. A PU missing from the seed is absent from the frame.

When the draw runs, copy `frame_size` (count of frame rows) onto `election_samples`. Snapshot `polling_unit_id`, `inec_code`, and `state_code` onto each `election_sample_units` row. A later change to `polling_units.name` does not rewrite the snapshot. A later retraction of a sampled PU leaves the sample row in place and sets `election_sample_units.meta.retracted_after_draw=true`. Replacement of that unit is a later human decision.

An empty frame fails closed. The draw writes no sample units.

### 3.5 Stratified draw (YIAGA-style)

YIAGA Watching the Vote draws a random sample of polling units, stratified so each LGA enters in proportion to polling units and registered voters. This spec uses that structure on the NaijaLedger frame. It does not copy YIAGA’s national sizes (1,515 PUs in 2019, 1,507 PUs in 2023). Those sizes belong to a national observer deployment. This store’s v1 frame is the seeded geographies.

Stratum key: `(state_code, lga_code)`.

Allocation:

1. `target_n` is a required positive integer stored on `election_samples`. The draw refuses a missing or non-positive `target_n`.
2. Let `L` be the number of distinct strata in the frame. If `target_n < L`, fail closed. Do not drop an LGA to make the arithmetic work.
3. Give every stratum 1 unit.
4. Allocate the remaining `target_n - L` units proportional to stratum weight, largest remainder, ties broken by `(state_code, lga_code)` ascending.
5. Stratum weight is the sum of `polling_units.registered_voters` in that stratum when **every** live PU in the whole frame has a non-null `registered_voters`. Otherwise the weight is the PU count in the stratum. Spec 0073 leaves `registered_voters` null unless the official file printed it. A mixed frame therefore uses PU counts only. Do not impute a voter count.
6. A stratum cannot receive more units than it has PUs. Surplus after that cap is given to the next stratum in the same remainder order that still has unused PUs. If the frame has fewer PUs than `target_n`, fail closed.

Draw inside a stratum. The algorithm below is the contract. A language-native shuffle that is not this algorithm does not satisfy the spec, even if one implementation reproduces its own output.

1. Sort the stratum’s PUs by `inec_code` ascending, then `id` ascending. `id` compares as the lowercase UUID string.
2. Build UTF-8 material `"{draw_seed}:{state_code}:{lga_code}"`. Let `seed8` be the first 8 bytes of SHA-256 of that material.
3. The PRNG is a SHA-256 counter stream. Counter `c` starts at `0`. One output is the first 8 bytes of `SHA-256(seed8 || uint32_be(c))`, read as a big-endian unsigned 64-bit integer. Then increment `c` by 1. `uint32_be` is 4 bytes, big-endian.
4. `randbelow(n)` for `n >= 1` uses rejection sampling on that stream. Let `limit = 2^64 - (2^64 mod n)`. Draw outputs until one value `x` satisfies `x < limit`. Return `x mod n`.
5. Shuffle with Fisher–Yates: for `i` from `len - 1` down to `1`, let `j = randbelow(i + 1)` and swap positions `i` and `j`.
6. Take the first `allocated_n` PUs after the shuffle. `inclusion_order` is 1-based in that taken order.

The same `draw_seed`, `target_n`, frame membership, and weights reproduce the same `polling_unit_id` set and the same `inclusion_order`. Tests pin that property and the fixture below.

Fixture draw, one stratum, PU-count weights, `target_n = 2`, `draw_seed = 'fixture-seed-0094'`:

| `inec_code` | `id` | `state_code` | `lga_code` |
| --- | --- | --- | --- |
| `24-01-01-001` | `11111111-1111-1111-1111-111111111111` | `LA` | `01` |
| `24-01-01-002` | `22222222-2222-2222-2222-222222222222` | `LA` | `01` |
| `24-01-01-003` | `33333333-3333-3333-3333-333333333333` | `LA` | `01` |
| `24-01-01-004` | `44444444-4444-4444-4444-444444444444` | `LA` | `01` |

After the pinned shuffle, the stratum order is `24-01-01-002`, `24-01-01-004`, `24-01-01-003`, `24-01-01-001`. The draw takes:

1. `polling_unit_id = 22222222-2222-2222-2222-222222222222`, `inclusion_order = 1`
2. `polling_unit_id = 44444444-4444-4444-4444-444444444444`, `inclusion_order = 2`

`draw_seed` is stored in clear text on the sample row so a later auditor can re-run the draw. It is not a secret.

### 3.6 Independent captures (K=3)

A capture that can count toward K is a `polling_unit_result_sheets` row with all of:

- `source = 'ec8a_photo'`
- `polling_unit_id` and `election_id` matching the PU under test
- `status IN ('captured', 'extracted')`
- `retracted_at IS NULL`
- `capture_path IN ('accredited_org', 'open_crowd')`
- non-null hashed `observer_ref`
- non-null `document_id`
- non-null `on_device_sha256`

Official sheets (`source IN ('irev', 'collation')`, `capture_path = 'official_inec'`) do not count toward K. They remain cross-check inputs on `result_crosschecks`.

Two captures are **independent** only when all of these hold:

1. distinct `document_id`
2. distinct `observer_ref`
3. distinct `on_device_sha256`

The same observer photographing the same PU twice is one independent capture. The same bytes under two `document_id`s are one independent capture. A sheet with a null `observer_ref` does not count. A `captured` sheet with a null `on_device_sha256` does not count.

`independent_capture_count` is the size of a maximum independent set under those rules. Build the conflict graph on the candidate sheets. Two sheets conflict when they share `document_id`, share `observer_ref`, or share `on_device_sha256`. The count is the cardinality of a largest set with no internal conflict. A greedy scan is not the contract.

When more than one maximum set exists, keep the set whose sheet ids, ordered by `captured_at ASC NULLS LAST` then `id ASC`, form the lexicographically smallest tuple of lowercase UUID strings. Store that set’s sheet ids with the count.

A PU result is **flagged** when any `result_crosschecks` row for that `(polling_unit_id, election_id)` is a discrepancy under §3.7. A flagged PU result is **corroborated** only when `independent_capture_count >= 3`. Sampled PUs that are not discrepancies still record their independent-capture count. They do not become corroborated by sample membership alone.

K=3 does not pick a winning figure when independent captures disagree. Disagreement stays on `result_crosschecks` (or, until #58 writes that disagreement, on the sheets themselves). This story records the count, the sheet ids, and whether K is met. It does not overwrite `polling_unit_results`.

Corroboration is computed, not stored in a second election table. The review enqueue copies the count and sheet ids into `review_decisions.meta`.

### 3.7 Discrepancies always get human review

A `result_crosschecks` row is a discrepancy when any of these hold:

- `status IN ('mismatch', 'missing_irev', 'under_review')`
- `check_kind = 'votes_le_accredited'` and `overvote = true`

`overvote = true` is a discrepancy only on the inequality row that owns the votes-cast check. A channel-compare row, or an `accredited_le_registered` row, with `status = 'match'` is not a discrepancy solely because it copied `overvote = true`. That copied boolean does not enqueue a second review.

`status = 'match'` and a false discrepancy test above is not a discrepancy.

Every discrepancy enqueues one `review_decisions` row:

- `subject_type = 'result_crosscheck'`
- `subject_id = result_crosschecks.id`
- `decision = 'pending'`

Spec 0073 already listed provenance `subject_type = 'result_crosscheck'`. The review subject uses that same token.

Enqueue is idempotent while a pending row exists for that subject (spec 0022 unique pending). Re-running the discrepancy pass does not insert a second pending row.

This path never calls `decide_review(..., approve_publish)`. It never treats a human `confirm` on a `flags` row as publication. Flags stay hypotheses (spec 0017). `flags.rule = 'overvote'` remains reserved for E11; this spec does not require a flag write. The review subject is the `result_crosschecks` row.

If a later #58 spec adds `check_kind` values or status tokens, the implementation adapter maps any non-match outcome onto this same discrepancy test, and keeps the copied-`overvote` rule: a match row does not become a discrepancy only because another row’s overvote boolean was copied onto it. Until that spec lands, the 0073 CHECK list is the contract: `check_kind IN ('votes_le_accredited','accredited_le_registered','ec8a_vs_irev','ec8a_vs_collation','irev_vs_collation')` and `status IN ('match','mismatch','missing_irev','under_review')`.

### 3.8 Sample estimate (internal until review)

After OCR has filled `polling_unit_results` for sampled PUs, an implementation may compute an internal PVT-style estimate for the contest:

- Include a sampled PU only when it has at least one independent `extracted` `ec8a_photo` sheet.
- If that PU is flagged, include it only when `independent_capture_count >= 3` **and** the independent extracted sheets agree on every `party_code` vote. Disagreement excludes the PU from the estimate and leaves the discrepancy on the review queue.
- Non-response (sampled PU with no usable sheet) is counted and reported in the estimate `meta`. Do not invent votes for a missing PU.
- Party vote share uses a stratified expansion after non-response: each included PU stands for `stratum_pu_count / stratum_sampled_included_count` within its stratum. That weight is not the Horvitz–Thompson estimator. Tests pin the arithmetic on a tiny fixture. This spec does not publish the estimate.

Any computed estimate enqueues `review_decisions` with `subject_type = 'election_sample'`, `subject_id = election_samples.id`, `decision = 'pending'`. Until a human `approve_publish`, the estimate stays unpublished.

If OCR or captures are not ready, skip the estimate. Do not write zeros to fill the gap.

### 3.9 Jobs, provenance, PII

Reuse Postgres `jobs` (spec 0010). Suggested kinds:

| Kind | What it does |
| --- | --- |
| `election_sample_draw` | Freeze frame, allocate, draw, write sample tables |
| `election_corroboration_review` | Count K, read `result_crosschecks`, enqueue pending reviews |

On `main`, `jobs.idempotency_key` is unique and enqueue uses `ON CONFLICT DO NOTHING`. A key that can run only once per election would skip a later discrepancy.

Idempotency keys:

- `election_sample_draw:{election_id}:{draw_seed}`
- `election_corroboration_review:{election_id}:{crosscheck_token}`

`crosscheck_token` is the lowercase hex SHA-256 of the election’s current `result_crosschecks` row set:

1. Select `id`, `check_kind`, `status`, `overvote`, and `updated_at` for that `election_id`.
2. Order by `id` ascending.
3. Write one UTF-8 line per row: `{id}|{check_kind}|{status}|{true or false}|{updated_at}`. `id` is the lowercase UUID string. `updated_at` is UTC ISO-8601 with a trailing `Z`.
4. Join lines with `\n`, and end the payload with a trailing `\n` when at least one row exists. An empty set hashes the empty byte string. That empty token is `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`.

A new row, or a change to `status`, `overvote`, `check_kind`, or `updated_at`, changes the token, so the corroboration job can run again. The pending-review unique index still prevents a second pending row for the same subject. A direct call to `enqueue_election_discrepancy_reviews` remains valid. The job key must not be only `election_corroboration_review:{election_id}`.

Provenance: `provenance_edges.document_id` and `provenance_edges.extraction_id` are both `NOT NULL` on `main`. `method`, `derivation`, and `confidence` are required. Spec 0073 writes `extractions` before the `polling_unit` edge.

Each `election_samples` row gets provenance as follows:

- Collect the distinct `polling_units.seed_document_id` values on the frozen frame.
- For each such document, use the `extraction_id` already cited by the `polling_unit` provenance edges of frame PUs that share that `seed_document_id`. If those edges cite more than one `extraction_id` for the same document, write one edge per distinct `(document_id, extraction_id)` pair.
- Insert one `provenance_edges` row per pair, with `subject_type = 'election_sample'`, `subject_id = election_samples.id`, that `document_id`, that `extraction_id`, `method` copied from the cited `extractions.method`, `derivation = 'inferred'`, and `confidence = 0.990`. Membership is a deterministic selection from the seed extract, not a new field observation.
- Copy `page` from a `polling_unit` edge for that document when the seed archive is a paged file and that edge stored `page`. Otherwise leave `page` null.
- Fail closed if a frame `seed_document_id` has no `polling_unit` provenance edge with an `extraction_id`. Do not invent an extraction.

Sample membership is derived from those seed documents plus the stored draw parameters.

PII: read hashed `observer_ref` only. Do not copy observer names, phones, GPS tracks, or `observer_ref` onto the sample tables or into `review_decisions.meta`. Meta may store sheet ids, `document_id`s, and counts.

### 3.10 Databases and graph

Implementation tests use an isolated database. They do not write `naijaledger_demo`. They do not open live Memgraph (`bolt://localhost:7687`, spec 0068). This story has no graph projection.

## 4. Data contracts / schemas

Shared conventions follow spec 0073: `id uuid`, `created_at` / `updated_at` timestamptz UTC, enums as `text` + `CHECK`, no hard delete on evidentiary rows.

### 4.1 `election_samples`

```
election_samples(
  id uuid pk,
  election_id uuid not null REFERENCES elections(id) ON DELETE RESTRICT,
  methodology text not null CHECK (methodology IN ('yiaga_pvt_v1')),
  target_n int not null CHECK (target_n > 0),
  draw_seed text not null,
  frame_size int not null CHECK (frame_size >= 0),
  strata_count int not null CHECK (strata_count >= 0),
  weight_basis text not null CHECK (weight_basis IN ('registered_voters', 'pu_count')),
  status text not null CHECK (status IN ('drawn', 'superseded')),
  drawn_at timestamptz not null,
  meta jsonb null,
  created_at, updated_at
)
UNIQUE (election_id, draw_seed)
CREATE UNIQUE INDEX uq_election_samples_one_drawn
  ON election_samples (election_id)
  WHERE status = 'drawn';
INDEX (election_id, status)
```

One live draw per `(election_id, draw_seed)`. At most one `drawn` row per `election_id`. A redraw with a new seed inserts a new row and marks the previous live row `superseded`. Do not delete the old sample units.

### 4.2 `election_sample_units`

```
election_sample_units(
  id uuid pk,
  sample_id uuid not null REFERENCES election_samples(id) ON DELETE RESTRICT,
  polling_unit_id uuid not null REFERENCES polling_units(id) ON DELETE RESTRICT,
  inec_code text not null,              -- snapshot of polling_units.inec_code
  state_code text not null,            -- snapshot of polling_units.state_code
  lga_code text not null,              -- snapshot, stratum key
  stratum_weight numeric not null,
  inclusion_order int not null,        -- 1-based order inside the stratum draw
  meta jsonb null,
  created_at, updated_at
)
UNIQUE (sample_id, polling_unit_id)
UNIQUE (sample_id, inec_code)
INDEX (polling_unit_id), (sample_id, state_code)
```

`inec_code` and `state_code` are copies of the 0073 columns, taken at draw time. The foreign key is `polling_units.id`.

### 4.3 Reused rows (normative, from spec 0073)

Sampling reads:

- `polling_units.id`, `polling_units.inec_code`, `polling_units.state_code`
- `polling_units.lga_code`, `polling_units.registered_voters`, `polling_units.retracted_at`, `polling_units.seed_document_id`
- `elections.id`, `elections.election_code`, `elections.jurisdiction`, `elections.state_code`
- `polling_unit_result_sheets.id`, `polling_unit_id`, `election_id`, `source`, `document_id`, `observer_ref`, `capture_path`, `on_device_sha256`, `status`, `captured_at`, `retracted_at`
- `polling_unit_results.sheet_id`, `party_code`, `votes`
- `result_crosschecks.id`, `polling_unit_id`, `election_id`, `check_kind`, `party_code`, `ec8a_value`, `irev_value`, `collation_value`, `overvote`, `discrepancy`, `status`

`source` values stay `ec8a_photo`, `irev`, `collation`.  
`capture_path` values stay `accredited_org`, `open_crowd`, `official_inec`.  
Pilot `state_code` values stay `LA`, `AN`, `FC`, `KN`.

### 4.4 Review meta (discrepancy)

```json
{
  "election_id": "…",
  "polling_unit_id": "…",
  "inec_code": "24-01-01-001",
  "state_code": "LA",
  "check_kind": "ec8a_vs_irev",
  "status": "mismatch",
  "overvote": false,
  "independent_capture_count": 2,
  "k_required": 3,
  "corroborated": false,
  "sheet_ids": ["…", "…"]
}
```

No `observer_ref`. No photo bytes.

### 4.5 Functions (functional, connection passed in)

```python
K_INDEPENDENT_CAPTURES = 3

def load_sample_frame(connection, *, election_id) -> list[FrameUnit]: ...
def allocate_strata(frame: list[FrameUnit], *, target_n: int) -> list[StratumAllocation]: ...
def draw_sample_units(
    frame: list[FrameUnit],
    allocations: list[StratumAllocation],
    *,
    draw_seed: str,
) -> list[DrawnUnit]: ...
def persist_sample_draw(connection, *, election_id, target_n, draw_seed) -> ElectionSample: ...

def independent_capture_count(
    sheets: list[ResultSheet],
) -> IndependentCaptureCount: ...
def is_discrepancy(row: ResultCrosscheck) -> bool: ...
def enqueue_election_discrepancy_reviews(connection, *, election_id) -> int: ...
def compute_sample_estimate(connection, *, sample_id) -> SampleEstimate | None: ...
```

`draw_sample_units` and `independent_capture_count` take no connection. `draw_sample_units` uses the §3.5 shuffle. `independent_capture_count` returns the maximum independent set in §3.6. `is_discrepancy` is true exactly under §3.7.

`enqueue_election_discrepancy_reviews` inserts pending `review_decisions` only. Return value is the number of newly inserted pending rows.

## 5. Acceptance criteria (testable)

These bind the later implementation PR. This spec PR only has to make them concrete.

- [ ] Migration creates `election_samples` and `election_sample_units` with the columns, FKs, CHECKs, and the partial unique index for one `drawn` row per election in §4. Down migration drops those two tables and leaves the five 0073 election tables intact.
- [ ] Frame load returns `polling_units.id`, `inec_code`, and `state_code` for live PUs in the contest geography, and skips `retracted_at IS NOT NULL`.
- [ ] A federal fixture frame with `state_code` outside `LA|AN|FC|KN` is excluded while the seed is still the four-geography pilot.
- [ ] A state contest with `elections.state_code = 'LA'` draws only `state_code = 'LA'`. A state contest with null `elections.state_code` fails closed.
- [ ] Empty frame fails closed and writes zero `election_sample_units`.
- [ ] `target_n` missing, zero, or negative fails closed.
- [ ] `target_n` smaller than the stratum count fails closed.
- [ ] When every frame PU has `registered_voters`, `weight_basis = 'registered_voters'`. When any frame PU has null `registered_voters`, `weight_basis = 'pu_count'`. No imputed voter count is written.
- [ ] The §3.5 fixture with `draw_seed = 'fixture-seed-0094'` and `target_n = 2` draws `22222222-2222-2222-2222-222222222222` then `44444444-4444-4444-4444-444444444444`, with `inclusion_order` 1 then 2.
- [ ] The same `draw_seed`, `target_n`, and frame reproduce the same `polling_unit_id` set and `inclusion_order`. A different seed may produce a different set.
- [ ] Each drawn row stores `polling_unit_id`, snapshotted `inec_code`, and snapshotted `state_code`. Changing `polling_units.name` after the draw does not change the snapshot.
- [ ] Duplicate `(sample_id, polling_unit_id)` fails unique.
- [ ] A second seed inserts a new `drawn` row, marks the previous live row `superseded`, and leaves the old `election_sample_units` in place. A second `drawn` row for the same election fails the partial unique index.
- [ ] Three `ec8a_photo` sheets with distinct `document_id`, distinct `observer_ref`, and distinct `on_device_sha256` yield `independent_capture_count = 3`.
- [ ] Two sheets that share `observer_ref` count as one independent capture.
- [ ] Two sheets that share `on_device_sha256` count as one independent capture.
- [ ] An `irev` sheet and a `collation` sheet add zero to `independent_capture_count`.
- [ ] A sheet with null `observer_ref`, null `on_device_sha256`, `status = 'quarantined'`, or `retracted_at` set does not count. A `captured` sheet with null `on_device_sha256` adds zero.
- [ ] Conflict fixture, sheets ordered by `captured_at`: sheet 1 observer A hash H1; sheet 2 observer B hash H1; sheet 3 observer A hash H2; sheet 4 observer C hash H3. A greedy scan that keeps sheet 1 yields count 2. The maximum independent set is sheets 2, 3, and 4, and `independent_capture_count = 3`.
- [ ] A flagged PU with count 2 is `corroborated = false`. Count 3 is `corroborated = true`. `K_INDEPENDENT_CAPTURES` is 3.
- [ ] `is_discrepancy` is true for `status` `mismatch`, `missing_irev`, and `under_review`. It is true for `check_kind = 'votes_le_accredited'` with `overvote = true`. It is false for `status = 'match'` and `overvote = false`.
- [ ] A channel-compare row with `status = 'match'` and copied `overvote = true` is not a discrepancy and does not enqueue a review. The owning `votes_le_accredited` row with `overvote = true` still enqueues one pending review.
- [ ] Each discrepancy inserts one pending `review_decisions` row with `subject_type = 'result_crosscheck'` and `subject_id = result_crosschecks.id`. A second pass does not insert a second pending row.
- [ ] A discrepancy inserted after an earlier corroboration pass that saw an empty `result_crosschecks` set still gets one pending `review_decisions` row. That later pass writes zero `approve_publish` rows.
- [ ] Discrepancy enqueue writes zero `approve_publish` rows. `is_approved_for_publish` stays false.
- [ ] A computed sample estimate enqueues `subject_type = 'election_sample'` as `pending` and does not publish.
- [ ] Sample estimate skips a flagged PU with fewer than 3 independent captures, and skips a flagged PU whose independent sheets disagree on a `party_code` vote. Missing sampled PUs are counted as non-response. No invented votes. The tiny fixture uses the §3.8 expansion weight.
- [ ] `review_decisions.meta` for a discrepancy contains `inec_code`, `independent_capture_count`, and `k_required`, and does not contain `observer_ref`.
- [ ] Draw writes one `provenance_edges` row per distinct frame `(seed_document_id, extraction_id)` with `subject_type = 'election_sample'`, non-null `document_id`, non-null `extraction_id`, `method`, `derivation = 'inferred'`, and `confidence = 0.990`. A paged seed keeps `page` when the seed `polling_unit` edge stored it. A mixed frame with two seed documents writes both documents.
- [ ] Implementation tests use an isolated database. They do not write `naijaledger_demo` and do not open live Memgraph.
- [ ] This spec PR adds only `specs/0094-election-sampling.md`.

## 6. Risks & mitigations

- **Sybil captures.** Same observer or same bytes count once. Null `observer_ref` does not count. Null `on_device_sha256` does not count. Official sheets do not count toward K. The count is the maximum independent set, not a greedy scan.
- **Convenience sample sold as representative.** Frame, seed, `target_n`, and strata live on `election_samples`. A redraw needs a new seed and supersedes the old row. The shuffle is pinned so an auditor can reproduce the units.
- **Invented national n.** Live `target_n` is required input. Tests use a fixture n. YIAGA’s published national sizes are cited as methodology context, not as NaijaLedger defaults.
- **Null `registered_voters` on the 0073 seed.** Mixed frames weight by PU count. The spec does not invent a register.
- **#58 spec lag.** Discrepancy rules follow 0073 column names and CHECKs. Fixture `result_crosschecks` rows are enough for tests. A later #58 spec may add detail without renaming the table. A copied `overvote` on a match channel row does not enqueue a second review. The corroboration job key includes the cross-check row-set token, so a later insert still enqueues.
- **Estimate read as a declared result.** Estimate stays unpublished until human `approve_publish`. Copy, when a later UI exists, must say it is a sample estimate.
- **PII in review meta.** Store ids and counts only.
- **Tests hitting demo data or the live graph.** Isolated DB. No Memgraph. No `naijaledger_demo`.

## 7. Open questions

None blocking.

Non-blocking, recorded so they are not guessed later:

- Live `target_n` for the first 2027 contest draw. An operator stores it on `election_samples` before that draw. This spec does not pick the number.
- National frame after a later polling-unit seed widens past `LA`, `AN`, `FC`, `KN`.
- Whether a later public page shows sample membership before election day. That is a publication question and still needs `review_decisions`.
- #58 may add cross-check detail. Sampling keeps reading `result_crosschecks`.
