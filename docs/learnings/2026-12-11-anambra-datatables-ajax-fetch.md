# 2026-12-11 — Anambra awarded_contracts DataTables / AJAX fetch

Learning from #246. Valid as of 2026-12-11 (Europe/London); re-probe before changing the
strategy.

## What the portal does

| URL | Role |
| --- | --- |
| `https://eprocure.bpp.an.gov.ng/awarded_contracts.php` | Catalog leaf. Empty `<tbody>`; DataTables `serverSide` XHR. |
| Relative `admin/api/api-request.php` (inline `API_URL`) | **Broken** — HTTP 404 on this host. |
| `https://eprocure.bpp.an.gov.ng/api/api-request.php` | Real API. `POST` with `act=AwardContract.fetchAwardedContracts`. |
| `https://eprocure.bpp.an.gov.ng/award_publication.php` | Public static awards HTML (~239 distinct OCIDs). Malformed tags + nested bidder table. |

## Probe results

- GET awards page: HTTP 200, sets `PHPSESSID`, empty tbody.
- POST `/api/api-request.php` with session + DataTables form fields: HTTP 403
  `Unauthorized request. Invalid access code.`
- Playwright render: hits `admin/api/...` → 404. Route-rewrite to `/api/...` → same 403.
  No access code is present in public HTML/JS. Do **not** credential-stuff `admin/login.php`.
- Excel/PDF export acts on the same API and need the same access code.
- `award_publication.php`: HTTP 200, server-rendered rows with `CONTRACT REF NO.` (OCID),
  `CONTRACT PRICE`, `SUCCESSFUL BIDDER`, `DATE OF AWARD`. Same portal family as the #189
  fixture source of truth for amounts.

## Durable fetch path (ops)

`make portal-load-anambra` / `naijaledger-portal-load --source anambra`:

1. Try DataTables API (correct `/api/` path). On success, render awarded_contracts-shaped
   HTML for `anambra_html_to_ocds_package`.
2. Else reshape `award_publication.php` into that HTML shape (published fields only).
3. Archive via existing fetch → document → `anambra-html-table` adapter. No second parser.

Mac ops: Playwright Chromium is optional for this path (HTTP client is enough). A portal-issued
access code still needs an explicit, ToS-scoped send path in `try_fetch_datatables_payload`
(header/form field) — the current POST does not attach one, so the API branch only runs if the
server stops requiring a code or that send path is added.

## Lawful / ToS

Public awards pages only. No login brute-force, no invented OCIDs/amounts. Bail rather than
guess when CONTRACT PRICE is missing.
