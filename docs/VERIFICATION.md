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

## Phase 2 — data model, auth, organizations (2026-11-13)

### Automated

```console
$ cd backend && uv run ruff check . && uv run ruff format --check . && uv run ty check . && uv run pytest -q
All checks passed!
43 files already formatted
All checks passed!
70 passed, 1 warning in 41s
```

Covered: login/logout web + mobile, expired / revoked / missing / malformed sessions → 401,
argon2id storage, Origin check, rate limit (sequential, per IP, concurrent threads), X-Org-Id
required, foreign org → 404, per-org roles, disabled membership / user, admin endpoints with
audit before/after, LAST_ADMIN under concurrency, DB constraints (composite FKs, append-only
audit, `on_hand >= 0`, no overlapping assignments, unique `client_command_id`), idempotent seed.

### Migration round trip (scratch database)

`alembic upgrade head` → `alembic check` ("No new upgrade operations detected") →
`downgrade 0001_extensions` → `upgrade head` all succeed.

### Manual check on the compose stack

```console
$ docker compose up --build -d --wait
backend-1  | INFO  [alembic.runtime.migration] Running upgrade 0001_extensions -> 0002_core_schema
$ docker compose exec backend uv run python -m app.cli seed
Seed complete: organizations=2, users=9, memberships=10, skills=5, categories=3
$ docker compose exec backend uv run python -m app.cli seed      # second run: no duplicates
Seed complete: organizations=2, users=9, memberships=10, skills=5, categories=3
$ docker compose exec db psql -U fixflow -d fixflow -tAc "select count(*) from users"
9
```

| Request | Result |
|---|---|
| login admin.a (mobile) | 200, token + one ADMIN membership |
| `GET /admin/settings`, own org | 200 |
| same, `X-Org-Id` of the other org | 404 `ORG_NOT_FOUND` |
| same, no `X-Org-Id` | 400 `ORG_HEADER_REQUIRED` |
| login multi (web) | 200, `set-cookie: fixflow_session=...; HttpOnly; Max-Age=43200; Path=/; SameSite=lax` |
| logout, then `/me` with the same token | 204, then 401 `SESSION_REVOKED` |
| wrong password | 401 `INVALID_CREDENTIALS` |

Backend logs contained 0 occurrences of the passwords used. `audit_events` afterwards:

```console
      action       | object_type |                         after                                |     ip
-------------------+-------------+--------------------------------------------------------------+------------
 auth.logout       | user        | {"client": "mobile", "session_id": "194fa112-..."}           | 172.18.0.1
 auth.login_failed | user        | {"email": "admin.b@demo.fixflow.local", "reason": "bad_credentials"} | 172.18.0.1
```

## Phase 1b — Android skeleton (2026-11-13)

Environment: Windows 11, Flutter 3.50.0 stable (Dart 3.14.0), Android NDK 28.2.13676358,
emulator `Pixel_8` (`emulator-5554`), API from `docker compose up -d`.

```console
$ cd mobile
$ flutter analyze
No issues found!
$ flutter test
00:03 +6: All tests passed!
$ flutter build apk --debug
√ Built build\app\outputs\flutter-apk\app-debug.apk
$ adb -s emulator-5554 install -r build/app/outputs/flutter-apk/app-debug.apk
Success
$ adb -s emulator-5554 shell monkey -p kg.fixflow.fixflow_technician -c android.intent.category.LAUNCHER 1
```

Manual check on the emulator (default address `http://10.0.2.2:8000`, no `--dart-define`):

| Step | Result |
|---|---|
| App start, backend running | "FixFlow Technician", green "API ready", `API: http://10.0.2.2:8000` |
| `docker compose stop backend`, tap "Check again" | red "API not ready", "Cannot connect to the API" |
| `docker compose start backend`, tap "Check again" | green "API ready" again |

Automated widget tests (`mobile/test/home_screen_test.dart`, fake Dio adapter, no network):
200 → "API ready"; 503 `DB_UNAVAILABLE` → "API not ready" + code; connection error →
"Cannot connect to the API"; "Check again" re-runs the probe; invalid URL rejected on the
settings screen, valid URL saved and used for the next request; URL normalization.

### verify-all.sh (QA-05, backend + web + mobile)

```console
$ ./scripts/verify-all.sh
==> backend   ... 70 passed
==> web       ... Tests 3 passed (3), build compiled successfully
==> mobile    ... No issues found! / All tests passed! (6) / Built app-debug.apk
All checks passed.
```

## Fix — login from Swagger UI (2026-11-13)

Bug: `POST /api/v1/auth/login` from http://localhost:8000/docs returned `403 ORIGIN_NOT_ALLOWED`
(the browser sends `Origin: http://localhost:8000`, which is not in `CORS_ORIGINS`). Now the API's
own origin is accepted; tests in `backend/tests/test_auth.py` (own origin → 200 for login and
logout; `http://evil.example`, other port, other scheme, `localhost:8000.evil.example` → 403).
The two "own origin" tests fail on the previous code and pass now. Backend: 76 passed.

Against the rebuilt container:

```console
Origin http://localhost:8000 -> 200
Origin http://evil.example   -> 403 ORIGIN_NOT_ALLOWED
Origin http://localhost:3000 -> 200
```

## Phase 3 — assets, requests, lifecycle (2026-11-13)

### Automated

```console
$ cd backend && uv run ruff check . && uv run ruff format --check . && uv run ty check . && uv run pytest -q
All checks passed!
66 files already formatted
All checks passed!
537 passed, 1 warning in 59.07s
```

