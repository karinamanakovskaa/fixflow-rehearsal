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

## Phase 5a — estimates, inventory, notes, idempotency (2026-11-13)

### Automated

```console
$ cd backend && uv run ruff check . && uv run ruff format --check . && uv run ty check . && uv run pytest -q
All checks passed!
96 files already formatted
All checks passed!
687 passed, 1 warning in 199.20s (0:03:19)
```

New tests:

- `tests/test_money.py` — the author's `money_draft.py` checks as pytest cases (KGS text, half-up
  labor rounding, line totals, `ValueError` on bad input, results are `int`).
- `tests/test_estimates_api.py` — totals in tyiyn + KGS text; negative/fractional values → 422;
  staff-only creation; another org's stock item → 404; one draft at a time; submitted version
  immutable through the API (409) **and** in the database (trigger: content update, line update,
  delete, status back to DRAFT all fail); new version supersedes on submit; customers/technicians
  never see drafts; decisions only by the request's customer (other customer / other org 404,
  staff 403); reject needs a reason; decision audit with version; idempotent approve with
  `Idempotency-Key`; work-start gate (draft does not block, waiting/rejected block, approve or
  withdraw unblocks, approval does not carry over to v2); timeline entries.
- `tests/test_estimate_concurrency.py` — approve and reject of one estimate from two threads, 5
  rounds → always exactly one 200 + one 409 `ESTIMATE_NOT_AWAITING_APPROVAL`, one decision event;
  double approve without a key → one 200, one audit event.
- `tests/test_inventory_api.py` — item codes unique per org, roles, stock not editable via PATCH,
  restock records reason/author/time, `CHECK (on_hand >= 0)` by direct SQL, low-stock list,
  write-off: price snapshot survives a price change, only IN_PROGRESS, only the assigned
  technician, insufficient stock → 409 with no change, integer qty > 0, required command id,
  other org / inactive item → 404, retry does not write off twice, other payload → 409.
- `tests/test_inventory_concurrency.py` — stock 2, two technicians on two requests write off 2 at
  the same moment, 5 rounds → exactly one 201, one 409 `INSUFFICIENT_STOCK`, on hand 0, one usage
  row; two parallel replays of one command → both 201 with the same usage, stock reduced once.
- `tests/test_notes_api.py` — public/internal visibility (customer never gets internal notes, also
  not in the timeline), author/time fields, customer cannot write internal, unassigned technician /
  other customer / other org → 404, no notes on CLOSED/CANCELED, validation, idempotent replay and
  409 for other content or another user, no edit/delete endpoints + DB trigger.
- `tests/test_idempotency.py` — assign retried with the same key → same 201 body, one assignment;
  without a key → 409, still one assignment; same key + other technician → 409; a refused command
  is not remembered; the key works from a fresh client/session and is stored per user + scope;
  idempotent reschedule; invalid key header → 422.
- Added to existing files: `test_completion_needs_a_final_note_of_20_characters`,
  `test_reschedule_needs_a_reason`. Existing tests that complete a request now send a valid
  final note (`FINAL_NOTE`), the reschedule helper sends a reason by default, and the
  allowed-actions test expects the new `add_note` action.

Mutation check: with `on_hand >= :q` removed from the write-off `UPDATE` the inventory race test
fails; with `status = 'AWAITING_APPROVAL'` removed from the decision `UPDATE` both estimate race
tests fail. After restoring the conditions all four pass.

### Migration

On the test database: `alembic check` → "No new upgrade operations detected";
`downgrade 0004_phase4_scheduling` → `upgrade head` → `0005_phase5a_estimates_notes (head)`. The
rebuilt backend container reports `0005_phase5a_estimates_notes (head)`.

### Manual check on the compose stack (demo users)

A script with `httpx` against `http://localhost:8000` (customer.a files a request, dispatcher
triages and assigns the first eligible technician for 2026-11-19 10:00–11:00 Asia/Bishkek):

```console
technician: Gulnara Technician
assign: 201 retry same key: 201 same body: True
create item: 201 {'code': 'FLT-76A57E', 'on_hand': 2, 'unit_price_display': '450,00 KGS'}
create estimate: 201 {'version': 1, 'status': 'DRAFT', 'labor_total_display': '1 800,00 KGS', 'materials_total_display': '450,00 KGS', 'total_display': '2 250,00 KGS'}
submit: 200 {'status': 'AWAITING_APPROVAL'}
put after submit: 409 ESTIMATE_IMMUTABLE {'status': 'AWAITING_APPROVAL', 'version': 1}
accept: 200 {'status': 'ACCEPTED'}
start before approval: 409 ESTIMATE_NOT_APPROVED {'estimate_id': '174c9125-…', 'version': 1, 'status': 'AWAITING_APPROVAL'}
approve: 200 {'status': 'APPROVED', 'decided_by_name': 'Kanykei Customer'}
approve retry same key: 200 same body: True
reject with same key: 409 IDEMPOTENCY_KEY_REUSED {'scope': 'estimate.decision'}
start after approval: 200 {'status': 'IN_PROGRESS'}
write off 2: 201 {'quantity': 2, 'total_display': '900,00 KGS', 'on_hand_after': 0}
write-off replay: 201 same id: True
write off 1 more: 409 INSUFFICIENT_STOCK {'requested': 1, 'on_hand': 0}
same id, other qty: 409 IDEMPOTENCY_KEY_REUSED {'scope': 'material.use'}
low stock: [('FLT-76A57E', 0, True)]
tech public note: 201 {'visibility': 'PUBLIC', 'author_name': 'Gulnara Technician'}
dispatcher internal note: 201 {'visibility': 'INTERNAL'}
customer internal note: 403 INTERNAL_NOTE_FORBIDDEN
notes seen by customer: 1 by dispatcher: 2
complete, short note: 422 COMPLETION_NOTE_REQUIRED {'min_length': 20}
complete: 200 {'status': 'COMPLETED'}
customer timeline: ['CREATED', 'STATUS_CHANGED', 'STATUS_CHANGED', 'ASSIGNED', 'ESTIMATE_SENT', 'STATUS_CHANGED', 'ESTIMATE_APPROVED', 'STATUS_CHANGED', 'MATERIAL_USED', 'NOTE', 'STATUS_CHANGED']
```

