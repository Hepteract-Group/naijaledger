.PHONY: install install-engine install-web lint typecheck test format dev-engine dev-web generate-api docker-up docker-down docker-ps docker-config migrate seed-sources health-monitor archive-init fetch-sources jobs-enqueue jobs-work portal-load-ekiti portal-load-anambra portal-load-osun portal-load-kogi portal-load-sokoto portal-load-benue portal-load-adamawa amount-crosscheck-ekiti amount-crosscheck-anambra amount-crosscheck-osun catalog-load-lagos catalog-load-jigawa catalog-load-budget ocp-load govspend-load news-enhancer-ingest nass-enhancer-ingest site-evidence-demo graph-rebuild demo-load-guard demo-load demo-load-list bootstrap-demo bootstrap local-up qa-smoke

# Default when neither the caller nor .env provides DATABASE_URL.
DATABASE_URL_DEFAULT := postgresql+psycopg://naijaledger:naijaledger@localhost:5432/naijaledger

# Capture caller-provided URL before assigning a Make default (origin: environment|command).
_CALLER_DATABASE_URL := $(DATABASE_URL)

# Dotenv-parse DATABASE_URL only — never makefile-include the whole .env.
# Global -include/.export would make `make test` alembic-downgrade the demo (or remote) DB.
_DOTENV_DATABASE_URL := $(shell \
	if [ -f .env ]; then \
		sed -nE 's/^[[:space:]]*DATABASE_URL[[:space:]]*=[[:space:]]*//p' .env | head -1 | tr -d '"' | tr -d "'"; \
	fi)

# Effective URL for data-plane targets only (dev-engine, migrate, seed, portal, demo, graph, …).
# Precedence: make DATABASE_URL=… / env export > .env > Makefile default.
# lint / typecheck / test / format do NOT use this.
DATA_PLANE_DATABASE_URL := $(if $(_CALLER_DATABASE_URL),$(_CALLER_DATABASE_URL),$(if $(_DOTENV_DATABASE_URL),$(_DOTENV_DATABASE_URL),$(DATABASE_URL_DEFAULT)))

DATABASE_URL ?= $(DATABASE_URL_DEFAULT)

install: install-engine install-web

install-engine:
	cd engine && uv sync --all-extras

install-web:
	pnpm install

lint: lint-engine lint-web

lint-engine:
	cd engine && uv run ruff check src tests ../scripts
	cd engine && uv run ruff format --check src tests ../scripts

lint-web:
	pnpm lint

typecheck: typecheck-engine typecheck-web

typecheck-engine:
	cd engine && uv run mypy src

typecheck-web:
	pnpm typecheck

test: test-engine test-web

test-engine:
	cd engine && uv run pytest

test-web:
	pnpm --filter @naijaledger/web test

format: format-engine format-web

format-engine:
	cd engine && uv run ruff format src tests ../scripts

format-web:
	pnpm format

dev-engine:
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-api

dev-web:
	pnpm dev:web

# Requires engine running on localhost:8000
generate-api:
	pnpm --filter @naijaledger/web generate-api

docker-up:
	docker compose up -d --wait

docker-down:
	docker compose down

docker-ps:
	docker compose ps

docker-config:
	docker compose config

migrate:
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run alembic upgrade head

seed-sources: migrate
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-seed

health-monitor:
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-health-monitor

archive-init:
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-archive-init

fetch-sources: seed-sources archive-init
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-fetch

jobs-enqueue: migrate
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-jobs enqueue

jobs-work: archive-init
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-jobs work --once

# Vertical slice ops wrappers (prefer jobs: fetch_source → normalize_load).
# Product default is full uncapped load. Optional smoke: MAX_ROWS=N make portal-load-*.
# Pacing (not row caps): LOADER_* — see engine/src/naijaledger/finance/loader_pacing.py.
portal-load-ekiti: seed-sources archive-init
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-portal-load --source ekiti $(if $(MAX_ROWS),--max-rows $(MAX_ROWS),)

portal-load-anambra: seed-sources archive-init
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-portal-load --source anambra $(if $(MAX_ROWS),--max-rows $(MAX_ROWS),)

portal-load-osun: seed-sources archive-init
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-portal-load --source osun $(if $(MAX_ROWS),--max-rows $(MAX_ROWS),)

portal-load-kogi: seed-sources archive-init
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-portal-load --source kogi $(if $(MAX_ROWS),--max-rows $(MAX_ROWS),)

