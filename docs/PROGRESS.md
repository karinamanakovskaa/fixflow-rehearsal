# FixFlow — requirements progress

Source of truth: the organizers' spec (FixFlow requirements v2.0). Every requirement ID is listed here.
Phases follow `CLAUDE.md`:

0 orientation · 1 skeleton · 2 data model, auth, orgs · 3 assets, requests, lifecycle ·
4 technicians & assignments · 5 estimates, inventory, notes, files, notifications, SSE ·
6 SLA, PM, reports, audit · 7 seed, backend tests, smoke · 8 web: shell + customer ·
9 web: dispatcher · 10 web: admin, dashboard, live, original feature · 11 mobile online ·
12 mobile offline + sync conflicts · 13 docs, README, final verification.

Status values:

- `DONE` — enforced on the server (where applicable) **and** covered by an automated test or a
  documented manual check in `docs/VERIFICATION.md`.
- `PARTIAL` — some of it works; the note says what is missing.
- `TODO` — not started.

## 1. Product overview

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| PROD-01 | Field-service platform for multiple independent organizations | 1–13 | TODO | |
| PROD-02 | Python API + PostgreSQL, Next.js web, Flutter Android on shared persistent data; no static stubs | 1–13 | TODO | |
| PROD-03 | Full isolation between organizations (all data, files, finances, notifications, analytics) | 2 | TODO | |
| PROD-04 | Complete, consistent, usable, responsive UI (design is ours) | 8–12 | TODO | |
| PROD-05 | Local run without paid services, production keys, closed APIs or IoT | 1 | TODO | |

## 2. Users, roles, organization boundaries

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| ROLE-01 | Roles per org: customer, dispatcher, org admin (web); technician (Android) | 2 | TODO | |
| ROLE-02 | User may belong to several orgs; every request runs in an explicitly selected org | 2 | TODO | |
| ROLE-03 | Visibility: customer — own data; dispatcher/admin — org; technician — assigned jobs only | 2, 3 | TODO | |
| ROLE-04 | All role/org/ownership/transition checks enforced on the server | 2 | TODO | |
| ROLE-05 | Disabled user cannot log in or act; disabled technician gets no new jobs; history kept | 2, 4 | TODO | |

## 3. Technology and runtime

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| TECH-01 | Backend: Python 3.13+, FastAPI, SQLAlchemy 2.x, PostgreSQL, Alembic, Pydantic, uv | 1 | DONE | backend/pyproject.toml + uv.lock; Python 3.13, FastAPI, SQLAlchemy 2, psycopg 3, Alembic, pydantic-settings; ty pinned 0.0.102 |
| TECH-02 | Web: stable Next.js 16.x, React, strict TypeScript, Bun, pinned lockfile | 1, 8 | PARTIAL | Next.js 16.4.6, React 19.3, TS 5.9.3 strict, Bun 1.4.4, bun.lock committed; real UI comes in phases 8-10 |
| TECH-03 | Android: stable Flutter/Dart, APK build, one documented state approach, local storage | 1, 11 | TODO | Flutter not installed yet; mobile skeleton is a separate step |
| TECH-04 | One compose.yaml: services db, backend, web; ports 8000/3000 overridable via env | 1 | DONE | compose.yaml: db, backend, web; API_PORT/WEB_PORT/DB_PORT from .env; checked manually with docker compose up --build -d |
| TECH-05 | Lockfiles, env templates, reproducible migrations, deterministic seed, exact install commands | 1, 7 | PARTIAL | uv.lock, bun.lock, .env.example, Alembic migrations done; pubspec.lock (phase 11) and deterministic seed (phase 7) pending |
| TECH-06 | Versioned migrations; upgrade without schema recreation; DB restart keeps data | 1 | DONE | Alembic revision 0001_extensions runs on backend start (alembic upgrade head, idempotent); named volume pgdata keeps data across db restart (manual check: alembic_version survives docker compose stop/start db) |
| TECH-07 | Liveness and readiness with DB check; dependency readiness without sleeps | 1 | DONE | /health/live and /health/ready (SELECT 1); compose depends_on service_healthy + healthchecks, no sleeps; tests/test_health.py |
| TECH-08 | Open-source libraries allowed; architecture is a coherent own implementation | 13 | TODO | |