## Phase 5b — files, notifications, live updates (2026-11-13)

### Automated

```console
$ cd backend && uv run ruff check . && uv run ruff format --check . && uv run ty check . && uv run pytest -q
All checks passed!
112 files already formatted
All checks passed!
737 passed, 1 warning in 206.15s (0:03:26)
```

Test uploads go to `backend/.test-uploads/<random>/` (git-ignored, removed after each test).

New tests:

- `tests/test_files_api.py` — a PNG is stored as `<org_id>/<uuid>.png` and served back byte for
  byte with `nosniff`; JPEG and WebP accepted; a text file renamed to `.jpg`, a GIF, a truncated
  JPEG and an empty file → 422 `INVALID_IMAGE` with no row and no file; the content type comes
  from the bytes (PNG named `.jpg` → `image/png`); 10 MiB + 1 byte → 413 `FILE_TOO_LARGE`, a much
  bigger body → 413 `PAYLOAD_TOO_LARGE`; a 12000×12000 PNG (a few KB) → 422 `IMAGE_TOO_LARGE`
  before decoding; side limit; `../../etc/passwd.png` is kept only as display text; 4th request
  photo → 409 `TOO_MANY_PHOTOS`; 4 parallel uploads with 2 stored → exactly one 201; only the
  customer adds request photos, only the assigned technician adds work photos while working;
  files of another org (both directions), of another customer, for an unassigned technician →
  404, no session → 401; `?org_id=` works, a header/query mismatch → 400; missing bytes on disk
  → 404; internal-note attachments hidden from the customer (content, details, timeline), public
  ones visible; attachments cannot be reused or borrowed; file rows cannot be updated or deleted
  in SQL; idempotent upload (same id + same bytes → same file, one copy on disk; other bytes →
  409); a transaction failing after the write leaves neither a row nor a file.
- `tests/test_completion_photo.py` — completion without a photo → 422
  `COMPLETION_PHOTO_REQUIRED` (`photo_required` is offered); a customer photo does not count; an
  unclaimed upload does not count, the same file attached to the technician's note does; after a
  rework the photo of the first visit does not count.
- `tests/test_notifications_api.py` — recipients of assign, decline, unassign, reschedule to
  another technician, estimate sent/rejected, completion, rework, low stock (once per crossing,
  admins only); the actor is not notified; a failed assign (overlap 409) creates no
  notification; someone else's notification (same org and another org) → 404; repeated
  mark-read → 200 with the same `read_at`; read-all.
- `tests/test_events.py` — stream without or with an invalid session → 401, foreign org → 404;
  two `EventBroker`s (= two workers) both receive an event committed from a third connection,
  and none receive a rolled-back one; other orgs' streams get nothing; a **real uvicorn server**
  on a free port: an assignment made through the API reaches the dispatcher and the technician
  (`request.changed` + `notification.created`) but not another customer of the org; logging out
  ends an open stream with `session_ended`.
- `tests/test_openapi_and_limits.py` — `/openapi.json` declares `bearerAuth` + `cookieAuth`,
  login and health have `security: []`; oversized JSON body and oversized chunked body → 413.
- Changed existing tests: tests that complete a request through the API now upload a work photo
  first (`env.work_photo`, the new LIFE-05 precondition) — `test_asset_page_shows_open_work_…`,
  `test_every_offered_action_is_accepted_by_the_server` (uploads when `photo_required` is
  offered), `test_completed_and_canceled_visits_are_kept`,
  `test_every_allowed_transition_succeeds_and_is_recorded`, `test_assignment_follows_the_work`,
  `test_completion_needs_a_final_note_of_20_characters`; `test_evidence_file_client_command_id_unique`
  sets the new required `kind` column. No assertion was removed or relaxed.

Mutation check: with `visible_to()` in `services/events.py` returning `True` for everyone,
`test_stream_delivers_changes_to_the_right_people` fails (another customer receives the
events); after restoring it the test passes.

### Migration

On the test database: `alembic check` → "No new upgrade operations detected";
`downgrade 0005_phase5a_estimates_notes` → `upgrade head` → `0006_phase5b_files_notifications (head)`.
The rebuilt backend container reports `0006_phase5b_files_notifications (head)`.

### Manual check on the compose stack (demo users)

A curl script as `customer.a@demo.fixflow.local` (`client: mobile` token), after
`docker compose up --build -d backend` and `python -m app.cli seed`:

```console
fake.jpg -> 422
file=492bd1f5-7954-490e-b3c2-a51faf056723
content (header) -> 200 image/png
content (?org_id) -> 200
bytes identical
--- restarting backend
after restart content -> 200
stream without auth -> 401
note -> 201
--- stream:
event: ready
event: note.created
```

Then `docker compose up --build --force-recreate -d backend` → the same file still
`200 image/png` (volume `uploads`). With a stream open, `docker compose stop backend` took 4 s.

Swagger: open <http://localhost:8000/docs>, **Authorize** → `bearerAuth` → paste the `token` from
`POST /api/v1/auth/login` with `"client": "mobile"`; protected endpoints then work from the page
(plus the `X-Org-Id` parameter).

## Phase 7 — demo seed, smoke test, race demo, final backend check (2026-11-13)

### Flaky assignment race (`test_many_parallel_attempts_on_one_slot_exactly_one_wins`)

30 runs of the test alone passed, but the PostgreSQL log of earlier runs showed the cause:

```text
ERROR:  deadlock detected
DETAIL:  Process 50208 waits for ShareLock on transaction 134330; blocked by process 50199.
         Process 50199 waits for ShareLock on transaction 134331; blocked by process 50208.
CONTEXT: while checking exclusion constraint on tuple (2,1) in relation "assignments"
```

