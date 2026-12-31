# Spec 0069 — Internal admin portal (ops)

- **Epic / Issue**: E10.x / #102 (touches E3.5 jobs, E2 sources, E4 quarantine, E8 review, E9 API)
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: yes — the operator auth *mechanism* is not chosen. This spec
  proposes a fail-closed operator-only gate and lists the mechanism as an open question.
  Do not invent a public login. Implementation of any operator route waits on that pick.

## 1. Problem

The jobs worker from #26 / `specs/0010-scheduler-jobs.md` (and `normalize_load` from
`specs/0033-normalize-load-jobs.md`) is on `main`. Operators still inspect enqueue, claim,
fail, and retry through SQL or the CLI (`naijaledger-jobs enqueue|work`). There is no
single place to see source health, extraction quarantine, or the human review queue.

`#102` asked for a dedicated **internal** portal, separate from the public E10 civic UI.
Public `/v1` stays an unauthenticated read API (`specs/0023-public-read-api.md`,
`specs/0024-openapi-versioning-rate-limit.md`). Partner export already uses ops-managed
bearer tokens (`specs/0025-partner-export.md`); those tokens are for newsroom dumps, not
for operators.

Derives from `docs/architecture/ROADMAP.md` E10.x (`#102`), `SYSTEM_DESIGN.md` §4.1
(source health), §4.4 (quarantine), §4.10 / P3 (human review), and `#102`.

## 2. Scope & non-scope

- **In scope (v1)**
  - Operator-only HTTP API under `/ops/v1`, fail-closed when the operator gate is
    unconfigured, missing, or invalid.
  - Rate limit on `/ops/v1`, including failed auth. Separate from the public `/v1`
    limiter unless that middleware is explicitly extended to cover `/ops/v1`.
  - Jobs queue: list/filter by status, kind, and source; show last error, attempts,
    and stored `result`; actions **requeue**, **run-now**, **reclaim stale**.
  - Cadence enqueue (`enqueue_due_fetch_jobs`) skips a source that already has a
    `queued` or `running` `fetch_source` job, including a manual one. At most one
    active `fetch_source` job per source.
  - Sources list and health for operators, including statuses the public catalog hides
    by default (`proposed`, `retired`) and fields the public DTO omits
    (`last_fetched_at`, `last_success_hash`, `schema_fingerprint`).
  - Extraction quarantine: counts and a list of `extractions.status = 'quarantined'`
    rows, with the recorded reason.
  - Review queue: **read-only** paged list of pending `review_decisions` so an operator
    can see what is waiting. `approve_publish` stays on the existing service path until
    `#126` binds reviewer identity.
  - Dashboard summary counts for `/ops`.
  - Internal web UI at `/ops`, outside `AppShell`, not linked from public civic nav.
    Information architecture only; pixels wait on founder design review before
    frontend implementation.
  - Tests on a fixture database. No live network. No live Memgraph write. Do not use
    `naijaledger_demo`.
- **Out of scope**
  - Public login, citizen accounts, observer accounts, or any civic-UI sign-in.
  - Reusing `API_PARTNER_EXPORT_TOKENS` as operator credentials.
  - Picking the operator auth mechanism (open question §7).
  - `review_decisions` writes (`approve_publish` / `reject` / `needs_more_evidence`)
    from the portal. That waits on `#126`.
  - Source discovery approve/retire (`#21`), seed corrections, feature flags.
  - Site-evidence moderation UI (`specs/0054`; already a partner-token POST).
  - Changing public `/v1` DTOs, CORS (`allow_credentials` stays false), or putting
    jobs / quarantine / review on the public OpenAPI catalog.
  - Running fetch or normalize inside an HTTP request. The worker still claims jobs.
  - Memgraph, MinIO admin, or production deploy topology beyond “not anonymously public.”
  - Editing `specs/README.md`.

## 3. Design

### 3.1 Surfaces

```text
Public civic UI (AppShell)          Internal operator UI
  /, /explore, /sources, …           /ops  (SPA; no public nav; outside AppShell)
         │                                    │
         ▼                                    ▼
  GET /v1/...  (no operator gate)    /ops/v1/...  (operator gate, fail closed)
         │                                    │
         └──────── Postgres ──────────────────┘
                    jobs, sources, extractions, review_decisions
                    worker still claims jobs (0010 / 0033)
```

`/ops/v1` is excluded from the public OpenAPI document (`include_in_schema=False`).
Public `/v1` must not grow jobs, `last_error`, quarantine payloads, or review rows.