## 4. Data and domain model

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| DATA-01 | Store all listed entities (Organization … AuditEvent) | 2–6 | TODO | |
| DATA-02 | Every org record has an owner org id; no cross-org links; stable ids, timestamps, actors, state history | 2 | TODO | |
| DATA-03 | Times stored in UTC, shown in org IANA timezone (Asia/Bishkek); keep timezone context of future visits | 2 | TODO | |
| DATA-04 | Money as integer tyiyn, KGS; deterministic rounding; no floats | 2, 5 | TODO | |
| DATA-05 | Invariants enforced by DB constraints and transactions, not only client checks | 2–6 | TODO | |
| DATA-06 | Deleting/deactivating users, categories, assets, items, orgs keeps audit and references (soft delete) | 2 | TODO | |

## 5. Authentication and access

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| AUTH-01 | Login/logout for all four roles; pre-created accounts are enough | 2 | TODO | |
| AUTH-02 | Modern password hashing; sessions expire; invalid/expired/revoked/missing credentials rejected | 2 | TODO | |
| AUTH-03 | Explicit org switch checked on every protected request; previous org cache leaks nothing | 2, 8 | TODO | |
| AUTH-04 | Current user + memberships endpoint; clear session-expired/forbidden UX on web and Android without losing unsynced work | 2, 8, 11 | TODO | |
| AUTH-05 | Audit failed logins, account disabling, role changes, session revocation; never log secrets | 2 | TODO | |

## 6. Organization administration

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| ORG-01 | Admin manages org settings, working hours, timezone, categories, technician profiles/skills, staff activity | 2, 10 | TODO | |
| ORG-02 | Working hours as weekday intervals (incl. weekends); holidays excluded from SLA | 2, 6 | TODO | |
| ORG-03 | Service category: name, description, required skills, default duration, active flag | 2 | TODO | |
| ORG-04 | Staff management assigns org roles only; no global platform admin | 2 | TODO | |
| ORG-05 | Admin changes go to an immutable audit feed (actor, time, action, object, safe before/after) | 2 | TODO | |

## 7. Properties and assets

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| ASSET-01 | Dispatcher/admin create properties: name, address, optional access instructions | 3 | TODO | |
| ASSET-02 | Assets: org-unique code, name, type, optional serial, install date, ACTIVE/OUT_OF_SERVICE/RETIRED, notes | 3 | TODO | |
| ASSET-03 | Customer links a request only to accessible property/asset; foreign ids rejected | 3 | TODO | |
| ASSET-04 | Asset history (requests, technicians, dates, results, materials, files); retire keeps history, blocks new PM plans | 3, 6 | TODO | |
| ASSET-05 | Asset page: open work, last completed service, next planned service | 3, 9 | TODO | |

## 8. Service requests

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| REQ-01 | Customer creates request: title, description, category, property, optional asset, priority, preferred window, up to 3 images | 3, 5 | TODO | |
| REQ-02 | Title 5–120 chars, description 20–3000 chars; validated on web and server | 3, 8 | TODO | |
| REQ-03 | Dispatcher triage: change category/priority with reason, mark duplicate with link, triage notes | 3 | TODO | |
| REQ-04 | Request lists: server pagination, search (id/title/address), filters, sorting | 3 | TODO | |
| REQ-05 | Request details show all related data and allowed actions | 3, 8 | TODO | |
| REQ-06 | Customer sees own requests only; no cross-org move; data persists across reloads/restarts | 3 | TODO | |

