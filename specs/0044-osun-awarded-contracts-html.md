# Spec 0044 — Osun awarded-contracts HTML → finance load

- **Epic / Issue**: E5 / #198 (also E2 seed leaf)
- **Status**: Approved
- **Author**: product-manager agent
- **Needs human decision?**: no

## 1. Problem

Osun has live HTML award rows and an OCP Data Registry archive (publication 118, PDDL —
`specs/0041-ocp-state-bulk-awards.md`). There is still no live HTML loader. National coverage after
the Ekiti **demo** seed (#223) needs a second state in the HTML awards family so Explore is not
Ekiti-branded forever. Delivery: after #227, prefer multi-state loaders over more Ekiti DS slices.

## 2. Scope & non-scope

- **In scope**
  - Parse Osun public awards HTML table → OCDS release package.
  - **Leaf URL**: seed `https://egp.osunstate.gov.ng/awarded_contracts.php` (clean OCID table,
    detail links `/do_award_contract_details.php?id=<ocid>`, ~494 rows).
    `award_publication.php` is a **separate** page (~498 rows) with broken markup (missing `</td>`
    after email) — not an alias/redirect. Probe 2026-10-01 cited publication; implementer verified
    both on 2026-12-11 and chose the awarded-contracts leaf for reliable column mapping.
  - Cap (`max_rows`); fixture ≥2 rows; idempotent upsert on `ocid`.
  - Load with `identity="ocp"` so live rows converge with OCP archive (same `ocid` /
    `ocds_award_id` rules as §3.1 of spec 0041).
  - CLI / make target (`portal-load-osun` or shared `--source osun`).
  - Add or correct seed catalog leaf for the live HTML URL (OCP bulk URL remains a separate
    approved source).
- **Out of scope**
  - Other Osun pages (laws, tenders-only).
  - Full #239 kit in this PR (may share helpers with Anambra #189 / `html_portal.py`).
  - OCP bulk download itself (already 0041).
  - Published claims.

## 3. Design

```text
scrapling fetch Osun awards HTML → archive document
  → osun_html_to_ocds_package(max_rows)
  → create_extraction(payload=package)
  → normalize_ocds_document → load_normalized_release(identity="ocp")
```

### Convergence with OCP archive (mandatory)

Per `specs/0041-ocp-state-bulk-awards.md` §3.1:

- Emit the same `ocid` the registry file uses for the same contract.
- Emit non-null `ocds_award_id` (portal award id when present; else `{ocid}:award:0` for a
  single-award HTML row).
- Pass `identity="ocp"`; null-never-erases; live beats archive on conflicting non-null fields.

### Expected columns (probe evidence)

| Field | Notes |
| --- | --- |
| OCDS identifier | Upsert / converge key |
| Procuring entity / ministry | Buyer |
| Project title | Tender title |
| Contractor | Supplier |
| Contract price / amount | Naira; null if missing — **never invent** |
| Award date | ISO when parseable |

Detail links observed as `/do_award_contract_details.php?id=<ocid>` — out of scope for v1 unless
needed to recover a missing field; table row is enough when amount + ocid present.

Reuse shared naira/OCID/table helpers; header-based or Osun-specific column map (do not assume
Ekiti indices).

## 4. Data contracts / schemas

- Same OCDS package → normalize → load path as Ekiti/Anambra, **except** `identity="ocp"`.
- Provenance edges required on every loaded row.
- Seed: live HTML leaf + existing OCP bulk leaf coexist.

## 5. Acceptance criteria (testable)

- [x] Fixture HTML (no live network in unit tests) yields ≥2 OCIDs → tenders/awards loaded.
- [x] Re-load idempotent on `ocid`; no duplicate tenders.
- [x] Load uses `identity="ocp"`; fixture or unit asserts award lookup key does not double-count
      when supplier string drifts (align with 0041 tests).
- [x] Amounts never invented; unparseable → null.
- [x] Catalog seeds the live HTML awards leaf URL.
- [x] CLI/make target documented; column map versioned in code.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| URL alias confusion (`award_publication.php` vs `awarded_contracts.php`) | Not aliases; seed + README record `awarded_contracts.php` as the live HTML leaf |
| Double-count vs OCP archive | Mandatory `identity="ocp"` + shared `ocid` / `ocds_award_id` |
| Layout drift | Fixture from probe shape; `method_version` |

## 7. Open questions

None blocking. Ebonyi live HTML (#199) follows the same OCP-identity pattern next; Benue (#191)
stays later (amounts absent — null only).
