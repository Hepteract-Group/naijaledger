# Spec 0062 — State analytics pages and money-spent contributions

- **Epic / Issue**: #336 epic: Analytics journeys / #337 spec: Analytics journeys pack
- **Status**: Draft
- **Author**: product-manager agent
- **Needs human decision?**: no — Wale decided on 2026-12-18 that a human-accepted contributed source is shown separately as a reviewed contribution, with the source named. It is not the official state money-spent total.

## 1. Problem

There is no `/states/:code` or `/analytics/states/:code` page. Map and Explore keep the reader on those lists. Founder asked for one analytics page per state: money in, money spent, allocation and spend by LGA, pre-filtered contract links, and who got contracts.

Live archive 18 Dec 2026: payments have no state or LGA column. FAAC figures are not loaded. State budget lines: 0. LGA text exists almost only on Ekiti and Benue tenders, and the strings are dirty. Founder decided: leave official state money spent blank; add a public CTA asking people to contribute the actual amount as a follow-up request or a source link. Wale wrote “MR”; that means a follow-up request, not a merge request. Do not invent the amount from a contribution until a human review accepts the source.

On 2026-12-18 Wale further decided: after a human accepts a contributed source, show that sourced amount separately as a reviewed contribution, with the source named. Do not treat it as the official state money-spent total. The official slot stays blank until the archive has a state spend figure.

## 2. Scope & non-scope

- In scope:
  - `/analytics/states/{code}` for every known state/FCT code, including empty states.
  - Ekiti (`EK`) as the first design reference.
  - Honest slots and blanks in §3.
  - LGA grouping “as stored” on Ekiti and Benue only.
  - Supplier names as stored.
  - Pre-filtered Explore links.
  - Public CTA: follow-up request and/or source URL.
  - Quarantine, SSRF checks, human `review_decisions` gate.
  - After human acceptance of a source, a separate **Reviewed contribution** block with the sourced amount and the source named.
  - Official money-spent slot stays blank until the archive stores a state spend figure.
- Out of scope:
  - Inventing FAAC, payment-state, LGA gazetteer names, or spend categories.
  - Showing contributed amounts on the public page before human acceptance of the source.
  - Copying a reviewed contribution into the official money-spent slot.
  - Summing reviewed contributions into a state total.
  - Auto-publishing any amount.
  - Implementing the page or API in the spec PR.

## 3. Design

Heading: state name. Code in the URL. Same skeleton for every state.