The operator UI is a separate SPA route tree (`/ops`, `/ops/jobs`, `/ops/sources`,
`/ops/quarantine`, `/ops/review`). It is **not** wrapped in `AppShell`. Vite must
**not** proxy `/ops` itself: that path is the operator UI. Proxy only the engine
API: `/ops/v1` to the engine, or `/api/ops/v1` with the same `/api` rewrite the
civic app already uses (`/api` stripped, leaving `/ops/v1`). Exact pixels are not
this spec. Founder reviews the IA / wireframes before frontend implementation.

### 3.2 Operator-only gate (proposed; mechanism open)

The portal is **operator-only**. Unauthenticated civic users never receive operator
payloads.

Fail closed:

1. If the operator gate is **not configured**, every `/ops/v1` route returns `401`
   and the `/ops` UI shows that operator access is not configured. It does not list
   jobs, sources, quarantine, or reviews.
2. A missing or invalid credential returns `401` and an empty operational body
   (`{"detail":"unauthorized"}`). No job errors, no quarantine reasons.
3. Write actions use the same gate as reads.
4. Do not add a public signup, password-reset, or “log in to NaijaLedger” page.
5. Do not treat partner export tokens as operator credentials.
6. Production must not expose `/ops` or `/ops/v1` as an anonymous internet surface.
   Whether that is a private bind, reverse-proxy allowlist, or another control is
   part of the auth/deploy open question.
7. CORS for operator routes, if they share the public engine process, stays without
   credentialed cookies unless the chosen mechanism requires cookies. Default today
   is `allow_credentials=False`.

The gate is a FastAPI dependency in front of every `/ops/v1` handler. Handlers call
existing services (`jobs`, `sources`, `extractions`, `review`). They do not open
Memgraph.

Until the mechanism is chosen, this spec does **not** name a header, cookie, env
var, or identity provider as decided. Implementation may not ship a guessed login.

### 3.2.1 Rate limit

Today the engine limiter applies only to `/v1` and `/v1/*`
(`is_v1_path` in `engine/src/naijaledger/api/rate_limit.py`). `/ops/v1` would skip
that limiter.

v1 requires a rate limit on every `/ops/v1` request, **including** requests that
later fail the operator gate (`401`). A burst over the limit returns `429` with
`Retry-After`. Failed auth still consumes the budget, so credential guessing is
bounded if a later mechanism uses a shared secret.

Do **not** rely on the public `/v1` limiter unless this spec’s implementation
explicitly extends `is_v1_path` (or equivalent) to `/ops/v1`. Preferred: a
dedicated operator limiter, keyed by client IP the same way as the public limiter
(`client_key`), default **60 requests per 60 seconds**. The public
`API_RATE_LIMIT_PER_MINUTE` budget stays for civic `/v1` traffic.

### 3.3 Jobs

Reuse `jobs` rows as stored. Kinds today: `fetch_source`, `normalize_load`. Statuses:
`queued`, `running`, `succeeded`, `failed`, `dead`. Spec 0010 prefers retryable
failures back to `queued`; the table still allows `failed`. The list filter accepts
every stored status.

Source filter:

- `fetch_source`: `jobs.subject_id = sources.id`
- `normalize_load`: `jobs.subject_id = documents.id`, then `documents.source_id`

**One active fetch per source.** `jobs` is unique only on `idempotency_key`. Cadence
keys are `fetch_source:{source_id}:{due_bucket}` (spec 0010). Manual keys are
`fetch_source:{source_id}:manual:{uuid}`. Those keys are different strings, so the
unique constraint on `idempotency_key` still allows both rows.

Invariant: a source may have **at most one** `fetch_source` row in `queued` or
`running` at a time.

- `enqueue_due_fetch_jobs` must skip a due source that already has such a row,
  including a manual run-now job. Cadence keys still apply when no active fetch
  exists.
- Source run-now must refuse when such a row already exists (`409`).

Actions (all operator-gated; none run the worker in-process):

| Action | Allowed when | Effect |
| --- | --- | --- |
| Requeue | `dead` | `status=queued`, `attempts=0`, `run_after=now`, clear lock fields. Keep `last_error` until the next failure overwrites it. |
| Run-now (job) | `queued` | Set `run_after=now` so the worker can claim it. No-op success if already due. |
| Run-now (source) | `sources.status = 'approved'`; no `queued` or `running` `fetch_source` job for that source | Insert `fetch_source` with idempotency key `fetch_source:{source_id}:manual:{uuid}`. Distinct from the cadence key in 0010. |
| Reclaim stale | always | Call existing `reclaim_stale_jobs`. Return the reclaimed count. |