Six parallel inserts of overlapping visits (technician row only `FOR SHARE`) waited for each
other inside the GiST EXCLUDE check; PostgreSQL aborted one with `40P01`, an `OperationalError`
the code did not map, so the API answered 500. A real race in the code, not in the test (the
test was not changed). Fix: the technician row is locked `FOR NO KEY UPDATE`, and `40P01` /
`40001` are mapped to `409 CONCURRENT_UPDATE` (docs/PRODUCT_DECISIONS.md, "Concurrency fixes").
After the fix:

```text
single test passed=30/30
tests/test_assignment_concurrency.py + tests/test_scheduling_api.py: passed 10/10 (44 tests each)
new "deadlock detected" lines in the DB log: 0
```

### Automated

```text
$ cd backend && uv run ruff check . && uv run ruff format --check . && uv run ty check . && uv run pytest -q
All checks passed!
144 files already formatted
All checks passed!
876 passed, 1 warning in 248.44s (0:04:08)
```

New tests: `tests/test_seed_requests.py` (volumes; every status, priority and SLA state;
every history step legal for the actor's role; files on disk are real images; estimate
versions; the video requests; idempotent second run - checked at five "now" moments: Wednesday
morning, Friday evening, Saturday, Monday before work, the org holiday),
`tests/test_cli_reset.py` (no `--yes` -> refused, remote host -> refused, local reset wipes
changes and uploads and seeds again), `tests/test_error_handlers.py` (deadlock /
serialization failure -> 409, other DB errors stay 500 without leaking SQL),
`tests/test_sla_domain.py::test_instant_before_*` (counting working time backwards).

The seeding test with "Monday before work" first failed: the visit wanted for "yesterday"
fell on Thursday 19 Nov, when the auto-picked technician is on vacation, and the slot search
walked past the request's creation. The loader now searches days around the wanted one inside
the allowed range and tries every qualified technician.

### QA-01 coverage map

| Topic | Tests |
|---|---|
| Transition rights | `test_lifecycle_rules.py::test_every_combination_matches_the_spec`, `test_transitions_api.py` (every allowed move, every move outside the table -> 409, every wrong role -> 403, only the assigned technician, completion note/photo) |
| Org isolation | `test_org_context.py::test_other_org_is_404_and_does_not_leak`, per-resource 404 tests in requests, scheduling, inventory, estimates, maintenance, files, reports |
| Estimate versions and approval races | `test_estimates_api.py::test_new_version_supersedes_the_old_one_when_submitted`, `test_estimate_concurrency.py::test_approve_and_reject_at_the_same_time_exactly_one_wins` |
| Schedule overlap, concurrent assignment | `test_scheduling_api.py::test_overlapping_visit_of_the_same_technician_is_409`, `test_assignment_concurrency.py` (4 tests) |
| Idempotency and mismatched payload | `test_idempotency.py::test_same_key_with_another_payload_is_a_conflict`, `test_notes_api.py`, `test_inventory_api.py::test_retried_write_off_does_not_reduce_stock_twice`, `test_files_api.py::test_upload_is_idempotent_by_client_command_id` |
| Inventory races | `test_inventory_concurrency.py::test_two_technicians_take_the_last_units_exactly_one_succeeds` |
| SLA with holidays | `test_sla_domain.py::test_example_4_monday_is_a_holiday`, `test_sla_api.py::test_deadline_crosses_the_weekend_and_a_holiday_added_later` |
| PM deduplication | `test_pm_generate.py::test_concurrent_runs_never_duplicate_an_occurrence`, `test_database_rejects_a_second_request_for_one_occurrence` |
| File protection | `test_files_api.py::test_file_of_another_org_is_404`, `test_other_customer_and_unassigned_technician_get_404` |

### Clean start, seed, smoke (compose stack)

```text
$ docker compose down -v
 Volume fixflow_pgdata Removed
 Volume fixflow_uploads Removed
$ docker compose up --build -d --wait
backend Up 11 seconds (healthy)   db Up 15 seconds (healthy)   web Up 6 seconds (healthy)
$ docker compose exec -T backend uv run python -m app.cli seed          # 5.4 s
Seed complete: organizations=2, users=16, memberships=17, skills=7, categories=8, technicians=6,
time_off=1, holidays=3, properties=10, assets=15, inventory_items=20, maintenance_plans=3,
requests_created=55, pm_requests_created=1, escalated=15
$ docker compose exec -T backend uv run python -m app.cli seed          # again
Seed complete: ... requests_created=0, pm_requests_created=0, escalated=0
$ docker compose exec -T backend uv run python -m app.cli reset-demo
reset-demo deletes ALL data of the database. Re-run with --yes to confirm.   (exit 2)

$ ./scripts/smoke.sh
FixFlow smoke test
  ok  readiness -> 200
  ok  no session -> 401 UNAUTHENTICATED
  ok  login customer.a@demo.fixflow.local -> 200   (+ dispatcher.a, tech.a, admin.b)
1. Customer files a request
  ok  customer creates request 'Smoke 1d2852: storage room sockets' -> 201
  ok  customer may not triage -> 403 TRANSITION_FORBIDDEN_FOR_ROLE
2. Dispatcher triages and assigns
  ok  dispatcher triages -> 200
  ok  dispatcher assigns Timur Technician 2026-12-04T10:00:00+06:00 -> 201
3. Overlapping assignment of the same technician is refused
  ok  same technician, overlapping time -> 409 ASSIGNMENT_CONFLICT
  ok  dispatcher cancels the rival -> 200
4. Technician does the work
  ok  technician accepts -> 200
  ok  technician starts -> 200
  ok  IN_PROGRESS -> CLOSED is illegal -> 409 ILLEGAL_TRANSITION
  ok  technician adds a note -> 201
  ok  offline replay of the same note -> 201, same note id
  ok  same command id, different content -> 409 IDEMPOTENCY_KEY_REUSED
  ok  technician uploads a work photo -> 201
  ok  technician completes -> 200
5. Customer closes
  ok  customer closes -> 200
6. Another organization cannot see it
  ok  Issyk-Kul admin reads an Ala-Too request -> 404 REQUEST_NOT_FOUND
  ok  Issyk-Kul admin sends the Ala-Too org id -> 404 ORG_NOT_FOUND
SMOKE TEST PASSED                                                    (exit 0)

$ API_BASE_URL=http://localhost:8999 ./scripts/smoke.sh               # nothing listens there
FAILED: GET /health/ready: API not reachable at http://localhost:8999 (...)   (exit 1)
```

