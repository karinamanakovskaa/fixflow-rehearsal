# FixFlow — Karina Manakovskaia

> Demo video: _to be added_

FixFlow is a multi-tenant field-service platform: a Python API with PostgreSQL, a Next.js web app
and a Flutter Android app (in progress).

## Requirements

- Docker Desktop (Compose v2+)
- For running checks on the host: [uv](https://docs.astral.sh/uv/) ≥ 0.13, [Bun](https://bun.sh) 1.4.x,
  Git Bash on Windows

## Quick start

```bash
cp .env.example .env            # demo-only values; adjust ports if they are busy
docker compose up --build -d    # starts db, backend (runs migrations), web
```

| What | URL |
|---|---|
| Web | http://localhost:3000 (shows the API readiness status) |
| API docs (OpenAPI) | http://localhost:8000/docs |
| Liveness | http://localhost:8000/api/v1/health/live |
| Readiness (checks the DB) | http://localhost:8000/api/v1/health/ready |

Ports are configurable in `.env`: `API_PORT` (8000), `WEB_PORT` (3000), `DB_PORT` (5432).
If you change `API_PORT`, also set `NEXT_PUBLIC_API_URL` and `CORS_ORIGINS` accordingly and rebuild `web`.

Migrations run automatically when the backend starts (`alembic upgrade head`). To run them by hand:

```bash
docker compose exec backend alembic upgrade head
```

## Verification

```bash
./scripts/verify-all.sh
```

It starts the `db` service if needed (`docker compose up -d --wait db`), then runs:

- backend: `uv sync --frozen`, `ruff check`, `ruff format --check`, `ty check`, `pytest`
  (against a separate `fixflow_test` database; the suite refuses any DB name not ending in `_test`);
- web: `bun install --frozen-lockfile`, `lint`, `typecheck`, `test:ci`, `build`;
- mobile: not implemented yet.

Recorded results: [docs/VERIFICATION.md](docs/VERIFICATION.md). Requirement status:
[docs/PROGRESS.md](docs/PROGRESS.md).

## Layout

```
backend/   FastAPI app (app/), Alembic migrations (alembic/), tests (tests/), Dockerfile
web/       Next.js app (src/), Vitest tests, Dockerfile
scripts/   verify-all.sh
docs/      progress tracker and verification log
compose.yaml, .env.example
```
