# Spec 0075 — Observability: structured logs, correlation IDs, metrics, alerts

- **Epic / Issue**: E12.2 / #61
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: yes — whether `ALERT_WEBHOOK_URL` may target localhost or a
  private address, or must pass the spec 0070 shared outbound URL check including the
  private-host block (§7). Other v1 choices below stay decided.

## 1. Problem

Operators cannot follow one fetch from enqueue through capture, extract, and review. Engine
processes today use stdlib `logging` with a plain-text format (`%(levelname)s %(name)s:
%(message)s` on many entrypoints; some CLIs omit `%(name)s`) or `print`. There is no
correlation id, no metrics endpoint, and source-health “alerts” are unstructured `WARNING`
lines from `emit_health_alert`.

`SYSTEM_DESIGN.md` §5.4 requires structured logs with correlation IDs across services, metrics
on fetch health, extraction success, and review throughput, and alerting on source outages and
schema drift. §4.1 already names health monitoring (outages, TLS expiry, schema drift). The
health monitor in `engine/src/naijaledger/sources/health.py` already probes approved sources
and writes `sources.health_status` / `schema_fingerprint`. This spec wraps that path. It does
not replace it.

Without this contract, a source outage, a dead job, or a failed extract is visible only if
someone is watching a terminal.

## 2. Scope & non-scope

- **In scope**
  - JSON log records on stdout for the FastAPI process and every engine CLI
    (`naijaledger-api`, jobs worker, health monitor, fetch, loaders, graph rebuild,
    enhancers). Existing CLI summary `print` lines may stay human text (§3.1).
  - A `correlation_id` on every log line, HTTP request, and claimed job.
  - `GET /metrics` in Prometheus text format, token-gated, operator-facing.
  - Store gauges computed from Postgres at scrape time (fetch, extraction, review, jobs,
    source health).
  - Structured alert events for source outage, TLS expiry, schema/content drift, dead jobs,
    and stuck jobs, including the worker reclaim path.
  - Optional `ALERT_WEBHOOK_URL` delivery of the same alert payload.
  - Secret and PII redaction in logs and alerts, including the log bans already named in
    spec 0070.
  - Settings, `.env.example`, and automated tests listed in §5.
