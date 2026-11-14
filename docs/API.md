# FixFlow API

REST under `/api/v1`. Interactive OpenAPI: <http://localhost:8000/docs>.

## Conventions

- **Authentication.** Web: `httpOnly` cookie `fixflow_session` set by `POST /auth/login`.
  Mobile and scripts: `Authorization: Bearer <token>`. In `/docs` press **Authorize** and paste
  the token (from `POST /auth/login` with `"client": "mobile"`) into `bearerAuth`.
- **Organization.** Every org-scoped endpoint requires `X-Org-Id: <organization uuid>`. The
  server checks an active membership in that org on every request. Two read-only GET endpoints
  that browsers open without custom headers also accept `?org_id=`: `/events/stream` and
  `/files/{id}/content` (the same membership check; header and query must not disagree →
  `400 ORG_MISMATCH`).
- **Errors.** Always
  `{"error": {"code": "...", "message": "...", "details": {...}, "request_id": "..."}}`.
  Every response carries `X-Request-ID`.

  | Status | Meaning | Example codes |
  |---|---|---|
  | 400 | malformed request | `ORG_HEADER_REQUIRED`, `ORG_HEADER_INVALID` |
  | 401 | no, invalid, expired or revoked session; bad login | `UNAUTHENTICATED`, `SESSION_EXPIRED`, `SESSION_REVOKED`, `INVALID_CREDENTIALS`, `ACCOUNT_DISABLED` |
  | 403 | same org, role not allowed; foreign browser origin | `FORBIDDEN_ROLE`, `ORIGIN_NOT_ALLOWED` |
  | 404 | not found **or belongs to another org** | `ORG_NOT_FOUND`, `NOT_FOUND`, `SKILL_NOT_FOUND` |
  | 409 | conflict with existing data; a race PostgreSQL aborted (retry after reload) | `LAST_ADMIN`, `HOLIDAY_EXISTS`, `MEMBERSHIP_EXISTS`, `CONSTRAINT_VIOLATION`, `CONCURRENT_UPDATE` |
  | 413 | body or file too large | `PAYLOAD_TOO_LARGE`, `FILE_TOO_LARGE` |
  | 422 | validation failed | `VALIDATION_ERROR`, `PASSWORD_REQUIRED` |
  | 429 | too many failed logins | `RATE_LIMITED` |

- **Pagination.** `?limit=` (1–100, default 20) and `?offset=` (≥ 0). Response:
  `{"items": [...], "total": 42, "limit": 20, "offset": 0}`.

## Worked examples (API-09)

Captured with `curl` from the compose stack on 2026-11-13 after `docker compose down -v`,
`up --build -d` and `python -m app.cli seed` (demo data, DEMO-ONLY password). Ids are real
values from that run; the session token is shortened. Long responses are trimmed with `…`.
Every request after login sends `Authorization: Bearer $TOKEN` and `X-Org-Id: $ORG`.

### 1. Log in (as the Android app does)

```bash
curl -s -X POST http://localhost:8000/api/v1/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"customer.a@demo.fixflow.local","password":"demo-pass-2026","client":"mobile"}'
```

```json
HTTP 200
{"user":{"id":"d35199c0-a1a7-583f-b629-57a063be531a","email":"customer.a@demo.fixflow.local","full_name":"Kanykei Customer"},
 "memberships":[{"membership_id":"bd8e183b-3e01-55cf-a0b0-c54d00470d90","organization_id":"eaec3484-2300-5aa5-8015-efd056c869d8",
   "organization_name":"Ala-Too Facility Service","organization_slug":"alatoo-service","timezone":"Asia/Bishkek","role":"CUSTOMER"}],
 "session":{"client":"mobile","expires_at":"2026-11-14T03:27:00.444749Z"},
 "token":"Rid5qF5g…"}
```

A browser sends `"client":"web"` instead and receives the httpOnly cookie `fixflow_session`
(no token in the body).

### 2. Create a request (customer)

```bash
curl -s -X POST http://localhost:8000/api/v1/requests \
  -H "Authorization: Bearer $TOKEN" -H "X-Org-Id: eaec3484-2300-5aa5-8015-efd056c869d8" \
  -H 'Content-Type: application/json' \
  -d '{"title":"Lamp in the cafe hall flickers",
       "description":"The pendant lamp above table 5 flickers all evening.",
       "category_id":"2b687aff-b684-5b12-828b-cb5fb92b16d8",
       "property_id":"8c4f77d2-c72e-5f8a-90af-d82dcdc469c9","priority":"NORMAL"}'
```

```json
HTTP 201
{"id":"224a099b-4186-4ff9-b2b3-f87662ab2471","title":"Lamp in the cafe hall flickers","status":"SUBMITTED","priority":"NORMAL",
 "category":{"id":"2b687aff-b684-5b12-828b-cb5fb92b16d8","name":"Electrical repair"},
 "property":{"id":"8c4f77d2-c72e-5f8a-90af-d82dcdc469c9","name":"Navat Cafe, Main Hall","address":"Kievskaya St 77, Bishkek", …},
 "current_assignment":null,"created_at":"2026-11-13T15:27:02.954840Z",
 "sla":{"status":"ON_TRACK","priority":"NORMAL","budget_seconds":86400,"used_seconds":0,
        "due_at":"2026-11-18T09:00:00Z","at_risk_at":"2026-11-17T12:00:00Z","paused":false,"timezone":"Asia/Bishkek", …},
 "allowed_actions":[{"action":"transition","to_status":"CANCELED", …},{"action":"add_note", …}], …}
```

Created on Friday 21:27 Bishkek time, so the 24 working hours of NORMAL start on Monday 09:00
and end on Wednesday 15:00 local = `09:00Z`.

### 3. Assign a technician (dispatcher, after `TRIAGED`)