| Slot | Rule |
| --- | --- |
| Money in | Blank until receipt figures exist (#197). |
| Money spent | Blank until the archive stores a state spend figure. Payments cannot be tied to a state. Do not parse purpose text into a state total. A reviewed contribution does not fill this slot. |
| Reviewed contribution | Shown only after a human accepts the source and publishes the amount that source contains. Separate from Money spent. Source named. Caption: this is a reviewed contribution, not the official state money-spent total. |
| Budget allocated | Blank on the state page. Loaded lines are federal. National Overview also leaves Budget allocated blank until the stored federal amounts are checked. |
| Tender totals | Sum of stored tender `value_amount` for this `state_code`. Label **tender totals**. |
| LGA as stored | Only when `code` is `EK` or `BE`. Group tenders by stored LGA text. Caption: **LGA as stored**, not official gazetteer names. Other states: blank, with a short note that LGA text is not stored. |
| LGA spend | Blank. |
| Who got awards | Supplier `canonical_name` as stored, award count, link to contracts. Do not rewrite office titles such as “THE PERMANENT SECRETARY” into a company. |
| Pre-filtered lists | Explore contracts `/explore?resource=tenders&state={code}`; awards/sources/connections using existing query patterns. |

Ekiti is the first design reference because it has LGA text. Lagos is the second check (most tenders, no LGA).

### 3.1 Money-spent CTA

Public copy direction: we do not have a stored amount for money spent in this state. If you have the figure, send a follow-up request we can act on, or a link to a source.

Two contribution kinds, at least one required:

- `follow_up_request`: free text, max 2000 characters. Optional contact, max 200 characters. Contact is not shown publicly.
- `source_url`: `http` or `https` only.

Optional claimed amount may be stored on the quarantine row for reviewers. The public page must not display it until a human accepts the source and publishes the amount that source contains.

Submit stores a quarantine row, status `submitted`. It does not change the official money-spent slot. It does not create a public reviewed contribution.

If a URL is present: reject non-http(s), URLs with userinfo, localhost, link-local, private, CGNAT, and hosts whose DNS answers resolve to those blocked addresses, using the same blocked-address class as `enhancers/url_guard.py`. Contributor URLs are not limited to the enhancer host allowlist. Do not fetch the URL on the public submit path. A later reviewer or agent fetch must use those guards again before any request.

Enqueue `review_decisions` with `subject_type='state_spend_contribution'`. Agents may enqueue. Only a human reviewer may `approve_publish` (spec 0022). Agent-prefixed reviewers cannot approve.

A follow-up request with no source cannot become a public reviewed contribution until a source is accepted.

Until a human accepts the source, no contributed amount is public. Accepting a source is not by itself a licence to invent a number the source does not contain. The human records the amount read from that source. If the source has no amount, nothing is published.

After `approve_publish`:

- Official `money_spent` stays blank.
- The state page shows a **Reviewed contribution** with the published amount and the source named (the accepted URL, or the source title if a human recorded one).
- Several accepted contributions stay as a list. Do not add them together and do not write the sum into Money spent.

PII: collect the minimum. Contact is optional and exists so a reviewer can follow up, so it is stored as given on the quarantine row rather than hashed away. Contact and follow-up text are encrypted at rest. Only human reviewers may read quarantine rows, including contact and follow-up text, through the authenticated review path for `review_decisions` with `subject_type='state_spend_contribution'`. There is no public quarantine list or public quarantine detail route. An unauthenticated request for a quarantine row is denied and returns no contact or follow-up text. Public reads omit those fields. Do not log contact. Rate-limit submit. After a review decision is recorded, clear `contact` on that quarantine row. Rejected rows may then be deleted. Do not keep contact after the decision.

## 4. Data contracts / schemas

```text
GET /v1/analytics/states/{code}     # spec 0063; official blanks as null
POST /v1/analytics/states/{code}/spend-contributions
GET  /v1/analytics/states/{code}   # never includes unpublished contributions

Reviewer-only quarantine read: authenticated review path for `review_decisions`
(`subject_type='state_spend_contribution'`). Not a public `/v1/analytics/*` route.
```

Submit body:

```ts
type SpendContributionSubmit = {
  follow_up_request?: string | null;
  source_url?: string | null;
  claimed_amount_kobo?: number | null;  // optional; quarantine only
  contact?: string | null;              // optional; never public
};
```

At least one of `follow_up_request` or `source_url` is required.

Quarantine table `state_spend_contributions` (later migration):

| Column | Notes |
| --- | --- |
| id | UUID |
| state_code | two-letter |
| follow_up_request | TEXT nullable |
| source_url | TEXT nullable |
| claimed_amount_kobo | BIGINT nullable; never copied to the public state read on submit |
| published_amount_kobo | BIGINT nullable; set only when a human publishes the amount read from the accepted source |
| source_label | TEXT nullable; human-recorded source name, else the URL is the public name |
| contact | TEXT nullable; encrypted at rest; never on public reads; cleared after the review decision is recorded |
| status | `submitted` \| `rejected` \| `needs_more_evidence` \| `source_accepted` \| `published` |
| created_at | timestamptz |

Public state read (spec 0063):

```ts
money_spent_kobo: null;  // until the archive stores a state spend figure
reviewed_contributions: Array<{
  id: string;
  amount_kobo: number;
  source_url: string | null;  // null when a human recorded only a source title
  source_label: string;  // named source; at least one of source_url or source_label
  caption: "Reviewed contribution. Not the official state money-spent total.";
}>;
```

`reviewed_contributions` contains only `published` rows. Unpublished rows, contact, follow-up text, and claimed amounts stay off the public read.

## 5. Acceptance criteria (testable)

- [ ] Every known state code has a page skeleton. Unknown code is not-found.
- [ ] Ekiti page is the design reference: tender totals labelled as tender totals; LGA as stored; supplier names unchanged.
- [ ] Benue may show LGA as stored. Lagos and other states leave LGA blank.
- [ ] Money in, official money spent, state budget allocated, and LGA spend are blank when the archive has no stored figure.
- [ ] Official money spent stays blank after a contribution is submitted, and stays blank after a reviewed contribution is published.
- [ ] Submit requires a follow-up request or a source URL. Public copy says “follow-up request”, not “MR”.
- [ ] `javascript:`, `file:`, localhost, private-network literals, userinfo URLs, and hosts that resolve to private or CGNAT addresses are rejected.
- [ ] Public submit stores an allowed URL without fetching it.
- [ ] Any later reviewer or agent fetch of a contributed URL uses the same scheme, userinfo, literal-address, and DNS checks before the request.
- [ ] Public state GET does not return contribution contact, claimed amount, follow-up text, or unpublished source text.
- [ ] Quarantine rows are not on a public list route. Only a human reviewer may read quarantine rows, including contact and follow-up text, through the authenticated review path. An unauthenticated request for a quarantine row is denied and returns no contact or follow-up text. Submit is rate-limited.
- [ ] Contact is optional, stored for reviewer follow-up, encrypted at rest, omitted from public reads, and not written to logs. After a review decision is recorded, contact on that row is cleared. A rejected row may then be deleted.
- [ ] A published reviewed contribution names the source with `source_url`, `source_label`, or both. `source_url` may be null when only a human-recorded title is public.
- [ ] After human `approve_publish`, the public page shows a reviewed contribution with the sourced amount and the source named, labelled as not the official money-spent total.
- [ ] Reviewed contributions are not summed into official money spent.
- [ ] `approve_publish` / source acceptance rejects `agent:` and `system:` reviewers.
- [ ] Explore contract link for a state includes `state={code}`.
- [ ] Spec PR adds no implementation.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Purpose text treated as state spend | Official slot stays blank |
| Contributed amount shown immediately | Quarantine; public read stays empty until human publish |
| Reviewed contribution read as official spend | Separate block and caption; official slot stays blank |
| SSRF via source URL | Scheme, userinfo, literal, and DNS checks; contributor URLs are not limited to the enhancer allowlist; no fetch on submit |
| Contact leaked | Public serializers omit contact; only reviewers read quarantine rows |
| Dirty LGA shown as official | Caption “as stored”; only EK and BE |

## 7. Open questions

None blocking. Wale decided on 2026-12-18: after a human accepts a contributed source, show that sourced amount separately as a reviewed contribution, with the source named. Do not treat it as the official state money-spent total. The official slot stays blank until the archive has a state spend figure.
