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
| PROD-03 | Full isolation between organizations (all data, files, finances, notifications, analytics) | 2 | PARTIAL | Every org table has organization_id + composite FKs (tests/test_db_constraints.py); X-Org-Id + membership checked per request (tests/test_org_context.py). Phase 5b: files stored per org folder and served only after org + request visibility checks (test_file_of_another_org_is_404); notifications scoped to recipient + org (test_someone_elses_notification_is_404); live events routed by org (test_event_reaches_every_worker_only_after_commit). Analytics: phase 6 |
| PROD-04 | Complete, consistent, usable, responsive UI (design is ours) | 8–12 | TODO | |
| PROD-05 | Local run without paid services, production keys, closed APIs or IoT | 1 | TODO | |

## 2. Users, roles, organization boundaries

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| ROLE-01 | Roles per org: customer, dispatcher, org admin (web); technician (Android) | 2 | PARTIAL | Four roles stored per membership (CHECK constraint); admin endpoints restricted to ADMIN (403 FORBIDDEN_ROLE, tests/test_org_context.py). Customer/dispatcher/technician features: phases 3-5 |
| ROLE-02 | User may belong to several orgs; every request runs in an explicitly selected org | 2 | DONE | One role per membership, several memberships per user; every org endpoint requires X-Org-Id and re-checks the membership (app/api/deps.py get_org_context). Test: test_role_is_checked_per_org (DISPATCHER in A, CUSTOMER in B) |
| ROLE-03 | Visibility: customer — own data; dispatcher/admin — org; technician — assigned jobs only | 2, 3 | PARTIAL | Requests, properties and assets are scoped on the server: customer — own, technician — active/completed assignments, staff — org (services/request_access.py; tests test_customer_sees_only_own_requests, test_technician_sees_only_assigned_requests, test_property_roles_and_visibility). Estimates, messages, feedback: phase 5 |
| ROLE-04 | All role/org/ownership/transition checks enforced on the server | 2 | PARTIAL | Org + role checks on every endpoint; ownership (own request, assigned technician) and transition checks on the server (services/lifecycle.py; tests/test_transitions_api.py). Phase 4-5 endpoints follow the same pattern |
| ROLE-05 | Disabled user cannot log in or act; disabled technician gets no new jobs; history kept | 2, 4 | DONE | Disabled user (global, CLI) or last disabled membership: login refused, sessions revoked, live sessions rejected (tests/test_org_context.py). Technician with inactive profile, membership or account gets no new assignment (409 TECHNICIAN_INACTIVE, also shown in candidates); existing visits and history stay and are flagged in /schedule (test_disabled_technician_gets_no_new_jobs, test_schedule_flags_time_off_and_disabled_technician_as_conflicts) |

## 3. Technology and runtime

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| TECH-01 | Backend: Python 3.13+, FastAPI, SQLAlchemy 2.x, PostgreSQL, Alembic, Pydantic, uv | 1 | DONE | backend/pyproject.toml + uv.lock; Python 3.13, FastAPI, SQLAlchemy 2, psycopg 3, Alembic, pydantic-settings; ty pinned 0.0.102 |
| TECH-02 | Web: stable Next.js 16.x, React, strict TypeScript, Bun, pinned lockfile | 1, 8 | PARTIAL | Next.js 16.4.6, React 19.3, TS 5.9.3 strict, Bun 1.4.4, bun.lock committed; real UI comes in phases 8-10 |
| TECH-03 | Android: stable Flutter/Dart, APK build, one documented state approach, local storage | 1, 11 | PARTIAL | Phase 1b: Flutter 3.50 stable app in mobile/, `flutter build apk --debug` works, Riverpod is the single state approach (docs/PRODUCT_DECISIONS.md). Local job storage (sqflite) comes in phase 12 |
| TECH-04 | One compose.yaml: services db, backend, web; ports 8000/3000 overridable via env | 1 | DONE | compose.yaml: db, backend, web; API_PORT/WEB_PORT/DB_PORT from .env; checked manually with docker compose up --build -d |
| TECH-05 | Lockfiles, env templates, reproducible migrations, deterministic seed, exact install commands | 1, 7 | PARTIAL | uv.lock, bun.lock, .env.example, Alembic migrations; deterministic seed with uuid5 ids (phase 7, tests/test_seed_requests.py::test_second_seed_run_changes_nothing); pubspec.lock pending (phase 11) |
| TECH-06 | Versioned migrations; upgrade without schema recreation; DB restart keeps data | 1 | DONE | Alembic revision 0001_extensions runs on backend start (alembic upgrade head, idempotent); named volume pgdata keeps data across db restart (manual check: alembic_version survives docker compose stop/start db) |
| TECH-07 | Liveness and readiness with DB check; dependency readiness without sleeps | 1 | DONE | /health/live and /health/ready (SELECT 1); compose depends_on service_healthy + healthchecks, no sleeps; tests/test_health.py |
| TECH-08 | Open-source libraries allowed; architecture is a coherent own implementation | 13 | TODO | |

## 4. Data and domain model

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| DATA-01 | Store all listed entities (Organization … AuditEvent) | 2–6 | PARTIAL | All 22 entities exist as tables (migration 0002_core_schema, app/models/); behaviour for properties, requests, assignments, estimates, inventory, plans, notes, files, notifications, feedback arrives in phases 3-6 |
| DATA-02 | Every org record has an owner org id; no cross-org links; stable ids, timestamps, actors, state history | 2 | PARTIAL | UUID ids, timestamptz, organization_id + composite FKs on every org table (test_composite_fk_rejects_cross_org_links); request status history with actor, reason and note written on every transition (phase 3). Actors of assignments/estimates/materials: phases 4-5 |
| DATA-03 | Times stored in UTC, shown in org IANA timezone (Asia/Bishkek); keep timezone context of future visits | 2 | PARTIAL | All instants are timestamptz (UTC); organizations.timezone (default Asia/Bishkek, validated IANA name); assignments.timezone keeps the context of future visits. Display in clients: phases 8-11 |
| DATA-04 | Money as integer tyiyn, KGS; deterministic rounding; no floats | 2, 5 | DONE | All money columns are BIGINT tyiyn with non-negative and sum CHECKs; currency fixed to KGS. Every calculation (labor half-up rounding, line totals, KGS text) goes through domain/money.py (tests/test_money.py); estimate and material totals tested in test_estimates_api.py / test_inventory_api.py. Quantities are integers in base units (PRODUCT_DECISIONS) |
| DATA-05 | Invariants enforced by DB constraints and transactions, not only client checks | 2–6 | PARTIAL | DB constraints in place and tested: composite FKs, UNIQUE (codes, emails, plan occurrence, client_command_id), CHECK (on_hand >= 0, lengths, ranges), EXCLUDE no-overlap for assignments (tests/test_db_constraints.py). Transactions for business flows: phases 3-6 |
| DATA-06 | Deleting/deactivating users, categories, assets, items, orgs keeps audit and references (soft delete) | 2 | PARTIAL | No hard-delete endpoints for referenced data; is_active on users, memberships, orgs, skills, categories, technicians, items, plans; asset status RETIRED; FKs without cascades; audit_events append-only (trigger) |