```bash
curl -s -X POST http://localhost:8000/api/v1/requests/224a099b-4186-4ff9-b2b3-f87662ab2471/assignment \
  -H "Authorization: Bearer $DISPATCHER" -H "X-Org-Id: $ORG" \
  -H 'Idempotency-Key: assign-224a099b-1' -H 'Content-Type: application/json' \
  -d '{"technician_id":"b1fcc46b-683c-547d-92ea-9663cd8cab26",
       "start_at":"2027-01-12T11:00:00+06:00","end_at":"2027-01-12T12:30:00+06:00"}'
```

```json
HTTP 201
{"id":"224a099b-4186-4ff9-b2b3-f87662ab2471","status":"SCHEDULED",
 "current_assignment":{"id":"cad69648-b8d5-4c86-8bba-b1a60364d563","technician_id":"b1fcc46b-683c-547d-92ea-9663cd8cab26",
   "technician_name":"Timur Technician","start_at":"2027-01-12T05:00:00Z","end_at":"2027-01-12T06:30:00Z","status":"SCHEDULED",
   "has_completion_photo":false}, …}
```

The same command sent again with the same `Idempotency-Key` (a retry after a timeout) returns
`HTTP 201` with the identical body and creates nothing. The same key with another body:

```json
HTTP 409
{"error":{"code":"IDEMPOTENCY_KEY_REUSED","message":"This command id was already used for a different command",
  "details":{"scope":"assignment.create"},"request_id":"12765a4e3f2d4854a9be12934608e3ae"}}
```

### 4. Conflict: the same technician at an overlapping time

A second triaged request (`94b0a7e6-73f4-43c9-b5a2-92b330362788`), 12:00–13:00 the same day:

```bash
curl -s -X POST http://localhost:8000/api/v1/requests/94b0a7e6-73f4-43c9-b5a2-92b330362788/assignment \
  -H "Authorization: Bearer $DISPATCHER" -H "X-Org-Id: $ORG" -H 'Content-Type: application/json' \
  -d '{"technician_id":"b1fcc46b-683c-547d-92ea-9663cd8cab26",
       "start_at":"2027-01-12T12:00:00+06:00","end_at":"2027-01-12T13:00:00+06:00"}'
```

```json
HTTP 409
{"error":{"code":"ASSIGNMENT_CONFLICT","message":"The technician already has a visit at this time",
  "details":{"rejections":[{"code":"OVERLAPS_ASSIGNMENT","message":"The technician already has a visit at this time",
    "details":{"assignments":[{"id":"cad69648-b8d5-4c86-8bba-b1a60364d563",
      "start_at":"2027-01-12T05:00:00+00:00","end_at":"2027-01-12T06:30:00+00:00"}]}}]},
  "request_id":"2505a2f740df4d3289996e2bc8d0d0d0"}}
```

When two dispatchers send overlapping assignments at the same moment, the database decides:
one gets `201`, the other this `409` (`./scripts/race-demo.sh` shows it with 10 parallel calls).

### 5. Replay of an offline command (technician, request `IN_PROGRESS`)

The Android outbox stores every command with a `client_command_id` and resends it after a lost
connection. Sending it twice:

```bash
curl -s -X POST http://localhost:8000/api/v1/requests/224a099b-4186-4ff9-b2b3-f87662ab2471/notes \
  -H "Authorization: Bearer $TECHNICIAN" -H "X-Org-Id: $ORG" -H 'Content-Type: application/json' \
  -d '{"body":"Replaced the starter of the pendant lamp.","visibility":"PUBLIC",
       "client_command_id":"6b0f3c56-2f43-4d8e-9a51-0d3c2a7e9b11"}'
```

```json
HTTP 201   (first call)
HTTP 201   (replay: the same note, nothing new is stored)
{"id":"10b952fc-8da9-4bfa-91e0-77b5b3077f5f","request_id":"224a099b-4186-4ff9-b2b3-f87662ab2471","kind":"NOTE",
 "visibility":"PUBLIC","body":"Replaced the starter of the pendant lamp.","author_name":"Timur Technician",
 "created_at":"2026-11-13T15:27:25.452178Z","attachments":[]}
```

The same `client_command_id` with different text (the client has a bug or the id was reused):

```json
HTTP 409
{"error":{"code":"IDEMPOTENCY_KEY_REUSED","message":"This command id was already used for a different command",
  "details":{"scope":"note.create"},"request_id":"ac63446576564f51825284c7046b8905"}}
```

Material write-offs (`POST /requests/{id}/materials`) and photo uploads behave the same way.
`./scripts/smoke.sh` repeats steps 1–5 and the rest of the lifecycle against a running stack.

## Auth and current user

| Method | Path | Notes |
|---|---|---|
| POST | `/auth/login` | body `{email, password, client: "web" \| "mobile"}` |
| POST | `/auth/logout` | revokes the current session, clears the cookie, `204` |
| GET | `/me` | user, active memberships, session expiry |

```console
$ curl -s -X POST localhost:8000/api/v1/auth/login -H 'Content-Type: application/json' \
    -d '{"email":"admin.a@demo.fixflow.local","password":"demo-pass-2026","client":"mobile"}'
{"user":{"id":"91f33350-891a-5c83-a764-2276e7e96619","email":"admin.a@demo.fixflow.local","full_name":"Aida Admin"},
 "memberships":[{"membership_id":"4bcdcf86-1365-55f6-9894-dcec73c7e0b8","organization_id":"eaec3484-2300-5aa5-8015-efd056c869d8",
   "organization_name":"Ala-Too Facility Service","organization_slug":"alatoo-service","timezone":"Asia/Bishkek","role":"ADMIN"}],
 "session":{"client":"mobile","expires_at":"..."},"token":"<token>"}
```

With `"client": "web"` (the default) the token is **not** in the body; the response sets
`Set-Cookie: fixflow_session=...; HttpOnly; Max-Age=43200; Path=/; SameSite=lax`.