## 9. Request lifecycle

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| LIFE-01 | Server lifecycle with exactly the allowed transitions; all others forbidden | 3 | TODO | |
| LIFE-02 | SUBMITTED→TRIAGED by dispatcher/admin; TRIAGED→SCHEDULED needs valid slot + technician; SCHEDULED→ACCEPTED by assigned tech | 3, 4 | TODO | |
| LIFE-03 | Technician may decline before start (back to TRIAGED, slot freed); dispatcher may unassign/change; history kept | 4 | TODO | |
| LIFE-04 | Only the accepting technician starts; BLOCKED needs reason; unblock needs resolution note | 3 | TODO | |
| LIFE-05 | Complete only from IN_PROGRESS with ≥20-char summary, ≥1 valid photo, materials recorded | 3, 5 | TODO | |
| LIFE-06 | Customer closes COMPLETED; dispatcher/admin close with reason; rework COMPLETED→REOPENED→TRIAGED | 3 | TODO | |
| LIFE-07 | Cancel rules (customer: SUBMITTED; staff: SUBMITTED/TRIAGED/SCHEDULED with reason); CLOSED/CANCELED final | 3 | TODO | |
| LIFE-08 | Each transition atomically saves state + audit; source-state check safe under concurrency | 3 | TODO | |
| LIFE-09 | Unavailable actions hidden/disabled in UI; server re-checks | 8–12 | TODO | |

## 10. Technician skills, availability, scheduling

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| SCHED-01 | Technician skills, active flag, weekly availability, time off; all category skills required | 4 | TODO | |
| SCHED-02 | Visit start_at/end_at UTC; end > start, ≥30 min; within availability, not in time off, not in the past | 4 | TODO | |
| SCHED-03 | Active assignments of one tech never overlap on half-open [start,end) | 4 | TODO | |
| SCHED-04 | Concurrent conflicting assignments: exactly one wins via DB mechanism; loser gets 409 | 4 | TODO | |
| SCHED-05 | Candidate list with availability, skills, load, rejection reasons; assign/reschedule/unassign atomic with notifications | 4, 9 | TODO | |
| SCHED-06 | Reassignment after decline keeps history; completed/canceled assignments never silently deleted | 4 | TODO | |
| SCHED-07 | Technician calendar/timeline (day and week) with statuses and conflicts | 9 | TODO | |

## 11. Estimates

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| EST-01 | Estimate: labor minutes, rate, material lines (qty, unit price, total); non-negative, qty > 0 | 5 | TODO | |
| EST-02 | Statuses DRAFT/AWAITING_APPROVAL/APPROVED/REJECTED/SUPERSEDED; sent estimate immutable, edits = new version | 5 | TODO | |
| EST-03 | Customer approves/rejects own estimate (reject needs reason); audited; concurrent decisions — only one wins | 5 | TODO | |
| EST-04 | Sent estimate blocks ACCEPTED→IN_PROGRESS until APPROVED; rejected estimate must be replaced/withdrawn | 5 | TODO | |
| EST-05 | Total = labor + material lines in integer minor units; breakdown shown in KGS | 5 | TODO | |
| EST-06 | Keep version history and the deciding customer; approval does not carry to other versions | 5 | TODO | |

## 12. Inventory

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| INV-01 | Admin manages items: unique code, name, unit, on hand, reorder threshold, price | 5 | TODO | |
| INV-02 | Restock records qty, reason, author, time; stock never negative | 5 | TODO | |
| INV-03 | Technician writes off positive qty to assigned IN_PROGRESS request; stock + usage in one transaction | 5 | TODO | |
| INV-04 | Concurrent write-off of last units never exceeds stock; failure = conflict, no changes | 5 | TODO | |
| INV-05 | Write-off idempotent by client command id; unit price snapshotted | 5 | TODO | |
| INV-06 | Low-stock list (≤ threshold); other orgs' items inaccessible | 5 | TODO | |

