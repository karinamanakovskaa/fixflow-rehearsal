# Known limitations

Risks and unfinished parts, with their mitigation status and how to check them. This file grows
with every phase and is finalized in phase 13.

## Security and reliability risks

| Risk | Status | How to verify |
|---|---|---|
| **Targeted login lock-out.** Anyone who knows an email can trigger 5 failed logins and block that account for the rate-limit window (default 15 min). | Accepted for a basic rate limit (SEC-03). The window and limits are configurable (`LOGIN_RATE_*`). No CAPTCHA or per-device trust. | `tests/test_rate_limit.py::test_too_many_failures_block_even_the_correct_password` |
| **Audit log can be truncated by the database owner.** A trigger rejects `UPDATE`/`DELETE` on `audit_events`, but `TRUNCATE` (used by the test suite and the future `reset-demo` command) and the DB superuser can still remove rows. | Partially mitigated: the API user cannot change rows through normal SQL. A production setup would use a separate DB role without `TRUNCATE` and ship audit to external storage. | `tests/test_db_constraints.py::test_audit_events_cannot_be_updated_or_deleted` |
| **Sessions are not bound to a device or IP.** A stolen bearer token works from anywhere until it expires (12 h) or is revoked. | Mitigated by short lifetime, server-side revocation (logout, disabling) and storing only token hashes. | `tests/test_auth.py::test_logout_revokes_session_and_audits`, `test_expired_session_is_401` |
| **Client IP behind a proxy.** The rate limit per IP uses the direct peer address; behind a reverse proxy all users share one IP. | Not handled: the local setup has no proxy. A deployment behind a proxy must configure trusted forwarded headers first. | Code: `app/api/deps.py` `client_ip` |
| **Completion conditions are not enforced yet.** `IN_PROGRESS → COMPLETED` currently checks only the source status, the role and the assigned technician; the final note (≥ 20 chars), photo and materials (LIFE-05) and "work starts only after an approved estimate" are extension points (`_check_completion_evidence`, `_check_estimate_approved` in `services/lifecycle.py`). | Planned for phase 5 (notes, files, estimates). Marked `PARTIAL` in PROGRESS. | Code: `backend/app/services/lifecycle.py` |
| **Availability is checked against the current weekly intervals only.** Editing availability does not re-validate existing visits. | Accepted: such visits are flagged `OUTSIDE_AVAILABILITY` in `/schedule`. | `tests/test_scheduling_api.py::test_schedule_flags_time_off_and_disabled_technician_as_conflicts` |
| **Text search is a plain `ILIKE`.** Search by title/address uses `ILIKE '%q%'`, which cannot use a B-tree index and scans the org's requests. | Acceptable for demo data sizes; filters and sorting have indexes (migration 0003). A large deployment would add `pg_trgm` GIN indexes. | `EXPLAIN` on `GET /api/v1/requests?q=...` |

## Product scope notes

| Topic | Status |
|---|---|
| TRIAGED → SCHEDULED | Only through `POST /requests/{id}/assignment`; the generic transition endpoint returns `409 USE_ASSIGNMENT_ENDPOINT`. |
| Assignment notifications (SCHED-05, COMM-03) | Assign, reschedule, unassign and decline call `services/notifications.py::assignment_event` inside the transaction, but it is an empty extension point until phase 5 (notifications). |
| Retrying an assignment command | Not idempotent yet: a retried `POST /assignment` after a lost response gets `409 ILLEGAL_TRANSITION` (the request is already SCHEDULED), never a second visit. Client command ids for assignments come with the generic idempotency service in phase 5 (API-03). |
| Visits are not moved automatically | Time off or deactivation over an existing visit only flags a conflict in `/schedule`; the dispatcher reschedules by hand. |
| Technician calendar UI (SCHED-07) | API only (`GET /schedule`); the web timeline comes in phase 9. |
| Request images (REQ-01, up to 3) | Phase 5 (files). |
| SLA filter / sort by due date (REQ-04) | Phase 6 (SLA). |