portal-load-sokoto: seed-sources archive-init
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-portal-load --source sokoto $(if $(MAX_ROWS),--max-rows $(MAX_ROWS),)

portal-load-benue: seed-sources archive-init
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-portal-load --source benue $(if $(MAX_ROWS),--max-rows $(MAX_ROWS),)

portal-load-adamawa: seed-sources archive-init
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-portal-load --source adamawa $(if $(MAX_ROWS),--max-rows $(MAX_ROWS),)

# Deterministic portal HTML ↔ DB amount integrity (kobo vs naira). Uses latest archive unless HTML_PATH=.
# Works for any HTML portal leaf (Ekiti / Anambra / Osun) — not source-specific display logic.
amount-crosscheck-ekiti:
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-amount-crosscheck --portal ekiti \
		$(if $(HTML_PATH),--html-path $(HTML_PATH),) \
		$(if $(SUPPLIER),--supplier "$(SUPPLIER)",) \
		$(if $(LIMIT),--limit $(LIMIT),)

amount-crosscheck-anambra:
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-amount-crosscheck --portal anambra \
		$(if $(HTML_PATH),--html-path $(HTML_PATH),) \
		$(if $(SUPPLIER),--supplier "$(SUPPLIER)",) \
		$(if $(LIMIT),--limit $(LIMIT),)

amount-crosscheck-osun:
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-amount-crosscheck --portal osun \
		$(if $(HTML_PATH),--html-path $(HTML_PATH),) \
		$(if $(SUPPLIER),--supplier "$(SUPPLIER)",) \
		$(if $(LIMIT),--limit $(LIMIT),)

# Catalog → child artifact loads (Lagos PDF / Jigawa XLSX / Budget Office PDF).
# Optional smoke: MAX_ROWS=N MAX_DOCUMENTS=N make catalog-load-*.
catalog-load-lagos: seed-sources archive-init
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-catalog-load --source lagos \
		$(if $(MAX_ROWS),--max-rows $(MAX_ROWS),) \
		$(if $(MAX_DOCUMENTS),--max-documents $(MAX_DOCUMENTS),)

catalog-load-jigawa: seed-sources archive-init
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-catalog-load --source jigawa \
		$(if $(MAX_ROWS),--max-rows $(MAX_ROWS),) \
		$(if $(MAX_DOCUMENTS),--max-documents $(MAX_DOCUMENTS),)

catalog-load-budget: seed-sources archive-init
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-catalog-load --source budget \
		$(if $(MAX_ROWS),--max-rows $(MAX_ROWS),) \
		$(if $(MAX_DOCUMENTS),--max-documents $(MAX_DOCUMENTS),)

# OCP Data Registry state bulk awards (spec 0041). Requires signed docs/licences/ocp-state-*.md.
# Full uncapped by default. Optional smoke: MAX_RELEASES=N make ocp-load
ocp-load: seed-sources archive-init
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-ocp-load $(if $(MAX_RELEASES),--max-releases $(MAX_RELEASES),)

# GovSpend federal payments (accredited). Full pagination by default.
# Optional smoke: MAX_PAGES=N make govspend-load
govspend-load: seed-sources archive-init
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-govspend-load $(if $(MAX_PAGES),--max-pages $(MAX_PAGES),)

# Rebuild Memgraph finance projection from Postgres (idempotent). Run after portal/ocp load.
# Default path refuses the live graph. Explicit live rebuild:
#   MEMGRAPH_URI=bolt://localhost:7687 make graph-rebuild
# Demo-load sets that live URI itself before rebuild (see demo_load_cli).
graph-rebuild:
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-graph-rebuild

# Refuse demo-load against non-local DATABASE_URL unless DEMO_LOAD_ALLOW_REMOTE=1.
# Heuristic: host must be localhost, 127.0.0.1, or ::1 (compose-oriented local DX only).
demo-load-guard:
	@case "$(DATA_PLANE_DATABASE_URL)" in \
	  *://*@localhost[:/]*|*://*@127.0.0.1[:/]*|*://localhost[:/]*|*://127.0.0.1[:/]*|*@\[::1\][:/]*|*://\[::1\][:/]*) ;; \
	  *) \
	    if [ "$(DEMO_LOAD_ALLOW_REMOTE)" != "1" ]; then \
	      echo "demo-load refused: DATABASE_URL host is not localhost/127.0.0.1/::1."; \
	      echo "  DATABASE_URL=$(DATA_PLANE_DATABASE_URL)"; \
	      echo "This target is for local compose demos only (HTML portals with shipped loaders ≠ national coverage)."; \
	      echo "Override only intentionally: DEMO_LOAD_ALLOW_REMOTE=1 make demo-load"; \
	      exit 1; \
	    fi; \
	    echo "demo-load: DEMO_LOAD_ALLOW_REMOTE=1 set; proceeding despite non-local DATABASE_URL." ;; \
	esac

