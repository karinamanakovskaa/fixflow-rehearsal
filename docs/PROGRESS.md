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
| PROD-03 | Full isolation between organizations (all data, files, finances, notifications, analytics) | 2 | PARTIAL | Phase 2: every org table has organization_id + composite FKs (cross-org links rejected by PostgreSQL, tests/test_db_constraints.py); X-Org-Id + membership checked per request (tests/test_org_context.py). Files, finances, notifications, analytics: later phases |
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
| TECH-05 | Lockfiles, env templates, reproducible migrations, deterministic seed, exact install commands | 1, 7 | PARTIAL | uv.lock, bun.lock, .env.example, Alembic migrations done; pubspec.lock (phase 11) and deterministic seed (phase 7) pending |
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
| AUTH-04 | Current user + memberships endpoint; clear session-expired/forbidden UX on web and Android without losing unsynced work | 2, 8, 11 | PARTIAL | GET /api/v1/me returns user, active memberships (org, timezone, role) and session expiry. Client UX for expiry/forbidden: phases 8, 11, 12 |
| AUTH-05 | Audit failed logins, account disabling, role changes, session revocation; never log secrets | 2 | DONE | Audited: auth.login_failed, auth.login_rate_limited, auth.logout, auth.sessions_revoked, membership.deactivated, user.deactivated, membership.role_changed. No passwords or tokens in audit or logs (test_wrong_password_is_401_and_audited_without_password, engine hide_parameters=True) |

## 6. Organization administration

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| ORG-01 | Admin manages org settings, working hours, timezone, categories, technician profiles/skills, staff activity | 2, 10 | PARTIAL | API done: /admin/settings, /working-hours, /holidays, /members, /skills, /categories, /technicians (tests/test_admin.py). Web admin UI: phase 10 |
| ORG-02 | Working hours as weekday intervals (incl. weekends); holidays excluded from SLA | 2, 6 | PARTIAL | Weekly intervals per weekday (several per day, weekends = no rows) and holiday dates stored and editable, overlap validated (tests/test_admin.py). Used by SLA in phase 6 |
| ORG-03 | Service category: name, description, required skills, default duration, active flag | 2 | PARTIAL | Category: name, description, required skills (same org only), default duration 30-1440 min, is_active; deactivation keeps history (tests/test_admin.py). 'Unavailable for new requests' is enforced with request creation in phase 3 |
| ORG-04 | Staff management assigns org roles only; no global platform admin | 2 | DONE | Admins assign org roles only (ADMIN/DISPATCHER/TECHNICIAN/CUSTOMER per membership); no platform-wide admin; global account switch only via CLI (python -m app.cli set-user-active). LAST_ADMIN guard with row locks (test_two_admins_demoting_each_other_concurrently_leave_one_admin) |
| ORG-05 | Admin changes go to an immutable audit feed (actor, time, action, object, safe before/after) | 2 | PARTIAL | Every admin change writes AuditEvent (actor, time, action, object, safe before/after, request_id, ip) in the same transaction; UPDATE/DELETE blocked by a trigger (test_audit_events_cannot_be_updated_or_deleted). Audit feed endpoint/UI: phases 6, 10 |