### Race demo (SEED-06), 2 uvicorn workers

```text
$ ./scripts/race-demo.sh --parallel 10        # 5 runs in a row, every run:
  results: {'409 ASSIGNMENT_CONFLICT': 9, '201': 1}
  results: {'201': 5, '409 INSUFFICIENT_STOCK': 5}
  results: {'201': 10}, distinct note ids: 1
RACE DEMO PASSED: the database decided every race
backend log lines "unhandled error": 0;  DB log lines "deadlock detected": 0
```

### Demo requests checked through the API

`tech.a` sees "Conference room AC blows warm air" scheduled today, accepts and starts it;
`tech.a4` cannot start "Kitchen water heater does not heat" (`409 ESTIMATE_NOT_APPROVED`) until
`customer.a` approves the 4 250.00 KGS estimate, then can; "Sockets in the meeting room have no
power" lists Azamat, Gulnara and Timur as eligible (Erlan lacks the skill).

### Reset and the data set after it

```text
$ docker compose exec -T backend uv run python -m app.cli reset-demo --yes
Demo reset complete: ... requests_created=55, pm_requests_created=1, escalated=15
(phase 8 changed this to escalated=5, see the phase 8 section)
requests 56: ACCEPTED=4, BLOCKED=3, CANCELED=4, CLOSED=12, COMPLETED=5, IN_PROGRESS=4,
             REOPENED=3, SCHEDULED=6, SUBMITTED=8, TRIAGED=7
priorities:  NORMAL=31, HIGH=12, LOW=13          per org: alatoo 39, issyk 17
SLA now:     ON_TRACK=15, AT_RISK=5, OVERDUE=15; frozen: ON_TRACK=12, AT_RISK=3, OVERDUE=6
estimates:   APPROVED=8, SUPERSEDED=2, REJECTED=1, AWAITING_APPROVAL=1, DRAFT=1
assignments=40, material_usages=18, notes=5, files=25 (PNG on the uploads volume),
feedback=10, asset_history=63, audit=351, escalations=15
```

## Phase 8 — web shell and customer area (2026-11-14)

### Automated checks (real output, shortened)

```text
$ cd backend && uv run ruff check . && uv run ruff format --check . && uv run ty check . && uv run pytest -q
All checks passed!
146 files already formatted
All checks passed!
884 passed, 1 warning in 257.34s (0:04:17)

$ cd web && bun run lint && bun run typecheck && bun run test:ci && bun run build
$ eslint . --max-warnings=0
✓ Types generated successfully
 Test Files  6 passed (6)
      Tests  27 passed (27)
Route (app)
┌ ○ /
├ ○ /login
├ ○ /requests
├   /requests/[id]
│ └ ◐ /requests/[id]
└ ○ /requests/new
```

New backend tests: `tests/test_feedback_api.py` (close with rating in one transaction, rating
later only for CLOSED, 1–5 only, only the request's customer, 5 parallel ratings → one 201 and
four 409, `decide_estimate`/`rate` offered exactly when the server accepts them). Seed test:
3–6 scenario requests overdue at every tested "now" moment.

Web tests (Vitest + Testing Library): `NewRequestForm.test.tsx` (required fields, lengths after
trimming, at most 3 photos, double click sends once, server 422 shown at the field, draft kept),
`AuthGate.test.tsx` (anonymous → `/login?next=…`, member sees the page, other role → No access,
nothing shown while checking), `RequestActions.test.tsx` (buttons only from `allowed_actions`,
rework needs a reason, close sends the rating, a failed call keeps the dialog text),
`session.test.tsx` (org switch drops every org query), `api.test.ts` (cookie, X-Org-Id,
Idempotency-Key, error parsing, 401 → session-expired event).

### Running stack

```text
$ docker compose up --build -d --wait   # db, backend, web: Healthy
$ docker compose exec -T backend uv run python -m app.cli reset-demo --yes
Demo reset complete: ... requests_created=55, pm_requests_created=1, escalated=5
$ ./scripts/smoke.sh
SMOKE TEST PASSED
```

Browser path checked with curl (`Origin: http://localhost:3000`): login answers
`set-cookie: fixflow_session=…; HttpOnly; SameSite=lax` with
`access-control-allow-origin: http://localhost:3000` and `allow-credentials: true`; the preflight
allows `X-Org-Id`, `Idempotency-Key`; `/events/stream?org_id=` with the cookie sends
`retry: 3000` and `event: ready`; web pages `/login`, `/requests`, `/requests/new`, `/` → 200.
Customer `customer.a` closed "Replace two burnt sockets in the kitchen" with
`feedback {rating 5}` → 200, `feedback` in the answer, no actions left; a second rating →
`409 FEEDBACK_EXISTS`. "Kitchen water heater does not heat" offers `decide_estimate`, estimate
`AWAITING_APPROVAL`, `total_display "4 250,00 KGS"`. Afterwards `reset-demo --yes` again.

### Manual browser check (to do by the project owner)

Open http://localhost:3000 (password of every demo user: `demo-pass-2026`).

1. `/requests` without signing in → sign-in page; after sign-in as `customer.a@demo.fixflow.local`
   you are back on `/requests`.
2. New request: press "Submit request" empty → errors under the fields; add 4 photos → only 3
   are taken; fill correctly, double-click submit → one request, opens its page with photos.
3. "Kitchen water heater does not heat": estimate in KGS, Approve → confirm → "Approved"
   without a page reload; SLA no longer "paused".
