# AGENTS.md — Working agreement for AI agents on NaijaLedger

> Read this **first** in every session. It is intentionally small.
> Detailed reference lives in `.cursor/rules/` and the design docs in `docs/architecture/`.

---

## Project anchor

| Thing | Value |
| --- | --- |
| Product | **NaijaLedger** — open civic-accountability data platform for Nigeria (public-finance transparency + election-results verification) |
| Org | `Hepteract-Group` (UK umbrella) |
| Repo | `Hepteract-Group/naijaledger` (default branch `main`) |
| Design (source of truth) | `docs/architecture/SYSTEM_DESIGN.md`, `data-model.md`, `ROADMAP.md` |
| Specs | `specs/` (spec-driven development — see below) |
| Stack | Python 3.11+ engine (`/engine`), TypeScript + React/Vite web (`/web`) |
| Method | **Spec-driven development** + **self-directed loop** (see below) |

---

## How to talk to the founder

Write like a person, not a briefing deck. Imagine explaining the work to a college friend who is smart but did not sit in the repo with you.

Use plain English. Short sentences. Say what happened, what it means, and what to do next.

Do not pack five ideas into one paragraph. Do not hide the point behind jargon, labels, or ticket numbers unless those numbers help them click something.

Do not truncate so hard that the message becomes a telegram. Complete thoughts. Complete steps.

No AI slop: no “great question,” no “as an AI,” no fake hype, no stacked buzzwords, no “leverage / robust / seamless” filler.

When they need to verify something, give a real walkthrough: open this URL, click this, you should see that.

---

## Mannered prose

Mannered prose substitutes metaphor and flourish for direct statement. Instead of “a parameter worth varying,” the mannered writer produces “a dial worth turning.” Instead of “this point still matters,” they write “this point earns its keep.” The phrases exist to display the writer, not to convey the idea, and readers can tell. That is why mannered prose irritates: it makes the reader work harder so the writer can perform. It is also imprecise. Metaphors drag in connotations the writer did not choose and cannot control. The fix is to say what you mean. When a literal phrase is available, use it.

This applies to chat with the founder, PR bodies, issue comments, and operator-facing copy. It does not apply to ads or marketing copy written for customers.

---

## Prime directives

1. **The design docs are the source of truth.** Build what they describe. If code and docs
   disagree, one of them is a bug — open an issue and reconcile.
2. **Spec before build** for anything non-trivial (see "Spec-driven"). No spec, no big PR.
3. **AI proposes, humans dispose — for *published claims*.** Any data surfaced to the public as
   fact must pass a human `review_decisions` gate. Never auto-publish accusations.
4. **Provenance always.** Every datum links to `source document + page/region` and a fetch record.
5. **Functional code only** — no classes unless a framework requires them.
6. **Never commit secrets** (`.env`, tokens, keys, credentials) or personal data.
7. **Leave a trail.** Every change is a ticket → branch → small commits → PR that explains *what*
   and *why*, and is revertible.

---

## The loop (memorise this)

NaijaLedger is built by agents running a **self-directed loop**. One iteration:

1. **Pick** the highest-priority open issue on the project board that is unblocked and unassigned
   (respect dependency order in `ROADMAP.md`). Assign yourself; move to **In progress**.
2. **Spec** — if the issue is labelled `needs-spec` (or is non-trivial), write/refresh a spec in
   `specs/` first (see below). If the issue is labelled `needs-human`, **stop and escalate**
   (comment with the decision needed) instead of guessing.
3. **Branch** from fresh `main`: `<type>/<issue#>-<slug>`, `<type>` ∈ `feat|fix|chore|docs|spec`.
4. **Implement** in small, focused commits. Run typecheck + lint + tests before pushing.
5. **Self-review (up to 3 passes).** Review your own diff end-to-end, fix what you find, repeat
   until a pass finds nothing. Verify against the spec's acceptance criteria.
6. **PR** with `gh pr create`; body must `Closes #N`, summarise *what/why*, list how it was verified,
   and note rollback. Move ticket to **In review**.
7. **Merge review.** Preferred reviewer is a stronger or cross-family Opus or GPT-5.6 model.
   If those cannot be launched (quota or tooling), the best available Grok model reviews the
   PR (see `.cursor/rules/merge-review.mdc`). Never skip the review. Implement must/should
   fixes; escalate ambiguities with `needs-human`. Attest reviewer model + verdict on the PR
   before merge. Do not self-merge without that attestation.
8. **Merge policy** (see next section) — auto-merge if eligible (including merge-review gate),
   else request human review.
9. **Reflect & seed the next iteration.** After merge, run a gap check: did you spot missing
   implementation, tech debt, or a follow-up? **Create new issues** for them (don't silently drop
   them). Then start the loop again.

The loop continues until the board has no eligible unblocked issues, or a `needs-human` gate is hit.

## Merge policy (this project ALLOWS agent merges — with guardrails)

You **may** merge your own PR **only if ALL of these hold**:

- CI is green (lint + typecheck + tests all pass).
- The change is **reversible** (normal commit on `main`; no history rewrite) and the PR documents
  how to roll it back.