## 13. SLA and escalation

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| SLA-01 | Org working hours and excluded dates; default Mon–Fri 09:00–18:00 Asia/Bishkek | 6 | TODO | |
| SLA-02 | Budget from creation: HIGH 8, NORMAL 24, LOW 48 working hours | 6 | TODO | |
| SLA-03 | SLA paused while estimate AWAITING_APPROVAL; keep event history | 6 | TODO | |
| SLA-04 | Show due time, remaining/overdue, ON_TRACK/AT_RISK(≤25%)/OVERDUE; keep historical result | 6 | TODO | |
| SLA-05 | Priority change audited and recalculated (new budget − used); result frozen at completion | 6 | TODO | |
| SLA-06 | One persistent escalation notification on first breach; rerun never duplicates; overdue queue | 6 | TODO | |
| SLA-07 | Local reproducible command to scan for breaches and create escalations | 6 | TODO | |

## 14. Preventive maintenance

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| PM-01 | Dispatcher/admin create PM plan for active asset: category, title, description, priority, first date, WEEKLY/MONTHLY | 6 | TODO | |
| PM-02 | Generate requests for all due dates up to as-of inclusive; each links plan + occurrence date | 6 | TODO | |
| PM-03 | Repeated/concurrent runs never duplicate an occurrence (DB unique constraint) | 6 | TODO | |
| PM-04 | Disabling plan or retiring asset stops future generation; past requests kept; shared lifecycle | 6 | TODO | |
| PM-05 | Local generation command for a given date; web shows next occurrence and history | 6, 10 | TODO | |

## 15. Notes, notifications, evidence

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| COMM-01 | Notes by customer, dispatcher, assigned tech; public vs internal; customer never sees internal | 5 | TODO | |
| COMM-02 | Note: id, author, time, visibility, optional attachments; immutable | 5 | TODO | |
| COMM-03 | Stored notifications (assignment, decline, estimate decision, completion, rework, overdue); unread/read on web; tech inbox on Android | 5, 8, 11 | TODO | |
| COMM-04 | Notifications scoped to recipient + org; others' notifications inaccessible | 5 | TODO | |
| COMM-05 | JPEG/PNG/WebP ≤ 10 MiB, content verified, dimensions limited, safe paths, persistent volume | 5 | TODO | |
| COMM-06 | Files served only via authenticated authorized endpoints; survive API restart | 5 | TODO | |
| COMM-07 | Request timeline: creation, triage, assignments, estimates, work, materials, completion, feedback, close | 5, 8 | TODO | |

## 16. Android technician app

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| MOB-01 | Login, org choice, job list, details, availability, status, notes, photos, materials, notifications, profile, logout | 11 | TODO | |
| MOB-02 | Job details: address, property, asset, category, priority, visit, estimate, history, SLA, actions | 11 | TODO | |
| MOB-03 | Explicit loading/empty/error/forbidden/session-expired/offline/sync-conflict states; no false success | 11, 12 | TODO | |
| MOB-04 | Last synced jobs stored locally and readable offline; offline queue survives app restart | 12 | TODO | |
| MOB-05 | Offline notes and photos for loaded assigned jobs; Pending sync, queued time, retry/delete | 12 | TODO | |
| MOB-06 | Replay with stable client ids after reconnect; exactly one note/attachment per action | 12 | TODO | |
| MOB-07 | Reassigned/closed/lost access while offline: keep draft, show conflict + reason, explicit user decision | 12 | TODO | |
| MOB-08 | Accept, transitions, start (estimate-aware), inventory write-off online only; disabled offline with explanation | 12 | TODO | |
| MOB-09 | Connect to local API from emulator and physical device; README documents API URL; no secrets in APK | 11, 13 | TODO | |
| MOB-10 | Reproducible `flutter build apk --debug`, APK path, installs and connects to a clean local server | 11, 13 | TODO | |