4. A COMPLETED request: "Accept and close" with 4 stars → status Closed, rating in History.
   Another COMPLETED one: "Request rework" without a reason → error; with a reason → Rework
   requested.
5. Live: keep a request open; in Swagger (`/docs`) as `dispatcher.a` add a public note or change
   the status → the page and the bell update by themselves.
6. Session: start typing a message, then in another tab sign out → in the first tab press Send →
   "Your session has ended" dialog, text still there; sign in → Send works.
7. `multi@demo.fixflow.local`: switch organization in the header → start page of the other org,
   no requests of the first org visible.
8. Keyboard only (Tab / Shift+Tab / Enter / Space / arrows on stars): focus is always visible;
   window 375 px wide: no horizontal scrolling.

## Phase 9 — web dispatcher workspace (2026-11-14)

### Automated checks (real output, shortened)

```
$ cd web && bun run lint
$ eslint . --max-warnings=0
(no findings)

$ bun run typecheck
$ next typegen && tsc --noEmit
✓ Types generated successfully

$ bun run test:ci
 Test Files  14 passed (14)
      Tests  65 passed (65)

$ bun run build
✓ Compiled successfully
Route (app): / · /assets/[id] · /login · /overdue · /properties · /properties/[id] ·
             /requests · /requests/[id] · /requests/new · /schedule
```

New tests: `StaffRequestList.test.tsx` (URL → API query, filter/search/reset/pager → URL,
default sort by SLA deadline), `AssignmentPanel.test.tsx` (candidates of the suggested slot,
rejection reasons, 409 message + reloaded candidates + Idempotency-Key, reschedule needs a
reason), `RefreshAfterMutation.test.tsx` (triage on the request page → the mounted list refetches
and shows the new priority), `ScheduleView.test.tsx` (week from the URL, conflicts/time off as text,
navigation), `StaffEstimates.test.tsx` (som → integer tyiyn, 3 decimals refused),
`AssetPage.test.tsx`, `money.test.ts`, `AppHeader.test.tsx`.

### API shapes against the running stack

Signed in as `dispatcher.a` with curl: `GET /requests?status=TRIAGED&sort=sla_due_at`,
`GET /schedule?date=2026-11-16&view=week`, `GET /sla/overdue`, `GET /requests/{id}/candidates?
start_at&end_at` and `GET /requests/{id}` (allowed_actions `assign`, `triage`, `mark_duplicate`,
`add_triage_note`) answered with exactly the fields the web types expect.

### Manual browser check (to do by the project owner)

Rebuild first: `docker compose up --build -d web`. Sign in as `dispatcher.a@demo.fixflow.local`
(`demo-pass-2026`).

1. Overview: counts; "SLA overdue" opens the list with the filters set in the address bar.
2. Requests: search "Chui", set Status / SLA / Technician / Sort, go to page 2, press F5 → the
   same list and filters; "Reset filters" clears the address.
3. "Corridor lights flicker on the second floor": change priority with a reason → toast, the
   History shows it, the list shows the new priority without a reload. Add an internal note.
4. Same request: visit panel → candidates with reasons; pick Timur in the preferred window →
   red message "just booked…", Timur now "Not available" with the reason. Choose another time or
   technician → Assigned.
5. A SCHEDULED request: "Move here" without a reason → error; with a reason → moved. "Remove
   assignment" → confirm → back to Triaged.
6. Schedule: Day and Week, previous/next; a visit on a time-off day shows "Conflict: Time off".
7. Estimates on a triaged request: Create estimate (rate `1500`, one line `2 × 12.345` → error,
   `2 × 1250` → saved), Send to the customer, New version, Withdraw with a reason.
8. Properties → a property → Add equipment (a used code → error at the field) → the equipment
   page with open work, last service, next plan, status change, history.
9. Overdue: the queue with escalation times. Narrow window (375 px): no page-wide horizontal
   scroll (the schedule scrolls inside its card).

## Phase 10a — Smart Slot Finder, reports page, live reconnect (2026-11-14)

### Automated checks (real output, shortened)

```
$ cd backend && uv run ruff check . && uv run ruff format --check . && uv run ty check . && uv run pytest -q
All checks passed!
149 files already formatted
All checks passed!
904 passed, 1 warning in 254.76s (0:04:14)

$ cd web && bun run lint && bun run typecheck && bun run test:ci && bun run build
$ eslint . --max-warnings=0
✓ Types generated successfully
 Test Files  17 passed (17)
      Tests  78 passed (78)
Route (app): … /reports … (14 routes)
```

New tests: `backend/tests/test_slot_finder.py` (13, pure), `backend/tests/test_slot_suggestions_api.py`
(7, real PostgreSQL), costs `*_display` in `test_reports_api.py`; web `SlotSuggestions.test.tsx`
(cards, Assign body, 409 → recomputed), `ReportsPage.test.tsx` (numbers, charts with units, URL
filters to every report, server paging, empty and error states), `useLiveEvents.test.tsx` (ready →
refetch, refetch again after a reconnect, own reconnect after the browser gives up, session end).

### API against the running stack

`docker compose up --build -d`, demo data, signed in as `dispatcher.a`:
`GET /requests/{id}/slot-suggestions` on a TRIAGED request answered 200 with 3 suggestions of 3
different technicians (90-minute category, Monday 09:00 local for the two technicians without
visits, Azamat at 13:30 with 270 minutes that day ranked third, all `BEFORE_SLA_DUE`);
`GET /reports/costs` returned `"14 185,00 KGS"` / `"12 345,00 KGS"` display text.

### Manual browser check (to do by the project owner)

Sign in as `dispatcher.a@demo.fixflow.local` (`demo-pass-2026`).

1. Open a Triaged request → "Suggest the best time" → 3 cards: technician, time, customer window,
   margin to the SLA deadline, load that day. "Assign" on one → toast, the request is Scheduled.
2. 409: open another Triaged request in two tabs, show suggestions in both, assign the same card in
   tab 1, then in tab 2 → red "This time is no longer free…" and new cards.
