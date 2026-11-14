# Known limitations

Risks and unfinished parts, with their mitigation status and how to check them. This file grows
with every phase and is finalized in phase 13.

## Security and reliability risks

| Risk | Status | How to verify |
|---|---|---|
| **Targeted login lock-out.** Anyone who knows an email can trigger 5 failed logins and block that account for the rate-limit window (default 15 min). | Accepted for a basic rate limit (SEC-03). The window and limits are configurable (`LOGIN_RATE_*`). No CAPTCHA or per-device trust. | `tests/test_rate_limit.py::test_too_many_failures_block_even_the_correct_password` |
| **Audit log can be truncated by the database owner.** A trigger rejects `UPDATE`/`DELETE` on `audit_events`, but `TRUNCATE` (used by the test suite and by `reset-demo`) and the DB superuser can still remove rows. | Partially mitigated: the API user cannot change rows through normal SQL. A production setup would use a separate DB role without `TRUNCATE` and ship audit to external storage. | `tests/test_db_constraints.py::test_audit_events_cannot_be_updated_or_deleted` |
| **Sessions are not bound to a device or IP.** A stolen bearer token works from anywhere until it expires (12 h) or is revoked. | Mitigated by short lifetime, server-side revocation (logout, disabling) and storing only token hashes. | `tests/test_auth.py::test_logout_revokes_session_and_audits`, `test_expired_session_is_401` |
| **Client IP behind a proxy.** The rate limit per IP uses the direct peer address; behind a reverse proxy all users share one IP. | Not handled: the local setup has no proxy. A deployment behind a proxy must configure trusted forwarded headers first. | Code: `app/api/deps.py` `client_ip` |
| **Uploaded photos keep their EXIF metadata.** Images are validated with Pillow but stored byte-for-byte, so GPS coordinates or camera data inside a phone photo stay in the file. Only users who may see the request can download it. | Accepted for the demo; stripping metadata would mean re-encoding (quality loss, more CPU per upload). | Upload a photo with EXIF GPS, download it from `/files/{id}/content`, inspect with any EXIF viewer |
| **Orphan files after a crash.** The bytes are written before the database row; if the process dies between the write and the commit, a file without a row stays on disk. It is unreachable (files are served only through their row) but uses space. A failed transaction deletes its file. | Partially mitigated (cleanup on every handled failure). No periodic sweep of orphans. | `tests/test_files_api.py::test_failed_upload_leaves_no_row_and_no_file` |
| **Live stream delivery is best-effort.** An event is lost if the client is disconnected, or if a worker's LISTEN connection drops at that moment. | By design: events are hints. Clients refetch on `ready` (every reconnect) and on `resync`, which the server sends after its listener reconnects or when a slow client's queue overflows. | `tests/test_events.py` |
| **`?org_id=` in URLs.** The stream and file URLs contain the org id (not a secret), and may show up in browser history or proxy logs. The session token is never in the URL. | Accepted; the org id alone grants nothing. | `tests/test_files_api.py::test_content_accepts_org_id_query_for_img_tags` |
| **Idempotency keys are kept forever.** Every successful keyed command adds a row to `idempotency_keys` (and notes / write-offs keep their `client_command_id`). There is no expiry job. | Accepted for the demo scale. A cleanup of keys older than e.g. 30 days would be safe for keys stored only in `idempotency_keys`; note and write-off ids stay unique forever on purpose. | `SELECT count(*) FROM idempotency_keys;` |
| **The same command id from another user is a conflict, not a replay.** Keys are scoped per org + user + command type, so user B reusing user A's `client_command_id` for a note or write-off gets `409 IDEMPOTENCY_KEY_REUSED` (the id is unique in the org) instead of A's result. | Intended: B never sees A's response. Clients generate UUIDv4 ids, so a real collision is practically impossible. | `tests/test_notes_api.py::test_retry_returns_the_same_note_and_other_content_conflicts` |
| **Availability is checked against the current weekly intervals only.** Editing availability does not re-validate existing visits. | Accepted: such visits are flagged `OUTSIDE_AVAILABILITY` in `/schedule`. | `tests/test_scheduling_api.py::test_schedule_flags_time_off_and_disabled_technician_as_conflicts` |
| **SLA recalculation on calendar edits is O(open requests).** Changing working hours, holidays or the timezone locks and recalculates every open request of the org in that transaction. | Acceptable for the demo scale (milliseconds for hundreds of requests); a large org would recalculate in batches. | `tests/test_sla_api.py::test_working_hours_change_moves_open_deadlines` |
| **Text search is a plain `ILIKE`.** Search by title/address uses `ILIKE '%q%'`, which cannot use a B-tree index and scans the org's requests. | Acceptable for demo data sizes; filters and sorting have indexes (migration 0003). A large deployment would add `pg_trgm` GIN indexes. | `EXPLAIN` on `GET /api/v1/requests?q=...` |

## Product scope notes