## 5. Authentication and access

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| AUTH-01 | Login/logout for all four roles; pre-created accounts are enough | 2 | PARTIAL | API: POST /auth/login, POST /auth/logout for every role (tests/test_auth.py, manual curl in VERIFICATION.md). Web login UI phase 8, Android phase 11 |
| AUTH-02 | Modern password hashing; sessions expire; invalid/expired/revoked/missing credentials rejected | 2 | DONE | argon2id (test_password_is_stored_as_argon2id); opaque tokens, only SHA-256 stored; 12 h expiry; missing/invalid/expired/revoked -> 401 with UNAUTHENTICATED / SESSION_EXPIRED / SESSION_REVOKED (tests/test_auth.py) |
| AUTH-03 | Explicit org switch checked on every protected request; previous org cache leaks nothing | 2, 8 | PARTIAL | Server: org selected explicitly via X-Org-Id on every request, membership re-checked each time (tests/test_org_context.py). Web cache isolation on org switch: phase 8 |
| AUTH-04 | Current user + memberships endpoint; clear session-expired/forbidden UX on web and Android without losing unsynced work | 2, 8, 11 | PARTIAL | GET /api/v1/me returns user, active memberships (org, timezone, role) and session expiry. Web (phase 8): any 401 while signed in (API call, /me refetch, SSE `session_ended`) opens a sign-in dialog over the current page, the page stays mounted so typed text is kept (RequestActions.test: error keeps the dialog text), new-request draft in sessionStorage (NewRequestForm.test: keeps the typed text as a draft); anonymous visitor → /login?next= (AuthGate.test); 403 shown as "No access"/readable message. Android: phases 11, 12 |
| AUTH-05 | Audit failed logins, account disabling, role changes, session revocation; never log secrets | 2 | DONE | Audited: auth.login_failed, auth.login_rate_limited, auth.logout, auth.sessions_revoked, membership.deactivated, user.deactivated, membership.role_changed. No passwords or tokens in audit or logs (test_wrong_password_is_401_and_audited_without_password, engine hide_parameters=True) |

## 6. Organization administration

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| ORG-01 | Admin manages org settings, working hours, timezone, categories, technician profiles/skills, staff activity | 2, 10 | PARTIAL | API done: /admin/settings, /working-hours, /holidays, /members, /skills, /categories, /technicians (tests/test_admin.py). Web admin UI: phase 10 |
| ORG-02 | Working hours as weekday intervals (incl. weekends); holidays excluded from SLA | 2, 6 | DONE | Weekly intervals per weekday (several per day, weekends = no rows) and holiday dates stored and editable, overlap validated (tests/test_admin.py). Used by the SLA: editing hours/holidays/timezone recalculates open deadlines (tests/test_sla_api.py::test_working_hours_change_moves_open_deadlines, ::test_deadline_crosses_the_weekend_and_a_holiday_added_later); admin UI: phase 10 |
| ORG-03 | Service category: name, description, required skills, default duration, active flag | 2 | PARTIAL | Category: name, description, required skills (same org only), default duration 30-1440 min, is_active; deactivation keeps history (tests/test_admin.py). 'Unavailable for new requests' is enforced with request creation in phase 3 |
| ORG-04 | Staff management assigns org roles only; no global platform admin | 2 | DONE | Admins assign org roles only (ADMIN/DISPATCHER/TECHNICIAN/CUSTOMER per membership); no platform-wide admin; global account switch only via CLI (python -m app.cli set-user-active). LAST_ADMIN guard with row locks (test_two_admins_demoting_each_other_concurrently_leave_one_admin) |
| ORG-05 | Admin changes go to an immutable audit feed (actor, time, action, object, safe before/after) | 2, 6 | DONE | Every admin change writes AuditEvent (actor, time, action, object, safe before/after, request_id, ip) in the same transaction; UPDATE/DELETE blocked by a trigger (test_audit_events_cannot_be_updated_or_deleted). Feed: GET /audit-events (ADMIN only, own org, filters actor/action/object/dates, pagination; tests/test_audit_feed.py). Web screen: phase 10 (WEB-04) |

## 7. Properties and assets

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| ASSET-01 | Dispatcher/admin create properties: name, address, optional access instructions | 3 | DONE | POST/PATCH /properties (DISPATCHER/ADMIN), optional customer owner validated; audit. tests/test_assets_api.py::test_staff_create_and_edit_properties_with_audit, test_property_roles_and_visibility |
| ASSET-02 | Assets: org-unique code, name, type, optional serial, install date, ACTIVE/OUT_OF_SERVICE/RETIRED, notes | 3 | DONE | UNIQUE(organization_id, code) -> 409 ASSET_CODE_TAKEN; ACTIVE/OUT_OF_SERVICE/RETIRED, RETIRED final. tests/test_assets_api.py::test_create_asset_and_code_uniqueness_per_org, test_status_changes_are_recorded_and_retired_is_final |
| ASSET-03 | Customer links a request only to accessible property/asset; foreign ids rejected | 3 | DONE | Request creation accepts only the customer's own property and an asset on it; other customer/org ids -> 404. tests/test_requests_api.py::test_foreign_property_asset_or_category_is_404, test_asset_must_be_on_the_chosen_property |
| ASSET-04 | Asset history (requests, technicians, dates, results, materials, files); retire keeps history, blocks new PM plans | 3, 6 | PARTIAL | GET /assets/{id}/history: asset events, requests, actor (technician), dates, results (completed/closed/canceled/reopened); RETIRED keeps history. Materials and files: phase 5; blocking new PM plans for RETIRED: phase 6 |
| ASSET-05 | Asset page: open work, last completed service, next planned service | 3, 9 | DONE | API: GET /assets/{id} returns open_requests, last_completed, next_planned (test_asset_page_shows_open_work_last_service_and_next_plan). Web: /assets/{id} with open work, last completed and next planned service, details, status change with reason (retire confirmed), paged history (web/src/features/dispatcher/AssetPage.test.tsx) |

## 8. Service requests

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| REQ-01 | Customer creates request: title, description, category, property, optional asset, priority, preferred window, up to 3 images | 3, 5, 8 | DONE | API: POST /requests (CUSTOMER) with all fields; images via POST /requests/{id}/files kind=REQUEST, only the request's customer, at most 3 (409 TOO_MANY_PHOTOS, also under 4 parallel uploads: test_fourth_request_photo_is_409, test_parallel_uploads_never_exceed_three_photos). Web: /requests/new with property → its equipment, category, priority, preferred window (org time zone), up to 3 photos with preview, stable client_command_id per photo, retry of failed uploads (NewRequestForm.test: at most three photos, double click sends once) |
| REQ-02 | Title 5–120 chars, description 20–3000 chars; validated on web and server | 3, 8 | DONE | Server: 5-120 / 20-3000 after trimming, tested at the boundaries (test_title_and_description_length_limits); DB CHECKs as backup. Web: same zod rules after trimming, errors at the fields, server 422 mapped to the field (NewRequestForm.test) |
| REQ-03 | Dispatcher triage: change category/priority with reason, mark duplicate with link, triage notes | 3 | DONE | PATCH /requests/{id}/triage (category/priority + mandatory reason, audited), POST /duplicate (same org, no self/cycles), POST /triage-notes (internal, idempotent). tests/test_requests_api.py::test_triage_*, test_mark_duplicate, test_triage_note_is_internal_and_idempotent |
| REQ-04 | Request lists: server pagination, search (id/title/address), filters, sorting | 3, 6 | DONE | GET /requests: limit/offset (max 100), search by id/id prefix/title/address, filters status/priority/category/property/asset/technician, sort by created/updated/priority/SLA due date, filter `sla_status` (tests/test_sla_api.py::test_list_filters_by_sla_status, ::test_list_sorts_by_deadline_with_paused_last); indexes in migrations 0003, 0007 |
| REQ-05 | Request details show all related data and allowed actions | 3, 8 | PARTIAL | API: GET /requests/{id} with org, author, property, asset, category, status, priority, window, duplicate link, current assignment, attachments, feedback, allowed_actions, timeline, `sla` (tests/test_sla_api.py, test_feedback_api.py). Web: /requests/[id] shows all of it (photos via the authorized endpoint, estimate, messages, SLA, history). Missing: automated test of the page itself; manual check in VERIFICATION phase 8 |
| REQ-06 | Customer sees own requests only; no cross-org move; data persists across reloads/restarts | 3 | DONE | Customer list/detail scoped to own membership; org only from X-Org-Id, body cannot move a request (test_organization_cannot_be_chosen_in_the_body); composite FKs; data in PostgreSQL (restart check in VERIFICATION phase 1) |

