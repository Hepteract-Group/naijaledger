# Spec 0088 — OCDS identity backfill and duplicate merge

- **Epic / Issue**: E5 / #208
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: yes — when two duplicate awards or contracts have disagreeing decided `review_decisions`, which publication state survives the merge? See §7. The later implementation is a destructive migration and must not self-merge.

## 1. Problem

Loaders still write two Open Contracting Data Standard (OCDS) identity schemes into the same `awards` and `contracts` tables.

Spec 0041 §3.1 already defines the shared keys used by the Open Contracting Partnership (OCP) bulk loader and by live loaders that must converge with that archive:

- Award lookup: `(tender_id, meta->>'ocds_award_id')`, not supplier.
- Contract identity: `meta.ocds_contract_id = {ocid}:{publisher_id}`, with the publisher id kept in `meta.ocds_contract_id_raw`.
- Multi-supplier awards collapse to one row. Extra suppliers’ canonical names go in `meta.additional_supplier_names`.

On `main` at `bd873af`, NOCOPO JSON and several HTML/PDF/XLSX adapters still load with `identity="legacy"`:

- Award lookup includes `supplier_id`.
- Contract lookup is `(agency_id, meta->>'ocds_contract_id', supplier_id)`.
- Contract ids are stored as the publisher printed them (`"1"`, `"0001"`), not `{ocid}:{raw}`.
- `normalize_ocds_release` still emits one award row per supplier.

The same OCID can therefore land twice: once from a live portal and once from an archive, with different contract-id strings and with one award row per supplier. Unique indexes on the 0041 keys cannot be added until those rows are rewritten and true duplicates are merged.

#208 is that rewrite. Spec 0041 covers OCP identity. This spec covers the destructive Postgres migration, the audit table, abort-on-conflict, and the loader switch that must land in the same implementation PR so the next load does not recreate the split.

Issue #208 still names Alembic revisions `0013` / `0014` and `normalize_ocp_release()` as the only OCP gate. Current head is `0016_budget_line_canonical`. `normalize_ocp_release()` still namespaces OCP contract ids and collapses OCP awards. `load_normalized_release` still takes `identity="legacy"|"ocp"`. This spec follows `main`, not the stale revision numbers on the ticket.

Derives from `docs/architecture/SYSTEM_DESIGN.md` §4.5–4.7, `docs/architecture/data-model.md` (awards, contracts, provenance, flags, review), `specs/0011-canonical-finance-schema.md`, `specs/0012-ocds-normalizer.md`, `specs/0013-provenance-subjects.md`, and spec 0041 §3.1.

This spec PR writes the contract only. It does not run the migration, write Memgraph, or touch `naijaledger_demo`.

## 2. Scope & non-scope

- **In scope** (the later implementation PR that satisfies this spec)
  - One Alembic revision after the then-current head (today `0016_budget_line_canonical`). Suggested revision id: `0017_ocds_identity_backfill`. If another revision lands first, this migration revises that new head. Do not reuse the ticket’s `0013`/`0014` numbers.
  - Backfill `contracts.meta.ocds_contract_id` to the 0041 namespaced form.
  - Merge duplicate contracts and duplicate awards under those keys.
  - Abort the whole migration on a value conflict. The upgrade fails and the transaction rolls back.
  - Write every deleted or rewritten row to `ocds_identity_migration_audit` before the change.
  - Repoint every foreign reference before deleting a duplicate, including references #208 omitted: `payments.contract_id` and `site_evidence.award_id`. Both are `ON DELETE RESTRICT`.
  - Create the two partial unique indexes after the merge.
  - In the same implementation PR, make every OCDS loader write the shared keys: namespaced contract ids, one award per `ocds_award_id`, lookup without `supplier_id`. Remove the `normalize_ocp_release()` identity gate. Default `load_normalized_release` to the shared rules.
  - Fixture tests of the full Alembic cycle on a disposable test database.
  - An operator runbook: duplicate report, leftover award-id pairs, backup, dry-run on a restored copy, upgrade, verify, rollback. The runbook is documentation. Running it on a live database is a later operator step.