```console
$ curl -s -X POST localhost:8000/api/v1/auth/logout -H "Authorization: Bearer $TOKEN" -w "%{http_code}\n"
204
$ curl -s localhost:8000/api/v1/me -H "Authorization: Bearer $TOKEN"
{"error":{"code":"SESSION_REVOKED","message":"Session has been revoked; please sign in again","details":{},"request_id":"..."}}
```

## Org administration (role ADMIN)

All paths below are under `/api/v1/admin` and need `X-Org-Id`. Every change writes an audit
event with safe before/after values.

| Method | Path | Notes |
|---|---|---|
| GET, PATCH | `/settings` | `name`, `timezone` (IANA, validated) |
| GET, PUT | `/working-hours` | whole weekly schedule `{intervals: [{weekday, start_time, end_time}]}`; 0 = Monday |
| GET, POST | `/holidays` | `{day: "2026-12-31", name}`; same day twice → `409 HOLIDAY_EXISTS` |
| DELETE | `/holidays/{id}` | `204` |
| GET | `/members` | filters `role`, `is_active`, `q` (name/email) |
| POST | `/members` | `{email, full_name, role, password?}`; password required only for a new account |
| PATCH | `/members/{membership_id}` | `{role?, is_active?}`; last admin → `409 LAST_ADMIN` |
| GET, POST | `/skills` | |
| PATCH | `/skills/{id}` | `{name?, is_active?}` |
| GET, POST | `/categories` | `{name, description, default_duration_minutes (30–1440), required_skill_ids}` |
| PATCH | `/categories/{id}` | also `is_active: false` to retire a category |
| GET | `/technicians` | technician profiles with skills and weekly `availability` |
| PATCH | `/technicians/{id}` | `{notes?, is_active?}`; inactive → no new assignments (ROLE-05) |
| PUT | `/technicians/{id}/skills` | `{skill_ids: [...]}` (skills of the same org only) |
| PUT | `/technicians/{id}/availability` | weekly availability, same body as `/working-hours` (local time of the org); no intervals = never available |
| GET, POST | `/technicians/{id}/time-off` | `{start_at, end_at, reason?}` UTC `[start, end)`, offset required; may overlap an existing visit (shown as a conflict in `/schedule`) |
| DELETE | `/technicians/{id}/time-off/{time_off_id}` | `204` |

```console
$ curl -s localhost:8000/api/v1/admin/settings -H "Authorization: Bearer $TOKEN" -H "X-Org-Id: $ORG_A"
{"id":"eaec3484-2300-5aa5-8015-efd056c869d8","name":"Ala-Too Facility Service","slug":"alatoo-service","timezone":"Asia/Bishkek","currency":"KGS"}

$ curl -s localhost:8000/api/v1/admin/settings -H "Authorization: Bearer $TOKEN" -H "X-Org-Id: $ORG_B"   # not a member
{"error":{"code":"ORG_NOT_FOUND","message":"Organization not found","details":{},"request_id":"..."}}

$ curl -s -X PUT localhost:8000/api/v1/admin/working-hours -H "Authorization: Bearer $TOKEN" -H "X-Org-Id: $ORG_A" \
    -H 'Content-Type: application/json' \
    -d '{"intervals":[{"weekday":0,"start_time":"09:00","end_time":"13:00"},{"weekday":0,"start_time":"14:00","end_time":"18:00"}]}'
{"intervals":[{"weekday":0,"start_time":"09:00:00","end_time":"13:00:00"},{"weekday":0,"start_time":"14:00:00","end_time":"18:00:00"}]}
```

## Properties and assets

Paths under `/api/v1`, `X-Org-Id` required. Write: DISPATCHER/ADMIN. Read: staff (whole org),
customer (own active properties and their assets). Technician: `403` on these lists.

| Method | Path | Notes |
|---|---|---|
| GET, POST | `/properties` | `{name, address, access_instructions?, customer_membership_id?}`; filters `q`, `is_active` |
| GET, PATCH | `/properties/{id}` | `is_active: false` deactivates; owner must be an active CUSTOMER of the org (`422 NOT_A_CUSTOMER`) |
| GET, POST | `/assets` | `{property_id, code, name, asset_type, serial_number?, installed_on?, status?, notes?}`; filters `property_id`, `status`, `q`; duplicate code → `409 ASSET_CODE_TAKEN` |
| GET | `/assets/{id}` | asset page: `open_requests`, `last_completed`, `next_planned` |
| PATCH | `/assets/{id}` | edit fields, `status` + `status_reason`; RETIRED is final → `409 ASSET_RETIRED` |
| GET | `/assets/{id}/history` | asset history, newest first (paginated) |

## Service requests

| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/categories` | any member | active categories (for the request form) |
| POST | `/requests` | CUSTOMER | `{title 5–120, description 20–3000, category_id, property_id, asset_id?, priority, preferred_start_at?, preferred_end_at?}`; foreign ids → `404`; retired asset → `409` |
| GET | `/requests` | any member (scoped) | `q`, `status` (repeatable), `priority`, `category_id`, `property_id`, `asset_id`, `technician_id`, `sla_status` (repeatable: `ON_TRACK`, `AT_RISK`, `OVERDUE`), `sort` = `±created_at`, `±updated_at`, `±priority`, `±sla_due_at` (paused clocks last); items carry `sla_status`, `sla_due_at` |
| GET | `/requests/{id}` | any member (scoped) | details + `sla` + `feedback` + `allowed_actions` for the caller + `timeline`. Actions: `transition` (with `to_status`, `reason_required`, `note_required`, `photo_required`), `add_note`, `use_material`, `assign`, `reschedule`, `triage`, `mark_duplicate`, `add_triage_note`, `decide_estimate` (the customer, a version is AWAITING_APPROVAL), `rate` (the customer, CLOSED and not rated yet) |
| POST | `/requests/{id}/transitions` | by the transition table | `{to_status, reason?, note?, expected_status?, feedback?}`; `feedback = {rating 1–5, comment ≤1000}` only when the CUSTOMER closes (`COMPLETED → CLOSED`), saved in the same transaction, otherwise `422 FEEDBACK_NOT_ALLOWED`; see the error codes below |
| POST | `/requests/{id}/feedback` | CUSTOMER (own) | `{rating 1–5, comment?}` → `201` + details; only a CLOSED request without a rating: not closed → `409 REQUEST_NOT_CLOSED`, already rated → `409 FEEDBACK_EXISTS` (UNIQUE in the DB, also for parallel calls) |
| PATCH | `/requests/{id}/triage` | DISPATCHER/ADMIN | `{category_id?, priority?, reason}` |
| POST | `/requests/{id}/duplicate` | DISPATCHER/ADMIN | `{duplicate_of_id, reason?}`; self → `422`, cycle → `409 DUPLICATE_CYCLE` |
| POST | `/requests/{id}/triage-notes` | DISPATCHER/ADMIN | `{body, client_command_id}`; internal note of kind `TRIAGE`; idempotent like `/notes` |
| POST | `/requests/{id}/notes` | anyone who sees the request | `{body 1–5000, visibility PUBLIC\|INTERNAL, client_command_id}` → `201`; customer + INTERNAL → `403 INTERNAL_NOTE_FORBIDDEN`; CLOSED/CANCELED → `409 REQUEST_FINAL`; idempotent (see below) |
| GET | `/requests/{id}/notes` | anyone who sees the request | oldest first; customers get PUBLIC notes only. Notes have no edit/delete endpoints |

Visit fields of `GET /requests/{id}`: `current_assignment` (the active visit or `null`);
`last_visit` (the latest COMPLETED visit, only when there is no active one — so a finished request
still shows technician and time); `default_visit_start` (DISPATCHER/ADMIN only, `null` for others
and for final requests: the next working slot of the org calendar on a 30-minute grid, the default
start of the assign form).

Timeline kinds: `CREATED`, `STATUS_CHANGED`, `NOTE` (summary "Note", or e.g. "Triage note"),
`ASSIGNED`, estimate/material/file/feedback entries. Triage: staff get `TRIAGE_UPDATED`
("Priority changed: Normal → High; Category changed: …", details `before`/`after` with the
reason); the customer gets `PRIORITY_CHANGED` / `CATEGORY_CHANGED` with details `{from, to}` and
no reason. `DUPLICATE_MARKED` is staff-only.

Transition errors: `409 ILLEGAL_TRANSITION` (not in the table), `409 USE_ASSIGNMENT_ENDPOINT`
(`→ SCHEDULED`, use `POST /requests/{id}/assignment`), `409 STATUS_CHANGED` (stale `expected_status`), `403
TRANSITION_FORBIDDEN_FOR_ROLE`, `403 NOT_ASSIGNED_TECHNICIAN`, `404 REQUEST_NOT_FOUND`, `422
REASON_REQUIRED`, `422 NOTE_REQUIRED`, `409 ESTIMATE_NOT_APPROVED` (`ACCEPTED → IN_PROGRESS` while
the current sent estimate is waiting or rejected), `422 COMPLETION_NOTE_REQUIRED` (`→ COMPLETED`
needs `note` of at least 20 characters).

```console
$ curl -s -X POST localhost:8000/api/v1/requests/$RID/transitions -H "Authorization: Bearer $DISPATCHER" \
    -H "X-Org-Id: $ORG_A" -H 'Content-Type: application/json' -d '{"to_status":"IN_PROGRESS"}'
{"error":{"code":"ILLEGAL_TRANSITION","message":"Cannot move a request from TRIAGED to IN_PROGRESS",
 "details":{"from_status":"TRIAGED","to_status":"IN_PROGRESS","allowed_targets":["CANCELED","SCHEDULED"]},"request_id":"..."}}
```

## Scheduling (phase 4)

| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/requests/{id}/candidates` | DISPATCHER/ADMIN | `start_at`, `end_at` (both or neither), `eligible_only`, `limit`/`offset`. Every technician with `skill_names`, `missing_skills`, `eligible`, `rejections[]`, `load` (visits/minutes on the local day and week). Eligible first, then least loaded |
| GET | `/requests/{id}/slot-suggestions` | DISPATCHER/ADMIN | Smart Slot Finder: up to 3 best visits in the next 7 days (30-minute grid, category default duration), one per technician while possible, each re-checked with the assignment rules. `items[]`: `technician_id`, `technician_name`, `start_at`, `end_at`, `in_preferred_window`, `sla_margin_minutes`, `load_minutes_day`, `available_minutes_day`, `reasons[]`; plus `duration_minutes`, `timezone`, `searched_from/to`, `ranking`. Request not assignable now → 409 (same as assign). Book with `POST /requests/{id}/assignment` |
| POST | `/requests/{id}/assignment` | DISPATCHER/ADMIN | `{technician_id, start_at, end_at}` → `201` request details; TRIAGED → SCHEDULED + assignment in one transaction; optional `Idempotency-Key` |
| POST | `/requests/{id}/assignment/reschedule` | DISPATCHER/ADMIN | `{technician_id, start_at, end_at, reason}` (reason 3–1000, required); SCHEDULED/ACCEPTED only; old assignment → UNASSIGNED, history `→ TRIAGED → SCHEDULED`, new assignment; optional `Idempotency-Key` |
| GET | `/schedule` | staff; TECHNICIAN (own only) | `date` (local), `view=day\|week` (Monday–Sunday), `technician_id?`, `include_ended?`. Per technician: availability windows, time off, visits with `conflicts` |

Unassign and decline are transitions: `POST /requests/{id}/transitions {"to_status": "TRIAGED"}`
(staff: unassign, technician: decline). The assignment row stays with status UNASSIGNED/DECLINED.

The same rule set answers both the candidate list and the assignment command, so their reason
codes always match:

