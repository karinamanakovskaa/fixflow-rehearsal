# Verification log

Manual checks that back `DONE` statuses in `docs/PROGRESS.md`, with the real output.
Automated checks run through `./scripts/verify-all.sh`.

## Phase 1 — skeleton (2026-11-13)

Environment: Windows 11, Docker 29.9.3 / Compose v5.7.0, uv 0.13.8, Bun 1.4.4.

### Stack starts with healthchecks, no sleeps (TECH-04, TECH-07)

```console
$ docker compose up --build -d --wait
...
 Container fixflow-db-1 Healthy
 Container fixflow-backend-1 Healthy
 Container fixflow-web-1 Healthy
$ docker compose ps --format "table {{.Service}}\t{{.Status}}\t{{.Ports}}"
SERVICE   STATUS                    PORTS
backend   Up 12 seconds (healthy)   0.0.0.0:8000->8000/tcp
db        Up 9 minutes (healthy)    0.0.0.0:5432->5432/tcp
web       Up 6 seconds (healthy)    0.0.0.0:3000->3000/tcp
```

`backend` waits for `db: service_healthy` (pg_isready); `web` waits for `backend: service_healthy`
(`/api/v1/health/ready`). Host ports come from `API_PORT`, `WEB_PORT`, `DB_PORT`.

### Liveness / readiness, DB down and back (API-08, TECH-07)

```console
$ curl -s -w " -> %{http_code}\n" localhost:8000/api/v1/health/ready
{"status":"ok","database":"ok"} -> 200
$ docker compose stop db
$ curl -s -w " -> %{http_code}\n" localhost:8000/api/v1/health/ready
{"error":{"code":"DB_UNAVAILABLE","message":"Database is not reachable","details":{},"request_id":"5f898c2243174c7985631061502f8193"}} -> 503
$ curl -s -w " -> %{http_code}\n" localhost:8000/api/v1/health/live
{"status":"ok"} -> 200
$ docker compose start db && docker compose up -d --wait db
$ curl -s -w " -> %{http_code}\n" localhost:8000/api/v1/health/ready
{"status":"ok","database":"ok"} -> 200
```

### Migrations applied on start, data survives DB restart (TECH-06)

```console
$ docker compose exec -T db psql -U fixflow -d fixflow -tAc \
    "select extname from pg_extension where extname='btree_gist'; select version_num from alembic_version;"
btree_gist
0001_extensions
# after `docker compose stop db` / `start db`:
$ docker compose exec -T db psql -U fixflow -d fixflow -tAc "select version_num from alembic_version"
0001_extensions
```

### Test database guard

```console
$ TEST_DATABASE_URL=postgresql+psycopg://fixflow:...@localhost:5432/fixflow uv run pytest -q; echo "exit=$?"
Exit: Refusing to run: TEST_DATABASE_URL database 'fixflow' must end with '_test'
exit=2
```

### verify-all.sh (QA-05, backend + web)

```console
$ ./scripts/verify-all.sh
==> database: start db service if needed and wait until healthy
==> backend
All checks passed!            # ruff check
15 files already formatted    # ruff format --check
All checks passed!            # ty check
6 passed, 1 warning           # pytest
==> web
$ eslint . --max-warnings=0
$ next typegen && tsc --noEmit
 Test Files  1 passed (1)
      Tests  3 passed (3)
$ next build
✓ Compiled successfully
==> mobile: SKIPPED (not implemented yet)
All checks passed.
```

The remaining pytest warning is a Starlette deprecation notice inside `fastapi.testclient`
(it suggests a different HTTP client package); it does not affect results.