## 17. Web application and UX

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| WEB-01 | Role-based navigation, protected layouts, responsive pages (desktop + narrow) | 8 | TODO | |
| WEB-02 | Customer area: new request, own requests + details, estimate decision, messages, evidence, close/rework, rating | 8 | TODO | |
| WEB-03 | Dispatcher workspace: overview, search, triage, assignment with candidate check, schedule, estimates, assets, overdue | 9 | TODO | |
| WEB-04 | Admin workspace: settings, staff/roles, categories/skills, hours/holidays, inventory, PM plans, SLA reports, audit | 10 | TODO | |
| WEB-05 | Forms: labels, validation errors, double-submit guard, pending state, error recovery, confirm dangerous actions | 8–10 | TODO | |
| WEB-06 | Consistent UI components, keyboard access, visible focus, semantic labels, alt text, status not by color only | 8–10 | TODO | |
| WEB-07 | Pages and caches never leak another org's data; cache cleared/isolated on org switch | 8 | TODO | |
| WEB-08 | No full reload after mutations (invalidation / refetch / live updates) | 8–10 | TODO | |
| WEB-09 | At least one original working workflow improvement, documented in PRODUCT_DECISIONS.md | 10 | TODO | |

## 18. Dashboards, reports, search

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| REPORT-01 | Dashboard: requests by status, open and overdue, upcoming visits, completions in period, technician load | 6, 10 | TODO | |
| REPORT-02 | Chart of new vs completed per day for 14 days + priority or category distribution chart; labeled units/dates | 6, 10 | TODO | |
| REPORT-03 | Technician utilization = scheduled minutes / available minutes of active techs; timezone-correct | 6 | TODO | |
| REPORT-04 | Approved estimate totals and used material cost for period (not called revenue) | 6 | TODO | |
| REPORT-05 | Filters by dates, categories, technicians; metrics computed from DB | 6, 10 | TODO | |
| REPORT-06 | Server pagination with documented page limit; seed covers filters, empty states, multiple pages | 3–7 | TODO | |

## 19. API and integration

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| API-01 | Versioned REST /api/v1, machine-readable errors, OpenAPI, correct 400/401/403/404/409/422 | 1 | TODO | |
| API-02 | Document API for all areas (auth … audit) | 13 | TODO | |
| API-03 | Documented idempotency for assignment, estimate decision, notes, materials, PM; same key + other payload → conflict | 5 | TODO | |
| API-04 | Notes and materials require persistent unique client command ids (survive restarts/offline retries) | 5 | TODO | |
| API-05 | Transitions, inventory, estimate decisions, audit are atomic; no partial effects on failure | 3–6 | TODO | |
| API-06 | Live updates (SSE/WebSocket) per org with auth; clients refetch canonical state on reconnect | 5, 10 | TODO | |
| API-07 | Limit page size and related-record loading; DB indexes for org/resource, filters, schedule | 2–6 | TODO | |
| API-08 | GET /api/v1/health/live and /health/ready; ready is non-2xx when DB is down | 1 | DONE | ready returns 503 DB_UNAVAILABLE when DB is down: tests/test_health.py + manual docker compose stop db |
| API-09 | docs/API.md with real examples: login, create request, assign, conflict, offline replay | 13 | TODO | |

## 20. Security, privacy, reliability

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| SEC-01 | Demonstrate server denial of cross-org access to all resource types | 2–7 | TODO | |
| SEC-02 | Parameterized queries/ORM; validate ids, pages, filters, dates, numeric bounds | 2–6 | TODO | |
| SEC-03 | Login rate limit; no credentials in clients; CORS allowlist; CSRF protection for cookies | 2 | TODO | |
| SEC-04 | Limit body size, file count/size/type, page size; failed upload leaves no visible partial record | 5 | TODO | |
| SEC-05 | Persistent PostgreSQL and file volumes survive container restarts | 1, 5 | TODO | |
| SEC-06 | DB failure: readiness fails, mutations error (no false success); recovery without wiping data/drafts | 1 | TODO | |
| SEC-07 | Multiple API workers and concurrent requests safe; no single-process memory reliance | 4, 5 | TODO | |
| SEC-08 | Structured logs with request id; secrets stripped; safe user-facing errors | 1 | TODO | |
| SEC-09 | KNOWN_LIMITATIONS.md: ≥3 security/reliability risks, mitigation status, how to verify | 13 | TODO | |