## 9. Request lifecycle

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| LIFE-01 | Server lifecycle with exactly the allowed transitions; all others forbidden | 3 | DONE | Hand-written table domain/lifecycle_rules.py, compared with the spec for 10x10 statuses x 4 roles (tests/test_lifecycle_rules.py); every pair outside the table -> 409 via the API (test_every_transition_outside_the_table_is_409) |
| LIFE-02 | SUBMITTED→TRIAGED by dispatcher/admin; TRIAGED→SCHEDULED needs valid slot + technician; SCHEDULED→ACCEPTED by assigned tech | 3, 4 | DONE | SUBMITTED->TRIAGED staff only; TRIAGED->SCHEDULED only via POST /requests/{id}/assignment, which validates technician + slot and goes through the same transition service (generic endpoint: 409 USE_ASSIGNMENT_ENDPOINT); SCHEDULED->ACCEPTED only the assigned technician. tests/test_scheduling_api.py::test_assign_schedules_the_request_atomically, test_generic_transition_endpoint_still_refuses_scheduled, tests/test_transitions_api.py |
| LIFE-03 | Technician may decline before start (back to TRIAGED, slot freed); dispatcher may unassign/change; history kept | 3, 4 | DONE | Decline (technician) / unassign (staff) = transition to TRIAGED: assignment DECLINED/UNASSIGNED, slot freed, row kept. Change = POST /assignment/reschedule (SCHEDULED/ACCEPTED, one transaction, old row UNASSIGNED). test_decline_then_reassign_keeps_both_rows, test_unassign_frees_the_slot, test_reschedule_*, test_failed_reschedule_changes_nothing |
| LIFE-04 | Only the accepting technician starts; BLOCKED needs reason; unblock needs resolution note | 3 | DONE | Only the technician holding the active assignment starts/blocks/unblocks; BLOCKED needs a reason, unblock a resolution note (test_only_the_assigned_technician_can_act, test_previous_technician_who_still_sees_the_request_gets_403, test_reason_required_for_every_role, test_unblocking_needs_a_resolution_note) |
| LIFE-05 | Complete only from IN_PROGRESS with ≥20-char summary, ≥1 valid photo, materials recorded | 3, 5 | DONE | COMPLETED only from IN_PROGRESS by the assigned technician; final note >= 20 characters (422 COMPLETION_NOTE_REQUIRED); at least one Pillow-validated photo uploaded by the assigned technician during the current visit (EVIDENCE or an attachment of their note), else 422 COMPLETION_PHOTO_REQUIRED; customer photos and photos of an earlier visit do not count (tests/test_completion_photo.py). Materials: every write-off is atomic, so none can be half-recorded |
| LIFE-06 | Customer closes COMPLETED; dispatcher/admin close with reason; rework COMPLETED→REOPENED→TRIAGED | 3 | DONE | Customer closes COMPLETED without reason, staff with reason; COMPLETED->REOPENED (customer, reason) -> TRIAGED (staff). test_every_allowed_transition_succeeds_and_is_recorded, test_staff_need_a_reason_but_the_customer_does_not |
| LIFE-07 | Cancel rules (customer: SUBMITTED; staff: SUBMITTED/TRIAGED/SCHEDULED with reason); CLOSED/CANCELED final | 3 | DONE | Customer cancels SUBMITTED; staff cancel SUBMITTED/TRIAGED/SCHEDULED with reason; CLOSED/CANCELED accept nothing (test_final_statuses_accept_nothing) |
| LIFE-08 | Each transition atomically saves state + audit; source-state check safe under concurrency | 3 | DONE | SELECT ... FOR UPDATE, validation, status + history + audit in one transaction. tests/test_transition_concurrency.py: 8 parallel identical moves -> one 200; deterministic lock-wait test; both fail without the row lock (checked by removing it) |
| LIFE-09 | Unavailable actions hidden/disabled in UI; server re-checks | 8–12 | PARTIAL | Server: allowed_actions per user uses the same check as transition(); every offered action is accepted (test_every_offered_action_is_accepted_by_the_server, test_decide_estimate_is_offered_only_while_a_version_waits). Web (phase 8): the request page shows only offered actions (RequestActions.test). Dispatcher web: phase 9; Android: phases 11-12 |

## 10. Technician skills, availability, scheduling

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| SCHED-01 | Technician skills, active flag, weekly availability, time off; all category skills required | 4 | DONE | Admin API: skills, is_active, PUT /admin/technicians/{id}/availability (local weekly intervals, overlap validated), time off CRUD (UTC [start,end)), all audited. Every category skill required (409 MISSING_SKILLS). Seed: working hours, a part-timer, a vacation. tests/test_scheduling_api.py (test_missing_skill_is_refused, test_admin_replaces_availability_with_audit, test_time_off_*), tests/test_seed.py |
| SCHED-02 | Visit start_at/end_at UTC; end > start, ≥30 min; within availability, not in time off, not in the past | 4 | DONE | Offset required (naive -> 422), stored in UTC; END_BEFORE_START / DURATION_TOO_SHORT / START_IN_PAST -> 422; whole visit inside one availability interval in the org timezone, no time off -> else 409. DB CHECK min_duration as backup. test_end_must_be_after_start_and_visit_at_least_30_minutes, test_start_in_the_past_is_refused, test_visit_must_fit_into_availability, test_time_off_blocks_assignment, tests/test_availability.py |
| SCHED-03 | Active assignments of one tech never overlap on half-open [start,end) | 4 | DONE | EXCLUDE USING gist (technician_id =, tstzrange(start_at, end_at, '[)') &&) WHERE is_active + pre-check with the same half-open rule. 11-12 vs 11:30-12:30 -> 409; 11-12 and 12-13 OK (test_overlapping_visit_of_the_same_technician_is_409, test_touching_visits_11_12_and_12_13_are_both_fine) |
| SCHED-04 | Concurrent conflicting assignments: exactly one wins via DB mechanism; loser gets 409 | 4 | DONE | Request row FOR UPDATE + EXCLUDE constraint; IntegrityError -> 409 ASSIGNMENT_CONFLICT, whole command rolled back. tests/test_assignment_concurrency.py: threads with own sessions -> exactly one 201; deterministic race decided by the constraint; mutation check (constraint dropped -> tests fail) in VERIFICATION.md |
| SCHED-05 | Candidate list with availability, skills, load, rejection reasons; assign/reschedule/unassign atomic with notifications | 4, 5, 9 | DONE | Web: visit panel on the request page — slot (org time zone) + duration, candidates with skills, missing skills, day/week load and the server's rejection reasons, filter by name/skill and "only available"; assign / reschedule (reason required) with Idempotency-Key; remove assignment = offered transition to TRIAGED with confirmation; 409 shows a plain message with the reasons and reloads candidates and the request (AssignmentPanel.test.tsx). API: GET /requests/{id}/candidates (same rules as assign, test_candidate_reasons_match_what_assign_answers); assign/reschedule/unassign atomic with request + history + audit + notifications in one transaction (assignment.created / rescheduled / unassigned / declined, visit.scheduled / rescheduled for the customer; a failed assign creates none: tests/test_notifications_api.py); idempotent with Idempotency-Key. Web UI: phase 9 |
| SCHED-06 | Reassignment after decline keeps history; completed/canceled assignments never silently deleted | 4 | DONE | No delete path for assignments; decline/unassign/reschedule/cancel only change status (ended_reason kept). test_decline_then_reassign_keeps_both_rows, test_completed_and_canceled_visits_are_kept |
| SCHED-07 | Technician calendar/timeline (day and week) with statuses and conflicts | 4, 9 | DONE | Web: /schedule day timeline (working hours, time off, visits by status) and week grid (technicians × days), conflicts and disabled technicians named in text, date/view in the URL, prev/today/next (ScheduleView.test.tsx). API: GET /schedule?date&view=day\|week (org timezone, Monday-Sunday) with availability windows, time off, visit statuses and conflicts (TIME_OFF, OUTSIDE_AVAILABILITY, TECHNICIAN_INACTIVE, OVERLAP); technician sees only self. Tests: test_day_schedule_for_dispatcher, test_week_schedule_covers_monday_to_sunday, test_technician_sees_only_own_schedule. Web timeline: phase 9 |

