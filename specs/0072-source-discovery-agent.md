# Spec 0072 — Source-discovery agent (proposal-only)

- **Epic / Issue**: E2.5 / [#21](https://github.com/Hepteract-Group/naijaledger/issues/21)
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: yes — crawl start set, whether discovery may fetch before a human approves the source, where proposal evidence is stored, reject path, and licence-record timing are not decided on the ticket or in the design docs. See §7. Implementation must not start until those blocking answers are recorded. This spec does not pick them.
- **Related**: [`0001`](0001-source-registry-schema.md), [`0003`](0003-fetch-records-static-fetch.md), [`0008`](0008-catalog-link-discovery.md), [`0010`](0010-scheduler-jobs.md), [`0015`](0015-llm-match-adjudication.md), [`0020`](0020-agent-runtime.md), [`0023`](0023-public-read-api.md), [`0039`](0039-federal-discovery-rescope.md), [#2](https://github.com/Hepteract-Group/naijaledger/issues/2), [#18](https://github.com/Hepteract-Group/naijaledger/issues/18), [#93](https://github.com/Hepteract-Group/naijaledger/issues/93), [#102](https://github.com/Hepteract-Group/naijaledger/issues/102)

## 1. Problem

The source registry can create a row, keep it `proposed`, and approve it. Fetch,
health, and the scheduler only walk `status = 'approved'`. Nothing proposes
**new registry entries**. Known seeds and later state loaders still enter
through the seed catalog or a human `create_source` call.

`SYSTEM_DESIGN.md` §4.1 says auto-discovery is a crawler plus large language
model (LLM) classifier that *proposes* new sources, and a human approves them
into the registry.
§4.10 names the source-discovery agent: it proposes new registry entries.
`data-model.md` `sources.status` is `proposed|approved|retired`, with the
note “discovery agent → human approves”. ROADMAP E2.5 is the same ticket.
Issue #21: “Proposes sources as status=proposed; never auto-approves.”

Spec [`0001`](0001-source-registry-schema.md) deferred this work. Spec
[`0008`](0008-catalog-link-discovery.md) finds **child files** of an already
approved catalog URL. That is not a new source. Spec
[`0039`](0039-federal-discovery-rescope.md) keeps discovery/search UI seeds
`proposed`; seed auto-approve of `leaf` / `catalog` rows is a different path
and must stay that way.

Without a proposal-only agent, new portals are found by hand. If an agent
could approve, a guessed URL would enter the fetch schedule.

## 2. Scope & non-scope

- **In scope**
  - A source-discovery agent that inserts new `sources` rows with
    `status = 'proposed'` and `approved_by` null.
  - Classifier that may fill `SourceCreate` fields. Design names an LLM
    classifier (`SYSTEM_DESIGN.md` §4.1). CI uses a stub that does not call
    the network, matching the stub-default agent pattern in
    [`0015`](0015-llm-match-adjudication.md) and [`0020`](0020-agent-runtime.md).
    Live LLM, if used later, is opt-in and never required for CI. This spec
    does not pick a vendor.
  - Crawler as named by the design. Start URLs, hop rules, and fetch-before-
    approve stay open in §7. Until those answers exist, the implementation
    must not crawl the live web.
  - Idempotent skip when `(url, format)` already exists, including `retired`.
  - Server-side request forgery (SSRF) guards on every discovery URL:
    `http`/`https` only; block `file:`, localhost, loopback, and link-local
    hosts. That is the security rule. Fetch and health today call
    `validate_probe_url`, which is weaker (scheme + a short hostname denylist).
    Enhancer ingest already blocks link-local. Discovery must meet the rule,
    not only the weaker probe helper.
  - Skip closed, login-walled, or paywalled candidates. Those stay on the
    Freedom of Information (FOI) / legal workstream. No terms of service
    (ToS) bypass.
  - Operator review of proposed rows via existing `list_sources(status='proposed')`
    and `GET /v1/sources?status=proposed`. Human approval stays
    `approve_source`.
  - Tests on fixtures and an isolated database. No live crawl in CI.

- **Out of scope**
  - Auto-approve of a discovery proposal. Seed auto-approve in
    `apply_seed_catalog` is unchanged.
  - Catalog child-file discovery ([`0008`](0008-catalog-link-discovery.md)).
  - Health monitor (E2.4, already implemented).
  - Internal admin portal UI ([#102](https://github.com/Hepteract-Group/naijaledger/issues/102)).
  - Admiralty reliability scores ([#93](https://github.com/Hepteract-Group/naijaledger/issues/93)).
  - Binding `approved_by` to a login session ([#126](https://github.com/Hepteract-Group/naijaledger/issues/126)
    is `review_decisions`, not source approval).
  - Fetch, catalog-load, portal-load, or job enqueue for a `proposed` row.
  - Changing public API default `status=approved`.
  - Publication, `review_decisions`, Memgraph, or enabling a source in the
    spec PR.
  - Writing this spec’s implementation.

## 3. Design

### 3.1 Invariant

```text
candidate URL
  → classify (stub in CI; live LLM only if later opted in)
  → create_source(...)          # DB default status = proposed
  → NEVER approve_source
  → NEVER enqueue fetch_source / fetch-sources / catalog-load
Human approve_source(approved_by=...) is the only proposed → approved path
Scheduler, fetch, and health keep listing status = approved only
```

`create_source` does not take a status argument. The `sources.status` column
defaults to `proposed`. Discovery must use that path. It must not call
`approve_source`, `demote_to_proposed`, or `retire_source`.

### 3.2 Paths that already exist

| Path | What it does | Discovery must not change it |
| --- | --- | --- |
| Seed catalog (`apply_seed_catalog`) | May auto-approve `leaf` / `catalog` seeds; discovery/search UI stays `proposed` | Yes |
| Human / operator `create_source` | Inserts `proposed` | Yes |
| `approve_source` | Only `proposed` → `approved`; sets `approved_by` | Yes |
| Fetch / jobs / health | `list_sources(status="approved")` | Yes |
| Catalog link-discovery | Child files under an existing approved source | Yes |

### 3.3 Flow (design only)

```text
crawler (start set and hops: §7)
  → candidate URLs
  → SSRF check; drop blocked URLs
  → skip if (url, format) already in sources (any status)
  → classifier → SourceCreate fields, or skip with a reason
  → insert proposed row (added_by = agent id)
  → human reviews proposed rows
  → approve_source(...)   # human only, after this spec is approved and built
```

Required `SourceCreate` fields are `name`, `jurisdiction`, `category`, `url`,
`fetch_method`, and `format`. Optional: `region`, `expected_cadence`,
`ingest_role`. If the classifier cannot fill a required field from observed
evidence, it must not insert and must not invent the missing value.

`ingest_role` stays in `{leaf, catalog, discovery_ui, search_ui}`. A
`discovery_ui` or `search_ui` proposal remains `proposed` after insert, same
posture as spec 0039.

### 3.4 Classifier

```text
classify_candidate(candidate, classifier) → Classification
```

| Mode | Behaviour |
| --- | --- |
| stub (default, CI) | Deterministic rules over fixture fields. No network. |
| llm (opt-in, later) | Structured proposal only. Parse or API failure → skip, never approve. |

Live LLM prompts, if enabled later, may include only public page text and
URL metadata already fetched under the archive-before-parse (P1) path once
§7 allows that fetch.
Never send secrets, observer personally identifiable information (PII), or
credentials.

A proposal is a registry suggestion, not a public claim. The human
publication gate (P3) still applies: nothing from a new source is published
as fact without that gate.

### 3.5 Approval and schedule

`approve_source(connection, source_id, approved_by=...)` remains the only
approval function. After a human approves, existing due-job and fetch rules
apply unchanged (`specs/0010`). Discovery must not enqueue jobs.

`GET /v1/sources` still defaults to `status=approved`. Proposed rows appear
only when the caller asks for `proposed` or `all`.

Admin UI for the queue is [#102](https://github.com/Hepteract-Group/naijaledger/issues/102).
Until then, operators use the service list / public GET filter.

### 3.6 Fetch of proposed rows

Existing static, Scrapling, and Playwright fetch entry points list approved
sources only. Health checks do the same. Discovery must not add a second
fetch loop over `proposed` rows. Whether the **classifier** may fetch a
candidate page before approval is open (§7). `fetch_records.source_id` is
`NOT NULL` with an FK to `sources`, so any fetch that writes a fetch record
needs a `sources` row first.

### 3.7 Duplicates and retired rows

`uq_sources_url_format` is unique on `(url, format)`. If
`get_source_by_url_and_format` returns a row, discovery skips. It does not
update fields, change status, or re-open a `retired` row.

### 3.8 `added_by`

Discovery inserts set `added_by` to a stable agent identifier
(`agent:e2.5`), the same idea as seed `seed:e2.3`. That string is not a
human approver. `approved_by` stays null until `approve_source`.

## 4. Data contracts / schemas

No new table in this spec. Proposal rows use the existing `sources` columns
from [`0001`](0001-source-registry-schema.md) plus `ingest_role` from
[`0039`](0039-federal-discovery-rescope.md). Where classifier rationale and
crawl evidence live is open (§7). This spec does not add a
`provenance_notes` column; that name appears in `SYSTEM_DESIGN.md` §4.1 and
is not on the current table.

```python
class SourceCandidate(BaseModel):
    url: str
    observed_name: str | None = None
    observed_jurisdiction: Jurisdiction | None = None
    observed_region: str | None = None
    observed_category: SourceCategory | None = None
    observed_fetch_method: FetchMethod | None = None
    observed_format: SourceFormat | None = None
    observed_ingest_role: IngestRole | None = None
    evidence_note: str | None = None  # short; no invented registry fields

class Classification(BaseModel):
    propose: bool
    skip_reason: str | None = None
    source: SourceCreate | None = None  # set only when propose is True
    classifier: str  # "stub" or later model id
    rationale: str

class SourceClassifier(Protocol):
    def classify(self, candidate: SourceCandidate) -> Classification: ...

def get_source_classifier(name: str = "stub") -> SourceClassifier: ...

def propose_discovered_source(
    connection: Connection,
    classification: Classification,
    *,
    added_by: str = "agent:e2.5",
) -> SourceRecord | None:
    """Insert a proposed row, or return None on skip / existing (url, format).
    Never approves. Created row.status is 'proposed'; approved_by is None.
    """
```

`propose_discovered_source` calls `create_source` only. It must not set
`SourceCreate.approved_by` (that field is for seed auto-approve, not a DB
column on insert). On unique-constraint conflict it returns None (or the
existing row without mutation). It does not call `approve_source`.
`create_source` itself raises `ValueError` on a duplicate `(url, format)`;
the discovery wrapper catches that and skips.

Functional code only: Protocol + functions. Pydantic models for the records
above.

## 5. Acceptance criteria (testable)

These criteria lock the decided invariant. Crawler start-set tests wait on
§7 and are not listed as pass/fail for implementation start.

- [ ] `propose_discovered_source` inserts a row with `status = 'proposed'`
      and `approved_by is None`.
- [ ] The same call never invokes `approve_source`. After the call, the new
      row is absent from `list_sources(status="approved")` and from
      `list_due_sources`.
- [ ] Re-running discovery for the same `(url, format)` does not insert a
      second row and does not change the existing row’s `status`.
- [ ] A `retired` `(url, format)` is skipped and stays `retired`.
- [ ] A candidate missing a required `SourceCreate` field is not inserted.
- [ ] URLs with scheme other than `http`/`https`, `file:`, localhost,
      loopback, or link-local hosts are rejected before any fetch.
- [ ] CI classification uses the stub. Tests do not require a live LLM or
      live crawl.
- [ ] `apply_seed_catalog` still auto-approves only the existing seed
      roles. OpenStates / CAC-style `proposed` seeds stay `proposed`.
- [ ] Catalog link-discovery still attaches children to an existing
      approved `source_id` and does not create a new `sources` row.
- [ ] `approve_source` still promotes a discovery-proposed row when a human
      (test double) passes `approved_by`. Discovery itself never does this.
- [ ] Discovery writes no Memgraph data and does not open the live graph
      URI.
- [ ] Unit tests use fixture candidates only.

## 6. Risks & mitigations

- **Agent approves a guessed URL** — discovery never calls `approve_source`;
  tests assert the row stays `proposed` and is not due for fetch.
- **Seed auto-approve confused with discovery** — seed path unchanged;
  tests keep the 0039 proposed seeds proposed.
- **SSRF via crawler** — validate scheme and host before any request; reuse
  the existing blocked-host checks.
- **Closed or paywalled scrape** — skip; FOI / legal workstream. No bypass.
- **Classifier invents name, jurisdiction, or format** — skip insert when a
  required field is unknown.
- **Proposed source fetched because a caller listed `status=all`** — fetch
  and jobs keep `status="approved"` only.
- **Public list of proposed URLs** — default `/v1/sources` stays
  `approved`. Proposed listing is already an explicit query today; this
  spec does not add a write API.
- **Live crawl before §7 is answered** — implementation must not start a
  live crawler until those questions are closed.

## 7. Open questions

Blocking. Do not guess. Implementation waits.

1. **Crawl start set and hop policy.** Design requires a crawler. No start
   URLs, allowlist, or hop limit is recorded. Options to decide, not chosen
   here: operator-supplied candidate URLs only; follow links from already
   approved source pages; a human-curated watchlist of portals.
2. **May discovery fetch and archive a candidate page before a human
   approves the source?** Archive-before-parse (P1) applies to every fetch.
   `fetch_records.source_id` is required. URL-only classification versus
   insert-`proposed`-then-fetch is undecided.
3. **Where do classifier rationale and crawl evidence live?** `sources` has
   no evidence column. A new table is a schema decision.
4. **Reject path.** The status enum is `proposed|approved|retired`. There is
   no `rejected`. Leave the row `proposed`, call `retire_source`, or add a
   status?
5. **Licence-record timing.** Must a signed `docs/licences/` record exist
   before propose, or only before approve / ingest?

Non-blocking for this contract:

- Live LLM provider and env key. Stub default can ship CI; provider choice
  stays open and is not required to lock the proposal invariant.
- Discovery job cadence and a scheduler `kind`. Orchestrator is already
  Postgres jobs + worker (`specs/0010`); whether discovery is a job is later.
- Admin UI: [#102](https://github.com/Hepteract-Group/naijaledger/issues/102).
- Source reliability scores: [#93](https://github.com/Hepteract-Group/naijaledger/issues/93).
