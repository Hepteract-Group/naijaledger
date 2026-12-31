# Spec 0093 — Election cross-checks (E11.4)

- **Epic / Issue**: E11.4 / [#58 E11.4 Cross-checks (votes <= accredited <= registered; EC8A vs IReV vs collation)](https://github.com/Hepteract-Group/naijaledger/issues/58) (part of [#11 [Epic] E11 — Election Module](https://github.com/Hepteract-Group/naijaledger/issues/11))
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — reuse names, inequality rules, channel compares, flag-as-hypothesis, and the single discrepancy store are set below. Publication stays behind `review_decisions`. Implementation waits on the schema in spec 0073 ([PR #391](https://github.com/Hepteract-Group/naijaledger/pull/391)).

## 1. Problem

After polling-unit figures exist, NaijaLedger still cannot record whether a sheet is internally consistent or whether captured Form EC8A figures match the Independent National Electoral Commission (INEC) Result Viewing portal (IReV) upload and the collation extract. `SYSTEM_DESIGN.md` §4.13 names that compare as the 2023 failure mode: votes cast ≤ accredited (Bimodal Voter Accreditation System, BVAS) ≤ registered, and EC8A vs IReV vs collation.

Spec 0073 ([PR #391](https://github.com/Hepteract-Group/naijaledger/pull/391), [#55 E11.1 Election schema + INEC polling-unit seed](https://github.com/Hepteract-Group/naijaledger/issues/55)) creates `result_crosschecks` empty and says #58 writes the rows. Spec 0077 ([PR #387](https://github.com/Hepteract-Group/naijaledger/pull/387), [#89 Cross-source contradiction & corroboration framework](https://github.com/Hepteract-Group/naijaledger/issues/89)) generalises same-claim compares for public finance and requires election projection to reuse `result_crosschecks`. This story writes those election rows. It does not add a second election discrepancy table.

Derives from `SYSTEM_DESIGN.md` §4.9 (flags with evidence, never verdicts), §4.13, `ROADMAP.md` E11.4, spec 0017 (`overvote` reserved for E11), and spec 0073 §3.7 / §4.5 / §4.8.

This spec PR adds only this file. It does not implement the runner.

## 2. Scope & non-scope

- **In scope** (later implementation PR)
  - Pure compare functions over fixture sheets and party-vote rows.
  - Idempotent runner that writes `result_crosschecks` using the spec 0073 columns and `check_kind` values.
  - Inequality: votes cast ≤ accredited ≤ registered, including the reserved `overvote` flag.
  - Pairwise channel compares: `ec8a_vs_irev`, `ec8a_vs_collation`, `irev_vs_collation`, per party and as a turnout rollup.
  - Compare each compared live extracted sheet’s `registered_voters` with `polling_units.registered_voters` when both are present; store that detail on the existing `accredited_le_registered` row.
  - One provenance edge per compared sheet with `subject_type='result_crosscheck'`.
  - Isolated test database. Fixture sheets only.
- **Out of scope**
  - Creating the five election tables or seeding polling units ([#55 E11.1 Election schema + INEC polling-unit seed](https://github.com/Hepteract-Group/naijaledger/issues/55) / spec 0073).
  - Observer capture ([#56 E11.2 Offline-first observer capture app](https://github.com/Hepteract-Group/naijaledger/issues/56)), EC8A optical character recognition (OCR) ([#57 E11.3 OCR pipeline for EC8A -> figures with provenance](https://github.com/Hepteract-Group/naijaledger/issues/57)), statistical sampling and the “minimum 3 independent captures” rule ([#59 E11.5 Statistical sampling + N-way corroboration backbone](https://github.com/Hepteract-Group/naijaledger/issues/59)).
  - Finance `claim_assertions` / `claim_crosschecks` ([#89 Cross-source contradiction & corroboration framework](https://github.com/Hepteract-Group/naijaledger/issues/89) / spec 0077). This spec only states how that adapter must project into `result_crosschecks`.
  - Claim-confidence scoring ([#90 Claim confidence scoring + graduated review thresholds](https://github.com/Hepteract-Group/naijaledger/issues/90)), Admiralty grades ([#93 Adopt Admiralty Code two-axis source reliability](https://github.com/Hepteract-Group/naijaledger/issues/93)).
  - Public API, public UI, stories, auto-publish, or inserting `review_decisions.approve_publish`.
  - Live INEC / IReV fetch, Memgraph election projection, transparency-log writes.
  - Writing `naijaledger_demo` or the live Memgraph graph.
  - Editing `specs/README.md` on this spec PR.
  - National coverage beyond whatever sheets later loaders write. Pilot geography stays Lagos, Anambra, FCT, Kano until a later ticket widens it.

## 3. Design

### 3.1 Invariant

A `result_crosschecks` row is a recorded comparison. A flag is a hypothesis with evidence. Neither is a published claim. `status='match'` does not enqueue or approve `review_decisions`. Humans still gate every public fact (P3). The 7 Jul 2026 comment on [#59 E11.5 Statistical sampling + N-way corroboration backbone](https://github.com/Hepteract-Group/naijaledger/issues/59) already requires human review for election discrepancies. Spec 0094 on [PR #393](https://github.com/Hepteract-Group/naijaledger/pull/393) reads these rows and enqueues pending review for `mismatch`, `missing_irev`, `under_review`, and `overvote=true`. This story writes those statuses. It does not enqueue review rows.

`status='under_review'` is set only by a human. The runner does not auto-clear it (same rule as spec 0077 §3.8).

### 3.2 Reuse contract

Later code MUST use the spec 0073 names. Parallel names such as `pu_results`, `ec8a_rows`, `election_discrepancies`, or a second election cross-check table are out of contract.

Tables: `elections`, `polling_units`, `polling_unit_result_sheets`, `polling_unit_results`, `result_crosschecks`.

`source` values: `ec8a_photo`, `irev`, `collation`.

`result_crosschecks.check_kind` values (closed CHECK from spec 0073):

- `votes_le_accredited`
- `accredited_le_registered`
- `ec8a_vs_irev`
- `ec8a_vs_collation`
- `irev_vs_collation`

`result_crosschecks.status` values: `match`, `mismatch`, `missing_irev`, `under_review`.

Unique key: `(polling_unit_id, election_id, check_kind, COALESCE(party_code, ''))`. Turnout / inequality rows use `party_code` null. Party-vote channel rows set `party_code`.

`polling_unit_results` has no `source` column in spec 0073. Channel identity is `polling_unit_result_sheets.source`. Spec 0077’s phrase “`polling_unit_results.source`” maps to that sheet field.

### 3.3 Eligible inputs

For each `(polling_unit_id, election_id)` the runner reads:

- live sheets: `retracted_at IS NULL` and `status='extracted'`
- party rows on those sheets

Skip `captured`, `quarantined`, `superseded`, and retracted sheets. Missing official values stay `NULL`. Never invent votes, accredited counts, registered counts, or party codes.

**Channel sheet pick**

| `source` | Live rule from spec 0073 | Sheet used in v1 |
| --- | --- | --- |
| `irev` | one live row per `(polling_unit_id, election_id, source)` | that sheet, if `extracted` |
| `collation` | same | that sheet, if `extracted` |
| `ec8a_photo` | multiple live sheets allowed so #59 can require three captures | the latest `extracted` sheet by `captured_at` (nulls last), then `created_at`, then `id` |

`discrepancy.ec8a_candidate_sheet_ids` lists every live extracted `ec8a_photo` sheet id, newest first. v1 does **not** majority-vote among observer photos. N-way corroboration stays on #59.

### 3.4 Votes-cast definition

On one sheet, `votes_cast` is:

1. `total_votes_cast` when that column is not null
2. else `valid_votes + rejected_votes` when both are not null
3. else null — skip that channel’s votes-cast half of the inequality and the turnout channel compare

Do not use the sum of `polling_unit_results.votes` as `votes_cast`. Party votes omit rejected ballots, so that sum can under-count votes cast and hide an overvote. Sheet arithmetic in §3.5 still compares the party-vote sum with `valid_votes` when both exist. Do not treat a missing total as zero. Channel columns that store `votes_cast` stay null when this function returns null.

### 3.5 Inequality checks

One `votes_le_accredited` row and one `accredited_le_registered` row per `(polling_unit_id, election_id)`, both with `party_code` null. The unique index cannot store one inequality row per source, so per-channel detail lives in `discrepancy`.

**`votes_le_accredited`**

- Channel columns `ec8a_value`, `irev_value`, `collation_value` store that channel’s `votes_cast` (or null if the channel is absent / votes_cast unknown).
- `discrepancy.channels[source]` stores `sheet_id`, `document_id`, `votes_cast`, `accredited_voters`, and `failed` (true when both numbers are present and `votes_cast > accredited_voters`).
- Equality passes: `votes_cast <= accredited_voters`.
- `overvote=true` when any compared channel fails. Otherwise `overvote=false`.
- `status='mismatch'` when any channel fails. `status='match'` when at least one channel was compared and none failed. If no channel has both `votes_cast` and `accredited_voters`, write no row.
- IReV absence does **not** set `missing_irev` on this kind. The inequality is per present sheet.

**`accredited_le_registered`**

- Channel columns store that channel’s `accredited_voters`.
- Registered voters for a channel: sheet `registered_voters` when not null; else `polling_units.registered_voters` when not null; else null.
- Fail when both numbers are present and `accredited_voters > registered_voters`.
- `overvote=false` on this row. Overvote is the votes-cast failure.
- Same match / mismatch / skip rules as above.
- Set `discrepancy.register_mismatch=true` and `status='mismatch'` when **any** compared live extracted sheet has `registered_voters` that differs from `polling_units.registered_voters`, even if each channel’s accredited ≤ registered inequality holds. Record those sheet ids on `discrepancy.register_mismatch_sheet_ids`. Spec 0073 named this compare as #58 work. Do not invent a sixth `check_kind`. A sheet with null `registered_voters` does not trigger this compare.

Internal sheet arithmetic, stored on `votes_le_accredited.discrepancy.sheet_arithmetic` when the inputs exist:

- sum of party `votes` vs `valid_votes`
- `valid_votes + rejected_votes` vs `total_votes_cast`

A disagreement sets `status='mismatch'` on that inequality row. It does not add a new `check_kind`.

### 3.6 Channel compares

For each pairwise kind (`ec8a_vs_irev`, `ec8a_vs_collation`, `irev_vs_collation`):

1. Write one turnout rollup row with `party_code` null. Channel columns store each side’s `votes_cast`. The unused third column stays null.
2. Write one row per `party_code` that appears on either compared sheet. Channel columns store that party’s `votes` on each side. A party present on one side and absent on the other is a mismatch; the missing side stays null. Do not invent a zero.

Two integers **agree** when they are equal. No relative band in v1 (same numeric rule as spec 0077 §3.5).

IReV and collation stay two sheet channels even when both documents share one INEC `documents.source_id`. Channel identity is `polling_unit_result_sheets.source`. A shared `source_id` does not skip `irev_vs_collation` or any other pairwise kind.

Status for a channel compare:

| Condition | `status` |
| --- | --- |
| Both required channels present and every compared integer agrees | `match` |
| Both required channels present and any compared integer disagrees (both sides non-null and unequal) | `mismatch` |
| Both required channels present and a turnout `votes_cast` is null on either side | skip the turnout rollup; see null turnout rule |
| The kind needs IReV, IReV is absent, and at least one other required channel is present | `missing_irev` |
| Fewer than the channels needed, and the missing channel is not IReV | write no row |
| Human set `under_review` | leave `under_review`; refresh values and `discrepancy`; do not auto-clear |

Null turnout rule: if both required sheets are extracted and a compared turnout `votes_cast` is null on either side, do not treat null as zero and do not treat null as agreement. Skip that turnout rollup row. If a `votes_le_accredited` row exists for the same polling unit and election, set `discrepancy.turnout_gap=true` on that row. Party `votes` are `NOT NULL` when the party row exists, so party rows still compare. Write `status='mismatch'` on a turnout rollup only when both turnout integers exist and differ.

`overvote` on a channel-compare row is a copy of the PU `votes_le_accredited.overvote` boolean after that inequality row is written. Spec 0077 may copy the same boolean later. It must not invent the inequality.

`discrepancy` on a channel row holds sheet ids, document ids, party values, magnitude (`abs` difference of the two channel values; for a party row, that party’s difference), and provenance ids.

### 3.6.1 Provenance

Each written `result_crosschecks` row gets one `provenance_edges` row per compared sheet. A channel compare that cites two sheets writes two edges. Each edge sets `subject_type='result_crosscheck'`, `subject_id` to that row’s `id`, and the compared sheet’s `document_id` plus that document’s `extraction_id`. Copy `method`, `derivation`, and `confidence` from that extraction (spec 0013). Set `page` when the archive is a paged file. Do not write one edge that names only one of two compared documents.

### 3.7 Flags

Reuse spec 0017 sticky dismiss / confirm. Evidence always includes a non-empty `summary`. Do not insert `review_decisions`.

| Event | Flag `rule` | `subject_type` / `subject_id` |
| --- | --- | --- |
| `votes_le_accredited` mismatch (`overvote=true`) or failed sheet arithmetic on that row | `overvote` (already in `ck_flags_rule`) | `result_crosscheck` / that row’s `id` |
| `accredited_le_registered` mismatch, including register disagreement | `overvote` | `result_crosscheck` / that row’s `id` |
| Channel `mismatch` | `cross_source_contradiction` | `result_crosscheck` / that row’s `id` |

`overvote` is the reserved E11 flag. Spec 0077 names `cross_source_contradiction` for same-claim disagreement. The #58 implementation adds `cross_source_contradiction` to `ck_flags_rule` if it is absent. If spec 0077 already added it, reuse that CHECK value. Do not add `election_discrepancy` or another election flag table.

Severity: `high` when `overvote=true` or a channel magnitude is ≥ 1 vote on a turnout rollup; `medium` for a party-only channel mismatch. These are advisory ranks, not verdicts.

A `match` or `missing_irev` row writes **zero** new flags. `missing_irev` is a recorded absence, not a contradiction.

### 3.8 Run flow

```text
require spec 0073 tables (fail closed if result_crosschecks is absent)
  → for each (polling_unit_id, election_id) that has at least one extracted live sheet:
       pick channel sheets (§3.3)
       write votes_le_accredited + accredited_le_registered
       write pairwise channel rows (turnout + party_code)
       provenance_edges subject_type='result_crosscheck' (one edge per compared sheet)
       upsert flags (§3.7)
  → return counts
```

Pure functions take sheet snapshots and return drafts. The runner is the only writer. Re-running updates values, `overvote`, `discrepancy`, and `status`, except a human `under_review` stays `under_review`.

Suggested job kind, when the jobs table exists: `election_crosschecks`. Idempotency key: `election_crosschecks:{election_id}`.

### 3.9 Spec 0077 projection (do not duplicate)

`result_crosschecks` is the only election discrepancy store.

When spec 0077 lands:

- It may write `claim_assertions` / `claim_crosschecks` for `election:{election_id}:pu:{polling_unit_id}:party:{party_code}:votes`.
- Its election adapter upserts the **same** spec 0073 keys this spec writes: one row per `(polling_unit_id, election_id, check_kind, party_code)`, using `check_kind` `ec8a_vs_irev` / `ec8a_vs_collation` / `irev_vs_collation`. It does **not** collapse the PU to a single sketched rollup row that would fight `uq_result_crosschecks_kind`.
- Spec 0077 §3.8 said “upsert one `result_crosschecks` row” against the old `data-model.md` sketch. Spec 0073 replaced that sketch with `check_kind`. This spec follows spec 0073. Per-party detail stays on party rows and in `discrepancy`, matching spec 0077’s requirement that party detail is kept and no second election table appears.
- The adapter copies `overvote` from the `votes_le_accredited` row this runner wrote. It does not recompute the inequality.
- #58 writes channel-compare values and `status`. If #58 already wrote a channel row, the adapter updates `discrepancy` (claim-crosscheck ids, magnitudes, provenance) on that row. It does not insert a duplicate. The adapter must not replace a #58 channel `mismatch` with a non-mismatch. Spec 0077 on [PR #387](https://github.com/Hepteract-Group/naijaledger/pull/387) currently describes a different writer split. This PR does not edit that spec. Leave that sequencing to PR #387.

If `result_crosschecks` is absent, the #58 runner writes nothing. Spec 0077’s `project_result_crosschecks` stays a no-op until the table exists.

### 3.10 Privacy

Read hashed `observer_ref` only as an opaque id when needed for discrepancy metadata. Do not write observer names, phone numbers, voter names, Voter Identification Numbers (VINs), Permanent Voter Card (PVC) images, or raw GPS into `result_crosschecks`, flags, or logs. Spec 0009 already prefers local OCR for election scans; this runner does not OCR.

## 4. Data contracts / schemas

### 4.1 `result_crosschecks` (from spec 0073; this story writes rows)

```
result_crosschecks(
  id uuid pk,
  polling_unit_id uuid not null REFERENCES polling_units(id) ON DELETE RESTRICT,
  election_id uuid not null REFERENCES elections(id) ON DELETE RESTRICT,
  check_kind text not null CHECK (check_kind IN (
    'votes_le_accredited','accredited_le_registered',
    'ec8a_vs_irev','ec8a_vs_collation','irev_vs_collation')),
  party_code text null,
  ec8a_value int null,
  irev_value int null,
  collation_value int null,
  overvote bool not null default false,
  discrepancy jsonb null,
  status text not null CHECK (status IN (
    'match','mismatch','missing_irev','under_review')),
  meta jsonb null,
  created_at, updated_at
)
CREATE UNIQUE INDEX uq_result_crosschecks_kind
  ON result_crosschecks (polling_unit_id, election_id, check_kind, COALESCE(party_code, ''));
```

No hard delete. Re-runs upsert on the unique key.

### 4.2 `discrepancy` shape (minimum keys)

```json
{
  "summary": "EC8A votes_cast 410 exceeds accredited_voters 400",
  "check_kind": "votes_le_accredited",
  "ec8a_sheet_id": "…",
  "irev_sheet_id": null,
  "collation_sheet_id": null,
  "ec8a_candidate_sheet_ids": ["…"],
  "channels": {
    "ec8a_photo": {
      "sheet_id": "…",
      "document_id": "…",
      "votes_cast": 410,
      "accredited_voters": 400,
      "registered_voters": 500,
      "failed": true
    }
  },
  "register_mismatch": false,
  "register_mismatch_sheet_ids": [],
  "turnout_gap": false,
  "sheet_arithmetic": [],
  "magnitude_abs": 10,
  "provenance_edge_ids": ["…"]
}
```

Omit keys that do not apply. `summary` is required whenever `discrepancy` is non-null.

### 4.3 Flag evidence (minimum)

```json
{
  "summary": "Votes cast exceeds accredited voters at this polling unit",
  "result_crosscheck_id": "…",
  "polling_unit_id": "…",
  "election_id": "…",
  "check_kind": "votes_le_accredited",
  "overvote": true,
  "ec8a_value": 410,
  "irev_value": null,
  "collation_value": null,
  "document_ids": ["…"]
}
```

### 4.4 Python (functional, connection passed in)

```python
def votes_cast_on_sheet(
    sheet: ResultSheetSnapshot,
) -> int | None: ...

def evaluate_votes_le_accredited(
    channels: ChannelSnapshots,
) -> CrosscheckDraft | None: ...

def evaluate_accredited_le_registered(
    channels: ChannelSnapshots,
    pu_registered_voters: int | None,
) -> CrosscheckDraft | None: ...

def evaluate_channel_compare(
    check_kind: Literal["ec8a_vs_irev", "ec8a_vs_collation", "irev_vs_collation"],
    left: ChannelSnapshot | None,
    right: ChannelSnapshot | None,
    *,
    party_code: str | None,
    overvote: bool,
) -> CrosscheckDraft | None: ...

def run_election_crosschecks(
    connection: Connection,
    *,
    election_id: UUID,
) -> CrosscheckRunResult: ...
```

Compare functions take no connection. `run_election_crosschecks` writes nothing to Memgraph.

## 5. Acceptance criteria (testable)

These apply to the later implementation PR. This spec PR adds only this file.

- [ ] Implementation fails closed when `result_crosschecks` does not exist. It does not create a second election discrepancy table.
- [ ] Runner writes `result_crosschecks` using the spec 0073 columns, plus `flags` and `provenance_edges` as §§3.7–3.8 require. Tests assert the five `check_kind` values and the four `status` values. It does not create a second election discrepancy table.
- [ ] Fixture: EC8A `total_votes_cast=400`, `accredited_voters=400`, `registered_voters=500` → `votes_le_accredited` and `accredited_le_registered` status `match`, `overvote=false`, zero `overvote` flags.
- [ ] Fixture: `total_votes_cast=401`, `accredited_voters=400` → `votes_le_accredited` status `mismatch`, `overvote=true`, one open flag with rule `overvote` and evidence `summary`.
- [ ] Fixture: `total_votes_cast` null, `valid_votes=300`, `rejected_votes=10` → `votes_cast` is 310.
- [ ] Fixture: party votes sum 390, `accredited_voters=400`, `total_votes_cast` and `rejected_votes` null → `votes_cast` stays null and that channel is not a `votes_le_accredited` match.
- [ ] Fixture: `total_votes_cast=400`, `valid_votes=390`, party-vote sum `400` (or `valid_votes + rejected_votes` differs from `total_votes_cast`) → `votes_le_accredited` status `mismatch` and one `overvote` flag.
- [ ] Fixture: `accredited_voters=501`, registered 500 → `accredited_le_registered` status `mismatch`.
- [ ] Fixture: EC8A sheet `registered_voters=500`, `polling_units.registered_voters=480` → `accredited_le_registered` status `mismatch` and `discrepancy.register_mismatch=true`. No new `check_kind`.
- [ ] Fixture: IReV or collation sheet `registered_voters` differs from `polling_units.registered_voters` → same `register_mismatch` result, with that sheet id in `discrepancy.register_mismatch_sheet_ids`.
- [ ] Null accredited or null votes_cast on every channel writes no inequality row and invents no figure.
- [ ] Two extracted `ec8a_photo` sheets: the later `captured_at` supplies `ec8a_value`; both ids appear in `discrepancy.ec8a_candidate_sheet_ids`. No majority vote.
- [ ] `captured` or `quarantined` sheets are ignored.
- [ ] Agreeing EC8A and collation party votes, IReV absent → `ec8a_vs_collation` status `match`; `ec8a_vs_irev` and `irev_vs_collation` status `missing_irev`.
- [ ] EC8A APC votes 100, IReV APC votes 99 → `ec8a_vs_irev` party row `party_code='APC'` status `mismatch`.
- [ ] IReV and collation sheets, same INEC `source_id`, different `document_id`, APC votes 100 vs 99 → `irev_vs_collation` party row `status='mismatch'`. A shared `documents.source_id` does not skip the channel compare.
- [ ] Both required channels present, turnout `votes_cast` null on one side → no turnout rollup row is written; null is not treated as zero; the pair is not a turnout `match`. Party rows for that pair still compare.
- [ ] Party present on EC8A and absent on IReV is `mismatch`; the IReV column stays null.
- [ ] Exact integer equality only: 100 vs 100 is `match`; 100 vs 101 is `mismatch`.
- [ ] Channel mismatch opens at most one open flag per `(rule, subject_type, subject_id)` with rule `cross_source_contradiction`. If `ck_flags_rule` lacks that id, the implementation migration adds it.
- [ ] Re-run is idempotent on `uq_result_crosschecks_kind`. Counts of `result_crosschecks` do not grow.
- [ ] Human `under_review` survives a re-run.
- [ ] After `dismiss_flag`, a re-run does not reopen the same `(rule, subject_type, subject_id)`.
- [ ] Runner inserts zero `review_decisions` rows and never calls `approve_publish`.
- [ ] Each written `result_crosschecks` row has one `provenance_edges` row per compared sheet, each with `subject_type='result_crosscheck'`, `document_id`, `extraction_id`, `method`, `derivation`, and `confidence`. `page` is set when the archive is a paged file. A two-sheet channel compare writes two edges.
- [ ] Fixtures contain no observer name, phone, VIN, or voter name.
- [ ] Tests write an isolated database only. `naijaledger_demo` and live Memgraph stay untouched.
- [ ] This spec PR changes no runtime code, no migration, and not `specs/README.md`.

## 6. Risks & mitigations

- **OCR error read as a polling-unit incident.** Flags stay hypotheses. Humans review election discrepancies. Public copy waits on `approve_publish`.
- **Several EC8A photos disagree.** v1 uses the latest extracted sheet and records the other ids. #59 owns the three-capture rule.
- **0073 unique key vs 0077 “one row per PU”.** This spec follows 0073 `check_kind`. 0077’s adapter must project onto those keys. One election discrepancy table remains.
- **IReV vs collation on one INEC source.** Channel identity is the sheet `source`. A shared `documents.source_id` does not skip the compare.
- **IReV gaps.** `missing_irev` records absence. It is not a finding that the IReV figure was altered.
- **Register on PU vs sheet.** Any compared live extracted sheet can trigger `register_mismatch` on the existing `accredited_le_registered` row. No invented polling-unit count.
- **Party-vote sum as votes cast.** Party votes omit rejected ballots. `votes_cast` uses `total_votes_cast` or `valid_votes + rejected_votes` only.
- **Flag CHECK order.** #58 adds `cross_source_contradiction` if missing; #89 reuses it if already present. `overvote` already exists.
- **PII in observer refs.** Runner stores hashes and document ids only.
- **Schema lag.** Implementation of this spec waits until spec 0073 tables exist. This spec PR does not wait to merge the contract text.
- **Accidental demo / graph write.** Tests and jobs use the isolated database. No Memgraph client in this runner.

## 7. Open questions

None blocking.

Follow-ups, not this ticket: #56 E11.2 Offline-first observer capture app; #57 E11.3 OCR pipeline for EC8A -> figures with provenance; #59 E11.5 Statistical sampling + N-way corroboration backbone; #89 Cross-source contradiction & corroboration framework (election projection adapter); public election dashboard after a human gate. Live IReV ingest stays with the later official loader named in spec 0073 §3.6.
