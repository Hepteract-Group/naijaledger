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
| Delta | List `https://www.contracts.deltappc.dl.gov.ng/projects` → **HTTP 200** (~102 KB), filter **All projects (508)**, 12 `project-card`s per page, Laravel encrypted `/projects/eyJ…` links. Detail URLs from that list → **HTTP 403**. Earlier same-day flaps: empty `Index of /` and a 403 on the list host — treat as flaky. October sample had open detail pages; **details are what fail now**, not the list. | No — leave #204 open. List alone is not enough for award rows (contract sum / contractor live on detail). Do not invent a list-only loader in this slice. |
| Imo | `https://bpppi.imostate.gov.ng/Content/Procurement?handler=View_OCDS` HTTP 200 shell; no OCID / naira award table in static HTML | No |
| Kaduna | `https://www.ocds.kdsg.gov.ng/Projects` HTTP 200 SPA shell (~58 KB); no OCID/naira cards in HTML; historical `GetProjects` / project API failures still apply | No |
| Kano | Sample PDF still fetchable (`…/PRIMARY-HEALTHCARE-OCDS-CONTRACT-AWARD-INFORMATION-2ND-QUARTER-2025.pdf`); **no** verified catalog index of open award rows | No |
| Katsina | `https://bpp.katsinastate.gov.ng/` Next.js shell (~10 KB); no award rows | No |
| Nasarawa | `https://bpp.nasarawastate.gov.ng/` HTTP 500 | No |
| Ondo | `https://bpp.on.gov.ng/wp-json/wp/v2/media?search=Contract-Awards` still **200** with CSV/PDF award files (e.g. Health April 2026 PDF + 2020–2022 CSVs). Live OCDS host still not used. | No **new** loader here — keep existing #201 |
| Yobe | `https://bpp.egov.yb.gov.ng/` home 200; linked `reports.aspx?id=*` 200 with **0** naira/OCID/table signals | No |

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

- Re-probe before writing a loader: Delta’s **list** returned in December (508 cards) while **detail** URLs 403. An earlier same-day empty index / list 403 was a flap — do not freeze that as “leaf died”.
- SPA shells that return HTTP 200 are not award leaves. Need OCID/naira/contractor rows (or a working JSON child API), or for Delta a detail page that still answers.
- Ondo’s WordPress media award files remain a real leaf under #201; absence of a loader in *this* slice is intentional scope, not “no data”.

## Follow-ups (not this slice)

- #201 — Ondo CSV/PDF loader when picked
- #204 — Delta stays open while detail pages 403; list-only scope is a separate product decision
- #200 — Ogun, still licence-gated
