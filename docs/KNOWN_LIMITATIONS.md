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
| **Completion does not require a photo yet.** `IN_PROGRESS → COMPLETED` checks the source status, the assigned technician and the final note (≥ 20 characters); "at least one valid photo" (LIFE-05) needs file uploads (phase 5b). The estimate gate on work start is enforced. | Planned for phase 5b. LIFE-05 is `PARTIAL` in PROGRESS. | `tests/test_transitions_api.py::test_completion_needs_a_final_note_of_20_characters`; code: `_check_completion_evidence` in `backend/app/services/lifecycle.py` |
| **Idempotency keys are kept forever.** Every successful keyed command adds a row to `idempotency_keys` (and notes / write-offs keep their `client_command_id`). There is no expiry job. | Accepted for the demo scale. A cleanup of keys older than e.g. 30 days would be safe for keys stored only in `idempotency_keys`; note and write-off ids stay unique forever on purpose. | `SELECT count(*) FROM idempotency_keys;` |
| **The same command id from another user is a conflict, not a replay.** Keys are scoped per org + user + command type, so user B reusing user A's `client_command_id` for a note or write-off gets `409 IDEMPOTENCY_KEY_REUSED` (the id is unique in the org) instead of A's result. | Intended: B never sees A's response. Clients generate UUIDv4 ids, so a real collision is practically impossible. | `tests/test_notes_api.py::test_retry_returns_the_same_note_and_other_content_conflicts` |
| **Availability is checked against the current weekly intervals only.** Editing availability does not re-validate existing visits. | Accepted: such visits are flagged `OUTSIDE_AVAILABILITY` in `/schedule`. | `tests/test_scheduling_api.py::test_schedule_flags_time_off_and_disabled_technician_as_conflicts` |
| **Text search is a plain `ILIKE`.** Search by title/address uses `ILIKE '%q%'`, which cannot use a B-tree index and scans the org's requests. | Acceptable for demo data sizes; filters and sorting have indexes (migration 0003). A large deployment would add `pg_trgm` GIN indexes. | `EXPLAIN` on `GET /api/v1/requests?q=...` |

## Product scope notes

| Topic | Status |
|---|---|
| TRIAGED → SCHEDULED | Only through `POST /requests/{id}/assignment`; the generic transition endpoint returns `409 USE_ASSIGNMENT_ENDPOINT`. |
| Assignment and estimate notifications (SCHED-05, COMM-03) | Assign, reschedule, unassign, decline and estimate decisions call `services/notifications.py` hooks inside the transaction, but they are empty extension points until phase 5b (notifications, SSE). |
| Retrying an assignment without a key | With an `Idempotency-Key` header a retried assign/reschedule returns the original response. Without the header a retry after a lost response still gets `409 ILLEGAL_TRANSITION`, never a second visit (the key is optional for staff commands; required only for notes and write-offs, API-04). |
| Material write-offs cannot be reversed | There is no "return to stock" command; a wrong write-off is corrected by an admin restock with a reason (both are audited). |
| Withdrawn estimates show as SUPERSEDED | The spec has no WITHDRAWN status; a withdrawn version is SUPERSEDED without a successor, the reason is in the audit trail (see PRODUCT_DECISIONS). |
| Visits are not moved automatically | Time off or deactivation over an existing visit only flags a conflict in `/schedule`; the dispatcher reschedules by hand. |
| Technician calendar UI (SCHED-07) | API only (`GET /schedule`); the web timeline comes in phase 9. |
| Request images (REQ-01, up to 3) | Phase 5b (files). |
| Estimates, inventory and notes UI | API only in phase 5a; web screens in phases 8-10, technician write-off and notes in the Android app in phases 11-12. |
| SLA filter / sort by due date (REQ-04) | Phase 6 (SLA). |
