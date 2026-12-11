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
    WORM path (0001, 0003, 0002) + `documents` dedup (0007) on every successful
    ingest.
  - Extract: title, published_at, authors (optional), lede, outbound URL,
    optional short excerpt **or** paraphrase summary.
  - Category enum on enhancer + published story (`PublicStory.category`).
  - Wire into existing `enqueue_narrative_for_review` → `approve_publish` →
    `stories` (0038 / 0022) via an enhancer wrapper that merges `meta.enhancer`
    and extends `publish_story_from_review` to copy `category`. Reuse
    narrative/verification agents (0021); do not rebuild E8.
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
  - Soft cross-outlet `also_reported_by` matching in v0 (columns reserved null;
    no UI copy that implies corroboration until a later spec defines token rules
    + fixtures).

## 3. Design

### 3.1 Pipeline

```text
allowlisted source leaf (sources.status=approved)
  → URL guard (http/https only; reject localhost/link-local/file;
     host must be on that source’s allowlist; re-check every redirect)
  → scrapling/http fetch + WORM archive + fetch_records   # 0003/0004
  → documents dedup (0007) — required on success
  → extract enhancer fields (title, date, lede, …)
  → text policy:
        ToS allows short excerpt → store excerpt ≤ EXCERPT_MAX_CHARS + link + archive hash
        verbatim blocked / unclear → paraphrase|human_summary + mandatory outbound link
        paywall / closed → stop; FOI/access draft; do not bypass
  → enhancer_documents row (document_id NOT NULL)
  → Narrative draft with cited claims only (0021) + meta.narrative (0038)
  → Verification agent (structural citations → document_id)
  → enqueue_enhancer_for_review (merges meta.enhancer onto review meta)
  → human approve_publish
  → publish_story_from_review copies category + narrative → stories
  → GET /v1/stories* (PublicStory.category optional)
```

### 3.2 Hard rules

| Rule | Behaviour |
| --- | --- |
| Never invent | Missing amount, vote count, quote, or date → null/omit; never fabricate |
| Cite + link | Every public enhancer story step that relies on an outlet must carry outbound URL (`StoryCitation.href`) + `document_id` citation (0021); `fetch_record_id` stays on the enhancer row + `meta.enhancer` |
| News ≠ ledger | Enhancer text may *mention* reported figures with citation; normalize/load into finance tables only from approved finance sources |
| Human gate | No `approve_publish` from `agent:` / `system:` reviewers (0022) |
| SSRF | Enhancer ingest itself rejects non-`http`/`https`, localhost, link-local, `file:`, and any host outside that source’s allowlist — on the initial URL **and every redirect hop** — before `persist_fetch_capture` |

### 3.3 Categories (v0 enum)