## 7. Properties and assets

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| ASSET-01 | Dispatcher/admin create properties: name, address, optional access instructions | 3 | DONE | POST/PATCH /properties (DISPATCHER/ADMIN), optional customer owner validated; audit. tests/test_assets_api.py::test_staff_create_and_edit_properties_with_audit, test_property_roles_and_visibility |
| ASSET-02 | Assets: org-unique code, name, type, optional serial, install date, ACTIVE/OUT_OF_SERVICE/RETIRED, notes | 3 | DONE | UNIQUE(organization_id, code) -> 409 ASSET_CODE_TAKEN; ACTIVE/OUT_OF_SERVICE/RETIRED, RETIRED final. tests/test_assets_api.py::test_create_asset_and_code_uniqueness_per_org, test_status_changes_are_recorded_and_retired_is_final |
| ASSET-03 | Customer links a request only to accessible property/asset; foreign ids rejected | 3 | DONE | Request creation accepts only the customer's own property and an asset on it; other customer/org ids -> 404. tests/test_requests_api.py::test_foreign_property_asset_or_category_is_404, test_asset_must_be_on_the_chosen_property |
| ASSET-04 | Asset history (requests, technicians, dates, results, materials, files); retire keeps history, blocks new PM plans | 3, 6 | PARTIAL | GET /assets/{id}/history: asset events, requests, actor (technician), dates, results (completed/closed/canceled/reopened); RETIRED keeps history. Materials and files: phase 5; blocking new PM plans for RETIRED: phase 6 |
| ASSET-05 | Asset page: open work, last completed service, next planned service | 3, 9 | PARTIAL | API done: GET /assets/{id} returns open_requests, last_completed, next_planned (test_asset_page_shows_open_work_last_service_and_next_plan). Web page: phase 9 |

## 8. Service requests

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| REQ-01 | Customer creates request: title, description, category, property, optional asset, priority, preferred window, up to 3 images | 3, 5 | PARTIAL | POST /requests (CUSTOMER): title, description, category, own property, optional asset, priority, preferred window; history + audit. Up to 3 images: phase 5 |
| REQ-02 | Title 5–120 chars, description 20–3000 chars; validated on web and server | 3, 8 | PARTIAL | Server: 5-120 / 20-3000 after trimming, tested at the boundaries (test_title_and_description_length_limits); DB CHECKs as backup. Web validation: phase 8 |
| REQ-03 | Dispatcher triage: change category/priority with reason, mark duplicate with link, triage notes | 3 | DONE | PATCH /requests/{id}/triage (category/priority + mandatory reason, audited), POST /duplicate (same org, no self/cycles), POST /triage-notes (internal, idempotent). tests/test_requests_api.py::test_triage_*, test_mark_duplicate, test_triage_note_is_internal_and_idempotent |
| REQ-04 | Request lists: server pagination, search (id/title/address), filters, sorting | 3 | PARTIAL | GET /requests: limit/offset (max 100), search by id/id prefix/title/address, filters status/priority/category/property/asset/technician, sort by created/updated/priority; indexes in migration 0003. SLA filter and sort by due date: phase 6 |
| REQ-05 | Request details show all related data and allowed actions | 3, 8 | PARTIAL | GET /requests/{id}: org, author, property, asset, category, status, priority, window, duplicate link, current assignment, allowed_actions, timeline. Estimate/materials/attachments: phase 5; SLA: phase 6; web: phase 8 |
| REQ-06 | Customer sees own requests only; no cross-org move; data persists across reloads/restarts | 3 | DONE | Customer list/detail scoped to own membership; org only from X-Org-Id, body cannot move a request (test_organization_cannot_be_chosen_in_the_body); composite FKs; data in PostgreSQL (restart check in VERIFICATION phase 1) |