## 11. Estimates

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| EST-01 | Estimate: labor minutes, rate, material lines (qty, unit price, total); non-negative, qty > 0 | 5 | DONE | POST /requests/{id}/estimates (staff only, 403 for others); Pydantic bounds + DB CHECKs; optional link to a stock item of the same org (404 otherwise). tests/test_estimates_api.py (totals, negative/fractional values → 422, roles, other-org item) |
| EST-02 | Statuses DRAFT/AWAITING_APPROVAL/APPROVED/REJECTED/SUPERSEDED; sent estimate immutable, edits = new version | 5 | DONE | Only a DRAFT is editable (409 ESTIMATE_IMMUTABLE); new version supersedes the previous one on submit; one draft + one current version per request (partial unique indexes); DB trigger blocks content changes, deletes and backward status moves of sent versions (migration 0005; test_database_rejects_changes_of_a_submitted_estimate). Withdraw = SUPERSEDED without successor (PRODUCT_DECISIONS) |
| EST-03 | Customer approves/rejects own estimate (reject needs reason); audited; concurrent decisions — only one wins | 5 | DONE | Conditional UPDATE … WHERE status='AWAITING_APPROVAL'; reject needs a reason (422); other customer / other org → 404, staff → 403; audit estimate.approved/rejected with version. Race: tests/test_estimate_concurrency.py (approve vs reject and double approve, 5 rounds → exactly one 200; mutation check in VERIFICATION). Web UI: phase 8 |
| EST-04 | Sent estimate blocks ACCEPTED→IN_PROGRESS until APPROVED; rejected estimate must be replaced/withdrawn | 5 | DONE | lifecycle `_check_estimate_approved` → 409 ESTIMATE_NOT_APPROVED; allowed_actions hides the start; draft/no estimate do not block; withdraw or a new approved version unblocks (test_waiting_estimate_blocks_start_until_approved, test_rejected_estimate_must_be_replaced_or_withdrawn) |
| EST-05 | Total = labor + material lines in integer minor units; breakdown shown in KGS | 5, 8 | PARTIAL | API: tyiyn totals per line, labor, materials, total + `*_display` KGS text via domain/money.py (test_totals_are_integer_tyiyn_with_kgs_display). Showing the breakdown in the web UI: phase 8 |
| EST-06 | Keep version history and the deciding customer; approval does not carry to other versions | 5 | DONE | GET /requests/{id}/estimates lists all versions; decided_by + decided_at stored and returned; timeline shows sent/approved/rejected/superseded versions (test_approval_does_not_carry_over_to_a_new_version, test_new_version_supersedes_the_old_one_when_submitted) |

## 12. Inventory

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| INV-01 | Admin manages items: unique code, name, unit, on hand, reorder threshold, price | 5 | DONE | /inventory/items: admin creates/edits (dispatcher, technician read; customer 403); code unique per org (409 ITEM_CODE_TAKEN); on hand is never edited directly (only restocks/write-offs). tests/test_inventory_api.py |
| INV-02 | Restock records qty, reason, author, time; stock never negative | 5 | DONE | POST /inventory/items/{id}/restocks (qty > 0, reason required), atomic `on_hand = on_hand + q`, restock row + audit; initial stock is a restock "Initial stock"; CHECK on_hand >= 0 tested by direct SQL |
| INV-03 | Technician writes off positive qty to assigned IN_PROGRESS request; stock + usage in one transaction | 5 | DONE | POST /requests/{id}/materials: only the assigned technician (others 404/403), only IN_PROGRESS (409 REQUEST_NOT_IN_PROGRESS), integer qty > 0; stock UPDATE + usage row + audit in one transaction (test_write_off_*) |
| INV-04 | Concurrent write-off of last units never exceeds stock; failure = conflict, no changes | 5 | DONE | `UPDATE … SET on_hand = on_hand - q WHERE on_hand >= q RETURNING` + CHECK; 409 INSUFFICIENT_STOCK leaves stock and usages unchanged. Race: tests/test_inventory_concurrency.py (stock 2, two technicians × 2, 5 rounds → exactly one 201, on hand 0, one usage); mutation check in VERIFICATION |
| INV-05 | Write-off idempotent by client command id; unit price snapshotted | 5 | DONE | Required `client_command_id` through services/idempotency.py (+ UNIQUE on material_usages); sequential and parallel replays write off once; other payload → 409; price snapshot survives a later price change (test_write_off_reduces_stock_and_snapshots_the_price) |
| INV-06 | Low-stock list (≤ threshold); other orgs' items inaccessible | 5, 9 | PARTIAL | API: GET /inventory/items?low_stock=true (on hand <= threshold, `is_low_stock` flag); other org's items → 404 / not listed (tests). Showing it in the web UI: phase 9-10 |

## 13. SLA and escalation

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| SLA-01 | Org working hours and excluded dates; default Mon–Fri 09:00–18:00 Asia/Bishkek | 6 | DONE | Calendar = org weekly intervals in the org timezone + holidays (`domain/sla.py`, `services/sla.load_calendar`); default Mon–Fri 09–18 Asia/Bishkek in the seed; edits recalculate open requests (tests/test_sla_domain.py, tests/test_sla_api.py::test_working_hours_change_moves_open_deadlines) |
| SLA-02 | Budget from creation: HIGH 8, NORMAL 24, LOW 48 working hours | 6 | DONE | STARTED event at creation; budgets 8/24/48 working hours; weekends and holidays skipped; owner's examples 1–4 (tests/test_sla_domain.py::test_example_1..4, tests/test_sla_api.py::test_new_request_starts_the_clock) |
| SLA-03 | SLA paused while estimate AWAITING_APPROVAL; keep event history | 6 | DONE | PAUSED/RESUMED events while an estimate is AWAITING_APPROVAL (submit/decide/withdraw, one pause across versions); append-only `sla_events` (tests/test_sla_domain.py::test_example_5_estimate_pause, tests/test_sla_api.py::test_waiting_estimate_pauses_and_the_decision_resumes, ::test_new_version_keeps_one_pause_and_withdrawal_resumes, ::test_sla_events_are_append_only) |
| SLA-04 | Show due time, remaining/overdue, ON_TRACK/AT_RISK(≤25%)/OVERDUE; keep historical result | 6 | DONE | `sla` in details: due_at, at_risk_at, remaining (negative when late), status; same rule in SQL and Python (tests/test_sla_domain.py::test_example_7_at_risk_and_overdue_moments_of_example_1, tests/test_sla_api.py::test_stored_status_matches_python_status_at_the_boundaries) |
| SLA-05 | Priority change audited and recalculated (new budget − used); result frozen at completion | 6 | DONE | Triage priority change: audited, PRIORITY_CHANGED event, new budget − used; COMPLETED/CANCELED freeze the result, REOPENED continues (tests/test_sla_domain.py::test_example_6_priority_change_keeps_used_time, tests/test_sla_api.py::test_priority_change_is_audited_and_keeps_used_time, ::test_frozen_result_survives_calendar_changes_and_reopen_clears_it) |
| SLA-06 | One persistent escalation notification on first breach; rerun never duplicates; overdue queue | 6 | DONE | `sla_escalations` UNIQUE(org, request) + ON CONFLICT DO NOTHING; notification to dispatchers/admins; `GET /sla/overdue` (tests/test_sla_scan.py::test_repeated_scan_escalates_once, ::test_concurrent_scans_escalate_once, tests/test_sla_api.py::test_overdue_queue_lists_open_overdue_requests_for_staff_only) |
| SLA-07 | Local reproducible command to scan for breaches and create escalations | 6 | DONE | `python -m app.cli sla-scan [--now ISO]`, repeatable (tests/test_sla_scan.py::test_cli_command; manual run in docs/API.md) |

