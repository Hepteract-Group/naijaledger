# Spec 0073 — Election schema + INEC polling-unit seed (E11.1)

- **Epic / Issue**: E11.1 / #55 (part of #11)
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — the 7 Jul 2026 comment on #55 records 2027 prep first, ingest 2023 if INEC publishes it, official INEC bulk seed, and pilot geography Lagos, Anambra, FCT, Kano. Observer-model wording on that same comment belongs to #56.

## 1. Problem

E11 cannot capture EC8A photos, OCR figures, or cross-check IReV without a canonical election store. `docs/architecture/data-model.md` sketches `polling_units`, `polling_unit_results`, and `result_crosschecks`. The sketch leaves `election_id` without a table, and it puts accredited and registered counts on every party-vote row. Later stories (#56, #57, #58, #59) need one named contract.

This story lands the Postgres schema those stories reuse, and seeds polling units for the 2027-prep pilot from an official INEC bulk publication.

Derives from `SYSTEM_DESIGN.md` §4.5 (canonical `polling_unit_result`), §4.7, §4.13, and `ROADMAP.md` E11.1.

## 2. Scope & non-scope

- **In scope**
  - Alembic migration for the five election tables in §4, with FKs, CHECKs, and unique keys.
  - Implementation aligns the election section of `docs/architecture/data-model.md` with this spec. This spec PR adds only this file.
  - Pydantic models and `get_*` / `upsert_*` helpers sufficient for tests and later stories.
  - Seed `polling_units` for Lagos (`LA`), Anambra (`AN`), FCT (`FC`), and Kano (`KN`) from an official INEC bulk file, after archive (P1) and provenance (P2).
  - Insert `elections` rows for 2027 contests INEC has published, and for 2023 contests when INEC still publishes those results. Each insert requires the official publication that names the contest, archive, extraction, and a `provenance_edges` row with `subject_type='election'`. Do not invent a contest INEC has not published.
  - Synthetic CI fixtures until a founder-signed `docs/licences/` record exists. Isolated test database. No row cap on the four pilot geographies.
- **Out of scope**
  - Observer capture app (#56), EC8A OCR (#57), cross-check engine (#58), sampling (#59).
  - Filling `polling_unit_result_sheets`, `polling_unit_results`, or `result_crosschecks` from live results. Those tables exist so later stories write to named columns.
  - Public API, public UI, Memgraph election projection, transparency-log writes.
  - National polling-unit seed beyond the four pilot geographies.
  - Scraping every IReV result-sheet image. 2023 result ingest, when a lawful official bulk exists, is a follow-up that writes the tables named here.
  - Writing `naijaledger_demo` or the live Memgraph graph.
  - Signing a `docs/licences/` record. That is a human act.

## 3. Design

### 3.1 Decisions already recorded (7 Jul 2026)

| Decision | Contract |
| --- | --- |
| Elections | 2027 prep first. Seed the current official polling-unit register for the pilot. Ingest 2023 figures only when INEC publishes them. |
| PU seed | Official INEC bulk, downloaded or fetched at seed time. Seed from INEC publications only. |
| Pilot geography | Lagos, Anambra, FCT, Kano. Full official PU list for those four. Other states wait. |

### 3.2 Why five tables

Turnout figures (`accredited_voters`, `registered_voters`, rejected ballots) belong to one result sheet. Party votes belong to rows on that sheet. Capture metadata (#56) belongs to the sheet. Cross-checks (#58) compare sheets.

```text
elections 1──* polling_unit_result_sheets *──1 polling_units
                         │
                         └──* polling_unit_results   (party votes)

polling_units + elections ──* result_crosschecks
```

Later election specs MUST reuse the table and column names in §4. Parallel names such as `pu_results`, `ec8a_rows`, or `observer_captures` are out of contract. Capture writes `documents` plus `polling_unit_result_sheets`. OCR fills sheet figures and `polling_unit_results`. Cross-checks write `result_crosschecks`. Sampling reads `polling_units.id`, `polling_units.inec_code`, and `polling_units.state_code`.

### 3.3 Shared conventions

Same as spec 0011: `id uuid`, `created_at` / `updated_at` timestamptz UTC, enums as `text` + `CHECK`, no hard delete on evidentiary rows (`retracted_at` + `retraction_reason`). Integer vote counts. Missing official values stay `NULL`. Never invent coordinates, voter counts, party votes, delimitation codes, or polling-unit labels.

A seed row whose official `POLLING UNIT`, `WARD`, `LGA`, `STATE`, or `DELIM` is missing or unparseable is skipped and counted. Never write a placeholder label such as `UNKNOWN`, never copy a neighbour row, and never guess a ward to satisfy `NOT NULL`.

`state_code` uses the two-letter codes already in `engine/src/naijaledger/geo/nigeria_states.json`: Lagos `LA`, Anambra `AN`, FCT `FC`, Kano `KN`. INEC’s own two-digit state number lives in `inec_state_code` and is parsed from the official DELIM, never guessed.

### 3.4 INEC polling-unit code

INEC publishes a delimitation code as State / LGA / Ward / PU. Official 2026 lists print it as `NN-NN-NN-NNN` (example from the November 2026 INEC mock-accreditation list: Lagos Agege `24-01-01-001`). The public INEC polling-unit page also shows the slash form `NN/NN/NN/NNN`.

Canonical store form: hyphenated `NN-NN-NN-NNN`. On ingest, accept hyphen or slash, then persist the hyphen form in `inec_code`. Keep the raw published string in `meta.delim_raw` when it differed. Reject a row whose code does not parse. Do not pad or rewrite digits. Seed of slash input `24/01/01/001` stores `inec_code='24-01-01-001'`. Unparseable DELIM writes no `polling_units` row.

`inec_code` is the natural key for upsert.

### 3.5 Seed path (2027 prep)

```text
require sources.status=approved
require a signed docs/licences/ record for that INEC publication
  → discover official INEC bulk URL at seed time
  → fetch + WORM archive + fetch_records + documents   (P1)
  → parse into extractions (deterministic, derivation=extracted)
  → parse STATE, LGA, WARD, POLLING UNIT, DELIM
  → skip and count rows missing any of those five fields, or with unparseable DELIM
  → keep rows whose mapped state_code IN ('LA','AN','FC','KN')
  → upsert polling_units on inec_code
  → provenance_edges subject_type='polling_unit'
    (page when the archive is a PDF or other paged file;
     region when the extractor has a bbox)
```

If `sources.status` is not `approved`, live seed refuses: it does not call the live downloader and it does not write `polling_units`. If no signed `docs/licences/` record exists for that INEC publication, live seed refuses the same way. Signing that record is a human act. Agents must not sign.

Prefer a current official INEC polling-unit directory or register. A file INEC labels as a mock-exercise or other subset is archived if fetched. The seed writes zero `polling_units` rows from that subset and waits for a full official register. The November 2026 mock list is a format example only: Lagos Agege `24-01-01-001` is printed there as `ST. JOSEPH COMM. HIGH SCHOOL ILORO` in `ILORO / ONIPETESI`, while older public Agege lists print the same DELIM as `ST. JOSEPH SECONDARY SCHOOL, MANGORO` in `ISALE/IDIMANGORO`. Seeding from the mock subset would write the wrong register for a real code.

If no current official bulk covers a pilot geography, that geography stays empty and the job fails closed for it. A complete official fixture for `LA`, `AN`, `FC`, and `KN` upserts every parsed row. There is no product `MAX_ROWS` cap.

The January 2015 PU Directory PDFs are historical. Use them only when no newer official INEC bulk exists, and record `documents.meta.directory_revision`.

Until a founder-signed `docs/licences/` record exists, CI fixtures are synthetic rows that follow the official column shape (`STATE`, `LGA`, `WARD`, `POLLING UNIT`, `DELIM`) and must not copy INEC publication bytes. After a signed record, a real excerpt may be used only with the source and licence named on the fixture. CI never performs a live INEC fetch.

Map INEC `STATE` text to `state_code` with an explicit table: `LAGOS`→`LA`, `ANAMBRA`→`AN`, `FCT` / `FEDERAL CAPITAL TERRITORY`→`FC`, `KANO`→`KN`. Unknown state text is skipped and counted, never guessed.

`registered_voters`, `latitude`, and `longitude` stay `NULL` unless the official file prints them.

Re-running the seed is idempotent on `inec_code`. A changed name or ward on the same code updates the row and writes a new provenance edge. A code missing from a newer official file is left in place with `meta.absent_from_latest_seed=true`; retraction of a vanished PU is a later human decision.

Each `elections` upsert requires an archived official INEC publication that names that contest (year, office, and jurisdiction). Write `fetch_records`, `documents`, and `extractions` first, then a `provenance_edges` row with `subject_type='election'`, `document_id`, and `extraction_id`. Codes such as `2027-pres-federal` and `2023-pres-federal` are format examples. Do not insert those rows from the examples alone. If INEC has not published the contest identity, do not invent the row.

### 3.6 2023 results

If INEC still publishes 2023 PU results (IReV or an official bulk), a later loader writes `elections` + `polling_unit_result_sheets` with `source='irev'` or `source='collation'` and `capture_path='official_inec'`. This story creates the schema those rows need, and may insert the `elections` identity rows only when an official INEC publication names the contest, with the same archive, extraction, and `subject_type='election'` provenance as §3.5. IReV sheet-by-sheet scrape stays with that later loader.

### 3.7 Later writers (reuse only)

| Story | Writes | Reads |
| --- | --- | --- |
| #56 capture | `documents`; `polling_unit_result_sheets` with `source='ec8a_photo'`, hashed `observer_ref`, `capture_path` `accredited_org` or `open_crowd`, `on_device_sha256`, `gps_lat`, `gps_lng`, `captured_at` | `polling_units.inec_code` |
| #57 OCR | sheet turnout columns; `polling_unit_results`; `provenance_edges` | sheet `document_id` |
| #58 cross-checks | `result_crosschecks` | sheets + party votes |
| #59 sampling | its own sample tables, keyed by `polling_units.id` | `polling_units` |

Multiple `ec8a_photo` sheets per `(polling_unit_id, election_id)` are allowed so #59 can require three independent captures. Official `irev` and `collation` sheets keep one live row per `(polling_unit_id, election_id, source)`.

`upsert_party_result` copies `polling_unit_id` and `election_id` from the parent sheet. A row whose ids differ from that sheet is rejected.

PII: store a hash in `observer_ref`. Do not store observer names, phone numbers, voter names, VINs, or PVC images in these tables. Spec 0009 already prefers local OCR for election scans.

Public claims from these tables still need `review_decisions.approve_publish` (P3). #59 records that election discrepancies always get human review.

## 4. Data contracts / schemas

Later election specs MUST reuse these exact names.

### 4.1 `elections`

```
elections(
  id uuid pk,
  election_code text not null,          -- e.g. 2027-pres-federal, 2023-pres-federal
  year int not null,
  office text not null CHECK (office IN (
    'presidential','gubernatorial','senatorial','house_of_reps',
    'state_assembly','fct_area_council','other')),
  jurisdiction text not null CHECK (jurisdiction IN ('federal','state')),
  state_code text null,                 -- LA|AN|FC|KN|… ; null when federal
  election_date date null,
  status text not null CHECK (status IN ('scheduled','held','cancelled')),
  inec_election_ref text null,          -- INEC / IReV id when published
  meta jsonb null,
  created_at, updated_at
)
UNIQUE (election_code)
```

`election_code` examples above show the store form. An upsert still needs an official INEC publication that names the contest. Provenance is the `subject_type='election'` edge in §3.5, not an extra column on this table.

### 4.2 `polling_units`

```
polling_units(
  id uuid pk,
  inec_code text not null,              -- canonical NN-NN-NN-NNN
  name text not null,                  -- INEC POLLING UNIT label, as published
  ward text not null,
  ward_code text not null,              -- two digits from DELIM
  lga text not null,
  lga_code text not null,
  state text not null,                 -- INEC STATE label
  state_code text not null,            -- LA|AN|FC|KN|…
  inec_state_code text not null,       -- two digits from DELIM
  latitude numeric null,
  longitude numeric null,
  registered_voters int null CHECK (registered_voters IS NULL OR registered_voters >= 0),
  seed_document_id uuid not null REFERENCES documents(id) ON DELETE RESTRICT,
  retracted_at timestamptz null,
  retraction_reason text null,
  meta jsonb null,
  created_at, updated_at
)
UNIQUE (inec_code)
INDEX (state_code), (state_code, lga_code), (state_code, lga_code, ward_code)
```

### 4.3 `polling_unit_result_sheets`

One captured or published result sheet (EC8A photo, IReV upload, or collation extract).

```
polling_unit_result_sheets(
  id uuid pk,
  polling_unit_id uuid not null REFERENCES polling_units(id) ON DELETE RESTRICT,
  election_id uuid not null REFERENCES elections(id) ON DELETE RESTRICT,
  source text not null CHECK (source IN ('ec8a_photo','irev','collation')),
  document_id uuid not null REFERENCES documents(id) ON DELETE RESTRICT,
  captured_at timestamptz null,
  observer_ref text null,               -- hashed; null for official_inec
  capture_path text null CHECK (capture_path IS NULL OR capture_path IN (
    'accredited_org','open_crowd','official_inec')),
  accredited_voters int null CHECK (accredited_voters IS NULL OR accredited_voters >= 0),
  registered_voters int null CHECK (registered_voters IS NULL OR registered_voters >= 0),
  valid_votes int null CHECK (valid_votes IS NULL OR valid_votes >= 0),
  rejected_votes int null CHECK (rejected_votes IS NULL OR rejected_votes >= 0),
  total_votes_cast int null CHECK (total_votes_cast IS NULL OR total_votes_cast >= 0),
  on_device_sha256 text null,
  gps_lat numeric null,
  gps_lng numeric null,
  status text not null CHECK (status IN (
    'captured','extracted','quarantined','superseded')) DEFAULT 'captured',
  retracted_at timestamptz null,
  retraction_reason text null,
  meta jsonb null,
  created_at, updated_at
)
UNIQUE (document_id)
CREATE UNIQUE INDEX uq_live_official_sheet
  ON polling_unit_result_sheets (polling_unit_id, election_id, source)
  WHERE source IN ('irev','collation') AND retracted_at IS NULL;
INDEX (polling_unit_id, election_id), (election_id, source)
```

### 4.4 `polling_unit_results`

Party-vote rows on a sheet. Turnout figures live on `polling_unit_result_sheets`.

`polling_unit_id` and `election_id` MUST equal the parent sheet’s `polling_unit_id` and `election_id`. `upsert_party_result` copies those ids from the sheet and rejects a row whose ids differ.

```
polling_unit_results(
  id uuid pk,
  sheet_id uuid not null REFERENCES polling_unit_result_sheets(id) ON DELETE RESTRICT,
  polling_unit_id uuid not null REFERENCES polling_units(id) ON DELETE RESTRICT,
  election_id uuid not null REFERENCES elections(id) ON DELETE RESTRICT,
  party_code text not null,            -- as printed, stored upper-case
  party_name text null,
  votes int not null CHECK (votes >= 0),
  meta jsonb null,
  created_at, updated_at
)
UNIQUE (sheet_id, party_code)
INDEX (polling_unit_id, election_id), (election_id, party_code)
```

### 4.5 `result_crosschecks`

Created empty in this story. #58 writes rows.

```
result_crosschecks(
  id uuid pk,
  polling_unit_id uuid not null REFERENCES polling_units(id) ON DELETE RESTRICT,
  election_id uuid not null REFERENCES elections(id) ON DELETE RESTRICT,
  check_kind text not null CHECK (check_kind IN (
    'votes_le_accredited','accredited_le_registered',
    'ec8a_vs_irev','ec8a_vs_collation','irev_vs_collation')),
  party_code text null,                -- null for turnout checks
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
INDEX (election_id, status), (status)
```

### 4.6 Provenance `subject_type` values

`polling_unit`, `election`, `polling_unit_result_sheet`, `polling_unit_result`, `result_crosscheck`.

When the archived seed document is a PDF or other paged file, the `polling_unit` edge stores `page`. When the extractor has a bbox, that edge also stores `region`.

### 4.7 Helpers (functional, connection passed in)

- `upsert_election(...)`, `get_election_by_code(election_code)`
- `upsert_polling_unit(...)`, `get_polling_unit_by_inec_code(inec_code)`
- `canonicalize_inec_code(raw) -> str | None`
- `map_inec_state_to_state_code(inec_state_label) -> str | None`  # pilot map only in v1
- `insert_result_sheet(...)`, `upsert_party_result(...)`  # used by later stories; schema tests may insert fixtures. `upsert_party_result` copies `polling_unit_id` and `election_id` from the sheet and rejects a mismatch.

### 4.8 Reuse list (normative)

Tables: `elections`, `polling_units`, `polling_unit_result_sheets`, `polling_unit_results`, `result_crosschecks`.

Fields later specs MUST reuse:

- `elections`: `id`, `election_code`, `year`, `office`, `jurisdiction`, `state_code`, `election_date`, `status`, `inec_election_ref`
- `polling_units`: `id`, `inec_code`, `name`, `ward`, `ward_code`, `lga`, `lga_code`, `state`, `state_code`, `inec_state_code`, `latitude`, `longitude`, `registered_voters`, `seed_document_id`
- `polling_unit_result_sheets`: `id`, `polling_unit_id`, `election_id`, `source`, `document_id`, `captured_at`, `observer_ref`, `capture_path`, `accredited_voters`, `registered_voters`, `valid_votes`, `rejected_votes`, `total_votes_cast`, `on_device_sha256`, `gps_lat`, `gps_lng`, `status`
- `polling_unit_results`: `id`, `sheet_id`, `polling_unit_id`, `election_id`, `party_code`, `party_name`, `votes`
- `result_crosschecks`: `id`, `polling_unit_id`, `election_id`, `check_kind`, `party_code`, `ec8a_value`, `irev_value`, `collation_value`, `overvote`, `discrepancy`, `status`

`source` values: `ec8a_photo`, `irev`, `collation`.  
`capture_path` values: `accredited_org`, `open_crowd`, `official_inec`.  
Pilot `state_code` values: `LA`, `AN`, `FC`, `KN`.

## 5. Acceptance criteria (testable)

- [ ] Migration creates `elections`, `polling_units`, `polling_unit_result_sheets`, `polling_unit_results`, and `result_crosschecks` with the columns, FKs, and CHECKs in §4.
- [ ] Down migration drops those five tables and leaves finance tables intact.
- [ ] Duplicate `elections.election_code` fails unique.
- [ ] Duplicate `polling_units.inec_code` fails unique.
- [ ] `canonicalize_inec_code('24/01/01/001')` and `canonicalize_inec_code('24-01-01-001')` both return `24-01-01-001`. Unparseable input returns `None`.
- [ ] Seed of slash input `24/01/01/001` stores `inec_code='24-01-01-001'`. Unparseable DELIM writes no `polling_units` row.
- [ ] A seed row whose official `POLLING UNIT`, `WARD`, `LGA`, `STATE`, or `DELIM` is missing or unparseable is skipped and counted. The seed writes no placeholder label such as `UNKNOWN`.
- [ ] Inserting a sheet with unknown `polling_unit_id` fails FK.
- [ ] Duplicate `(sheet_id, party_code)` on `polling_unit_results` fails unique.
- [ ] `upsert_party_result` copies `polling_unit_id` and `election_id` from the parent sheet. A row whose `polling_unit_id` or `election_id` differs from that sheet is rejected.
- [ ] Two live `irev` sheets for the same `(polling_unit_id, election_id)` fail the partial unique index. Two live `collation` sheets for the same pair also fail that index. Two `ec8a_photo` sheets for that pair succeed when `document_id` differs.
- [ ] `votes < 0` fails CHECK. `observer_ref` stores a hash in tests; fixtures contain no observer name, phone, VIN, or voter name.
- [ ] Live seed refuses when `sources.status` is not `approved`. Live seed refuses when no signed `docs/licences/` record exists for that INEC publication. Neither path writes `polling_units` or calls the live downloader. Agents must not sign the licence record.
- [ ] Until a founder-signed `docs/licences/` record exists, CI fixtures are synthetic rows with columns `STATE`, `LGA`, `WARD`, `POLLING UNIT`, and `DELIM`, and they contain no copied INEC publication bytes. After a signed record, a real excerpt is allowed only when the fixture names the source and the licence.
- [ ] A fixture labelled as a mock-exercise or other subset writes zero `polling_units` rows.
- [ ] A missing official bulk for one of `LA`, `AN`, `FC`, or `KN` leaves that geography empty and fails closed for it.
- [ ] A complete official fixture for `LA`, `AN`, `FC`, and `KN` upserts every parsed row. The seed applies no product `MAX_ROWS` cap.
- [ ] Fixture seed upserts only `state_code IN ('LA','AN','FC','KN')`. A fixture row for another state is skipped. Re-running the seed does not duplicate `inec_code`.
- [ ] Seed writes `fetch_records` + `documents` + `extractions` before any `polling_units` upsert, and a `provenance_edges` row with `subject_type='polling_unit'`, `document_id`, and `extraction_id`. When the archived document is a PDF or other paged file, that edge also stores `page`. When the extractor has a bbox, that edge also stores `region`.
- [ ] Each `elections` upsert requires an official INEC publication that names the contest, plus archive, extraction, and a `provenance_edges` row with `subject_type='election'`, `document_id`, and `extraction_id`. If INEC has not published the contest identity, the seed writes no `elections` row.
- [ ] Missing official `registered_voters` / coordinates stay NULL.
- [ ] Tests write an isolated database only. `naijaledger_demo` and Memgraph stay untouched.
- [ ] `data-model.md` election section names the five tables and points at this spec.

## 6. Risks & mitigations

- **INEC file shape drifts** (merged columns, mock subset, missing FCT block). Parser maps headers; a labelled subset writes zero `polling_units` and waits for a full official register; fail closed per geography.
- **Stale 2015 directories**. Prefer a current official bulk; record the revision when an older directory is the only official file.
- **All Rights Reserved**. Live seed waits for source approval and a signed licence record. Until that record exists, CI uses synthetic fixtures with the official column shape. Agents do not sign.
- **Hashed `observer_ref` collisions / PII in EXIF**. Hash at the capture edge (#56). This schema stores the hash and GPS numbers only.
- **Delimitation reuse after PU splits**. `inec_code` stays unique; a retired unit is retracted only after a human decision.
- **`registered_voters` on both PU and sheet**. PU value is the register seed; sheet value is what that form printed. #58 may compare them.
- **Denormalised party-vote ids**. `upsert_party_result` copies `polling_unit_id` and `election_id` from the sheet and rejects a mismatch.

## 7. Open questions

None blocking. Follow-ups: #56 capture, #57 OCR, #58 cross-checks, #59 sampling. Live INEC URL is discovered at seed time. Signed licence text is a human act before enabling the source. Agents must not sign. National seed after the four-geography pilot is a later ticket.