## 21. Seed data and reproducible environment

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| SEED-01 | Deterministic seed: ≥2 orgs, 5 customers, 3 dispatchers/admins, 6 techs, 10 properties, 15 assets, 8 categories, 20 items | 7 | TODO | |
| SEED-02 | ≥50 requests covering all statuses/priorities, assignments, conflict candidate, overdue, estimates, files, feedback, asset history | 7 | TODO | |
| SEED-03 | ≥3 PM plans (one due), one low-stock item, one user in both orgs with different roles | 7 | TODO | |
| SEED-04 | Re-running seed does not duplicate; deterministic ids and demo-only passwords | 7 | TODO | |
| SEED-05 | Commands for clean DB, migrations, seed, readiness, reset; destructive reset clearly marked, local only | 7 | TODO | |
| SEED-06 | Dev mechanism to test offline Android and concurrent requests without external services | 7, 12 | TODO | |

## 22. End-to-end acceptance scenarios

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| E2E-01 | Request → triage → assign → accept/start on Android → note + photo → complete → customer closes; audit/reports update | 13 | TODO | |
| E2E-02 | Two concurrent overlapping assignments: exactly one succeeds; adjacent intervals allowed | 4, 7 | TODO | |
| E2E-03 | Estimate blocks start; reject → new version → approve → start; versions, authors, totals kept | 5, 7 | TODO | |
| E2E-04 | Offline note + photo, app restart, back online: queue kept, server gets exactly one note/file | 12 | TODO | |
| E2E-05 | Reassigned while offline: stale note stays local with visible conflict and user decision | 12 | TODO | |
| E2E-06 | Concurrent write-offs exceeding stock: never negative, max allowed succeeds, retries not double-counted | 5, 7 | TODO | |
| E2E-07 | HIGH request late Friday: SLA rolls over weekend; holiday and estimate pause applied; one overdue notification | 6, 7 | TODO | |
| E2E-08 | Due PM plan creates request with unique plan/date key; repeated/concurrent runs no duplicates; disable stops | 6, 7 | TODO | |
| E2E-09 | Org B user reading known org A ids (requests, assets, file, inventory, notification, report, stream): all denied, no leak | 7 | TODO | |
| E2E-10 | Restart DB/API/web/Android after creating data and offline drafts: everything persists | 13 | TODO | |
| E2E-11 | Dispatcher filters by priority, dates, technician, overdue; pagination/counts match DB; reports update after completion | 9 | TODO | |
| E2E-12 | Desktop and narrow mobile screen: main scenarios usable, readable states, keyboard, clear errors | 10 | TODO | |

## 23. Automated verification

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| QA-01 | Backend tests: transitions, isolation, estimate versions/races, schedule overlap/concurrency, idempotency, inventory races, SLA holidays, PM dedup, file protection | 2–7 | TODO | |
| QA-02 | Web tests: required fields, request search/filter, protected route/action, refresh after mutation | 8–10 | TODO | |
| QA-03 | Flutter tests: assignment display, offline queue persists across restart, idempotent replay, sync conflict | 11, 12 | TODO | |
| QA-04 | Locally runnable tests for main scenarios with real assertions | 2–12 | TODO | |
| QA-05 | Verification commands per component; scripts/verify-all.sh runs all three and fails on error | 1, 13 | PARTIAL | scripts/verify-all.sh runs backend and web checks and fails on first error; mobile block added in phase 11 |
| QA-06 | web/package.json scripts lint, typecheck, test:ci, build work; no empty stub tests | 8 | TODO | |
| QA-07 | Checks need no closed keys/paid services; backend tests use TEST_DATABASE_URL, never touch production DB | 1 | TODO | |
| QA-08 | scripts/smoke.sh: real HTTP lifecycle + at least one expected denial/conflict; non-zero exit on surprise | 7 | TODO | |
| QA-09 | docs/VERIFICATION.md: commands actually run, results, remaining failures | 13 | TODO | |

