# Contributing to NaijaLedger

Thank you for wanting to help. This page tells you how to get from a fresh clone to a pull request
that a maintainer can review.

## Contents

- [What this project is](#what-this-project-is)
- [Project status and review times](#project-status-and-review-times)
- [How work flows](#how-work-flows)
- [Local setup](#local-setup)
- [Checks to run before a PR](#checks-to-run-before-a-pr)
- [Rules for data sources](#rules-for-data-sources)
- [Public claims need a human](#public-claims-need-a-human)
- [Review and merge policy](#review-and-merge-policy)
- [Licensing and sign-off](#licensing-and-sign-off)
- [Reporting a security or privacy problem](#reporting-a-security-or-privacy-problem)
- [Code of conduct](#code-of-conduct)

## What this project is

NaijaLedger is an open civic-accountability data platform for Nigeria. It collects public-finance
records and election results, keeps the original documents, links each number back to its source,
and shows the result in a public web app.

It is nonpartisan. It is not affiliated with any party or candidate, and it is not a tool for
evasion, anonymity, or targeting individuals. Read the [README](README.md) for the principles and
[`docs/architecture/SYSTEM_DESIGN.md`](docs/architecture/SYSTEM_DESIGN.md) for the design.

## Project status and review times

The project is active and still early. Reviews are best effort, with no guaranteed response
time. A small PR tied to an agreed issue is the easiest to review.

If you plan something large, open an issue first and say so. That saves you from building
something we cannot accept.

## How work flows

Every change starts with an issue. The rules the project's agents follow are in
[`AGENTS.md`](AGENTS.md). You follow the same flow.

1. **Find or open an issue.** Search [open issues](https://github.com/Hepteract-Group/naijaledger/issues)
   first. Issues labelled `good first issue` or `help wanted` are good places to start. Comment
   on the issue to say you want it, and wait for a maintainer to agree before you build.
   `ready-for-agent` means the issue is unblocked. Do not add that label when the issue has
   `needs-human`, `needs-info`, or `blocked`, or when a required spec is still missing.
2. **Write a spec.** Anything non-trivial gets a spec in [`specs/`](specs/). Copy
   [`specs/TEMPLATE.md`](specs/TEMPLATE.md) to `specs/draft-<issue>-<slug>.md`, for example
   `specs/draft-192-lagos-award-register.md`. Do not pick a number. The maintainer assigns the
   spec number when the spec merges, which avoids two drafts claiming the same one. Keep the spec
   short. The acceptance criteria must be specific enough to write tests from.
3. **Open the spec PR.** One spec PR per issue. Wait for the maintainer to approve the spec.
4. **Open the build PR.** Link the spec it satisfies. If the build shows the spec was wrong,
   update the spec in the same PR.

Small fixes (a typo, a broken link, an obvious bug) can skip the spec. Say so in the PR.

Where to read more:

- [`AGENTS.md`](AGENTS.md): the working agreement and prime directives
- [`docs/architecture/SYSTEM_DESIGN.md`](docs/architecture/SYSTEM_DESIGN.md): the design, which is the source of truth
- [`docs/architecture/data-model.md`](docs/architecture/data-model.md): the tables and how they relate
- [`docs/architecture/ROADMAP.md`](docs/architecture/ROADMAP.md): what is planned and in what order
- [`specs/README.md`](specs/README.md): how specs work

If the code and the design docs disagree, one of them is a bug. Open an issue.

## Local setup

You need [uv](https://docs.astral.sh/uv/), [pnpm](https://pnpm.io/) 9.15 and Node 22 (the versions CI
uses), Make, and Docker. The engine needs Python 3.11 or newer; uv will fetch it if you do not have it.
Tesseract OCR is needed for some engine tests (`brew install tesseract` on macOS, or
`sudo apt-get install tesseract-ocr` on Debian and Ubuntu).

```bash
git clone https://github.com/Hepteract-Group/naijaledger.git
cd naijaledger
cp .env.example .env          # local overrides; never commit .env
make install                  # uv sync in /engine, pnpm install at the root
make local-up                 # docker-up + bootstrap (includes all-sources demo-load)
# Or: make docker-up && make bootstrap
# Empty-stack escape hatch: SKIP_DEMO_LOAD=1 make bootstrap
```

`bootstrap` / `local-up` run the startup registry (`demo_load_registry.py`): every ready HTML portal, then CLIs `naijaledger-ocp-load` / `naijaledger-govspend-load` when ready — uncapped by default, sequential, importing shared `loader_pacing` (#290) — then rebuild the graph. Re-run with `make demo-load`; inspect with `make demo-load-list`. Optional smoke caps: `MAX_ROWS` / `MAX_RELEASES` / `MAX_PAGES`. New sources opt in via the registry, not a Makefile state list.

Then run the two apps in separate terminals:

```bash
make dev-engine               # API: http://localhost:8000/health
make dev-web                  # UI: http://localhost:5173 (or the next free port)
```

The web app calls the engine through `/api`, which Vite proxies. To regenerate the TypeScript API
types while the engine is running, use `make generate-api`. Stop the containers with
`make docker-down`.

The MinIO and Memgraph containers are part of the design. Do not treat them as optional in your
changes.

## Checks to run before a PR

CI runs these on every PR (see [`.github/workflows/ci.yml`](.github/workflows/ci.yml)). Run them
locally first:

```bash
make lint typecheck test
```

That expands to:

| Area | Lint | Typecheck | Tests |
| --- | --- | --- | --- |
| `/engine` | `ruff check` and `ruff format --check` (`src`, `tests`, `../scripts`) | `mypy src` | `pytest` |
| `/web` | `pnpm lint` (ESLint and Prettier) | `pnpm typecheck` | `pnpm --filter @naijaledger/web test` |

`make test` always sets `DATABASE_URL`, so the engine tests that need a database will fail if the
containers are not running. Run `make docker-up migrate` first, which is also what CI does against
Postgres. `make format` fixes formatting problems.

When the local UI and engine are already running, also run the Release 0.1 smoke:

```bash
make qa-smoke
```

That command is read-only. It does not start, stop, or reload the stack. See [`docs/qa-smoke.md`](docs/qa-smoke.md) and [`docs/qa-gate-checklist.md`](docs/qa-gate-checklist.md).

## Rules for data sources

Data is the part of this project with legal and reputational risk, so these rules are strict.

- **A new source or publisher needs a licence record and a maintainer decision.** Add a short
  signed record in [`docs/licences/`](docs/licences/README.md) (publication URL, the licence
  wording exactly as you read it, the date you read it). Use the `needs-human` label. Only the
  maintainer signs the decision. Do not build ingestion for a source before that.
- **Obey the law and the source's terms of service.** No bypassing TLS verification, no login
  walls, no paywalls, no ignoring robots or rate limits. Closed or restricted sources go through
  the FOI and legal workstream, not scraping.
- **Keep provenance on every row.** Each datum must link to its source document, the page or
  region, and a fetch record. If you cannot say where a number came from, do not load it.
- **Fixtures say where they came from.** State the source and the licence of every fixture you
  add. Fixtures hold no personal data: trim or redact test files, and never commit real names of
  private individuals, phone numbers, addresses, or identity numbers.
- **Never commit secrets.** Use `.env` locally. `.env.example` holds placeholders only.

## Public claims need a human

Anomaly flags, place matches and entity links are proposals. None of them is published as fact
until a person records a `review_decisions` entry. Do not write code that skips that gate or
shows an unreviewed accusation on a public page. See
[`docs/architecture/SYSTEM_DESIGN.md`](docs/architecture/SYSTEM_DESIGN.md).

## Review and merge policy

- **A maintainer reviews and merges every outside PR.** Outside means a fork, or a contributor
  who is not part of the Hepteract Group organisation.
- The self-merge rule in [`AGENTS.md`](AGENTS.md) applies only to the project's own agents. It
  never applies to a PR from a fork or from an outside contributor.
- Keep each PR small and tied to one issue. Fill in the PR template.
- CODEOWNERS (`.github/CODEOWNERS`) routes review requests to the maintainer, and in particular
  for `specs/`, `docs/architecture/` and `docs/licences/`.
- Changes that touch published claims, security, secrets, deletion of evidence data, or
  destructive migrations always need a human decision.

## Licensing and sign-off

The code is under the [MIT licence](LICENSE). When you contribute code, you agree it is licensed
the same way.

**Data licence: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).** The data
NaijaLedger itself publishes is under Creative Commons Attribution 4.0 International. MIT
covers the code only; it does not cover that published data.

We use the [Developer Certificate of Origin](https://developercertificate.org/) (DCO), not a
CLA. You state that you wrote the change, or have the right to submit it, by signing off each
commit:

```bash
git commit -s -m "docs: fix typo in the setup steps"
```

That adds a `Signed-off-by: Your Name <you@example.com>` line, which must match the author or
committer email of the commit. To add it to commits you already made:
`git rebase --signoff origin/main`, then push with `--force-with-lease` to your own fork branch.
CI checks this on PRs from forks.

Source data has its own licences, separate from the code licence. Each source's licence is
recorded in `docs/licences/`. Your contribution does not change a source's licence, and data
from a source with no signed record there must not be published.

## Reporting a security or privacy problem

Do not open a public issue. Follow [`SECURITY.md`](SECURITY.md) to report privately through
GitHub. That covers vulnerabilities, leaked secrets, and any case where the project holds or
shows personal data it should not.

## Code of conduct

This project follows the [Contributor Covenant 2.1](CODE_OF_CONDUCT.md). By taking part you agree
to it.
