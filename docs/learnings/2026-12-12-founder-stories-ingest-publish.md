# Founder Stories ingest and publish request

- **Date**: 2026-12-12 (Europe/London)
- **Issue**: [#313](https://github.com/Hepteract-Group/naijaledger/issues/313)
- **Request**: Founder request dated 2026-12-12. Ingest Punch, Vanguard, NASS Senate, and NASS House. Show published Stories. Keep the human `review_decisions` gate. Do not invent. Cite and link. Amounts stay citations.

## Founder request record

On 2026-12-12 the founder asked for live ingest of the Stories enhancers already on `main`, paced fetches, published Stories after the existing human gate, and removal of public “demo” wording. This note records that request. Publication still requires `approve_publish` from a reviewer that is not `agent:` or `system:`. The recorded reviewer for stories that pass the structural gate is `human:founder-2026-12-12`.

## Gate used

A pending story may be approved only when all of these hold:

- `document_id`, `fetch_record_id`, and `outbound_url` are present
- narrative citations use `document_id` and the public outbound URL
- lede is non-empty
- amounts from the article or NASS PDF are not written to tenders, awards, budget_lines, or payments

Stories that fail stay unpublished.

## Ingest results (local `naijaledger_demo`)

Pacing: Punch, then Vanguard after a delay, then Senate, then House after 12 seconds.

| Source | Fetch | Enhancer | Published story |
| --- | --- | --- | --- |
| Punch RSS + article | RSS 200; article 200 | 1, `metadata_only` | [NELFUND dismisses political influence claims in student loan approvals](https://punchng.com/nelfund-dismisses-political-influence-claims-in-student-loan-approvals/) |
| Vanguard RSS + article | RSS 200; article HTTP 403 | 0. No row invented | none |
| Senate PDF 11040 | 200 | 1, `excerpt` | Senate — VOTES AND PROCEEDINGS |
| House PDF 11165 | 200 | 1, `excerpt` | House of Representatives — HOUSE OF REPRESENTATIVES FEDERAL REPUBLIC OF NIGERIA ORDER PAPER |

`GET /v1/stories` count after gated publish: **3**.

News CLI now enqueues review after a successful ingest. NASS fetch already enqueued. Neither CLI publishes.

## Vanguard

Vanguard RSS archived. Article HTML at `https://www.vanguardngr.com/2026/12/nelfund-denies-political-influence-in-student-loan-approvals/` returned HTTP 403 (`fetch_records.ok=false`). No enhancer row was invented.