3. Reports (top menu): tiles, both charts (hover shows values with "requests"), "Show as a table",
   amounts in KGS. Change dates / category / technician → the address bar changes, numbers change;
   F5 keeps them; "Reset filters".
4. Live reconnect: keep Reports open, `docker compose restart backend`, wait ~10 s, assign a visit in
   another tab → the numbers update without reloading the page.
5. Narrow window (375 px): charts shrink, no page-wide horizontal scroll.

## Phase 10b — web admin workspace (2026-11-14)

### Automated checks (real output, shortened)

```
$ cd backend && uv run ruff check . && uv run ruff format --check . && uv run ty check . && uv run pytest -q
All checks passed!
149 files already formatted
All checks passed!
906 passed, 1 warning in 248.40s (0:04:08)

$ cd web && bun run lint && bun run typecheck && bun run test:ci && bun run build
$ eslint . --max-warnings=0
✓ Types generated successfully
 Test Files  25 passed (25)
      Tests  99 passed (99)
Route (app): … /admin, /admin/audit, /admin/catalog, /admin/inventory, /admin/maintenance, /admin/staff … (20 routes)
```

New tests: backend `test_audit_feed.py::test_facets_list_own_org_values_only`,
`::test_only_admins_can_read_facets`; web `features/admin/`: `AdminAccess.test.tsx` (menu item only
for admins; dispatcher, technician and customer see "No access" and no request is sent),
`InventoryPage.test.tsx` (restock → list and history refresh; 422 under the quantity; 409 code taken
under the code; som → tyiyn), `StaffPage.test.tsx` (disable asks first, cancel sends nothing, the
list then shows "Disabled"; 409 LAST_ADMIN next to the role; 409 MEMBERSHIP_EXISTS under the email),
`MaintenancePage.test.tsx` (disable → list refreshed; "Generate now" with an Idempotency-Key and
result counts), `SettingsPage.test.tsx` (SLA warning before a holiday, 409 HOLIDAY_EXISTS under the
date; working hours confirmed and sent), `WeeklyIntervalsEditor.test.tsx` (overlap and end-before-
start blocked, touching intervals allowed), `AuditPage.test.tsx` (URL filters sent, a new filter goes
back to page one, impossible period not sent), `PropertyCustomer.test.tsx` (admin links a property to
an active customer; a dispatcher never requests the member list). The existing `AppHeader.test.tsx` expectation was
updated: the admin menu is now the dispatcher menu plus `/admin`.

Mutation check: with the refresh after a restock removed (`onDone={() => undefined}`),
`InventoryPage.test.tsx` fails ("after a restock the list and the history refresh…"); restored, it passes.

### API against the running stack

`docker compose up --build -d backend web`, demo data. As `admin.a`: `GET /audit-events/facets` 200
(`assignment.created`, `estimate.approved`, …), `/admin/settings` 200 (Asia/Bishkek),
`/admin/members?role=CUSTOMER&is_active=true` 200, `/inventory/items?low_stock=true` 200
(`EL-CB16` 2 ≤ 5), `/maintenance-plans` 200, `/admin/technicians` 200. As `dispatcher.a`:
`GET /audit-events/facets` 403. Web `/admin`, `/admin/staff`, `/admin/inventory`, `/admin/audit` 200.

### Manual browser check (to do by the project owner)

Sign in as `admin.a@demo.fixflow.local` (`demo-pass-2026`), click "Admin".

1. Settings: add a holiday → a warning about SLA recalculation → confirm → it is in the list. Add
   the same date again → red text under "Date". Add a Saturday interval → "Save working hours" →
   warning → confirm.
2. Staff: disable a customer → confirmation → "Disabled". Try to change your own role while you are
   the only admin → red text next to the role. Open a technician: tick a skill → "Save skills";
   add time off for tomorrow.
3. Categories & skills: add a skill, add a category with that skill; adding the same name again →
   red text under "Name".
4. Inventory: tick "Low stock only" (the address bar changes); "Restock" an item with 10 and a reason
   → the number on hand grows, "Restock history" shows the new line. New item with an existing code
   → red text under "Code".
5. Maintenance plans: create a plan for active equipment, open "Generated requests", "Generate now"
   (twice: the second time 0 new), "Disable" → the plan disappears from the active list.
6. Audit: the actions from steps 1-5 are at the top; filter by action and by your name, page through.
7. Properties → a property → "Customer": choose a customer → toast; sign in as that customer → the
   property is available for new requests.
8. Sign in as `dispatcher.a`: no "Admin" in the menu; open `/admin/staff` by hand → "No access".
9. Keyboard only: Tab through Staff and Inventory, open and cancel a confirmation with Enter/Escape.

## Phase 11 — Android technician app, online (2026-11-14)

### Automated checks (real output, shortened)

```
$ cd backend && uv run ruff check . && uv run ruff format --check . && uv run ty check . && uv run pytest -q
All checks passed!
All checks passed!
907 passed, 1 warning in 275.84s (0:04:35)

$ cd mobile && dart format --output=none --set-exit-if-changed lib test && flutter analyze && flutter test
Formatted 36 files (0 changed) in 0.17 seconds.
No issues found! (ran in 8.1s)
00:13 +45: All tests passed!

$ flutter build apk --debug
√ Built build\app\outputs\flutter-apk\app-debug.apk
```

New backend test: `tests/test_completion_photo.py::test_detail_reports_whether_the_completion_photo_exists`
(`current_assignment.has_completion_photo`: false before, false for a customer photo and an
unclaimed note upload, true after a work photo). Mobile tests (`mobile/test/`): `auth_test.dart`
(mobile login stores the token, Bearer + X-Org-Id sent; wrong password; restore via `/me`; expired
token → login with the reason; no network at start keeps the token; 401 SESSION_REVOKED on a screen
signs out; org picker and switch; no technician membership; sign out online and offline),
`jobs_test.dart` (empty / 500 with retry / 403 / 404 states, Done filter, paging, MOB-02 fields in
Asia/Bishkek time, buttons only from `allowed_actions`, accept with `expected_status`, block reason
required, 409 ESTIMATE_NOT_APPROVED message, start-locked card, decline, completion checks before
sending (short note, trimmed 19 chars, no photo), photo upload then complete, 422 shown and never
"completed", note retry reuses the client command id, INSUFFICIENT_STOCK numbers, write-off success,
quantity validation, notifications mark read and open, "My week"), `api_error_test.dart`,
`api_status_test.dart` (phase 1b tests moved from the home screen to the login screen, same
assertions).