- **Out of scope**
  - Running the migration in this spec PR, or against any live database as part of writing the spec.
  - Writing live Memgraph. Graph rebuild after a successful upgrade is an operator follow-up that reads Postgres. It is not part of the spec PR.
  - Loading, migrating, or pointing tests at `naijaledger_demo`.
  - Rewriting award ids across loaders. Those strings stay as stored. Unique index uses the stored `ocds_award_id`. #208 success is limited to identical stored `ocds_award_id` strings. Leftover pairs are named in §3.1 and the runbook.
  - Party merge, `party_match_proposals`, or changing `parties`.
  - Public URL redirects for deleted award or contract UUIDs.
  - Changing public API payloads, publication gates, or `review_decisions` policy.
  - New state loaders (#199, #201, #235, #239).
  - Changing tender identity. `tenders.ocid` is already unique.

## 3. Design

The migration is one transaction. Any abort rolls the transaction back. A failed run leaves `awards`, `contracts`, and every referencing table unchanged, aside from Alembic’s version table if the revision never commits.

```text
create ocds_identity_migration_audit
preflight conflict queries          → abort, no row writes
snapshot + backfill contract ids
merge duplicate awards              → abort on conflict
repoint contracts.award_id
compare contract award_id           → abort if still different
repoint site_evidence.award_id
merge duplicate contracts           → abort on conflict
repoint payments.contract_id
repoint provenance_edges / flags / review_decisions
delete duplicate award and contract rows
create unique partial indexes
```

Loader identity changes ship in the same implementation PR, after the schema revision exists. Unique indexes make a later `identity="legacy"` insert fail when the supplier string drifts.

### 3.1 Shared identity after this migration

These rules match spec 0041 §3.1. After the implementation PR they apply to every OCDS loader, not only OCP / Osun / Ebonyi.

| Object | Stored key | Rule |
| --- | --- | --- |
| Tender | `tenders.ocid` | Unchanged. |
| Award | `(tender_id, meta->>'ocds_award_id')` | One row. `supplier_id` is the primary supplier and may be updated later. |
| Contract | `(agency_id, meta->>'ocds_contract_id')` | `ocds_contract_id` is `{ocid}:{publisher_id}` when the contract is linked to an award whose tender has an `ocid`. |

Prefix checks use `starts_with`, not `LIKE`. An `ocid` that contains `_` or `%` must not match another prefix.

Contract namespace for a **linked** contract (`award_id IS NOT NULL`):

- If `starts_with(meta.ocds_contract_id, ocid || ':')`, leave it.
- Otherwise set `meta.ocds_contract_id` to `{ocid}:{raw}` and `meta.ocds_contract_id_raw` to the previous publisher id.
- Do not double-prefix.

Unlinked contract rewrite rule. Upgrade, preflight simulation, and acceptance criteria all use this one rule:

- When `award_id IS NULL`, set `meta.ocds_contract_id` to `unlinked:{contract.id}`.
- Do this even if the stored id already starts with `{ocid}:` or with some other `unlinked:` value.
- Skip the rewrite only when the stored id is already exactly `unlinked:{contract.id}`.
- Keep any previous id in `meta.ocds_contract_id_raw`.
- The row uuid makes this key unique. Unlinked rows are not merged with each other.

Linked contract whose tender has a null or empty `ocid`: abort. Do not invent an `ocid`.

Linked contract with a null or empty `meta.ocds_contract_id`: treat the publisher id as `missing:{contract.id}`, then namespace it. Record the rewrite in the audit table.

If a **linked** stored contract id already has a colon prefix that is not `{this tender ocid}:` and is not `unlinked:`, abort. In SQL that is: the stored id contains `:`, `starts_with(stored_id, ocid || ':')` is false, and `starts_with(stored_id, 'unlinked:')` is false. Preflight and the upgrade both abort on that case. A failed upgrade leaves the seed rows unchanged.

Awards with a null `meta.ocds_award_id` stay outside the unique index (`WHERE meta->>'ocds_award_id' IS NOT NULL`). Do not invent award ids in the migration. The loader switch must keep writing a non-null id for new rows, as 0041 already requires on the OCP path.

Award-id strings are not rewritten. #208’s duplicate-award check holds only when the stored `ocds_award_id` strings are identical. On `main` at `bd873af`, these leftover pairs can remain as two award rows for one OCID after this migration:

| Leftover pair | Stored `ocds_award_id` forms |
| --- | --- |
| Ekiti HTML vs Osun / Kogi / Sokoto / Benue HTML | `{ocid}-award` vs `{ocid}:award:0` |
| Anambra HTML vs those same `:award:0` loaders | `{ocid}-award` vs `{ocid}:award:0` |
| Lagos award register vs those same `:award:0` loaders | `{ocid}-award` vs `{ocid}:award:0` |
| Jigawa contracts HTML vs those same `:award:0` loaders | `{ocid}-award` vs `{ocid}:award:0` |
| OCP Edo publisher award id vs a `:award:0` live HTML row for the same OCID | `{ocid}-award` vs `{ocid}:award:0` |
| Either synthetic form vs a publisher OCDS award id that is not that synthetic string | `{ocid}-award` or `{ocid}:award:0` vs the publisher id |

The runbook duplicate report must list these leftover pairs. Cross-loader award-id alignment is a later ticket if those sources must converge on one award key.

### 3.2 Abort-on-conflict

A **conflict** is two rows in the same merge group that both have a non-null value for a compared field, and those values are not equal.

Award compared fields:

- `value_amount`
- `currency`
- `awarded_at`
- `place_lat`
- `place_lng`
- `place_address`
- `place_confidence`

Contract compared fields, except `award_id`:

- `value_amount`
- `currency`
- `signed_at`
- `status`
- `period` (JSONB equality)

`award_id` is compared only after award merge and after `contracts.award_id` is repointed to the keeper award. Two contracts that share a namespaced key and were each linked to one of two duplicate awards must not abort at preflight, because those `award_id` values differ only until the award merge. After the repoint, if the post-repoint `award_id` values in a contract merge group still differ, abort.

Place fields are included because spec 0054 stores site pins on the award. Dropping a pin during a merge would destroy evidence. `place_confidence` is a compared field, so two pins with the same lat, lng, and address still abort when the confidence values differ.

If the keeper award has a null `place_lat` and a duplicate has a pin, copy `place_lat`, `place_lng`, `place_address`, and `place_confidence` onto the keeper and audit that rewrite.

Null versus non-null is not a conflict. The keeper keeps its non-null value. If the keeper’s field is null and a duplicate’s field is non-null, copy that non-null value onto the keeper and audit the keeper rewrite.

`currency` is `NOT NULL` with default `NGN`. Two different currency strings abort.

Differing `supplier_id` is the merge case for awards that share `(tender_id, ocds_award_id)`, and for contracts that share `(agency_id, namespaced ocds_contract_id)`. The keeper keeps its `supplier_id`. For awards, other suppliers’ canonical names are appended to `meta.additional_supplier_names`.

`meta` merge, same for awards and contracts:

- Shallow-merge every duplicate `meta` key onto the keeper.
- Abort when the same key has two different non-null values, except `source_kind` and `additional_supplier_names`. Those two keys already have merge rules below.
- `additional_supplier_names` follows §3.3.
- `source_kind` is not a conflict field. After a successful merge, if any row in the group has `meta.source_kind = live_portal`, the keeper’s `source_kind` becomes `live_portal`. That keeps spec 0041’s live-beats-archive rule after the rows become one.
- Archive-only keys are `ocp_publication_id`, `ocp_retrieved_on`, and `attribution`, the same set as current OCP load. If the keeper’s `source_kind` becomes `live_portal`, keep archive-only keys that were already on the keeper and do not copy those keys from a duplicate. A keeper whose `source_kind` becomes `live_portal` must not gain archive-only keys from the merge.

#208 required abort-on-conflict. A conflict raises, the transaction rolls back, and the upgrade fails. The keeper stays the oldest row only when the compared fields agree.

Preflight runs the conflict queries before any rewrite, except the contract `award_id` check, which runs after award merge and `contracts.award_id` repoint. The merge steps check again immediately before writing, so a race cannot skip the rule.

### 3.3 Keeper and supplier flatten

Within a merge group, the keeper is the oldest row: `ORDER BY created_at ASC, id ASC`.

Award flatten:

- Collect extra supplier canonical names from every non-keeper row’s party, plus any existing `additional_supplier_names` on every row in the group.
- If a stored `additional_supplier_names` value is a nested array, flatten it to a list of strings.
- Drop the keeper’s own canonical name from the extra list.
- De-duplicate, preserving first-seen order.
- Write a JSON array of strings. Never write a nested array.
- #208 said `additional_supplier_refs`. Spec 0041 and current OCP code store `additional_supplier_names`. This spec keeps `additional_supplier_names`.

Do not merge parties. Extra supplier party rows stay.

### 3.4 Repoint, then delete

Delete is last. `ON DELETE RESTRICT` will refuse a delete that still has children.

Required repoints, in this order:

1. `contracts.award_id` from a duplicate award to the keeper award.
2. After that repoint, compare contract `award_id` in each contract merge group. Abort if the post-repoint values still differ.
3. `site_evidence.award_id` from a duplicate award to the keeper award.
4. `payments.contract_id` from a duplicate contract to the keeper contract.
5. `provenance_edges.subject_id` where `subject_type` is `award` or `contract`.
6. `flags.subject_id` where `subject_type` is `award` or `contract`.
7. `review_decisions.subject_id` where `subject_type` is `award` or `contract`. That column has no foreign key. Handle it in SQL anyway.

Flag uniqueness on `main` is `uq_flags_open_rule_subject`: unique `(rule, subject_type, subject_id)` **where `status = 'open'`**. Dismissed and confirmed rows may share that triple. Spec 0017 sticky dismissal also blocks a new open flag when a row already has `dismissed` or `confirmed` for that `(rule, subject_type, subject_id)`. After repoint:

- If the keeper already has an open flag for that rule, audit-delete the duplicate’s open flag.
- If either row in the merge group has `dismissed` or `confirmed` for that rule, audit-delete any remaining `open` flag for that rule on the keeper. Keep the dismissed and confirmed rows. Do not change their status or evidence.
- That covers both directions: keeper `dismissed` or `confirmed` plus duplicate `open`, and keeper `open` plus duplicate `dismissed` or `confirmed`.

Review uniqueness on `main` is `uq_review_decisions_pending_subject`: unique `(subject_type, subject_id)` **where `decision = 'pending'`**. After repoint:

- If both keeper and duplicate have a pending row, audit-delete the duplicate pending row. Keep the keeper pending row.
- Repoint decided rows. Do not change `decision`, `reviewer`, `rationale`, or `decided_at`.
- Disagreeing decided reviews on keeper and duplicate are an open human question in §7. This spec does not pick a publication state for that case.

Provenance edges have no unique subject key. `find_provenance_edge` treats `(extraction_id, subject_type, subject_id)` as the lookup. After repoint, if two edges share that triple, keep the oldest edge and audit-delete the other. Document id and extraction id stay.

`site_evidence` has no unique `(award_id, device_hash)` constraint (only a non-unique index). Repoint every row. Do not drop a submission.

Then delete the duplicate award and contract rows. Each deleted row is already in the audit table.

Public pages that used a deleted UUID will 404 after the implementation lands. Redirects are out of scope. The runbook must say that.

### 3.5 Unique indexes

Create these only after the merge succeeds:

```sql
CREATE UNIQUE INDEX ix_awards_tender_ocds_id
  ON awards (tender_id, (meta->>'ocds_award_id'))
  WHERE meta->>'ocds_award_id' IS NOT NULL;

CREATE UNIQUE INDEX ix_contracts_agency_ocds_id
  ON contracts (agency_id, (meta->>'ocds_contract_id'))
  WHERE meta->>'ocds_contract_id' IS NOT NULL;
```

If either `CREATE UNIQUE INDEX` fails, the transaction rolls back.

### 3.6 Loader switch in the same implementation PR

Unique indexes are unsafe while any loader still looks up by supplier or writes un-namespaced contract ids.

The implementation PR must:

- Namespace contract ids on every OCDS write path, with `ocds_contract_id_raw`, using the 0041 rules. Missing publisher ids become `contract:{index}` before namespacing, as 0041 already specifies for OCP.
- Collapse multi-supplier awards to one normalized award per `ocds_award_id` before load. Extra names go in `additional_supplier_names`.
- Look up awards and contracts without `supplier_id`.
- Use null-never-erases and shallow `meta` merge for every OCDS load, matching 0041 `identity="ocp"`.
- Keep live-beats-archive when `source_kind` is `live_portal`.
- Stamp `source_kind=live_portal` on live HTML/PDF/XLSX award loads. Archive OCP loads keep `ocp_registry`.
- Delete `normalize_ocp_release()` as an identity gate. `ocp_load.py` uses the shared normalize path. Edo flatten and licence gating stay.
- Change adapters that still pass `identity="legacy"` (Ekiti, Kogi, Sokoto, Benue, Adamawa, Lagos, Jigawa, generic JSON / NOCOPO) onto the shared path.
- Stop emitting a second award row per supplier from `normalize_ocds_release`.
- Update tests that currently pin legacy overwrite-with-null and wholesale `meta` replace. Those tests encode the split this migration retires.
- Update spec 0041 §3.1 in the implementation PR so the dual `identity` switch is marked retired. This spec PR does not edit 0041.

Do not rewrite existing `{ocid}-award` strings to `{ocid}:award:0` in the migration. A later loader that still emits `{ocid}-award` keeps matching its own rows. Cross-loader award-id alignment is a separate ticket if a pair of sources must converge on one award key. See the leftover pairs in §3.1.

### 3.7 Downgrade and rollback

Alembic downgrade, used by tests:

1. Drop the two unique indexes.
2. Restore rewritten and deleted rows from `ocds_identity_migration_audit`, newest audit row first, including original `meta` and original foreign keys.
3. Fail the downgrade if a restore would violate a foreign key or unique constraint.
4. Drop `ocds_identity_migration_audit` only after restore succeeds.

Production rollback is restore of the pre-migration backup named in the runbook. Alembic downgrade is not the production plan. The runbook must say that.

Keep the audit table after a successful upgrade. It is the record of deleted evidentiary rows.

### 3.8 Tests and databases

Migration tests use the engine pytest database (`DATABASE_URL`). They must not use `naijaledger_demo`. They must not open Memgraph.

The ticket’s sketch (`downgrade` to `0013`, upgrade to `0014`) is replaced by:

1. Upgrade the test database to the current head before this revision.
2. Seed legacy-shaped rows: un-namespaced contract ids; two awards with the same `(tender_id, ocds_award_id)` and different suppliers; two contracts that each point at one of those awards and that become the same namespaced key; provenance edges, flags, review decisions, a payment, and a site-evidence row pointing at the duplicates.
3. Upgrade to this revision.
4. Assert namespaced ids, one award, one contract, flat `additional_supplier_names`, repointed children, unique indexes, audit rows.
5. Reload the same fixture through the shared loader. Assert award and contract counts do not rise.
6. Downgrade this revision. Assert restored rows or a failed downgrade with the audit table still present.
7. Upgrade again. Assert the second upgrade succeeds.

A second test seeds a conflict (`value_amount` differs). Upgrade must fail. Award and contract counts stay at the seed values. The audit table is empty or absent after rollback.

A third test seeds two duplicate awards plus two contracts that become one namespaced key. Upgrade must succeed. One award and one contract remain. Both former contract `award_id` values now point at the keeper award.

A fourth test seeds a linked contract whose stored id has a colon prefix that is not this tender `ocid` and is not `unlinked:`. Upgrade must fail. Seed award and contract rows stay unchanged.

### 3.9 Operator runbook (documentation only)

The implementation PR adds a runbook. This spec PR does not run it.

1. Run the duplicate-report queries in §4.4. Stop if a conflict query returns any row. Also list leftover award-id pairs from §3.1. Those pairs are not merged by this migration.
2. Back up `awards`, `contracts`, `payments`, `site_evidence`, `provenance_edges`, `flags`, `review_decisions`.
3. Restore that backup onto a staging database. Run the upgrade there first.
4. Run the upgrade on the target database only after staging succeeds.
5. Re-run the duplicate-report queries. Expect zero groups with `count(*) > 1` among identical stored `ocds_award_id` strings and among namespaced contract keys. Leftover award-id pairs from §3.1 may still appear as separate rows. Spot-check a repointed provenance edge and a namespaced contract id.
6. Rebuild the finance graph from Postgres as a separate operator step. Do not do that from the spec PR. Do not point the rebuild at a test graph by accident; live rebuild rules stay in spec 0068.
7. Rollback: restore the backup.

## 4. Data contracts / schemas

### 4.1 `ocds_identity_migration_audit`

```sql
CREATE TABLE ocds_identity_migration_audit (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  deleted_at timestamptz NOT NULL DEFAULT now(),
  table_name text NOT NULL,
  row_id uuid NOT NULL,
  row_data jsonb NOT NULL,
  merged_into_id uuid NULL,
  reason text NOT NULL
);

CREATE INDEX ix_ocds_identity_migration_audit_row
  ON ocds_identity_migration_audit (table_name, row_id);
```

| Column | Meaning |
| --- | --- |
| `deleted_at` | When the audit row was written. |
| `table_name` | `awards`, `contracts`, `provenance_edges`, `flags`, `review_decisions`, `payments`, or `site_evidence`. |
| `row_id` | Primary key of the row as it existed before the change. |
| `row_data` | Full row snapshot (`to_jsonb(row)`). |
| `merged_into_id` | Keeper id for a merge or repoint. Same as `row_id` for an in-place rewrite. Null when the audited row is itself deleted and has no keeper (should not happen for awards/contracts). |
| `reason` | One of `backfill_contract_id`, `merge_award`, `merge_contract`, `repoint`, `dedupe_open_flag`, `dedupe_pending_review`, `dedupe_provenance_edge`, `keeper_fill`. |

Write the audit row **before** the update or delete it describes.

### 4.2 Contract `meta` after backfill

| Key | Linked contract | Unlinked contract |
| --- | --- | --- |
| `ocds_contract_id` | `{ocid}:{raw}` | `unlinked:{contract.id}` |
| `ocds_contract_id_raw` | publisher id as previously stored | previous id, or omitted if there was none |

Linked idempotent guard: skip namespacing when `starts_with(ocds_contract_id, ocid || ':')`.

Unlinked rule, matching §3.1: always write `unlinked:{contract.id}` when `award_id IS NULL`, unless that exact value is already stored. Do not skip an unlinked row because the stored id starts with `{ocid}:` or with `unlinked:`.

### 4.3 Award and contract `meta` after merge

Shallow-merge duplicate `meta` onto the keeper, as §3.2. Other keys, including `ocp_retrieved_on` and live-only keys, stay unless two different non-null values abort the merge.

| Key | Rule |
| --- | --- |
| `ocds_award_id` | Unchanged. |
| `additional_supplier_names` | Flat JSON array of strings, or omitted when there are no extra suppliers. |
| `source_kind` | `live_portal` if any row in the group was `live_portal`. |
| `ocp_publication_id`, `ocp_retrieved_on`, `attribution` | If the keeper `source_kind` becomes `live_portal`, keep only the archive-only keys that were already on the keeper. Do not copy them from a duplicate. |
| Other keys | Copy a non-null duplicate value onto a null keeper key. Abort on two different non-null values. |

### 4.4 Preflight queries

Duplicate awards:

```sql
SELECT tender_id, meta->>'ocds_award_id' AS ocds_award_id,
       count(*) AS n, array_agg(id ORDER BY created_at, id) AS ids
FROM awards
WHERE meta->>'ocds_award_id' IS NOT NULL
GROUP BY tender_id, meta->>'ocds_award_id'
HAVING count(*) > 1;
```

Linked contracts whose stored id has a foreign colon prefix abort:

```sql
SELECT c.id, c.meta->>'ocds_contract_id' AS stored_id, t.ocid
FROM contracts c
JOIN awards a ON a.id = c.award_id
JOIN tenders t ON t.id = a.tender_id
WHERE c.award_id IS NOT NULL
  AND t.ocid IS NOT NULL
  AND btrim(t.ocid) <> ''
  AND c.meta->>'ocds_contract_id' IS NOT NULL
  AND position(':' IN (c.meta->>'ocds_contract_id')) > 0
  AND NOT starts_with(c.meta->>'ocds_contract_id', t.ocid || ':')
  AND NOT starts_with(c.meta->>'ocds_contract_id', 'unlinked:');
```

Any row from that query aborts the upgrade.

Duplicate contracts after a namespacing simulation (the upgrade must compute the post-backfill id the same way as §3.1):

```sql
WITH simulated_contract_keys AS (
  SELECT
    c.id,
    c.agency_id,
    c.created_at,
    CASE
      WHEN c.award_id IS NULL THEN 'unlinked:' || c.id::text
      WHEN t.ocid IS NULL OR btrim(t.ocid) = '' THEN NULL
      WHEN starts_with(c.meta->>'ocds_contract_id', t.ocid || ':')
        THEN c.meta->>'ocds_contract_id'
      WHEN c.meta->>'ocds_contract_id' IS NULL
        OR btrim(c.meta->>'ocds_contract_id') = ''
        THEN t.ocid || ':missing:' || c.id::text
      ELSE t.ocid || ':' || (c.meta->>'ocds_contract_id')
    END AS namespaced_id
  FROM contracts c
  LEFT JOIN awards a ON a.id = c.award_id
  LEFT JOIN tenders t ON t.id = a.tender_id
)
SELECT agency_id, namespaced_id, count(*) AS n,
       array_agg(id ORDER BY created_at, id) AS ids
FROM simulated_contract_keys
WHERE namespaced_id IS NOT NULL
GROUP BY agency_id, namespaced_id
HAVING count(*) > 1;
```

The simulation uses the unlinked rewrite rule from §3.1. It does not skip an unlinked stored id that already starts with `{ocid}:`.

Conflict: for each duplicate group, any compared field from §3.2 with two distinct non-null values. Award `place_confidence` is included. Contract `award_id` is not checked in this preflight. Any such group aborts the upgrade.

Linked contracts whose tender `ocid` is null also abort.

After award merge and `contracts.award_id` repoint, compare `award_id` inside each contract merge group. Distinct non-null post-repoint `award_id` values abort.

### 4.5 Loader contract after the implementation PR

`load_normalized_release` no longer needs a `"legacy"` mode. If the argument remains, the default and every production caller use the shared rules in §3.1.

A second load of the same release must not insert a second award or contract for the same shared key.

## 5. Acceptance criteria (testable)

Each item maps to an automated test on a disposable pytest database, except the runbook item, which is a docs check.

- [ ] After upgrade, every contract with a non-null `award_id` whose tender has an `ocid` has `meta.ocds_contract_id` starting with `{ocid}:` via `starts_with`, and `meta.ocds_contract_id_raw` holds the pre-migration publisher id when that id was not already namespaced.
- [ ] After upgrade, every contract with `award_id IS NULL` has `meta.ocds_contract_id = 'unlinked:' || id::text`, including a seed row whose stored id previously started with `{ocid}:` or `unlinked:`.
- [ ] Applying the contract-id backfill twice on the same rows leaves `meta.ocds_contract_id` unchanged (idempotent guard). Alembic itself will not re-run a committed revision.
- [ ] Two awards that share `(tender_id, ocds_award_id)` and differ only by `supplier_id` become one row. The keeper is the oldest. `additional_supplier_names` is a flat string array that includes the other supplier’s canonical name.
- [ ] Nested `additional_supplier_names` on a seed row come out flat after upgrade.
- [ ] Two duplicate awards plus two contracts that each point at one of those awards and that become the same namespaced key merge successfully. One award and one contract remain. Both former contract `award_id` values now point at the keeper award.
- [ ] Two contracts that share `(agency_id, namespaced ocds_contract_id)` become one row. The keeper is the oldest.
- [ ] `contracts.award_id`, `site_evidence.award_id`, and `payments.contract_id` that pointed at a deleted duplicate now point at the keeper.
- [ ] `provenance_edges`, `flags`, and `review_decisions` with `subject_type` `award` or `contract` that pointed at a deleted duplicate now point at the keeper, except rows removed by the open-flag, pending-review, or provenance de-dupe rules in §3.4. Those removals have audit rows.
- [ ] Two open flags with the same `(rule, subject_type)` on keeper and duplicate leave one open flag on the keeper.
- [ ] If the keeper already has a `dismissed` or `confirmed` flag for that rule, the duplicate open flag is audit-deleted. The keeper dismissed or confirmed row is unchanged.
- [ ] If the keeper has an `open` flag for a rule and the duplicate has `dismissed` or `confirmed` for that rule, the keeper open flag is audit-deleted. The duplicate dismissed or confirmed row remains on the keeper id, with status and evidence unchanged.
- [ ] Two pending review rows on keeper and duplicate leave one pending row on the keeper. Decided rows from both sides remain, now on the keeper id. No `decision` value changes. This criterion does not settle disagreeing decided reviews; that question stays open in §7.
- [ ] Seed two awards in one group with different non-null `value_amount`. Upgrade fails. Both seed awards still exist. No unique index from this spec exists.
- [ ] Seed two awards in one group with different non-null `place_lat`. Upgrade fails the same way.
- [ ] Seed two awards in one group with the same pin coordinates and address and different non-null `place_confidence`. Upgrade fails the same way.
- [ ] Seed two contracts in one group with different non-null `signed_at`. Upgrade fails. Both seed contracts still exist.
- [ ] Seed a linked contract whose stored id has a colon prefix that is not this tender `ocid` and is not `unlinked:`. Upgrade fails. Seed award and contract rows stay unchanged.
- [ ] Seed two duplicate rows whose `meta` shares a key other than `source_kind` or `additional_supplier_names` with two different non-null values. Upgrade fails and seed rows stay unchanged.
- [ ] Seed an archive duplicate that has `ocp_retrieved_on` and a live duplicate with `source_kind = live_portal`. After merge, the keeper `source_kind` is `live_portal` and the keeper does not gain `ocp_retrieved_on` from the archive row.
- [ ] After a successful upgrade, `ix_awards_tender_ocds_id` and `ix_contracts_agency_ocds_id` exist. Inserting a second award with the same `(tender_id, ocds_award_id)` fails.
- [ ] Every deleted award and contract has an `ocds_identity_migration_audit` row whose `row_data` contains the deleted primary key.
- [ ] Downgrade restores the seeded duplicate rows from the audit table, or fails without dropping the audit table.
- [ ] Upgrade, then shared-loader reload of the same NOCOPO-style fixture, does not increase award or contract counts.
- [ ] `normalize_ocp_release` is gone as an identity gate. A multi-supplier OCDS fixture loads one award row. `ocp_load` still flattens the Edo wrapper.
- [ ] Existing OCP live-beats-archive behaviour still holds: a stored `live_portal` amount is not replaced by a later archive amount for the same shared key.
- [ ] Migration tests do not connect to `naijaledger_demo` and do not open Memgraph.
- [ ] The implementation PR contains a runbook with the §3.9 steps, the §4.4 queries, the §3.1 leftover award-id pairs, backup tables, staging dry-run, UUID 404 note, graph rebuild as a separate operator step, and production rollback by backup restore.
- [ ] This spec PR contains only spec text. It does not add an Alembic revision and does not run `alembic upgrade`.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Merge drops a real amount or pin difference | Abort-on-conflict on the §3.2 fields, including `place_confidence`. Preflight before writes. Transaction rollback. |
| Preflight aborts two contracts that should merge after award merge | Compare contract `award_id` only after award merge and `contracts.award_id` repoint. |
| `LIKE` treats `_` or `%` in an `ocid` as a wildcard | Use `starts_with` for the `{ocid}:` prefix. |
| A stored contract id with a foreign colon prefix is silently re-namespaced | Preflight and upgrade abort. Failed upgrade leaves seed rows unchanged. |
| An open flag survives beside a dismissed or confirmed flag for the same rule | If either row in the merge group has `dismissed` or `confirmed`, audit-delete any remaining open flag for that rule on the keeper. Keep dismissed and confirmed rows unchanged. |
| Merge drops archive `meta` keys | Shallow-merge duplicate `meta`. Abort on two different non-null values, except `source_kind` and `additional_supplier_names`. |
| Archive-only keys land on a live keeper | Keep archive-only keys off a keeper whose `source_kind` becomes `live_portal`. |
| Delete fails or orphans children | Repoint `payments`, `site_evidence`, provenance, flags, and reviews first. Both money and site-evidence FKs are `RESTRICT`. |
| Unique index added while legacy loaders still insert by supplier | Loader switch in the same implementation PR. Reload test after upgrade. |
| Contract ids `"1"` from two tenders collide under one agency | Namespace with `{ocid}:` before the unique index. |
| Live amount overwritten by archive after rows merge | Keeper `source_kind` becomes `live_portal` if any duplicate was live. Loader still applies live-beats-archive. |
| Public links to deleted UUIDs break | Runbook note. Redirects out of scope. |
| Graph still shows deleted award nodes | Operator graph rebuild after upgrade. Spec PR does not write Memgraph. |
| Tests wipe a demo or live database | Pytest database only. No `naijaledger_demo`. |
| Downgrade cannot reconstruct a merge | Audit snapshots before every change. Production rollback is backup restore. |
| Award ids still differ across loaders | #208 success is limited to identical stored `ocds_award_id` strings. Leftover pairs are named in §3.1 and listed in the runbook. |
| Disagreeing decided `review_decisions` change publication | Open question in §7. Do not pick a winner in this spec. |

## 7. Open questions

Blocking:

- When two duplicate awards or contracts have disagreeing decided `review_decisions`, which publication state survives the merge?

Settled for this spec:

- Conflict policy is abort. The upgrade fails and rolls back.
- Deleted and rewritten rows go to `ocds_identity_migration_audit`.
- Extra suppliers stay in `additional_supplier_names`, matching spec 0041.
- Current Alembic head is `0016_budget_line_canonical`, not the ticket’s `0013`.
- Unlinked contracts always rewrite to `unlinked:{contract.id}`.
- Implementation of this spec is a later PR. That PR is a destructive migration and must not self-merge.
