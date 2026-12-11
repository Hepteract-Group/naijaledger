.PHONY: install install-engine install-web lint typecheck test format dev-engine dev-web generate-api docker-up docker-down docker-ps docker-config migrate seed-sources health-monitor archive-init fetch-sources jobs-enqueue jobs-work portal-load-ekiti portal-load-anambra portal-load-osun amount-crosscheck-ekiti amount-crosscheck-anambra amount-crosscheck-osun ocp-load graph-rebuild demo-load-guard demo-load bootstrap-demo bootstrap

DATABASE_URL ?= postgresql+psycopg://naijaledger:naijaledger@localhost:5432/naijaledger
export DATABASE_URL

install: install-engine install-web

install-engine:
	cd engine && uv sync --all-extras

install-web:
	pnpm install

lint: lint-engine lint-web

lint-engine:
	cd engine && uv run ruff check src tests
	cd engine && uv run ruff format --check src tests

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
	cd engine && uv run ruff format src tests

format-web:
	pnpm format

dev-engine:
	cd engine && uv run naijaledger-api

dev-web:
	pnpm dev:web

# Requires engine running on localhost:8000
generate-api:
	pnpm --filter @naijaledger/web generate-api

docker-up:
	docker compose up -d

docker-down:
	docker compose down

docker-ps:
	docker compose ps

docker-config:
	docker compose config

migrate:
	cd engine && uv run alembic upgrade head

seed-sources: migrate
	cd engine && uv run naijaledger-seed

health-monitor:
	cd engine && uv run naijaledger-health-monitor

archive-init:
	cd engine && uv run naijaledger-archive-init

fetch-sources: seed-sources archive-init
	cd engine && uv run naijaledger-fetch

jobs-enqueue: migrate
	cd engine && uv run naijaledger-jobs enqueue

jobs-work: archive-init
	cd engine && uv run naijaledger-jobs work --once

# Vertical slice ops wrapper (prefer jobs: fetch_source → normalize_load).
portal-load-ekiti: seed-sources archive-init
	cd engine && uv run naijaledger-portal-load --source ekiti --max-rows $${MAX_ROWS:-100}

portal-load-anambra: seed-sources archive-init
	cd engine && uv run naijaledger-portal-load --source anambra --max-rows $${MAX_ROWS:-100}

portal-load-osun: seed-sources archive-init
	cd engine && uv run naijaledger-portal-load --source osun --max-rows $${MAX_ROWS:-100}

# Deterministic portal HTML ↔ DB amount integrity (kobo vs naira). Uses latest archive unless HTML_PATH=.
# Works for any HTML portal leaf (Ekiti / Anambra / Osun) — not source-specific display logic.
amount-crosscheck-ekiti:
	cd engine && uv run naijaledger-amount-crosscheck --portal ekiti \
		$(if $(HTML_PATH),--html-path $(HTML_PATH),) \
		$(if $(SUPPLIER),--supplier "$(SUPPLIER)",) \
		$(if $(LIMIT),--limit $(LIMIT),)

amount-crosscheck-anambra:
	cd engine && uv run naijaledger-amount-crosscheck --portal anambra \
		$(if $(HTML_PATH),--html-path $(HTML_PATH),) \
		$(if $(SUPPLIER),--supplier "$(SUPPLIER)",) \
		$(if $(LIMIT),--limit $(LIMIT),)

amount-crosscheck-osun:
	cd engine && uv run naijaledger-amount-crosscheck --portal osun \
		$(if $(HTML_PATH),--html-path $(HTML_PATH),) \
		$(if $(SUPPLIER),--supplier "$(SUPPLIER)",) \
		$(if $(LIMIT),--limit $(LIMIT),)

# OCP Data Registry state bulk awards (spec 0041). Requires signed docs/licences/ocp-state-*.md.
# Optional: MAX_RELEASES=N make ocp-load
ocp-load: seed-sources archive-init
	cd engine && uv run naijaledger-ocp-load $(if $(MAX_RELEASES),--max-releases $(MAX_RELEASES),)

# Rebuild Memgraph finance projection from Postgres (idempotent). Run after portal/ocp load.
graph-rebuild:
	cd engine && uv run naijaledger-graph-rebuild

# Refuse demo-load against non-local DATABASE_URL unless DEMO_LOAD_ALLOW_REMOTE=1.
# Heuristic: host must be localhost, 127.0.0.1, or ::1 (compose-oriented local DX only).
demo-load-guard:
	@case "$(DATABASE_URL)" in \
	  *://*@localhost[:/]*|*://*@127.0.0.1[:/]*|*://localhost[:/]*|*://127.0.0.1[:/]*|*@\[::1\][:/]*|*://\[::1\][:/]*) ;; \
	  *) \
	    if [ "$(DEMO_LOAD_ALLOW_REMOTE)" != "1" ]; then \
	      echo "demo-load refused: DATABASE_URL host is not localhost/127.0.0.1/::1."; \
	      echo "  DATABASE_URL=$(DATABASE_URL)"; \
	      echo "This target is for local compose demos only (bounded Ekiti sample ≠ national coverage)."; \
	      echo "Override only intentionally: DEMO_LOAD_ALLOW_REMOTE=1 make demo-load"; \
	      exit 1; \
	    fi; \
	    echo "demo-load: DEMO_LOAD_ALLOW_REMOTE=1 set; proceeding despite non-local DATABASE_URL." ;; \
	esac

# One-shot local demo readiness (idempotent; safe to re-run). Opt-in only — not wired to docker-up/dev-*.
# After seed-sources + archive-init: bounded Ekiti portal-load (MAX_ROWS default 100) + graph-rebuild.
# Demo seed ≠ national coverage (see multi-state loaders #189/#198).
demo-load: demo-load-guard portal-load-ekiti graph-rebuild
	@echo "demo-load complete (bounded Ekiti portal + graph)."
	@echo "Note: demo seed ≠ national coverage — Explore/Map/Graph show an Ekiti sample, not all states."

bootstrap-demo: demo-load

# After docker-up: schema + source catalog + archive bucket (no portal fetch by default).
# Opt-in demo: DEMO_LOAD=1 make bootstrap  (DEMO=1 accepted as synonym)
bootstrap: seed-sources archive-init
ifneq (,$(filter 1,$(DEMO_LOAD) $(DEMO)))
	$(MAKE) demo-load
else
	@echo "bootstrap: migrate/seed/archive done. For Explore/Map/Graph demo data: make demo-load (or DEMO_LOAD=1 make bootstrap)"
	@echo "Note: demo seed ≠ national coverage."
endif
