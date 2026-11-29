SHELL := /bin/bash
COMPOSE := docker compose -f infra/docker/compose.yml --env-file .env

.PHONY: help install env lint typecheck test test-py test-web infra-up infra-down infra-check migrate dev e2e samples licences

help:  ## Show targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

env:  ## Create .env from .env.example if missing
	@test -f .env || cp .env.example .env

install: env  ## Install Python and JS dependencies and git hooks
	uv sync
	pnpm install
	uv run pre-commit install || pre-commit install

lint:  ## Lint and format-check everything
	uv run ruff check .
	uv run ruff format --check .
	pnpm -r --if-present lint

typecheck:  ## Type-check Python and TypeScript
	uv run mypy apps packages samples scripts
	pnpm -r --if-present typecheck

test: test-py test-web  ## Run all unit and integration tests

test-py:
	uv run pytest

test-web:
	pnpm --filter @storey/web --filter @storey/dashboard-spec test

infra-up: env  ## Start Postgres, Valkey, Keycloak and LiteLLM in Docker
	$(COMPOSE) up -d --wait

infra-down:  ## Stop the Docker dev stack
	$(COMPOSE) down

infra-check:  ## Check the Docker dev stack is healthy
	./scripts/infra-check.sh

migrate:  ## Apply database migrations
	cd apps/api && uv run alembic upgrade head

dev: infra-up migrate  ## Run the whole app locally (infra in Docker, apps native)
	pnpm exec concurrently -n api,worker,web -c blue,magenta,green \
	  "cd apps/api && uv run uvicorn storey_api.main:app --reload --port 8000" \
	  "cd apps/worker && uv run arq storey_worker.main.WorkerSettings" \
	  "pnpm --filter @storey/web dev"

e2e:  ## Run Playwright end-to-end tests (needs `make dev` running)
	pnpm --filter @storey/e2e test

samples:  ## Regenerate synthetic sample datasets
	uv run python samples/real-estate/generate.py

licences:  ## Check shipped dependencies against the licence policy (ADR 0011)
	uv run python scripts/check_licences.py
