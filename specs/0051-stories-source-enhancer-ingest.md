# Spec 0051 — Stories source-enhancer ingest + provenance

- **Epic / Issue**: E8 / E10.2 / [#251](https://github.com/Hepteract-Group/naijaledger/issues/251)
- **Status**: Draft
- **Author**: agent (NAI-29)
- **Needs human decision?**: no — product direction closed in Project brief
  `docs/stories-sources-brief.md` (NAI-20 / v0.2b). Provider key for automated
  paraphrase remains `needs-info` on [#255](https://github.com/Hepteract-Group/naijaledger/issues/255)
  only; human-written summary is OK until then.
- **Related**: [#252](https://github.com/Hepteract-Group/naijaledger/issues/252) news leaves
  (`0052`), [#253](https://github.com/Hepteract-Group/naijaledger/issues/253) NASS
  (`0053`), [#254](https://github.com/Hepteract-Group/naijaledger/issues/254) categories +
  publish wiring, [#255](https://github.com/Hepteract-Group/naijaledger/issues/255)
  paraphrase job, [`0038`](0038-stories-read-api.md), [`0022`](0022-review-decisions.md),
  [`0021`](0021-narrative-verification-agents.md), [`0003`](0003-fetch-records-static-fetch.md)

## 1. Problem

`GET /v1/stories` (spec 0038) is live but empty → web Stories stays in DEMO.
Founder direction (Project prefs + brief): treat **credible Nigerian news** and
**National Assembly public loan/budget records** as **source enhancers** — cited
context around money trails — not a second finance ledger and not a pivot off
procurement coverage.

We need a single ingest contract: allowlisted leaves → archive-first fetch →
extract → optional paraphrase → human `review_decisions` → `stories` row. Without
it, outlet-specific loaders (#252/#253) and publish wiring (#254) have no shared
schema or provenance rules.

Derives from `SYSTEM_DESIGN.md` progressive disclosure (headline → narrative →
explore → raw source) and AGENTS.md P2/P3 (provenance always; AI proposes,
humans dispose for published claims).

## 2. Scope & non-scope

- **In scope**
  - Shared **enhancer document** contract (fields, categories, text policy).
  - Allowlist + archive-first fetch via existing `sources` / `fetch_records` /
    WORM path (0001, 0003, 0002).
  - Extract: title, published_at, authors (optional), lede, outbound URL,
    optional short excerpt **or** paraphrase summary.
  - Soft **cross-outlet** edge when ≥2 independent outlets cover the same event
    window (never “verified true”).
  - Category enum on enhancer + published story.
  - Wire into existing `enqueue_narrative_for_review` → `approve_publish` →
    `stories` (0038 / 0022). Reuse narrative/verification agents (0021); do not
    rebuild E8.
  - Testable ACs for **one news article path** and **one NASS artifact path**
    (concrete leaves live in 0052 / 0053).
- **Out of scope**
  - Auto-publish without human gate.
  - Treating news/NASS amounts as canonical OCDS / finance facts.
  - Paywall bypass, login scrape, ToS-hostile mirrors.
  - Full editorial CMS (#102).
  - Election module / observer capture.
  - Verified social (X) — later wave after news leaf path works.
  - Replacing multi-state finance loaders / demo-load DX.

## 3. Design

### 3.1 Pipeline

```text
allowlisted source leaf (sources.status=approved)
  → scrapling/http fetch + WORM archive + fetch_records   # 0003/0004
  → documents dedup (0007) when applicable
  → extract enhancer fields (title, date, lede, …)
  → text policy:
        ToS allows short excerpt → store excerpt ≤ EXCERPT_MAX_CHARS + link + archive hash
        verbatim blocked / unclear → paraphrase|human_summary + mandatory outbound link
        paywall / closed → stop; FOI/access draft; do not bypass
  → enhancer_documents row (+ optional also_reported_by edges)
  → Narrative draft with cited claims only (0021) + meta.narrative (0038)
  → Verification agent (structural citations)
  → enqueue_narrative_for_review
  → human approve_publish
  → stories row → GET /v1/stories*
```

### 3.2 Hard rules

| Rule | Behaviour |
| --- | --- |
| Never invent | Missing amount, vote count, quote, or date → null/omit; never fabricate |
| Cite + link | Every public enhancer story step that relies on an outlet must carry outbound URL + archive/fetch provenance |
| News ≠ ledger | Enhancer text may *mention* reported figures with citation; normalize/load into finance tables only from approved finance sources |
| Human gate | No `approve_publish` from `agent:` / `system:` reviewers (0022) |
| SSRF | Allowlisted hosts only; shared URL policy blocks localhost/link-local/file |

### 3.3 Categories (v0 enum)

Exact set for [#254](https://github.com/Hepteract-Group/naijaledger/issues/254):

| Value | Use when |
| --- | --- |
| `budget` | Appropriation / budget votes, bills, committee budget reports |
| `loan` | External borrowing / loan approvals, debt resolutions |
| `procurement` | Contract award / tender scandal or oversight coverage |
| `oversight` | Hearings, probes, PAC-style scrutiny not solely budget/loan |

A row may carry **one primary** category in v0 (`category`). Multi-tag is a follow-up.

### 3.4 Paraphrase vs excerpt

| Case | Store | `text_policy` |
| --- | --- | --- |
| Licence/ToS allows short excerpt | `excerpt` ≤ 400 chars (configurable const) | `excerpt` |
| Verbatim blocked or unclear | `summary` (human or LLM) + outbound link required | `paraphrase` |
| No body recoverable, title+lede only | title + lede + link | `metadata_only` |

Automated paraphrase job (#255): reads `LLM_API_KEY` from env; skip cleanly if
absent; store `summary_model` + `summary_model_version` when used. Until keyed,
operators may set `summary` in review meta by hand.

### 3.5 Cross-outlet (soft)

When Punch and Vanguard (or news + NASS press) share the same
`event_fingerprint` (normalized title tokens + ±3 day window, or shared OCID /
bill id when present), store `also_reported_by: list[enhancer_id]` — **never**
auto-label “verified” or “true.”

## 4. Data contracts / schemas

### 4.1 Table `enhancer_documents` (new)

| Column | Type | Notes |
| --- | --- | --- |
| id | UUID PK | |
| source_id | UUID FK → sources | Allowlisted outlet / NASS body |
| fetch_record_id | UUID FK → fetch_records | Required on successful ingest |
| document_id | UUID NULL FK → documents | When deduped archive exists |
| outbound_url | TEXT NOT NULL | Canonical public URL (cite/link) |
| title | TEXT NOT NULL | |
| published_at | TIMESTAMPTZ NULL | Null if unknown — never invent |
| authors | JSONB NULL | `string[]` when present |
| lede | TEXT NULL | |
| excerpt | TEXT NULL | Only when `text_policy=excerpt` |
| summary | TEXT NULL | Paraphrase or human summary |
| text_policy | TEXT NOT NULL | `excerpt` \| `paraphrase` \| `metadata_only` |
| category | TEXT NOT NULL | `budget` \| `loan` \| `procurement` \| `oversight` |
| chamber | TEXT NULL | `senate` \| `house` \| null (news) |
| event_fingerprint | TEXT NULL | For soft cross-outlet |
| also_reported_by | UUID[] NULL | Soft edges |
| summary_model | TEXT NULL | Set when LLM paraphrase used |
| summary_model_version | TEXT NULL | |
| raw_extract | JSONB NULL | Parser debug; not public |
| created_at, updated_at | TIMESTAMPTZ | |

CHECK: if `text_policy='excerpt'` then `excerpt` IS NOT NULL; if
`text_policy='paraphrase'` then `summary` IS NOT NULL; `outbound_url` always
required.

### 4.2 Source registry

Seed `sources` rows (category may be `other` until enum extension; preferred
labels in seed metadata / name):

| Logical source | Host allowlist (examples) | Detail spec |
| --- | --- | --- |
| Punch | `punchng.com`, `rss.punchng.com` | 0052 |
| Vanguard | `vanguardngr.com` | 0052 |
| NASS Senate | `nass.gov.ng` | 0053 |
| NASS House | `nass.gov.ng` (separate `source_id`) | 0053 |

Do **not** invent `source_category` enum values in v0 migration unless a follow-up
extends 0001; use `other` + clear `name` / seed tags.

### 4.3 Publish path (0038 extension)

`meta.narrative` on enqueue remains the scrolly `NarrativeStory` shape.
Enhancer-backed drafts MUST also set:

```ts
meta.enhancer = {
  enhancer_document_ids: string[]; // UUIDs
  category: "budget" | "loan" | "procurement" | "oversight";
  outbound_links: { label: string; url: string }[];
};
```

On `approve_publish`, materialize `stories` as today. **v0 category on public
API:** add optional `category` column on `stories` (nullable for pre-enhancer
rows) populated from `meta.enhancer.category`. Web index may show chips
([#254](https://github.com/Hepteract-Group/naijaledger/issues/254)).

### 4.4 Functions (signatures)

```python
def ingest_enhancer_leaf(
    connection, *, source_id, url, category, chamber=None, text_policy_hint=None,
    http_client, minio_client, bucket, now,
) -> EnhancerIngestResult: ...
# archive → fetch_record → extract → enhancer_documents insert

def build_enhancer_narrative_draft(
    enhancer: EnhancerDocument, *, summary_override: str | None = None,
) -> dict: ...
# returns meta.narrative + meta.enhancer; claims cite document_id / fetch_record_id

def enqueue_enhancer_for_review(connection, enhancer_id, reviewer_prep_meta) -> ReviewDecision: ...
# wraps enqueue_narrative_for_review; requires outbound link + non-empty summary|excerpt|lede
```

## 5. Acceptance criteria (testable)

- [ ] Migration creates `enhancer_documents` with CHECKs for `text_policy` /
      `category` / required `outbound_url`; reversible.
- [ ] Fixture news HTML (no live network in unit test) → archive + fetch_record
      sha256 → enhancer row with title + outbound_url + category; amounts in body
      are **not** written to finance tables.
- [ ] Fixture NASS HTML or PDF → same path with `chamber` set; missing vote/amount
      fields stay null (never invented).
- [ ] `text_policy=paraphrase` without `summary` fails CHECK / service validation.
- [ ] `build_enhancer_narrative_draft` produces `meta.narrative` +
      `meta.enhancer.outbound_links` non-empty.
- [ ] `approve_publish` with enhancer meta upserts `stories` with `category` set;
      without human reviewer prefix rules still enforced (0022).
- [ ] Spec non-goals documented: no inventing; news ≠ OCDS SoT; no paywall bypass.
- [ ] Concrete leaf URLs live in 0052 (news) and 0053 (NASS); this spec does not
      invent article URLs beyond host allowlists.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Copyright / ToS | Default `paraphrase` or `metadata_only`; short excerpt only when ToS clear; mandatory link |
| Single-outlet “truth” | Soft `also_reported_by` only; never auto-verdict |
| Hallucinated paraphrase | Human gate + verification citations; #255 mocked in unit tests |
| Eng distraction from coverage | Parallel v0.2b milestone; does not block multi-state loaders |
| Schema churn | Keep v0 columns minimal; multi-category later |

## 7. Open questions

- None blocking for this contract.
- [#255](https://github.com/Hepteract-Group/naijaledger/issues/255): which LLM
  provider/key on Mac `.env` — Wale provisions when job lands (`needs-info`).
- Outlet ToS exact text: document per-outlet in implement PRs (#252); escalate
  `needs-human` only if legal block, not for routine probe.
