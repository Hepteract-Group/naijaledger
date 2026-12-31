# Spec 0074 — Merkle transparency log + periodic public anchoring

- **Epic / Issue**: E12.1 / #60 (part of #12)
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: yes — the public place where tree roots are published is not decided in the design docs (see §7). Log construction, proofs, and local checkpoints can be specified now. A live publisher must not ship until that place is chosen.

## 1. Problem

NaijaLedger already hashes every archived artifact with SHA-256 and stores the bytes in the MinIO write-once archive (`specs/0002`, `specs/0003`, `specs/0007`). That proves a stored object matches its recorded digest. It does not prove that NaijaLedger itself left the set of captured artifacts unchanged. A later rewrite of `documents.sha256`, a silent drop of a document row, or a swap of archived bytes would still look consistent inside one database.

`SYSTEM_DESIGN.md` §5.2 requires a Certificate Transparency-style Merkle log: hash every artifact at capture, append those hashes to the log, and periodically anchor the tree root in public. The threat-model row "You faked the data" names this log, open methodology, and provenance as the mitigation (`SYSTEM_DESIGN.md` §9). `data-model.md` sketches a `transparency_log` table (`leaf_hash, tree_size, root_hash, anchored_at, anchor_ref`). That sketch is not a contract. ROADMAP E12.1 marks the work `[S]`.

The design docs do **not** name the public anchor location. They also do not choose a chain, a timestamp vendor, or a third-party log operator. Spec `0002` deferred mirroring/IPFS. This spec therefore specifies the log, the proofs, signed checkpoints, and an append-only local record of intended anchors. It leaves the public publication place as an open question. It does not invent a blockchain or a vendor.

## 2. Scope & non-scope

- **In scope**
  - Append-only Merkle log of archived **document** content hashes (every `documents` row).
  - RFC 6962 Merkle Tree Hash, leaf hashing, inclusion proofs, and consistency proofs, using SHA-256.
  - Idempotent append on first document insert, plus a backfill of existing documents.
  - Periodic signed tree heads stored in Postgres.
  - Read-only public API for the current head, a leaf, an inclusion proof, and a consistency proof.
  - A job that writes a local checkpoint and, until §7 is answered, records the anchor attempt as `pending` with no external publish.
  - Privacy: leaves carry hashes and document ids only. No observer identity, GPS, captions, `device_hash`, archive bytes, or `archive_key`.
  - Tests against RFC 6962 hashing rules. Isolated databases. No `naijaledger_demo` wipe. No live Memgraph write.
