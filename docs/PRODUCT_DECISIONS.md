# Product decisions

Interpretations of the spec and trade-offs, with the reason for each. Requirement IDs refer to
the FixFlow requirements v2.0.

## Identity, organizations and access (phase 2)

### One role per membership
A user can belong to several organizations (ROLE-02), but has exactly one role in each
membership. A person who needs to be both dispatcher and admin is simply made admin.
*Why:* each request then has one unambiguous role, which keeps every permission check simple
and testable. *Trade-off:* no combined roles within one org.

### Disabling staff happens per membership
There is no platform-wide admin (ORG-04), so an org admin can only disable the person's
membership in **their** organization:

- `get_org_context` re-checks the membership on every request, so access to that org ends
  immediately, even for an already open session.
- If the person has no active membership left anywhere, all their sessions are revoked and
  login is refused (`401 ACCOUNT_DISABLED`).
- Access to other organizations the person belongs to is not affected.
- The global switch `users.is_active` exists for operators only:
  `python -m app.cli set-user-active --email ... --active false` (also revokes sessions).

### Another organization looks like "not found"
A request with `X-Org-Id` of an org the user does not belong to, and any id of another org's
resource, gets `404`, the same answer as for a missing id. *Why:* no existence leak between
tenants. `403` is reserved for "same org, role not allowed".

### Sessions: opaque tokens, fixed 12-hour lifetime
Tokens are random (256 bit); only their SHA-256 hash is stored, so a database leak does not
expose usable sessions. Web receives an `httpOnly`, `SameSite=Lax` cookie, Android a bearer
token. Sessions expire 12 hours after login (`SESSION_TTL_HOURS`); there is no sliding renewal.
*Trade-off:* a technician on a long shift signs in again after 12 hours; in exchange a stolen
token has a bounded lifetime and the rule is easy to verify.

### CSRF protection without a separate token
Every org-scoped request must carry the custom `X-Org-Id` header. Browsers cannot add a custom
header cross-site without a CORS preflight, and the API only allows the origins in
`CORS_ORIGINS`. Login and logout have no org, so they reject requests whose `Origin` header is
present and not allowed. Allowed origins are the `CORS_ORIGINS` list plus the API's own origin
(scheme + the `Host` the browser used, e.g. `http://localhost:8000`), so Swagger UI at `/docs`
can sign in. No other site is added: a page on another host or port always sends an `Origin`
that differs from the API's `Host`.

### Login rate limit
Failed attempts are stored in `login_attempts`. Limits per window (default 15 min): 5 failures
per email, 20 per IP; then `429 RATE_LIMITED`, even with the correct password. Attempts for one
email are serialized with a PostgreSQL advisory lock, so parallel guesses across workers cannot
exceed the limit. Blocked attempts count as failures, so the lock-out lasts while an attack
continues. *Trade-off:* an attacker can temporarily lock a known email (accepted for a basic
limit; documented in KNOWN_LIMITATIONS).

### Account-level audit events go to the user's organizations
Failed logins, logouts and session revocations are not tied to one org. They are written into
every org where the user has an active membership (or, if none is active, every org they
belonged to), so each admin sees events of their own staff only. A failed login for an unknown
email is stored with `organization_id = NULL` and is not visible to any org admin.

### Admin cannot leave an org without an admin
Demoting or disabling the last active admin returns `409 LAST_ADMIN`. All active admin rows are
locked (`SELECT ... FOR UPDATE`) first, so two admins demoting each other at the same time
cannot both succeed.

### Adding an existing user to another org
`POST /admin/members` with the email of an existing account adds a membership only. The
account keeps its own name and password; the admin of one org cannot change them.

### Working hours
Stored as local wall-clock intervals per weekday (0 = Monday) in the org timezone; several
intervals per day are allowed (e.g. lunch break), a day without intervals is closed. Holidays are
local dates. The whole weekly schedule is replaced at once (`PUT`), which keeps validation of
overlaps in one place.

## Requests, lifecycle and assets (phase 3)

### Only the assigned technician sets and clears BLOCKED
`IN_PROGRESS → BLOCKED` (with a reason) and `BLOCKED → IN_PROGRESS` (with a resolution note) are
done only by the technician who holds the active assignment. Dispatchers and admins get
`403 TRANSITION_FORBIDDEN_FOR_ROLE`. *Why:* the technician on site is the one who knows that work
stopped and why; staff react through notes, reassignment or cancellation. *Trade-off:* if the
technician is unreachable, a dispatcher cannot mark the request as blocked.

### One transition table, one transition service
Allowed moves, roles, reason and note rules live only in `backend/app/domain/lifecycle_rules.py`
(written by hand and unit-tested against the spec for all 10 × 10 statuses × 4 roles). Every
status change goes through `services/lifecycle.py::transition()`, and `allowed_actions` in the
request details uses the same check, so the UI never offers a move the server refuses.

### Error codes of a refused transition
- unknown move (not in the table, including anything from `CLOSED`/`CANCELED`) → `409 ILLEGAL_TRANSITION`;
- the move exists but the role may not do it → `403 TRANSITION_FORBIDDEN_FOR_ROLE`;
- a technician who is not the assignee → `403 NOT_ASSIGNED_TECHNICIAN`;
- a request the caller cannot see (another customer's, another org's, not assigned) → `404`;
- missing reason / resolution note → `422 REASON_REQUIRED` / `422 NOTE_REQUIRED`;
- the client sent `expected_status` and the request has moved on → `409 STATUS_CHANGED`.

Concurrent moves of one request are serialized by `SELECT ... FOR UPDATE`; the second one
re-reads the current status and is refused if its move is no longer legal.

### TRIAGED → SCHEDULED only through an assignment
A dispatcher cannot set `SCHEDULED` with the generic transition endpoint
(`409 USE_ASSIGNMENT_ENDPOINT`): scheduling needs a valid slot and technician (LIFE-02), so the
assignment endpoint (`POST /requests/{id}/assignment`, phase 4) creates the assignment and changes the status in one transaction.

### Decline and unassign keep the assignment row
`SCHEDULED/ACCEPTED → TRIAGED` marks the active assignment `DECLINED` (by the technician) or
`UNASSIGNED` (by staff), with the reason. The row stays as history, but no longer occupies the
technician's time (`is_active` becomes false). Cancelling a scheduled request marks it `CANCELED`.

