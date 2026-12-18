# Spec 0060 — State analytics pages and money-spent contributions

- **Epic / Issue**: #336 epic: Analytics journeys / #337 spec: Analytics journeys pack
- **Status**: Draft
- **Author**: product-manager agent
- **Needs human decision?**: yes — see §7. Collection and blanks can be specified; publishing a reviewed contributed amount needs Wale.

## 1. Problem

There is no `/states/:code` or `/analytics/states/:code` page. Map and Explore keep the reader on those lists. Founder asked for one analytics page per state: money in, money spent, allocation and spend by LGA, pre-filtered contract links, and who got contracts.

Live archive 18 Dec 2026: payments have no state or LGA column. FAAC figures are not loaded. State budget lines: 0. LGA text exists almost only on Ekiti and Benue tenders, and the strings are dirty. Founder decided: leave state money spent blank; add a public CTA asking people to contribute the actual amount as a follow-up request or a source link. Wale wrote “MR”; that means a follow-up request, not a merge request. Do not invent the amount from a contribution until a human review accepts the source.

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
  - Public money-spent slot stays blank until the open question in §7 is answered **and** a human accepts the source.
- Out of scope:
  - Inventing FAAC, payment-state, LGA gazetteer names, or spend categories.
  - Showing contributed amounts on the public page before human acceptance of the source.
  - Auto-publishing any amount.
  - Implementing the page or API in the spec PR.

## 3. Design

Heading: state name. Code in the URL. Same skeleton for every state.

| Slot | Rule |
| --- | --- |
| Money in | Blank until receipt figures exist (#197). |
| Money spent | Blank. Payments cannot be tied to a state. Do not parse purpose text into a state total. |
| Budget allocated | Blank on the state page. Loaded lines are federal. |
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

Optional claimed amount may be stored on the quarantine row for reviewers. The public page must not display it.

Submit stores a quarantine row, status `submitted`. It does not change the public slot.

If a URL is present: reject non-http(s), localhost, link-local, private, and other hosts blocked by the same class of SSRF guard as `enhancers/url_guard.py`. Do not fetch the URL on the public submit path. A later reviewer or agent fetch must use those guards again before any request.

Enqueue `review_decisions` with `subject_type='state_spend_contribution'`. Agents may enqueue. Only a human reviewer may `approve_publish` (spec 0022). Agent-prefixed reviewers cannot approve.

Until a human accepts the source, the public money-spent slot stays blank. Accepting a source is not by itself a licence to invent a number the source does not contain.

PII: collect the minimum. Do not put contact on any public read. Rate-limit submit.

## 4. Data contracts / schemas

```text
GET /v1/analytics/states/{code}     # spec 0061; includes blanks as null
POST /v1/analytics/states/{code}/spend-contributions
GET  /v1/analytics/states/{code}   # never includes unpublished contributions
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
| contact | TEXT nullable; never on public reads |
| status | `submitted` \| `rejected` \| `needs_more_evidence` \| `source_accepted` |
| created_at | timestamptz |

Public `GET /v1/analytics/states/{code}` field `money_spent_kobo` is `null` while the slot is blank.

## 5. Acceptance criteria (testable)

- [ ] Every known state code has a page skeleton. Unknown code is not-found.
- [ ] Ekiti page is the design reference: tender totals labelled as tender totals; LGA as stored; supplier names unchanged.
- [ ] Benue may show LGA as stored. Lagos and other states leave LGA blank.
- [ ] Money in, money spent, state budget allocated, and LGA spend are blank when the archive has no stored figure.
- [ ] Public money spent stays blank after a contribution is submitted.
- [ ] Submit requires a follow-up request or a source URL. Public copy says “follow-up request”, not “MR”.
- [ ] `javascript:`, `file:`, localhost, and private-network URLs are rejected.
- [ ] Public state GET does not return contribution contact, claimed amount, or unpublished source text.
- [ ] `approve_publish` / source acceptance rejects `agent:` and `system:` reviewers.
- [ ] Explore contract link for a state includes `state={code}`.
- [ ] Spec PR adds no implementation.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Purpose text treated as state spend | Slot stays blank |
| Contributed amount shown immediately | Quarantine; public read stays null |
| SSRF via source URL | Scheme/host checks; no fetch on submit |
| Contact leaked | Public serializers omit contact |
| Dirty LGA shown as official | Caption “as stored”; only EK and BE |

## 7. Open questions

| Question | Why it is open | Status |
| --- | --- | --- |
| After a human accepts a contributed source, may the state page show that sourced amount as money spent, with the source named? | Founder said leave the slot blank and do not invent an amount until review accepts the source. He did not say whether an accepted source may fill the slot. | Open — Wale |

Until that answer: implementation may collect and review contributions, and must keep the public slot blank.
