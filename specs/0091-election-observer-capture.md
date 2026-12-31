# Spec 0091 — Offline-first observer capture app (E11.2)

- **Epic / Issue**: E11.2 / #56 (part of #11)
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — the 7 Jul 2026 comment on #55 records the observer model (accredited organisation plus open crowd; minimum viable product (MVP) supports both paths). Crowdsource capture rules reused here were locked on 11 Dec 2026: own photo upload, K=3 devices, soft sightings wording, anonymous plus device hash, photos only, no school-consent gate. Hash observer identifiers. No personally identifiable information (PII) in tables.
- **Depends on**: spec 0073 (`specs/0073-election-schema-inec-pu-seed.md` on open PR [#391](https://github.com/Hepteract-Group/naijaledger/pull/391), branch `spec/55-election-schema`). Later election specs MUST reuse those table and field names. This spec PR adds only this file.

## 1. Problem

Election verification starts with a result-sheet photo taken at the polling unit, often with no network. Independent National Electoral Commission (INEC) Form EC8A is the polling-unit result sheet. `docs/architecture/SYSTEM_DESIGN.md` §4.13 requires an offline-first observer capture app: photograph EC8A, attach Global Positioning System (GPS) coordinates and a capture timestamp, hash on the device, queue locally, and sync when connectivity returns.

There is no capture client and no ingest path that writes those photos into the election store. Spec 0073 names the contract later stories reuse. Capture writes `documents` plus `polling_unit_result_sheets`. Parallel names such as `observer_captures`, `pu_results`, or `ec8a_rows` are out of contract.

This story specifies the capture client, the upload ingest, the on-device hash check, GPS and time fields, hashed observer identity, and the offline queue. Optical character recognition (OCR) of figures stays on #57. Cross-checks stay on #58. Sampling and the three-capture corroboration rule stay on #59.

Derives from `SYSTEM_DESIGN.md` §4.2 (capture), §4.3 (write-once archive), §4.13, §5.2 (hash at capture), §5.3 (minimise observer PII), and `ROADMAP.md` E11.2.

## 2. Scope & non-scope

- **In scope** (the later implementation PR that satisfies this spec)
  - Offline-first capture client in `/web`: pick election and polling unit, take or choose a photo, record GPS and capture time, hash the photo bytes on the device, queue locally, sync when online.
  - Own upload API. Bytes only. No partner upload host.
  - Photos only: `image/jpeg`, `image/png`, `image/webp`. Reject video and other types.
  - Anonymous capture. Store a SHA-256 digest in `polling_unit_result_sheets.observer_ref`. No observer account in MVP.
  - Both `capture_path` values `accredited_org` and `open_crowd` on the same MVP client.
  - Archive photo bytes write-once (P1), then write `fetch_records`, `documents`, an `extractions` row, a `provenance_edges` row, and a `polling_unit_result_sheets` row with `source='ec8a_photo'`. The implementation PR extends `ck_extractions_method` to include `image`. This spec PR does not migrate.
  - Reuse spec 0073 field names: `polling_unit_id`, `election_id`, `source`, `document_id`, `captured_at`, `observer_ref`, `capture_path`, `on_device_sha256`, `gps_lat`, `gps_lng`, `status`.
  - Pilot geography only: `polling_units.state_code` in `LA`, `AN`, `FC`, `KN`.
  - Fixture photos and an isolated test database. No live INEC fetch.
  - Soft sightings wording on the capture client. A synced photo is a sighting. It is not an official result.
- **Out of scope**
  - This spec PR: no client code, no API, no migration, no seed, no live fetch, no Memgraph write, no `naijaledger_demo` change, no `specs/README.md` edit.
  - Election schema and INEC polling-unit seed (#55 / spec 0073). Implementation of capture waits until those tables exist.
  - OCR and figure extraction (#57). Sheet turnout columns and `polling_unit_results` stay empty after capture.
  - Cross-checks (#58) and sampling tables (#59). Capture stores distinct `observer_ref` values so #59 can count independent devices. This story does not compute a K=3 badge.
  - Public election dashboard, public sheet list, and `review_decisions.approve_publish`. Capture does not publish a claim (P3).
  - Native App Store / Play Store packages. MVP is the existing React web app, usable offline after first load.
  - Observer accounts, one-time passwords, phone numbers, names, voter identification numbers (VINs), Permanent Voter Card (PVC) images, or any PII column.
  - A school-consent, organisation-consent, or other extra consent gate before capture.
  - Video.
  - A third-party timestamp authority. None is named in the design docs.
  - Merkle transparency-log implementation (#60 / spec 0074). When that log exists, a new `documents` row appends through the same document hook.
  - Writing `polling_unit_results`, `result_crosschecks`, or Memgraph election nodes.
  - National capture outside the four pilot geographies.

## 3. Design

### 3.1 Decisions already recorded

| Decision | Contract |
| --- | --- |
| Observer model (7 Jul 2026, #55) | Both accredited organisation and open crowd. Phased epics. MVP supports both paths. Stored as `capture_path` `accredited_org` or `open_crowd`. |
| Photo upload | Build our own upload. Do not depend on a partner app. |
| Media | Photos only. |
| Identity | Anonymous plus device hash. Hash observer identifiers. No PII in tables. |
| Corroboration | K=3 distinct devices. #59 applies the rule. This story preserves independent `observer_ref` values. |
| Public wording | Soft sightings. Never “verified result”, “official figure”, or “confirmed winner”. |
| Consent | No school-consent gate. No extra consent form on the capture path. |
| Schema | Spec 0073 names only. Capture writes `documents`, `extractions`, `provenance_edges`, and `polling_unit_result_sheets`. |

The photographer selects the path. MVP does not add an INEC accreditation check and does not invent a partner token. Legal standing with accredited observer organisations stays a later partnership (`SYSTEM_DESIGN.md` §4.13).

### 3.2 Capture flow

```text
online first load
  → cache capture shell, election list, and the live pilot polling-unit list
offline or online capture
  → choose elections.election_code
  → enter or pick polling_units.inec_code (hyphen or slash; canonical NN-NN-NN-NNN)
  → choose capture_path accredited_org or open_crowd
  → photo from camera or file picker (jpeg / png / webp)
  → read device clock → captured_at (UTC)
  → read device GPS → gps_lat, gps_lng (WGS84). Missing GPS stays null. Never invent coordinates.
  → SHA-256 of the queued photo bytes → on_device_sha256
  → persist queue item on device (IndexedDB)
sync when connectivity returns
  → POST photo bytes + capture fields
  → server re-hashes received bytes
  → archive (P1) → fetch_records → documents → extractions → polling_unit_result_sheets → provenance_edges
  → client drops the queue item only after HTTP 2xx
```

The client must capture, hash, and queue with no network. Sync is retryable. A failed sync, including HTTP 4xx, leaves the queue item in place. The client must not require a live lookup to capture.

Election list and the cached polling-unit list may be empty until #55 has seeded rows. The client then shows an empty state. It does not invent an election or a polling unit. An empty polling-unit cache is that empty state. Capture does not need the network once that cache exists.

### 3.3 Identity and privacy

The client generates a random device key once, stores it locally, and sends it only on upload. The server stores:

```text
observer_ref = SHA-256 hex of the submitted device key (UTF-8, stripped)
```

The raw device key is not stored, logged, or returned. Application logs must not contain the raw key. Blank `device_key` (missing or empty after strip) is rejected with HTTP 4xx and writes no sheet. `observer_ref` is the hashed identifier spec 0073 already named. Do not add a second identity column.

Do not collect or store observer name, phone, email, organisation membership number, VIN, voter name, or PVC image.

After the hash check, strip Exchangeable Image File Format (EXIF) metadata from the bytes that `documents.sha256` names. Copy GPS numbers into `gps_lat` / `gps_lng` only. Do not persist camera serial, owner name, or other EXIF fields in any table or in `meta`.

If the client omitted GPS and the upload still carries EXIF GPS, copy those two numbers into `gps_lat` / `gps_lng` before strip. If neither source has GPS, leave both columns `NULL` and set `status='quarantined'`. Do not invent a polling-unit pin from `polling_units.latitude` / `longitude`.

`polling_units` coordinates stay as seeded. Many official rows will have `NULL` coordinates. Capture does not fill them.

### 3.4 Hash check

`on_device_sha256` is 64 lowercase hex characters: SHA-256 of the photo bytes the client queued.

The server computes SHA-256 of the received bytes before EXIF strip.

| Check | Result |
| --- | --- |
| Received hash equals `on_device_sha256` | Continue. After strip, archive the stripped bytes. |
| Mismatch, missing hash, or hash not 64 hex | Still strip EXIF, archive the stripped bytes (P1), insert the sheet with `status='quarantined'`. Do not treat the photo as a clean capture. |

`documents.sha256` is the hash of the archived (stripped) bytes. `on_device_sha256` remains the hash of the uploaded bytes. `polling_unit_result_sheets.meta.received_sha256` stores the pre-strip hash. `meta.exif_stripped` is `true` after a successful strip.

Same uploaded bytes retry as an idempotent success: same `documents` row (`sha256` unique, spec 0007) and the existing sheet for that `document_id`. Do not insert a second sheet for the same `document_id` (spec 0073 unique).

Two different devices that upload byte-identical photos collapse to one `documents` row. The second upload does not create a second sheet. Independent captures are different photos from different `observer_ref` values.

### 3.5 Sheet row written by capture

Capture looks up `polling_units` by canonical `inec_code` and `elections` by `election_code`. Unknown code, unparseable delimitation code, a polling unit whose `retracted_at` is not null, or `state_code` outside `LA|AN|FC|KN` → HTTP 4xx and write no sheet. Do not create a polling unit. Do not guess a state. A 4xx on sync leaves the queue item in place.

Insert:

| Column | Value |
| --- | --- |
| `polling_unit_id` | resolved `polling_units.id` |
| `election_id` | resolved `elections.id` |
| `source` | `ec8a_photo` |
| `document_id` | archived photo |
| `captured_at` | client capture time, UTC |
| `observer_ref` | hashed device key |
| `capture_path` | `accredited_org` or `open_crowd` |
| `on_device_sha256` | client hash |
| `gps_lat`, `gps_lng` | numbers or `NULL` |
| `status` | `captured` when hash matches, GPS pair is present, and EXIF strip succeeded; otherwise `quarantined` |
| turnout / vote columns | `NULL` until #57 |

`capture_path='official_inec'` is not a capture-app value.

On `main`, `provenance_edges.extraction_id` is `NOT NULL`, and `ck_extractions_method` allows only `xlsx`, `csv`, `json`, `pdf_text`, `pdf_table`, `ocr`, and `vision_llm`. Capture is not OCR. The implementation PR adds method `image` to that CHECK. It does not run Tesseract or a vision model.

After the sheet insert, write one `extractions` row: `method='image'`, `method_version='0091.1'`, `derivation='extracted'`, `confidence=1`, `ok=true` when the sheet `status='captured'` and `ok=false` when `status='quarantined'`, `status='parsed'` or `status='quarantined'` to match, `payload` limited to the §4.4 keys plus `election_code` and `inec_code`. Then write a `provenance_edges` row with `subject_type='polling_unit_result_sheet'`, `subject_id` = sheet id, `document_id`, `extraction_id`, `method='image'`, `derivation='extracted'`, `confidence=1`. #57 later writes the OCR extraction that fills figures.

`meta.server_received_at` stores the server UTC time of a successful ingest. That is the receive stamp. It is not a third-party trusted timestamp.

Multiple `ec8a_photo` sheets for the same `(polling_unit_id, election_id)` are allowed when `document_id` differs (spec 0073). That is what lets #59 require three independent captures.

### 3.6 Source and archive

Implementation ensures one `sources` row:

| Field | Value |
| --- | --- |
| name | Election observer photo uploads |
| url | `naijaledger://election/observer-capture` |
| category | `election` |
| fetch_method | `manual` |
| format | `image` |
| jurisdiction | `federal` |

Each successful or quarantined ingest writes a `fetch_records` row, then archives stripped bytes to MinIO under `sha256/<hash>` (spec 0002), then upserts `documents` with `format='image'` (spec 0007). Failed validation that never accepts bytes writes no document.

This spec PR does not insert the source row.

### 3.7 Client copy and consent

No consent checkbox gates capture. The client may show a short notice that the photo is archived as evidence. It does not ask for school or organisation consent.

User-facing confirmation after a local queue write: the photo is saved on this device and will sync later. That sentence is not required to contain “sighting”.

User-facing confirmation after sync: the photo was received as a sighting. It is not an official result. That sync sentence must contain “sighting”. Confirmation copy may include the disclaimer “It is not an official result.” Copy must not claim that the photo is an official result, a verified result, a confirmed winner, or an official figure.

Path labels use the founder words: “Accredited organisation” and “Open crowd”. Stored values remain `accredited_org` and `open_crowd`.

Public civic pages for these photos wait on a later publication spec and a human `review_decisions.approve_publish`. This story does not add a public sheet gallery.

Founder design review of the capture screens happens before frontend implementation (project preference). This spec names the flow and the copy rules. It does not lock pixels.

### 3.8 Upload API

Write route, not part of the public read catalog’s claim surface. Same photo limits as the live site-evidence upload in `engine/src/naijaledger/finance/site_evidence_upload.py`: allowed types `image/jpeg`, `image/png`, `image/webp`; `MAX_PHOTO_BYTES = 8_000_000`.

```text
POST /v1/election/captures
  multipart:
    photo
    election_code
    inec_code
    capture_path          # accredited_org | open_crowd
    device_key            # raw key; server stores only the hash
    on_device_sha256
    captured_at           # ISO-8601 UTC
    gps_lat               # optional number
    gps_lng               # optional number
```

The route accepts photo bytes. It does not fetch a caller-supplied URL.

Lookup routes the offline client may cache:

```text
GET /v1/election/elections
GET /v1/election/polling-units
GET /v1/election/polling-units?inec_code=
```

`GET /v1/election/polling-units` with no `inec_code` is the cacheable list the offline picker uses. It returns only live pilot rows: `polling_units.retracted_at` is null and `state_code` is one of `LA`, `AN`, `FC`, `KN`. Retracted units and units outside those four geographies are omitted. A missing `inec_code` does not return every polling unit.

`GET /v1/election/polling-units?inec_code=` returns the one live matching pilot unit. Unknown code, unparseable delimitation code, retracted unit, or `state_code` outside `LA|AN|FC|KN` returns HTTP 4xx.

Those reads return spec 0073 identity fields only: `elections.id`, `election_code`, `year`, `office`, `jurisdiction`, `state_code`, `election_date`, `status`; `polling_units.id`, `inec_code`, `name`, `ward`, `lga`, `state`, `state_code`. They omit `observer_ref` and `retracted_at`. They do not invent missing names or coordinates. If the cached list is empty, the client shows the empty state in §3.2.

Exact response envelopes are filled in the implementation PR. Field names above stay fixed.

### 3.9 Offline queue item (device only)

The queue is client storage. It is not a Postgres table.

```text
{
  election_code,
  inec_code,
  capture_path,
  captured_at,
  gps_lat,          # null allowed
  gps_lng,
  on_device_sha256,
  photo_blob,
  sync_state        # queued | syncing | synced | failed
}
```

The raw `device_key` lives in a separate local slot, not inside each queue item’s server payload logs.

### 3.10 Implementation waits

Implementation starts only after the spec 0073 tables exist on the target database. Tests may apply that migration on an isolated database. They do not write `naijaledger_demo` and do not open live Memgraph.

## 4. Data contracts / schemas

Reuse spec 0073. Do not create election tables in this story. Do not rename columns.

### 4.1 Tables this story writes

- `sources` (ensure the observer-upload source)
- `fetch_records`
- `documents`
- `extractions`
- `polling_unit_result_sheets`
- `provenance_edges`

### 4.2 Tables this story reads

- `elections` (`election_code`, `id`, `status`, …)
- `polling_units` (`inec_code`, `id`, `state_code`, `retracted_at`, …)

### 4.3 `polling_unit_result_sheets` fields capture must fill

`id`, `polling_unit_id`, `election_id`, `source`, `document_id`, `captured_at`, `observer_ref`, `capture_path`, `on_device_sha256`, `gps_lat`, `gps_lng`, `status`, `meta`.

Leave `accredited_voters`, `registered_voters`, `valid_votes`, `rejected_votes`, and `total_votes_cast` null.

### 4.4 `meta` keys allowed on the sheet

| Key | Meaning |
| --- | --- |
| `received_sha256` | SHA-256 of uploaded bytes before EXIF strip |
| `exif_stripped` | `true` after strip |
| `server_received_at` | server UTC receive time |
| `gps_source` | `device` or `exif` |
| `quarantine_reasons` | list of tokens such as `hash_mismatch`, `missing_gps`, `exif_strip_failed` |

No key may hold a name, phone, email, raw device key, VIN, or EXIF dump.

### 4.5 Functions (functional, connection passed in)

```python
def hash_observer_ref(device_key: str) -> str: ...
def sha256_hex(data: bytes) -> str: ...
def canonicalize_inec_code(raw: str) -> str | None: ...  # spec 0073
def enqueue_capture_locally(item: CaptureQueueItem) -> None: ...  # client
def submit_election_capture(connection, payload: CaptureSubmit) -> CaptureSubmitResult: ...
def get_polling_unit_by_inec_code(inec_code: str): ...  # spec 0073
def get_election_by_code(election_code: str): ...  # spec 0073
def insert_result_sheet(...): ...  # spec 0073
```

`hash_observer_ref` returns 64 lowercase hex characters. Blank `device_key` is rejected.

## 5. Acceptance criteria (testable)

These criteria bind the later implementation PR. This spec PR only has to make them concrete.

- [ ] Capture client can queue a fixture photo with no network: local item holds `election_code`, canonical `inec_code`, `capture_path`, `captured_at`, `on_device_sha256`, and photo bytes.
- [ ] Reload of the client restores the queued item. Sync is not required for the queue write.
- [ ] `POST /v1/election/captures` with a matching `on_device_sha256` archives bytes, writes `fetch_records` and `documents`, and inserts `polling_unit_result_sheets` with `source='ec8a_photo'`, hashed `observer_ref`, and the submitted `capture_path`. Stored `captured_at` equals the submitted UTC time. When the hash matches, GPS is present, and EXIF strip succeeded, stored `status` is `captured`.
- [ ] Stored `observer_ref` equals SHA-256 of the submitted device key. The raw key is absent from the sheet row, `meta`, response JSON, and application logs.
- [ ] Blank `device_key` returns 4xx and writes no sheet.
- [ ] `capture_path='accredited_org'` and `capture_path='open_crowd'` both succeed. `capture_path='official_inec'` is rejected.
- [ ] Unknown `election_code`, unknown `inec_code`, unparseable delimitation code, a polling unit with `retracted_at` set, or `state_code` outside `LA|AN|FC|KN` returns 4xx and writes no sheet. That 4xx leaves the client queue item in place.
- [ ] Slash form `24/01/01/001` resolves the same polling unit as `24-01-01-001`.
- [ ] Hash mismatch still strips EXIF, archives the stripped bytes, inserts the sheet with `status='quarantined'`, and records `hash_mismatch` in `meta.quarantine_reasons`.
- [ ] Missing GPS on both device fields and EXIF stores `gps_lat`/`gps_lng` null and `status='quarantined'` with `missing_gps`. Coordinates are not copied from `polling_units`.
- [ ] After ingest, archived `documents` bytes have no EXIF payload. `gps_lat`/`gps_lng` hold only the two numbers when GPS was present.
- [ ] Retry of the same uploaded bytes returns the existing sheet. Sheet count for that `document_id` stays 1.
- [ ] Two different photo fixtures for the same `(polling_unit_id, election_id)` insert two `ec8a_photo` sheets.
- [ ] Turnout and vote columns on the new sheet stay null. `polling_unit_results` row count does not rise.
- [ ] Video content type and a file over 8_000_000 bytes are rejected. No document row.
- [ ] Upload route does not fetch a URL supplied by the caller.
- [ ] Sync confirmation copy contains “sighting”. The local-queue confirmation is not required to contain “sighting”. Confirmation copy may say “It is not an official result.” It does not claim that the photo is an official result, a verified result, a confirmed winner, or an official figure.
- [ ] Capture UI has no school-consent or organisation-consent required field.
- [ ] Fixtures contain no observer name, phone, email, VIN, voter name, or PVC image.
- [ ] Lookup JSON omits `observer_ref`.
- [ ] `GET /v1/election/polling-units` with no `inec_code` returns only live rows whose `state_code` is `LA`, `AN`, `FC`, or `KN`. Retracted units and non-pilot units are absent. An empty cached list shows the empty state. The picker does not invent a polling unit.
- [ ] Implementation migration adds `image` to `ck_extractions_method`. A clean capture writes an `extractions` row with `method='image'`, `derivation='extracted'`, `confidence=1`, and a `provenance_edges` row with `subject_type='polling_unit_result_sheet'`, the photo `document_id`, and that `extraction_id`.
- [ ] Tests use fixture photos and an isolated database. They do not live-fetch INEC, write Memgraph, or touch `naijaledger_demo`.
- [ ] This spec PR contains only `specs/0091-election-observer-capture.md`.

## 6. Risks & mitigations

- **PII in EXIF or device identifiers.** Hash the device key at the edge. Strip EXIF before the `documents` object is named. Store GPS numbers only.
- **Fake or swapped photos.** On-device hash plus server re-hash. Mismatch quarantines. Later #59 requires three independent `observer_ref` values. This story does not treat one photo as proof.
- **Sybil devices.** Anonymous MVP cannot stop a person minting many keys. Distinct `observer_ref` is the independence key #59 will count. Do not add accounts in this story.
- **No network on election day.** Queue and hash on device. Sync later. Empty election or polling-unit cache shows an empty state.
- **Missing polling-unit coordinates.** Official seed often leaves latitude and longitude null. Capture stores device GPS and does not invent a pin or a distance check.
- **Clock skew.** Store client `captured_at` and server `meta.server_received_at`. Do not invent a timestamp authority.
- **Overclaim.** Soft sightings wording. No public gallery in this story. Publication stays behind `review_decisions`.
- **Schema not merged.** Implementation waits on spec 0073 tables. This spec reuses those names and does not add parallel ones.
- **Provenance needs an extraction row.** `extraction_id` is required on `provenance_edges`. Capture writes method `image` and leaves OCR to #57.
- **EXIF strip vs on-device hash.** Hash check uses uploaded bytes. `documents.sha256` uses stripped bytes. Both hashes are stored.
- **Byte-identical uploads.** One document, one sheet. Independence requires different photos and different `observer_ref` values.
- **Public write abuse.** Size and type caps. Rate limit follows the existing API limit spec when the route lands. No URL fetch.

## 7. Open questions

None blocking.

Follow-ups, not this ticket: #57 OCR, #58 cross-checks, #59 sampling and the K=3 rule, #60 transparency-log append on new documents, partnership with accredited observer organisations, native store packages, public election pages after human review, capture outside the four-geography pilot.

The 7 Jul 2026 observer-model sentence is recorded in §3.1. Crowdsource wording and identity rules in that same section are already decided. This spec does not reopen them.