### Who sees which request
Customer: own requests only. Technician: requests where they hold an active or completed
assignment; after a decline or unassignment the request (and the customer's address) is no longer
visible to them (ROLE-03: "only necessary customer data"). Dispatcher/admin: all requests of the
org. Everything else is `404`.

### Properties belong to one customer
A property has at most one customer membership (`customer_membership_id`). A customer sees and
can file requests only for their own active properties and the assets on them; a property without
a customer is visible to staff only. Technicians have no property/asset list endpoints; they get
the address and equipment of their jobs inside the request details.

### Asset statuses
`ACTIVE ⇄ OUT_OF_SERVICE → RETIRED`. Retirement is final (`409 ASSET_RETIRED`); history stays.
A retired asset gets no new requests (`409 ASSET_RETIRED`) and, from phase 6, no new PM plans. An
out-of-service asset still accepts requests: that is when it needs repair. Asset codes are unique
inside an org (`409 ASSET_CODE_TAKEN`), not globally.

### Marking a duplicate only links
`POST /requests/{id}/duplicate` stores the link to the original (same org, no self-link, no
cycles). It does not cancel the request; the dispatcher cancels it as a separate, audited step
with a reason. *Why:* one action = one audited fact; the dispatcher may want to keep a duplicate
open, e.g. when it carries extra photos.

### Triage changes need a reason
Changing category and/or priority (REQ-03) requires a reason; the before/after values and the
reason are stored in the audit trail and shown in the staff timeline. Customers do not see
internal triage events or internal notes.

### Request search by id
`q` matches the full request UUID or its first characters (at least 4 hex characters), the title,
the property name and the address. LIKE wildcards in `q` are treated literally.

## Technicians and assignments (phase 4)

### Reschedule = unassign + assign in one transaction
Changing the time and/or technician of a visit that has not started (`SCHEDULED` or `ACCEPTED`)
runs in one transaction: the old assignment becomes `UNASSIGNED` (its row stays with the reason),
the request goes `→ TRIAGED → SCHEDULED` through the same transition service as every other
move, and a new assignment is inserted. The transition table is not changed (there is no
`ACCEPTED → SCHEDULED`), the history shows both steps, and the (possibly new) technician has to
accept again. If the new slot is refused, nothing changes: the old visit stays as it was.

### Reschedule does not reset the SLA
A reschedule passes through `TRIAGED`, but this must not reset or restart the SLA clock: the
SLA belongs to the request, not to a visit. Implemented in phase 6a: assignment, reschedule and
unassign write no SLA event at all
(`tests/test_sla_api.py::test_reschedule_through_triaged_does_not_touch_the_sla`).

### Time off may overlap an existing visit
An admin may add time off over a visit that is already scheduled (sickness does not ask for
permission), and may disable a technician who still has visits. Nothing is moved automatically:
`GET /schedule` flags such visits with `conflicts` (`TIME_OFF`, `TECHNICIAN_INACTIVE`,
`OUTSIDE_AVAILABILITY` after availability was edited) so the dispatcher reschedules them. New
assignments are always checked against time off, availability and activity.

### A visit must fit into one availability interval
Weekly availability is stored as local wall-clock intervals in the org timezone (like working
hours). A visit is accepted only if it lies completely inside ONE interval of its local weekday;
a visit across a lunch break or across local midnight is refused (`OUTSIDE_AVAILABILITY`). A
technician without availability rows is never available. The seed gives every technician the
org working hours unless `TECHNICIAN_AVAILABILITY` lists an exception.

### Time off dates in the seed are inclusive
`TECHNICIAN_TIME_OFF` uses calendar dates; `2026-11-17 .. 2026-11-19` becomes
`[local midnight of Nov 17, local midnight of Nov 20)` converted to UTC. Through the API, time
off is a UTC interval `[start_at, end_at)` with an explicit offset.

### Which technicians cannot get new jobs
A technician is "disabled" for scheduling (ROLE-05) when the technician profile is inactive, the
membership is inactive or the global account is disabled. Their existing history stays.

### One rule set for candidates and assignment
The candidate list and the assignment command call the same `evaluate()` in
`services/scheduling.py`, so the list never offers a technician the server would refuse, and the
rejection codes in both places are identical. Bad input time (`END_BEFORE_START`,
`DURATION_TOO_SHORT`, `START_IN_PAST`) → `422`; a technician who cannot take a valid slot →
`409` (`ASSIGNMENT_CONFLICT` when the only reason is an overlapping visit, otherwise
`ASSIGNMENT_REJECTED` with every reason listed).

### Who sees schedules
Dispatchers and admins see the day/week schedule of every technician; a technician sees only
their own (another technician's id → `404`); customers get `403`. Visits that ended without work
(declined, unassigned, canceled) are hidden unless `include_ended=true`.

### Reschedule needs a reason
`POST /requests/{id}/assignment/reschedule` requires `reason` (3..1000 characters, `422`
otherwise). The technician loses or changes a visit, so the reason is stored on the old
assignment, in the status history and in the audit trail, like a decline or an unassignment.

## Estimates, inventory, notes, idempotency (phase 5a)

### Money and quantities
All money is integer tyiyn (`BIGINT`), currency KGS, computed only by `domain/money.py` (written
by the project author): labor = `minutes × rate / 60` rounded half up, line total =
`quantity × unit price`, KGS text like `1 234,56 KGS`. API responses carry both the tyiyn number
and a `*_display` string.

Material **quantities are whole numbers in the item's base unit** (`pcs`, `m`, `l`, ...): an
item that is used in fractions is stocked in a smaller unit (e.g. `cm` instead of `m`).
*Why:* no floats anywhere (also not in stock levels), and `on_hand - q >= 0` stays exact under
concurrency. *Trade-off:* the admin chooses a fine enough unit when creating the item.

### Estimate versions
- A request has at most one DRAFT and at most one *current sent* version
  (`AWAITING_APPROVAL`, `APPROVED` or `REJECTED`), enforced by partial unique indexes.
- Only a DRAFT can be edited (`PUT` replaces its content). Submitting makes it immutable; a
  database trigger rejects content changes, deletes and backward status moves of sent versions.
- A correction is a new DRAFT (next version number, `supersedes_id` = the current version). The
  old version stays valid until the new one is **submitted**; then it becomes `SUPERSEDED` in
  the same transaction. *Why:* the customer can still decide on the old version while the
  dispatcher prepares the new one, and the "current version" is never empty by accident.
- An approval belongs to its version only (EST-06): a newer submitted version needs a new
  approval, even if the old one was approved.
- No new versions on `COMPLETED`, `CLOSED` or `CANCELED` requests (`409 REQUEST_NOT_ESTIMABLE`).
- An estimate can only be submitted for a request with a customer (PM requests without a
  customer: `409 NO_CUSTOMER_TO_APPROVE`).

### Withdrawing an estimate = SUPERSEDED without a successor
EST-04 says a rejected estimate must be "replaced or withdrawn", but EST-02 lists no WITHDRAWN
status. `POST /estimates/{id}/withdraw` (staff, reason required) moves a DRAFT,
`AWAITING_APPROVAL` or `REJECTED` version to `SUPERSEDED`; the reason is in the audit trail.
An `APPROVED` version cannot be withdrawn, only replaced by a new version.
*Decided with the project author.*

### Which estimate blocks the work start
`ACCEPTED → IN_PROGRESS` is refused (`409 ESTIMATE_NOT_APPROVED`) while the current sent version
is `AWAITING_APPROVAL` or `REJECTED`. No estimate, only a draft, or only withdrawn/superseded
versions → work may start (EST-04: "without a sent estimate work can start"). The check runs
under the request row lock, and `allowed_actions` hides the start in the same situation.

### Who sees estimates
Staff see every version including drafts. The customer of the request and its assigned
technician see sent versions only (drafts are `404`). Only the request's customer decides;
staff get `403`, other customers and other orgs `404`.

### Final note on completion
LIFE-05's final note is the `note` field of the `IN_PROGRESS → COMPLETED` transition, at least 20
characters after trimming (`422 COMPLETION_NOTE_REQUIRED`). It is stored in the status history
and shown in the timeline. *Why:* one command, which is simpler for the offline Android queue
than "create a note first, then complete". *Decided with the project author.* The photo
requirement arrives with file uploads (phase 5b).

### Inventory
Admins create and edit items and restock them; dispatchers and technicians read the item list
(technicians only active items); customers get `403`. The stock level is never edited
directly: it changes only through restocks (with a reason) and write-offs. The initial quantity
of a new item is recorded as a restock "Initial stock". Deactivated items keep their history
and cannot be written off.

Only the technician holding the active assignment writes off materials, only while the request
is `IN_PROGRESS`. The unit price is copied into the usage row at that moment; a later price
change does not affect it. A write-off cannot be undone; a correction is a restock with a reason.

### Notes
Customers write public notes only; technicians and staff choose public or internal. Notes cannot
be edited or deleted (no endpoint, plus a database trigger); a correction is a new note. No notes
on `CLOSED` or `CANCELED` requests. Triage notes are internal notes of kind `TRIAGE` created by
the same service.

### One idempotency service for all retryable commands
`services/idempotency.py` stores `(org, user, scope, key) → payload hash + original response`
in `idempotency_keys`, in the same transaction as the command's effect:
- same key + same payload → the stored original response; nothing runs again;
- same key + different payload → `409 IDEMPOTENCY_KEY_REUSED`;
- a PostgreSQL advisory lock on the key serializes parallel copies of one command (two API
  workers, a double click, an offline replay);
- only **successful** responses are stored: a refused command (409/422) can be retried after
  the cause is fixed.

Notes and material write-offs **require** `client_command_id` in the body (API-04). Assign,
reschedule and estimate approve/reject accept an optional `Idempotency-Key` header. Keys are
per user: another user cannot replay or read someone else's response.

## Files, notifications, live updates (phase 5b)

### Organization in the URL for two GET endpoints
Browsers cannot add the `X-Org-Id` header to an `EventSource` connection or an `<img src>`
request. `GET /events/stream` and `GET /files/{id}/content` therefore also accept `?org_id=`.
A separate dependency (`get_org_context_header_or_query`) passes that value to the unchanged
`get_org_context`, so the session and membership checks are identical. Both endpoints are
read-only, so the custom header is not needed as a CSRF guard there. All other endpoints still
require the header. (Decided with the author, 2026-11-13.)

### Three kinds of images
- `REQUEST`: the customer's photos of the problem; at most 3 per request (REQ-01). They are
  uploaded after `POST /requests` (multipart), so creating the request stays a JSON call.
- `EVIDENCE`: the assigned technician's photos of the work, while IN_PROGRESS/BLOCKED.
- `NOTE`: attachments of a note. Notes are immutable, so the client uploads first and then
  creates the note with `attachment_ids`; the note and the link are written in one
  transaction. An unclaimed upload is visible only to its uploader (at most 3 pending per user
  and request).

### Which photo allows completion (LIFE-05)
At least one image uploaded by the **assigned technician** after the **current assignment** was
created: an `EVIDENCE` photo or an attachment of one of their notes. Customer photos and photos
from a previous visit (before a rework) do not count. (Decided with the author, 2026-11-13.)

### Image checks
The format is detected by Pillow from the bytes (only the JPEG, PNG and WebP decoders are
enabled), the pixel size is checked before decoding (≤ 10 000 px per side, ≤ 40 megapixels),
then the image is fully decoded. The stored content type is Pillow's format. The original
bytes are stored unchanged (no re-encoding), so EXIF metadata is kept (see KNOWN_LIMITATIONS).

### Who is notified
See the table in `docs/API.md`. Rules: recipients must be active members of the org; the actor
is never notified about their own change; low stock notifies admins only when a write-off
crosses the threshold (a restock above it re-arms the notification). Customers are told about
visit times and estimates waiting for them; staff about declines, decisions, completions and
rework.

### Live updates are hints
SSE events carry ids and a type, not the data. Clients refetch through the normal endpoints, so
an event can never show data the caller may not read, and a missed event is repaired by the
refetch after `ready` / `resync`.

## SLA (phase 6a)

### Events are the truth, the request row holds a cache
Every change of the SLA clock is an append-only row in `sla_events` (`STARTED`, `PAUSED`,
`RESUMED`, `PRIORITY_CHANGED`, `STOPPED`, `REOPENED`; a trigger rejects UPDATE/DELETE). The SLA
is always computed from these events and the org calendar by pure functions (`domain/sla.py`).
`service_requests.sla_due_at`, `sla_at_risk_at`, `sla_paused_at`, `sla_stopped_at` and the frozen
result are a cache, rewritten after every event and after every calendar change, so lists can
filter and sort in SQL. The cached moments do not depend on the current time, so the cache does
not go stale as time passes. *Why:* exact history (SLA-03) and fast lists (REQ-04).

### Which hours count
Working time = the org's weekly intervals in local wall-clock time of the org timezone, minus
holiday dates (whole local days). Overlapping intervals of one day are merged. Editing working
hours, holidays or the timezone recalculates every request whose clock may still run; frozen
results are never recalculated. An org without any working hours gets no deadline (status stays
`ON_TRACK`) instead of an endless search.

### Pause while an estimate waits
The clock is paused exactly while one estimate version of the request is `AWAITING_APPROVAL`.
Submit, approve, reject and withdraw re-check this after locking the request row, so sending v2
while v1 waits keeps one continuous pause. Customer decisions now lock the request row first (like
submit and withdraw) so both sides take locks in the same order.

### Priority change and the AT_RISK threshold
After a priority change (triage, audited) the budget is the budget of the new priority; the used
working time stays (SLA-05). The AT_RISK threshold is 25% of the budget of the **current**
priority: NORMAL -> HIGH at 13:00 after 4 h used (owner's example 6) is due at 17:00 and AT_RISK
from 15:00. If the new budget is already used up, the request is overdue at once; its deadline is
the moment the used time reached the new budget. *Decided by the project owner.*

### OVERDUE as soon as the deadline has passed
`OVERDUE` when the current time is after the deadline, `AT_RISK` from the moment at most 25% is
left, otherwise `ON_TRACK`. The spec says "remaining < 0"; the two differ only when a deadline
falls exactly at the end of a working day (e.g. Fri 18:00): on Saturday no working time has passed
(remaining 0) but the request is shown and escalated as overdue. *Decided by the project owner:*
"the deadline has passed" is what users expect.

### Paused clock has no deadline
While paused, `due_at` is `null` (it depends on when the customer decides) and the status is
judged by the time used before the pause. Sorting by deadline puts such requests last.

### Completion freezes the result, rework continues the clock
`COMPLETED` and `CANCELED` stop the clock; the status and remaining time at that moment are
stored (`sla_final_status`, `sla_final_remaining_seconds`) and never change afterwards (CLOSED
changes nothing). `COMPLETED -> REOPENED` continues the clock from the remaining budget; the time
between completion and rework does not count; the next completion freezes a new result. The
first stop stays in `sla_events`. *Decided by the project owner:* an early completion must not
end the SLA.

### Escalation: once per request, ever
`python -m app.cli sla-scan [--now ISO]` refreshes open requests and, for each open request whose
deadline has passed (also when it is paused now), inserts one `sla_escalations` row:
`UNIQUE(organization_id, request_id)` + `ON CONFLICT DO NOTHING`. Only the run that inserted the
row notifies the active dispatchers and admins of that org (`sla.overdue`, dedupe key
`sla_overdue:<request_id>`) and writes an audit event without an actor. A later priority change or
pause does not re-arm it (SLA-06 "first breach"). Completed and canceled requests are not
escalated. There is no built-in scheduler: run the command by hand or from cron.

### Who sees what
Staff see the whole SLA block (events, `escalated_at`) and the queue `GET /sla/overdue`.
Customers and technicians see the deadline, status and remaining time of requests they may see,
without the event history and the escalation.

### Existing requests (migration 0007)
Requests created before phase 6a get a `STARTED` event at their creation time with their
**current** priority (the original one is not known), a `PAUSED` event if an estimate waits and
a `STOPPED` event if they are completed, closed or canceled. The first `sla-scan` fills the cache.

## Preventive maintenance (phase 6b)

### Generated requests belong to the owner of the site
A request generated from a plan gets `customer_membership_id` = the owner of the asset's property
(`properties.customer_membership_id`). That customer sees the planned work like their own request
and can confirm its closure; other customers get 404. If the property has no owner, the request
has no customer and only staff and the assigned technician see it. `created_by_user_id` is the
staff member who ran the generation through the API, or empty for the CLI. *Decided by the
project owner, 2026-11-13.*

### One request per occurrence, also for overlapping runs
Generation creates a request for every occurrence date `<= as_of` (inclusive) that has none yet:
WEEKLY = every 7 days from the first date, MONTHLY = the same day each month (the 31st falls on the
last day of a shorter month, `domain/pm_schedule.py`). `UNIQUE(maintenance_plan_id,
occurrence_date)` + `INSERT ... ON CONFLICT DO NOTHING` guarantee one request per occurrence; the
plan and asset rows are also locked (`FOR UPDATE`, id order) so overlapping runs queue up. Only the
run that inserted a request writes its history, audit (`request.created` with plan id and date),
asset history and SLA `STARTED` - the same code as customer requests (`record_created`), so the
generated request follows the shared lifecycle. The SLA clock starts when the request is created,
not at the occurrence date.

### What stops generation
- `is_active = false` on the plan (PATCH): no new requests, the generated ones stay.
- RETIRED asset: no new requests (reported as `skipped: ASSET_RETIRED`), a plan of a retired asset
  cannot be re-enabled, and a new plan needs an `ACTIVE` asset (`409 ASSET_NOT_ACTIVE` for
  OUT_OF_SERVICE). An OUT_OF_SERVICE asset keeps generating: maintenance is often what brings it
  back.
- Inactive category: skipped (`CATEGORY_INACTIVE`) until the category is active again; nothing is
  lost, the next run creates the missed occurrences.

Dates and frequency of a plan cannot be edited (only title, description, priority, active flag):
changing them would change the meaning of occurrences already generated. Create a new plan.

### Running generation
`python -m app.cli pm-generate [--as-of YYYY-MM-DD]` runs every active organization (one
transaction per org; without `--as-of` each org uses today in its own timezone). Staff can run it
for their own org with `POST /maintenance-plans/generate` (optional `Idempotency-Key`; at most 366
days ahead). There is no built-in scheduler (same as `sla-scan`).

## Concurrency fixes (phase 7)

### Assignments of one technician are serialized
Originally the assignment command locked the technician row `FOR SHARE`, so several assignments
of one technician ran fully in parallel and the GiST `EXCLUDE` constraint decided the winner. With
six simultaneous attempts on one slot PostgreSQL sometimes broke the mutual wait inside the
exclusion check with `deadlock detected`, which the API reported as `500` (seen in the DB log,
`while checking exclusion constraint`). Now the technician row is locked `FOR NO KEY UPDATE`
after the request row: assignments of one technician run one after another, the overlap
pre-check sees the visit committed a moment earlier and the loser gets `409 ASSIGNMENT_CONFLICT`.
The mode does not block foreign-key checks (`FOR KEY SHARE`), so the `EXCLUDE` constraint still
guards writers that skip the lock (`test_exclude_constraint_decides_when_the_precheck_cannot_see_the_rival`).
Trade-off: two dispatchers assigning the same technician wait for each other for a few
milliseconds; assignments of different technicians stay parallel.

As a general safety net, a transaction PostgreSQL aborts because of a race (`40P01`
deadlock, `40001` serialization failure) is answered `409 CONCURRENT_UPDATE` ("reload and try
again") instead of `500`; nothing was written (`tests/test_error_handlers.py`).

## Reports (phase 6b)

### Periods and time zones
Reports take org-local dates `date_from`..`date_to` (inclusive; default the last 14 days up to
today; at most 366 days). The range becomes the UTC interval [local midnight of `date_from`, local
midnight after `date_to`). Daily charts group by the **local** day (`timezone(org_tz, ts)`), so a
request created at 01:00 in Bishkek counts on that day even though it is still the previous day in
UTC.

### Which numbers mean what
- Status counts, open and overdue (open with a passed SLA deadline) are the **current** state; the
  period does not apply to them. Completions are counted by `completed_at` in the period.
- New vs completed per day and the priority/category distribution count requests created in the
  period.
- Filters: category, property ("object") and technician. A technician filter selects requests
  where the technician has an active or completed visit (declined/unassigned visits do not count).
- REPORT-04: `approved_estimates_total_tyiyn` = estimates in status APPROVED whose decision falls in
  the period; `materials_used_total_tyiyn` = write-offs in the period at the unit price stored at
  use time. Integer tyiyn; never called revenue, no payments.

### Technician utilization (REPORT-03)
`utilization = scheduled minutes / available minutes`, for the period.
- **Scheduled**: the part inside the period of visits with status SCHEDULED, ACCEPTED,
  IN_PROGRESS, BLOCKED or COMPLETED. Declined, unassigned and canceled visits do not count.
  Category/property filters narrow the visits; the capacity stays the same.
- **Available**: each technician's weekly availability (local wall-clock time of the org) on every
  day of the period, converted to UTC per interval (correct across DST changes), minus their time
  off. Org holidays are **not** subtracted, because the scheduler also allows visits on a holiday
  when the technician is available. *Decided by the project owner.*
- **Inactive technicians** (profile, membership or account disabled) are excluded from both sums.
- **Not capped at 100%.** Above 100% happens when visits stand where the technician is no longer
  available (time off or availability changed after the visit was planned). The row is flagged
  `overloaded` instead of hiding the problem. *Decided by the project owner.*
- Totals are sum/sum over all counted technicians (not an average of percentages); `null` when no
  minutes are available. Percent has one decimal.

### Access
Reports: DISPATCHER and ADMIN (staff). Audit feed: ADMIN only (ROLE-01: "administrator: ...
reports and audit"). Every query is filtered by the caller's organization; ids of another org
used as filters simply match nothing, and an org the caller is not a member of is 404.

### Audit feed
`GET /audit-events` lists the org's immutable audit events newest first, with filters by actor,
exact action, object type/id and org-local dates. Events without an organization (failed login
with an unknown email) are in no org feed. Before/after snapshots are the whitelisted, secret-free
values stored when the event was written.

## Android app (phase 1b)

### API address: build-time default, editable in the app
The default comes from `--dart-define=API_BASE_URL=...`; without it the app uses
`http://10.0.2.2:8000` (the host machine as seen from the Android emulator). The settings screen
(gear icon) lets the user enter another `http(s)://host:port` address, e.g.
`http://localhost:8000` for a USB phone with `adb reverse tcp:8000 tcp:8000`. The value is kept
in `shared_preferences`; it is not a secret. *Why:* one APK works on the emulator and on a phone
without a rebuild (MOB-09).

### Plain HTTP only in debug builds
`android:usesCleartextTraffic="true"` is set only in `android/app/src/debug/AndroidManifest.xml`.
Release builds keep Android's default, which blocks plain HTTP.

### State management: Riverpod
All app state goes through Riverpod providers (`flutter_riverpod`). The HTTP client (`dio`) is a
provider that depends on the API address, so changing the address rebuilds the client and
re-runs dependent requests; tests replace it with a fake adapter.

## Web: shell and customer area (phase 8)

### Rating is given together with closing
The "Accept and close" dialog of a COMPLETED request has an optional 1–5 star rating and comment;
they travel in the same `POST /transitions` call (`feedback`) and are stored in the same
transaction as the close. A customer who skipped it can rate the CLOSED request later, once
(`POST /requests/{id}/feedback`, `allowed_actions` offers `rate`). Rework (`REOPENED`) is the way to
say "not done"; a rating is only about finished work. *Decided with the project owner.*

### The web app is rendered in the browser; the server is the only authority
The session cookie belongs to the API origin (port 8000), so the Next.js server cannot read it.
Pages are static shells; data is fetched in the browser with TanStack Query. The protected layout
(`AuthGate`) only redirects anonymous visitors to `/login?next=...` and hides pages of other roles;
every request is still checked by the API (session, `X-Org-Id` membership, role, ownership).

### Session expiry without losing typed text (AUTH-04)
Any 401 while signed in opens a "Your session has ended" sign-in dialog over the current page.
The page is not unmounted, so the text of a message, a dialog or the new-request form stays; the
user signs in and presses "Send" again. Commands carry client command ids, so a resend never
creates a duplicate. The new-request form also keeps a draft in `sessionStorage` (survives reload).
If somebody else signs in in the dialog, the whole cache is cleared first.

### Organization switch clears the cache (WEB-07)
Every org-scoped query key starts with `["org", orgId]`. Switching the organization removes all of
them (only the current user stays) and opens the start page, so nothing of the previous org can be
shown even for a moment. The selected org is remembered in `localStorage` and validated against
the memberships from `/me`.

### Buttons come from `allowed_actions`
The request page shows exactly the actions the server offers for this user and state; it adds no
rules of its own. Completion is not offered on the web (it needs work photos; technicians use the
Android app). Dangerous actions (cancel, reject, approve, close) are confirmed in a dialog.

### Live updates
The app opens one `EventSource` per selected org (`/events/stream?org_id=`, cookie). Events are
only hints: `ready`/`resync` (also after each reconnect) refetch everything of the org, request
events refetch request lists and details, `notification.created` refetches the bell,
`session_ended` opens the sign-in dialog. The header shows the live state as text.

### Demo data: about five overdue open requests
Phase 7 seeded 15 overdue open requests, which made every list look on fire. Only the creation
times of 10 scenarios were moved (2 in-progress requests also became NORMAL instead of HIGH, since
a HIGH request that was started two working days ago is always past its 8-hour budget). Now 5 are
overdue and escalated: two SUBMITTED HIGH ones, one TRIAGED, two HIGH rework requests.

## Web: dispatcher workspace (phase 9)

### Admins use the dispatcher workspace too
Dispatchers and admins get the same workspace (overview, requests, schedule, overdue queue,
properties). Admins also get the admin section (WEB-04, phase 10b). Technicians see a pointer to
the Android app; the server rejects their staff calls anyway (403).

### List state lives in the URL
Search, every filter, the sort and the page of the staff request list are URL query parameters
(`q`, `status` repeated, `sla_status` repeated, `priority`, `category_id`, `property_id`,
`technician_id`, `sort`, `offset`). A reload, the back button or a shared link shows the same list;
changing a filter returns to the first page. The staff list sorts by the nearest SLA deadline by
default (paused clocks last, as the API does). The schedule keeps `date` and `view` in the URL
the same way.

### Technician names for the filter come from the schedule
`/admin/technicians` is for admins only. The filter needs only ids and names, and
`GET /schedule?view=week` already returns every technician of the org to dispatchers, so the web
reads the names from there instead of opening the admin endpoint to dispatchers.

### Assigning: the server's candidate check is the only check
The visit form suggests a slot (the current visit, else the customer's preferred start if it is
ahead, else the next full hour in the org time zone) and the category's default length. The
candidate list shows the server's verdict per technician (skills, availability, load, reasons);
only eligible technicians get a button. Every command carries an `Idempotency-Key`. If the slot
was taken meanwhile, the server answers 409 (`ASSIGNMENT_CONFLICT` / `ASSIGNMENT_REJECTED`): the
page shows a plain message with the server's reasons, reloads the candidates and the request, and
uses a new key for the next attempt. Rescheduling requires a reason. "Remove assignment" is the
transition back to TRIAGED that the server offers in `allowed_actions` (with its reason rule); it
is shown in the visit panel instead of a second generic "Mark as triaged" button.

### Money typed in som, computed by the server
Prices in the estimate form are typed in som ("1500", "1 500,50"). The browser converts the text
to integer tyiyn by reading digits (no floats; more than 2 decimals is a validation error). The
form shows no totals of its own: after saving, every amount comes from the server's `*_display`
fields. A new version copies the current sent version (including stock item links) into a draft.

### Properties without an owner
Dispatchers create and edit properties and equipment. Linking a property to a customer needs the
member list, which only admins can read. Since phase 10b an admin picks the customer on the
property page (see "Web: admin workspace"); a dispatcher still sees only whether a customer is
linked.

## Smart Slot Finder and reports (phase 10a)

### Smart Slot Finder — the original feature (WEB-09)

**Problem.** To schedule a request the dispatcher had to guess a time, ask the candidate list
whether anyone can take it, and try again. With several technicians, working hours, vacations,
existing visits, the customer's preferred window and an SLA deadline, finding a good slot by
trial and error is slow, and the "first free" slot is often not the best one.

**Behaviour.** On a request that can be assigned now (the server offers `assign`), the visit panel
has a button "Suggest the best time". `GET /requests/{id}/slot-suggestions` (dispatcher/admin):

- searches the next 7 local days of the organization (from now) on a 30-minute grid (:00/:30 in
  the org time zone); the visit length is the category's `default_duration_minutes`;
- considers only active technicians who have every skill the category requires;
- finds free time with the author's `free_slots()` / `overlaps()` (`domain/slots.py`): weekly
  availability minus active visits and time off, half-open `[start, end)` (a visit ending at 11:00
  leaves 11:00 free);
- ranks: the whole visit inside the customer's preferred window > ends before the SLA deadline >
  less loaded technician that day (minutes of active visits on that local day) > earlier start;
- returns at most 3 suggestions, **one per technician** while possible (so the dispatcher sees a
  real choice instead of 09:00 / 09:30 / 10:00 of the same person); with fewer technicians the
  list is topped up with their next slots;
- re-checks every picked slot with `evaluate()`, the rule set of `POST /requests/{id}/assignment`,
  so a suggestion is always a slot the assignment endpoint accepts at that moment;
- explains each slot with machine-readable `reasons` (`IN_PREFERRED_WINDOW` /
  `OUTSIDE_PREFERRED_WINDOW` / `NO_PREFERRED_WINDOW`, `BEFORE_SLA_DUE` / `AFTER_SLA_DUE` /
  `NO_SLA_DUE`, `LEAST_LOADED`, `EARLIEST`) and numbers (`sla_margin_minutes`, `load_minutes_day`,
  `available_minutes_day`); the web turns them into plain sentences on 3 cards.

"Assign" on a card calls the normal assignment endpoint (with an `Idempotency-Key`): there is no
second booking path. If the slot was taken meanwhile, the server answers 409; the card area shows
"This time is no longer free…" with the server's reasons and the suggestions are computed again.

Limits, on purpose: suggestions are only for assigning, not for rescheduling (a reschedule needs a
reason and frees the current visit — the manual form handles it); the SLA margin is clock minutes
between the visit end and the deadline, not working hours; a paused SLA counts as "no running
deadline"; the search does not look past 7 days (the card area says so when nothing fits).

**How to verify.** Automated: `backend/tests/test_slot_finder.py` (pure: a slot in a vacation is
not offered and the touching one right after it is; a slot in the customer window ranks above an
earlier one; a slot overlapping a visit is excluded, touching ones are kept; SLA, load, one per
technician, past starts) and `backend/tests/test_slot_suggestions_api.py` (real database: only
qualified technicians, a technician on vacation is not suggested, the window wins and a booked
visit is avoided, the first suggestion is accepted by `POST /assignment` with 201, 403/404/409).
Web: `SlotSuggestions.test.tsx` (3 cards with the explanation, Assign sends the normal assign body,
409 → message + recomputed list). By hand: see `docs/VERIFICATION.md`, phase 10a.

### Reports page
`/reports` (dispatcher/admin) shows the four report endpoints with one set of filters in the URL
(`date_from`, `date_to`, `category_id`, `property_id`, `technician_id`; `offset` pages the
utilization table on the server, 20 rows per page). Without dates the server's default period is
used (the last 14 local days) and shown. Status counts, open and overdue are the current state;
completions, charts, utilization and amounts are for the period — the page says so. Charts
(Recharts): new vs completed per day (line chart, unit "requests", legend, table view) and new
requests by priority (bar chart) with the category breakdown as a table. Utilization is not capped
at 100 % and overloaded technicians are marked in text. Amounts are the server's `*_display` text
(`format_kgs`), labelled as approvals and material cost, not revenue.

### Live updates and reconnect
The SSE stream sends `ready` on every (re)connection; the web then refetches every query of the
org, so anything missed while disconnected is read again from the server. When the browser gives
up reconnecting, the web opens a new stream after 10 s. `request.changed` also refreshes the
slot suggestions and the reports.

## Web: admin workspace (phase 10b)

### One "Admin" section, for admins only
Admins keep the dispatcher workspace and get one more top menu item, "Admin" (`/admin`), with its
own sub-menu: Settings, Staff, Categories & skills, Inventory, Maintenance plans, Audit. SLA
reports stay on `/reports`, shared with dispatchers. Other roles do not see the menu item and an
`/admin/...` URL shows "No access" without loading anything. That is only a convenience: every
admin endpoint answers 403 to other roles on the server.

Dispatchers may create maintenance plans and read stock through the API (PM-01, INV-01), but the
web screens for both live in the admin section, so the dispatcher menu stays focused on the daily
queue. This can be opened up later without server changes.

### Warning before the SLA calendar changes
Saving working hours, changing the time zone, and adding or removing a holiday all recalculate the
SLA deadlines of every open request on the server (ORG-02). The web asks first: "SLA deadlines of
all open requests will be recalculated with the new calendar. Requests may become at risk or
overdue." After saving, request lists and the overdue queue are fetched again; a time zone change
also reloads `/me`, so the header and every date use the new zone.

### Errors at the field
A 422 field error is shown under the field it belongs to (by `loc`), and so are the 409 conflicts
that clearly belong to one field: a taken item code, skill or category name, an existing holiday
date, an existing member or account email, and "last admin" next to the role control. Other errors
are shown above the form's buttons. Dangerous or far-reaching actions are confirmed: disabling a
member, stopping new jobs for a technician, deactivating a skill, category or item, removing a
holiday or time off, disabling a plan, and "Generate now".

### Disabling instead of deleting
The admin screens never delete referenced data. Members, technicians, skills, categories, items and
plans are disabled (`is_active=false`); history, requests and audit rows stay. Only holidays and
time-off periods can be removed, and the server keeps both changes in the audit log.

### Restocks are not idempotent by key
`POST /inventory/items/{id}/restocks` has no client command id (API-03 makes it mandatory only for
notes, attachments and material usage). The web guards against double submission instead: the
button is disabled while the request is in flight, and the dialog closes only after the server
answered.

### Audit filter values come from the server
`GET /audit-events` filters by an exact action name. So that an admin does not have to guess names
like `member.role_changed`, `GET /audit-events/facets` (admin only) returns the distinct actions
and object types that exist in this organization's feed. The filters (who, action, object type,
date range) and the page are kept in the URL; a "To" date before "From" is shown as an error
without calling the server.

### Customers for a property
The customer picker on the property page lists the active members with role CUSTOMER
(`GET /admin/members?role=CUSTOMER&is_active=true`, first 100). "No customer" unlinks
(`customer_membership_id: null`). If the current customer was disabled meanwhile, the picker shows
"Disabled or former customer" instead of hiding the link. The server checks the role again.

## Android: technician app online (phase 11)

### Only technician memberships open in the app
The app is the technician's tool (MOB-01). After sign-in it opens the organization directly when the
user is a technician in exactly one; with several, a picker is shown; memberships with other roles
are listed as "not available in this app"; an account without any technician membership sees an
explanation and can only sign out. The last chosen organization is remembered on the device. The
server still checks the role on every call (`X-Org-Id` + membership).

### The completion photo check uses the server's own verdict
"A photo of this visit" depends on when the current assignment was created, which the request
detail did not expose. Instead of copying the rule into Dart, `GET /requests/{id}` now returns
`current_assignment.has_completion_photo`, computed by the same function the server runs on
`COMPLETED` (`services/files.has_completion_photo`). The completion screen requires it and a final
note of at least 20 characters (after trimming) before sending; a 422 from the server is still shown
if the state changed meanwhile.

### Start is explained, not just hidden
The server leaves "start" out of `allowed_actions` while the current estimate waits for approval or
was rejected. The job screen then shows "Start is locked: estimate vN is waiting for the customer's
approval" (or "rejected …"). If a start is refused anyway (`409 ESTIMATE_NOT_APPROVED`, a race), the
same explanation is shown and the job is fetched again.

### Availability is read-only on the phone
Weekly availability and time off are edited by an admin (`/admin/technicians/…`, web). The profile
shows "My week" from `GET /schedule?view=week`: working hours per day, time off and visits.

### Failures are never shown as success
Every action waits for the server's answer; success messages appear only after a 2xx. A failed
action opens a dialog with the server's reason and the request ID. After `STATUS_CHANGED`,
`ILLEGAL_TRANSITION`, `NOT_ASSIGNED_TECHNICIAN`, `ESTIMATE_NOT_APPROVED` and
`REQUEST_NOT_IN_PROGRESS` the job is fetched again. Any 401 on a call that carried the token (expired,
revoked, disabled account) deletes the token, closes all screens and shows the login screen with the
reason. If the server cannot be reached at app start, the token is kept and "Try again" is offered
(phase 12: with a saved profile the app opens offline instead, see below).

### One client command id per user action
A note, a work photo and a write-off each get a UUID when the user sends them. Retrying after a
network error or a 5xx re-sends the same id, so the server stores the action once (API-03). Editing
the note text or switching its visibility creates a new id. Phase 12 keeps notes and photos in the
outbox with that id (see "Android: offline mode").

### Live updates on the phone
The app does not hold an SSE connection in phase 11. Lists and details are fetched when a screen
opens, after every action and on pull-to-refresh; the notifications tab reloads when it is opened.

## Android: offline mode (phase 12)

### Cache and outbox belong to one user in one organization
Every cache row and outbox entry carries the owner `user_id:organization_id`. Another account or
another organization on the same phone never sees them. The cache stores the server's raw JSON
(first page of each job list filter, every job the technician opened) and the same parsers read
it, so an offline screen shows exactly what the server last said. A job that was never opened is
not shown offline ("Could not load"), and a 403/404 for a job deletes its cached copy.

### Signing out deletes the cached jobs, not the outbox
Cached jobs contain customer names, addresses and access notes, so they are deleted on sign-out.
Unsent notes and photos are drafts the technician has not decided about (MOB-07): they stay on the
phone and are sent after the same user signs in again to the same organization. The sign-out
dialog says how many entries are unsent.

### Everything goes through the outbox, online too
A note or work photo is first written to the outbox (row in SQLite, photo as a file in the app's
private folder; Android cannot read large BLOBs reliably), then sent right away if the server is
reachable. One path for online and offline keeps the order inside a job the same and means a
killed app never loses a note. The outbox id **is** the `client_command_id` for the entry's whole
life, so every replay is judged by the server's idempotency (API-03).

### Online means "the API answers", not "Wi-Fi is on"
`connectivity_plus` says whether any interface is up; the app is online only when
`GET /health/ready` also answers. Any real call that cannot reach the server switches to offline;
while offline the API is probed every 15 seconds and on the banner's "Check" button. Going back
online starts a sync; so do app start and "Sync now".

### What the server's refusal means for a queued entry
- network error or timeout → stays PENDING, the sync stops (the rest waits for the connection);
- 401 → stays PENDING; the session ends as usual and the entry is sent after sign-in;
- 5xx / 429 → FAILED, sent again on the next sync;
- 403 / 404 / 409 / 422 → CONFLICT with a reason in words ("You are no longer assigned…",
  "no longer available to you…", "closed or canceled…", "only while the work is in progress…").
  A conflict is never retried or deleted automatically. The technician chooses: **Retry** (same
  id), **Edit** (notes; new id because the content changed, same place in the queue) or
  **Delete** (with confirmation).

### Order inside a job
Entries are sent in the order they were made. If an entry of a job is in CONFLICT or FAILED, the
later entries of that job wait; other jobs are synced independently.

### What is allowed offline
Notes, if the cached job allows `add_note`; work photos, if the cached status is IN_PROGRESS or
BLOCKED (the server's rule). Accept, decline, start, block/resume, complete and material write-off
are disabled with an explanation: the server decides them at that moment (estimate approval,
stock, the current status), so queuing them could only produce surprises. A photo waiting in the
outbox does not count for completion; the completion check uses only what the server received.

### Offline app start
If the token is saved and the server cannot be reached, the app opens with the last `/me` the
server confirmed (kept in shared preferences; names and memberships only). This grants nothing:
every command still goes to the server, and its 401 ends the session. Without a saved profile
the phase 11 behaviour stays ("Cannot reach the server" + "Try again").

## Fixes from the manual check (2026-11-14)

### Last visit of a finished request
`RequestDetail.last_visit` is the latest visit with status COMPLETED (by end time), given only
when there is no active visit. A completed or closed request therefore shows who came and when,
for the customer, the staff and the technician. Declined, unassigned or canceled visits are not
shown as "the last visit": nobody did the work there.

### The customer sees priority and category changes, not the reason
The SLA deadline the customer sees depends on the priority, so a change must be explained in their
history: `PRIORITY_CHANGED` "Priority changed: Normal → High" and `CATEGORY_CHANGED`. The
dispatcher's reason is internal (it may be about the customer) and is never sent to the customer;
staff see one `TRIAGE_UPDATED` entry with both changes and the reason. Duplicate marks stay
internal.

### Default start of a new visit
The visit form starts at, in this order: the current visit (reschedule), the customer's preferred
start if it is still ahead, otherwise the server's `default_visit_start`: the first moment from now
that is inside the org's working hours (weekends and holidays skipped), on a 30-minute grid of the
org time zone, with room for the whole default visit length inside the same working interval (if
no interval is long enough, the first aligned working moment). It is computed on the server from
the same calendar as the SLA (`domain/sla.py`), so web and server never disagree. It is only a
suggestion; every rule is checked again on assignment.

### Date and time fields
All date fields use one format in every browser: `dd.mm.yy` (day first, always) and 24-hour
`HH:MM`, typed with automatic dots/colon or picked in a pop-up calendar (Monday first). Allowed
years: the previous year to two years ahead; a reason for a wider range has not come up (holidays,
time off, visits and report periods are all near "now"). Text that is incomplete or not a real
date is shown as an error and keeps the form from being sent; it is never silently replaced or
dropped. Values sent to the API are unchanged (ISO dates, UTC instants).

### Android look
The app uses the web colors (primary, status colors, light and dark, following the phone setting).
Status, priority and SLA are chips with an icon and a text, so color is never the only signal; all
chip colors have a contrast of at least 4.5:1 (checked by a test). The next step of a job
(Accept, Start work, Resume, Complete) is a large button at the bottom of the screen; Decline,
Blocked, notes, photos and materials are in the Actions card.

### Demo notifications
The seed creates 2–3 notifications for every demo membership (customers, dispatchers, admins,
technicians, the multi-org user in both orgs), linked only to requests that member may open. They
are ordinary rows (no special flag beyond `payload.seed`), so the bell, the unread counter and
"mark as read" work on them like on live ones.
