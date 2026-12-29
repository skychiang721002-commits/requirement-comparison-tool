.PHONY: backend-install backend-install-embedding backend-migrate backend-dev backend-test frontend-install frontend-dev frontend-build test

PYTHON ?= backend/.venv/bin/python
ALEMBIC ?= backend/.venv/bin/alembic
UVICORN ?= backend/.venv/bin/uvicorn
PYTEST ?= backend/.venv/bin/pytest
RUFF ?= backend/.venv/bin/ruff

backend-install:
	cd backend && uv venv .venv && uv pip install --python .venv/bin/python -e ".[dev]"

backend-install-embedding:
	cd backend && uv pip install --python .venv/bin/python -e ".[embedding]"

backend-migrate:
	cd backend && .venv/bin/alembic upgrade head

backend-dev:
	cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000

backend-test:
	cd backend && .venv/bin/pytest -v && .venv/bin/ruff check app tests

frontend-install:
	cd frontend && npm install

frontend-dev:
	cd frontend && npm run dev

frontend-build:
	cd frontend && npx tsc --noEmit && npm run build

test: backend-test frontend-build
