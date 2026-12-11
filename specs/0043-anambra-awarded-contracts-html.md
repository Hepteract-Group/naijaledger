# Spec 0043 — Anambra awarded-contracts HTML → finance load

- **Epic / Issue**: E5 / #189
- **Status**: Implemented
- **Author**: product-manager agent
- **Needs human decision?**: no

## 1. Problem

Ekiti is the only state HTML awards loader (`specs/0032-ekiti-html-portal-load.md`). Local demo
seed **#223** filled Explore with Ekiti only — that is **not** national scope. Anambra’s public
awards table is a live leaf with OCDS identifiers and amounts
(`https://eprocure.bpp.an.gov.ng/awarded_contracts.php`, bake-off 2026-10-01 / #186) and has no
loader. Delivery priority after drill-down journey API (#227): expand multi-state coverage via this
family before more Ekiti-only extract work.

## 2. Scope & non-scope

- **In scope**
  - Parse Anambra `awarded_contracts.php` HTML table → OCDS release package.
  - Column map driven by header names (or a documented index map versioned in code), not
    hard-coded “Ekiti forever” indices copied blindly.
  - Cap (`max_rows`) for first load; fixture ≥2 rows; idempotent upsert on `ocid`.
  - Persist extraction + `load_normalized_release` with provenance (`legacy` identity — Anambra is
    not an OCP registry convergence target).
  - CLI / make target parallel to Ekiti (`portal-load-anambra` or shared portal-load with
    `--source anambra`).
  - Seed catalog already points at the awards URL; keep it as the leaf.
- **Out of scope**
  - Full shared kit refactor for all states in this PR (tracked by #239); this loader may share
    helpers with `html_portal.py` where safe.
  - Other Anambra pages (tenders-only notices).
  - Trap hosts / inventing missing fields.
  - Published claims / review gate.

## 3. Design

```text
scrapling fetch Anambra awards HTML → archive document
  → anambra_html_to_ocds_package(max_rows)   # or config-driven portal mapper
  → create_extraction(payload=package)
  → normalize_ocds_document → load_normalized_release(identity="legacy")
```

### Expected columns (probe / issue evidence)

| Field | Notes |
| --- | --- |
| OCDS identifier (`ocid`) | Upsert key; ~240 distinct on 2026-10-01 (July count higher; many repeats) |
| Project / title | Tender title |
| Procuring entity / ministry | Buyer party |
| Contractor | Supplier party |
| Amount / contract price | Naira; null if unparseable — **never invent** |
| Award date / year | ISO date when parseable; fiscal year when only year present |

Confirm header labels against a saved fixture; record the map in code comments + this spec’s
acceptance criteria. Prefer header-based detection so #198 / #239 can reuse the pattern.

Reuse `parse_naira_amount`, OCID regex, and table extraction from
`engine/src/naijaledger/finance/html_portal.py` where possible; do not fork amount parsers.

## 4. Data contracts / schemas

- Output: OCDS release package shape already consumed by `normalize_ocds_document` /
  `load_normalized_release` (same as Ekiti).
- Parties: buyer from entity; supplier from contractor; get-or-create by existing rules.
- Tender: unique on `ocid`.
- Provenance: every loaded tender/award links fetch → document → extraction.

## 5. Acceptance criteria (testable)

- [x] Fixture HTML (no live network in unit tests) yields ≥2 OCIDs → release package →
      normalized tenders/awards with non-null provenance edges.
- [x] Re-load is idempotent on `ocid` (no duplicate tenders).
- [x] Unparseable amounts become null; loader never writes fabricated naira values.
- [x] CLI or make target documented for Anambra load (capped rows OK for first run).
- [x] Column map documented in code (header names or versioned indices) for Anambra only;
      Ekiti map remains valid for Ekiti fixtures.

### Implementer note (2026-12-11)

Live `awarded_contracts.php` serves an empty `<tbody>` and fills rows via DataTables AJAX
(`AwardContract.fetchAwardedContracts`). Static scrapling archives the shell; fixture HTML
embeds the probed header row plus real public OCIDs/amounts from the same portal family.
Ops: `make portal-load-anambra` / `naijaledger-portal-load --source anambra`.

### Live fetch (#246, 2026-12-11)

`portal-load-anambra` no longer depends on `--html-path` for populated rows:

1. Prefer `POST https://eprocure.bpp.an.gov.ng/api/api-request.php` with
   `act=AwardContract.fetchAwardedContracts` (the page’s relative
   `admin/api/api-request.php` is a 404; Playwright rewrite still gets 403 without a
   portal-issued access code — no credential stuffing).
2. On API success, render awarded_contracts-shaped HTML for the existing
   `anambra-html-table` adapter (no second parser).
3. Otherwise reshape public `award_publication.php` (same host; published CONTRACT PRICE /
   OCID / successful bidder) into that table shape and archive it.

See `engine/src/naijaledger/finance/anambra_awarded_fetch.py` and
`docs/learnings/2026-12-11-anambra-datatables-ajax-fetch.md`.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Layout drift vs bake-off | Versioned fixture from 2026-10-01 shape; `method_version` on extraction |
| Row count lower than July audit | Record observed distinct OCID count in load summary |
| Blind copy of Ekiti column indices | Header-based map or Anambra-specific constants verified on fixture |

## 7. Open questions

None blocking. Shared portable kit beyond two states → #239.