| Code | Meaning | Assignment answer |
|---|---|---|
| `END_BEFORE_START`, `DURATION_TOO_SHORT`, `START_IN_PAST` | bad time (SCHED-02, minimum 30 min) | `422` with this code |
| `TECHNICIAN_INACTIVE` | profile, membership or account disabled (ROLE-05) | `409 ASSIGNMENT_REJECTED` |
| `MISSING_SKILLS` | lacks one of the category skills (`details.missing_skills`) | `409 ASSIGNMENT_REJECTED` |
| `OUTSIDE_AVAILABILITY` | not inside ONE weekly interval in the org timezone (also: crosses local midnight) | `409 ASSIGNMENT_REJECTED` |
| `TIME_OFF` | overlaps a time-off interval | `409 ASSIGNMENT_REJECTED` |
| `OVERLAPS_ASSIGNMENT` | overlaps an active visit `[start, end)` | `409 ASSIGNMENT_CONFLICT` (alone) |

All reasons are listed in `error.details.rejections`. A race that passes the pre-check is stopped
by the EXCLUDE constraint → `409 ASSIGNMENT_CONFLICT` with `details.constraint =
"ex_assignments_no_overlap"`. Other errors: `404 TECHNICIAN_NOT_FOUND` (also another org),
`409 ILLEGAL_TRANSITION` (request not TRIAGED), `409 NOTHING_TO_RESCHEDULE`,
`422 WINDOW_INCOMPLETE` (candidates), `403 FORBIDDEN_ROLE`.

```console
$ curl -s "localhost:8000/api/v1/requests/$RID/candidates?start_at=2026-11-17T11:00:00%2B06:00&end_at=2026-11-17T12:00:00%2B06:00" \
    -H "Authorization: Bearer $DISPATCHER" -H "X-Org-Id: $ORG_A"
{"items":[{"full_name":"Gulnara Technician","eligible":true,"rejections":[],...},
          {"full_name":"Azamat Technician","eligible":false,"rejections":[{"code":"TIME_OFF",...}],...},
          {"full_name":"Erlan Technician","eligible":false,"missing_skills":["Electrical"],...}],"total":4,...}

$ curl -s -X POST localhost:8000/api/v1/requests/$RID2/assignment -H "Authorization: Bearer $DISPATCHER" \
    -H "X-Org-Id: $ORG_A" -H 'Content-Type: application/json' \
    -d '{"technician_id":"'$TECH_A'","start_at":"2026-11-17T11:30:00+06:00","end_at":"2026-11-17T12:30:00+06:00"}'
{"error":{"code":"ASSIGNMENT_CONFLICT","message":"The technician already has a visit at this time",
 "details":{"rejections":[{"code":"OVERLAPS_ASSIGNMENT",...}]},"request_id":"..."}}
```

## Idempotent commands (phase 5a)

A client gives a retryable command a stable id. The server stores the id with a hash of the
command and the original response **in PostgreSQL**, in the same transaction as the effect, so
the protection survives restarts and works across API workers:

- same id + same command → the original response again (same status, same body), no new effect;
- same id + different command → `409 IDEMPOTENCY_KEY_REUSED`;
- refused commands (409/422) are not stored: after fixing the cause the same id can succeed.

| Command | How the id is sent |
|---|---|
| `POST /requests/{id}/notes`, `POST /requests/{id}/triage-notes` | body `client_command_id` (UUID, **required**) |
| `POST /requests/{id}/materials` | body `client_command_id` (UUID, **required**) |
| `POST /requests/{id}/assignment`, `.../assignment/reschedule` | header `Idempotency-Key` (optional, 8–128 chars `[A-Za-z0-9_.:-]`) |
| `POST /estimates/{id}/approve`, `/reject` | header `Idempotency-Key` (optional) |
| `POST /requests/{id}/files` | form field `client_command_id` (UUID, **required**); the payload hash includes the file's SHA-256 |
| `POST /maintenance-plans/generate` | header `Idempotency-Key` (optional); without it a repeat is still safe (see below) |

Ids are scoped per organization, user and command type. PM generation is additionally protected
by the database: `UNIQUE(maintenance_plan_id, occurrence_date)` + `ON CONFLICT DO NOTHING`.

## Estimates (phase 5a)

Money is integer tyiyn (1 KGS = 100 tyiyn); every amount also has a `*_display` text in KGS.

| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/requests/{id}/estimates` | anyone who sees the request | all versions, newest first; customers and technicians do not see DRAFTs |
| POST | `/requests/{id}/estimates` | DISPATCHER/ADMIN | `{labor_minutes ≥ 0, labor_rate_tyiyn_per_hour ≥ 0, lines: [{inventory_item_id?, description, quantity > 0 (integer), unit_price_tyiyn ≥ 0}]}` → `201` DRAFT with the next version; `409 DRAFT_EXISTS`, `409 REQUEST_NOT_ESTIMABLE` (COMPLETED/CLOSED/CANCELED), `404 INVENTORY_ITEM_NOT_FOUND` |
| GET | `/estimates/{id}` | as above | one version with lines, totals, `decided_by_name`, `decided_at`, `rejection_reason` |
| PUT | `/estimates/{id}` | DISPATCHER/ADMIN | replace a DRAFT's content; sent → `409 ESTIMATE_IMMUTABLE` |
| POST | `/estimates/{id}/submit` | DISPATCHER/ADMIN | DRAFT → AWAITING_APPROVAL; the previous current version → SUPERSEDED; `409 ESTIMATE_NOT_DRAFT`, `409 NO_CUSTOMER_TO_APPROVE` |
| POST | `/estimates/{id}/withdraw` | DISPATCHER/ADMIN | `{reason}`; DRAFT/AWAITING_APPROVAL/REJECTED → SUPERSEDED; `409 ESTIMATE_NOT_WITHDRAWABLE` |
| POST | `/estimates/{id}/approve` | the request's CUSTOMER | AWAITING_APPROVAL → APPROVED; already decided/superseded → `409 ESTIMATE_NOT_AWAITING_APPROVAL` |
| POST | `/estimates/{id}/reject` | the request's CUSTOMER | `{reason 3–1000}` → REJECTED |

Two decisions at the same moment: exactly one wins, the other gets `409`.
Start of work (`ACCEPTED → IN_PROGRESS`) is refused with `409 ESTIMATE_NOT_APPROVED` while the
current sent version waits or was rejected.

```console
POST /requests/$RID/estimates  {"labor_minutes":90,"labor_rate_tyiyn_per_hour":120000,
     "lines":[{"inventory_item_id":"$ITEM","description":"Tap cartridge 35 mm","quantity":1,"unit_price_tyiyn":45000}]}
