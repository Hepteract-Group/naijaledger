# Spec 0052 — Punch + Vanguard public leaf seed + archive extract

- **Epic / Issue**: E8 / E10.2 / [#252](https://github.com/Hepteract-Group/naijaledger/issues/252)
- **Status**: Draft
- **Author**: agent (NAI-29)
- **Needs human decision?**: no — outlet order closed (Punch + Vanguard). Exact ToS
  wording is documented at implement; escalate `needs-human` only if a legal block
  appears (not for routine probe).
- **Parent contract**: [`0051`](0051-stories-source-enhancer-ingest.md)
- **Brief**: Project `docs/stories-sources-brief.md` (NAI-20)

## 1. Problem

Stories enhancers need real news provenance. No Punch/Vanguard rows exist in the
seed catalog today. Without allowlisted RSS/section leaves and an archive→extract
path, the parent enhancer contract (0051) cannot produce a cited news story.

## 2. Scope & non-scope

- **In scope**
  - Seed `sources` entries for Punch and Vanguard (separate `source_id`s).
  - Document concrete **discovery** leaves (RSS / topic indexes) cited below.
  - Archive-first fetch of a leaf URL → extract title, published_at, lede,
    authors (optional), outbound article URL.
  - Default text policy: `metadata_only` or `paraphrase` until outlet ToS is
    recorded as allowing a short excerpt; **never** dump full body by default.
  - Fixture-based unit tests (no live network in CI).
  - Optional one lawful live fetch on the Mac operator machine.
- **Out of scope**
  - Paywall / e-paper bypass (`epaper.punchng.com` is out).
  - Other outlets (Premium Times, Daily Trust, The Cable) — later wave.
  - Auto-publish; paraphrase LLM job (#255) beyond a hook for `summary`.
  - Writing news amounts into finance/OCDS tables.
  - Soft cross-outlet matching in v0 (0051 defers `also_reported_by`).

## 3. Design

### 3.1 Cited discovery leaves (probe 2026-12-11)

| Outlet | Role | Cited public URL |
| --- | --- | --- |
| Punch | RSS index | https://rss.punchng.com/ |
| Punch | Latest-news feed | https://rss.punchng.com/v1/category/latest_news |
| Punch | Business feed (budget/procurement-heavy) | https://rss.punchng.com/v1/category/business |
| Punch | Politics feed | https://rss.punchng.com/v1/category/politics |
| Punch | Site home (host allowlist) | https://punchng.com/ |
| Vanguard | Site feed | https://www.vanguardngr.com/feed/ |
| Vanguard | Top-stories feed (directory listing) | https://www.vanguardngr.com/category/top-stories/feed/ |
| Vanguard | Site home | https://www.vanguardngr.com/ |

**Article leaf selection (implement):** from an archived RSS item, take the item
`link` only when host is allowlisted (`punchng.com` / `vanguardngr.com`). Do
**not** invent article URLs in this spec. Prefer items whose title/description
match budget, loan, procurement, or oversight keywords for the first published
enhancer; any public item is valid for the fixture extract test.

### 3.2 Pipeline

```text
seed source (punch|vanguard) approved
  → URL guard (0051 SSRF rules) on discovery URL + every redirect
  → fetch RSS or section HTML (allowlisted host)
  → archive + fetch_records + documents
  → pick item link → URL guard again → fetch article HTML → archive + documents
  → extract {title, published_at?, authors?, lede≤EXCERPT_MAX_CHARS}
  → enhancer_documents (0051) with document_id NOT NULL + outbound_url=article link
  → text_policy=metadata_only|paraphrase (excerpt only after ToS note lands)
```

### 3.3 Extract fields

| Field | Rule |
| --- | --- |
| title | From `<title>` / og:title / RSS title — required |
| published_at | From visible time/meta/RSS `pubDate` when parseable; else null — never invent |
| authors | Byline if present; else null |
| lede | First paragraph or meta description, **truncated to `EXCERPT_MAX_CHARS`**; else null |
| outbound_url | Canonical article URL (required) |
| excerpt | Only if ToS note allows; ≤ `EXCERPT_MAX_CHARS` from 0051 |
| summary | Human or #255 paraphrase when excerpt disallowed |

**Never invent** quotes, amounts, or dates. If the page is soft-404/paywall HTML,
mark fetch failed / skip enhancer insert — do not fabricate content.

### 3.4 ToS posture (v0)

| Outlet | v0 posture | Doc location at implement |
| --- | --- | --- |
| Punch | Assume verbatim full-text **not** cleared → `paraphrase` or `metadata_only` + link | `docs/learnings/` or `docs/licences/` note with URL + date |
| Vanguard | Same default | Same |

Update posture to allow `excerpt` only when a dated ToS/licence note in-repo
explicitly supports it. Prefer cite/link over republication.

### 3.5 Cross-outlet

Deferred to a later spec (0051 §3.5). Do not write `also_reported_by` in v0.

## 4. Data contracts / schemas

Reuse `enhancer_documents` + ingest functions from 0051.

Seed sketch (illustrative; ids allocated at implement):

```python
# sources.category MUST be "other" — not budget/procurement (finance SoT labels).
# jurisdiction="federal" = nationwide bucket only; not a finance source of record.
# format="html" for RSS (0001 has no rss enum value).
SourceSeed(name="Punch Newspapers (Stories enhancer)",
           url="https://rss.punchng.com/v1/category/latest_news",
           jurisdiction="federal", region=None, category="other",
           fetch_method="manual", format="html", expected_cadence=None, …)
SourceSeed(name="Vanguard Newspapers (Stories enhancer)",
           url="https://www.vanguardngr.com/feed/",
           jurisdiction="federal", region=None, category="other",
           fetch_method="manual", format="html", expected_cadence=None, …)

`fetch_method="manual"` and unset cadence keep these rows off `make fetch-sources`
and `enqueue_due_fetch_jobs`. Those walkers follow redirects with no outlet
allowlist. The news CLI fetches with the 0051 hop guard.
```

Host allowlist helpers must include `rss.punchng.com`, `punchng.com`,
`www.vanguardngr.com`, `vanguardngr.com`.

```python
def extract_news_article_html(html: bytes, *, outbound_url: str) -> NewsArticleExtract: ...
def ingest_punch_or_vanguard_article(...) -> EnhancerIngestResult: ...  # thin wrapper on 0051
```

## 5. Acceptance criteria (testable)

- [ ] Seed catalog includes Punch + Vanguard enhancer sources with
      `category="other"` pointing at cited discovery URLs above (or a superseding
      URL recorded in the implement PR learnings note with probe date). Seeds use
      `fetch_method="manual"` and null cadence so generic HTTP fetch and due-job
      enqueue do not walk them.
- [ ] Fixture RSS + fixture article HTML (no network) → enhancer row with
      non-empty `title`, `outbound_url`, non-null `document_id`, matching
      `fetch_records.sha256` / archive key.
- [ ] Unparseable date → `published_at` null (not a guessed date).
- [ ] Default path does **not** store full article body; `text_policy` is
      `metadata_only` or `paraphrase` unless ToS note enables `excerpt`; `lede`
      ≤ `EXCERPT_MAX_CHARS`.
- [ ] Fixture with a long body + an amount present only in that body: amount and
      full body absent from `lede` / `excerpt` / `summary` / published steps
      under default policy.
- [ ] Amounts appearing in fixture HTML are not inserted into tenders/awards/
      budget_lines.
- [ ] SSRF fixtures (skipped, no archive): RSS item link to `example.com`;
      `http://127.0.0.1/…`; link-local (`169.254.0.1`); `file:///tmp/x`; and a
      redirect chain that leaves the allowlisted host.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| RSS markup drift | Fixture pins parser; live probe note on failure |
| Soft paywall HTML | Detect login/subscribe walls; skip; no bypass |
| Copyright | Paraphrase + mandatory link; lede/excerpt caps; human gate before publish |
| Keyword filter too narrow | Fixture test uses any article; keyword filter only for operator “first story” pick |

## 7. Open questions

- Exact ToS for excerpt length — resolve in implement PR docs; escalate only if
  counsel/founder marks a legal block.
- Whether business vs politics RSS is the better default seed — implementer picks
  one cited feed above and notes it; both remain allowlisted.
  **Implement note (2026-12-12):** Punch business RSS returned 0 items. Seed URL
  is `https://rss.punchng.com/v1/category/latest_news`. Vanguard seed stays
  `https://www.vanguardngr.com/feed/`. See `docs/learnings/2026-12-12-punch-vanguard-news-enhancers.md`.
