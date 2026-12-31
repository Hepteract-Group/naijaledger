# Spec 0081 — Bind `review_decisions.reviewer` to authenticated identity (E8.x)

- **Epic / Issue**: E8.x / #126 (part of closed epic #8)
- **Status**: Draft
- **Author**: agent
- **Needs human decision?**: yes — the founder picked option **D** (operator session login) as the identity mechanism. Remaining §7 questions stay open: whether option **C** ships with identity binding, whether MVP identity is founder-only, and whether a decide HTTP route lands in #126 or waits for #102. Do not implement login in this spec PR.
- **Successor to**: the v1 service-layer prefix guard in `specs/0022-review-decisions.md`

## 1. Problem

Spec 0022 implemented the P3 publication gate (`SYSTEM_DESIGN.md` §2 P3, §4.10; `AGENTS.md` prime directive 3). `decide_review` still takes a caller-supplied `reviewer` string. For `approve_publish` it only rejects a blank value and prefixes `agent:` or `system:`. Anyone who can call the service, or write SQL as the shared Postgres user `naijaledger`, can pass `reviewer="human:alice"` and publish.

Issue #126: before treating publication as a real human act, bind `reviewer` to an authenticated identity so a raw service call cannot spoof the gate. Specs 0023, 0027, and 0038 defer that binding here. Spec 0062 already names an authenticated review path for quarantine PII and leaves the mechanism undefined.

Founder record on #63 (7 Jul 2026): pre-publication review is **founder-only for MVP**. That names who may review. Whether that MVP identity rule still holds is still open (§7).

This spec names the auth options and requires fail-closed behaviour. The founder picked option **D**, operator session login, to bind `review_decisions.reviewer`. Options **A**, **B**, and **E** are not chosen. Option **C** is not an identity mechanism; whether it ships with **D** stays open.

## 2. Scope & non-scope

- **In scope**
  - Name candidate auth mechanisms for binding `review_decisions.reviewer` (§3.2). Record the founder pick of option **D**.
  - Fail-closed rules that apply to option **D**, including while remaining §7 questions are open (§3.3).
  - Service contract: human `decide_review` writes `reviewer` only from the authenticated identity (§4).
  - Keep spec 0022 prefix bans for `approve_publish`, pending uniqueness, and the publish-gate rule.
  - Supersede spec 0022 §3.4’s allowance of `system:` on `decide_review` for `reject` and `needs_more_evidence`. Human `decide_review` takes only an authenticated `human:` identity from option **D**. Keep the failed-verification enqueue insert of `needs_more_evidence` with `reviewer='system:verification'`. The later implementation PR updates spec 0022 §3.4 and `engine/tests/test_e8_agents_review.py` `test_system_needs_more_evidence_via_decide`.
  - Testable acceptance criteria for the later implementation PR.
  - Point #102 (admin portal) and spec 0062 at this identity contract; do not build those UIs here.

