.PHONY: sync lint format test audit local-api local-watcher local-web db-up db-down reset-qa

sync:
	uv sync

lint:
	uv run ruff check backend

format:
	uv run ruff format backend
	uv run ruff check --fix backend

test:
	uv run pytest -v

audit:
	uv run python backend/scripts/audit_checks.py
	cd frontend && pnpm exec eslint . --max-warnings=0 && pnpm exec tsc --noEmit

local-api:
	APP_ENV=local uv run uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000

local-watcher:
	APP_ENV=local PYTHONPATH=backend uv run python -m app.agent.watcher --base-url http://127.0.0.1:8000

local-web:
	cd frontend && pnpm dev

db-up:
	docker compose up -d --build postgres

db-down:
	docker compose down

reset-qa:
	APP_ENV=local PYTHONPATH=backend uv run python backend/scripts/reset_qa_state.py