Mutation check: with the on-screen check in `complete_job_screen.dart` disabled, `jobs_test.dart`
"short note and missing photo are caught before sending" fails; restored, it passes.

### Manual emulator check (to do by the project owner)

`docker compose up --build -d`, `docker compose exec backend uv run python -m app.cli reset-demo --yes`,
then `cd mobile && flutter run` (or install the APK). Sign in as `tech.a@demo.fixflow.local` /
`demo-pass-2026`.

1. The app opens "My jobs" directly (one organization). Open: "Server room AC drips water on the
   floor" (In progress), "Conference room AC blows warm air" and "Classroom 7 light switch is
   sparking" (Scheduled). "Done" shows the closed jobs.
2. "Conference room AC…": address, access notes, equipment, visit time (local), SLA, history.
   Accept → "Job accepted", buttons change to Start work / Decline.
3. On the web, as `dispatcher.a`, create and send an estimate for that request. Pull down on the
   phone: the card "Start is locked: estimate v1 is waiting for the customer's approval", no Start.
   Approve it as the customer (web) → pull down → Start work appears.
4. "Server room AC drips…": Add note (internal) → it is in Notes. Use material → HV-FILTER × 1 →
   "Written off … Left in stock: N"; try a quantity larger than the stock → the refusal with numbers,
   nothing written off.
5. Complete with a short note → red text under the note and the photo line, nothing sent. "Add photo"
   → gallery → "Work photo of this visit: added". A 20+ character note → Complete → "Job completed".
6. Blocked with an empty reason → "Required"; with a reason → status Blocked; Resume needs a note.
7. Notifications tab: badge, tap → marked read and the job opens. Profile: name, organization,
   "My week".
8. Session revoked: on the web as `admin.a`, Admin → Staff → disable `tech.a` (their only
   organization, so every session is revoked), then pull down on the phone → login screen "Your
   session was ended. Sign in again."; signing in now fails ("This account is disabled…"). Enable
   `tech.a` again on the web and sign in.
9. Settings: wrong API address → "API not ready" on the login screen; reset to default → ready.
10. Sign out → login screen; the job list is not visible after reopening the app.

## Phase 12 — Android offline mode (2026-11-14)

### Automated checks (real output, shortened)

```
$ cd mobile && dart format --output=none --set-exit-if-changed lib test && flutter analyze && flutter test
Formatted 48 files (0 changed) in 0.18 seconds.
No issues found! (ran in 9.1s)
00:15 +62: All tests passed!

$ flutter build apk --debug
Running Gradle task 'assembleDebug'...                            153.2s
√ Built build\app\outputs\flutter-apk\app-debug.apk
```

The backend was not changed in this phase.

New mobile tests (17):

- `outbox_sync_test.dart` (11; real SQLite file through `sqflite_common_ffi`, closed and opened
  again to simulate a new process): entries, order, content and the photo file survive a restart;
  an entry interrupted while sending is pending again; sign-out clears the cache but keeps the
  outbox; a lost answer is replayed with the same id → one note; killed mid-send → restart →
  same id → one photo, photo file removed after the server confirmed; order per job; unassigned
  (404) → conflict with the reason, draft kept, later entries of that job wait, other jobs go on,
  a conflict is not retried by itself; retry = same id, edit = new id at the same queue position,
  delete only on request; 5xx → FAILED then sent; 401 stops the sync and keeps everything; a photo
  whose file disappeared becomes a conflict.
- `offline_test.dart` (6; whole app, fake network): offline after a restart shows the cached list
  and job with "Offline copy · updated at", transitions and "Use material" disabled with the
  explanation, notes still possible; a never-opened job is not invented offline; **E2E-04** offline
  note + photo → restart offline → queue still there (Pending sync: 2, "Queued at") → online →
  exactly one POST per note/file, queue empty; **E2E-05** job taken away while offline → one POST
  answered 404 → conflict with the reason, text kept, Retry re-sends the same id, Delete needs
  confirmation; edit of a conflicting note sends a new id; sign-out warns about unsent entries,
  keeps the outbox and deletes the cached jobs.

The 45 phase 11 tests pass unchanged (the harness now also provides an in-memory database, a
temporary photo folder inside `mobile/.dart_tool/` and a fake connectivity source).

Mutation checks (each reverted afterwards):

- a conflict deletes the draft instead of keeping it → 4 tests fail (both conflict tests in
  `outbox_sync_test.dart`, "E2E-05 …" and "edit a conflicting note …");
- a replay uses a new client command id per attempt → 8 tests fail (all replay/conflict tests and
  the phase 11 "a note retried after a lost answer reuses its client id").

### API against the running stack

The server answers that the client turns into the E2E-05 conflict: `tech.a` posting a note with
one `client_command_id` twice to a TRIAGED request with no visit of theirs →
`attempt 1 -> HTTP 404`, `attempt 2 -> HTTP 404`,
`{"error":{"code":"REQUEST_NOT_FOUND",...}}`; nothing is stored. The client maps 404 to "This job
is no longer available to you…" and keeps the draft.

### Manual emulator check (to do by the project owner)

