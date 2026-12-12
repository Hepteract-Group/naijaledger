# Licence / ToS note — Punch and Vanguard news enhancers

- **Publication URLs**:
  - Punch latest news RSS: https://rss.punchng.com/v1/category/latest_news
  - Vanguard site RSS: https://www.vanguardngr.com/feed/
- **Terms URLs probed (2026-12-12)**:
  - https://punchng.com/terms-and-condition/ — HTTP 200, empty body
  - https://punchng.com/privacy-policy/ — privacy notice, not a republication grant
  - https://www.vanguardngr.com/terms-and-conditions/ — Cloudflare 403 challenge; not bypassed
- **Licence phrase as read**: none that clearly allows verbatim republication
- **Date read**: 2026-12-12
- **Signed by**: agent:issue-252
- **Decision**: Fetch and archive public RSS + public article HTML when the response is a real article. Store title, capped lede, and outbound URL under `metadata_only`. Do not publish full article text. Human review is required before any story is public. If a later dated ToS note explicitly allows a short excerpt, `text_policy=excerpt` may be used then.
