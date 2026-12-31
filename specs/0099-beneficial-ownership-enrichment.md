# Spec 0099 — Beneficial-ownership enrichment (schema-only v1)

- **Epic / Issue**: E6.3 / [#38 E6.3 Beneficial-ownership enrichment (CAC PSC / NEITI BO / OpenOwnership)](https://github.com/Hepteract-Group/naijaledger/issues/38). Part of #6.
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no for this v1 contract. Founder decision, 31 December 2026: v1 is schema-only. Later ingest and public display stay blocked (see §7).

This spec PR writes the contract only. It does not implement loaders, fetch ownership records, change `catalog.py`, seed or enable a source, sign a licence, write live Memgraph, or touch `naijaledger_demo`. It does not contact CAC, NEITI, OpenOwnership, or OpenCorporates.

## 1. Problem

Party matching already links companies by name and identifiers (`specs/0014-party-matching.md`). The graph already projects agencies, companies, tenders, awards, and contracts (`specs/0016-graph-projection.md`). Both specs leave beneficial ownership out and point at #38.

`docs/architecture/SYSTEM_DESIGN.md` §4.6 and `docs/architecture/ROADMAP.md` E6.3 describe a later step: link contractors to the people who own or control them, using the CAC Persons with Significant Control register, the NEITI beneficial-ownership register, OpenOwnership, and OpenCorporates.

That ingest is not available as a lawful automated load today:

- No reliable ownership source has been found for NaijaLedger v1.
- CAC PSC public viewing is not a reuse licence. `bor.cac.gov.ng` says all rights reserved. There is no signed `docs/licences/` record. `CONTRIBUTING.md` forbids building ingestion before that record exists. CAC BOR stays a `search_ui` source and stays `proposed` (`specs/0039-federal-discovery-rescope.md`).
- NEITI’s beneficial-ownership portal was not a usable public read on 31 December 2026. Coverage, even when the portal worked, was extractive companies only. Reuse terms conflict.
- OpenOwnership is a standard. The Open Ownership Register is closed. Nigeria is not on the datasets it still republishes.
- OpenCorporates is a company database. Nigeria coverage is uncounted. Its ODbL share-alike licence does not match NaijaLedger’s CC BY 4.0 data licence. Scraping is forbidden.

The store already has a place for ownership links. `party_relationships` can record `owns`, `director_of`, `significant_control`, `same_address`, and `associated` (`specs/0011-canonical-finance-schema.md`). Spec 0012 left writing those rows from beneficial ownership out of the OCDS normalizer. No loader writes ownership rows today. Public party pages still hide identifiers and addresses (`specs/0023-public-read-api.md`). [#232 needs-human: which party enrichment fields may appear on public drill-down?](https://github.com/Hepteract-Group/naijaledger/issues/232) has no chosen option.

The 7 July 2026 comment on #38 recorded CAC PSC defer, NEITI BO public scrape, and OpenOwnership / OpenCorporates API key and bulk download. The 10 July 2026 comment reopened access and asked whether v1 should be one live source or schema-only stubs. Those two notes cannot both be the current instruction.

**Founder decision, 31 December 2026:** v1 is schema-only. No reliable ownership source has been found. Do not ingest CAC PSC, NEITI BO, OpenOwnership, or OpenCorporates in v1. Public display of enrichment fields stays blocked on #232.

This decision supersedes the 7 July scrape and bulk-download lines for v1. It keeps the 7 July CAC defer line. It answers the 10 July v1-scope question: schema-only until a later founder decision clears a source.

Derives from `SYSTEM_DESIGN.md` §4.6 and §4.8, `data-model.md` (`party_relationships`, graph ownership edges after E6.3), ROADMAP E6.3, P2 (provenance), P3 (human gate), and `.cursor/rules/security-and-privacy.mdc`.

## 2. Scope & non-scope

- **In scope** (the later implementation PR that satisfies this spec)
  - Record the 31 December 2026 founder decision in this spec and keep it as the v1 contract.
  - Treat the existing `party_relationships` table as the v1 schema. Do not add a second ownership table.
  - Document the reserved `party_relationships.meta` keys a later ingest would use. Do not write those keys in v1.
  - Keep CAC BOR in the seed catalog as `search_ui` and `proposed`. Do not approve or enable it.
  - Keep NEITI documents library as the existing catalog source. That source is audit PDFs, not beneficial ownership.
  - Add tests that fail if a later change fetches, archives, or parses CAC PSC, NEITI BO, OpenOwnership, or OpenCorporates ownership records, including from a local path.
  - Add tests that fail if v1 writes any `party_relationships` row with `owns`, `director_of`, or `significant_control`, writes any reserved ownership `meta` key, or creates `party_type=person` from ownership filings. Keep `same_address` and `associated` available for non-ownership uses. Do not key the ban only on `meta.source`.
  - Keep public party DTOs free of identifiers, addresses, and ownership fields until #232 is decided.
  - Keep graph projection free of ownership edges (`OWNED_BY` and similar) in v1.
  - Add the schema-only note to `docs/architecture/data-model.md`.
- **Out of scope**
  - This spec PR: no loader code, no fixture of a real PSC or BO record, no `catalog.py` change, no source enable, no licence file, no live Memgraph write, no `naijaledger_demo`, no public DTO change.
  - Ingest of CAC PSC, NEITI BO, OpenOwnership, or OpenCorporates in v1.
  - Fetch of `https://bor.cac.gov.ng/`, `https://bo.neiti.gov.ng/`, OpenOwnership data files, or OpenCorporates APIs or bulk files for ownership enrichment.
  - One-company-at-a-time CAC lookup, partner API, FOI, or bulk export.
  - Signing a `docs/licences/` record. Only the founder signs those files.
  - Contacting CAC, NEITI, OpenOwnership, or OpenCorporates.
  - Writing `party_relationships` rows from beneficial ownership.
  - Creating `party_type=person` rows from PSC or BO filings.
  - Projecting ownership edges into Memgraph.
  - Showing owner names, nationality, occupation, service address, or control details on the public site or public API.
  - Changing #232. Public display stays blocked until that issue records a decision.
  - Using portal Class / Employee / Asset Range as beneficial ownership (`specs/0032-ekiti-html-portal-load.md`).
  - Treating OpenOwnership BODS as a Nigeria ownership feed. BODS may be a later mapping shape if CAC ever supplies it under a signed licence.
  - Report disclaimers. v1 generates no ownership reports, so disclaimer text is a later-ingest question.

## 3. Design

```text
v1 (this spec)
  existing parties + party_relationships schema
  no fetch of ownership sources
  no ownership rows written
  graph stays as spec 0016
  public party JSON stays as the live DTO
  #232 still blocks public enrichment display

later ingest (not v1; blocked)
  founder access + reuse decision
  signed docs/licences record
  archive bytes + fetch_record BEFORE parse
  write parties / party_relationships with provenance
  human review_decisions before any public claim
  public display only after #232
```

### 3.1 v1 source posture

| Source | v1 | Reason |
| --- | --- | --- |
| CAC PSC (`bor.cac.gov.ng`) | do not ingest | No reuse licence found. No signed licence record. Seed stays `search_ui` / `proposed`. |
| NEITI BO (`bo.neiti.gov.ng`) | do not ingest | Portal was not a usable public read on 31 December 2026. Extractives only. Reuse terms conflict. |
| OpenOwnership | do not ingest | No Nigeria beneficial-ownership dataset. Keep as a standard only if a later ingest needs BODS. |
| OpenCorporates | do not ingest | Not a beneficial-ownership register. Nigeria coverage uncounted. ODbL share-alike does not match CC BY 4.0. |

No v1 job, CLI, seed, or scheduler path may call those hosts for ownership enrichment. v1 also must not archive or parse CAC PSC, NEITI BO, OpenOwnership, or OpenCorporates ownership records, including from a local path. The seed catalog may keep the existing CAC BOR URL `https://bor.cac.gov.ng/` as a `search_ui` entry that stays `proposed`. That listing is not a fetch. A health probe of an unrelated approved source is out of this spec. Do not add a CAC BOR or NEITI BO health job in v1. Do not schedule `bor.cac.gov.ng` or `bo.neiti.gov.ng`.

### 3.2 Existing schema (keep)

v1 does not migrate `party_relationships`. The table from spec 0011 stays:

```
party_relationships(
  id uuid pk,
  from_party_id uuid not null REFERENCES parties(id) ON DELETE RESTRICT,
  to_party_id uuid not null REFERENCES parties(id) ON DELETE RESTRICT,
  relationship text not null CHECK (relationship IN (
    'owns','director_of','significant_control','same_address','associated'
  )),
  weight numeric(4,3) null CHECK (weight IS NULL OR (weight >= 0 AND weight <= 1)),
  meta jsonb null,
  created_at, updated_at,
  CHECK (from_party_id <> to_party_id),
  UNIQUE (from_party_id, to_party_id, relationship)
)
```

Direction, reserved for a later ingest and unused in v1:

| `relationship` | `from_party_id` | `to_party_id` |
| --- | --- | --- |
| `owns` | owner (person or company) | owned company |
| `director_of` | person | company |
| `significant_control` | PSC / beneficial owner | reporting company |
| `same_address` | either party | the other party |
| `associated` | either party | the other party |

`same_address` and `associated` stay available for non-ownership uses. v1 must not write `owns`, `director_of`, or `significant_control`. The shared-address anomaly rule reads company `parties.address`, not `party_relationships` (`specs/0018-red-flag-rules.md`). v1 does not change that rule.

### 3.3 Reserved `meta` keys (do not write in v1)

A later ingest, if a founder decision and a signed licence exist, may store only these keys on `party_relationships.meta`:

| Key | Meaning |
| --- | --- |
| `source` | `cac_psc` or `neiti_bo`. Never `openownership` or `opencorporates` unless a later spec adds that source. |
| `source_uid` | Publisher unique identifier for the PSC or BO record, when the source prints one. |
| `nature_of_control` | Publisher text for the nature of ownership or control. |
| `interest_started_on` | ISO date, when printed. |
| `declared_on` | ISO date, when printed. |
| `occupation` | Public occupation string, when printed. |
| `nationality` | Public nationality string, when printed. |
| `service_address` | Public service address, when printed. Not a residential address. |
| `company_rc` | Reporting-company RC number, when printed. |
| `percent` | Ownership or voting percentage, when printed. Number from 0 to 100. |
| `fetch_record_id` | UUID of the fetch that archived the source bytes. |
| `document_id` | UUID of the archived document. |

Do not store date of birth, residential address, phone, email, identity numbers, or PEP status. Those fields are not on the CAC PSC public list in regulation 10. Project rule: collect the minimum.

A filed PSC or BO name is a company declaration, not proof that the person controls the company. A later public claim still needs `review_decisions.approve_publish`.

### 3.4 Provenance, review, and publication

v1 writes no ownership datum, so it writes no ownership `provenance_edges`.

A later ingest must:

1. Archive raw bytes and write a `fetch_records` row before parse (P1).
2. Attach provenance for every stored party and relationship (P2). Spec 0013 named subject types `party`, `tender`, `award`, and `contract`. Later loaders also use `payment` and `budget_line`. A later ingest spec must add `party_relationship` (or an equivalent subject) before any ownership row is stored.
3. Enqueue `review_decisions` before any ownership fact is shown as public truth (P3).
4. Keep public party DTOs unchanged until #232 records which enrichment fields may appear.

`GET /v1/parties` and `GET /v1/parties/{id}` stay as the live `PublicParty` shape: `id`, `party_type`, `canonical_name`, `aliases`, `roles`, `merged_into_id`, `portal_class`, `portal_asset_range`, `portal_employee_count`, timestamps. Spec 0032 puts those portal fields on `PublicParty` and forbids treating them as CAC beneficial ownership.

Journey embeds stay as the live `PublicPartySummary` shape: `id`, `canonical_name`, `party_type`, and `roles`. v1 does not add portal fields to journey embeds.

Both shapes still omit `identifiers`, `address`, raw `meta`, and ownership arrays.

### 3.5 Graph

Spec 0016 and `data-model.md` say ownership edges (`OWNED_BY` and similar) land after E6.3. v1 does not add those edges. `plan_finance_projection` stays on ISSUED, RESULTED_IN, AWARDED_TO, FROM_AWARD, CONTRACTED, and SUPPLIED.

### 3.6 Later implementation of this spec

The later implementation PR is guardrails and docs, not ingest. It must:

- Add tests listed in §5.
- Add a short schema-only note to `docs/architecture/data-model.md`.
- Leave `catalog.py` CAC BOR as `search_ui`.

It must not fetch, archive, or parse ownership records, write ownership rows, project ownership edges, or change public party DTOs.

## 4. Data contracts / schemas

No new table. No new public API field.

Existing writers that may read `party_relationships` (anomaly context) stay as they are. They must not gain an ownership ingest path in v1.

Reserved later-ingest types, not implemented in v1:

```python
OwnershipSource = Literal["cac_psc", "neiti_bo"]

class OwnershipRelationshipMeta(BaseModel):
    source: OwnershipSource
    source_uid: str | None = None
    nature_of_control: str | None = None
    interest_started_on: date | None = None
    declared_on: date | None = None
    occupation: str | None = None
    nationality: str | None = None
    service_address: str | None = None
    company_rc: str | None = None
    percent: Decimal | None = None
    fetch_record_id: UUID
    document_id: UUID
```

v1 tests may import this shape only if the later implementation PR adds the model as an unused contract. Prefer tests that grep loaders and fetch allowlists over adding dead production code. If the later PR adds the model, no production caller may construct it from a live fetch.

Catalog contract that later tests must keep:

```python
# CAC Beneficial Ownership Register
url = "https://bor.cac.gov.ng/"
ingest_role = "search_ui"
# seed apply leaves status proposed; search_ui is not in SEED_AUTO_APPROVE_ROLES
```

Public party contracts that later tests must keep:

```text
GET /v1/parties and GET /v1/parties/{id}  (live PublicParty; spec 0023 plus spec 0032 portal fields)
  include: id, party_type, canonical_name, aliases, roles, merged_into_id,
           portal_class, portal_asset_range, portal_employee_count, timestamps
  exclude: identifiers, address, raw meta, owners, directors, psc, beneficial_owners

party journey embeds  (live PublicPartySummary)
  include: id, canonical_name, party_type, roles
  exclude: identifiers, address, raw meta, owners, directors, psc, beneficial_owners
           portal_class, portal_asset_range, portal_employee_count
```

Do not add portal fields to journey embeds in v1.

## 5. Acceptance criteria (testable)

Spec PR (this change):

- [ ] This file records the 31 December 2026 founder decision: v1 is schema-only; do not ingest CAC PSC, NEITI BO, OpenOwnership, or OpenCorporates; public display stays blocked on #232.
- [ ] This file names the existing `party_relationships` table as the v1 schema and lists reserved `meta` keys that v1 must not write.
- [ ] This PR changes no engine, web, catalog, licence, or migration file.

Later implementation PR:

- [ ] `party_relationships` still exists with the spec 0011 CHECK set and unique edge. No new ownership table.
- [ ] A test fails if a fetcher, loader, job, or scheduler path requests `bor.cac.gov.ng`, `bo.neiti.gov.ng`, `bods-data.openownership.org`, `openownership.org`, `opencorporates.com`, or `api.opencorporates.com`. The seed catalog may still list `https://bor.cac.gov.ng/` as the proposed CAC BOR URL. That listing alone does not fail the test. `https://neiti.gov.ng/documents/all` is the existing NEITI documents library, not the BO portal, and is out of this check.
- [ ] A test fails if v1 archives or parses CAC PSC, NEITI BO, OpenOwnership, or OpenCorporates ownership records, including from a local path, fixture, or unlisted host.
- [ ] A test fails if v1 writes any `party_relationships` row with `owns`, `director_of`, or `significant_control`, writes any reserved ownership `meta` key from §3.3, or creates `party_type=person` from ownership filings. The ban is not keyed only on `meta.source`. `same_address` and `associated` stay available for non-ownership uses.
- [ ] Seed apply leaves `CAC Beneficial Ownership Register` `proposed` with `ingest_role=search_ui`. Re-seed demotes it if a previous run approved it.
- [ ] `GET /v1/parties` and `GET /v1/parties/{id}` stay as the live `PublicParty` shape, including `portal_class`, `portal_asset_range`, and `portal_employee_count`, and still omit `identifiers`, `address`, raw `meta`, and any ownership array.
- [ ] Party journey embeds stay as the live `PublicPartySummary` shape: `id`, `canonical_name`, `party_type`, and `roles`. They still omit `identifiers`, `address`, raw `meta`, and any ownership array. The later test does not require `portal_class`, `portal_asset_range`, or `portal_employee_count` on journey embeds. v1 does not add those portal fields to journey embeds.
- [ ] `plan_finance_projection` emits no `OWNED_BY`, `DIRECTOR_OF`, or `SIGNIFICANT_CONTROL` relationship.
- [ ] Tests use no live network and store no real PSC or BO personal data.
- [ ] `docs/architecture/data-model.md` states that v1 writes no beneficial-ownership rows and that ownership graph edges stay after a later cleared ingest.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| An agent treats “schema-only” as permission to scrape a public PSC page | Spec forbids fetch of the four sources. Later tests fail on those hosts, and on archive or parse of those records from a local path. |
| A later change writes ownership edges with empty meta or another `meta.source` | Later tests fail on `owns`, `director_of`, `significant_control`, reserved ownership `meta` keys, and person rows from ownership filings. |
| CAC BOR is approved because it is already in the seed catalog | `search_ui` stays `proposed`. Later seed test. |
| Portal Class / Employee copied into ownership fields | Out of scope. Spec 0032 already forbids treating those fields as CAC beneficial ownership. |
| Personal data from a future lookup lands in fixtures | Later tests must not store real PSC or BO records. |
| Public site shows owner names before #232 | Public DTO test. #232 remains the display gate. |
| 7 July scrape / bulk lines are treated as still current | This spec records that the 31 December 2026 decision supersedes them for v1. |
| ODbL OpenCorporates rows mix into CC BY data | v1 does not ingest OpenCorporates. |

## 7. Open questions

None blocking this schema-only spec.

Still open, and not decided here:

| Question | Status | Blocks |
| --- | --- | --- |
| Which party enrichment fields may appear on public drill-down? | Open on #232 | Any public display of ownership or identifier fields |
| May NaijaLedger later store and republish CAC PSC rows, and under what attribution? | Open. Needs a founder reuse decision and a signed `docs/licences/` record. | Any CAC PSC ingest |
| If NEITI BO returns, is reuse allowed, and is extractives-only coverage worth a cross-check? | Open | Any NEITI BO ingest |
| Should a later spec use BODS as a mapping shape if CAC supplies BODS JSON? | Open | Later mapping only |
| Do generated-report disclaimers from the 7 July comment still apply once ownership reports exist? | Open | Later reports, not v1 |

A later ingest spec must not start until those access, licence, and #232 questions that it depends on are answered. This v1 contract does not answer them.
