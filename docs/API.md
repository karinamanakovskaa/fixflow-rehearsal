# FixFlow API

REST under `/api/v1`. Interactive OpenAPI: <http://localhost:8000/docs>.

## Conventions

- **Authentication.** Web: `httpOnly` cookie `fixflow_session` set by `POST /auth/login`.
  Mobile and scripts: `Authorization: Bearer <token>`.
- **Organization.** Every org-scoped endpoint requires `X-Org-Id: <organization uuid>`. The
  server checks an active membership in that org on every request.
- **Errors.** Always
  `{"error": {"code": "...", "message": "...", "details": {...}, "request_id": "..."}}`.
  Every response carries `X-Request-ID`.

  | Status | Meaning | Example codes |
  |---|---|---|
  | 400 | malformed request | `ORG_HEADER_REQUIRED`, `ORG_HEADER_INVALID` |
  | 401 | no, invalid, expired or revoked session; bad login | `UNAUTHENTICATED`, `SESSION_EXPIRED`, `SESSION_REVOKED`, `INVALID_CREDENTIALS`, `ACCOUNT_DISABLED` |
  | 403 | same org, role not allowed; foreign browser origin | `FORBIDDEN_ROLE`, `ORIGIN_NOT_ALLOWED` |
  | 404 | not found **or belongs to another org** | `ORG_NOT_FOUND`, `NOT_FOUND`, `SKILL_NOT_FOUND` |
  | 409 | conflict with existing data | `LAST_ADMIN`, `HOLIDAY_EXISTS`, `MEMBERSHIP_EXISTS`, `CONSTRAINT_VIOLATION` |
  | 422 | validation failed | `VALIDATION_ERROR`, `PASSWORD_REQUIRED` |
  | 429 | too many failed logins | `RATE_LIMITED` |

- **Pagination.** `?limit=` (1–100, default 20) and `?offset=` (≥ 0). Response:
  `{"items": [...], "total": 42, "limit": 20, "offset": 0}`.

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
| GET | `/requests` | any member (scoped) | `q`, `status` (repeatable), `priority`, `category_id`, `property_id`, `asset_id`, `technician_id`, `sort` = `±created_at`, `±updated_at`, `±priority` |
| GET | `/requests/{id}` | any member (scoped) | details + `allowed_actions` for the caller + `timeline` |
| POST | `/requests/{id}/transitions` | by the transition table | `{to_status, reason?, note?, expected_status?}`; see the error codes below |
| PATCH | `/requests/{id}/triage` | DISPATCHER/ADMIN | `{category_id?, priority?, reason}` |
| POST | `/requests/{id}/duplicate` | DISPATCHER/ADMIN | `{duplicate_of_id, reason?}`; self → `422`, cycle → `409 DUPLICATE_CYCLE` |
| POST | `/requests/{id}/triage-notes` | DISPATCHER/ADMIN | `{body, client_command_id}`; internal note; same id + same body → same note, other body → `409 IDEMPOTENCY_KEY_REUSED` |

Transition errors: `409 ILLEGAL_TRANSITION` (not in the table), `409 USE_ASSIGNMENT_ENDPOINT`
(`→ SCHEDULED`, use `POST /requests/{id}/assignment`), `409 STATUS_CHANGED` (stale `expected_status`), `403
TRANSITION_FORBIDDEN_FOR_ROLE`, `403 NOT_ASSIGNED_TECHNICIAN`, `404 REQUEST_NOT_FOUND`, `422
REASON_REQUIRED`, `422 NOTE_REQUIRED`.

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
| POST | `/requests/{id}/assignment` | DISPATCHER/ADMIN | `{technician_id, start_at, end_at}` → `201` request details; TRIAGED → SCHEDULED + assignment in one transaction |
| POST | `/requests/{id}/assignment/reschedule` | DISPATCHER/ADMIN | `{technician_id, start_at, end_at, reason?}`; SCHEDULED/ACCEPTED only; old assignment → UNASSIGNED, history `→ TRIAGED → SCHEDULED`, new assignment |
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

## Health

`GET /health/live` (process up) and `GET /health/ready` (database answers; `503` otherwise).