## 14. Preventive maintenance

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| PM-01 | Dispatcher/admin create PM plan for active asset: category, title, description, priority, first date, WEEKLY/MONTHLY | 6 | DONE | POST/GET/PATCH /maintenance-plans (staff only, own org); ACTIVE asset required (409 ASSET_RETIRED / ASSET_NOT_ACTIVE), active category; title/description CHECKs (migration 0008); audit pm_plan.created/updated (tests/test_maintenance_api.py) |
| PM-02 | Generate requests for all due dates up to as-of inclusive; each links plan + occurrence date | 6 | DONE | services/maintenance.generate_org: every WEEKLY/MONTHLY occurrence <= as_of gets a SUBMITTED request with maintenance_plan_id + occurrence_date, owned by the site owner (PRODUCT_DECISIONS) (tests/test_pm_generate.py: weekly, month-end, owner) |
| PM-03 | Repeated/concurrent runs never duplicate an occurrence (DB unique constraint) | 6 | DONE | UNIQUE(maintenance_plan_id, occurrence_date) + INSERT ... ON CONFLICT DO NOTHING + plan/asset row locks; side effects only for inserted rows. Tests: repeated run, 3 parallel service runs, 2 parallel CLI runs, direct duplicate insert rejected (test_pm_generate.py); API Idempotency-Key replay (test_maintenance_api.py) |
| PM-04 | Disabling plan or retiring asset stops future generation; past requests kept; shared lifecycle | 6 | DONE | Disabled plan / RETIRED asset generate nothing, earlier requests stay; retired asset's plan cannot be re-enabled; generated requests are created through services/requests.record_created (history, audit, SLA STARTED, event) and move through the normal transitions (tests/test_pm_generate.py, test_maintenance_api.py) |
| PM-05 | Local generation command for a given date; web shows next occurrence and history | 6, 10 | PARTIAL | `python -m app.cli pm-generate [--as-of YYYY-MM-DD]` (test_cli_generates_for_every_organization); API returns next_occurrence and the plan history (GET /maintenance-plans/{id}/requests). Web screens: phase 10 |

## 15. Notes, notifications, evidence

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| COMM-01 | Notes by customer, dispatcher, assigned tech; public vs internal; customer never sees internal | 5 | DONE | POST/GET /requests/{id}/notes; customers write PUBLIC only (403 INTERNAL_NOTE_FORBIDDEN) and never receive INTERNAL notes in lists or the timeline; unassigned technician / other customer / other org → 404 (tests/test_notes_api.py) |
| COMM-02 | Note: id, author, time, visibility, optional attachments; immutable | 5 | DONE | id, author (+name), time, visibility, kind; attachments: images uploaded with kind=NOTE and claimed by `attachment_ids` in the same transaction as the note (own uploads of the same request only, 404/409 otherwise); attachments of INTERNAL notes hidden from customers (test_internal_note_attachment_is_hidden_from_the_customer). Notes and file rows immutable (DB triggers; test_notes_cannot_be_edited_or_deleted, test_attached_file_row_is_immutable_in_the_database) |
| COMM-03 | Stored notifications (assignment, decline, estimate decision, completion, rework, overdue); unread/read on web; tech inbox on Android | 5, 6, 8, 11 | PARTIAL | Stored in the same transaction as the change: assignment created/rescheduled/unassigned, decline, estimate sent/approved/rejected, completion, rework, low stock (tests/test_notifications_api.py), SLA overdue once per request (tests/test_sla_scan.py); GET /notifications (unread filter + unread_count), idempotent mark read, read-all. Web (phase 8): bell with unread count (number, not color only), list, mark read / all read, live refresh on `notification.created`. Android inbox: phase 11 |
| COMM-04 | Notifications scoped to recipient + org; others' notifications inaccessible | 5 | DONE | Every query filters organization_id + recipient_user_id; another user's notification in the same org or another org → 404 (test_someone_elses_notification_is_404, test_notifications_are_scoped_to_the_selected_org); live `notification.created` events go only to the recipient (tests/test_events.py) |
| COMM-05 | JPEG/PNG/WebP ≤ 10 MiB, content verified, dimensions limited, safe paths, persistent volume | 5 | DONE | Pillow with only JPEG/PNG/WebP decoders, full decode, content type from the bytes; > 10 MiB → 413; > 10 000 px side or 40 MP → 422 before decoding; server-generated UUID names under <upload_dir>/<org_id>/; named volume `uploads` (tests/test_files_api.py: text renamed to .jpg, GIF, truncated JPEG, 144 MP bomb, path traversal name; manual restart check in VERIFICATION) |
| COMM-06 | Files served only via authenticated authorized endpoints; survive API restart | 5 | DONE | GET /files/{id}/content needs a session + membership and the same visibility as the request (other org, other customer, unassigned technician, internal note → 404; no session → 401), `nosniff` + sandbox CSP (tests/test_files_api.py). Survives `docker compose restart backend` (manual check, VERIFICATION phase 5b) |
| COMM-07 | Request timeline: creation, triage, assignments, estimates, work, materials, completion, feedback, close | 5, 6, 8 | DONE | Timeline in request details: creation, status changes (reason/note, incl. the completion note), triage events, notes, assignments, estimate versions, materials used, uploaded files, the customer's rating (FEEDBACK, test_customer_closes_with_a_rating_in_one_step); internal items hidden from customers. Shown on the web request page (History) |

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
| MOB-09 | Connect to local API from emulator and physical device; README documents API URL; no secrets in APK | 11, 13 | PARTIAL | Phase 1b: API address from `--dart-define=API_BASE_URL`, default http://10.0.2.2:8000, editable on the settings screen; README lists emulator/USB/Wi-Fi addresses; cleartext only in debug manifest; no secrets in the APK. Checked on the emulator (docs/VERIFICATION.md); physical phone not checked yet |
| MOB-10 | Reproducible `flutter build apk --debug`, APK path, installs and connects to a clean local server | 11, 13 | PARTIAL | Phase 1b: `flutter build apk --debug` → mobile/build/app/outputs/flutter-apk/app-debug.apk, installed with adb and reached /health/ready on the emulator (docs/VERIFICATION.md). Re-check against a freshly reset server in phase 13 |