# Inspect which startup sources are ready (no fetch). Registry lives in Python —
# see engine/src/naijaledger/finance/demo_load_registry.py.
demo-load-list:
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-demo-load --list

# Opt-in fixture sightings (spec 0054 / #278). Requires AWARD_ID with an existing place pin.
# Never invents coordinates. Not part of demo-load/startup.
news-enhancer-ingest:
	@test -n "$(OUTLET)" || (echo "Usage: make news-enhancer-ingest OUTLET=punch|vanguard"; exit 1)
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-news-enhancer \
		--outlet $(OUTLET)

# Opt-in NASS Senate/House PDF ingest. Pace chambers; do not publish without human review.
nass-enhancer-ingest:
	@test -n "$(CHAMBER)" || (echo "Usage: make nass-enhancer-ingest CHAMBER=senate|house|both"; exit 1)
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-nass-enhancer \
		--chamber $(CHAMBER)

site-evidence-demo:
	@test -n "$(AWARD_ID)" || (echo "Usage: make site-evidence-demo AWARD_ID=<uuid>"; exit 1)
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" uv run naijaledger-site-evidence-demo \
		--award-id $(AWARD_ID)

# Local startup readiness (idempotent; safe to re-run). Runs every *ready* registry
# entry uncapped by default: HTML portals, naijaledger-ocp-load, naijaledger-govspend-load,
# then graph-rebuild. Sequential; HTTP pacing/backoff via loader_pacing (#290 on main).
# Optional smoke caps only: MAX_ROWS / MAX_RELEASES / MAX_PAGES.
# Partial source failure warns and continues; exits non-zero only if every ready source
# fails. graph-rebuild failure fails the target.
# Opt-in for new sources: do NOT edit this recipe — extend the Python registry.
demo-load: demo-load-guard seed-sources archive-init
	cd engine && DATABASE_URL="$(DATA_PLANE_DATABASE_URL)" \
		uv run naijaledger-demo-load \
		$(if $(MAX_ROWS),--max-rows $(MAX_ROWS),) \
		$(if $(MAX_RELEASES),--max-releases $(MAX_RELEASES),) \
		$(if $(MAX_PAGES),--max-pages $(MAX_PAGES),)

bootstrap-demo: demo-load

# After docker-up: schema + source catalog + archive + all-sources demo-load (local startup).
# Escape hatch for empty-stack work: SKIP_DEMO_LOAD=1 make bootstrap
# DEMO_LOAD=1 / DEMO=1 retained as no-ops (load is now the default).
bootstrap: seed-sources archive-init
ifneq (,$(filter 1,$(SKIP_DEMO_LOAD)))
	@echo "bootstrap: SKIP_DEMO_LOAD=1 — migrate/seed/archive only (no startup fetch)."
	@echo "Note: Explore/Map/Graph stay empty until you run make demo-load (or omit SKIP_DEMO_LOAD)."
else
	$(MAKE) demo-load
endif

# One-command local data plane + all-sources demo load (founder / local-run path).
# Does not start long-running app processes — then: make dev-engine & make dev-web.
# docker-up uses --wait so healthchecks pass before bootstrap/demo-load.
local-up: docker-up
	$(MAKE) bootstrap
ifneq (,$(filter 1,$(SKIP_DEMO_LOAD)))
	@echo "local-up complete (compose + bootstrap; SKIP_DEMO_LOAD=1 — no startup fetch)."
else
	@echo "local-up complete (compose + all-sources demo-load)."
endif
	@echo "Next: make dev-engine   # :8000"
	@echo "      make dev-web      # :5173"

# Read-only smoke against an already running local stack. Does not start or reload apps.
QA_WEB_URL ?= http://127.0.0.1:5173
QA_ENGINE_URL ?= http://127.0.0.1:8000
qa-smoke:
	python3 scripts/qa_functional_smoke.py --web "$(QA_WEB_URL)" --engine "$(QA_ENGINE_URL)" --require-rows
	cd web && QA_WEB_URL="$(QA_WEB_URL)" pnpm test:e2e