201 {"version":1,"status":"DRAFT","labor_total_display":"1 800,00 KGS",
     "materials_total_display":"450,00 KGS","total_display":"2 250,00 KGS",...}
PUT  /estimates/$EST  (after submit)
409 {"error":{"code":"ESTIMATE_IMMUTABLE","details":{"status":"AWAITING_APPROVAL","version":1},...}}
POST /requests/$RID/transitions {"to_status":"IN_PROGRESS"}   (technician, before approval)
409 {"error":{"code":"ESTIMATE_NOT_APPROVED","details":{"estimate_id":"...","version":1,"status":"AWAITING_APPROVAL"},...}}
POST /estimates/$EST/approve   Idempotency-Key: approve-1   (sent twice)
200 {"status":"APPROVED","decided_by_name":"Kanykei Customer",...}   (both times, same body)
POST /estimates/$EST/reject    Idempotency-Key: approve-1   {"reason":"Too expensive"}
409 {"error":{"code":"IDEMPOTENCY_KEY_REUSED","details":{"scope":"estimate.decision"},...}}
```

## Inventory (phase 5a)

Quantities are integers in the item's base unit (`pcs`, `m`, `l`, ...).

| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/inventory/items` | DISPATCHER/ADMIN/TECHNICIAN | `low_stock=true` (on hand ≤ reorder threshold), `q` (code/name), `include_inactive` (staff); every item has `is_low_stock` |
| POST | `/inventory/items` | ADMIN | `{code, name, unit, unit_price_tyiyn, reorder_threshold?, initial_quantity?}`; code unique per org → `409 ITEM_CODE_TAKEN`; initial quantity is recorded as a restock |
| GET | `/inventory/items/{id}` | DISPATCHER/ADMIN/TECHNICIAN | another org → `404` |
| PATCH | `/inventory/items/{id}` | ADMIN | `name`, `unit`, `reorder_threshold`, `unit_price_tyiyn`, `is_active`; the stock level is not editable |
| POST | `/inventory/items/{id}/restocks` | ADMIN | `{quantity > 0, reason}` → `201` with `on_hand_after` |
| GET | `/inventory/items/{id}/restocks` | DISPATCHER/ADMIN/TECHNICIAN | newest first: quantity, reason, author, time |
| POST | `/requests/{id}/materials` | assigned TECHNICIAN | `{item_id, quantity > 0, client_command_id}` → `201` usage with the unit price snapshot and `on_hand_after`; request not IN_PROGRESS → `409 REQUEST_NOT_IN_PROGRESS`; not enough stock → `409 INSUFFICIENT_STOCK` (nothing changes) |
| GET | `/requests/{id}/materials` | anyone who sees the request | materials used, with the price at the time of use |

```console
POST /requests/$RID/materials {"item_id":"$ITEM","quantity":2,"client_command_id":"$CMD"}
201 {"quantity":2,"total_display":"900,00 KGS","on_hand_after":0,...}
POST /requests/$RID/materials {"item_id":"$ITEM","quantity":2,"client_command_id":"$CMD"}   (offline replay)
201 (same usage id, stock unchanged)
POST /requests/$RID/materials {"item_id":"$ITEM","quantity":1,"client_command_id":"<new>"}
409 {"error":{"code":"INSUFFICIENT_STOCK","details":{"requested":1,"on_hand":0},...}}
POST /requests/$RID/materials {"item_id":"$ITEM","quantity":1,"client_command_id":"$CMD"}
409 {"error":{"code":"IDEMPOTENCY_KEY_REUSED","details":{"scope":"material.use"},...}}
```

## Files (phase 5b)

Images only: JPEG, PNG or WebP, at most 10 MiB and 10 000 px per side / 40 megapixels. The
server opens every upload with Pillow (only these three decoders) and fully decodes it; the
stored content type is the format Pillow found, never the file name or the client's
`Content-Type`. Files are written to the `uploads` volume as `<org_id>/<uuid>.<ext>` and are
served only through the endpoint below.

| Method | Path | Who | Notes |
|---|---|---|---|
| POST | `/requests/{id}/files` | see `kind` | multipart: `file`, `kind`, `client_command_id` (UUID, **required**) → `201` file. Not an image / broken → `422 INVALID_IMAGE`; too many pixels → `422 IMAGE_TOO_LARGE`; over 10 MiB → `413 FILE_TOO_LARGE`; body far over the limit → `413 PAYLOAD_TOO_LARGE` |
| GET | `/requests/{id}/files` | anyone who sees the request | files the caller may see, oldest first |
| GET | `/files/{id}/content` | anyone who may see the file | the bytes, `X-Content-Type-Options: nosniff`, `Cache-Control: private`. Org via `X-Org-Id` **or** `?org_id=` (for `<img src>`). Another org / other customer / unassigned technician / internal note for a customer → `404 FILE_NOT_FOUND` |

`kind`:

- `REQUEST` — the customer's photo of the problem (REQ-01); only the request's customer, at most
  **3** per request → `409 TOO_MANY_PHOTOS`; not on CLOSED/CANCELED (`409 REQUEST_FINAL`);