| Topic | Status |
|---|---|
| TRIAGED → SCHEDULED | Only through `POST /requests/{id}/assignment`; the generic transition endpoint returns `409 USE_ASSIGNMENT_ENDPOINT`. |
| Notifications and live updates UI | API only; web unread badge and live refresh in phases 8-10, technician inbox on Android in phase 11. |
| Retrying an assignment without a key | With an `Idempotency-Key` header a retried assign/reschedule returns the original response. Without the header a retry after a lost response still gets `409 ILLEGAL_TRANSITION`, never a second visit (the key is optional for staff commands; required only for notes and write-offs, API-04). |
| Material write-offs cannot be reversed | There is no "return to stock" command; a wrong write-off is corrected by an admin restock with a reason (both are audited). |
| Withdrawn estimates show as SUPERSEDED | The spec has no WITHDRAWN status; a withdrawn version is SUPERSEDED without a successor, the reason is in the audit trail (see PRODUCT_DECISIONS). |
| Visits are not moved automatically | Time off or deactivation over an existing visit only flags a conflict in `/schedule`; the dispatcher reschedules by hand. |
| Technician calendar UI (SCHED-07) | API only (`GET /schedule`); the web timeline comes in phase 9. |
| Estimates, inventory and notes UI | API only in phase 5a; web screens in phases 8-10, technician write-off and notes in the Android app in phases 11-12. |
| SLA escalation needs a scheduler | `sla-scan` is a command, not a background job: escalations appear when it runs (by hand or from cron). The status shown in lists and details is always current without it. |
| SLA history of old requests | Requests created before migration 0007 start their SLA with the priority they had at migration time. |
| PM generation needs a scheduler | `pm-generate` is a command (or the staff API call), not a background job: planned requests appear when it runs. A missed run loses nothing; the next run creates every missed occurrence. |
| PM plan dates are fixed | First date and frequency of a plan cannot be edited; disable it and create a new plan. |
| Maintenance, reports and audit UI | API only in phase 6b; web screens (plans, next occurrence, history, dashboard, charts, audit) in phase 10. |
| Utilization with edited availability | Utilization uses the **current** weekly availability for the whole period (past weeks too); availability history is not stored. |
| SLA UI | API only; the web SLA column, filter and overdue queue come in phases 9-10, the Android SLA line in phase 11. |

## Demo data and dev scripts (phase 7)

| Limitation | Status / mitigation | How to verify |
|---|---|---|
| **The request seed writes rows directly instead of calling the services.** The services stamp "now" and refuse visits in the past, so they cannot build last week's history. | Mitigated: every step is checked with the same rules (transition table, reasons, completion photo and note, no work before estimate approval, estimate version order, stock never below zero, no overlapping visits), and the database constraints and triggers apply as usual. | `tests/test_seed_requests.py::test_seed_is_complete_and_consistent_at` |
| **SLA states of seeded requests move with time.** States are right at the seed moment; a day later more open requests are AT_RISK or OVERDUE (15 of 35 open requests are overdue right after the seed, because most of them were created days ago). | Expected behaviour of a working-time clock. Run `reset-demo --yes` before a demo. | `python -m app.cli sla-scan`, overdue queue |
| **Absolute dates in `seed_data.py`.** The holiday (20 Nov 2026), the vacation (17-19 Nov 2026) and the first dates of maintenance plans do not move with the seed date. | Accepted: the file belongs to the project owner; request dates are relative. After those dates the vacation and holiday simply lie in the past. | `docs/DEMO.md`, section Dates |
| **The race demo leaves data behind.** Every run adds "Race demo ..." requests (all closed or canceled) and a deactivated `RACE-...` stock item; the smoke test adds "Smoke ..." requests. | Accepted for dev scripts; `reset-demo --yes` restores the seed. | `GET /api/v1/requests?q=Race` |
| **Scripts assume the demo accounts.** `smoke.sh` and `race-demo.sh` log in with the seeded emails and the DEMO-ONLY password. | By design (QA-08 checks a seeded system). | `./scripts/smoke.sh` |

## Android app (phases 11-12)

| Limitation | Status / mitigation | How to verify |
|---|---|---|
| **Offline copy is partial.** Only the first page (20) of each job filter and the jobs the technician opened are stored; "Load more", photo thumbnails, stock items and notifications need the network. | The jobs a technician works on are the ones they open; a job never opened shows "Could not load" offline instead of invented data. | Airplane mode → job list from the cache with "Offline copy · updated at …"; an unopened job → "Could not load". |
| **No background sync.** The outbox is sent while the app is open (on reconnect, on start, "Sync now"); nothing is sent while the app is closed (no WorkManager). | The queue survives restarts, so it is sent on the next start. | Queue a note offline, close the app, turn the network on, open the app → sent. |
| **The cache is not encrypted.** The SQLite file and queued photos live in the app's private storage (not readable by other apps on a normal phone), but they are not encrypted at rest. | Sign-out deletes the cached jobs; the session token itself is in Android secure storage. | — |
| **Unsent drafts outlive sign-out.** They are kept for the same user and organization (MOB-07) and only shown after that user signs in again there. | The sign-out dialog shows the number of unsent entries. | Queue a note offline → Profile → Sign out → the warning shows the count. |
| **No live push on the phone.** No SSE connection; data is refreshed on screen open, after actions and by pull-to-refresh. | Accepted for phase 11 (see PRODUCT_DECISIONS). | Change a job on the web, pull down on the phone. |
| **Photos are uploaded one at a time and only as work photos (`EVIDENCE`).** Notes are text only on the phone; the web shows the photos in the request. | Enough for the completion rule (LIFE-05). | Job → "Add work photo". |
| **Availability is read-only on the phone.** | An admin edits it on the web. | Profile → "My week". |
