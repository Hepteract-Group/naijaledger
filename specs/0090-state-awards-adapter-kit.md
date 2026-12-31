# Spec 0090 — Shared HTML/OpenAPI state awards adapter kit

- **Epic / Issue**: E2/E5 / [#239 Shared HTML/OpenAPI state awards adapter kit](https://github.com/Hepteract-Group/naijaledger/issues/239)
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no

## 1. Problem

Ekiti was the first live HTML awards loader (`specs/0032-ekiti-html-portal-load.md`). The local
demo seed **#223 chore: demo load Ekiti (± OCP) + graph rebuild so local Explore/Map/Graph are
non-empty** filled Explore from that one state. OCP here is the Open Contracting
Partnership. That is **not** national scope.

Later state loaders landed as copies, not as one configurable kit. On `main` today,
`engine/src/naijaledger/finance/html_portal.py` still holds per-state converters
(`ekiti_html_to_ocds_package`, `osun_html_to_ocds_package`, `anambra_html_to_ocds_package`,
and later families). Shared pieces already exist — naira/date parsers, header aliases,
`normalize_portal_status` in `portal_vocab.py`, URL-keyed `AdapterSpec` — but adding a peer
still means a new converter, a new `method_version` constant, and a new `PORTAL_SOURCES` key.

Specs 0043 and 0044 deferred the full portable kit to **#239 Shared HTML/OpenAPI state
awards adapter kit**. Ebonyi live HTML (**#199 spec: Ebonyi awarded-contracts HTML loader**)
is specified separately as `specs/0086-ebonyi-awarded-contracts-html.md`, which is on
`main` after [PR 386 spec: Ebonyi awarded-contracts HTML loader (#199)](https://github.com/Hepteract-Group/naijaledger/pull/386)
merged. That spec records a 2026-12-30 probe: the live leaf is
`https://ebonyieprocure.eb.gov.ng/award_contract_.php`, the HTML table body is empty, and
rows come from a DataTables JSON POST. Ebonyi is therefore **not** the same static
awarded-contracts table as Osun. OpenAPI list + `PackagesApi/{id}` child fetch is
**#235 State OCDS portals: OpenAPI list + PackagesApi/{id} child fetch**, not this kit’s
fetch implementation.

This spec is the kit contract. It does not enable a source, seed a new leaf, or load data.

Derives from `docs/architecture/SYSTEM_DESIGN.md` §4.1–4.5 and the coverage-honesty
milestone on #239.

## 2. Scope & non-scope

- **In scope**
  - One frozen config record per awards source: leaf URL, allowed hosts, `fetch_method`,
    HTML table family (header aliases or a documented index map), field map, award-id rule,
    `identity`, status vocabulary, optional OpenAPI path templates, optional child-fetch hook
    name.
  - Shared HTML-table mapper that Ekiti (reference), Osun (second-state proof), and
    Anambra call. Existing public functions may remain as thin wrappers so current tests
    keep their names.
  - Shared amount, date, Open Contracting Data Standard identifier (OCID), header-map,
    and status helpers. Method is stored only when
    the source prints a method; HTML tables that have no method column leave `tender.method`
    null.
  - OpenAPI **hooks** in the config (list path, package-path template, process-id field).
    Live OpenAPI fetch stays #235.
  - Docs: “Ekiti demo ≠ national scope”, and how to add a state as a config row.
  - Fixture tests for two configs (Ekiti + Osun). No live network in unit tests.
- **Out of scope**
  - Implementing the kit in this spec PR.
  - Enabling, approving, or seeding any source. `catalog.py` is unchanged by the spec PR
    and by the kit refactor of sources that already load.
  - Full 36-state bake-off in one implementation PR.
  - Ebonyi live HTML seed/loader (**#199 spec: Ebonyi awarded-contracts HTML loader** /
    spec 0086). The kit must later be able to express Ebonyi as a config row
    (`identity="ocp"` for Open Contracting Partnership (OCP) identity, award id
    `{ocid}:award:0`). Because 0086 recorded a DataTables JSON fetch, that later row may
    need its own fetch hook. This kit does not add that source. An Ebonyi
    fallback still waits for spec 0086’s founder-signed `docs/licences` gate.
    This kit still does not seed Ebonyi.
  - Trap hosts and unread leaves: **#200 spec: Ogun awards JSON API loader** (licence
    `needs-human`), **#201 spec: Ondo contract-award CSV and PDF loader**, **#202 spike:
    find a live Edo award page**, **#204 spec: Delta project-detail HTML loader**. Do not
    seed those paths.
  - Live OpenAPI list + package child fetch (**#235 State OCDS portals: OpenAPI list +
    PackagesApi/{id} child fetch**) and **#237 Persist agency parties.address from Ekiti
    OCDS packages (no public DTO change)**.
  - Changing OCP identity rules in `specs/0041-ocp-state-bulk-awards.md` §3.1.
  - Inventing amounts, methods, statuses, OCIDs, or Benue figures.
  - Published claims / `review_decisions`.
  - Live Memgraph writes. `naijaledger_demo`.

## 3. Design

### 3.1 Second-state pick (closed)

#239 asked: second state if Anambra blocks? Answer recorded on the ticket: **Osun
#198 Osun awarded-contracts HTML loader (OCP-identity; portable beyond Ekiti), or
Ebonyi #199 spec: Ebonyi awarded-contracts HTML loader if Anambra blocks**.

On `main` at this spec:

- Anambra does **not** block. Issue **#189 Anambra awarded-contracts HTML loader
  (portable HTML awards family)** is closed. Spec 0043 is Implemented. Fixtures
  and `portal-load-anambra` exist. Live fetch uses the DataTables path in
  `anambra_awarded_fetch.py` (spec 0043 / **#246 Anambra awarded_contracts
  DataTables/AJAX populated fetch**).
- The kit’s **second-state proof is Osun** (`https://egp.osunstate.gov.ng/awarded_contracts.php`),
  because that is the closed pick, Osun already loads with `identity="ocp"`, and Osun is a
  static awarded-contracts table (stronger portability test than Anambra’s custom fetch).
- Ebonyi is the fallback second state. Use Ebonyi only if a later implementation finds
  Osun’s HTML leaf unusable. That fallback is a spec update. Spec 0086 already records
  that Ebonyi’s live rows are DataTables JSON, not a static Osun-style table. The
  implementer does not swap states silently. An Ebonyi fallback still waits for spec
  0086’s founder-signed `docs/licences` record. This kit still does not seed Ebonyi.

Anambra stays a required existing config. The kit must not regress Anambra fixtures or
`identity="ocp"` on the Anambra adapter. Anambra’s custom fetch stays a named fetch hook,
not a second table mapper.

### 3.2 What already exists (do not rebuild)

| Piece | Where it lives now | Kit rule |
| --- | --- | --- |
| URL → adapter | `adapters.py` `ADAPTERS_BY_URL` | Kit config is the source of that row |
| HTML table extract | `extract_table_rows` | Shared; no second parser |
| Header aliases | `_header_column_map` | Shared; Osun/Anambra already header-based |
| Amounts / dates | `parse_naira_amount`, `parse_portal_date` | Shared; never fork |
| Status fold | `portal_vocab.normalize_portal_status` | Shared with **#236 Portal Status enum normalize + procurement method map (adapter-generic; Ekiti vocab first)**; unknown stays raw |
| Portal load | `naijaledger-portal-load --source …` | Keep; product default uncapped |
| Startup | `PORTAL_SOURCES` auto-joins demo-load | Adding a **new** portal is a later loader ticket, not this kit |

### 3.3 Families

The kit is one registry with a `family` field. First implementation PR migrates the
**html_table** family for Ekiti (reference) and Osun (second state). Anambra table mapping
joins that same mapper in the same PR so the PHP awards family is not left forked.

Other families keep their current converters until a follow-up registers them as config
rows. They must keep working. The kit must not break Kogi mixed Status-width rows, Sokoto
synthetic OCIDs, Benue `data-page-data`, Adamawa cards, Lagos PDF, or Jigawa XLSX.

| Family | Examples on `main` | First kit PR |
| --- | --- | --- |
| `html_table` | Ekiti, Anambra, Osun, Kogi | Migrate Ekiti + Osun + Anambra. Kogi may stay on its converter if mixed-width is not yet a config variant; Kogi tests still pass |
| `html_publications` | Sokoto | Leave converter; register later |
| `html_embedded_json` | Benue | Leave converter; register later |
| `html_cards` | Adamawa | Leave converter + pagination fetch; register later |
| `pdf_register` / `xlsx` | Lagos, Jigawa | Out of the HTML/OpenAPI kit migration |
| `openapi_json` | Ekiti OpenAPI (#235) | Config hooks only |

### 3.4 Flow

```text
config = kit_config_for_url(source.url)          # allowlisted host; no caller URL
fetch via config.fetch_hook or scrapling         # archive before parse (P1)
  → html_table_to_ocds_package(bytes, config)
  → create_extraction(payload=package, method_version=config.method_version)
  → normalize_ocds_document
  → load_normalized_release(identity=config.identity)
```

OpenAPI path (when #235 lands, using this config):

```text
GET {base}{openapi_list_path}                    # host allowlisted
  → optional GET {base}{openapi_package_path}    # child fetch hook; empty packages stay empty
  → same normalize/load path
```

Callers never pass a fetch URL. Every URL the fetch hook uses comes from the config
(leaf, DataTables API, publication fallback, OpenAPI path). Hosts come from the
config allowlist. After each redirect, re-check the host against that allowlist.
Anambra extra URLs stay on `eprocure.bpp.an.gov.ng`:
`https://eprocure.bpp.an.gov.ng/api/api-request.php` and
`https://eprocure.bpp.an.gov.ng/award_publication.php`. Osun
`award_publication.php` is not a fetch URL for this kit (spec 0044). Server-Side
Request Forgery (SSRF) rule: `.cursor/rules/security-and-privacy.mdc`.

### 3.5 Field rules

- Publisher Open Contracting Data Standard (OCDS) identifier (`ocid`) matching
  `^ocds-[a-z0-9]+-.+` is the upsert key when the portal prints one.
- Amount: `parse_naira_amount`. Unparseable or empty → omit `value` / store null. Never invent.
  Publisher `₦0` stays 0 (Adamawa rule in spec 0050; kit must not null zeros).
- Status: store `status_raw`; `status_display` only for the #236 fold (`Valid` / `Completed` /
  `Ongoing`). Unknown raw is kept. No new invented enum.
- Method: only when the source field is present (OpenAPI `ProcumentMethodName` or a printed
  HTML column). HTML-only Ekiti/Osun/Anambra leave method null, matching current tests.
- Optional columns (Class, Asset Range, Employee, Status, Publication Date, Remark): map when
  the header exists; blank when absent. Portal descriptors are not Corporate Affairs
  Commission (CAC) facts.
- `award_id_rule` is independent of `identity`. Copy each source’s current award-id
  shape. Do not derive the award id from the load identity.
  - `legacy_suffix` → `{ocid}-award`. Ekiti uses this today. Anambra’s mapper also
    uses this today.
  - `ocp_award0` → `{ocid}:award:0` for a single HTML award row. Osun uses this
    today. Ebonyi later uses this shape, after spec 0086’s licence gate.
- Current `main` does **not** pair identity with award-id shape. Kogi, Sokoto, and
  Benue load with `identity="legacy"` and emit `{ocid}:award:0`. Lagos and Jigawa
  load with `identity="legacy"` and emit `{ocid}-award`. A later kit row copies
  that source’s current pair. It does not rewrite award ids to match identity.
- Anambra on `main`: adapter `identity="ocp"` (live beats OCP pub 127) while the mapper still
  emits `{ocid}-award`. The kit stores that as the Anambra row’s own values
  (`identity="ocp"`, `award_id_rule="legacy_suffix"`). It does not “fix” Anambra
  identity or award-id shape in the kit PR.

### 3.6 How to add a state (implementation docs)

The implementation PR adds a short section to the repo `README.md` (and may add
`docs/learnings/` if a probe is needed) that says:

1. Ekiti demo (**#223 chore: demo load Ekiti (± OCP) + graph rebuild so local
   Explore/Map/Graph are non-empty**) is not national coverage.
2. Add a kit config row (URL, hosts, family, field map, identity, award-id rule).
   Copy the source’s current award-id shape. Do not infer it from `identity`.
3. Add a fixture with ≥2 real public rows from that portal. Do not invent cells.
4. Register the adapter from the config. For a new HTML portal leaf, add the portal key
   so startup auto-includes it — only after that loader’s own issue/spec allows the seed.
5. Do not seed trap hosts.

This spec PR does not add that README section (docs-only kit how-to lands with the code).

## 4. Data contracts / schemas

Frozen dataclass (framework does not require a class beyond this existing `AdapterSpec`
style). Names may match code; fields may not be dropped.

```python
HtmlTableFamily = Literal["html_table"]
AwardIdRule = Literal["legacy_suffix", "ocp_award0"]
LoadIdentity = Literal["legacy", "ocp"]
FetchHook = Literal["scrapling", "anambra_awarded", "adamawa_projects", "openapi_list"]

@dataclass(frozen=True, slots=True)
class StateAwardsKitConfig:
    source_key: str                 # "ekiti" | "osun" | "anambra" | later peers
    state_code: str                 # "EK" | "OS" | "AN" | …
    leaf_url: str                   # canonical catalog URL, trailing slash stripped
    allowed_hosts: frozenset[str]   # leaf host; extra hosts only if the fetch hook needs them
    fetch_method: str               # catalog fetch_method, usually "scrapling"
    fetch_hook: FetchHook
    family: str                     # "html_table" for the first kit PR
    adapter_id: str
    method_version: str
    identity: LoadIdentity
    award_id_rule: AwardIdRule
    header_aliases: dict[str, tuple[str, ...]] | None  # None → fixed index map
    fixed_columns: dict[str, int] | None               # Ekiti Procurements indices
    required_fields: tuple[str, ...]
    status_vocab: str               # "portal_vocab_v1" — #236 fold; no per-state enum
    openapi_list_path: str | None   # e.g. "/openapi/Procurements"; unused until #235
    openapi_package_path: str | None  # e.g. "/openapi/PackagesApi/{id}"
    openapi_process_id_field: str | None
```

Required configs for the first implementation:

| source_key | leaf_url | identity | award_id_rule | family |
| --- | --- | --- | --- | --- |
| `ekiti` | `https://ocdsportal.azurewebsites.net/Home/Procurements` | `legacy` | `legacy_suffix` | `html_table` |
| `osun` | `https://egp.osunstate.gov.ng/awarded_contracts.php` | `ocp` | `ocp_award0` | `html_table` |
| `anambra` | `https://eprocure.bpp.an.gov.ng/awarded_contracts.php` | `ocp` | `legacy_suffix` | `html_table` |

`award_id_rule` is a per-source field. It is not computed from `identity`.

Anambra `allowed_hosts` is `eprocure.bpp.an.gov.ng`. The DataTables API and
`award_publication.php` fallback stay on that host.

Ekiti OpenAPI hooks (config only; fetch is #235):

- `openapi_list_path`: `/openapi/Procurements`
- `openapi_package_path`: `/openapi/PackagesApi/{id}`
- `openapi_process_id_field`: `ContractingProcessId`
- Host: `ocdsportal.azurewebsites.net`

Osun `award_publication.php` is **not** an alias of the awarded-contracts leaf (spec 0044).

Output package shape stays the OCDS release package already consumed by
`normalize_ocds_document` / `load_normalized_release`. Provenance edges stay mandatory
(P2). Load summary per source includes `source_key` and release counts.

Public functions `ekiti_html_to_ocds_package` / `osun_html_to_ocds_package` /
`anambra_html_to_ocds_package` may wrap the shared mapper. Tests may keep calling them.

## 5. Acceptance criteria (testable)

Spec PR (this change):

- [ ] This file exists at `specs/0090-state-awards-adapter-kit.md` and follows
      `specs/TEMPLATE.md` sections.
- [ ] Spec records the closed second-state pick: Osun. Ebonyi is the fallback if Osun
      cannot serve. Anambra is recorded as unblocked on current `main`.
- [ ] Spec forbids seeding trap hosts (**#200 spec: Ogun awards JSON API loader** /
      **#201 spec: Ondo contract-award CSV and PDF loader** / **#202 spike: find a live
      Edo award page** / **#204 spec: Delta project-detail HTML loader**) and forbids
      enabling sources. The checkbox covers every trap path listed in §2.
- [ ] No engine, catalog, or loader code in the spec PR.

Implementation PR (later; not this spec PR):

- [ ] Ekiti fixture `engine/tests/fixtures/ekiti_procurements.html` yields ≥2 OCIDs through
      the shared html_table mapper (wrapper allowed). Amounts, status, and null method match
      current `test_html_portal.py` expectations.
- [ ] Osun fixture `engine/tests/fixtures/osun_awarded_contracts.html` yields ≥2 OCIDs
      through the **same** mapper with the Osun config. Award ids are `{ocid}:award:0`.
      Load uses `identity="ocp"`. Supplier-drift does not double-count (existing Osun test).
- [ ] Anambra fixture `engine/tests/fixtures/anambra_awarded_contracts.html` yields the
      same three OCIDs through the **same** shared html_table mapper. Award ids stay
      `{ocid}-award` (the lands row is `ocds-j74acu-109857-AN/MOL/05-NG-award`).
      Unparseable amount stays absent. Adapter `identity` stays `ocp`.
- [ ] Two configs (Ekiti + Osun) exercise field map + `normalize_portal_status`. Unknown
      status stays raw; known fold matches #236.
- [ ] Unparseable or empty amount cells do not write a fabricated naira value.
- [ ] Idempotent re-load on `ocid` for Ekiti and Osun fixtures (existing DB tests still pass).
- [ ] `adapter_for_source` still resolves the current Ekiti, Osun, and Anambra URLs.
- [ ] Existing Kogi / Sokoto / Benue / Adamawa / Lagos / Jigawa fixture tests still pass.
- [ ] Kit config for Ekiti records OpenAPI path templates; unit tests do not call the live
      OpenAPI host.
- [ ] Fetch uses only the config allowlist. A test rejects a config whose `leaf_url`
      host is not in `allowed_hosts`. A test rejects a caller-supplied fetch URL. A test
      rejects a fetch URL, including Anambra DataTables and `award_publication.php`, whose
      host is outside `allowed_hosts`. A test re-checks the host after a redirect and
      rejects an off-allowlist redirect target. Unit tests do not call the live portal.
- [ ] README (or equivalent operator doc) states Ekiti demo ≠ national scope and lists the
      steps to add a state config. No new catalog seed in the kit refactor PR.
- [ ] Product load stays uncapped by default (`max_rows=None`). Caps remain smoke-test only.
- [ ] Unit tests use fixtures only. No live portal fetch. No live Memgraph. No
      `naijaledger_demo`.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Ekiti-shaped kit that Osun cannot use | Second-state proof is Osun fixtures + `identity="ocp"` |
| Silent identity / award-id change | `award_id_rule` is independent of `identity`. Kit copies current per-source values. Anambra keeps `{ocid}-award` with `identity="ocp"`. Kogi / Sokoto / Benue keep `{ocid}:award:0` with `identity="legacy"`. |
| Regressing later families (Kogi width, Sokoto synthetic OCID, Benue JSON) | First PR migrates html_table for Ekiti/Osun/Anambra only; other fixture tests stay green |
| Premature national-coverage claims | Docs: Ekiti demo ≠ national scope; kit adds no new state by itself |
| OpenAPI fetch scope creep into #235 | Config hooks only; live list/package fetch stays #235 |
| Trap-host or Ebonyi seed in the kit PR | Out of scope; **#199 spec: Ebonyi awarded-contracts HTML loader** owns Ebonyi HTML; trap hosts stay unseeded |
| Amount invention on empty cells | Shared `parse_naira_amount`; omit value when parse fails |

## 7. Open questions

None blocking.

- Second-state pick: closed (Osun; Ebonyi only if Osun cannot serve). Anambra does not
  currently block.
- Live OpenAPI fetch: **#235 State OCDS portals: OpenAPI list + PackagesApi/{id} child
  fetch**, not this kit.
- Ebonyi HTML loader: **#199 spec: Ebonyi awarded-contracts HTML loader** / spec 0086,
  after this kit contract. Identity is the same OCP pattern as Osun
  (`identity="ocp"`, `{ocid}:award:0`). Fetch is not the same as Osun: 0086 records
  DataTables JSON. An Ebonyi fallback still waits for spec 0086’s founder-signed
  `docs/licences` record. This kit still does not seed Ebonyi.
- Anambra `{ocid}-award` vs adapter `identity="ocp"`: pre-existing on `main`. Not opened
  here. A later identity-cleanup ticket may reconcile it; the kit must not change it
  silently.
