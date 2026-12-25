# Spec 0053 — NASS Senate/House public loan & budget enhancers

- **Epic / Issue**: E8 / E10.2 / NAI-19 /
  [#253](https://github.com/Hepteract-Group/naijaledger/issues/253)
- **Status**: Implemented (probe 2026-12-12; House leaf pinned)
- **Author**: agent (NAI-29)
- **Needs human decision?**: no — public HTML/PDF only; FOI if leaves close.
  Official host drift is recorded at probe time (implement), not a product fork.
- **Parent contract**: [`0051`](0051-stories-source-enhancer-ingest.md)
- **Brief**: Project `docs/stories-sources-brief.md` (NAI-20 / NAI-19 lane)

## 1. Problem

Stories enhancers need legislative context for loans and budgets. No National
Assembly leaves sit on the enhancer path today. Consumers cannot see cited
Senate/House approval records next to finance trails.

## 2. Scope & non-scope

- **In scope**
  - Seed separate `source_id`s for **Senate** and **House** enhancer capture on
    the official public host.
  - Archive-first fetch of **cited** public HTML/PDF leaves for loan and budget
    approvals / related press.
  - Extract title, published_at (when present), lede/summary fields; PDF via
    existing PeaDF/Docling path with page/region provenance (0009) on the
    `documents` row linked from `enhancer_documents.document_id`.
  - `chamber` = `senate` | `house`; **story** `category` = `loan` | `budget` (or
    `oversight` when clearly a hearing without an approval figure).
  - Path into 0051 enhancer → review → stories.
- **Out of scope**
  - Member portals behind login; email scrape; paywalled hansard dumps.
  - Treating NASS-reported amounts as canonical finance rows (cite only).
  - Inventing vote counts, tallies, or loan totals when the artifact omits them.
  - Budget Office appropriation PDFs as NASS chamber sources (separate federal
    budget workstream — may cross-link later, not this ticket).
  - Using `sources.category='budget'` for these enhancer seeds (finance SoT
    label — see §4).

## 3. Design

### 3.1 Cited public leaves (probe 2026-12-11)

Official portal: https://nass.gov.ng/ (National Assembly of the Federal Republic
of Nigeria — public HTML).

| Artifact | Chamber | Story category hint | Cited URL | Notes |
| --- | --- | --- | --- | --- |
| Senate Votes & Proceedings PDF — external borrowing approval (15 Dec 2021 session materials) | senate | loan | https://nass.gov.ng/documents/download/11040 | Public document download; contains committee report / approved borrowing schedule text |
| NASS news — Senate approves external borrowing request | senate | loan | https://nass.gov.ng/news/item/1594 | Public press/news HTML summarizing the same approval |
| Portal home / legislation entry | both | — | https://nass.gov.ng/ | Host allowlist + discovery of Order Papers, Votes & Proceedings, Hansard, Bills Tracker (follow only public links) |

**House leaf (probe 2026-12-12):** public Order Papers gallery
`https://nass.gov.ng/documents/order_papers` loads
`https://nass.gov.ng/documents/order_paper_track/`. Tracker row
`ORDER PAPER - 21ST NOV., 2024` is labeled `House of Representatives` and
downloads as `https://nass.gov.ng/documents/download/11165`. The PDF cover
reads House of Representatives, Order Paper, Thursday, 21 November 2024, and
lists a Committee on Aids, Loans and Debt Management borrowing item. House
Votes gallery `https://nass.gov.ng/documents/votes_and_proceedings` is also
public; its tracker’s newest House Votes row on this probe was
`https://nass.gov.ng/documents/download/11002` (18 March 2020). That Votes PDF
is reachable and is not the loan seed. Probe note:
`docs/learnings/2026-12-12-nass-loan-budget-probe.md`. FOI was not required.

Do **not** invent document IDs. The House URL above was read from the public
tracker, then downloaded.

### 3.2 Pipeline

```text
seed source (nass-senate | nass-house) approved
  → URL guard (0051 SSRF rules) on leaf + every redirect
  → fetch allowlisted nass.gov.ng URL
  → archive + fetch_records + documents dedup
  → a later fetch of the same source URL whose archived SHA-256 matches any
     prior enhancer for that URL reuses that enhancer and skips extract. If
     that enhancer's latest story review is still pending, that pending review
     is reused. If the latest review is already decided (`approve_publish`,
     `reject`, or `needs_more_evidence`), the refetch does not insert a new
     pending review. A later fetch of bytes that match no prior enhancer for
     that URL extracts, then inserts a new enhancer and a new pending review.
  → if PDF: Pass-1 extract (0009) with page/region provenance_edges on documents
     if HTML news: title/date/lede extract (same shape as 0052 news extract)
  → enhancer_documents (0051) document_id NOT NULL + chamber + story category + outbound_url
  → text_policy:
        official public record → prefer excerpt of non-copyright-risk headings
          / resolution lines when short (≤ EXCERPT_MAX_CHARS); else paraphrase|metadata_only + link
  → narrative draft cites document_id / page — never unverifiable totals
```

### 3.3 Extract rules