Exact set for [#254](https://github.com/Hepteract-Group/naijaledger/issues/254)
(**story/enhancer** category — not `sources.category`):

| Value | Use when |
| --- | --- |
| `budget` | Appropriation / budget votes, bills, committee budget reports |
| `loan` | External borrowing / loan approvals, debt resolutions |
| `procurement` | Contract award / tender scandal or oversight coverage |
| `oversight` | Hearings, probes, PAC-style scrutiny not solely budget/loan |

A row may carry **one primary** category in v0 (`category`). Multi-tag is a follow-up.

### 3.4 Paraphrase vs excerpt

`EXCERPT_MAX_CHARS = 400` (named const in code).

| Case | Store | `text_policy` |
| --- | --- | --- |
| Licence/ToS allows short excerpt | `excerpt` ≤ `EXCERPT_MAX_CHARS` + link + archive hash | `excerpt` |
| Verbatim blocked or unclear | `summary` (human or LLM) + outbound link required | `paraphrase` |
| No body recoverable, title+lede only | title + capped `lede` + link | `metadata_only` |

- `lede` and `excerpt` are **both** capped at `EXCERPT_MAX_CHARS` in the service
  layer (truncate; never store a full first-paragraph dump that exceeds the cap).
- `excerpt` may be non-null **only** when `text_policy='excerpt'` (DB CHECK).
- `raw_extract` is parser debug only — **never** serialized on `/v1/stories*`
  and never copied into `stories.steps` / `lede`.
- Archived full body stays in WORM only; public API does not expose it.

Automated paraphrase job (#255): reads `LLM_API_KEY` from env; skip cleanly if
absent; store `summary_model` + `summary_model_version` when used. Until keyed,
operators may set `summary` in review meta by hand.

### 3.5 Cross-outlet (deferred)

`event_fingerprint` and `also_reported_by` columns exist but stay **null in v0**.
No soft-match writes, no UI copy implying corroboration, until a follow-up spec
defines token rules + match/non-match fixtures.

## 4. Data contracts / schemas

### 4.1 Table `enhancer_documents` (new)

| Column | Type | Notes |
| --- | --- | --- |
| id | UUID PK | |
| source_id | UUID FK → sources | Allowlisted outlet / NASS body |
| fetch_record_id | UUID FK → fetch_records | Required on successful ingest |
| document_id | UUID NOT NULL FK → documents | Always set on successful ingest (0007 path) |
| outbound_url | TEXT NOT NULL | Canonical public URL (cite/link) |
| title | TEXT NOT NULL | |
| published_at | TIMESTAMPTZ NULL | From printed/byline date only — never invent; see 0053 for PDF rule |
| authors | JSONB NULL | `string[]` when present |
| lede | TEXT NULL | ≤ `EXCERPT_MAX_CHARS` |
| excerpt | TEXT NULL | Only when `text_policy=excerpt`; ≤ `EXCERPT_MAX_CHARS` |
| summary | TEXT NULL | Paraphrase or human summary |
| text_policy | TEXT NOT NULL | `excerpt` \| `paraphrase` \| `metadata_only` |
| category | TEXT NOT NULL | `budget` \| `loan` \| `procurement` \| `oversight` |
| chamber | TEXT NULL | `senate` \| `house` \| null (news) |
| event_fingerprint | TEXT NULL | Reserved; null in v0 |
| also_reported_by | UUID[] NULL | Reserved; null in v0 |
| summary_model | TEXT NULL | Set when LLM paraphrase used |
| summary_model_version | TEXT NULL | |
| raw_extract | JSONB NULL | Parser debug; **not** public |
| created_at, updated_at | TIMESTAMPTZ | |

CHECKs:

- `outbound_url` always required.
- if `text_policy='excerpt'` then `excerpt` IS NOT NULL.
- if `text_policy='paraphrase'` then `summary` IS NOT NULL.
- `excerpt IS NULL OR text_policy='excerpt'` (no verbatim excerpt under other policies).

### 4.2 Source registry

Seed `sources` rows with **`category="other"` only** for Punch, Vanguard, Senate,
and House. Do **not** use `budget` / `procurement` on these registry rows —
those enum values mark finance sources of record (Budget Office, portals), not
Stories enhancers. `jurisdiction="federal"` is only the existing nationwide
bucket (not “this is a federal body”); public source lists must not treat these
rows as finance sources of record. `format` stays `html` for RSS seeds (0001 has
no `rss` value) and `pdf` / `html` for NASS leaves.

| Logical source | Host allowlist (examples) | Detail spec |
| --- | --- | --- |
| Punch | `punchng.com`, `rss.punchng.com` | 0052 |
| Vanguard | `vanguardngr.com`, `www.vanguardngr.com` | 0052 |
| NASS Senate | `nass.gov.ng`, `www.nass.gov.ng` | 0053 |
| NASS House | `nass.gov.ng`, `www.nass.gov.ng` (separate `source_id`) | 0053 |

### 4.3 Publish path (0038 extension)

`meta.narrative` on enqueue remains the scrolly `NarrativeStory` shape.
Published `lede` must be non-empty (0038): take enhancer `lede` if non-empty,
else `summary`, else a short title-based fallback that does **not** invent
facts.

Enhancer-backed drafts MUST also set:

```ts
meta.enhancer = {
  enhancer_document_ids: string[]; // UUIDs
  fetch_record_ids: string[];      // evidentiary; not a 0021 citation target
  document_ids: string[];          // 0021 Citation.document_id targets
  category: "budget" | "loan" | "procurement" | "oversight";
  outbound_links: { label: string; url: string }[];
};
```

`enqueue_enhancer_for_review` wraps `enqueue_narrative_for_review` and **merges**
`meta.enhancer` onto the review row meta (today’s helper only sets
`story_title` / `story_slug` / `narrative` — the wrapper is required).

`publish_story_from_review` (on `approve_publish`) MUST:

1. Materialize `stories` from `meta.narrative` as today (0038).
2. Copy `meta.enhancer.category` → `stories.category` (nullable column; null for
   pre-enhancer rows).
3. Refuse to enqueue/publish when `document_id` is missing on any referenced
   enhancer.

### 4.4 Public API

```ts
type PublicStory = {
  // …existing 0038 fields…
  category?: "budget" | "loan" | "procurement" | "oversight" | null;
};
```

`GET /v1/stories`, `GET /v1/stories/{id}`, `GET /v1/stories/by-slug/{slug}` expose
optional `category` (null/omitted for older rows). Web index chips use this
field ([#254](https://github.com/Hepteract-Group/naijaledger/issues/254)).
`/v1/stories*` must **not** serialize `raw_extract` or archived body bytes.

### 4.5 Citation wiring (0021 / 0038)

- 0021 `Citation` targets: `document_id` (required for enhancer claims) and/or
  `subject_id` — **never** put `fetch_record_id` in `document_id`.
- 0038 `StoryCitation`: `{ id, label, href }` where `href` is the public
  `outbound_url`.
- PDF page/region provenance continues to hang off `documents` via 0009
  `provenance_edges`, reached through `enhancer_documents.document_id`.

### 4.6 Functions (signatures)

```python
def ingest_enhancer_leaf(
    connection, *, source_id, url, category, chamber=None, text_policy_hint=None,
    http_client, minio_client, bucket, now,
) -> EnhancerIngestResult: ...
# URL guard → archive → fetch_record → documents row → extract → enhancer insert
# (document_id NOT NULL on success)

def build_enhancer_narrative_draft(
    enhancer: EnhancerDocument, *, summary_override: str | None = None,
) -> dict: ...
# returns meta.narrative + meta.enhancer; claims cite document_id;
# StoryCitation.href = outbound_url; lede non-empty per §4.3

def enqueue_enhancer_for_review(connection, enhancer_id, reviewer_prep_meta) -> ReviewDecision: ...
# rejects null document_id; merges meta.enhancer; requires outbound link +
# non-empty summary|excerpt|lede
```

## 5. Acceptance criteria (testable)

- [ ] Migration creates `enhancer_documents` with CHECKs for `text_policy` /
      `category` / required `outbound_url` / `excerpt IS NULL OR text_policy='excerpt'` /
      `document_id NOT NULL`; reversible.
- [ ] Fixture news HTML (no live network in unit test) → archive + fetch_record
      sha256 + **documents** row → enhancer with title + outbound_url + category +
      non-null `document_id`; amounts in body are **not** written to finance tables.
- [ ] Fixture NASS HTML or PDF → same path with `chamber` set; missing vote/amount
      fields stay null (never invented).
- [ ] `text_policy=paraphrase` without `summary` fails CHECK / service validation;
      `excerpt` non-null under `metadata_only` / `paraphrase` fails CHECK.
- [ ] Fixture with a long article body + an amount that appears only in that body:
      amount and full body are absent from `lede`, `excerpt`, `summary`, and
      `stories.steps` unless `text_policy=excerpt` and stored `excerpt` ≤
      `EXCERPT_MAX_CHARS`.
- [ ] `build_enhancer_narrative_draft` produces `meta.narrative` with non-empty
      lede + `meta.enhancer.outbound_links` non-empty; 0021 citations use
      `document_id` (not fetch_record id).
- [ ] `enqueue_enhancer_for_review` rejects a fixture enhancer with null
      `document_id` before enqueue.
- [ ] `approve_publish` with enhancer meta upserts `stories` with `category` set
      and `PublicStory.category` returned on list/get/by-slug; human reviewer
      prefix rules still enforced (0022).
- [ ] `/v1/stories*` response does not include `raw_extract` or archived body.
- [ ] Spec non-goals documented: no inventing; news ≠ OCDS SoT; no paywall bypass.
- [ ] Concrete leaf URLs live in 0052 (news) and 0053 (NASS); this spec does not
      invent article URLs beyond host allowlists.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Copyright / ToS | Default `paraphrase` or `metadata_only`; short excerpt only when ToS clear; mandatory link; lede/excerpt caps |
| Single-outlet “truth” | Cross-outlet deferred (null in v0); never auto-verdict |
| Hallucinated paraphrase | Human gate + verification citations; #255 mocked in unit tests |
| Eng distraction from coverage | Parallel v0.2b milestone; does not block multi-state loaders |
| Schema churn | Keep v0 columns minimal; multi-category later |
| Citation/verification miss | `document_id` required; fetch_record not used as Citation target |

## 7. Open questions

- None blocking for this contract.
- [#255](https://github.com/Hepteract-Group/naijaledger/issues/255): which LLM
  provider/key on Mac `.env` — Wale provisions when job lands (`needs-info`).
- Outlet ToS exact text: document per-outlet in implement PRs (#252); escalate
  `needs-human` only if legal block, not for routine probe.
