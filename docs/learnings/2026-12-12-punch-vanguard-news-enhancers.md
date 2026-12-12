# Punch + Vanguard news enhancer probe (spec 0052 / #252)

Date: 2026-12-12 (Europe/London). Mac operator probe. No paywall or Cloudflare bypass.

## Discovery leaves

| URL | Result |
| --- | --- |
| https://rss.punchng.com/ | 200 HTML index of feeds |
| https://rss.punchng.com/v1/category/business | 200 RSS, **0 items** |
| https://rss.punchng.com/v1/category/latest_news | 200 RSS, 30 items; article links on `punchng.com` with `utm_*` |
| https://rss.punchng.com/v1/category/politics | not required for the seed after latest_news worked |
| https://www.vanguardngr.com/feed/ | 200 RSS, 20 items; article links on `www.vanguardngr.com` |
| https://www.vanguardngr.com/category/top-stories/feed/ | 200 RSS |

Seed URLs used: Punch latest_news (business feed empty today); Vanguard site feed.

## Article HTML

- Punch `https://punchng.com/naddc-plans-business-support-scheme-for-automobile-mechanics/` returned 200 HTML with `og:title`, meta description, `article:published_time`, and `author`. No paywall markers.
- Vanguard article HTML and homepage returned Cloudflare **403** `Just a moment...` to a plain HTTP client. RSS still fetched. The ingest path treats that interstitial as a blocked page and does **not** insert an enhancer row or invent title/lede. No challenge bypass.

## robots.txt

- Punch disallows `/search/` and query search URLs; article paths are not disallowed.
- Vanguard allows `/feed/`, crawl-delay 10s on one agent block, disallows `/search/` and `/wp-json/`.

## ToS / copyright posture

- `https://punchng.com/terms/` redirected to `https://punchng.com/terms-and-condition/` and returned **empty body** (0 bytes) on 2026-12-12.
- Punch privacy policy is public (`https://punchng.com/privacy-policy/`) and is not a republication licence.
- Vanguard terms/privacy URLs returned the same Cloudflare challenge (403). No licence phrase was readable without bypassing the challenge.
- Default `text_policy` stays **`metadata_only`**: title, capped lede, outbound link. Full article body stays in the WORM archive only. `excerpt` is not enabled.

## Product rules kept

Archive RSS, then archive the article HTML, then extract. Cite `outbound_url`. Human `approve_publish` before any story is public. News amounts are not written to tenders, awards, or budget_lines. This loader is **not** on `make demo-load`. Seed rows use `fetch_method=manual` and null cadence so `make fetch-sources` and due-job enqueue do not walk the feeds with unrestricted redirects.