Reject with `409` when the action does not match the row (for example requeue of
`running` or `succeeded`, run-now of `dead` — use requeue for `dead`, or source
run-now of `proposed` or `retired`). Reject with `404` when the job or source id
is unknown. Source run-now of a missing source is `404`, not `409`.

List default order: `updated_at DESC`, then `id DESC`. Pagination reuses the public
`limit` / `offset` helpers (`limit` default 50, max 200).

### 3.4 Sources and health

Operator list shows every `sources.status` unless filtered. Columns: id, name, url,
jurisdiction, region, category, status, `health_status`, `last_fetched_at`,
`expected_cadence`, `last_success_hash`, `schema_fingerprint`, `ingest_role`,
`reliability_score`. Do not invent health. Show the stored `health_status`
(`healthy|degraded|down|tls_expired|unknown`). `reliability_score` is the stored
non-null numeric (column default `0`).

v1 is read-only for sources. Approving a proposed source stays `#21`. Listing a
`proposed` or `retired` source is allowed; fetching it from the portal is not.

### 3.5 Extraction quarantine

Counts: `quarantined`, plus `unsupported` and `failed` as separate totals so a
growing Magika quarantine (spec 0009) is visible without mixing it with parse
failures.

List rows where `extractions.status = 'quarantined'`: extraction id, document id,
source id (via documents), `content_type`, `content_type_conf`,
`payload.quarantine.reason`, `payload.quarantine.sniffed_format`, `created_at`.
Do not return archive bytes. Do not loosen Magika thresholds from this portal.

### 3.6 Review (read-only in v1)

Pending rows come from `review_decisions` where `decision = 'pending'`. Today
`list_pending_reviews` takes only `limit` (default 100) and has no `offset` or
`total`. v1 extends or wraps that helper so the operator list accepts `limit` and
`offset` and returns `total`. Default order stays `created_at ASC`.

Show id, `subject_type`, `subject_id`, `created_at`, `updated_at`, and `meta` only
as already stored. No decide buttons in v1. `#126` remains the ticket that binds
`reviewer` to an authenticated identity before publication writes.

### 3.7 UI information architecture (not pixels)

| Route | Contents |
| --- | --- |
| `/ops` | Counts from `GET /ops/v1/summary`: queued jobs, dead jobs, sources not `healthy`, quarantined extractions, pending reviews. Links to the four lists. If the gate is unconfigured or the request is unauthorized, show that state only. |
| `/ops/jobs` | Filterable table. Row actions: requeue, run-now, reclaim stale. Show `last_error`, `attempts`, and `result` when present. |
| `/ops/sources` | Filter by status and `health_status`. Show last fetch time. Source run-now only for `approved`. |
| `/ops/quarantine` | Counts + quarantined list with reason. |
| `/ops/review` | Paged pending review list. No publish action. |

Empty states say the list is empty. They do not invent rows. Operator copy is
plain operational English, not civic landing copy.

## 4. Data contracts / schemas

No new tables in v1. Operator DTOs are separate from public DTOs.

### 4.1 Operator job

```python
class OperatorJob(BaseModel):
    id: UUID
    kind: Literal["fetch_source", "normalize_load"]
    subject_id: UUID
    source_id: UUID | None  # resolved as in §3.3; null if the subject row is gone
    status: Literal["queued", "running", "succeeded", "failed", "dead"]
    idempotency_key: str
    run_after: datetime
    attempts: int
    max_attempts: int
    locked_at: datetime | None
    locked_by: str | None
    last_error: str | None
    result: dict[str, Any] | None  # stored jobs.result; null until success
    created_at: datetime
    updated_at: datetime
```

### 4.2 Operator source

Public `PublicSource` fields plus:

```text
last_fetched_at: datetime | null
last_success_hash: str | null
schema_fingerprint: str | null
reliability_score: float  # stored NOT NULL numeric; default 0
```

### 4.3 Quarantine

```python
class QuarantineCounts(BaseModel):
    quarantined: int
    unsupported: int
    failed: int

class OperatorQuarantineRow(BaseModel):
    extraction_id: UUID
    document_id: UUID
    source_id: UUID | None
    content_type: str | None
    content_type_conf: float | None
    reason: str | None
    sniffed_format: str | None
    created_at: datetime
```

### 4.4 Summary and pending review

