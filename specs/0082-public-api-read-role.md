# Spec 0082 — Separate Postgres read role for the public API

- **Epic / Issue**: E9.x / #129 Separate Postgres read role for public API
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — least privilege is already the rule
  (`.cursor/rules/security-and-privacy.mdc`). Spec 0023 deferred this role;
  this spec is the contract that closes that deferral.
- **Numbering**: `0069` is already used. This spec is **0082**.
  This spec PR adds only `specs/0082-public-api-read-role.md`. It does
  not edit `specs/README.md`.

## 1. Problem

Public `/v1` handlers are SELECT-only by convention, but the FastAPI process
opens Postgres with the same `DATABASE_URL` login that loaders, Alembic, and
jobs use. That login owns the tables. A SQL bug, a leaked process env, or a
compromised API host can INSERT, UPDATE, DELETE, or read operator tables
(`jobs`, `review_decisions`, `extractions`, match proposals).

Spec 0023 shipped E9.1 with that shared credential and tracked the split as
#129. The security rule already requires separate read vs write roles for the
public API. The public surface has also grown since 0023: stories, payments,
budget lines, facets, map, analytics, graph Postgres lookups, partner export,
and site-evidence. Site-evidence added two write routes on the same
`get_connection()` helper (`POST /v1/site-evidence`,
`POST /v1/site-evidence/{id}/moderate`). Wiring the whole process to a
SELECT-only role would break those writes. The read role therefore covers
every public **read** path. The two write routes keep a write-capable login.

Derives from `SYSTEM_DESIGN.md` §4.11 (public API), §4.7 (Postgres canonical
store), §5.3 (strict access controls), and #129.

## 2. Scope & non-scope

- **In scope**
  - Postgres login role `naijaledger_api_read` with SELECT only, on an
    explicit allowlist of tables and columns the public API reads today.
  - Row policies so the read role cannot see non-open flags or unpublished
    `site_evidence` rows.
  - `API_READ_DATABASE_URL` for every public read connection, including
    partner export GETs and graph Postgres lookups.
  - Keep `DATABASE_URL` for loaders, Alembic, jobs, tests that seed, and the
    two site-evidence write routes.
  - Fail closed: public reads never fall back to `DATABASE_URL`.
  - Alembic migration that creates the role and grants; password set outside
    git; `.env.example`, CI, and local bootstrap docs.
  - Automated tests that connect as the read role and prove writes and
    denied reads fail.
