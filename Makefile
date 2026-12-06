SHELL := /bin/bash
COMPOSE := docker compose
CLI := $(COMPOSE) run --rm cli
BACKEND := $(COMPOSE) run --rm --no-deps --entrypoint "" cli
SNAPSHOT ?= corpus
ACQUIRE_START ?= 2022-01-01
RUN_LABEL ?= full
NB_PROFILE ?= smoke

.PHONY: setup up down reset-data acquire ingest seed-demo replay-demo reset-replay process-jobs status logs \
	test test-integration test-frontend lint typecheck benchmark benchmark-index benchmark-reverse \
	notebooks-setup notebooks-smoke notebooks-run notebooks-report models validate-curated host-venv \
	web-setup web-dev web-build web-demo

setup:
	@command -v docker >/dev/null || { echo "Docker is required"; exit 1; }
	@docker compose version >/dev/null || { echo "Docker Compose v2 is required"; exit 1; }
	@test -f .env || ./scripts/create_env.sh
	@mkdir -p data/raw data/manifests data/normalized data/images artifacts/runs artifacts/notebooks
	@ls data/manifests/cpsc-*.json >/dev/null 2>&1 && echo "Snapshot manifest present" || echo "No snapshot yet: run make acquire"
	$(COMPOSE) build
	$(COMPOSE) --profile models run --rm models

models:
	$(COMPOSE) --profile models run --rm models

up:
	$(COMPOSE) up -d --build postgres qdrant migrate api worker frontend
	./scripts/wait_ready.sh

down:
	$(COMPOSE) down

reset-data:
	@read -p "This deletes PostgreSQL and Qdrant volumes. Type DELETE to continue: " answer && [ "$$answer" = "DELETE" ]
	$(COMPOSE) down -v

acquire:
	$(CLI) acquire --start $(ACQUIRE_START)

validate-curated:
	$(CLI) validate-curated --snapshot $(SNAPSHOT)

ingest:
	$(CLI) ingest --snapshot $(SNAPSHOT) --exclude-demo-replay

process-jobs:
	$(CLI) process-jobs

seed-demo:
	$(CLI) seed-demo

replay-demo:
	$(CLI) replay-demo --snapshot $(SNAPSHOT)

reset-replay:
	$(CLI) reset-replay

status:
	$(CLI) status

logs:
	$(COMPOSE) logs -f --tail=100 api worker

lint:
	$(BACKEND) ruff check app tests research
	$(BACKEND) ruff format --check app tests research
	cd frontend && npm run lint
	cd web && npm run lint
	python3 scripts/check_no_comments.py

typecheck:
	$(BACKEND) mypy
	cd frontend && npm run typecheck
	cd web && npm run typecheck

test:
	$(BACKEND) pytest -q
	cd frontend && npm run test
	cd web && npm test

test-integration:
	$(COMPOSE) --profile test up -d postgres qdrant-test
	$(COMPOSE) run --rm --entrypoint "" -e QDRANT_URL=http://qdrant-test:6333 -e TEST_DATABASE=recallshield_test cli \
		pytest -q -m integration -o addopts=""

test-frontend:
	cd frontend && npm run test && npx playwright test

benchmark:
	$(BACKEND) python -m research.evaluate --config research/configs/benchmark.yaml --label $(RUN_LABEL)

benchmark-index:
	$(BACKEND) python -m research.index_bench --config research/configs/index_bench.yaml --label $(RUN_LABEL)

benchmark-reverse:
	$(BACKEND) python -m research.reverse_bench --config research/configs/reverse_bench.yaml --label $(RUN_LABEL)

host-venv:
	cd backend && uv sync --all-groups

notebooks-setup: host-venv
	cd backend && uv run --all-groups python -m ipykernel install --user --name recallshield --display-name "RecallShield (Python 3.12)"

notebooks-smoke:
	./scripts/run_notebooks.sh smoke

notebooks-run:
	./scripts/run_notebooks.sh full

notebooks-report:
	./scripts/run_notebooks.sh report

web-setup:
	cd web && npm ci

web-dev:
	cd web && EXPO_PUBLIC_API_URL=http://localhost:8000 npx expo start --web --port 8090

web-build:
	cd web && rm -rf dist && EXPO_PUBLIC_API_URL=http://localhost:8000 npx expo export --platform web --output-dir dist
	cd web && node scripts/serve-web.mjs dist 8090

web-demo:
	@set -a; . ./.env; set +a; \
	cd web && rm -rf dist && EXPO_PUBLIC_API_URL=http://localhost:8000 \
	EXPO_PUBLIC_DEMO_EMAIL="$$DEMO_USER_EMAIL" EXPO_PUBLIC_DEMO_PASSWORD="$$DEMO_USER_PASSWORD" \
	npx expo export --platform web --output-dir dist
	cd web && node scripts/serve-web.mjs dist 8090
