# --- Base stage ---
FROM python:3.13-slim AS base

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml uv.lock* ./

# --- Dev stage ---
FROM base AS dev

RUN uv sync
COPY . .

CMD ["uv", "run", "python", "-m", "launchpad"]

# --- Prod stage ---
FROM base AS prod

RUN uv sync --no-dev
COPY src/ ./src/
COPY migrations/ ./migrations/
COPY alembic.ini ./

CMD ["uv", "run", "python", "-m", "launchpad"]