- **Out of scope**
  - Implementing any mechanism in this spec PR, including operator session login.
  - Re-opening the identity-mechanism pick. The founder chose **D** (§7).
  - Deciding whether option **C** ships with **D**, whether MVP identity is founder-only, or whether a decide HTTP route lands in #126.
  - Admin portal IA, jobs UI, or a public citizen login (#102).
  - Separate Postgres read role for the public API (#129).
  - Legal/FOI workflow (#63) beyond the founder-only MVP reviewer set.
  - Unpublish / revise workflow; changing spec 0022 update-in-place lifecycle.
  - Transparency log (#60).
  - Live Memgraph writes. `naijaledger_demo` writes.

## 3. Design

### 3.1 Current gate (spec 0022, still on `main`)

```text
enqueue (pending)              ← agents/services; reviewer stays null
decide_review(reviewer=string) ← caller supplies the string
approve_publish                ← string must be non-empty and not start with agent: or system:
reject / needs_more_evidence   ← spec 0022 §3.4 still allows system: (including system:verification)
is_approved_for_publish        ← latest decided row is approve_publish
```

On `main`, `decide_review` updates a `pending` row in place. Failed verification inserts a decided `needs_more_evidence` row with `reviewer='system:verification'`. Enhancer enqueue updates `meta` on a pending row. Spec 0022 already noted that the DB does not block a raw SQL INSERT of `approve_publish`. `engine/tests/test_e8_agents_review.py` `test_system_needs_more_evidence_via_decide` covers the current `system:` decide path.

There is no review session, no reviewer login, and no reviewer DB role. Engine and public API share `DATABASE_URL` for user `naijaledger`. Partner export already fails closed: missing or unknown bearer → 401 (`engine/src/naijaledger/api/auth_partner.py`). Review decide has no equivalent.

`human:…` prefixes in tests and the 12 Dec 2026 founder publish (`human:founder-2026-12-12`) are naming conventions. They are not authentication.

### 3.2 Auth options (founder picked D)

Every option below can satisfy #126 only if §3.3 holds. The founder picked option **D**, operator session login, as the identity mechanism. **A**, **B**, and **E** are not chosen. **F** stays out of scope. **C** is a complementary DB grant, not a person identity; whether it ships with **D** stays open.

| Id | Mechanism | What `reviewer` stores | Fits founder-only MVP | Residual hole if used alone |
| --- | --- | --- | --- | --- |
| **A** | One shared operator bearer token in env, mapped to one configured identity (for example `human:founder`) | that configured identity | Yes | Token theft; one person; no per-operator revoke without rotation |
| **B** | Per-reviewer bearer tokens in env, mapped to identities | mapped `human:<id>` | Yes, if the founder issues tokens | Token theft; still no interactive session unless added |
| **C** | Dedicated Postgres role (for example `naijaledger_reviewer`). Human decide is an UPDATE of a `pending` row, not of an already decided row. If C ships, the grant split must still let the engine writer INSERT pending rows, UPDATE pending `meta`, and INSERT `system:verification` decided rows. Closing the SQL hole must also cover INSERT or UPDATE that writes `approve_publish`. | still needs an app identity for the column; the role proves credential class | Complementary | Role alone does not name which human decided. A grant that only covers UPDATE of a decided row would miss the pending-row decide path and INSERT forgery of `approve_publish`. |
| **D** | Operator session login (cookie or OIDC) on an internal surface | session subject as `human:<id>` | Yes, heavier | Needs a login surface; overlaps #102 |
| **E** | Reverse-proxy identity (SSO in front of an internal route) | proxy-asserted subject, trusted only from the configured proxy | Yes, ops-dependent | Spoofed identity headers if the app trusts the wrong hop |
| **F** | Public citizen login | — | No | Out of scope. Do not invent a public login for this ticket |

Spec 0022 named the follow-up “authenticated session / DB role”. The founder picked **D** for the session identity. Issue #126 asked to bind `reviewer` to an authenticated identity. A later implementation uses **D** so the stored reviewer names the person from the operator session. It may also ship **C**, so the public-API credential cannot write decisions. Whether **C** ships with **D** stays a founder question (§7). This spec PR does not implement login.

Partner-export tokens (`API_PARTNER_EXPORT_TOKENS`) stay a partner read credential. They must not become reviewer identity.

### 3.3 Fail closed

The identity mechanism is **D**. Until remaining §7 questions close, and after that whenever session verification cannot complete:

1. **No silent success.** Missing, expired, unknown, or unset credentials deny the decide. The row stays `pending`. `is_approved_for_publish` stays false for that attempt.
2. **No fallback to a caller string.** `decide_review` must not accept a free-text `reviewer` as proof of a human. The stored `reviewer` comes only from the authenticated identity.
3. **Unset configuration denies.** If option **D** session secrets or session-key settings are empty, human decide refuses. Local development does not get an implicit `human:` bypass in the production code path.
4. **HTTP, if added, returns 401** for unauthenticated or invalid session credentials. No 200 with a guessed reviewer. Whether a decide HTTP route lands in #126 or waits for #102 stays open (§7).
5. **Prefix bans stay, and spec 0022 §3.4’s `system:` decide allowance is superseded.** Even with a valid identity, `agent:` and `system:` identities cannot `approve_publish`. After this spec, `decide_review` also rejects `system:` (including `system:verification`) for `reject` and `needs_more_evidence`. `system:verification` remains allowed only on the existing failed-verification enqueue insert, not as a `decide_review` caller. The later implementation PR updates spec 0022 §3.4 and `test_system_needs_more_evidence_via_decide`.
6. **Agents still enqueue only.** Agents and services may create `pending` rows. They may not mint a human identity.
7. **Proxy headers are ignored.** Option **E** was not chosen. Untrusted `X-Forwarded-*` or identity headers never authenticate a reviewer (same posture as spec 0024’s default `api_trust_forwarded_for=false`).
8. **Public `/v1` stays unauthenticated and write-free** for review decisions. A decide route, if added, is not part of the public catalog.
9. **Raw SQL residual.** Identity binding closes service-call spoofing. The shared writer `naijaledger` can still INSERT or UPDATE `review_decisions` until option **C** (or equivalent GRANT/REVOKE) is also in place. Closing that hole has to cover INSERT or UPDATE that writes `approve_publish`, not only UPDATE of an already decided row. Implementation must not claim the DB hole is closed unless **C** (or that equivalent split) shipped. Whether **C** ships with identity binding stays open (§7).

### 3.4 Intended flow after the pick

```text
caller
  → option D operator session authenticator (§3.2)
  → fail closed (§3.3) if identity cannot be proved
  → ReviewerIdentity { id: "human:<stable-id>", mechanism: D }
  → decide_review(..., identity)   # no caller-supplied reviewer
  → store reviewer = identity["id"]
  → existing spec 0022 transition + story materialize rules
```

CLI and tests use the same authenticator. Tests inject a fixture identity. They do not pass `reviewer="human:alice"` as the authority.

### 3.5 What stays from spec 0022

- Pending uniqueness; update-in-place decide; latest decided row by `decided_at` wins.
- `approve_publish` / `reject` / `needs_more_evidence` only from `pending` (decide remains an UPDATE of that pending row).
- Spec 0022 §3.4 currently allows `system:` on `decide_review` for `reject` and `needs_more_evidence`. This spec supersedes that allowance. The later implementation PR updates spec 0022 §3.4 and `test_system_needs_more_evidence_via_decide`.
- Failed verification still inserts `needs_more_evidence` with `reviewer='system:verification'`. That insert is not a `decide_review` call.
- Enhancer enqueue may still UPDATE `meta` on a pending row.
- Historical decided rows keep their existing `reviewer` strings. This work does not rewrite audit history.

## 4. Data contracts / schemas

Existing table `review_decisions` stays (spec 0022). No new public DTO. Optional `meta.auth_mechanism` may record which option authenticated the decide; it must not store tokens, cookies, or raw secrets.

```python
from typing import Literal, TypedDict
from uuid import UUID

from sqlalchemy.engine import Connection

ReviewerMechanism = Literal["D"]  # founder pick; C is a DB grant, not a person id

class ReviewerIdentity(TypedDict):
    id: str            # non-empty; must start with "human:"; must not start with "agent:" or "system:"
    mechanism: ReviewerMechanism

def authenticate_reviewer(credentials: object) -> ReviewerIdentity:
    """Return identity or raise. Never invent a reviewer. Never return agent:/system:."""

def decide_review(
    connection: Connection,
    decision_id: UUID,
    *,
    decision: Literal["approve_publish", "reject", "needs_more_evidence"],
    identity: ReviewerIdentity,
    rationale: str | None = None,
) -> ReviewDecision:
    """Write reviewer = identity["id"]. Reject if identity is missing or not human:."""
```

The credential is an operator session (cookie or OIDC), as option **D** already named. This spec PR does not implement login and does not pick cookie versus OIDC. The implementation PR fills session wiring after the remaining §7 questions close. Until then, no code change.

Env names are chosen in the implementation PR. Secrets stay in `.env` / a secret manager. `.env.example` gets placeholder names only.

If option **C** ships: human decide is an UPDATE of a `pending` row. The reviewer role may be granted that decide-UPDATE. The engine writer must keep INSERT of pending rows, UPDATE of pending `meta`, and INSERT of `system:verification` decided rows. Closing the SQL hole also has to cover INSERT or UPDATE that writes `approve_publish`. Revoke those decide writes from the public-API role once #129 exists. Local default user `naijaledger` is documented as a residual until that split is real. Whether **C** ships with the identity mechanism stays a founder question.

Identity strings: stable operator id, prefix `human:`. Do not store email or other contact PII in `reviewer` unless the founder later requires a display name.

## 5. Acceptance criteria (testable)

These apply to the later implementation PR, after the founder closes the remaining §7 questions. This spec PR adds the document only. It does not implement login.

- [ ] Founder pick of option **D** (operator session login) is recorded. Remaining §7 questions — whether **C** ships with **D**, whether MVP identity is founder-only, and whether a decide HTTP route lands in #126 — are closed on #126 before implementation merges.
- [ ] `decide_review` for a human decision takes `ReviewerIdentity` and writes `reviewer` from `identity["id"]`. A caller-supplied free-text reviewer is not accepted as authority.
- [ ] Missing, blank, unknown, or expired credentials raise / 401 and leave the row `pending`.
- [ ] With the mechanism’s configuration unset or empty, human decide fails closed.
- [ ] Stored `reviewer` for a successful human decide starts with `human:` and equals the authenticated identity, even if the caller asked for a different string.
- [ ] `approve_publish` still rejects identities starting with `agent:` or `system:`.
- [ ] Spec 0022 §3.4’s `system:` allowance on `decide_review` is superseded. `decide_review` rejects `system:` (including `system:verification`) for `reject` and `needs_more_evidence`. The later implementation PR updates spec 0022 §3.4 and `engine/tests/test_e8_agents_review.py` `test_system_needs_more_evidence_via_decide`.
- [ ] Failed-verification enqueue still records `system:verification` + `needs_more_evidence` and still cannot produce `approve_publish`.
- [ ] Agents can still `enqueue_review` pending rows without a reviewer identity.
- [ ] If a decide HTTP route exists: unauthenticated request is 401; public `/v1` catalog still has no review write.
- [ ] Partner-export bearer tokens do not authenticate a reviewer.
- [ ] A successful human decide authenticates through option **D** operator session login. Options **A**, **B**, and **E** are not used.
- [ ] Untrusted forwarded or identity headers do not authenticate a reviewer.
- [ ] Logs of failed auth include a reason code and omit secrets, tokens, and cookies.
- [ ] Tests use an isolated test database. They do not write `naijaledger_demo` or live Memgraph.
- [ ] Spec 0022 gate rule still holds: latest decided `approve_publish` is required to publish.
- [ ] Implementation does not claim the shared-writer SQL hole is closed unless option **C** (or equivalent GRANT/REVOKE) shipped. If that split ships, it treats decide as an UPDATE of a `pending` row, keeps engine INSERT of pending rows, UPDATE of pending `meta`, and INSERT of `system:verification` decided rows, and covers INSERT or UPDATE that writes `approve_publish`.

## 6. Risks & mitigations

- **Caller-string spoofing** — current hole. Close it by taking `reviewer` only from authenticated identity; fail closed.
- **Shared DB writer can still forge SQL** — remains until option C (or equivalent grants). Decide updates a `pending` row. A raw INSERT or UPDATE can still write `approve_publish`. Spec 0022 already noted the DB does not enforce the human gate. Do not claim otherwise. Whether C ships with identity binding stays open.
- **Founder-only MVP vs multi-reviewer later** — option **D** can start with one session identity. Whether that identity is founder-only stays open. Do not build a public user table for citizens.
- **Session login surface** — **D** needs an operator session. This spec PR does not implement login. Whether decide HTTP lands in #126 or waits for #102 stays open.
- **Token in logs or git** — same rule as other secrets. Fingerprint like partner export if a token id must be logged.
- **#102 / spec 0062 drift** — those tickets must reuse this identity contract. They must not add a second reviewer string convention.
- **Stories already published** under `human:founder-2026-12-12` stay published. This ticket hardens future decides; it does not unpublish history.

## 7. Open questions

The founder picked option **D**. Remaining questions below stay blocking. Implementation must not start until the founder answers them. This spec PR does not implement login.

| Question | Answer | Status |
| --- | --- | --- |
| Which auth mechanism binds `review_decisions.reviewer`? Options: **A** shared operator bearer, **B** per-reviewer bearers, **C** Postgres reviewer role, **D** operator session login, **E** reverse-proxy SSO. **F** public citizen login is out of scope. | **D** operator session login. **A**, **B**, and **E** are not chosen. **C** is not the identity mechanism. **F** stays out of scope. | Closed |
| Must option **C** (reviewer DB role / GRANT split) ship in the same implementation as the identity mechanism, or may identity binding land first with the SQL residual documented? | | Open |
| For MVP, is the only allowed human identity the founder (`human:founder` or equivalent), matching #63 founder-only review? | | Open |
| May a decide HTTP route land in #126, or must decide stay a service/CLI call until #102 admin auth exists? | | Open |

Non-blocking: display names vs stable ids; session cookie versus OIDC within **D**; token rotation runbook; whether `meta.auth_mechanism` is required on every new decide.
