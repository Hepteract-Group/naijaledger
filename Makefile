.PHONY: install install-engine install-web lint typecheck test format dev-engine dev-web generate-api docker-up docker-down docker-ps docker-config migrate seed-sources health-monitor archive-init fetch-sources jobs-enqueue jobs-work portal-load-ekiti portal-load-anambra ocp-load graph-rebuild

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

# Vertical slice ops wrappers (prefer jobs: fetch_source → normalize_load).
portal-load-ekiti: seed-sources archive-init
	cd engine && uv run naijaledger-portal-load --source ekiti --max-rows $${MAX_ROWS:-100}

portal-load-anambra: seed-sources archive-init
	cd engine && uv run naijaledger-portal-load --source anambra --max-rows $${MAX_ROWS:-100}

# OCP Data Registry state bulk awards (spec 0041). Requires signed docs/licences/ocp-state-*.md.
# Optional: MAX_RELEASES=N make ocp-load
ocp-load: seed-sources archive-init
	cd engine && uv run naijaledger-ocp-load $(if $(MAX_RELEASES),--max-releases $(MAX_RELEASES),)

# Rebuild Memgraph finance projection from Postgres (idempotent). Run after portal/ocp load.
graph-rebuild:
	cd engine && uv run naijaledger-graph-rebuild