```python
class OperatorSummary(BaseModel):
    queued_jobs: int
    dead_jobs: int
    sources_not_healthy: int  # sources.health_status <> 'healthy'
    quarantined_extractions: int
    pending_reviews: int

class OperatorPendingReview(BaseModel):
    id: UUID
    subject_type: str
    subject_id: UUID
    decision: Literal["pending"]
    meta: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime
```

### 4.5 HTTP (all under the operator gate and the `/ops/v1` rate limit)

```text
GET  /ops/v1/jobs?status=&kind=&source_id=&limit=&offset=
GET  /ops/v1/jobs/{job_id}
POST /ops/v1/jobs/{job_id}/requeue
POST /ops/v1/jobs/{job_id}/run-now
POST /ops/v1/jobs/reclaim-stale
POST /ops/v1/sources/{source_id}/run-now
GET  /ops/v1/sources?status=&health_status=&limit=&offset=
GET  /ops/v1/quarantine/counts
GET  /ops/v1/quarantine?limit=&offset=
GET  /ops/v1/reviews/pending?limit=&offset=
GET  /ops/v1/summary
```

List responses reuse the existing public page shape: `items`, `limit`, `offset`,
`count` (page length), and `total` (filtered archive size). Same helper as
`page_response`.

`GET /ops/v1/jobs/{job_id}` returns `200` with `OperatorJob`, or `404` when the id
is unknown.

`GET /ops/v1/summary` returns `OperatorSummary`. Counts are store counts, not
invented.

### 4.6 Service helpers to add (functional)

```python
def list_jobs(connection, *, status=None, kind=None, source_id=None, limit, offset) -> list[Job]: ...
def count_jobs(...) -> int: ...
def requeue_dead_job(connection, job_id, *, now) -> Job: ...
def run_job_now(connection, job_id, *, now) -> Job: ...
def enqueue_manual_fetch(connection, source_id, *, now) -> Job: ...
    # 404 if source missing; 409 if status != approved or an active fetch_source exists
def source_has_active_fetch(connection, source_id) -> bool: ...
def quarantine_counts(connection) -> QuarantineCounts: ...
def list_quarantined_extractions(connection, *, limit, offset) -> list[...]: ...
def operator_summary(connection) -> OperatorSummary: ...
def list_pending_reviews_page(connection, *, limit, offset) -> list[ReviewDecision]: ...
def count_pending_reviews(connection) -> int: ...
```

`enqueue_due_fetch_jobs` (spec 0010) gains the active-fetch skip in §3.3.
`reclaim_stale_jobs` already exists. Job actions must be transactional and must not
claim a `running` row out from under a live worker except through stale reclaim.

Gate helpers wait on the mechanism pick:

```python
def operator_gate_configured(settings) -> bool: ...
def require_operator(...) -> None:
    # 401 if unconfigured, missing, or invalid. Never anonymous.
```

## 5. Acceptance criteria (testable)

These criteria assume a chosen mechanism is configured in tests through a test
double or fixture. They do not choose the production mechanism.

- [ ] Every `/ops/v1` route returns `401` when the operator gate is unconfigured.
      The response body contains no job, source, quarantine, or review fields.
- [ ] Every `/ops/v1` route returns `401` for a missing or invalid operator
      credential. Public `GET /v1/sources` still succeeds without that credential.
- [ ] A burst of `/ops/v1` requests over the operator rate limit returns `429`
      with `Retry-After`. Failed-auth requests count toward that limit. The public
      `/v1` limiter alone is not treated as covering `/ops/v1` unless the
      implementation extends it.
- [ ] Public OpenAPI (`/openapi.json`) does not list `/ops/v1` paths.
- [ ] Public civic nav has no `/ops` link. Operator SPA routes are outside
      `AppShell`. Vite does not proxy `/ops` or `/ops/jobs` to the engine. Vite
      proxies `/ops/v1` or `/api/ops/v1` to the engine. `GET /v1` still has no
      jobs, quarantine, or `review_decisions` routes.
- [ ] With a valid operator credential, `GET /ops/v1/jobs` filters by `status`,
      `kind`, and `source_id`, and each item includes `last_error`, `attempts`,
      and `result`. List pages include `items`, `limit`, `offset`, `count`, and
      `total`.
- [ ] `GET /ops/v1/jobs/{job_id}` returns `200` and the stored job, including
      `result` when present. An unknown id returns `404`.
- [ ] Requeue of a `dead` job sets `queued`, `attempts=0`, `run_after` now, and
      clears lock fields. Requeue of `running` or `succeeded` returns `409`.