Follow [DEMO.md → Offline scenarios](DEMO.md#offline-scenarios-android-e2e-04-e2e-05): scenario A
(offline note + photo, force-stop and restart, back online → one note and one photo on the web)
and scenario B (dispatcher removes the assignment while the phone is offline → red conflict card
with the reason, nothing on the web). Not done yet: `adb` is not available in this session, so
E2E-04/05 stay PARTIAL in PROGRESS.md until this walkthrough is recorded here.

## Fixes from the manual check, web + Android (2026-11-14)

What the project owner found while clicking through the web app and the Android app, and how
each point is fixed and tested:

| # | Problem | Fix | Tests |
|---|---|---|---|
| 1 | Completed/closed request: "Not scheduled yet" (web), "No active visit" (Android) | API `last_visit` = latest COMPLETED visit when none is active; web and Android show technician, time, "Completed" | `test_request_detail_extras.py` (3), `RequestDetailView.test.tsx`, `ui_redesign_test.dart` |
| 2 | Customer does not see a priority/category change although the SLA deadline moves | Customer timeline gets `PRIORITY_CHANGED` / `CATEGORY_CHANGED` ("Priority changed: Normal → High"), details `{from, to}` only, no reason; staff keep `TRIAGE_UPDATED` with the reason | `test_customer_sees_priority_and_category_changes_without_the_reason`, `test_duplicate_mark_stays_internal` |
| 3 | Assign form starts at "now" (Saturday 13:00), every technician "Not available" | Pure `domain/sla.next_working_start` (org calendar, 30-minute grid, whole visit must fit); API `default_visit_start` for staff; web uses it when there is no current visit or future preferred time | `test_sla_domain.py` (11 new cases), `test_dispatcher_gets_a_default_visit_start_in_working_time`, `AssignmentPanel.test.tsx` (3) |
| 4 | No "show password" | Eye button with `aria-label` / `aria-pressed` on the web sign-in form and the session-expired dialog; Android suffix button with tooltip | `PasswordToggle.test.tsx` (2), `ui_redesign_test.dart` |
| 5 | "1 requests" | `plural()` / `countWithUnit()` everywhere a count is shown (charts, overview, schedule, candidates, maintenance, staff, SLA budget); Android sign-out warning | `lib/format.test.ts`, updated assertions in `AssignmentPanel`, `ScheduleView`, `ReportsPage` tests |
| 6 | Native date inputs: typing "25" first is taken as the month in Chrome | `DateField` / `DateTimeField` / `TimeField`: dd.mm.yy text + pop-up calendar (Monday first, previous year … +2), 24-hour HH:MM; strict parsing; invalid text fails form validation. No `type="date"`, `datetime-local` or `time` input is left in `web/src` | `lib/dates.test.ts` (8), `date-field.test.tsx` (9), `NewRequestForm.test.tsx` (half-typed time blocks sending), `SettingsPage.test.tsx` now types `20.11.26` |
| 7 | Android looks grey and is hard to read | Theme from the web tokens, light + dark (follows the phone); status/priority/SLA chips with icon + text in the web colors; every section a card with an icon; the next step (Accept / Start work / Resume / Complete) is a large button at the bottom | `ui_redesign_test.dart` (contrast ≥ 4.5:1 for every chip in both themes, icon + label per status, dark mode, bottom button) |
| 8 | Android history: "Note note (Timur Technician)" | Server summary "Note" for plain notes; Android line "Note — Timur Technician" + the note text; status changes as "Status: In progress" | `test_plain_note_is_not_called_note_note`, `ui_redesign_test.dart` (3) |
| 9 | Empty notification bell in the demo | `app/seeding/notifications.py`: 2–3 notifications for every demo membership (all roles, tech.a included), linked to requests that member can see, newest unread, deterministic ids + `ON CONFLICT DO NOTHING` | `test_every_demo_member_has_notifications` (incl. second run adds none, API shows only own) |

Existing tests whose text legitimately changed (the assertion is as strict as before): the
"visit(s)" / "technician(s)" texts in `AssignmentPanel`, `ScheduleView`, `ReportsPage` tests;
the holiday date and the reschedule start (`17.11.26` + `10:00`) are typed/read in the new
format; three Android tests scroll to the lower cards first (`scrollJobTo` in the harness:
100 px steps, because a test drag flings over short cards).

### Automated checks (real output, shortened)

```
$ cd backend && uv run ruff check . && uv run ruff format --check . && uv run ty check . && uv run pytest -q
All checks passed!
151 files already formatted
All checks passed!
927 passed, 1 warning in 293.08s (0:04:53)

$ cd web && bun run lint && bun run typecheck && bun run test:ci && bun run build
$ eslint . --max-warnings=0
✓ Types generated successfully
 Test Files  30 passed (30)
      Tests  128 passed (128)
✓ Compiled successfully

$ cd mobile && dart format --output=none --set-exit-if-changed lib test && flutter analyze && flutter test
Formatted 50 files (0 changed) in 0.21 seconds.
No issues found! (ran in 3.6s)
00:16 +73: All tests passed!

$ flutter build apk --debug
√ Built build\app\outputs\flutter-apk\app-debug.apk

$ docker compose up --build -d && docker compose exec backend uv run python -m app.cli seed
Seed complete: ..., requests_created=0, ..., notifications_created=51
$ ./scripts/smoke.sh
SMOKE TEST PASSED
```

The seed was run on the existing demo database: it only added the notifications (nothing else was
created or changed, SEED-04).

### Manual check (to do by the project owner)

- Web, `customer.a`: open a completed request → "Technician visit: Timur Technician, … ·
  Completed"; a request whose priority the dispatcher changed → "Priority changed: Normal → High"
  in History, no reason text.
- Web, `dispatcher.a`, on a weekend or after 18:00: a request → visit panel → Start is the next
  working day 09:00 (or the next :00/:30 in working hours).
- Web, Admin → Settings → Holidays: type `25.12.26` → saved as 25 Dec 2026; the calendar button
  opens a month view; `31.02.26` shows an error.
- Sign-in page and the session-expired dialog: the eye button shows/hides the password.
- The bell is not empty for every demo account (also `tech.a` on Android).
- Android: install the new APK (`adb install -r mobile/build/app/outputs/flutter-apk/app-debug.apk`),
  switch the phone between light and dark mode, open a job: colored chips, section cards, the big
  button at the bottom; a completed job shows its last visit; History has no "Note note".