- **Out of scope**
  - Hosted APM, Sentry, Datadog, Grafana Cloud, or any required SaaS.
  - A log-shipping stack (ELK, Loki) or a new metrics database.
  - OpenTelemetry traces (follow-up if scrape + logs are not enough).
  - Changing public `/v1` resource shapes or the citizen web UI.
  - An operator dashboard (that belongs with #102).
  - Rewriting health-probe logic, SSRF rules, or TLS allowlist behaviour.
  - Election observer capture logging (E11 is not built).
  - Live Memgraph writes, `naijaledger_demo`, or enabling sources.
  - Implementing this spec in the spec PR.
  - Editing `specs/README.md` in this PR.

## 3. Design

Three signals, one correlation id:

```
HTTP / CLI / cron
  → bind correlation_id
  → JSON logs (stdout)
  → process counters (API)
  → Postgres remains the pipeline record
       fetch_records, extractions, review_decisions, jobs, sources.health_status

API GET /metrics
  → process counters + gauges queried from Postgres

health monitor / worker
  → structured alert events
  → optional webhook POST
```

Services in v1 are processes of the same engine (API, jobs worker, health monitor, CLIs).
The correlation id is the join key across those processes. `job_id`, `source_id`,
`fetch_record_id`, `document_id`, and `extraction_id` stay on the log line when known.

### 3.1 Structured logs

Configure logging once per process entrypoint (`create_app`, each CLI `run`). Do not call
`logging.basicConfig` with a plain-text format after that.

Each **log record** is one JSON object, UTF-8, newline-delimited, on stdout. Required
fields: `ts` (UTC ISO-8601), `level`, `logger`, `msg`, `service`, `correlation_id`.
Optional fields are listed in §4.1.

`service` is the process role: `api`, `jobs`, `health`, `fetch`, `cli`.

Existing `logger.info("… %s", …)` calls keep working. The formatter renders the final
message into `msg` and copies bound context fields onto the object. Call sites may also pass
structured extras (`source_id`, `job_id`, …).

Stdout contract for a JSON parser:

- Every `logging` record is one JSON object.
- Existing CLI summary `print` lines (job counts, load summaries, graph rebuild totals)
  may stay human text on stdout or stderr. They are not log records. A parser of engine
  logs skips non-JSON lines.
- Disable uvicorn’s default access logger. The API request contract is the JSON
  `http_request` line, not mixed uvicorn access text.

The API emits one request log after the response: method, route template (not raw URL with
secrets), status, duration_ms, correlation_id.

### 3.2 Correlation IDs

Use a `contextvars.ContextVar` so nested fetch/extract/review calls inherit the id.

Allowlist for any inbound or configured id: `^[A-Za-z0-9._-]{1,128}$`.

**HTTP.** Read `X-Correlation-ID`. Accept it only when it matches the allowlist. Otherwise
generate a UUID4. Echo the chosen value on the response as `X-Correlation-ID`. Middleware
order: CORS outermost (unchanged, spec 0024), then correlation, then `API-Version`, then
rate limit, then routes. 429 and 401 responses still carry the header.

**Jobs.** Add nullable `jobs.correlation_id`. Enqueue copies the current context id, or
generates one when enqueue runs with no context (cron). The worker binds `jobs.correlation_id`
for the claim. If a claimed row still has a null id (jobs queued before this column),
the worker generates one, stores it on that job, and binds it. A `normalize_load` job
enqueued from a successful fetch copies that fetch job’s correlation id so capture and
load share one id.

**CLI.** Each CLI invocation generates one id at start unless `CORRELATION_ID` is set in
the environment (tests and operator re-runs). `CORRELATION_ID` uses the same allowlist as
the HTTP header. An invalid env value is ignored and a UUID4 is generated.

Do not put `correlation_id` on metric labels.

### 3.3 Metrics

Expose `GET /metrics` on the API process. The route is operator-facing. Content type
`text/plain; version=0.0.4; charset=utf-8`. The current citizen limiter applies only to
`/v1/*`, so `/metrics` stays off that path. Keep successful scrapes off the `/v1` limiter
so Prometheus is not 429’d by civic traffic.

Access control: fail closed. If `METRICS_TOKEN` is unset or empty, `/metrics` returns 404.
If set, require `Authorization: Bearer <token>`. Compare the presented token to
`METRICS_TOKEN` with `hmac.compare_digest` (same constant-time pattern as partner export,
spec 0025). Missing or wrong bearer returns 401. Local operators set a dummy token in
`.env`. Production tokens must be high-entropy operator secrets, not a short password.
The token never appears in logs.

Failed `/metrics` auth (missing or wrong bearer, when `METRICS_TOKEN` is set) is throttled
separately from `/v1`: at most 10 failed attempts per client IP per 60 seconds. The next
failed attempt in that window returns 429 with `Retry-After`. A correct bearer is not
counted against that failed-auth budget and is not counted against the `/v1` limiter.

Two families:

1. **Process counters** (in-memory, reset on restart): HTTP request counts and duration by
   method, route template, and status class (`2xx`/`4xx`/`5xx`). The API process records
   only its own request metrics.
2. **Store gauges** (SQL at scrape, survive restart): fetch success/fail, extraction status
   counts, review throughput, job queue depth, source health counts. Windows in §4.3.

Label cardinality: no `correlation_id`, raw URL, `source_id`, or document hash as a label.
Per-source detail stays in Postgres and logs.

Worker and health-monitor processes do not open a second HTTP port in v1. Their outcomes
are in JSON logs and in the tables the API scrape reads.

### 3.4 Alerts

An alert is a JSON object (§4.4) written as one log line at `WARNING` or `ERROR`, with
`event=alert`. Delivery is optional: when `ALERT_WEBHOOK_URL` is set, POST the same object
as `application/json`. The URL is operator config, not request input. Log webhook failures;
do not fail the monitor or the job because the webhook is down.

Webhook HTTP: timeout 5 seconds. Do not use `follow_redirects=True`. Either refuse
redirects, or follow hops manually and re-check scheme and host on every `Location` before
the next request (cap 5 hops). A blocked hop is a logged webhook failure. Whether the
configured URL itself may be localhost or a private address is §7; until that answer
exists, implementation of the live webhook POST waits. Log-only alerts do not wait.

v1 alert kinds:

| kind | When | Severity |
| --- | --- | --- |
| `source_down` | approved source `health_status=down` after a probe | error |
| `source_tls_expired` | `health_status=tls_expired` | error |
| `source_degraded` | `health_status=degraded` and `schema_drift=false` (HTTP 4xx, TLS nearing expiry, allowlisted expired TLS) | warning |
| `source_schema_drift` | health outcome `schema_drift=true` (do not also emit `source_degraded` for the same probe) | warning |
| `job_dead` | job `status=dead` | error |
| `job_stuck` | a job is still `running` with `locked_at` older than `JOB_LOCK_TIMEOUT_SECONDS`, or the worker just reclaimed that stale lock | error |

Source alerts apply to probe outcomes. Do not alert on `health_status=unknown` for a
never-probed approved source. Evaluate source alerts at the end of `run_health_monitor`
(already the cron path via `make health-monitor`). Emit one source alert per non-healthy
approved source that has been probed, on every run, including repeats, so a missed webhook
can recover on the next cron.

`job_dead`: emit when the worker marks a job dead, and emit again on each health-monitor
run for every job whose `status` is still `dead`, one alert per `job_id` per run. A dead
row stays dead until an operator requeues it, so the next monitor run can recover a missed
webhook.

`job_stuck` and reclaim: `claim_next_job` today always calls `reclaim_stale_jobs`, which
sets a stale `running` row back to `queued` and clears `locked_at`. A live worker can
therefore hide a stuck job from a later monitor scrape that only looks at `running`.
v1 requires both paths:

1. On the health-monitor run, select jobs that are `running` with stale `locked_at`
   **before** that run reclaims anything, and emit one `job_stuck` alert per such `job_id`.
2. When `reclaim_stale_jobs` (or the claim path that calls it) resets a stale lock, emit
   one `job_stuck` alert per reclaimed `job_id` at reclaim time.

`naijaledger_jobs_stuck` counts rows that are `running` with stale `locked_at` at scrape
time. After a reclaim the gauge can read 0 even though a `job_stuck` alert already fired.
That is expected.

Do not alert on a healthy source. Do not alert on extraction `quarantined` or
`unsupported`; those stay structured `INFO` events. Extraction `failed` is a structured
`WARNING` event with `event=extraction_failed`, not a page-level alert in v1 (failure
counts are on `/metrics`).

Keep existing probe behaviour: fingerprint drift still sets `degraded` and
`schema_drift=true`. The first fingerprint write (no previous value) is not drift.

### 3.5 Redaction

Never log, including in alert `detail` and log `msg`: `Authorization` or cookie headers,
partner export tokens, moderate tokens, `METRICS_TOKEN`, `DATABASE_URL` passwords, MinIO
secret keys, `LLM_API_KEY`, `PEADF_API_KEY`, `device_hash`, site-evidence captions, photo
bytes, raw document bytes, extraction payloads, OCR text, or webhook URLs that embed
credentials. Replace with `[redacted]`. These bans match spec 0070 §3.2 and §3.4.

Health and fetch logs may include source name, source id, and URL host+path. Drop query
strings from logged URLs in `msg`, extras, and alert `detail`.

### 3.6 What stays the same

`GET /health` stays the public liveness probe (`status`, `service`, `version`). It does not
run source probes and does not require `METRICS_TOKEN`.

Health SSRF guards, TLS allowlist, and fetch-before-parse stay as they are. The webhook
client follows §3.4 and §7; it does not loosen the health-probe rules.

## 4. Data contracts / schemas

### 4.1 Log object

```json
{
  "ts": "2026-12-30T23:40:00.000Z",
  "level": "INFO",
  "logger": "naijaledger.fetch",
  "msg": "fetch failed for Example (https://example.gov/doc.pdf): timeout",
  "service": "jobs",
  "correlation_id": "3f1c0a6e-2b7d-4c91-9e0a-1a2b3c4d5e6f",
  "event": "fetch_finished",
  "job_id": "…",
  "source_id": "…",
  "fetch_record_id": "…",
  "document_id": null,
  "duration_ms": 1204
}
```

`event` is a stable snake_case name when the line is a lifecycle or alert record:
`http_request`, `job_claimed`, `job_finished`, `fetch_finished`, `extraction_finished`,
`review_decided`, `health_checked`, `alert`.

### 4.2 HTTP

| Item | Contract |
| --- | --- |
| Request header | `X-Correlation-ID` optional |
| Response header | `X-Correlation-ID` always on API responses, including `/health` and errors |
| `GET /metrics` | Prometheus text; 404 if token unset; 401 if bearer missing or wrong; constant-time compare |
| `GET /health` | unchanged JSON; no metrics token |

CORS: `allow_headers=["*"]` already permits `X-Correlation-ID`. Expose
`X-Correlation-ID` in `Access-Control-Expose-Headers` so the browser can read it.

### 4.3 Metric names

Process:

| Name | Type | Labels |
| --- | --- | --- |
| `naijaledger_http_requests_total` | counter | `method`, `route`, `status_class` |
| `naijaledger_http_request_duration_seconds` | histogram | `method`, `route` |

Store gauges (scrape-time SQL):

| Name | Meaning |
| --- | --- |
| `naijaledger_fetch_records_24h` | gauge: `fetch_records` whose `requested_at` is in the last 24h, label `ok`=`true\|false` |
| `naijaledger_extractions_24h` | gauge: `extractions` whose `created_at` is in the last 24h, label `status` |
| `naijaledger_review_pending` | gauge: `review_decisions` with `decision=pending` |
| `naijaledger_review_decided_24h` | gauge: decisions with `decided_at` in the last 24h, label `decision` |
| `naijaledger_jobs` | gauge: job counts by `status` and `kind` |
| `naijaledger_jobs_stuck` | gauge: `running` jobs whose `locked_at` is older than `JOB_LOCK_TIMEOUT_SECONDS` |
| `naijaledger_sources_health` | gauge: approved sources by `health_status` |
| `naijaledger_metrics_store_up` | gauge: `1` if the scrape SQL succeeded, else `0` |

If Postgres is unreachable, `/metrics` still returns process counters and sets
`naijaledger_metrics_store_up 0`. It does not 500 the scrape.

### 4.4 Alert object

```json
{
  "event": "alert",
  "kind": "source_down",
  "severity": "error",
  "correlation_id": "…",
  "source_id": "…",
  "source_name": "…",
  "health_status": "down",
  "detail": "HTTP 503",
  "job_id": null
}
```

`job_dead` / `job_stuck` set `job_id` and may omit source fields. Webhook body is this
object. Timeout 5 seconds. No in-request retry. Recovery is the next health-monitor run
for source alerts, still-dead jobs, and still-stuck running jobs, plus the reclaim-time
`job_stuck` emit. `detail` uses the same redaction and query-string rules as logs.

### 4.5 Schema

```sql
ALTER TABLE jobs ADD COLUMN correlation_id text NULL;
CREATE INDEX ix_jobs_correlation_id ON jobs (correlation_id)
  WHERE correlation_id IS NOT NULL;
```

No change to `fetch_records`, `extractions`, `review_decisions`, or `sources`.

### 4.6 Settings

| Env | Default | Role |
| --- | --- | --- |
| `METRICS_TOKEN` | empty | `/metrics` bearer; empty → 404 |
| `ALERT_WEBHOOK_URL` | empty | optional alert POST target |
| `LOG_LEVEL` | `INFO` | root level |
| `CORRELATION_ID` | unset | CLI override; same allowlist as `X-Correlation-ID` |

Document these in `.env.example` with placeholder values only.

### 4.7 Code placement (implementation later)

Pure helpers, no classes unless a framework requires them:

- `naijaledger.observability.logging` — JSON formatter, `configure_logging(service)`
- `naijaledger.observability.correlation` — bind/get/generate, header and env parse
- `naijaledger.observability.metrics` — counters, scrape renderer, store gauges, token compare
- `naijaledger.observability.alerts` — emit + optional webhook
- `naijaledger.observability.redact` — header/URL/secret scrubbing

Wire `configure_logging` from `create_app` and each CLI `run`. Bind correlation in API
middleware and in `process_claimed_job`. Reclaim must surface reclaimed job ids so
`job_stuck` can fire.

## 5. Acceptance criteria (testable)

Each item maps to at least one automated test in the implementation PR.

- [ ] API log lines, and CLI `logging` records, parse as JSON and include `ts`, `level`,
      `logger`, `msg`, `service`, and `correlation_id`. A CLI summary `print` may be
      non-JSON. Uvicorn access logs are off.
- [ ] A request without `X-Correlation-ID` gets a generated id echoed on the response;
      a valid inbound id is reused; an invalid inbound id is replaced.
- [ ] An invalid `CORRELATION_ID` env value is replaced with a generated UUID4; a valid
      value is reused.
- [ ] Correlation middleware runs so a 429 from the rate limiter still returns
      `X-Correlation-ID`.
- [ ] A CORS response lists `X-Correlation-ID` in `Access-Control-Expose-Headers`.
- [ ] Enqueue stores `jobs.correlation_id`; the worker log line for that job uses the
      same id; a follow-on `normalize_load` job copies the fetch job’s id. A claimed
      job with null `correlation_id` gets a generated id stored and logged.
- [ ] `GET /metrics` returns 404 when `METRICS_TOKEN` is empty; 401 when the bearer is
      missing; 401 when the bearer is wrong; 200 with the correct bearer and Prometheus
      content type. Token compare uses `hmac.compare_digest`.
- [ ] Successful `/metrics` scrapes are not subject to the `/v1` limiter. After 10 failed
      `/metrics` auths from one client IP in 60 seconds, the next failed attempt returns
      429. `/health` stays 200 without a metrics token and does not require Postgres.
- [ ] After a fixture fetch success and a fixture fetch failure, scrape gauges include
      `naijaledger_fetch_records_24h` for `ok=true` and `ok=false`, using `requested_at`.
- [ ] After fixture extractions, `naijaledger_extractions_24h` counts by `status`, using
      `created_at`.
- [ ] Pending and decided `review_decisions` appear on the review gauges.
- [ ] Approved-source health counts and `naijaledger_jobs_stuck` appear on scrape.
- [ ] A scrape with Postgres down still returns HTTP 200 and `naijaledger_metrics_store_up 0`.
- [ ] Metric label sets do not include `correlation_id`, raw URL, or `source_id`.
- [ ] Health monitor emits `event=alert` JSON for probed `down`, `tls_expired`, `degraded`,
      and `schema_drift`, emits no alert for `healthy` or never-probed `unknown`, and does
      not emit both `source_degraded` and `source_schema_drift` for one drift probe.
- [ ] A job that exhausts attempts emits `kind=job_dead`. A later health-monitor run emits
      `job_dead` again while that job stays `dead`.
- [ ] A running job older than the lock timeout is alerted as `job_stuck` on the
      health-monitor run even if a later reclaim would clear `locked_at`. When
      `claim_next_job` reclaims that stale lock, the reclaim path also emits `job_stuck`
      for that `job_id`.
- [ ] When `ALERT_WEBHOOK_URL` is set and §7 is answered, the implementation POSTs the
      alert object without `follow_redirects=True`; a webhook transport error is logged
      and does not fail the monitor. Until §7 is answered, tests cover log-only emit and
      do not ship a live webhook POST.
- [ ] Log and alert fixtures that include `Authorization`, `METRICS_TOKEN`, a MinIO
      secret, `LLM_API_KEY`, `PEADF_API_KEY`, `device_hash`, a caption, or photo bytes
      render `[redacted]`. Query strings are stripped from logged URLs in `msg` and alert
      `detail`.
- [ ] `GET /health` response body is unchanged.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Secrets or tokens in JSON logs | Redaction helper; tests with fixture secrets including spec 0070 bans; never log env dumps. |
| Public scrape of `/metrics` | Fail closed without `METRICS_TOKEN`; constant-time bearer compare; failed-auth throttle. |
| High-cardinality metrics | Labels limited to route template, status class, kind, status. |
| Webhook as an SSRF hole | URL is operator env, not user input. No automatic redirects. Private-host policy waits on §7. |
| Worker reclaim hides a stuck job | Alert before reclaim on the monitor, and alert at reclaim time. |
| Log volume from loaders | Keep current log sites; change format and context, do not add per-row INFO. |
| Scrape load on Postgres | Gauges are counts with a 24h window or status `GROUP BY`, not full table dumps. |
| Correlation header or env injection | Allow only `[A-Za-z0-9._-]{1,128}`; otherwise generate. |
| Health alerts paging on first fingerprint | First fingerprint write is not drift (current behaviour). |
| Repeat source and dead-job alerts on every cron | Intentional in v1 so a missed webhook retries on the next run. A silence window can follow later. |

## 7. Open questions

Blocking for **live webhook POST** (not for JSON logs, correlation IDs, `/metrics`, or
log-only alerts):

1. **May `ALERT_WEBHOOK_URL` target localhost or a private address?** Spec 0070 §3.3
   blocks loopback, private, link-local, and CGNAT for engine outbound fetches. A
   self-hosted chat bridge often lives on those addresses. Decide one:
   - the webhook is operator-trusted and exempt from the private-host block, or
   - v1 webhooks must use a public `http(s)` URL that passes
     `assert_outbound_url_allowed`.
   Do not guess. Label #61 and this PR `needs-human` until that answer exists.

Non-blocking:

- Hosted dashboards, tracing, and an admin UI can follow after this contract ships.
- Production webhook destination (chat, email bridge, or none) is an operator choice
  once the private-host question is answered. Empty `ALERT_WEBHOOK_URL` means log-only.
- After parallel spec PRs land, a later index PR can add the 0075 row to
  `specs/README.md`. This PR does not edit that file.