New tests:

- `tests/test_lifecycle_rules.py` — the checks from the hand-written draft plus all
  10 × 10 statuses × 4 roles compared with the spec (400 cases), reason/note rules, PM dates.
- `tests/test_transitions_api.py` — all 26 allowed (move, role) pairs succeed and write history +
  audit; all 85 moves outside the table → 409; all 30 wrong-role attempts → 403; ownership,
  reasons, notes, assignment side effects, stale `expected_status`.
- `tests/test_transition_concurrency.py` — 8 parallel identical transitions → exactly one 200;
  customer cancel vs dispatcher triage → one wins; a transition waits on a held row lock and then
  fails with 409. Mutation check: with `with_for_update` removed from
  `services/request_access.py::get_visible_request`, all three tests fail.
- `tests/test_requests_api.py` — REQ-02 boundaries, foreign ids → 404, visibility per role,
  pagination limits, search, filters, sorting, triage, duplicates, idempotent triage notes,
  allowed actions, timeline.
- `tests/test_assets_api.py` — properties/assets CRUD and roles, unique code per org, RETIRED final,
  asset history, asset page.

### Migration

`alembic upgrade head` → `alembic check` ("No new upgrade operations detected") →
`downgrade 0002_core_schema` → `upgrade head` on the test database; the rebuilt backend container
reports `0003_phase3_requests (head)`.

### Manual check on the compose stack (demo users)

Dispatcher creates a property for `customer.a` and an asset; the customer creates a request; the
dispatcher triages it:

```console
created: SUBMITTED actions=['CANCELED']        # customer may only cancel
triage: TRIAGED
skip to IN_PROGRESS: 409                        # ILLEGAL_TRANSITION
customer cancel TRIAGED: 403                    # TRANSITION_FORBIDDEN_FOR_ROLE
customer list total: 1                          # own requests only
timeline: ['CREATED', 'STATUS_CHANGED']
```

## Phase 4 — technicians, availability, assignments (2026-11-13)

### Automated

```console
$ cd backend && uv run ruff check . && uv run ruff format --check . && uv run ty check . && uv run pytest -q
All checks passed!
78 files already formatted
All checks passed!
597 passed, 1 warning in 135.94s (0:02:15)
```

New tests:

- `tests/test_slots.py` — the author's `slots_draft.py` checks (overlaps, free slots), same values.
- `tests/test_availability.py` — UTC ↔ Asia/Bishkek, visit across local midnight, "whole visit
  inside one interval", half-open overlap, local day/week bounds.
- `tests/test_scheduling_api.py` — assign (status + history + audit + assignment row with the
  org timezone), 11–12 vs 11:30–12:30 → 409, 11–12 and 12–13 both OK, missing skill → 409
  `MISSING_SKILLS`, start in the past → 422 `START_IN_PAST`, < 30 min, outside availability,
  time off, disabled technician/membership (ROLE-05), other org → 404, wrong status → 409,
  roles → 403; reschedule (from SCHEDULED and ACCEPTED, failed reschedule changes nothing),
  decline → reassign keeps both rows, completed/canceled visits kept; candidates (reasons,
  load, ordering, same codes as the assignment answer); day/week schedule, technician sees only
  self, conflicts for time off / disabled technician; admin availability and time off.
- `tests/test_assignment_concurrency.py` — two overlapping assignments of one technician from
  two threads (own sessions) → exactly one 201, one 409; six parallel attempts on one slot →
  one 201; one request assigned twice in parallel → one 201; deterministic race where the
  rival row is invisible to the pre-check and the EXCLUDE constraint decides → 409
  `ASSIGNMENT_CONFLICT`, whole command rolled back.
  Mutation check: with `ex_assignments_no_overlap` dropped in `fixflow_test`, the six-thread and
  the deterministic tests fail; after restoring the constraint all four pass.
- `tests/test_seed.py` — technicians get working hours or their listed exception, the vacation
  dates are inclusive in Asia/Bishkek, the seed stays idempotent.

### Migration

On the test database: `alembic check` → "No new upgrade operations detected";
`downgrade 0003_phase3_requests` → `upgrade head` → `0004_phase4_scheduling (head)`. The rebuilt
backend container reports `0004_phase4_scheduling (head)`; `python -m app.cli seed` →
`technicians=6, time_off=1`.

### Manual check on the compose stack (demo users)

Dispatcher creates a property for `customer.a`; the customer files two "Electrical repair"
requests; the dispatcher triages them and asks for candidates on Tuesday 2026-11-17 11:00–12:00
(Asia/Bishkek):

```console
candidates for 2026-11-17
  Gulnara Technician   eligible=True  reasons=[]
  Timur Technician     eligible=True  reasons=[]
  Azamat Technician    eligible=False reasons=['TIME_OFF']         # seeded vacation 17-19 Nov
  Erlan Technician     eligible=False reasons=['MISSING_SKILLS']   # carpentry only
assign 11-12: 201 SCHEDULED
assign 11:30-12:30: 409 ASSIGNMENT_CONFLICT
assign 12-13: 201
  week Azamat Technician    visits=0 time_off=1 conflicts=False
  week Erlan Technician     visits=0 time_off=0 conflicts=False
  week Gulnara Technician   visits=0 time_off=0 conflicts=False
  week Timur Technician     visits=2 time_off=0 conflicts=False
```