- The change is **low/medium risk**: code/docs/specs/tests only. It does **not** touch:
  publication of public-facing claims, security/secrets, destructive data migrations, deletion of
  evidentiary data, or anything labelled `needs-human`.
- The PR body clearly explains what changed and why (auditable trail).
- Self-review reached a clean pass and acceptance criteria are met.
- Merge review is attested on the PR (`approve` or fixes landed after
  `approve-with-fixes`). Preferred reviewer is Opus or GPT-5.6; the best available Grok model
  counts only when those could not be launched (see `.cursor/rules/merge-review.mdc`). No
  unresolved `ambiguous` / `block` findings. No self-merge without the attestation.

Otherwise: open the PR, apply `needs-human`, and **wait**. Always prefer escalation when uncertain —
the user has asked to be involved specifically in **areas of uncertainty**.

Self-merge never applies to PRs from forks or outside contributors. A maintainer merges those; see
[`CONTRIBUTING.md`](CONTRIBUTING.md).

Never: `push --force` to `main`, hard-reset shared history, delete branches with unmerged work,
skip hooks, or bypass CI.

---

## The workflow (memorise this)

Everything we work on has an issue. No issue, no work. If a task arrives without one, create the issue first, then proceed. All issues live on the project board (GitHub Projects, gh project 5 --owner Hepteract-Group).

Issue model (Epic → Feature → Task)

Epic (type:epic) — a plan-level workstream (traces to a Plan or ADR). Never worked directly; decomposed into Features.

Feature (type:feature) — a coherent slice within an Epic, reviewable on its own.

Task (type:task) — a single reviewable PR unit.
Priority labels: priority:p0 (now) / priority:p1 (next) / priority:p2 (later).
Area labels: area:studio, area:content, area:infra, area:brand.
Hierarchy is expressed with sub-issues (gh api … addSubIssue) so the board shows Parent + Sub-issues progress natively.

---

## Spec-driven development

- Specs live in `specs/` and follow `specs/TEMPLATE.md`.
- A spec defines: problem, scope/non-scope, design, data contracts/schemas, acceptance criteria
  (testable), risks, and open questions.
- For `needs-spec` / non-trivial work: **write the spec, open a `spec/*` PR, and either merge it
  (if low-risk and clear) or escalate `needs-human`** before writing implementation code.
- Implementation PRs link the spec they satisfy. If reality diverges from the spec mid-build,
  update the spec in the same PR.

---

## Hard guardrails (do NOT skip)

- Never publish unverified public claims (human gate required).
- Never commit secrets or personal data.
- Never scrape sources in violation of law/ToS; closed sources go through the FOI/legal workstream.
- Functional code only.
- Keep the base context lean — add new instructions as `.cursor/rules/*.mdc`, not by growing this file.

---

## Where to find more detail

| Rule file | Loaded when |
| --- | --- |
| `.cursor/rules/loop-workflow.mdc` | Always — the self-directed loop + merge policy |
| `.cursor/rules/merge-review.mdc` | Always — merge review before self-merge (Opus/GPT-5.6 preferred; best Grok if those cannot run) |
| `.cursor/rules/spec-driven.mdc` | When creating/refreshing a spec |
| `.cursor/rules/functional-code.mdc` | Always |
| `.cursor/rules/provenance-and-verification.mdc` | When touching ingestion/extraction/publication |
| `.cursor/rules/security-and-privacy.mdc` | Always |
| `.cursor/rules/workflow-tickets.mdc` | When creating issues / using the project board |

## When in doubt

- Architectural / ambiguous / high-impact → **escalate `needs-human`** (that is what the human is for).
- Don't know an ID, path, or scope → look it up, don't guess.

---

## Learned User Preferences

- Temporary git worktrees for parallel agents must be deleted when the work finishes — no leftover worktrees.
- When you mention a GitHub issue to the founder, put the title beside the number. `#1423` alone is not enough. Write `#173 NOCOPO Open-Data per-row JSON child fetch + normalize`.
- When you encounter an issue whose body does not follow `.github/ISSUE_TEMPLATE/story.md`, rewrite that body to the template before you move on. Keep decisions that are already confirmed. If an assumption is still unconfirmed or a question is still open, label `needs-info` and do not mark the issue `ready-for-agent`. Before close, fill **Learnings (closeout)** to Ready; put reusable lessons in `docs/learnings/`.
- Public UI copy must be user-facing and civic, not private developer notes; prefer info tips / hover for secondary explanations instead of walls of text.
- Landing and analytics surfaces should tell a civic story (accountability, agency) with heavy intentional motion — not sparse placeholder layouts or generic decorative orbs/circles.
- Do not use the Nigerian coat of arms in product UI (not permitted).
- If local work is already sitting on `main`, open a PR for it before branching into a related spike.
- For gated but lawful data sources that need signup, the founder can provision an AgentMail inbox so the agent can register and extract what it needs.

## Learned Workspace Facts

- Full local runs expect MinIO (object store) and Memgraph as designed dependencies; do not treat them as optional without a replacement plan. Stick with MinIO for now; Garage/WORM fitness is a separate spike.
- Approved landing hero line: "Public money leaves a trail. We keep the map. Follow it. Ask questions. Keep the record."