- [ ] Run-now of a `queued` job sets `run_after` to now and does not execute
      fetch in the request.
- [ ] Run-now of an `approved` source with no active `fetch_source` job inserts
      one row whose idempotency key starts with `fetch_source:{source_id}:manual:`.
      A second run-now while that job is `queued` or `running` returns `409`.
- [ ] Source run-now of a `proposed` or `retired` source returns `409` and inserts
      no job. A missing source id returns `404`.
- [ ] With a queued manual `fetch_source` job for a due approved source,
      `enqueue_due_fetch_jobs` inserts **0** cadence jobs for that source. After
      the manual job is no longer `queued` or `running`, cadence enqueue may
      insert the 0010 cadence key as usual.
- [ ] Reclaim-stale returns the same count `reclaim_stale_jobs` would, and a
      stale `running` row becomes `queued`.
- [ ] Operator source list can return `proposed` and `retired` rows and includes
      `last_fetched_at`, `health_status`, and non-null `reliability_score` from
      the store. Public `PublicSource` is unchanged.
- [ ] Quarantine counts match `COUNT(*)` grouped by extraction status for
      `quarantined`, `unsupported`, and `failed`. The list returns only
      `quarantined` rows and includes `payload.quarantine.reason` when present.
- [ ] `GET /ops/v1/summary` returns `OperatorSummary` whose five counts match
      `COUNT(*)` on the fixture store (`queued` jobs, `dead` jobs, sources whose
      `health_status` is not `healthy`, `quarantined` extractions, pending
      reviews).
- [ ] `GET /ops/v1/reviews/pending` accepts `limit` and `offset`, returns the
      public page shape including `count` and `total`, and the pending set matches
      `review_decisions` where `decision = 'pending'`. The portal has no
      `approve_publish` route in v1.
- [ ] Operator tests use a fixture database. They do not write live Memgraph
      (`bolt://localhost:7687`) and do not open `naijaledger_demo`.
- [ ] `/ops` UI, when built, renders the unauthorized / unconfigured state with
      no operational table data. Frontend implementation still waits on founder
      design review of the IA.

## 6. Risks & mitigations

- **Anonymous operator API** — fail closed; unconfigured gate is `401`; public
  OpenAPI omits `/ops/v1`.
- **Guessed public login** — this spec forbids it. Mechanism stays an open
  question.
- **Credential stuffing / unbounded ops calls** — `/ops/v1` rate limit covers
  failed auth; `429` over the limit.
- **Partner tokens used as operator keys** — forbidden. Different audience.
- **Double fetch** — at most one active `fetch_source` per source; cadence enqueue
  skips a source that already has a queued or running fetch, including a manual
  job; source run-now refuses a second active fetch.
- **Fetching unapproved sources** — source run-now requires `status = 'approved'`.
- **Stealing a live job** — requeue only from `dead`; reclaim only stale locks
  using the existing timeout.
- **SPA swallowed by API proxy** — `/ops` stays on Vite; only `/ops/v1` (or
  `/api/ops/v1`) is proxied.
- **Publication spoofing** — v1 review UI is read-only; writes wait on `#126`.
- **Secret leakage in `last_error`** — operator-only; still do not log operator
  credentials. Truncation of `last_error` stays at the existing 4000-character
  store limit.
- **Public DTO creep** — operator fields stay on operator DTOs.
- **Live graph / demo DB** — portal reads Postgres only. Tests follow spec 0068
  isolation rules.

## 7. Open questions

Blocking for **implementation** (not for this spec PR):

1. **Operator auth mechanism.** Not decided. Options to choose among, not a
   decision: (a) a dedicated operator secret in env / secret manager, distinct
   from partner export tokens; (b) reverse-proxy identity (for example SSO or
   mTLS) in front of a private listener; (c) per-operator credentials in a
   secret manager. Do not invent a public login. Do not ship `/ops/v1` until
   the founder picks one.
2. **Where the operator listener binds in local-run vs production.** Same
   process as the public API behind the gate, or a private bind only. Needed
   with the mechanism pick so `/ops` is not anonymously reachable.

Non-blocking:

3. Whether a later slice adds review **writes** on this portal after `#126`, or
   keeps decide on CLI / a separate review tool.
4. Whether source approve/retire from `#21` later joins this portal.

Until (1) is answered, label implementation work `needs-human` if it would have
to guess the mechanism. This spec records the gate rules and the open pick.