## 17. Web application and UX

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| WEB-01 | Role-based navigation, protected layouts, responsive pages (desktop + narrow) | 8 | PARTIAL | Protected layout (AuthGate: anonymous → /login?next=, wrong role → No access; AuthGate.test), navigation by role (customer: My requests / New request; dispatcher/admin: Overview, Requests, Schedule, Overdue, Properties, Reports; technician: pointer to the app; AppHeader.test), staff pages behind AuthGate roles, header wraps on narrow screens, wide tables scroll inside their card. Missing: admin workspace (10) |
| WEB-02 | Customer area: new request, own requests + details, estimate decision, messages, evidence, close/rework, rating | 8 | PARTIAL | Customer area: new request with photos, own requests (search, filter, pagination), details with SLA and history, estimate approve/reject (amounts are the server's *_display, Idempotency-Key, confirm dialog), messages (client_command_id), photos of the problem and of the work, cancel / close with rating / rework with reason / rate later. Automated: form, actions, session, org switch tests. Missing: the manual browser walk-through of VERIFICATION phase 8 |
| WEB-03 | Dispatcher workspace: overview, search, triage, assignment with candidate check, schedule, estimates, assets, overdue | 9 | PARTIAL | Built: overview with counts linking to filtered lists; staff request list with server search/filters (status, priority, category, property, technician, SLA), sort (SLA deadline by default) and paging, all in the URL (StaffRequestList.test); triage (category/priority + reason, duplicate link, internal notes); assignment with candidate check (AssignmentPanel.test); schedule (ScheduleView.test); estimates: create, edit draft, send, new version, withdraw, som → integer tyiyn, amounts from `*_display` (StaffEstimates.test, money.test); properties/equipment with asset page (AssetPage.test); overdue queue. Lists refresh after mutations (RefreshAfterMutation.test). Missing: the manual browser walk-through of VERIFICATION phase 9 |
| WEB-04 | Admin workspace: settings, staff/roles, categories/skills, hours/holidays, inventory, PM plans, SLA reports, audit | 10 | TODO | |
| WEB-05 | Forms: labels, validation errors, double-submit guard, pending state, error recovery, confirm dangerous actions | 8–10 | PARTIAL | Phase 8 forms: labels, errors at fields (aria-invalid + aria-describedby), double-submit guard and pending text, errors keep typed text, dangerous actions confirmed (NewRequestForm.test, RequestActions.test). Phase 9 dispatcher forms follow the same rules (reasons required before sending, retire/withdraw/unassign confirmed, AssignmentPanel/StaffEstimates tests). Admin forms: phase 10 |
| WEB-06 | Consistent UI components, keyboard access, visible focus, semantic labels, alt text, status not by color only | 8–10 | PARTIAL | Shared shadcn-style components (src/components/ui), visible focus outline everywhere, skip link, semantic labels, alt text on photos, statuses/SLA/priority with text + icon (not color only), rating as a radio group. Phase 9: candidate availability, visit status, conflicts, time off and asset status as text (+ icon); schedule legend. Phase 10 screens still to come |
| WEB-07 | Pages and caches never leak another org's data; cache cleared/isolated on org switch | 8 | DONE | Server: org from X-Org-Id with membership check on every request (ROLE/ORG tests). Web: every org query key starts with ["org", orgId]; switching org removes all of them and opens the start page (session.test: drops every cached query of the previous org); a stored org the user is not a member of is ignored |
| WEB-08 | No full reload after mutations (invalidation / refetch / live updates) | 8–10 | PARTIAL | Customer area: mutations update the cache or invalidate queries, no reloads; SSE per org invalidates request lists/details and notifications, refetch-all on ready/resync. Phase 9: dispatcher commands refresh lists, details, schedule, overdue queue, candidates and asset pages (RefreshAfterMutation.test); `request.changed` does the same live. Phase 10a: assigning from a suggestion refreshes the same views; `request.changed` also refreshes slot suggestions and reports; reconnect → `ready` → refetch of the whole org (useLiveEvents.test). Admin screens (10b) still to come |
| WEB-09 | At least one original working workflow improvement, documented in PRODUCT_DECISIONS.md | 10 | DONE | Smart Slot Finder: GET /requests/{id}/slot-suggestions (pure domain/slot_finder.py on the author's free_slots/overlaps, every pick re-checked with the assignment rules), "Suggest the best time" with 3 explained cards and Assign via the normal endpoint, 409 → recomputed. Tests: test_slot_finder.py, test_slot_suggestions_api.py, SlotSuggestions.test.tsx. PRODUCT_DECISIONS "Smart Slot Finder" |

## 18. Dashboards, reports, search

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| REPORT-01 | Dashboard: requests by status, open and overdue, upcoming visits, completions in period, technician load | 6, 10 | DONE | GET /reports/dashboard computes all of it from the DB (tests/test_reports_api.py::test_dashboard_numbers). Web: /reports tiles (open, overdue, completed in period, technician load), requests by status linking to the list, upcoming visits (ReportsPage.test). Manual browser check: VERIFICATION phase 10a |
| REPORT-02 | Chart of new vs completed per day for 14 days + priority or category distribution chart; labeled units/dates | 6, 10 | DONE | GET /reports/daily: zero-filled org-local days (default 14), unit, by_priority, by_category (test_daily_counts_per_local_day). Web (Recharts): line chart new vs completed per day with unit, dates, legend and a table view; bar chart by priority + category table (ReportsPage.test checks titles, units, totals, empty period) |
| REPORT-03 | Technician utilization = scheduled minutes / available minutes of active techs; timezone-correct | 6 | DONE | domain/utilization.py (pure, DST-safe; tests/test_utilization_domain.py) + GET /reports/utilization; inactive technicians excluded; not capped at 100%, flagged `overloaded`; methodology in PRODUCT_DECISIONS and in the response (test_utilization_exact_minutes_and_methodology) |
| REPORT-04 | Approved estimate totals and used material cost for period (not called revenue) | 6, 10 | DONE | GET /reports/costs: integer tyiyn sums of APPROVED estimates decided in the period and of material write-offs (test_costs_in_tyiyn). Response also has `*_display` text from domain/money.format_kgs; web shows it labelled "not money received" (ReportsPage.test) |
| REPORT-05 | Filters by dates, categories, technicians; metrics computed from DB | 6, 10 | DONE | Every report takes date_from/date_to, category_id, property_id, technician_id; computed by SQL from the DB (test_daily_filters_by_category_property_and_technician, test_utilization_filters_and_pages, test_dashboard_filters). Web: dates, category, property, technician in the URL, sent unchanged to every report (ReportsPage.test) |
| REPORT-06 | Server pagination with documented page limit; seed covers filters, empty states, multiple pages | 3–7 | DONE | limit (max 100) + offset on plans, plan history, utilization rows and the audit feed (docs/API.md); empty period tested. Phase 7 seed: 39 Ala-Too and 17 Issyk-Kul requests (2 pages at the default limit of 20), every status/priority for filters. Web paging: request lists (phases 8–9) and the utilization table on /reports (server limit/offset in the URL, ReportsPage.test) |

## 19. API and integration

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| API-01 | Versioned REST /api/v1, machine-readable errors, OpenAPI, correct 400/401/403/404/409/422 | 1 | PARTIAL | /api/v1, OpenAPI at /docs, error envelope with codes; 400/401/403/404/409/422/429 used and tested for auth, admin, properties, assets, requests and transitions |
| API-02 | Document API for all areas (auth … audit) | 13 | TODO | |
| API-03 | Documented idempotency for assignment, estimate decision, notes, materials, PM; same key + other payload → conflict | 5, 6 | PARTIAL | Shared services/idempotency.py (DB table idempotency_keys + advisory lock): notes, material usage and file uploads (required client_command_id; upload payload includes the file SHA-256), assign, reschedule, estimate approve/reject (optional Idempotency-Key header); same payload → original response, other → 409 IDEMPOTENCY_KEY_REUSED (tests/test_idempotency.py, test_notes_api.py, test_inventory_api.py, test_estimates_api.py, test_upload_is_idempotent_by_client_command_id); documented in docs/API.md. PM generation: optional Idempotency-Key on POST /maintenance-plans/generate plus the DB unique constraint (test_generate_idempotency_key_and_limits) |
| API-04 | Notes and materials require persistent unique client command ids (survive restarts/offline retries) | 5 | DONE | client_command_id is required (422 without it), stored in PostgreSQL (idempotency_keys + UNIQUE on work_notes/material_usages); replay from a new client/session returns the original (test_key_survives_a_new_client_and_session, test_parallel_replays_of_one_command_write_off_once) |
| API-05 | Transitions, inventory, estimate decisions, audit are atomic; no partial effects on failure | 3–6 | PARTIAL | Transitions, assignments, estimate decisions, write-offs, restocks, uploads: change + history/usage + audit + notifications (+ idempotency key) in one transaction; live events are sent by PostgreSQL only after COMMIT; failures leave nothing (test_not_enough_stock_is_a_conflict_without_changes, test_failed_reschedule_changes_nothing, test_failed_command_creates_no_notification, test_failed_upload_leaves_no_row_and_no_file, test_event_reaches_every_worker_only_after_commit). SLA/PM: phase 6 |
| API-06 | Live updates (SSE/WebSocket) per org with auth; clients refetch canonical state on reconnect | 5, 10 | PARTIAL | Server done: GET /api/v1/events/stream (SSE) with session + membership check (401/404), events per org filtered per user (staff / customer / assigned technician / recipient), session re-checked at every heartbeat (session_ended), `ready`/`resync` tell clients to refetch; cross-worker fan-out with PostgreSQL LISTEN/NOTIFY (tests/test_events.py incl. a real uvicorn server). Web client: refetch of every org query on `ready`/`resync` after every reconnect, own reconnect after the browser gives up (useLiveEvents.test). Android: phase 11 |
| API-07 | Limit page size and related-record loading; DB indexes for org/resource, filters, schedule | 2–6 | PARTIAL | limit 1..100 (default 20) + offset on every list; related rows of request lists loaded in batches (no N+1); indexes on organization_id/FKs plus request filters, status history, asset history and active assignment (migration 0003). Schedule indexes: phase 4 |
| API-08 | GET /api/v1/health/live and /health/ready; ready is non-2xx when DB is down | 1 | DONE | ready returns 503 DB_UNAVAILABLE when DB is down: tests/test_health.py + manual docker compose stop db |
| API-09 | docs/API.md with real examples: login, create request, assign, conflict, offline replay | 13 | DONE | docs/API.md "Worked examples": login, create request, assignment (+ Idempotency-Key replay and reuse), 409 ASSIGNMENT_CONFLICT, offline note replay and 409 IDEMPOTENCY_KEY_REUSED - captured with curl from the compose stack on 2026-11-13; the same flow is repeated by scripts/smoke.sh |

## 20. Security, privacy, reliability

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| SEC-01 | Demonstrate server denial of cross-org access to all resource types | 2–7 | PARTIAL | Cross-org denial tested (404) for org settings, members, holidays, skills, categories, technicians, requests, assets, assignments, estimates, inventory items, material write-offs, notes, files (metadata + content), notifications, the event stream, maintenance plans, reports and the audit feed (test_maintenance_api.py, test_reports_api.py, test_audit_feed.py); at DB level via composite FKs |
| SEC-02 | Parameterized queries/ORM; validate ids, pages, filters, dates, numeric bounds | 2–6 | PARTIAL | SQL only through SQLAlchemy with bound parameters (search uses a bound LIKE pattern); ids are UUID-typed; pages, lengths, durations and timezones validated by Pydantic |
| SEC-03 | Login rate limit; no credentials in clients; CORS allowlist; CSRF protection for cookies | 2 | DONE | Login rate limit in PostgreSQL (per email + per IP, advisory lock against parallel guesses; tests/test_rate_limit.py); CORS allowlist from env; httpOnly SameSite=Lax cookie; CSRF: unsafe org requests need custom X-Org-Id header, login/logout check Origin (tests). Clients must not store credentials: rechecked in phases 8/11 |
| SEC-04 | Limit body size, file count/size/type, page size; failed upload leaves no visible partial record | 5 | DONE | ASGI middleware: JSON bodies ≤ 1 MiB, multipart ≤ 10.25 MiB, also for chunked bodies (413 PAYLOAD_TOO_LARGE; tests/test_openapi_and_limits.py); file ≤ 10 MiB (413), JPEG/PNG/WebP only, ≤ 3 request photos, ≤ 3 attachments per note; page size ≤ 100; the row is inserted only after the file is fully written (temp name + fsync + rename) and a failed transaction deletes the file (test_failed_upload_leaves_no_row_and_no_file) |
| SEC-05 | Persistent PostgreSQL and file volumes survive container restarts | 1, 5 | DONE | Named volumes `pgdata` and `uploads` in compose.yaml. Manual checks: data survives `docker compose stop/start db` (phase 1); an uploaded photo is still served after `docker compose restart backend` and after `docker compose up --build` (VERIFICATION phase 5b) |
| SEC-06 | DB failure: readiness fails, mutations error (no false success); recovery without wiping data/drafts | 1 | TODO | |
| SEC-07 | Multiple API workers and concurrent requests safe; no single-process memory reliance | 4, 5 | DONE | All decisions in PostgreSQL: transitions (row locks, test_transition_concurrency.py); assignments (technician row FOR NO KEY UPDATE + EXCLUDE; 10 parallel calls over 2 uvicorn workers in scripts/race-demo.sh); inventory (conditional UPDATE); estimate decisions (conditional UPDATE); idempotency (table + advisory lock); PM (UNIQUE + ON CONFLICT); SLA escalation (UNIQUE); live events (LISTEN/NOTIFY). PostgreSQL deadlock/serialization aborts -> 409 CONCURRENT_UPDATE, never 500 (tests/test_error_handlers.py) |
| SEC-08 | Structured logs with request id; secrets stripped; safe user-facing errors | 1 | DONE | JSON logs with request_id (phase 1); SQL parameters hidden from errors (hide_parameters); unhandled errors return INTERNAL_ERROR without details; login test asserts the password never reaches logs |
| SEC-09 | KNOWN_LIMITATIONS.md: ≥3 security/reliability risks, mitigation status, how to verify | 13 | TODO | |

## 21. Seed data and reproducible environment

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| SEED-01 | Deterministic seed: ≥2 orgs, 5 customers, 3 dispatchers/admins, 6 techs, 10 properties, 15 assets, 8 categories, 20 items | 7 | DONE | backend/app/seed_data.py (owner) + app/seeding/: 2 orgs, 6 customers, 5 dispatchers/admins, 6 techs, 10 properties, 15 assets, 8 categories, 20 items (tests/test_seed_requests.py::test_reference_volumes_meet_seed_01_and_03) |
| SEED-02 | ≥50 requests covering all statuses/priorities, assignments, conflict candidate, overdue, estimates, files, feedback, asset history | 7 | DONE | 55 scenario requests + generated PM requests: all 10 statuses, 3 priorities, visits, conflict candidate, AT_RISK/OVERDUE, estimate versions, write-offs, notes, real PNG files, feedback, asset history. Every history step is checked against lifecycle_rules; checked at 5 different "now" moments (test_seed_is_complete_and_consistent_at); demo requests work through the API (test_demo_requests_are_usable_through_the_api); docs/DEMO.md |
| SEED-03 | ≥3 PM plans (one due), one low-stock item, one user in both orgs with different roles | 7 | DONE | 3 maintenance plans, the weekly one is due (pm-generate creates >= 1, checked at every moment); EL-CB16, PL-SEAL, EV-LAMP below the threshold; multi@demo.fixflow.local is DISPATCHER and CUSTOMER (tests/test_seed.py, tests/test_seed_requests.py) |
| SEED-04 | Re-running seed does not duplicate; deterministic ids and demo-only passwords | 7 | DONE | uuid5 ids for every seeded row; second run inserts nothing and changes no stock (test_second_seed_run_changes_nothing; CLI run twice in docs/VERIFICATION.md); DEMO-ONLY password documented in seed_data.py and docs/DEMO.md |
| SEED-05 | Commands for clean DB, migrations, seed, readiness, reset; destructive reset clearly marked, local only | 7 | DONE | docs/DEMO.md command table: clean DB (down -v), up --wait, migrations, seed, readiness, reset. `app.cli reset-demo` needs --yes and refuses non-local hosts (tests/test_cli_reset.py); verified in the container |
| SEED-06 | Dev mechanism to test offline Android and concurrent requests without external services | 7, 12 | PARTIAL | scripts/race-demo.sh: parallel assignments, stock write-offs and offline note replays against the running stack, standard-library Python, no external services (5 runs green, docs/VERIFICATION.md). Android-side offline testing: phase 12 |

## 22. End-to-end acceptance scenarios

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| E2E-01 | Request → triage → assign → accept/start on Android → note + photo → complete → customer closes; audit/reports update | 13 | TODO | |
| E2E-02 | Two concurrent overlapping assignments: exactly one succeeds; adjacent intervals allowed | 4, 7 | TODO | |
| E2E-03 | Estimate blocks start; reject → new version → approve → start; versions, authors, totals kept | 5, 7 | TODO | |
| E2E-04 | Offline note + photo, app restart, back online: queue kept, server gets exactly one note/file | 12 | TODO | |
| E2E-05 | Reassigned while offline: stale note stays local with visible conflict and user decision | 12 | TODO | |
| E2E-06 | Concurrent write-offs exceeding stock: never negative, max allowed succeeds, retries not double-counted | 5, 7 | TODO | |
| E2E-07 | HIGH request late Friday: SLA rolls over weekend; holiday and estimate pause applied; one overdue notification | 6, 7 | PARTIAL | Backend covered: tests/test_sla_domain.py::test_holiday_and_pause_together, tests/test_sla_api.py::test_deadline_crosses_the_weekend_and_a_holiday_added_later, tests/test_sla_scan.py::test_repeated_scan_escalates_once. Full UI scenario: after phases 9-10 |
| E2E-08 | Due PM plan creates request with unique plan/date key; repeated/concurrent runs no duplicates; disable stops | 6, 7 | TODO | |
| E2E-09 | Org B user reading known org A ids (requests, assets, file, inventory, notification, report, stream): all denied, no leak | 7 | TODO | |
| E2E-10 | Restart DB/API/web/Android after creating data and offline drafts: everything persists | 13 | TODO | |
| E2E-11 | Dispatcher filters by priority, dates, technician, overdue; pagination/counts match DB; reports update after completion | 9 | PARTIAL | Web staff list filters by priority, technician and SLA state (overdue) with server paging and counts (`total`) — StaffRequestList.test. Missing: date filter and reports (phase 10), end-to-end run |
| E2E-12 | Desktop and narrow mobile screen: main scenarios usable, readable states, keyboard, clear errors | 10 | TODO | |

## 23. Automated verification

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| QA-01 | Backend tests: transitions, isolation, estimate versions/races, schedule overlap/concurrency, idempotency, inventory races, SLA holidays, PM dedup, file protection | 2–7 | DONE | Map of topics to tests in docs/VERIFICATION.md (phase 7): transitions (test_transitions_api, test_lifecycle_rules), isolation (test_org_context + per-resource 404 tests), estimate versions/races (test_estimates_api, test_estimate_concurrency), schedule overlap/concurrency (test_scheduling_api, test_assignment_concurrency), idempotency + mismatched payload (test_idempotency, test_notes_api, test_inventory_api), inventory races (test_inventory_concurrency), SLA with holidays (test_sla_domain, test_sla_api), PM dedup (test_pm_generate), file protection (test_files_api). 876 tests pass |
| QA-02 | Web tests: required fields, request search/filter, protected route/action, refresh after mutation | 8–10 | TODO | |
| QA-03 | Flutter tests: assignment display, offline queue persists across restart, idempotent replay, sync conflict | 11, 12 | TODO | |
| QA-04 | Locally runnable tests for main scenarios with real assertions | 2–12 | PARTIAL | Backend: 876 pytest tests with real assertions against PostgreSQL, plus scripts/smoke.sh and scripts/race-demo.sh. Web (phases 8–10) and mobile (11–12) tests pending |
| QA-05 | Verification commands per component; scripts/verify-all.sh runs all three and fails on error | 1, 13 | PARTIAL | scripts/verify-all.sh runs backend, web and mobile checks (incl. `flutter build apk --debug`) and stops at the first error. Final full run is recorded in phase 13 |
| QA-06 | web/package.json scripts lint, typecheck, test:ci, build work; no empty stub tests | 8 | TODO | |
| QA-07 | Checks need no closed keys/paid services; backend tests use TEST_DATABASE_URL, never touch production DB | 1 | DONE | No keys, network or paid services in any check. Tests read TEST_DATABASE_URL and refuse to start unless the database name ends in _test (tests/conftest.py); reset-demo refuses non-local hosts |
| QA-08 | scripts/smoke.sh: real HTTP lifecycle + at least one expected denial/conflict; non-zero exit on surprise | 7 | DONE | scripts/smoke.sh -> smoke.py: readiness, 401, login, create -> TRIAGED -> assign -> ACCEPTED -> IN_PROGRESS -> note/photo -> COMPLETED -> CLOSED; expected 403 role, 409 illegal transition, 409 ASSIGNMENT_CONFLICT, idempotent replay + 409 reuse, 404 other org; exit 1 on any surprise (checked with a wrong API_BASE_URL) |
| QA-09 | docs/VERIFICATION.md: commands actually run, results, remaining failures | 13 | TODO | |

## 24. Documentation

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| DOC-01 | ARCHITECTURE.md: components, DB/files, web/Android data flows, org isolation, concurrency protection | 13 | TODO | |
| DOC-02 | API.md: endpoint overview and HTTP examples; OpenAPI available locally | 13 | PARTIAL | docs/API.md: auth, /me, admin sections with real examples. Other resources follow their phases |
| DOC-03 | PRODUCT_DECISIONS.md: original feature (problem, behavior, verification) + ≥3 trade-offs | 10, 13 | PARTIAL | docs/PRODUCT_DECISIONS.md: auth/org decisions, the original feature (Smart Slot Finder: problem, behaviour, verification) and many trade-offs recorded. Final review of the trade-offs: phase 13 |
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
| DEL-04 | Required folder structure (README, compose.yaml, backend, web, mobile, scripts, docs, .env.example) | 1–13 | PARTIAL | README, compose.yaml, backend/, web/, mobile/, scripts/verify-all.sh, scripts/smoke.sh, .env.example exist; ARCHITECTURE.md and AI_USAGE.md pending (phase 13) |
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
