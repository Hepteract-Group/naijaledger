# Spec 0092 — Optical character recognition (OCR) pipeline for Form EC8A figures with provenance (E11.3)

- **Epic / Issue**: E11.3 / [#57 E11.3 OCR pipeline for EC8A -> figures with provenance](https://github.com/Hepteract-Group/naijaledger/issues/57) (part of [#11 [Epic] E11 — Election Module](https://github.com/Hepteract-Group/naijaledger/issues/11))
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — spec 0009 already prefers local OCR for election scans. Table names come from spec 0073. Capture, cross-checks, and sampling stay on their own tickets.
- **Depends on**: spec 0073 (`specs/0073-election-schema-inec-pu-seed.md` on open PR [#391](https://github.com/Hepteract-Group/naijaledger/pull/391), branch `spec/55-election-schema`). Later election specs MUST reuse those table and field names. This spec PR adds only this file.

## 1. Problem

Independent National Electoral Commission (INEC) Form EC8A is the polling-unit result sheet. Spec 0091 ([PR #394](https://github.com/Hepteract-Group/naijaledger/pull/394), `specs/0091-election-observer-capture.md`, [#56 E11.2 Offline-first observer capture app](https://github.com/Hepteract-Group/naijaledger/issues/56)) archives the photo and writes `polling_unit_result_sheets` with `source='ec8a_photo'`. Turnout columns and `polling_unit_results` stay empty after capture. Spec 0093 ([PR #396](https://github.com/Hepteract-Group/naijaledger/pull/396), [#58 E11.4 Cross-checks](https://github.com/Hepteract-Group/naijaledger/issues/58)) reads only sheets with `status='extracted'`. Without this story, captured photos never become figures, and cross-checks have nothing to compare.

`SYSTEM_DESIGN.md` §4.13 reuses the finance pipeline for elections: capture → archive → extract (OCR) → normalize → cross-check. Spec 0009 tags OCR as `derivation=inferred` with confidence in `[0, 1)`, and it prefers local OCR for election scans because those images can carry personally identifiable information (PII). Roadmap E4.5 already names Tesseract in-engine. `docs/architecture/data-model.md` still sketches turnout on party-vote rows; spec 0073 moved turnout onto the sheet. This story follows spec 0073.

This spec is the contract for reading Form EC8A figures from an archived photo, writing those figures with page and region provenance, and marking the sheet `extracted` or `quarantined`. It does not publish a claim.

Derives from `SYSTEM_DESIGN.md` §4.4, §4.13, §5.1, §5.3, `ROADMAP.md` E11.3, spec 0009, and spec 0073 §3.7 / §4.8.

## 2. Scope & non-scope

- **In scope** (the later implementation PR that satisfies this spec)
  - Read archived bytes for `polling_unit_result_sheets` rows with `source='ec8a_photo'` and `status='captured'`.
  - Local Tesseract OCR inside `/engine`. No hosted OCR and no vision large language model (LLM) on this path.
  - Parse printed polling-unit code, turnout figures, and party votes. Store names already listed in spec 0073.
  - Write `extractions` with `method='ocr'`, `derivation='inferred'`, and `confidence < 1`.
  - Write `provenance_edges` with `subject_type` `polling_unit_result_sheet` and `polling_unit_result`, plus `subject_id`, `document_id`, `extraction_id`, `page`, and `region` when the OCR engine returned a box.
  - Fill sheet turnout columns and upsert `polling_unit_results` on `(sheet_id, party_code)`.
  - Set sheet `status` to `extracted` or `quarantined`. Leave unreadable figures `NULL`. Never invent a vote count or a party code.
  - Job kind `ocr_ec8a` on the existing Postgres `jobs` table, plus a CLI that can process one sheet or every eligible sheet for one election.
  - Fixture photos and an isolated test database.
- **Out of scope**
  - This spec PR: no OCR code, no migration, no seed, no live fetch, no Memgraph write, no `naijaledger_demo` change, no `specs/README.md` edit.
  - Election schema and INEC polling-unit seed (#55 / spec 0073). Implementation of OCR waits until those tables exist.
  - Observer capture (#56 / spec 0091). OCR reads the sheet and `document_id` that capture wrote. Tests may insert fixture sheets without running the capture client.
  - Cross-checks (#58 / spec 0093) and sampling (#59 / spec 0094). OCR writes figures. It does not write `result_crosschecks` and it does not majority-vote among photos.
  - Optical character recognition of `source='irev'` or `source='collation'` sheets. Those loaders stay with the later official ingest named in spec 0073 §3.6.
  - Hosted OCR, a vision LLM, or flipping `VISION_LLM_ENABLED`.
  - Changing finance Pass 1 routing or finance Pass 2 (`default_pass2` / `ocr_pdf_bytes`).
  - Public API, public UI, stories, or `review_decisions.approve_publish`.
  - National coverage beyond sheets already stored for the four-geography pilot.
  - Parallel table names such as `pu_results`, `ec8a_rows`, or `observer_captures`.

## 3. Design

### 3.1 Reuse contract

Later code MUST use the spec 0073 names.

| This story | Reads | Writes |
| --- | --- | --- |
| OCR | sheet `document_id`; `polling_units.inec_code`; `documents.sha256` and `archive_key` | sheet turnout columns; `polling_unit_results`; `extractions`; `provenance_edges`; sheet `status` |

Tables: `elections`, `polling_units`, `polling_unit_result_sheets`, `polling_unit_results`, `result_crosschecks`. This story does not write `result_crosschecks`.

Sheet turnout fields: `accredited_voters`, `registered_voters`, `valid_votes`, `rejected_votes`, `total_votes_cast`.

Party-vote fields: `sheet_id`, `polling_unit_id`, `election_id`, `party_code`, `party_name`, `votes`.

`source` values stay `ec8a_photo`, `irev`, `collation`. Sheet `status` values stay `captured`, `extracted`, `quarantined`, `superseded`.

### 3.2 Eligible sheets

Process a row only when all of these hold:

- `source = 'ec8a_photo'`
- `status = 'captured'`
- `retracted_at IS NULL`
- `document_id` names a live `documents` row with `format='image'`

Skip `irev` and `collation`. Skip `superseded`. Skip `quarantined` and `extracted` unless an operator passes `--rerun` for one sheet id.

`--rerun` of an `extracted` sheet writes a new OCR extraction and upserts figures; it does not insert a second sheet.

`--rerun` of a `quarantined` sheet is allowed only when `meta.quarantine_reasons` is a non-empty list and every stored token is an OCR token from §3.7. A quarantined sheet with empty or missing `quarantine_reasons` stays closed. Any capture token (`hash_mismatch`, `missing_gps`, `exif_strip_failed`, or any other non-OCR token) also keeps the sheet closed. A successful OCR `--rerun` may move an OCR-quarantined sheet to `extracted`.

Capture may already have set `status='quarantined'` for a hash mismatch, missing Global Positioning System (GPS) pair, or failed Exchangeable Image File Format (EXIF) strip (spec 0091). OCR does not reopen those rows, including under `--rerun`.

Pilot geography stays `polling_units.state_code IN ('LA','AN','FC','KN')`. A sheet whose polling unit sits outside that set is skipped and counted. OCR does not invent a polling unit.

### 3.3 Flow

```text
eligible ec8a_photo sheet
  → load archived bytes by documents.archive_key
  → SHA-256 of those bytes must equal documents.sha256; else quarantine archive_hash_mismatch
  → Magika sniff; declared documents.format must be image
       Magika label must be jpeg / jpg / png / webp (gif and other image labels quarantine)
       Magika confidence must be at least 0.5 (current Pass-1 floor)
       mismatch or low confidence → quarantine content_type_mismatch
  → local Tesseract on the image (one page), with word boxes from image_to_data
  → parse printed fields into Ec8aFigures (pure)
  → write a new extractions row (method=ocr, derivation=inferred, confidence<1)
       do not overwrite the capture extractions row (method=image, spec 0091)
  → if printed inec_code canonicalizes and equals polling_units.inec_code
       and at least one party vote parsed:
         fill non-null turnout columns
         upsert polling_unit_results
         provenance_edges for the OCR extraction
         status='extracted'
     else:
         leave turnout columns NULL
         write no new party-vote rows
         status='quarantined'
```

P1 already happened at capture: the photo is archived before this job runs. OCR reads the archive. It does not fetch a URL and it does not re-upload the photo.

`on_device_sha256` is the hash of the bytes the client queued, before EXIF strip (spec 0091). `documents.sha256` is the hash of the archived stripped bytes. OCR checks the archive hash. It does not require `on_device_sha256` to equal `documents.sha256`.

Today, finance Pass 1 treats `documents.format='image'` as unsupported, and finance Pass 2 still sends some image bytes through `ocr_pdf_bytes`. This job is a dedicated election path. It does not call `decide_extraction_route` as a Pass 1 dispatcher, and it does not call `default_pass2` or `ocr_pdf_bytes`.

### 3.4 Local OCR only

Spec 0009: scanned election forms may carry PII; prefer local OCR for those source categories.

- Engine: Tesseract via the existing `pytesseract` dependency. Record `method_version` as `tesseract-pytesseract-{version}+0092.1`.
- Image path: decode jpeg / png / webp and call Tesseract `image_to_string` plus `image_to_data` so each accepted field can carry a word box. The current finance helper `_default_ocr_image` returns text and a mean confidence only. The EC8A path must also keep the word boxes. Do not send image bytes through `ocr_pdf_bytes`.
- Capture itself stores photos only (spec 0091). A PDF fixture may be rendered in a unit test of the parser. Production sheets are images.
- `VISION_LLM_ENABLED` stays false. This job must not open a network client for OCR.
- Finance Pass-2 behaviour for procurement PDFs stays unchanged.
- Photo size stays within the spec 0091 cap of 8_000_000 bytes. Larger archived objects quarantine as `content_type_mismatch`.

Tesseract word confidence is 0–100. Map a field confidence to `min(mean_word_confidence / 100, 0.999)`, same cap as the current OCR helper. A sheet confidence is the mean of field confidences that were accepted. Deterministic `1.0` is forbidden on this path.

### 3.5 Parse rules

The parser is a pure function of OCR text plus word boxes. It does not open a database.

Printed polling-unit code: accept hyphen or slash, then `canonicalize_inec_code` from spec 0073. The canonical value must equal the sheet’s `polling_units.inec_code`. A missing, unparseable, or different code quarantines the sheet. OCR does not retarget the sheet to another polling unit.

The 2023 INEC Manual illustration of Form EC8A(I) prints eight numbered turnout items, then a party table with S/N, political party, votes in figures, votes in words, and agent name/signature. Pin cues to those printed labels. Match case-insensitively after collapsing whitespace. Ignore the leading item number.

| Printed cue (any one match) | Column |
| --- | --- |
| Number of Voters on the Register / Voters on the Register | `registered_voters` |
| Number of Accredited Voters / Accredited Voters | `accredited_voters` |
| Number of Total Valid Votes | `valid_votes` |
| Number of Rejected Ballots / Rejected Ballots | `rejected_votes` |
| Total Votes Cast, only when that distinct label is printed | `total_votes_cast` |

The 2023 form does not print a distinct votes-cast total. Leave `total_votes_cast` `NULL` in that case. Spec 0093 then uses `valid_votes + rejected_votes` when both are present. Do not map these printed items onto a turnout column: Number of Ballot Papers Issued, Number of Unused Ballot Papers, Number of Spoiled Ballot Papers, Total Number of Used Ballot Papers, the item 7 parenthetical “valid votes cast”, or the certification phrase “votes cast in this Polling Unit”.

A cue with no following integer leaves that column `NULL`. A cue with two different integers quarantines the sheet (`ambiguous_turnout`). Do not pick one.

Parse party rows only from the printed party block. Ignore turnout lines, header lines, votes-in-words cells, and agent-name or signature cells. A party line may start with a serial number (`1`, `1.`). Store `party_code` only from the printed party abbreviation token (2–10 letters). Do not mint a code from a turnout label such as `NUMBER`, `ACCREDITED`, `REJECTED`, or `VALID`, and do not mint a code from the first word of a party name. If the abbreviation is not printed, leave that row unread. Store `party_code` upper-case, as spec 0073 requires. Store `party_name` only when the party cell printed a name after the abbreviation; otherwise `NULL`. Read `votes` from the figures cell. Do not invent a party list. Do not fill a missing or unread party with zero.

Integers: strip thousands separators. Reject a token that is not a whole number `>= 0`. Words-in-figures (“one hundred”) are ignored in v1; only digit tokens count.

A field whose Tesseract confidence is below `0.70` is treated as unread (`NULL` / skip that party row). The `0.70` floor is an engineering default a later review may raise. It is not a publication threshold.

Do not store presiding-officer names, agent names, signatures, phone numbers, voter names, Voter Identification Numbers (VINs), or Permanent Voter Card (PVC) images. The extraction `payload` holds figure fields, raw digit strings, confidences, and regions only. Full-page OCR text is not persisted.

### 3.6 What success writes

On success, in one transaction:

1. Insert `extractions`: `method='ocr'`, `method_version` from §3.4, `derivation='inferred'`, `confidence` = sheet confidence, `ok=true`, `status='parsed'`, `content_type` and `content_type_conf` from the Magika sniff, `payload` = the §4.2 object. Leave the capture `extractions` row (`method='image'`) in place.
2. Update the sheet: set each accepted turnout column; leave unread turnout columns `NULL`; set `status='extracted'`; record `meta.ocr_extraction_id` and `meta.ocr_method_version`.
3. Upsert each accepted party row with `upsert_party_result` (spec 0073). Copy `polling_unit_id` and `election_id` from the sheet.
4. Write one `provenance_edges` row for the sheet (`subject_type='polling_unit_result_sheet'`, `subject_id` = sheet id) and one per written party row (`subject_type='polling_unit_result'`, `subject_id` = that `polling_unit_results.id`). Each new OCR edge carries `document_id`, the OCR `extraction_id`, `method='ocr'`, `derivation='inferred'`, `confidence < 1`, `page=1` for a photo, and `region` `{x0,y0,x1,y1}` in image pixels when Tesseract returned a box. If no box exists, `region` stays `NULL` and the edge still records page. The sheet edge stores the sheet confidence. A party-vote edge stores that party field’s confidence. Capture’s earlier sheet edge (`method='image'`) stays.

Arithmetic checks such as votes cast ≤ accredited ≤ registered belong to #58. OCR stores the integers it read, even when they disagree. Spec 0093 then compares `extracted` sheets.

Null-never-erases on `--rerun`: a turnout column that the new parse leaves unread keeps the previously stored integer. A party code present on the sheet and absent from the new parse stays in place; `meta.ocr_absent_party_codes` lists those codes. Do not hard-delete `polling_unit_results` rows.

A kept integer is still backed by the earlier OCR extraction that read it. On `--rerun`, write a new provenance edge only for a figure the new parse accepted. Keep the earlier edge for any stored figure the new parse left unread. Record those kept figures in `meta.ocr_kept_figures`: each entry names the column or `party_code` and the previous `ocr_extraction_id`. Do not point the only remaining edge for a kept integer at a new extraction that did not read it. Update `meta.ocr_extraction_id` to the new extraction. The new sheet edge covers the figures that new extraction accepted.

### 3.7 Quarantine

Quarantine sets `polling_unit_result_sheets.status='quarantined'`, appends tokens to `meta.quarantine_reasons` without dropping capture tokens, writes an `extractions` row with `ok=false` and `status='quarantined'` or `status='failed'`, and writes no new `polling_unit_results` rows. Turnout columns that were `NULL` stay `NULL`. The `documents` row is not rewritten.

| Token | When |
| --- | --- |
| `archive_hash_mismatch` | Recomputed SHA-256 ≠ `documents.sha256` |
| `archive_missing` | Archive object missing |
| `content_type_mismatch` | Magika label is not jpeg / jpg / png / webp, Magika confidence is below `0.5`, `documents.format` is not `image`, or the object exceeds 8_000_000 bytes |
| `inec_code_unreadable` | No parseable polling-unit code |
| `inec_code_mismatch` | Parsed code ≠ `polling_units.inec_code` |
| `ambiguous_turnout` | Two different integers for the same turnout cue |
| `no_party_votes` | No party row cleared the confidence floor |
| `ocr_failed` | Tesseract returned no usable text |

A quarantined sheet is invisible to #58 (`status='extracted'` only). Spec 0094 counts `captured` and `extracted` toward K=3, so a later quarantine removes that sheet from the independent-capture count. That is intended: an unreadable photo is not a figure.

### 3.8 Jobs and CLI

Reuse spec 0010. The implementation migration extends `ck_jobs_kind` to include `ocr_ec8a`. It keeps every kind already present on the target database. On current `main` those kinds are `fetch_source` and `normalize_load`. Sibling election specs name `election_crosschecks`, `election_sample_draw`, and `election_corroboration_review`. Whichever migration lands later must keep the kinds already added. Do not replace the CHECK with a shorter list.

- Subject: `jobs.subject_id` = `polling_unit_result_sheets.id`
- Automatic idempotency key: `ocr_ec8a:{sheet_id}:{documents.sha256}`
- Re-enqueue of that automatic key is a no-op, including after the first job succeeded (`jobs.idempotency_key` is unique)
- `--rerun` uses `ocr_ec8a:{sheet_id}:{documents.sha256}:rerun:{n}`, where `n` is one plus the count of prior `extractions` rows with `method='ocr'` for that `document_id`. The CLI may also call `run_ec8a_ocr_for_sheet(..., rerun=True)` without enqueueing.

CLI: `naijaledger-ocr-ec8a --sheet-id UUID` or `--election-id UUID`. Optional `--rerun` for one sheet. The CLI and the worker call the same function. Default CI uses fixture images and a stub Tesseract backend where the real binary is absent; a real-Tesseract test may skip when the binary is missing, matching the existing OCR Pass-2 test.

### 3.9 Privacy and publication

- Local OCR only. Photo bytes stay on the engine host.
- Logs may include sheet id, document id, extraction id, and quarantine tokens. Logs must not include photo bytes, full OCR text, `observer_ref`, GPS, or any name field.
- Public claims from these figures still need `review_decisions.approve_publish` (P3). An `extracted` sheet is an internal figure, not a published result. Spec 0094 already requires human review for election discrepancies.

### 3.10 Implementation waits

Implementation starts only after the spec 0073 tables exist. Tests apply that migration on an isolated database. They do not write `naijaledger_demo` and they do not open live Memgraph (`bolt://localhost:7687`, spec 0068). Capture’s `ck_extractions_method` value `image` is a #56 concern. This story uses method `ocr`, which `ck_extractions_method` already allows.

## 4. Data contracts / schemas

Reuse spec 0073. Do not create election tables in this story. Do not rename columns.

### 4.1 Columns OCR fills

`polling_unit_result_sheets`: `accredited_voters`, `registered_voters`, `valid_votes`, `rejected_votes`, `total_votes_cast`, `status`, `meta`.

`polling_unit_results`: `sheet_id`, `polling_unit_id`, `election_id`, `party_code`, `party_name`, `votes`, `meta`.

### 4.2 Extraction payload

Payload-shape example only. Ids and figures below are placeholders, not official polling-unit results.

```json
{
  "sheet_id": "…",
  "document_id": "…",
  "inec_code": "24-01-01-001",
  "inec_code_raw": "24/01/01/001",
  "turnout": {
    "registered_voters": {"value": 500, "confidence": 0.91, "region": {"x0": 10, "y0": 20, "x1": 80, "y1": 40}},
    "accredited_voters": {"value": 400, "confidence": 0.88, "region": null},
    "valid_votes": {"value": 390, "confidence": 0.86, "region": null},
    "rejected_votes": {"value": 10, "confidence": 0.84, "region": null},
    "total_votes_cast": {"value": 400, "confidence": 0.90, "region": null}
  },
  "parties": [
    {"party_code": "ABC", "party_name": null, "votes": 200, "confidence": 0.87, "region": null}
  ]
}
```

Unread fields are omitted or stored with `"value": null`. The payload must not contain OCR full text, names of people, phones, VINs, or `observer_ref`.

### 4.3 Sheet `meta` keys this story may add

| Key | Meaning |
| --- | --- |
| `ocr_extraction_id` | Latest OCR `extractions.id` |
| `ocr_method_version` | Pinned Tesseract plus mapper version |
| `quarantine_reasons` | List of tokens from §3.7; append, do not drop capture tokens |
| `ocr_absent_party_codes` | Party codes kept from a previous extract and missing on `--rerun` |
| `ocr_kept_figures` | Turnout columns or party codes whose stored integer still belongs to an earlier `ocr_extraction_id` after `--rerun` |

No key may hold a name, phone, email, VIN, raw device key, or EXIF dump.

### 4.4 Functions (functional, connection passed in)

```python
OCR_FIELD_CONFIDENCE_MIN = 0.70

def sha256_hex(data: bytes) -> str: ...
def canonicalize_inec_code(raw: str) -> str | None: ...  # spec 0073

def ocr_ec8a_image(data: bytes) -> OcrPage: ...
def parse_ec8a_figures(page: OcrPage) -> Ec8aFigures: ...  # pure

def run_ec8a_ocr_for_sheet(
    connection,
    *,
    sheet_id,
    archive_bytes: bytes,
    rerun: bool = False,
) -> Ec8aOcrResult: ...

def enqueue_ocr_ec8a_job(connection, *, sheet_id, rerun: bool = False) -> Job | None: ...
def upsert_party_result(...) -> ...  # spec 0073
```

`parse_ec8a_figures` takes no connection. `run_ec8a_ocr_for_sheet` is the only writer. Archive read stays at the edge: the caller passes bytes. `OcrPage` holds text, per-word confidence, and word boxes.

## 5. Acceptance criteria (testable)

These bind the later implementation PR. This spec PR only has to make them concrete.

- [ ] A fixture `ec8a_photo` sheet with `status='captured'` and a printed-form image writes each accepted turnout column, at least one `polling_unit_results` row, an `extractions` row with `method='ocr'`, `derivation='inferred'`, and `confidence < 1`, then sets `status='extracted'`. Unprinted `total_votes_cast` stays `NULL`.
- [ ] Each written sheet and party-vote row has a `provenance_edges` row with the matching `subject_type`, `subject_id`, the photo `document_id`, the OCR `extraction_id`, `method='ocr'`, `derivation='inferred'`, `confidence < 1`, and `page=1`. The sheet edge stores sheet confidence. A party-vote edge stores that party field’s confidence. When the fixture OCR box exists, `region` is `{x0,y0,x1,y1}`. `region` stays `NULL` only when no box exists.
- [ ] A capture `extractions` row with `method='image'` on the same `document_id` remains after OCR.
- [ ] Slash form `24/01/01/001` on the image matches stored `polling_units.inec_code='24-01-01-001'`.
- [ ] A parsed polling-unit code that differs from `polling_units.inec_code` sets `status='quarantined'`, records `inec_code_mismatch`, and writes zero `polling_unit_results` rows.
- [ ] A fixture that prints “Number of Voters on the Register”, “Number of Accredited Voters”, “Number of Rejected Ballots”, and “Number of Total Valid Votes” fills `registered_voters`, `accredited_voters`, `rejected_votes`, and `valid_votes`. `total_votes_cast` stays `NULL` when no distinct “Total Votes Cast” label is printed. Used-ballot, spoiled, unused, and issued-ballot integers do not fill a turnout column.
- [ ] An unread turnout field stays `NULL`. The job does not write `0` for a missing field.
- [ ] Two different integers for the same turnout cue set `status='quarantined'`, record `ambiguous_turnout`, leave turnout `NULL`, and write zero `polling_unit_results` rows.
- [ ] A fixture with official turnout labels and no party line writes zero `polling_unit_results` rows and quarantines `no_party_votes`. Turnout labels do not become party codes.
- [ ] A party line with a leading S/N still stores the printed party code and votes.
- [ ] A fixture party line that is absent or unread writes no `polling_unit_results` row for that party and does not store `votes=0`.
- [ ] A party line with votes `1,234` stores `votes=1234` and `party_code` in upper case.
- [ ] Agent names on the party table never enter `payload` or `polling_unit_results`.
- [ ] A field below confidence `0.70` is treated as unread.
- [ ] Archive bytes whose SHA-256 differs from `documents.sha256` quarantine with `archive_hash_mismatch`.
- [ ] A Magika label of `gif`, or Magika confidence below `0.5`, quarantines with `content_type_mismatch`.
- [ ] `irev` and `collation` sheets are skipped. Sheet and party-vote counts for those sources do not change.
- [ ] A sheet with `status='quarantined'` from capture (`hash_mismatch`, `missing_gps`, `exif_strip_failed`, or empty/missing `quarantine_reasons`) is skipped, including under `--rerun`.
- [ ] Re-running OCR on an `extracted` sheet without `--rerun` is a no-op. `--rerun` writes a new OCR extraction and does not insert a second sheet or a duplicate `(sheet_id, party_code)`.
- [ ] A `--rerun` that leaves one previously stored turnout field unread keeps that integer, keeps the earlier provenance edge for that figure, and records the field plus previous `ocr_extraction_id` in `meta.ocr_kept_figures`. The new sheet edge does not become the only provenance for the kept integer.
- [ ] Extraction `payload` and logs contain no observer name, phone, VIN, voter name, `observer_ref`, or full-page OCR text.
- [ ] The OCR path does not call a hosted OCR or vision API. A test double asserts no outbound HTTP from `run_ec8a_ocr_for_sheet`.
- [ ] Image fixtures do not go through `ocr_pdf_bytes` or `default_pass2`.
- [ ] Job kind `ocr_ec8a` is accepted by `ck_jobs_kind`. Automatic idempotency key `ocr_ec8a:{sheet_id}:{sha256}` does not enqueue a second job. `--rerun` uses a distinct key.
- [ ] The jobs CHECK still accepts every kind that was present before the OCR migration.
- [ ] OCR writes zero `result_crosschecks` rows and zero `review_decisions` rows.
- [ ] Tests use fixture images and an isolated database. They do not live-fetch INEC, write Memgraph, or touch `naijaledger_demo`.
- [ ] This spec PR contains only `specs/0092-ec8a-ocr.md`.

## 6. Risks & mitigations

- **Handwritten figures.** Tesseract is weak on handwriting. Unread fields stay `NULL`. Low confidence quarantines when no party vote survives. Hosted vision stays off.
- **Turnout labels read as party codes.** Party rows come only from the printed party block. Turnout labels stay turnout fields.
- **Votes-cast cue binding the wrong integer.** `total_votes_cast` stays `NULL` unless a distinct votes-cast total is printed. Spec 0093 can fall back to `valid_votes + rejected_votes`.
- **Wrong polling unit.** Parsed `inec_code` must match the sheet. Mismatch quarantines. OCR does not move the sheet.
- **OCR error read as a result incident.** Figures stay internal. #58 writes comparisons. #59 enqueues human review. Publication stays behind `approve_publish`.
- **PII on the form or in EXIF.** Capture already strips EXIF (spec 0091). OCR persists figure fields only and runs locally.
- **Hash confusion after EXIF strip.** Check `documents.sha256` against archived bytes. Do not compare `on_device_sha256` to the stripped hash.
- **Reopening a capture quarantine.** Capture tokens, and empty `quarantine_reasons` on a quarantined sheet, block OCR, including `--rerun`.
- **Several photos of one polling unit.** Each sheet is OCRed on its own. No majority vote. #59 owns K=3.
- **Schema lag.** Implementation waits on spec 0073 tables. This spec reuses those names.
- **Job CHECK churn.** Extend `ck_jobs_kind`; do not drop sibling kinds.
- **Finance Pass 2 accidentally used for photos.** Dedicated image OCR with word boxes. Finance `ocr_pdf_bytes` stays on its current path.
- **Demo or graph write.** Isolated database. No Memgraph client.

## 7. Open questions

None blocking.

Follow-ups, not this ticket: #56 capture, #58 cross-checks, #59 sampling, OCR of official `irev` / `collation` images when that loader lands, and a later review of the `0.70` confidence floor after real fixture photos exist. Hosted vision stays a cost-gated last resort outside this story.
