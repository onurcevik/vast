# VAST developer shortcuts. Requires GNU Make + Python 3.11+.
# Windows: use WSL, Git Bash, or run the commands from README manually.

.PHONY: help install test lint check migrate migrate-down api worker docker-up

PY := .venv/bin

help:
	@echo "Targets:"
	@echo "  make install      - create .venv and pip install -e '.[dev]'"
	@echo "  make test         - pytest -v"
	@echo "  make lint         - ruff check src/ tests/"
	@echo "  make check        - lint + test"
	@echo "  make migrate      - alembic upgrade head"
	@echo "  make migrate-down - alembic downgrade -1"
	@echo "  make api          - uvicorn API with reload (needs Redis for full stack)"
	@echo "  make worker       - celery worker (needs Redis)"
	@echo "  make docker-up    - docker compose up --build"

.venv/bin/python:
	python3 -m venv .venv

install: .venv/bin/python
	$(PY)/pip install -U pip
	$(PY)/pip install -e ".[dev]"

test:
	@test -x $(PY)/pytest || (echo "Run: make install"; exit 1)
	$(PY)/pytest -v

lint:
	@test -x $(PY)/ruff || (echo "Run: make install"; exit 1)
	$(PY)/ruff check src/ tests/

check: lint test

migrate:
	@test -x $(PY)/alembic || (echo "Run: make install"; exit 1)
	$(PY)/alembic upgrade head

migrate-down:
	@test -x $(PY)/alembic || (echo "Run: make install"; exit 1)
	$(PY)/alembic downgrade -1

api:
	@test -x $(PY)/uvicorn || (echo "Run: make install"; exit 1)
	$(PY)/uvicorn vast.api.app:app --reload --host 0.0.0.0 --port 8000

worker:
	@test -x $(PY)/celery || (echo "Run: make install"; exit 1)
	$(PY)/celery -A vast.tasks.celery_app:celery worker --loglevel=info

docker-up:
	docker compose up --build