- **Out of scope**
  - A dedicated site-evidence **write** role (follow-up; owner login stays
    for those two POSTs).
  - Changing public DTOs, routes, or publication rules.
  - Binding `review_decisions.reviewer` to a DB role (#126).
  - Memgraph credentials, live graph rebuild, MinIO IAM.
  - Admin portal auth (#102).
  - Production secret-manager product choice (use whatever already holds
    `DATABASE_URL`).
  - Pointing tests or bootstrap at `naijaledger_demo`.

## 3. Design

### 3.1 Two logins

```text
Loaders / Alembic / jobs / site-evidence POST
  → DATABASE_URL  (owner login `naijaledger`)

Public GET + partner export GET + graph Postgres lookup
  → API_READ_DATABASE_URL  (login `naijaledger_api_read`)
```

`naijaledger.api.deps` holds two engines:

| Helper | Engine | Used by |
| --- | --- | --- |
| `get_read_connection()` | `API_READ_DATABASE_URL` | every current `/v1` GET, including export, graph archive/search, published site-evidence list/photo |
| `get_write_connection()` | `DATABASE_URL` | `POST /v1/site-evidence`, `POST /v1/site-evidence/{id}/moderate` |

`GET /health` still opens no database.

Today every `/v1` route uses `get_connection()`, which opens
`Settings.database_url`. Graph is the exception: `GET /v1/graph/subgraph`
opens Postgres only when `state` or `q` needs it, through
`_open_archive_connection`, which today calls `get_engine().connect()`
on the same writer URL and swallows a connect error as `None`. That
helper must switch to the read engine. Leaving it on `get_engine()` is
a spec miss.

Read connections run `SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY`
after connect. That is extra belt; the grants are the real control.

If `API_READ_DATABASE_URL` is missing or cannot connect, public reads fail.
They do **not** open `DATABASE_URL`. Local and CI defaults may point at the
local read login the same way `DATABASE_URL` already has a local default.
`API_READ_DATABASE_URL` and `DATABASE_URL` must not resolve to the same
role. A live public GET connection must report
`current_user = 'naijaledger_api_read'`. `INSERT` on that same connection
must fail.

Graph stays on Memgraph for Cypher. When `state` or `q` needs Postgres,
that connection uses the read engine and never falls back to
`DATABASE_URL`. If the read URL is missing or cannot connect, the GET
fails. Do **not** treat that miss as `connection=None`. The no-Postgres
path stays only when neither `state` nor `q` is set. This spec does not
write Memgraph.

### 3.2 Role attributes

Create (idempotent):

```sql
CREATE ROLE naijaledger_api_read
  LOGIN
  NOSUPERUSER
  NOCREATEDB
  NOCREATEROLE
  NOINHERIT
  NOREPLICATION
  NOBYPASSRLS;
```

The role is not a member of `naijaledger`. It cannot `CREATE` on schema
`public`. `CONNECT` on the application database and `USAGE` on `public` are
granted. `CREATE ROLE` needs a migrator that can create roles (local Docker
`naijaledger` is a superuser). If production migrator cannot, the operator
pre-creates the role and the migration only applies grants; missing role
fails the migration with a clear error.

Password is never stored in the migration or the repo. After migrate, a
bootstrap step runs `ALTER ROLE naijaledger_api_read PASSWORD …` from the
password embedded in `API_READ_DATABASE_URL` (or a dedicated env var). Local
`.env.example` uses a placeholder password. Production uses the secret
manager.

### 3.3 Grants: tables the public API reads

Ticket wording was “SELECT on public canonical tables only.” The live API
now also reads provenance, published stories, budget lines, payments, and
published site-evidence. The allowlist is the set of tables those reads
touch on `main` today. New public tables need a later migration that adds
them here; default privileges must **not** auto-grant the read role.

`GRANT SELECT` on these tables only:

| Table | Why the public API reads it |
| --- | --- |
| `sources` | `/v1/sources`, export, provenance source name |
| `parties` | `/v1/parties`, journey, payments filters, graph search |
| `tenders` | tenders, awards join, facets, map, analytics, graph |
| `awards` | awards, journey, site-evidence award exists, graph |
| `contracts` | contracts, journey, graph |
| `payments` | payments, journey, analytics |
| `budget_lines` | budget lines + analytics |
| `flags` | open flags + map density |
| `stories` | `/v1/stories` |
| `site_evidence` | published sightings, K=3 device count, photo gate |
| `documents` | provenance stubs + published photo `archive_key` |
| `fetch_records` | provenance `source_url` / `fetched_at` |
| `provenance_edges` | journey and subject provenance |

No `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, `REFERENCES`, or `TRIGGER` on
any table. No privileges on sequences.

### 3.4 Column denies (personally identifiable information (PII) and operator fields)

Table-level SELECT would still let the API login read columns the public
DTOs already hide. Deny those columns. Implementation must stop public
getters from `SELECT`ing them: `get_public_party` currently calls
`get_party` (loads `identifiers` and `address`); `get_public_source`
currently calls `get_source` (loads operator hashes and `added_by` /
`approved_by`); `get_public_open_flag` and `list_public_open_flags`
currently call `get_flag` / `list_open_flags`, which `SELECT`
`_FLAG_COLUMNS` (`created_by`, `reviewed_by`, `reviewed_at`, `meta`).
Those getters switch to the public column lists. Owner-login flag writes
stay on `DATABASE_URL`.

`GRANT SELECT` is table-wide on the allowlist, then:

```sql
REVOKE SELECT ON parties FROM naijaledger_api_read;
GRANT SELECT (
  id, party_type, canonical_name, aliases, merged_into_id, meta,
  created_at, updated_at
) ON parties TO naijaledger_api_read;

REVOKE SELECT ON sources FROM naijaledger_api_read;
GRANT SELECT (
  id, name, jurisdiction, region, category, url, fetch_method, format,
  expected_cadence, health_status, status, ingest_role, created_at, updated_at
) ON sources TO naijaledger_api_read;

REVOKE SELECT ON fetch_records FROM naijaledger_api_read;
GRANT SELECT (id, source_id, url, requested_at) ON fetch_records
  TO naijaledger_api_read;

REVOKE SELECT ON payments FROM naijaledger_api_read;
GRANT SELECT (
  id, contract_id, agency_id, beneficiary_id, amount, currency,
  paid_at, purpose, source_ref, created_at, updated_at
) ON payments TO naijaledger_api_read;

REVOKE SELECT ON flags FROM naijaledger_api_read;
GRANT SELECT (
  id, subject_type, subject_id, rule, severity, evidence, status,
  created_at, updated_at
) ON flags TO naijaledger_api_read;
```

Denied on purpose:

| Table | Columns the read role cannot SELECT |
| --- | --- |
| `parties` | `identifiers`, `address` |
| `sources` | `last_fetched_at`, `last_success_hash`, `schema_fingerprint`, `reliability_score`, `added_by`, `approved_by` |
| `fetch_records` | `status_code`, `ok`, `byte_count`, `sha256`, `headers`, `error`, `archive_key`, timestamps not listed above |
| `payments` | `meta` |
| `flags` | `created_by`, `reviewed_by`, `reviewed_at`, `meta` |

`parties.meta` stays readable because public `roles` are projected from
`meta.roles`. `documents.archive_key` and `documents.meta` stay readable
because published photo serving needs them; those values still never appear
in public JSON. `site_evidence.device_hash` stays readable because the K=3
count is `COUNT(DISTINCT device_hash)`; public JSON still omits it.

### 3.5 Row policies

Enable row-level security (RLS) on `flags` and `site_evidence`. Do **not**
`FORCE ROW LEVEL SECURITY`, so the table owner (`naijaledger`) still sees
every row for loaders, moderation, and tests that seed.

```sql
ALTER TABLE flags ENABLE ROW LEVEL SECURITY;
CREATE POLICY flags_api_read_open ON flags
  FOR SELECT TO naijaledger_api_read
  USING (status = 'open');

ALTER TABLE site_evidence ENABLE ROW LEVEL SECURITY;
CREATE POLICY site_evidence_api_read_published ON site_evidence
  FOR SELECT TO naijaledger_api_read
  USING (status = 'published_sighting');
```

Public `GET /v1/flags/{id}` already 404s when status is not `open`. Under
this policy the read role simply cannot see the row. Unpublished
site-evidence ids look like missing photos (404), matching spec 0054.

### 3.6 Tables the read role must not touch

No GRANT on:

- `jobs`
- `extractions`
- `party_relationships`
- `party_match_proposals`
- `review_decisions`
- `enhancer_documents`
- `alembic_version`

`SELECT` on any of those as `naijaledger_api_read` fails.

### 3.7 Migration and bootstrap

1. New Alembic revision after `0016_budget_line_canonical`.
2. Create role if missing; revoke leftovers; apply §3.3–§3.6.
3. `ALTER DEFAULT PRIVILEGES FOR ROLE naijaledger IN SCHEMA public
   REVOKE ALL ON TABLES FROM naijaledger_api_read`.
4. Bootstrap (Makefile target + CI step after `alembic upgrade head`) sets
   the password from env. Never commit `.env`.
5. Downgrade: drop policies, disable RLS, `REVOKE ALL`, `DROP ROLE`.

`docker/postgres/init.sql` still only creates extensions. Tables do not
exist at first volume init, so grants cannot live there.

### 3.8 CI, local, tests

- CI Postgres keeps owner `naijaledger`. After migrate, bootstrap the read
  password. Set `API_READ_DATABASE_URL` beside `DATABASE_URL`.
- Engine tests that seed still use `DATABASE_URL`.
- Privilege tests open a real connection as `naijaledger_api_read`. They
  must not use `dependency_overrides` for those assertions.
- Existing API tests may keep overriding the connection dependency.
- At least one test points `DATABASE_URL` at an unusable URL and
  `API_READ_DATABASE_URL` at the read login, then proves `GET /v1/sources`
  still works. The inverse (good writer, missing/bad read URL) must fail
  the GET.
- A live public GET connection reports
  `current_user = 'naijaledger_api_read'`, and `INSERT` on that same
  connection fails. If `API_READ_DATABASE_URL` and `DATABASE_URL` resolve
  to the same role, the implementation fails.
- Graph `state` or `q` with a missing or unconnectable read URL fails the
  GET. That miss is not `connection=None`. Graph with neither `state` nor
  `q` still skips Postgres. A second graph test keeps a broken
  `DATABASE_URL` and a valid read URL.
- Tests use the ordinary test database. They do not use `naijaledger_demo`.
- Implementation does not write live Memgraph.

## 4. Data contracts / schemas

### Settings

```python
class Settings(BaseSettings):
    database_url: str  # existing writer / owner URL
    api_read_database_url: str  # API_READ_DATABASE_URL
```

Local default (placeholders only):

```text
DATABASE_URL=postgresql+psycopg://naijaledger:naijaledger@localhost:5432/naijaledger
API_READ_DATABASE_URL=postgresql+psycopg://naijaledger_api_read:naijaledger_api_read@localhost:5432/naijaledger
```

### Connection helpers

```python
def get_read_engine() -> Engine: ...
def get_write_engine() -> Engine: ...
def get_read_connection() -> Generator[Connection, None, None]: ...
def get_write_connection() -> Generator[Connection, None, None]: ...
```

Existing `get_connection` may remain as an alias of `get_read_connection`
only if every write route is moved to `get_write_connection` in the same
implementation PR. Leaving a write route on the read alias is a spec miss.

### Role check queries (tests)

```sql
-- succeeds
SELECT current_user;  -- naijaledger_api_read on a live public GET connection
SELECT id FROM parties LIMIT 1;
SELECT id FROM flags LIMIT 1;  -- only open rows visible

-- fails (permission denied)
INSERT INTO parties (party_type, canonical_name) VALUES ('agency', 'x');
UPDATE flags SET status = 'open';
DELETE FROM sources;
SELECT identifiers FROM parties LIMIT 1;
SELECT address FROM parties LIMIT 1;
SELECT added_by FROM sources LIMIT 1;
SELECT created_by FROM flags LIMIT 1;
SELECT headers FROM fetch_records LIMIT 1;
SELECT * FROM jobs LIMIT 1;
SELECT * FROM review_decisions LIMIT 1;
SELECT * FROM party_relationships LIMIT 1;
SELECT * FROM alembic_version LIMIT 1;
```

Unpublished `site_evidence.device_hash` is hidden by the row policy, not
by a column deny. As the read role,
`SELECT device_hash FROM site_evidence WHERE status <> 'published_sighting'`
returns zero rows when unpublished rows exist. A direct
`SELECT id FROM site_evidence` as the read role returns only
`published_sighting` ids. Published `device_hash` stays readable for the
K=3 count.

## 5. Acceptance criteria (testable)

- [ ] Migration creates `naijaledger_api_read` with LOGIN and without
      SUPERUSER / CREATEDB / CREATEROLE / BYPASSRLS.
- [ ] Read role can `SELECT` each allowlisted table using only granted
      columns.
- [ ] Read role `INSERT` / `UPDATE` / `DELETE` on `parties` (and one other
      allowlisted table) fails with insufficient privilege.
- [ ] Read role `SELECT` on `jobs`, `review_decisions`, `extractions`,
      `party_match_proposals`, `party_relationships`,
      `enhancer_documents`, and `alembic_version` fails.
- [ ] Read role `SELECT identifiers` or `SELECT address` on `parties`
      fails.
- [ ] Read role `SELECT added_by` or `SELECT last_success_hash` on
      `sources` fails.
- [ ] Read role `SELECT created_by` on `flags` fails. Public flag reads
      select only the granted public flag columns.
- [ ] Read role sees only `flags.status = 'open'` and only
      `site_evidence.status = 'published_sighting'`.
- [ ] As the read role,
      `SELECT device_hash FROM site_evidence WHERE status <> 'published_sighting'`
      returns zero rows when unpublished rows exist.
- [ ] Owner login still sees non-open flags and unpublished site-evidence
      rows (RLS not forced). Owner-login flag writes stay on
      `DATABASE_URL`.
- [ ] Public GET handlers and partner export GETs use
      `API_READ_DATABASE_URL`. Site-evidence POSTs use `DATABASE_URL`.
      Graph archive/search Postgres (`_open_archive_connection`) uses the
      read URL, not `get_engine()` on `DATABASE_URL`.
- [ ] A live public GET connection reports
      `current_user = 'naijaledger_api_read'`, and `INSERT` on that same
      connection fails.
- [ ] Implementation fails if `API_READ_DATABASE_URL` and `DATABASE_URL`
      resolve to the same role.
- [ ] Public GET does not fall back to `DATABASE_URL` when the read URL is
      missing or the read login cannot connect.
- [ ] When graph `state` or `q` needs Postgres and the read URL is missing
      or cannot connect, `GET /v1/graph/subgraph` fails. That miss is not
      treated as `connection=None`. When neither `state` nor `q` is set,
      graph still skips Postgres.
- [ ] With a broken `DATABASE_URL` and a valid read URL, `GET /v1/sources`
      still succeeds, and a graph `state` or `q` request still succeeds.
- [ ] `POST /v1/site-evidence` still persists when the writer URL is valid
      (write path is not on the read role).
- [ ] `POST /v1/site-evidence/{id}/moderate` still writes when
      `DATABASE_URL` is valid, including a case where the read role cannot
      see the unpublished row.
- [ ] `.env.example` documents `API_READ_DATABASE_URL` with a placeholder
      password. No real secret is committed.
- [ ] CI creates/grants the role and sets `API_READ_DATABASE_URL` before
      pytest.
- [ ] Privilege tests connect as the read role; they do not use
      `naijaledger_demo`.

## 6. Risks & mitigations

- **Site-evidence writes on a SELECT-only login** — split dependencies;
  keep POSTs on `DATABASE_URL`. A later spec can add a narrow write role.
- **Public getters still `SELECT` denied columns** — switch
  `get_public_party` / `get_public_source` / public flag getters to public
  column lists in the same implementation PR; privilege tests catch
  leftovers, including `SELECT created_by FROM flags`.
- **Graph Postgres left on the writer engine, or a bad read URL swallowed
  as `connection=None`** — `_open_archive_connection` currently calls
  `get_engine().connect()` and returns `None` on connect failure.
  Implementation must point that helper at the read engine and fail the
  GET when `state` or `q` needs Postgres and the read URL is missing or
  cannot connect. Tests cover both that fail-closed graph case and a
  graph `state` or `q` request with a broken `DATABASE_URL` and a valid
  read URL.
- **Read role can still read `parties.meta` and published
  `device_hash`** — required for current queries; DTOs still omit them.
  Column-level leak inside a compromised API process is residual; grants
  still block personally identifiable information (PII) identifiers/address,
  flag operator columns, and all writes.
- **Fallback to owner URL, or both URLs resolving to the same role** —
  forbidden; tests cover missing read URL, live GET `current_user`, and
  same-role rejection.
- **Migrator cannot `CREATE ROLE` in prod** — fail the migration clearly,
  or pre-create the role; do not skip grants.
- **Future tables silently readable** — no default GRANT; each new public
  table needs an explicit grant in its migration.
- **Shared local password in `.env.example`** — placeholder only, same
  pattern as `DATABASE_URL` today.

## 7. Open questions

None blocking. Least privilege is already the rule. A dedicated
site-evidence write role is a follow-up, not a gate for this spec.