## 9. Request lifecycle

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| LIFE-01 | Server lifecycle with exactly the allowed transitions; all others forbidden | 3 | DONE | Hand-written table domain/lifecycle_rules.py, compared with the spec for 10x10 statuses x 4 roles (tests/test_lifecycle_rules.py); every pair outside the table -> 409 via the API (test_every_transition_outside_the_table_is_409) |
| LIFE-02 | SUBMITTED→TRIAGED by dispatcher/admin; TRIAGED→SCHEDULED needs valid slot + technician; SCHEDULED→ACCEPTED by assigned tech | 3, 4 | DONE | SUBMITTED->TRIAGED staff only; TRIAGED->SCHEDULED only via POST /requests/{id}/assignment, which validates technician + slot and goes through the same transition service (generic endpoint: 409 USE_ASSIGNMENT_ENDPOINT); SCHEDULED->ACCEPTED only the assigned technician. tests/test_scheduling_api.py::test_assign_schedules_the_request_atomically, test_generic_transition_endpoint_still_refuses_scheduled, tests/test_transitions_api.py |
| LIFE-03 | Technician may decline before start (back to TRIAGED, slot freed); dispatcher may unassign/change; history kept | 3, 4 | DONE | Decline (technician) / unassign (staff) = transition to TRIAGED: assignment DECLINED/UNASSIGNED, slot freed, row kept. Change = POST /assignment/reschedule (SCHEDULED/ACCEPTED, one transaction, old row UNASSIGNED). test_decline_then_reassign_keeps_both_rows, test_unassign_frees_the_slot, test_reschedule_*, test_failed_reschedule_changes_nothing |
| LIFE-04 | Only the accepting technician starts; BLOCKED needs reason; unblock needs resolution note | 3 | DONE | Only the technician holding the active assignment starts/blocks/unblocks; BLOCKED needs a reason, unblock a resolution note (test_only_the_assigned_technician_can_act, test_previous_technician_who_still_sees_the_request_gets_403, test_reason_required_for_every_role, test_unblocking_needs_a_resolution_note) |
| LIFE-05 | Complete only from IN_PROGRESS with ≥20-char summary, ≥1 valid photo, materials recorded | 3, 5 | PARTIAL | COMPLETED only from IN_PROGRESS by the assigned technician (tested). Final note: the transition `note`, >= 20 characters after trimming, else 422 COMPLETION_NOTE_REQUIRED (test_completion_needs_a_final_note_of_20_characters); stored in status history. Materials: every write-off is atomic, so none can be half-recorded. At least one valid photo: phase 5b |
| LIFE-06 | Customer closes COMPLETED; dispatcher/admin close with reason; rework COMPLETED→REOPENED→TRIAGED | 3 | DONE | Customer closes COMPLETED without reason, staff with reason; COMPLETED->REOPENED (customer, reason) -> TRIAGED (staff). test_every_allowed_transition_succeeds_and_is_recorded, test_staff_need_a_reason_but_the_customer_does_not |
| LIFE-07 | Cancel rules (customer: SUBMITTED; staff: SUBMITTED/TRIAGED/SCHEDULED with reason); CLOSED/CANCELED final | 3 | DONE | Customer cancels SUBMITTED; staff cancel SUBMITTED/TRIAGED/SCHEDULED with reason; CLOSED/CANCELED accept nothing (test_final_statuses_accept_nothing) |
| LIFE-08 | Each transition atomically saves state + audit; source-state check safe under concurrency | 3 | DONE | SELECT ... FOR UPDATE, validation, status + history + audit in one transaction. tests/test_transition_concurrency.py: 8 parallel identical moves -> one 200; deterministic lock-wait test; both fail without the row lock (checked by removing it) |
| LIFE-09 | Unavailable actions hidden/disabled in UI; server re-checks | 8–12 | PARTIAL | Server: allowed_actions per user uses the same check as transition(); every offered action is accepted (test_every_offered_action_is_accepted_by_the_server). UI: phases 8-12 |

