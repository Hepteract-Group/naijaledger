# NASS Senate/House loan and budget probe

- **Date**: 2026-12-12
- **Issue**: [#253](https://github.com/Hepteract-Group/naijaledger/issues/253)
- **Host**: `https://nass.gov.ng/` (public HTML/PDF, no login)

## What stayed reachable

| Artifact | URL | Result |
| --- | --- | --- |
| Senate Votes and Proceedings No. 34 | https://nass.gov.ng/documents/download/11040 | HTTP 200, PDF, cover date Wednesday, 15 December 2021. PDF CreationDate is 2022-01-17. |
| NASS news, Senate borrowing statement | https://nass.gov.ng/news/item/1594 | HTTP 200, HTML. Byline date `16/12/2021`. Heading starts “Senate approves”. |
| Shared Votes gallery | https://nass.gov.ng/documents/votes_and_proceedings | HTTP 200. Table body is empty until DataTables calls `/documents/votes_track/`. |
| Votes tracker | https://nass.gov.ng/documents/votes_track/ | HTTP 200 JSON. Row for document `11040` is Senate, date `2021-12-15`. |
| Order Papers gallery | https://nass.gov.ng/documents/order_papers | HTTP 200. Tracker path `/documents/order_paper_track/`. |
| House Order Paper, 21 November 2024 | https://nass.gov.ng/documents/download/11165 | HTTP 200, PDF. Tracker labels chamber `House of Representatives`, date `2024-11-21`. Printed cover: Thursday, 21 November 2024. The paper lists a Committee on Aids, Loans and Debt Management item on external borrowing. |
| House Votes and Proceedings No. 81 | https://nass.gov.ng/documents/download/11002 | HTTP 200, PDF. Tracker labels `House of Representatives`, date `2020-03-18`. This sitting is a Votes record. It is not used as the loan seed because the tracker’s newest House Votes rows stop at March 2020. |

Guessed path `/documents/votes-and-proceedings` redirected to `/default/error`. The public gallery uses underscores.

## House seed choice

The House enhancer seed points at the order paper `11165`, not at a guessed Votes id. That URL came from the public order-paper tracker and a direct download. Amounts printed on the order paper are citations only. They are not loaded into finance tables.

## Fixture origin

Fetched 2026-12-12 from the public URLs above. No login.

| Fixture | Source URL | What the portal showed for reuse |
| --- | --- | --- |
| `engine/tests/fixtures/nass_senate_votes_11040.pdf` | https://nass.gov.ng/documents/download/11040 | Official Senate Votes PDF |
| `engine/tests/fixtures/nass_house_order_paper_11165.pdf` | https://nass.gov.ng/documents/download/11165 | Official House Order Paper PDF |
| `engine/tests/fixtures/nass_news_1594.html` | https://nass.gov.ng/news/item/1594 | Public news HTML. The live heading bytes are mojibake (`Buhariâ€™s`); extract repairs that to the curly apostrophe. |
| `engine/tests/fixtures/nass_votes_missing_amount.pdf` | synthetic test PDF | Built for the missing-amount assertion. Not downloaded. |

On 2026-12-12 the homepage footer read `© 2026 National Assembly of Nigeria`. The Privacy Policy and Terms links were `href="#"`. `https://nass.gov.ng/terms` and `https://nass.gov.ng/privacy` returned the portal shell, not a licence phrase. The signed note is `docs/licences/nass-loan-budget.md`. It records those observations only. Wale decided on 2026-12-12 to approve these NASS records for Stories enhancer ingest. The note does not invent a reuse licence.

## What we did not do

- No member login, email scrape, or paywalled hansard dump.
- No Budget Office PDF treated as a NASS chamber source.
- No public story published from these leaves. Narrative drafts still need `review_decisions`.
- Seed apply approves the two NASS enhancer sources after the 2026-12-12 founder decision. Due-fetch still enqueues human review before any public story.
