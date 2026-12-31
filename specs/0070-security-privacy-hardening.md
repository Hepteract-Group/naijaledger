# Spec 0070 — Security & privacy hardening (E12.3)

- **Epic / Issue**: E12.3 / [#62](https://github.com/Hepteract-Group/naijaledger/issues/62)
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — this spec inventories gaps against
  `.cursor/rules/security-and-privacy.mdc` and names the close-the-gap work.
  Product behaviour stays as already specified. Secret-manager vendor and
  `#232` party-field publication stay outside this ticket. Implementation
  PRs that touch secrets or privilege still follow `CONTRIBUTING.md`
  (human review).

Inventory base: `origin/main` at `bd873af27f48334a53538fa38571e61c812b612e`.

## 1. Problem

`SYSTEM_DESIGN.md` §5.3 and `.cursor/rules/security-and-privacy.mdc` require:
no secrets in the repo; minimise PII; SSRF guards on URL fetches; lawful
fetching; least-privilege DB/storage credentials; openness as the security
model.

Those rules exist. The running system on `main` only partly meets them.
Enhancer ingest already has a strong blocked-host + DNS + redirect guard
(`enhancers/url_guard.py`). Most other outbound fetches use the weaker
`validate_probe_url` (scheme + hostname denylist only) and follow redirects
without re-checking the hop. The public API still uses the same Postgres
credentials as writers. Production secret-manager wiring is a design
sentence with no fail-closed boot check. `#62` is p1 and has no spec.

This spec is the contract for closing those gaps. Feature work stays on
the tickets named in §2.

## 2. Scope & non-scope

- In scope:
  - Inventory every `.cursor/rules/security-and-privacy.mdc` bullet against
    code on `main` (§3.1).
  - One shared outbound URL policy, at least as strong as the enhancer
    blocked-address class, applied to every engine fetch path (§3.3).
  - Keep the public `/v1` API free of any endpoint that fetches a
    caller-supplied URL.
  - Secrets: gitignore + `.env.example` stay; CI secret scan; production
    refuses compose/local default credentials (§3.2).
  - PII on surfaces that already exist: public party DTOs stay withheld
    (`#232`); site-evidence hashes the submitted device key; moderation
    tokens are not partner-export tokens; logs omit secrets and contributor
    identifiers (§3.4).
  - Document remaining least-privilege gaps that already have tickets
    (`#129` read role) and the MinIO/Memgraph credential gaps this ticket
    owns as fail-closed production checks (§3.5).
  - Lawful fetch: no new sources, no closed-source bypass, keep loader
    pacing and signed `docs/licences/` gates (§3.6).
  - Tests named in §5.
- Out of scope:
  - Rewriting the product, UI, loaders, or public DTOs.
  - Implementing `#126` (bind `reviewer` to authenticated identity).
  - Implementing `#129` (separate Postgres read role) — record the gap;
    `#129` owns the role and the API wiring.
  - `#102` admin portal auth model.
  - `#56` / `#57` election observer capture, OCR, and encryption-at-rest
    schema (this spec only states the future PII contract those tickets
    must meet). Field-level encryption of future observer tables is
    `#56` only.
  - `#60` Merkle log, `#61` observability stack, `#63` FOI pipeline,
    `#92` poisoning threat model.
  - `#232` which party enrichment fields may appear publicly.
  - Choosing AWS/GCP/Vault or any other secret-manager product.
  - Disk/volume encryption vendor. Volume encryption at deploy is
    `#220`. This ticket does not add field-level encryption for current
    site-evidence rows.
  - Editing `specs/0054-site-evidence-mvp.md` in this spec PR. The
    implementation PR updates 0054 for hashed `device_hash` storage
    and K=3 counting.
  - Reversing Scrapling impersonation already specified in `specs/0004`.
  - Enabling sources, live Memgraph writes, or `naijaledger_demo`.
  - Widening `HTTP_INSECURE_TLS_HOSTS` beyond the founder NOCOPO allowlist.

## 3. Design

### 3.1 Gap inventory (rule → `main` → close in)

| Rule bullet | Already on `main` | Gap | Close in |
| --- | --- | --- | --- |
| Never commit secrets. `.env` local; secret manager in prod. `.env.example` placeholders only. | `.gitignore` ignores `.env` / `.env.*` except `.env.example`. Example file uses placeholders (`changeme`, empty keys). | No CI secret scan. `Settings` and `DEFAULT_DATABASE_URL` boot with local compose passwords. No production fail-closed check. No secret-manager client (and none is required if the host injects env). | This spec §3.2. Deploy runbook `#220` may later name the manager. |
| Minimize PII. Observers/tipsters: minimum collect, hash identifiers, encrypt at rest, restrict access. | Public `PublicParty` / journey embeds omit `identifiers` and `address` (`specs/0023`, `#232`). Site-evidence EXIF/GPS stripped from archived bytes; public DTOs omit `device_hash`; unpublished photos 404. Spec `0009` prefers local OCR for election scans. Spec `0015` forbids tipster/observer PII in LLM match payloads. | Observer/tipster capture is not built (`#56`). `device_hash` is stored as submitted (min length 32). Published sightings expose capture GPS per approved `specs/0054`. No field-level encryption on stored capture GPS or captions. `#232` still open. | This spec §3.4 hashes the device key and defers field-level encryption. Volume encryption owner: deploy `#220`. Future observer tables: `#56` only. `#232` keeps its own decision. |
| SSRF guards on any endpoint that fetches a user-supplied URL (block localhost/link-local/`file:`; validate scheme+host). PeaDF blocked-host pattern. | Public GET API has no URL-fetch endpoint (`specs/0023`). Enhancer ingest: scheme, userinfo, hostname, IP literal, DNS answers, CGNAT, per-redirect allowlist (`url_guard.py`). Health/static/scrapling/playwright/catalog children call `validate_probe_url`. Anambra DataTables and publication URLs also call `validate_probe_url`. | `validate_probe_url` does not block private IP literals (`http://10.0.0.1/`), link-local literals, userinfo, or DNS answers that resolve privately. Static/catalog fetches, OCP, and Adamawa use `follow_redirects=True` with no hop re-check. GovSpend `httpx.Client` leaves the default `follow_redirects=False` and still has no SSRF helper. Anambra’s session `GET` of `ANAMBRA_URL` skips `validate_probe_url`. Scrapling uses `follow_redirects=True` and does not inspect the final URL. Playwright `DynamicFetcher` checks the final host only for the insecure-TLS allowlist. Health probes follow redirects when TLS is verified and do not re-check the final URL. | This spec §3.3. |
| Respect law/ToS. Closed/paywalled sources go through FOI/legal, not brute-force scraping. | Enhancer text policy in `specs/0051`. Loader pacing. Licence files under `docs/licences/`. `SECURITY.md` private reporting. | None that `#62` should “fix” by scraping harder. Closed sources stay `#63`. | This spec §3.6 (keep existing gates). |
| Least privilege. Separate read vs write roles for the public API. | Public handlers are SELECT-only by convention (`specs/0023`). Partner export uses bearer tokens. `.env.example` lists `MEMGRAPH_USER` and `MEMGRAPH_PASSWORD`. | Public API `get_connection` uses `DATABASE_URL` (writer). Site-evidence upload/moderate write through that same engine. One MinIO key pair for archive read and write. Memgraph compose has no auth; API Bolt defaults to unauthenticated local URI. `MemgraphClient.from_url` always opens the driver with `auth=None`. `Settings` never reads `MEMGRAPH_USER` or `MEMGRAPH_PASSWORD`. | `#129` owns the Postgres read role. This spec §3.5 owns production fail-closed defaults, Memgraph client credentials, and documents MinIO split as follow-up unless a production boot check is cheap. |
| Lawful & nonpartisan. No evasion/anonymity tooling; no partisan targeting. Openness is the security model. | README / CONTRIBUTING / SYSTEM_DESIGN P4. | None for `#62`. Do not add anonymity tooling. Scrapling stealth stays as already specified fetch adaptivity. | No change. |

Related tickets this spec must not absorb: `#126`, `#129`, `#102`, `#56`,
`#57`, `#60`, `#61`, `#63`, `#92`, `#232`.

### 3.2 Secrets

Local development keeps compose defaults and `.env`. Production must not.

1. Keep `.env` git-ignored. `.env.example` continues to list keys with
   placeholders only. Never commit real tokens, MinIO keys, or partner
   bearer values.
2. Add a CI secret scan on pull requests and `main`. The scanner is an
   OSS tool (gitleaks or equivalent). A finding fails the job. Do not
   add ignore rules for real credentials.
3. Introduce an explicit environment flag, `NAIJALEDGER_ENV`, values
   `development` (default) and `production`. When `production`:
   - refuse to start if `DATABASE_URL` is missing, or if the URL uses
     the documented local username/password pair `naijaledger` /
     `naijaledger` on any host (including
     `naijaledger:naijaledger@localhost` and
     `naijaledger:naijaledger@db:5432/naijaledger`);
   - refuse to start if MinIO access or secret is missing or still
     `changeme`, on any endpoint;
   - refuse to start if `API_PARTNER_EXPORT_TOKENS` is unset only when
     export is required — empty tokens already 401 export; production
     may keep export disabled;
   - do not invent a secret-manager SDK. The host injects env from
     whatever manager ops later chooses (`#220`).
4. Logs and error strings must not print `DATABASE_URL` passwords,
   MinIO secrets, partner tokens, `LLM_API_KEY`, or `PEADF_API_KEY`.
5. Partner tokens stay in env for v1 (`specs/0025`). Hashing tokens at
   rest remains the follow-up already named in 0025; this spec does
   not add a token table.

### 3.3 Shared outbound URL policy (SSRF)

Public HTTP:

- No `/v1` route accepts a URL and fetches it. Site-evidence accepts
  photo bytes, not a remote URL. Provenance may *display* an external
  `source_url`; the engine does not fetch that URL on a public request.
- A later endpoint that does fetch a caller-supplied URL is forbidden
  until it uses this policy. That includes any future PeaDF
  `extract-content` hop.

Engine outbound fetches (registry URLs, catalog children, finance
loaders, health probes, enhancer ingest):

Promote the blocked-address class already in `enhancers/url_guard.py`
into one shared function, e.g. `assert_outbound_url_allowed(url)`, used
by every fetch path. Enhancer ingest keeps its **additional** host
allowlist on top of the shared check.

Shared check, before any socket:

- scheme is `http` or `https` only (`file:`, `javascript:`, `data:` fail);
- no userinfo;
- hostname present;
- hostname is not `localhost`, `*.localhost`, `127.0.0.1`, `::1`, `0.0.0.0`;
- hostname is not a literal in loopback, private, link-local, reserved,
  multicast, unspecified, or CGNAT `100.64.0.0/10` (IPv4-mapped IPv6
  unwrapped);
- if the hostname is a name, resolve it and reject if **any** answer is
  in that blocked class (DNS rebinding / private answer).

Redirects:

- Do not use `follow_redirects=True` on a guarded fetch.
- Follow hops manually. Re-run the shared check on every `Location`
  before the next request. Cap hops (implementation picks a small
  integer, default 5). A blocked hop fails the fetch; do not archive
  the redirect target.
- Scrapling (`fetch/scrapling_fetch.py`) and Playwright
  (`fetch/playwright_fetch.py`) must reject the fetch when any hop or
  the final URL fails `assert_outbound_url_allowed`. Do not archive
  that body. Checking only the seed URL is not enough.
- Health probes must re-check the final URL after redirects, including
  when TLS is verified.

Every engine outbound HTTP GET/POST and browser fetch uses the shared
check. The implementation PR greps remaining `httpx` / Scrapling /
Playwright requests. Named examples:

- `sources.health.validate_probe_url` becomes a thin wrapper or is
  replaced; the health-probe final URL is checked too;
- `fetch/static.py`, `fetch/scrapling_fetch.py`,
  `fetch/playwright_fetch.py`, `fetch/link_discovery.py`;
- health TLS `create_connection` to the probe host (check before TCP);
- `finance/ocp_load.py`, `finance/govspend_load.py` (shared check
  before GET even though GovSpend does not follow redirects by
  default), `finance/adamawa_projects_fetch.py`,
  `finance/anambra_awarded_fetch.py` including the session `GET` of
  `ANAMBRA_URL`, and any other finance GET or POST added later;
- enhancer paths keep `assert_enhancer_url_allowed` **and** the shared
  blocked-address class (already true if enhancer guard calls the
  shared helper).

`HTTP_INSECURE_TLS_HOSTS` stays an exact-host allowlist. Insecure TLS
still must not follow a redirect off the allowlisted host (already true
in health probe). Shared SSRF checks still apply to that host.

Tests mock DNS. CI does not need live network for SSRF cases.

### 3.4 PII minimization (current surfaces)

Keep:

- Public party JSON omits `identifiers` and `address` until `#232`.
- Public site-evidence list and photo routes omit `device_hash`.
- Photo bytes served only for `published_sighting`.
- EXIF/GPS stripped from archived photo bytes (`strip_exif_reencode`).
- Flags remain hypotheses. Stories stay behind `review_decisions`.

Change:

1. **Device key.** On `POST /v1/site-evidence`, keep the minimum-length
   check on the submitted string (`DEVICE_HASH_MIN_LEN`, currently 32),
   not on the 64-char digest. Then hash the stripped UTF-8 value with
   SHA-256 and store only the hex digest. Clients that already send a
   64-char hex digest still produce a stable distinct key (hash of the
   submitted string). Do not log the raw form field. K=3 counts
   distinct stored digests. This spec PR edits only
   `specs/0070-security-privacy-hardening.md`. The implementation PR
   updates `specs/0054-site-evidence-mvp.md` for hashed storage and
   K=3.
2. **Moderation privilege.** `POST /v1/site-evidence/{id}/moderate`
   currently accepts `API_PARTNER_EXPORT_TOKENS`. That mixes a newsroom
   export secret with a write that can publish a sighting. Split:
   - new env `API_SITE_EVIDENCE_MODERATE_TOKENS` (placeholder empty in
     `.env.example`);
   - empty list → moderate returns 401;
   - partner export tokens must not authorize moderate;
   - compare with `hmac.compare_digest`, same as export.
   `#102` / `#126` may later replace this with operator auth. Until
   then this token is the fail-closed operator gate.
3. **Capture GPS on published sightings.** Keep the approved `0054`
   public contract (`capture_lat` / `capture_lng` when stored). Do not
   add names, phone numbers, or account ids to that payload.
4. **Encryption at rest.** Field-level encryption is deferred. Current
   site-evidence rows keep stored capture GPS and captions without
   field-level encryption. Volume/disk encryption at deploy is owned
   by `#220`. This spec names no encryption vendor. Future
   observer/tipster tables (`#56` only) must: collect the minimum;
   store a hash of any observer identifier (`data-model.md` already
   sketches `observer_ref` hashed); restrict read access; encrypt
   identifier material at rest. `#62` does not create those tables.
5. **Logs.** Request logs must not include `device_hash`, captions,
   partner/moderate tokens, or photo bytes.

Election OCR sending scans to a hosted vision model stays off by
default (`VISION_LLM_ENABLED=false`) per `0009`.

### 3.5 Least privilege

- `#129` remains the ticket that provisions a Postgres `SELECT`-only
  role and points public GET handlers at it. This spec does not write
  that migration. Implementation of `#62` must not grant the public
  process extra rights.
- Site-evidence upload and moderate are writes. After `#129`, those
  routes keep a write-capable credential; public GET routes do not.
- Production boot (§3.2) refuses default MinIO keys. Distinct MinIO
  read vs write users are desirable and may land in the same
  implementation PR if the change stays small; otherwise file a
  follow-up. Do not make the archive bucket public-read.
- `MemgraphClient.from_url` currently opens every driver with
  `auth=None`. `Settings` does not read `MEMGRAPH_USER` or
  `MEMGRAPH_PASSWORD`. Implementation must send those credentials
  whenever they are set, including on a local URI.
- Local Memgraph hosts are exactly `localhost`, `127.0.0.1`, and
  `::1` (including `[::1]`). Any other host is non-local, including
  the compose service hostname `memgraph`.
- If `NAIJALEDGER_ENV=production` and `MEMGRAPH_URI` is non-local,
  require `MEMGRAPH_USER` and `MEMGRAPH_PASSWORD`, and open the
  driver with those credentials rather than `auth=None`. Development
  may keep unauthenticated local compose.

### 3.6 Law, ToS, nonpartisan

- This work enables no new source and fetches no new host.
- Closed, paywalled, or unsigned sources stay on the FOI/legal path
  (`#63`) and `docs/licences/` gates.
- Keep existing loader pacing. Do not add CAPTCHA bypass, stolen
  cookies, or anonymity networks.
- Scrapling impersonation stays as `specs/0004` already specified.

### 3.7 Implementation slices (later PRs, not this spec PR)

Suggested order so each PR stays reviewable:

1. Shared outbound URL policy + hop checks + tests.
2. Secrets: `NAIJALEDGER_ENV` fail-closed boot, CI secret scan, log
   redaction tests.
3. Site-evidence device-hash + moderate-token split + public DTO
   regression tests. Implementation updates `specs/0054` in that PR.
4. Production Memgraph credential wiring and check; MinIO default-key
   refusal (already in slice 2).

`#129` can proceed in parallel; it is not blocked on slice 1.

## 4. Data contracts / schemas

No new public resource. No change to canonical finance tables.

### Settings (additive)

| Env | Purpose |
| --- | --- |
| `NAIJALEDGER_ENV` | `development` (default) or `production` |
| `API_SITE_EVIDENCE_MODERATE_TOKENS` | Comma-separated operator tokens for site-evidence moderate. Empty = 401. Distinct from `API_PARTNER_EXPORT_TOKENS`. |

Existing keys keep their names: `DATABASE_URL`, `MINIO_*`,
`API_PARTNER_EXPORT_TOKENS`, `MEMGRAPH_URI`, `MEMGRAPH_USER`,
`MEMGRAPH_PASSWORD`, `HTTP_INSECURE_TLS_HOSTS`.

### Functions

```python
def assert_outbound_url_allowed(url: str) -> None: ...
def follow_outbound_redirects(
    http_client: httpx.Client,
    url: str,
    *,
    max_hops: int = 5,
) -> httpx.Response: ...
def hash_device_key(submitted: str) -> str: ...  # sha256 hex
def require_moderate_token(...) -> str: ...
def assert_production_secrets(settings: Settings) -> None: ...
def memgraph_auth(
    user: str | None, password: str | None
) -> tuple[str, str] | None: ...
def is_local_memgraph_host(hostname: str | None) -> bool: ...
```

`assert_enhancer_url_allowed` remains, implemented with the shared
blocked-address helpers plus the enhancer host allowlist.

### Site-evidence store

`site_evidence.device_hash` stores `hash_device_key(submitted)`.
Length checks apply to `submitted` before hashing. Public responses
unchanged except that stored values are digests. Implementation
updates `specs/0054-site-evidence-mvp.md`.

### Production boot

`assert_production_secrets` raises before serving traffic when
`NAIJALEDGER_ENV=production` and a required secret is missing, MinIO
keys are still `changeme`, or `DATABASE_URL` still uses the
`naijaledger` / `naijaledger` username/password pair on any host.

## 5. Acceptance criteria (testable)

Inventory / spec PR (this change):

- [ ] `specs/0070-security-privacy-hardening.md` exists and maps every
      security-and-privacy rule bullet to a gap or a “already met” note.
- [ ] Spec lists `#126`, `#129`, `#102`, `#56`, `#232` as out of scope
      with owners.
- [ ] This spec PR changes only `specs/0070-security-privacy-hardening.md`
      and states that implementation updates `specs/0054`.

Implementation (later PRs; each maps to at least one automated test):

- [ ] `assert_outbound_url_allowed` rejects `file:`, `javascript:`,
      userinfo URLs, `localhost`, `127.0.0.1`, `http://10.0.0.1/`,
      `http://169.254.1.1/`, `http://192.168.0.1/`, CGNAT literals,
      and a hostname whose mocked DNS answers include a private
      address.
- [ ] Every engine outbound HTTP GET/POST and browser fetch uses
      `assert_outbound_url_allowed` on the request URL (unit tests with
      mocks). Named examples include static fetch, catalog child
      fetch, health probe, Scrapling, Playwright, OCP load, GovSpend
      load, Adamawa fetch, Anambra DataTables/publication fetches, and
      the Anambra session `GET` of `ANAMBRA_URL`.
- [ ] A 302 to `http://127.0.0.1/` or a private literal is not
      followed; no archive row for the blocked hop.
- [ ] Scrapling and Playwright reject the fetch when any hop or the
      final URL fails `assert_outbound_url_allowed`, and do not archive
      that body.
- [ ] Health probe re-checks the final URL after a verified-TLS
      redirect.
- [ ] Enhancer ingest still rejects off-allowlist hosts and still
      re-checks every redirect.
- [ ] Public `/v1` OpenAPI still has no route that accepts a URL to
      fetch.
- [ ] CI runs a secret scan; a fixture with a planted fake key fails
      the scan job (or the scan config is tested).
- [ ] `NAIJALEDGER_ENV=production` raises at startup when
      `DATABASE_URL` uses `naijaledger` / `naijaledger` on any host,
      or when MinIO access or secret is `changeme`. Development still
      boots with compose defaults.
- [ ] Production + non-local `MEMGRAPH_URI` (any host other than
      `localhost`, `127.0.0.1`, or `::1`) without user/password raises
      at startup. A non-local production URI opens the driver with
      `MEMGRAPH_USER` / `MEMGRAPH_PASSWORD`, not `auth=None`. When
      those env vars are set, the client sends them even on a local
      URI.
- [ ] `POST /v1/site-evidence` still rejects a submitted device key
      shorter than 32 characters; stores SHA-256 of the submitted
      value; two uploads with the same submitted key still count as
      one device for K=3; public list/photo JSON still omit
      `device_hash`. Implementation PR updates spec 0054.
- [ ] Partner export token on `POST .../moderate` returns 401;
      moderate token succeeds; empty moderate token list returns 401.
- [ ] Public party JSON still omits `identifiers` and `address`.
- [ ] Log fixtures / caplog tests show tokens and raw device keys are
      not written.
- [ ] No new source seed. No live Memgraph write in tests (spec 0068).

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Shared SSRF check blocks a lawful portal that redirects across hosts | Allow the hop only after the shared blocked-address check; enhancer allowlists stay source-specific. Do not add a global public-web allowlist for registry fetches. |
| DNS check flakes in CI | Tests patch resolve; production uses real DNS. Fail closed on resolution failure for guarded fetches (same as enhancer ingest today). |
| Hashing `device_hash` splits K=3 counts for already-stored raw keys | Implementation PR includes a one-shot hash of existing rows, or documents that MVP fixture rows are re-seeded. Do not publish `device_hash` either way. |
| Moderate-token split breaks a demo that reused export tokens | Document the new env in `.env.example`. Empty default fails closed. |
| Production fail-closed surprises a local-run that set `NAIJALEDGER_ENV=production` by mistake | Default remains `development`. |
| Scope creep into `#129` / `#126` / admin auth | Those stay separate tickets. This spec only fail-closes secrets and splits the moderate token. |
| Secret scan false positives on `.env.example` placeholders | Placeholders are not live credentials; tune the scanner allowlist for `changeme` / empty values only. |

## 7. Open questions

- None blocking this spec.
- Secret-manager **product** is deferred to deploy (`#220`); env
  injection is enough for the production boot check.
- Field-level encryption of current site-evidence GPS and captions is
  deferred. Volume encryption owner is deploy `#220`. Future observer
  tables are `#56` only. No vendor is named.
- Distinct MinIO read vs write users: in the implementation PR if
  small, otherwise a follow-up issue after this spec merges.
- `#232` remains the human decision for party identifiers/address on
  public pages.
- `#126` remains the decision for how `reviewer` binds to a person.
