.PHONY: install test lint format typecheck ci migrate migrate-down dev clean

install:
	uv sync

test:
	uv run pytest tests/unit/ -v

test-all:
	uv run pytest -v

test-integration:
	uv run pytest tests/integration/ -v

lint:
	uv run ruff check .

lint-fix:
	uv run ruff check --fix .

format:
	uv run ruff format .

format-check:
	uv run ruff format --check .

typecheck:
	uv run ty check src/

ci: lint format-check typecheck test

migrate:
	uv run alembic upgrade head

migrate-down:
	uv run alembic downgrade -1

migrate-new:
	uv run alembic revision --autogenerate -m "$(MSG)"

dev:
	docker compose up -d

dev-down:
	docker compose down

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .ruff_cache -exec rm -rf {} + 2>/dev/null || true
	rm -rf .coverage htmlcov/