## 24. Documentation

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| DOC-01 | ARCHITECTURE.md: components, DB/files, web/Android data flows, org isolation, concurrency protection | 13 | TODO | |
| DOC-02 | API.md: endpoint overview and HTTP examples; OpenAPI available locally | 13 | TODO | |
| DOC-03 | PRODUCT_DECISIONS.md: original feature (problem, behavior, verification) + ≥3 trade-offs | 10, 13 | TODO | |
| DOC-04 | KNOWN_LIMITATIONS.md: unfinished requirements, reproducible bugs, risk mitigation | 13 | TODO | |
| DOC-05 | VERIFICATION.md: clean start, seed, tests, Android build, end-to-end demo results | 13 | TODO | |
| DOC-06 | AI_USAGE.md: AI assistants used and how their output was verified (written by the author) | 13 | TODO | |
| DOC-07 | Code, API fields and technical docs in consistent English; full English UI | 1–13 | TODO | |

## 25. Deadlines and delivery

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| SUBMIT-01 | Development window Thu 2026-11-12 18:00 – Sun 2026-11-15 18:00 Asia/Bishkek | 13 | TODO | |
| SUBMIT-02 | Before Sun 16:00: local project, git history, README, video ready; then branch, copy folder, commit, push, PR; no nested .git | 13 | TODO | |
| DEL-01 | All code in the shared repo; organizers' root README, requirements, CI untouched | 13 | TODO | |
| DEL-02 | Exactly one root folder named name-surname (karina-manakovskaia); everything inside it | 13 | TODO | |
| DEL-03 | Branch submission/karina-manakovskaia; PR into main; do not merge | 13 | TODO | |
| DEL-04 | Required folder structure (README, compose.yaml, backend, web, mobile, scripts, docs, .env.example) | 1–13 | PARTIAL | README, compose.yaml, backend/, web/, scripts/verify-all.sh, .env.example exist; mobile/, smoke.sh and docs/* files pending |
| DEL-05 | All setup/run instructions in personal README; YouTube link at the top | 13 | TODO | |
| DEL-06 | Last commit pushed and non-draft PR opened before Sun 18:00; PR not merged | 13 | TODO | |
| DEL-07 | PR title "FixFlow: Karina Manakovskaia"; description links README, video, run/verify steps, honest done/not-done list | 13 | TODO | |
| DEL-08 | Meaningful commits; Android sources included; no builds, caches, local DBs, secrets, real personal data | 1–13 | TODO | |

## 26. README and demo video

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| README-01 | Personal README: description, feature status, video link, versions, env, run, migrations/seed, ports, demo accounts, Android setup, APK path, tests, smoke, links | 13 | TODO | |
| README-02 | Reviewer on a clean machine can run DB/API/web, seed, log in as every role, install Android | 13 | TODO | |
| README-03 | ~5 min public/unlisted YouTube video, link at top of README before 18:00 | 13 | TODO | |
| README-04 | Video shows real work: web request, dispatcher assignment, Android tech actions, backend update, conflict/offline, original feature | 13 | TODO | |
| README-05 | Video briefly shows tests/CI and explains one engineering decision | 13 | TODO | |
| README-06 | No real passwords, tokens, customer data or secrets in video; demo-only seed passwords allowed | 13 | TODO | |
