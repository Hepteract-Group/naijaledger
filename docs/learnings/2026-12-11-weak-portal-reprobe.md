# 2026-12-11 — Weak portal re-probe (no leaf → no loader)

Coverage pass after Adamawa #190 / PR #300. Rule: **do not invent a loader without a verified, lawful award leaf.** This note closes that slice for NAI-50.

Probe timezone: Europe/London. Hosts fetched with a plain HTTP client (no browser binary).

## Outcome

| Result | Count |
| --- | ---: |
| New loaders shipped this slice | **0** |
| Adamawa (separate story) | landed — see below |

## Per-state (Delta → Yobe)

| State | Observed this pass | Loader? |
| --- | --- | --- |
| Delta | `contracts.deltappc.dl.gov.ng/projects` → **HTTP 403** (earlier same day: empty `Index of /`). October 2026 leaf is gone. | No — leave #204 open; needs a restored public leaf before spec/build |
| Imo | Portal shell HTTP 200; no OCID / naira award table in static HTML | No |
| Kaduna | `ocds.kdsg.gov.ng/Projects` HTTP 200 SPA shell (~58 KB); no OCID/naira cards in HTML; historical `GetProjects` / project API failures still apply | No |
| Kano | No catalog index of open award rows; prior single PDF path not a repeatable leaf | No |
| Katsina | Next.js shell (~10 KB); no award rows | No |
| Nasarawa | BPP endpoint HTTP 500 | No |
| Ondo | `bpp.on.gov.ng` WP media `search=Contract-Awards` still **200** with CSV/PDF award files (e.g. Health April 2026 PDF + 2020–2022 CSVs). Live OCDS host still not used. | No **new** loader here — keep existing #201 |
| Yobe | Home 200; `reports.aspx?id=*` 200 with **0** naira/OCID/table signals | No |

Ogun stayed out of scope (licence hold on #200).

## Adamawa confirmation (main tip)

On `main` at `2a0b82c` (merge of #300), local-run demo DB `naijaledger_demo`:

| Metric | Count |
| --- | ---: |
| Tenders `ocid LIKE 'ocds-adamawa%'` | **659** |
| Awards | **0** (list has no contractor; detail enrich out of scope for v1) |
| `value_amount = 0` | 77 |
| `value_amount > 0` | 451 |
| `value_amount` null | 131 |

Source row present: Adamawa State Open Contracting Portal → `https://ocdsbpp.adamawastate.gov.ng/projects`.

## What we learned

- A leaf verified in October can die by December (Delta 433-project site → 403 / empty index). Re-probe before writing a loader.
- SPA shells that return HTTP 200 are not award leaves. Need OCID/naira/contractor rows (or a working JSON child API).
- Ondo’s WordPress media award files remain a real leaf under #201; absence of a loader in *this* slice is intentional scope, not “no data”.

## Follow-ups (not this slice)

- #201 — Ondo CSV/PDF loader when picked
- #204 — Delta only after the public projects leaf returns
- #200 — Ogun, still licence-gated