## 10. Technician skills, availability, scheduling

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| SCHED-01 | Technician skills, active flag, weekly availability, time off; all category skills required | 4 | DONE | Admin API: skills, is_active, PUT /admin/technicians/{id}/availability (local weekly intervals, overlap validated), time off CRUD (UTC [start,end)), all audited. Every category skill required (409 MISSING_SKILLS). Seed: working hours, a part-timer, a vacation. tests/test_scheduling_api.py (test_missing_skill_is_refused, test_admin_replaces_availability_with_audit, test_time_off_*), tests/test_seed.py |
| SCHED-02 | Visit start_at/end_at UTC; end > start, ≥30 min; within availability, not in time off, not in the past | 4 | DONE | Offset required (naive -> 422), stored in UTC; END_BEFORE_START / DURATION_TOO_SHORT / START_IN_PAST -> 422; whole visit inside one availability interval in the org timezone, no time off -> else 409. DB CHECK min_duration as backup. test_end_must_be_after_start_and_visit_at_least_30_minutes, test_start_in_the_past_is_refused, test_visit_must_fit_into_availability, test_time_off_blocks_assignment, tests/test_availability.py |
| SCHED-03 | Active assignments of one tech never overlap on half-open [start,end) | 4 | DONE | EXCLUDE USING gist (technician_id =, tstzrange(start_at, end_at, '[)') &&) WHERE is_active + pre-check with the same half-open rule. 11-12 vs 11:30-12:30 -> 409; 11-12 and 12-13 OK (test_overlapping_visit_of_the_same_technician_is_409, test_touching_visits_11_12_and_12_13_are_both_fine) |
| SCHED-04 | Concurrent conflicting assignments: exactly one wins via DB mechanism; loser gets 409 | 4 | DONE | Request row FOR UPDATE + EXCLUDE constraint; IntegrityError -> 409 ASSIGNMENT_CONFLICT, whole command rolled back. tests/test_assignment_concurrency.py: threads with own sessions -> exactly one 201; deterministic race decided by the constraint; mutation check (constraint dropped -> tests fail) in VERIFICATION.md |
| SCHED-05 | Candidate list with availability, skills, load, rejection reasons; assign/reschedule/unassign atomic with notifications | 4, 5, 9 | PARTIAL | API done: GET /requests/{id}/candidates (skills, missing skills, availability/time off/overlap reasons, day/week load, eligible first) uses the same rules as assign (test_candidate_reasons_match_what_assign_answers); assign/reschedule/unassign atomic with request + history + audit; reschedule requires a reason (422 without, test_reschedule_needs_a_reason); assign/reschedule idempotent with Idempotency-Key. Notifications: hook services/notifications.py called in the same transaction, filled in phase 5b. Web UI: phase 9 |
| SCHED-06 | Reassignment after decline keeps history; completed/canceled assignments never silently deleted | 4 | DONE | No delete path for assignments; decline/unassign/reschedule/cancel only change status (ended_reason kept). test_decline_then_reassign_keeps_both_rows, test_completed_and_canceled_visits_are_kept |
| SCHED-07 | Technician calendar/timeline (day and week) with statuses and conflicts | 4, 9 | PARTIAL | API done: GET /schedule?date&view=day\|week (org timezone, Monday-Sunday) with availability windows, time off, visit statuses and conflicts (TIME_OFF, OUTSIDE_AVAILABILITY, TECHNICIAN_INACTIVE, OVERLAP); technician sees only self. Tests: test_day_schedule_for_dispatcher, test_week_schedule_covers_monday_to_sunday, test_technician_sees_only_own_schedule. Web timeline: phase 9 |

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
| COMM-01 | Notes by customer, dispatcher, assigned tech; public vs internal; customer never sees internal | 5 | DONE | POST/GET /requests/{id}/notes; customers write PUBLIC only (403 INTERNAL_NOTE_FORBIDDEN) and never receive INTERNAL notes in lists or the timeline; unassigned technician / other customer / other org → 404 (tests/test_notes_api.py) |
| COMM-02 | Note: id, author, time, visibility, optional attachments; immutable | 5 | PARTIAL | id, author (+name), time, visibility, kind; no edit/delete endpoints and a DB trigger rejects UPDATE/DELETE on work_notes (test_notes_cannot_be_edited_or_deleted). Idempotent by required client_command_id. Attachments: phase 5b |
| COMM-03 | Stored notifications (assignment, decline, estimate decision, completion, rework, overdue); unread/read on web; tech inbox on Android | 5, 8, 11 | TODO | |
| COMM-04 | Notifications scoped to recipient + org; others' notifications inaccessible | 5 | TODO | |
| COMM-05 | JPEG/PNG/WebP ≤ 10 MiB, content verified, dimensions limited, safe paths, persistent volume | 5 | TODO | |
| COMM-06 | Files served only via authenticated authorized endpoints; survive API restart | 5 | TODO | |
| COMM-07 | Request timeline: creation, triage, assignments, estimates, work, materials, completion, feedback, close | 5, 8 | PARTIAL | Timeline in request details: creation, status changes (reason/note, incl. the completion note), triage events, notes, assignments, estimate versions (sent/approved/rejected/superseded; drafts staff only), materials used; internal items hidden from customers. Evidence files: phase 5b; feedback: phase 6; web: phase 8 |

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
| API-01 | Versioned REST /api/v1, machine-readable errors, OpenAPI, correct 400/401/403/404/409/422 | 1 | PARTIAL | /api/v1, OpenAPI at /docs, error envelope with codes; 400/401/403/404/409/422/429 used and tested for auth, admin, properties, assets, requests and transitions |
| API-02 | Document API for all areas (auth … audit) | 13 | TODO | |
| API-03 | Documented idempotency for assignment, estimate decision, notes, materials, PM; same key + other payload → conflict | 5, 6 | PARTIAL | Shared services/idempotency.py (DB table idempotency_keys + advisory lock): notes, material usage (required client_command_id), assign, reschedule, estimate approve/reject (optional Idempotency-Key header); same payload → original response, other → 409 IDEMPOTENCY_KEY_REUSED (tests/test_idempotency.py, test_notes_api.py, test_inventory_api.py, test_estimates_api.py); documented in docs/API.md. PM generation: phase 6 |
| API-04 | Notes and materials require persistent unique client command ids (survive restarts/offline retries) | 5 | DONE | client_command_id is required (422 without it), stored in PostgreSQL (idempotency_keys + UNIQUE on work_notes/material_usages); replay from a new client/session returns the original (test_key_survives_a_new_client_and_session, test_parallel_replays_of_one_command_write_off_once) |
| API-05 | Transitions, inventory, estimate decisions, audit are atomic; no partial effects on failure | 3–6 | PARTIAL | Transitions, assignments, estimate decisions, write-offs and restocks: change + history/usage + audit (+ idempotency key) in one transaction; failures leave nothing (test_not_enough_stock_is_a_conflict_without_changes, test_failed_reschedule_changes_nothing, test_failed_command_is_not_remembered). Notifications (5b), SLA/PM (6) still to come |
| API-06 | Live updates (SSE/WebSocket) per org with auth; clients refetch canonical state on reconnect | 5, 10 | TODO | |
| API-07 | Limit page size and related-record loading; DB indexes for org/resource, filters, schedule | 2–6 | PARTIAL | limit 1..100 (default 20) + offset on every list; related rows of request lists loaded in batches (no N+1); indexes on organization_id/FKs plus request filters, status history, asset history and active assignment (migration 0003). Schedule indexes: phase 4 |
| API-08 | GET /api/v1/health/live and /health/ready; ready is non-2xx when DB is down | 1 | DONE | ready returns 503 DB_UNAVAILABLE when DB is down: tests/test_health.py + manual docker compose stop db |
| API-09 | docs/API.md with real examples: login, create request, assign, conflict, offline replay | 13 | TODO | |

