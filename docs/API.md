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
| GET | `/technicians` | technician profiles with skills |
| PATCH | `/technicians/{id}` | `{notes?, is_active?}` |
| PUT | `/technicians/{id}/skills` | `{skill_ids: [...]}` (skills of the same org only) |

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

## Health

`GET /health/live` (process up) and `GET /health/ready` (database answers; `503` otherwise).