- `EVIDENCE` — the assigned technician's photo of the work, only while IN_PROGRESS/BLOCKED
  (`409 REQUEST_NOT_IN_PROGRESS`, others `403 NOT_ASSIGNED_TECHNICIAN`);
- `NOTE` — an attachment for a note: upload first, then send its id in `attachment_ids`
  (max 3) of `POST /requests/{id}/notes`. Until a note claims it, only the uploader sees it;
  afterwards it is visible like the note (customers never see attachments of INTERNAL notes).
  Someone else's / another request's file → `404 ATTACHMENT_NOT_FOUND`, already attached →
  `409 ATTACHMENT_ALREADY_USED`.

Request details have `attachments` (visible files), notes have `attachments`, the timeline has
`FILE_ADDED` entries. Completing a request (`IN_PROGRESS → COMPLETED`) needs at least one
`EVIDENCE` photo, or an attachment of the technician's note, uploaded by the assigned technician
during the current visit → else `422 COMPLETION_PHOTO_REQUIRED` (LIFE-05).
`GET /requests/{id}` reports the same check as `current_assignment.has_completion_photo`, so the
mobile app can tell the technician before sending `COMPLETED`; the server still re-checks.

```console
curl -H "Authorization: Bearer $T" -H "X-Org-Id: $ORG" \
     -F "file=@fake.jpg;type=image/jpeg" -F kind=REQUEST -F client_command_id=$(uuidgen) \
     $API/requests/$RID/files                       # a text file renamed to .jpg
422 {"error":{"code":"INVALID_IMAGE","message":"The file is not a valid JPEG, PNG or WebP image",...}}
curl ... -F "file=@leak.png;type=image/png" -F kind=REQUEST -F client_command_id=$CMD ...
201 {"id":"$FILE","kind":"REQUEST","content_type":"image/png","width":64,"height":48,
     "content_url":"/api/v1/files/$FILE/content",...}
curl ... (same $CMD and the same file again)        → 201, the same id, no second copy
curl ... (4th REQUEST photo)
409 {"error":{"code":"TOO_MANY_PHOTOS","details":{"max":3},...}}
curl -H "Authorization: Bearer $T" "$API/files/$FILE/content?org_id=$ORG"   → 200 image/png
```

## SLA (phase 6a)

`sla` in the request details (times in UTC, show them in `timezone`):

```json
{"status": "AT_RISK", "final": false, "priority": "HIGH",
 "budget_seconds": 28800, "used_seconds": 23400, "remaining_seconds": 5400,
 "due_at": "2026-11-16T09:00:00Z", "at_risk_at": "2026-11-16T07:00:00Z",
 "paused": false, "paused_since": null, "stopped_at": null,
 "escalated_at": null, "timezone": "Asia/Bishkek",
 "events": [{"kind": "STARTED", "at": "2026-11-13T10:00:00Z", "priority": "HIGH"}]}
```

- `status`: `OVERDUE` after `due_at`, `AT_RISK` from `at_risk_at` (at most 25% of the budget of the
  current priority left), else `ON_TRACK`. `remaining_seconds` is negative when overdue.
- `paused`: an estimate awaits the customer's approval; `due_at` is `null` meanwhile.
- `final`: completed or canceled; status and remaining time are frozen at `stopped_at`.
- `events` and `escalated_at` are filled for dispatchers and admins only.

| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/sla/overdue` | DISPATCHER/ADMIN | open requests of the org past their deadline, oldest first; paginated; `{id, title, status, priority, property_name, technician_name, due_at, paused, escalated_at}` |

Escalation is a local command (SLA-07), safe to repeat and to run concurrently:

```console
$ docker compose exec backend uv run python -m app.cli sla-scan
SLA scan: organizations=2, checked=6, overdue=0, escalated=0
$ docker compose exec backend uv run python -m app.cli sla-scan --now 2026-12-30T12:00:00+06:00
SLA scan: organizations=2, checked=6, overdue=6, escalated=6
$ docker compose exec backend uv run python -m app.cli sla-scan --now 2026-12-30T12:00:00+06:00
SLA scan: organizations=2, checked=6, overdue=6, escalated=0
```

Each newly overdue request gets one `sla_escalations` row and one `sla.overdue` notification per
active dispatcher/admin of its org.

## Preventive maintenance (phase 6b)

DISPATCHER and ADMIN only (customers and technicians `403`); another org's plan is `404`.

| Method | Path | Notes |
|---|---|---|
| GET | `/maintenance-plans` | paginated, sorted by title; filters `asset_id`, `is_active`. Each item has `next_occurrence` (null when disabled or the asset is retired), `generated_count`, `last_occurrence_date` |
| POST | `/maintenance-plans` | `{asset_id, category_id, title (5-120), description (20-3000), priority (default NORMAL), first_date, frequency: WEEKLY or MONTHLY}` → `201`. `409 ASSET_RETIRED`, `409 ASSET_NOT_ACTIVE` (OUT_OF_SERVICE), `422 CATEGORY_INACTIVE`, `404 ASSET_NOT_FOUND` / `CATEGORY_NOT_FOUND` |
| GET | `/maintenance-plans/{id}` | one plan |
| PATCH | `/maintenance-plans/{id}` | `{title?, description?, priority?, is_active?}`; `is_active: false` stops future generation, past requests stay; re-enabling a plan of a retired asset → `409 ASSET_RETIRED` |
| GET | `/maintenance-plans/{id}/requests` | generated requests (history), newest occurrence first, paginated |
| POST | `/maintenance-plans/generate` | `{as_of?: date}` (default today in the org timezone; more than 366 days ahead → `422 AS_OF_TOO_FAR`). Creates a SUBMITTED request for every due occurrence `<= as_of` of this org's active plans. Response `{as_of, organizations, plans_checked, created, already_existing, skipped: [{plan_id, reason}], created_request_ids}` |

Generated requests have `maintenance_plan_id` and `occurrence_date`, belong to the owner of the
asset's property (or to no customer), and use the normal lifecycle, history, audit and SLA.
CLI: `python -m app.cli pm-generate [--as-of YYYY-MM-DD]` (all active organizations).

## Reports (phase 6b)

DISPATCHER and ADMIN only. Common query parameters: `date_from`, `date_to` (org-local dates,
inclusive; default the last 14 days up to today; at most 366 days, else `422 PERIOD_TOO_LONG`;
`date_from > date_to` → `422 INVALID_PERIOD`), `category_id`, `property_id`, `technician_id`.
Every response has `period {date_from, date_to, days, timezone, start_at, end_at}`. Money is
integer tyiyn (KGS). Methodology: `docs/PRODUCT_DECISIONS.md` → "Reports (phase 6b)".

| Method | Path | Returns |
|---|---|---|
| GET | `/reports/dashboard` | `by_status` (all statuses, current), `open_count`, `overdue_count`, `completed_in_period`, `upcoming_visits` (next 10 active visits), `utilization` totals |
| GET | `/reports/daily` | `unit: "requests"`, `days: [{date, created, completed}]` (zero-filled, local days), `by_priority`, `by_category` (requests created in the period) |
| GET | `/reports/utilization` | per active technician `{scheduled_minutes, available_minutes, utilization_pct, overloaded}`, paginated (`limit` ≤ 100, `offset`), `totals` over all technicians, `methodology` text |
| GET | `/reports/costs` | `approved_estimates_count`, `approved_estimates_total_tyiyn` (+ `_display`), `materials_used_count`, `materials_used_total_tyiyn` (+ `_display`), `currency: "KGS"` (approvals, not revenue) |

## Audit feed (phase 6b)

| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/audit-events/facets` | ADMIN | values for the feed filters: `{actions: [...], object_types: [...]}`, the distinct values present in this org's feed, sorted (events without an org never appear) |
| GET | `/audit-events` | ADMIN | this org's immutable audit events, newest first, paginated. Filters: `actor_user_id`, `action` (exact), `object_type`, `object_id`, `date_from`, `date_to` (org-local, inclusive). Item: `{id, created_at, actor_user_id, actor_name, action, object_type, object_id, before, after, request_id, ip}` |