| Field | Rule |
| --- | --- |
| title | Document heading or news headline |
| published_at | **Only** a date printed in the document body / cover, or the news byline. Ignore PDF `/CreationDate`, filesystem mtime, and fetch time. If the page gives a calendar date with no time, store that civil date at **12:00 Africa/Lagos** as TIMESTAMPTZ (document this choice in code). Else null — never invent |
| chamber | `senate` or `house` from `source_id` / labeled artifact |
| category | Story enum `loan` or `budget` from leaf purpose; `oversight` only when clearly neither |
| summary / excerpt | Cite what the record states; **blank** amount/vote fields when not on the page; caps per 0051 |
| outbound_url | The public nass.gov.ng URL fetched |

**Fixture date rule:** the cited Votes PDF (`documents/download/11040`) must yield
`published_at` date **2021-12-15** (cover: Wednesday, 15 December 2021), **not**
the file `/CreationDate` of 2022-01-17.

When the PDF states a dollar total, the **enhancer summary may paraphrase with
citation** (“Senate record states …”) but must not insert that figure into
`awards` / `budget_lines` / loan ledgers as a normalized fact in this ticket.

### 3.4 Provenance

- Every enhancer row requires `fetch_record_id`, non-null `document_id`, and
  `outbound_url`.
- PDF blocks: `provenance_edges` with page (+ bbox/region when available) on the
  `documents` row.
- HTML news: archive hash sufficient; optional CSS-selector region later.

## 4. Data contracts / schemas

Reuse 0051 `enhancer_documents`. Seed sketch:

```python
# sources.category MUST be "other" — never "budget" (Budget Office / finance SoT).
# jurisdiction="federal" = nationwide bucket only.
SourceSeed(name="NASS Senate (Stories enhancer — loans/budgets)",
           url="https://nass.gov.ng/documents/download/11040",
           jurisdiction="federal", category="other",
           fetch_method="http", format="pdf", …)
SourceSeed(name="NASS House (Stories enhancer — loans/budgets)",
           url="https://nass.gov.ng/documents/download/11165",
           jurisdiction="federal", category="other",
           fetch_method="http", format="pdf", …)
```

Allowlist: `nass.gov.ng` and `www.nass.gov.ng` if redirects require it.

Live fetch uses the 0051 per-hop redirect guard. The 2026-12-12 founder
decision is recorded in `docs/licences/nass-loan-budget.md`. That note
records the observed copyright line and that no reuse-licence phrase was
found. Seed apply approves these two rows for Stories enhancer ingest.
Generic `static_fetch_source` is not the NASS path. The fetch job calls
the NASS enhancer ingest and enqueues review. Public stories still need a
human `review_decisions` approval. Reported amounts stay citations.

```python
def extract_nass_news_html(html: bytes, *, outbound_url: str) -> NassNewsExtract: ...
def extract_nass_votes_pdf(pdf_bytes: bytes, *, outbound_url: str) -> NassRecordExtract: ...
def ingest_nass_enhancer_leaf(...) -> EnhancerIngestResult: ...
```

## 5. Acceptance criteria (testable)

- [ ] Spec cites ≥1 concrete Senate public loan/budget artifact URL (done above)
      and states House probe-or-FOI rule without inventing a fake House URL.
- [ ] Seed includes distinct Senate + House enhancer sources with
      `category="other"` (House may start as portal discovery leaf).
- [ ] Fixture PDF or HTML (no live network) → enhancer row with `chamber`,
      story `category`, `outbound_url`, `fetch_record_id`, non-null `document_id`;
      PDF path records page-level provenance on `documents` when PeaDF/Docling runs.
- [ ] Votes PDF fixture yields `published_at` on **2021-12-15** (Africa/Lagos noon
      encoding OK); asserting against 2022-01-17 (CreationDate) fails the test.
- [ ] Missing vote count / amount in fixture → null/omitted fields (assert no
      fabricated numbers in `raw_extract` required amount fields).
- [ ] Enhancer path does not call `load_normalized_release` / budget-line loaders
      for these artifacts in v0.
- [ ] Documented hook from enhancer → `enqueue_narrative_for_review` /
      `approve_publish` / `stories` per 0051 (including `PublicStory.category`).
- [ ] Same source URL plus same archived bytes after a decided review does not
      insert a new pending review. Bytes that match no prior enhancer for that
      URL still open a new enhancer and a new pending review. Pending rows do
      not stack while one review is open.
- [ ] Same-hash reuse compares the archived SHA-256 before extract and does not
      append another extraction for that document.
- [ ] Same-hash reuse matches any prior enhancer for that source URL, not only
      the latest row. After bytes A, then B, then A again, the third fetch
      reuses the enhancer whose document sha256 matches A.
- [ ] SSRF: non-allowlisted host / localhost / `file:` rejected before archive
      (shared 0051 guard).

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Host / path drift on nass.gov.ng | Re-probe at implement; update seed + learnings note |
| House leaves opaque / login-gated | FOI/access draft; no credential stuffing |
| Large PDFs | Archive full object; extract only needed pages for summary |
| Treating schedule tables as ledger truth | Cite-only rule; finance load out of scope; `sources.category=other` |
| Wrong published_at from PDF metadata | Printed/cover date only; fixture locks 2021-12-15 |

## 7. Open questions

- Stable House loan/budget document URL — resolved 2026-12-12 as
  `https://nass.gov.ng/documents/download/11165`. FOI draft not opened.
- Whether Budget Office appropriation acts should be cross-linked as related
  enhancers later — out of scope here; do not mix into NASS `source_id`s.