- **Out of scope**
  - Choosing or integrating a blockchain, public ledger, timestamp authority, IPFS pin, Certificate Transparency log operator, or any other external publisher.
  - Publishing claims, stories, or flags. The log proves artifact presence. It does not make a number true (P3 stays with `review_decisions`).
  - Logging derived rows (`extractions`, canonical finance tables, `flags`, graph projections). Those remain rebuildable from archived documents (P6).
  - Logging failed fetches (no archived bytes, no `documents` row).
  - Election capture app, EC8A OCR, and polling-unit results (E11). When those paths create a `documents` row, the same append hook covers them.
  - Serving MinIO object bytes on the public API.
  - Multi-region mirrors (already deferred in `specs/0002`).
  - Key-management product or HSM. v1 reads a signing key from the environment.
  - Admin UI (#102).
  - Observability product (#61).

## 3. Design

### 3.1 What is logged

A **leaf** is one archived artifact, identified by `documents.sha256` (64 lowercase hex characters, unique today).

```text
successful fetch / upload
  → WORM store (sha256/<hash>)
  → fetch_records
  → documents upsert (unique sha256)
  → if the document row was created: append one transparency-log leaf
```

Rules:

1. Append only after a `documents` row exists. The leaf's payload is that row's `sha256`.
2. The same bytes re-fetched produce `created=false` on document upsert (`specs/0007`). Do not append a second leaf.
3. Failed fetches write `fetch_records` with no document. Do not append.
4. Site-evidence photos and other loaders that already call `upsert_document_from_fetch` use the same hook. Do not add a second log.
5. Hook the append inside `upsert_document_from_fetch` when `created=true`, in the **same database transaction** as the document insert. A capture that stored a new document and failed to append is a failed capture, not a silent gap.
6. Backfill walks existing `documents` that have no leaf, ordered by `created_at ASC`, then `id ASC`, and appends in that order. Re-running backfill is a no-op for documents already logged.
7. Leaves are never updated or deleted. Evidentiary tables stay append-only (`data-model.md` conventions). A retracted document, if that ever happens, stays in the log; retraction is a later row elsewhere, not a log rewrite.

The current `data-model.md` line mixes leaf fields and checkpoint fields on one table. Implementation splits them: leaves, signed heads, and anchor records. The implementation PR updates that sketch in `docs/architecture/data-model.md` so the design doc matches the contract.

### 3.2 Merkle tree (RFC 6962)

Hash function: SHA-256, same family as `content_hash` in the archive module.

Let `d(i)` be the 32 raw bytes of leaf `i`'s document SHA-256 (decoded from the 64-char hex). Let `n` be the tree size (leaf count).

```text
MTH({})           = SHA-256("")                          # empty tree
MTH({d(0)})       = SHA-256(0x00 || d(0))
MTH(D[n]), n > 1  = SHA-256(0x01 || MTH(D[0:k]) || MTH(D[k:n]))
                    where k is the largest power of two strictly less than n
```

- Leaf hash stored on the leaf row is `SHA-256(0x00 || d(i))`, hex-encoded.
- Interior nodes use the `0x01` prefix. A verifier that hashes two children without the prefix must fail the proof tests.
- `root_hash` is `MTH` of the current leaf list, hex-encoded.
- Inclusion proof for leaf index `m` at tree size `n`: the RFC 6962 audit path. The verifier recomputes the root from `d(m)` and the path and compares it to a signed head for that `n`. Heads that share a `tree_size` must share that size's `root_hash`.
- Consistency proof from size `n1` to size `n2` (`0 < n1 ≤ n2`): the RFC 6962 consistency path. It must show that the earlier tree is a prefix of the later tree.

Pure functions own hashing and proofs. Database and HTTP stay at the edges.

### 3.3 Signed tree heads

A **tree head** is an append-only signed checkpoint of the log. It is identified by `tree_size` plus `created_at`. More than one head may share a `tree_size` when a later periodic checkpoint re-signs the same size. Each head keeps its own `created_at`.

| Field | Meaning |
| --- | --- |
| `tree_size` | Leaf count `n`. Not unique on its own |
| `root_hash` | `MTH` at that size, 64 lowercase hex |
| `created_at` | UTC timestamp of the checkpoint. Together with `tree_size` this identifies the head |
| `signature` | Detached signature over the canonical head bytes |
| `key_id` | Identifier of the verifying public key |

Canonical head bytes (UTF-8, no extra whitespace):

```text
naijaledger-sth-v1\n
<tree_size>\n
<root_hash>\n
<created_at ISO-8601 UTC, seconds precision, trailing Z>\n
```

Signature algorithm: Ed25519. The private key is read from `TRANSPARENCY_LOG_SIGNING_KEY` (32-byte seed, hex or standard base64). The matching public key is published on the transparency API. The private key never appears in logs, API responses, the repo, or `anchor_ref`.

If the signing key is unset:

- Local tests may inject a fixture key.
- The checkpoint job fails closed. It does not write an unsigned head and call it signed.
- The public API may still return the current unsigned size and root for operator debugging **only** when a setting `TRANSPARENCY_LOG_ALLOW_UNSIGNED_HEAD=true` is set. Default is false. Production must leave the default.

Heads are append-only. A new head may only be written when `tree_size` is greater than or equal to the latest stored head, and the consistency proof from the previous head to the new head verifies. When `tree_size` is unchanged, that check is an equality of roots: the new `root_hash` must equal the previous head's `root_hash`. A smaller size, a changed root at the same size, or a root that is not a prefix extension, is a hard error. Insert a new row. Do not overwrite an earlier head.

### 3.4 Periodic checkpoint and anchoring

Reuse the existing Postgres `jobs` worker (`specs/0010`). Add two kinds:

| Kind | When | What it does |
| --- | --- | --- |
| `transparency_backfill` | Operator / migrate follow-up | Append missing document leaves in the stable order in §3.1 |
| `transparency_checkpoint` | Periodic | Compute the current root, write a signed head if the size grew or the last head is older than the checkpoint interval, then attempt an anchor |

Default checkpoint interval: **24 hours** (`TRANSPARENCY_CHECKPOINT_INTERVAL_SECONDS`, default `86400`). The job is also safe to run more often: if the tree size is unchanged and the last head is younger than the interval, it exits successfully with no new head. If the interval has elapsed and the size is unchanged, the job still writes a new signed head at that same `tree_size`, with a new `created_at`. The earlier head stays in the table.

**Anchoring**, until §7 is answered:

1. After a signed head is stored, insert a `transparency_anchors` row with `status=pending`, `tree_size`, `root_hash`, `head_id`, and `anchor_ref` null.
2. Do **not** open a network connection to publish the root.
3. Do **not** pick Bitcoin, Ethereum, OpenTimestamps, IPFS, a newspaper, a Git gist, a CT log, or any other host.
4. A later implementation, after a human names the public place, changes the job to publish and then set `status=published`, `anchored_at`, and an opaque `anchor_ref` that a reader can use to find the published head. `anchor_ref` format is defined in that follow-up, not here.

The public API may list pending anchors. It must not describe a pending row as publicly anchored.

Idempotency keys:

```text
transparency_backfill:{documents_max_created_at or "empty"}
transparency_checkpoint:{utc_date}
```

Re-enqueue in the same UTC date does not create a second active checkpoint job. The worker still no-ops if nothing changed.

### 3.5 Public read API

Add GET routes under the existing `/v1` prefix. Same rate limit, version header, and GET-only rule as `specs/0023` and `specs/0024`. No POST.

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/v1/transparency/sth` | Latest signed head. 404 if the log has never been checkpointed. |
| GET | `/v1/transparency/sth/{tree_size}` | Latest signed head for that size (greatest `created_at`). 404 if no head exists for that size. Earlier heads at the same size stay stored and are not returned by this route. |
| GET | `/v1/transparency/leaves/{leaf_index}` | Leaf metadata for a 0-based index. |
| GET | `/v1/transparency/proof/inclusion` | Query: `leaf_index`, `tree_size`. |
| GET | `/v1/transparency/proof/consistency` | Query: `first_size`, `second_size`. |
| GET | `/v1/transparency/keys` | Current Ed25519 public key and `key_id`. No private material. |
| GET | `/v1/transparency/anchors` | Recent anchor rows. `status` is `pending` or `published`. |

Public leaf JSON: `leaf_index`, `document_id`, `sha256`, `leaf_hash`, `appended_at`. Omit `archive_key`, source internals, and any site-evidence identity fields.

OpenAPI text must say: the log attests that an artifact hash was appended; it is not a finding that a published claim is true.

### 3.6 Verification a reader can do without trusting the API process

The implementation must ship a documented CLI (or module functions covered by tests) that, given a leaf hash, an inclusion proof, and a signed head plus public key:

1. Verifies the Ed25519 signature on the head.
2. Recomputes the RFC 6962 root from the leaf and the inclusion path.
3. Accepts only if the recomputed root equals `root_hash`.

A second check takes two signed heads and a consistency proof and accepts only if the earlier tree is a prefix of the later tree.

Once a public anchor exists, the same checks run against the published head, so a rewritten database head can be detected. Until §7 is answered, that external comparison cannot run. The spec does not pretend otherwise.

## 4. Data contracts / schemas

### 4.1 `transparency_log_leaves`

| column | type | notes |
| --- | --- | --- |
| id | uuid | |
| leaf_index | bigint | 0-based, unique, assigned in append order, never reused |
| document_id | uuid | FK `documents.id`, unique (one leaf per document) |
| sha256 | text | copy of `documents.sha256` at append; 64 lowercase hex |
| leaf_hash | text | RFC 6962 leaf hash, 64 lowercase hex |
| appended_at | timestamptz | UTC |
| created_at / updated_at | timestamptz | `updated_at` stays equal to insert time; rows are not updated |

Append assigns `leaf_index = current max + 1` (or `0` if empty) under a table lock or equivalent serializable append so two captures cannot take the same index.

### 4.2 `transparency_log_heads`

| column | type | notes |
| --- | --- | --- |
| id | uuid | |
| tree_size | bigint | not unique on its own; a later same-size checkpoint inserts another row |
| root_hash | text | |
| signature | text | base64 Ed25519 signature |
| key_id | text | |
| created_at | timestamptz | the timestamp inside the signed bytes |

Unique key: (`tree_size`, `created_at`). There is no unique constraint on `tree_size` alone. Rows are never updated or deleted. `GET /v1/transparency/sth/{tree_size}` selects the latest row for that size.

### 4.3 `transparency_anchors`

| column | type | notes |
| --- | --- | --- |
| id | uuid | |
| head_id | uuid | FK heads |
| tree_size | bigint | copied from the head |
| root_hash | text | copied from the head |
| status | text | `pending` \| `published` \| `failed` |
| anchored_at | timestamptz | null until `published` |
| anchor_ref | text | null until a human-chosen publisher writes a locator |
| error | text | null unless `failed` |
| created_at / updated_at | timestamptz | |

`data-model.md` currently sketches one `transparency_log` table. The three tables above are the contract. Do not store the whole tree in Memgraph.

### 4.4 Functions

```python
def merkle_leaf_hash(document_sha256_hex: str) -> str: ...
def merkle_tree_hash(leaf_sha256_hexes: list[str]) -> str: ...
def inclusion_proof(leaf_sha256_hexes: list[str], leaf_index: int) -> list[str]: ...
def verify_inclusion(
    *,
    document_sha256_hex: str,
    leaf_index: int,
    tree_size: int,
    proof: list[str],
    root_hash: str,
) -> bool: ...
def consistency_proof(
    leaf_sha256_hexes: list[str], first_size: int, second_size: int
) -> list[str]: ...
def verify_consistency(
    *,
    first_size: int,
    first_root: str,
    second_size: int,
    second_root: str,
    proof: list[str],
) -> bool: ...

def append_document_leaf(connection, *, document_id, sha256) -> TransparencyLeaf: ...
def backfill_document_leaves(connection) -> int: ...
def write_signed_head(connection, *, signing_key, now) -> TransparencyHead: ...
def record_pending_anchor(connection, *, head_id) -> TransparencyAnchor: ...
def canonical_sth_bytes(*, tree_size: int, root_hash: str, created_at) -> bytes: ...
```

`append_document_leaf` is idempotent on `document_id` and on `sha256`. A second call returns the existing leaf and does not change `leaf_index`.

### 4.5 Settings

| Variable | Meaning |
| --- | --- |
| `TRANSPARENCY_LOG_SIGNING_KEY` | Ed25519 seed. Required for checkpoint. Never log it. |
| `TRANSPARENCY_LOG_KEY_ID` | Public key id string. Default `v1`. |
| `TRANSPARENCY_CHECKPOINT_INTERVAL_SECONDS` | Default `86400`. |
| `TRANSPARENCY_LOG_ALLOW_UNSIGNED_HEAD` | Default `false`. |

`.env.example` documents the names with empty placeholder values.

## 5. Acceptance criteria (testable)

Each item maps to at least one automated test in the implementation PR.

- [ ] Migration creates `transparency_log_leaves`, `transparency_log_heads`, and `transparency_anchors` with the uniqueness rules in §4, and reverses cleanly.
- [ ] `merkle_tree_hash([])` equals SHA-256 of the empty string, hex-encoded.
- [ ] A one-leaf tree root equals `SHA-256(0x00 || raw_sha256_bytes)`.
- [ ] A tree of size 2 and a tree of size 3 match RFC 6962 `MTH` (prefix `0x01` on interior nodes). A hasher that omits the prefixes fails these tests.
- [ ] Inclusion proof verifies for every index in trees of size 1, 2, 3, 4, 5, and 8. A proof with one sibling hash flipped fails.
- [ ] Consistency proof verifies for `(1,2)`, `(2,3)`, `(3,5)`, `(4,8)`. A proof against a rewritten earlier root fails.
- [ ] Creating a new `documents` row appends exactly one leaf in the same transaction. Re-upsert of the same `sha256` does not append.
- [ ] A failed fetch that creates no document appends nothing.
- [ ] Site-evidence (or any other) path that inserts a document through `upsert_document_from_fetch` also appends a leaf.
- [ ] Backfill of N documents with no leaves produces `leaf_index` `0 .. N-1` ordered by `documents.created_at`, then `documents.id`. A second backfill adds zero leaves.
- [ ] Concurrent appends cannot share a `leaf_index` (unique constraint plus serialized assign).
- [ ] Checkpoint with a fixture signing key writes a head whose signature verifies with the matching public key over `canonical_sth_bytes`.
- [ ] Checkpoint with no signing key fails and writes no head.
- [ ] A checkpoint that would shrink `tree_size`, or whose consistency check against the previous head fails, errors and leaves the previous head unchanged.
- [ ] After a signed head exists, if `tree_size` is unchanged and the checkpoint interval has elapsed, the job inserts a second signed head at that same `tree_size` with a new `created_at`. The earlier head row is unchanged. `GET /v1/transparency/sth/{tree_size}` returns the later head. A uniqueness error on `tree_size` alone fails this test.
- [ ] After a signed head, the checkpoint job inserts a `transparency_anchors` row with `status=pending` and `anchor_ref` null. Tests assert that the job made no outbound publish call.
- [ ] `GET /v1/transparency/sth` returns the latest signed head. `GET /v1/transparency/sth/{tree_size}` returns the latest head for that size when more than one head shares that size. `GET /v1/transparency/leaves/{i}` returns `document_id` and `sha256` and does not return `archive_key`.
- [ ] Inclusion and consistency proof endpoints return proofs that the verify functions accept. Unknown index or size returns 404.
- [ ] Public transparency JSON contains no `device_hash`, GPS, caption, signing private key, or archive bytes.
- [ ] OpenAPI describes the log as an artifact-hash attestation, not a verified public claim.
- [ ] Implementation tests use an isolated database. They do not write live Memgraph and do not touch `naijaledger_demo`.
- [ ] Lint, typecheck, and tests pass.
- [ ] The implementation PR updates `docs/architecture/data-model.md` to the three-table contract.

## 6. Risks & mitigations

- **Database rewrite still fools a reader who only queries us** — signed heads plus consistency proofs detect a rewritten log *if* the reader kept an earlier head. Public anchoring is what makes that independent of our database. Until §7 is answered, say so in API docs. Do not claim public anchoring is live while anchors stay `pending`.
- **Unsigned or missing checkpoints** — checkpoint fails closed without a signing key. Unsigned heads are off by default.
- **Leaf gap after a crash** — append shares the document-insert transaction. Backfill repairs any historical document that predates the log.
- **Duplicate leaves on re-fetch** — unique `document_id` / `sha256`; document upsert already dedups by content hash.
- **PII on the public log** — leaves store hashes and document ids only. Site-evidence identity stays off this API.
- **Key leak** — key comes from the environment; `.env` stays git-ignored; public API serves only the verifying key.
- **Log growth** — one leaf per distinct archived document. Proofs are logarithmic in tree size. No full-tree download is required for a single inclusion check.
- **Invented publisher** — the checkpoint job records `pending` and performs no external publish until a human names the place.
- **Tests hitting demo data or live graph** — isolated DB; no Memgraph in this path.

## 7. Open questions

These block **public anchoring**. They do not block writing this spec, and they do not block building the log, proofs, signed heads, and pending anchor rows.

1. **Where is the tree root published?** Design docs say "periodically anchor the tree root publicly" (`SYSTEM_DESIGN.md` §5.2) and do not name the place. This spec does not choose. Implementation of a live publisher waits on that choice. Label the implementation of the publisher `needs-human` until the place is named. Do not invent a blockchain or a vendor to fill the gap.
2. **How often must a root be published once a place exists?** The local checkpoint default is 24 hours. The public publish cadence can match that or differ. Unconfirmed.
3. **Who holds the production signing key, and how is it rotated?** v1 reads one environment key. Rotation (new `key_id`, old heads still verifiable) is unspecified.
4. **Should a second independent witness copy heads?** Not required for v1. Open if the founder wants monitors beyond the public root.

Until question 1 is answered, a merged log implementation must keep `transparency_anchors.status=pending` and must not publish roots to any external system.