## Notifications (phase 5b)

Stored per recipient **and** org, created in the same transaction as the change.

| Event | Recipients | `type` |
|---|---|---|
| technician assigned | the technician; the customer | `assignment.created`; `visit.scheduled` |
| visit rescheduled | the new technician (and the previous one if replaced); the customer | `assignment.rescheduled` (`assignment.unassigned`); `visit.rescheduled` |
| dispatcher unassigns | the technician | `assignment.unassigned` |
| technician declines | dispatchers and admins | `assignment.declined` (payload `reason`) |
| estimate sent | the customer | `estimate.awaiting_approval` |
| estimate approved / rejected | dispatchers, admins, the assigned technician | `estimate.approved` / `estimate.rejected` |
| work completed | the customer, dispatchers, admins | `request.completed` |
| rework requested | dispatchers and admins | `request.reopened` |
| a write-off drops stock to/below the reorder threshold | admins (once per crossing) | `inventory.low_stock` |
| SLA deadline passed (`sla-scan`) | dispatchers and admins (once per request) | `sla.overdue` |

Whoever made the change is not notified about it.

| Method | Path | Notes |
|---|---|---|
| GET | `/notifications` | own notifications in this org, newest first; `unread=true`; paginated; `unread_count` |
| POST | `/notifications/{id}/read` | idempotent: the first call sets `read_at`, repeats return the same `read_at`; someone else's (same or other org) → `404 NOTIFICATION_NOT_FOUND` |
| POST | `/notifications/read-all` | `{"marked_read": n, "unread_count": 0}` |

## Live updates (phase 5b)

`GET /events/stream` — Server-Sent Events for the selected org. Authentication as everywhere
(cookie or Bearer); the org via `X-Org-Id` or `?org_id=` (browsers' `EventSource` cannot send
headers). No/invalid session → `401`, not a member → `404`.

| Event | Who receives it | Client action |
|---|---|---|
| `ready` | the caller, first | (re)fetch the screen's data |
| `request.changed` `{request_id, data: {action, status}}` | staff of the org, the request's customer and assigned technician | refetch that request / list |
| `note.created`, `file.added` | same as the request (internal notes: not the customer) | refetch notes / files |
| `notification.created` `{data: {notification_id, type}}` | only the recipient | refetch notifications |
| `resync` | everyone on the stream | events may have been missed: refetch everything |
| `session_ended` | the caller | the session was revoked/expired; sign in again |

The server sends `retry: 3000` and a comment every 15 s (`SSE_HEARTBEAT_SECONDS`); at each
heartbeat it re-checks the session and membership. Events are hints, not data: clients always
refetch through the normal endpoints, also after a reconnect.

Across API workers: a change runs `pg_notify('fixflow_events', …)` inside its transaction, so
PostgreSQL sends the event only after `COMMIT`. Every worker LISTENs on its own connection and
forwards events to its open streams.

```console
curl -N -H "Authorization: Bearer $T" "$API/events/stream?org_id=$ORG"
retry: 3000

event: ready
data: {"org_id":"…","user_id":"…"}

event: note.created
id: 6f0c…
data: {"id":"6f0c…","type":"note.created","request_id":"…","data":{"note_id":"…","visibility":"PUBLIC"},"at":"2026-11-13T12:20:05+00:00"}
```

## Limits (SEC-04)

Request bodies: 1 MiB for JSON, 10.25 MiB for multipart uploads (`413 PAYLOAD_TOO_LARGE`, also
for chunked bodies without `Content-Length`); one file ≤ 10 MiB; ≤ 3 request photos; ≤ 3
attachments per note; page size ≤ 100.

## Health

`GET /health/live` (process up) and `GET /health/ready` (database answers; `503` otherwise).