## 20. Security, privacy, reliability

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| SEC-01 | Demonstrate server denial of cross-org access to all resource types | 2–7 | PARTIAL | Cross-org denial tested for org settings, members, holidays, skills, categories, technicians, estimates, inventory items, material write-offs and notes (404) and at DB level via composite FKs. Requests, assets, assignments: tested in phases 3-4. Files, notifications, reports, audit: later phases |
| SEC-02 | Parameterized queries/ORM; validate ids, pages, filters, dates, numeric bounds | 2–6 | PARTIAL | SQL only through SQLAlchemy with bound parameters (search uses a bound LIKE pattern); ids are UUID-typed; pages, lengths, durations and timezones validated by Pydantic |
| SEC-03 | Login rate limit; no credentials in clients; CORS allowlist; CSRF protection for cookies | 2 | DONE | Login rate limit in PostgreSQL (per email + per IP, advisory lock against parallel guesses; tests/test_rate_limit.py); CORS allowlist from env; httpOnly SameSite=Lax cookie; CSRF: unsafe org requests need custom X-Org-Id header, login/logout check Origin (tests). Clients must not store credentials: rechecked in phases 8/11 |
| SEC-04 | Limit body size, file count/size/type, page size; failed upload leaves no visible partial record | 5 | TODO | |
| SEC-05 | Persistent PostgreSQL and file volumes survive container restarts | 1, 5 | TODO | |
| SEC-06 | DB failure: readiness fails, mutations error (no false success); recovery without wiping data/drafts | 1 | TODO | |
| SEC-07 | Multiple API workers and concurrent requests safe; no single-process memory reliance | 4, 5 | PARTIAL | Request transitions are serialized by PostgreSQL row locks and tested with parallel threads (tests/test_transition_concurrency.py). Assignments: EXCLUDE constraint (test_assignment_concurrency.py). Inventory: conditional UPDATE (test_inventory_concurrency.py). Estimate decisions: conditional UPDATE (test_estimate_concurrency.py). Idempotency: DB table + advisory lock (parallel replay test). PM, SLA: phase 6 |
| SEC-08 | Structured logs with request id; secrets stripped; safe user-facing errors | 1 | DONE | JSON logs with request_id (phase 1); SQL parameters hidden from errors (hide_parameters); unhandled errors return INTERNAL_ERROR without details; login test asserts the password never reaches logs |
| SEC-09 | KNOWN_LIMITATIONS.md: ≥3 security/reliability risks, mitigation status, how to verify | 13 | TODO | |

## 21. Seed data and reproducible environment

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| SEED-01 | Deterministic seed: ≥2 orgs, 5 customers, 3 dispatchers/admins, 6 techs, 10 properties, 15 assets, 8 categories, 20 items | 7 | TODO | |
| SEED-02 | ≥50 requests covering all statuses/priorities, assignments, conflict candidate, overdue, estimates, files, feedback, asset history | 7 | TODO | |
| SEED-03 | ≥3 PM plans (one due), one low-stock item, one user in both orgs with different roles | 7 | PARTIAL | multi@demo.fixflow.local is DISPATCHER in one org and CUSTOMER in the other (tests/test_seed.py). PM plans and low-stock item: phase 7 |
| SEED-04 | Re-running seed does not duplicate; deterministic ids and demo-only passwords | 7 | PARTIAL | Phase-2 seed is idempotent (ON CONFLICT DO NOTHING) with uuid5 ids and a documented demo-only password (tests/test_seed.py). Full data set: phase 7 |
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
| QA-05 | Verification commands per component; scripts/verify-all.sh runs all three and fails on error | 1, 13 | PARTIAL | scripts/verify-all.sh runs backend, web and mobile checks (incl. `flutter build apk --debug`) and stops at the first error. Final full run is recorded in phase 13 |
| QA-06 | web/package.json scripts lint, typecheck, test:ci, build work; no empty stub tests | 8 | TODO | |
| QA-07 | Checks need no closed keys/paid services; backend tests use TEST_DATABASE_URL, never touch production DB | 1 | TODO | |
| QA-08 | scripts/smoke.sh: real HTTP lifecycle + at least one expected denial/conflict; non-zero exit on surprise | 7 | TODO | |
| QA-09 | docs/VERIFICATION.md: commands actually run, results, remaining failures | 13 | TODO | |

## 24. Documentation

| ID | Requirement (short) | Phase | Status | Notes |
|---|---|---|---|---|
| DOC-01 | ARCHITECTURE.md: components, DB/files, web/Android data flows, org isolation, concurrency protection | 13 | TODO | |
| DOC-02 | API.md: endpoint overview and HTTP examples; OpenAPI available locally | 13 | PARTIAL | docs/API.md: auth, /me, admin sections with real examples. Other resources follow their phases |
| DOC-03 | PRODUCT_DECISIONS.md: original feature (problem, behavior, verification) + ≥3 trade-offs | 10, 13 | PARTIAL | docs/PRODUCT_DECISIONS.md: auth/org decisions recorded. Original feature + final trade-offs: phases 10, 13 |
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
| DEL-04 | Required folder structure (README, compose.yaml, backend, web, mobile, scripts, docs, .env.example) | 1–13 | PARTIAL | README, compose.yaml, backend/, web/, mobile/, scripts/verify-all.sh, .env.example exist; smoke.sh and the remaining docs/* files pending |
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
