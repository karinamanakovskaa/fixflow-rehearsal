# Demo environment

Everything needed to run FixFlow locally with realistic data, record the demo video and
reproduce the race checks. All data is fictional. **All seeded accounts share the DEMO-ONLY
password `demo-pass-2026`** - it exists only in the local demo database and must never be
used anywhere else.

## Commands (SEED-05)

Run from the project folder (`karina-manakovskaia/`) in Git Bash, PowerShell or a Linux shell.

| Goal | Command |
|---|---|
| Clean database (deletes the local volumes `pgdata` and `uploads`) | `docker compose down -v` |
| Start db, backend, web; wait until healthy | `docker compose up --build -d --wait` |
| Migrations (the backend also runs them on every start) | `docker compose exec backend uv run alembic upgrade head` |
| Load the demo data (safe to repeat, never duplicates) | `docker compose exec backend uv run python -m app.cli seed` |
| Readiness (DB reachable, migrations applied) | `curl http://localhost:8000/api/v1/health/ready` |
| **DESTRUCTIVE** reset of the local demo: empty every table and the uploads, then seed again | `docker compose exec backend uv run python -m app.cli reset-demo --yes` |
| SLA escalation scan | `docker compose exec backend uv run python -m app.cli sla-scan` |
| Generate due preventive maintenance | `docker compose exec backend uv run python -m app.cli pm-generate` |
| Smoke test of the running system | `./scripts/smoke.sh` |
| Race demo (parallel commands) | `./scripts/race-demo.sh` |

`reset-demo` refuses to run without `--yes` (exit code 2) and refuses any database whose host is
not `localhost`, `127.0.0.1`, `::1` or the compose service `db`, so it cannot touch a shared
or production database. Tests use a separate `*_test` database and never touch the demo data.

## Accounts

| Email | Organization | Role |
|---|---|---|
| `admin.a@demo.fixflow.local` | Ala-Too Facility Service | ADMIN |
| `dispatcher.a@demo.fixflow.local` | Ala-Too Facility Service | DISPATCHER |
| `tech.a@demo.fixflow.local` (Timur) | Ala-Too Facility Service | TECHNICIAN (Electrical, HVAC) |
| `tech.a2@` (Azamat), `tech.a3@` (Erlan, mornings Mon-Thu), `tech.a4@` (Gulnara) | Ala-Too Facility Service | TECHNICIAN |
| `customer.a@demo.fixflow.local` (Kanykei) | Ala-Too Facility Service | CUSTOMER (Tunduk Business Center, Navat Cafe) |
| `customer.a2@`, `customer.a3@` | Ala-Too Facility Service | CUSTOMER |
| `admin.b@demo.fixflow.local` | Issyk-Kul Building Care | ADMIN |
| `dispatcher.b@`, `tech.b@`, `tech.b2@`, `customer.b@`, `customer.b2@` | Issyk-Kul Building Care | as named |
| `multi@demo.fixflow.local` | both | DISPATCHER in Ala-Too, CUSTOMER in Issyk-Kul |

All emails end in `@demo.fixflow.local`.

## What the seed contains (SEED-01..04)

Reference data comes from `backend/app/seed_data.py` (written by the project owner); demo
requests from `backend/app/seeding/scenarios.py`.

- 2 organizations, 16 users, 6 technicians (one part-time, one with a vacation 17-19 Nov 2026),
  10 properties, 15 assets (one OUT_OF_SERVICE, one RETIRED), 8 categories with required
  skills, 20 stock items (EL-CB16, PL-SEAL and EV-LAMP below the reorder threshold), 3 maintenance
  plans (the weekly elevator inspection is already due), holidays (20 Nov 2026, 1 Jan 2027).
- 55 requests in every status (SUBMITTED ... CANCELED) and priority, in both organizations,
  plus the maintenance requests the real generator creates for occurrences older than a week.
  They carry the full history the API would write: status history with reasons, visits,
  estimate versions (APPROVED, REJECTED -> SUPERSEDED -> APPROVED, AWAITING_APPROVAL, DRAFT),
  stock write-offs, public and internal notes, real PNG photos, customer ratings, asset
  history, SLA events and audit entries.
- SLA: open requests are ON_TRACK, AT_RISK and OVERDUE (overdue ones are escalated once);
  finished ones have frozen results, including late ones.
- Ids are deterministic (uuid5 of a seed key). Running the seed again inserts nothing;
  a request that already exists is skipped as a whole.

### Dates

Request dates are **relative to the moment the seed runs** (e.g. "created 3 working days ago",
"visit tomorrow"), computed with the org calendar, so the data looks current on any day.
Dates written in `seed_data.py` are absolute: the holiday on 20 Nov 2026, the vacation
17-19 Nov 2026 and the first dates of the maintenance plans. Before recording the video run
`reset-demo --yes` on the same day, so "today" really is today.

## Requests for the demo video (Ala-Too Facility Service)

Every step below works in the web app (`http://localhost:3000`) and the Android app (phase 12:
online and offline); the API (`http://localhost:8000/docs`, see `docs/API.md`) works too.

| What to show | Request (title) | State after the seed | Who acts |
|---|---|---|---|
| Assign a technician | **Sockets in the meeting room have no power** (Tunduk Business Center) | TRIAGED, no visit; Timur (tech.a) has the skills | `dispatcher.a`: open it, look at candidates, assign Timur |
| Conflict on assignment | **Corridor lights flicker on the second floor** (Sunrise Private School) | TRIAGED; its preferred window is exactly the time of Timur's visit for "Classroom 7 light switch is sparking" | `dispatcher.a`: assign Timur in the preferred window -> `409 ASSIGNMENT_CONFLICT`; another technician or time works |
| Technician's day in the app | **Conference room AC blows warm air** | SCHEDULED for Timur **today** (the next full hour, at least 30 minutes ahead, within 09:00-18:00; 16:00 if it is later) | `tech.a`: accept -> start -> note/photo -> complete |
| Customer approves an estimate | **Kitchen water heater does not heat** (Navat Cafe) | ACCEPTED, estimate v1 AWAITING_APPROVAL (heating element + 2 h labor); SLA paused | `customer.a`: approve or reject; the technician cannot start before approval |
| Overdue queue | e.g. **Breaker trips every hour in the server room** (HIGH) | SUBMITTED, OVERDUE, escalated | `dispatcher.a`: SLA / overdue view |
| Preventive maintenance | Issyk-Kul: **Weekly passenger elevator inspection** | the newest occurrences are due | `admin.b` or CLI `pm-generate` |

Seed keys of these requests (used by tests and in `scenarios.py`): `video-triaged`,
`a-conflict-candidate` / `a-conflict-visit`, `video-tech-today`, `video-estimate`,
`a-submitted-overdue`.

## Testing concurrency and offline replay without external services (SEED-06)

`./scripts/race-demo.sh [--parallel N]` (default 8) runs against the running stack and needs
nothing but Python (standard library; the script finds `python3`, `python` or `uv`):

1. N parallel assignments of one technician to one slot -> exactly one `201`, all others
   `409 ASSIGNMENT_CONFLICT`;
2. more parallel write-offs than items in stock (a temporary item, deactivated afterwards) ->
   exactly `stock` succeed, the rest `409 INSUFFICIENT_STOCK`, stock ends at 0;
3. one note sent N times in parallel with one `client_command_id` (an offline outbox
   replay) -> one note; the same id with other text -> `409 IDEMPOTENCY_KEY_REUSED`.

It creates requests titled "Race demo ..." in Ala-Too each run; `reset-demo --yes` removes
them. Section 3 is the server side of the Android offline outbox: the emulator reaches the API
at `http://10.0.2.2:8000`, a USB phone after `adb reverse tcp:8000 tcp:8000` at
`http://localhost:8000`, and its replays are judged by the same idempotency rules.

## Offline scenarios (Android, E2E-04, E2E-05)

Preparation (once, before recording):

```bash
docker compose exec backend uv run python -m app.cli reset-demo --yes   # DESTRUCTIVE, local only
cd mobile && flutter build apk --debug
adb install -r build/app/outputs/flutter-apk/app-debug.apk
```

Sign in on the emulator as `tech.a@demo.fixflow.local` / `demo-pass-2026`. On the web
(`http://localhost:3000`) sign in as `dispatcher.a@demo.fixflow.local` in another window.

"Airplane mode" on the emulator: swipe down → airplane icon, or from the host:

```bash
adb shell cmd connectivity airplane-mode enable    # offline
adb shell cmd connectivity airplane-mode disable   # back online
```

Restart of the app (a real new process):

```bash
adb shell am force-stop kg.fixflow.fixflow_technician
adb shell monkey -p kg.fixflow.fixflow_technician -c android.intent.category.LAUNCHER 1
```

### A. Offline note + photo, restart, sync (E2E-04)

1. On the phone, open **Conference room AC blows warm air** (SCHEDULED for Timur today):
   **Accept** → **Start work** (online). The job is now on the phone.
2. Turn airplane mode on. At the bottom: the **Offline** banner. The job screen shows that
   accept/status/complete/"Use material" are disabled, and why.
3. **Add note** → type "Checked the outdoor unit, the fan is dead." → **Save offline**. The
   message says it is saved on the phone. **Add work photo** → gallery → the same message.
4. The cloud icon at the top shows **2**. Open it (**Pending sync**): both entries, "Queued at
   …", "Waiting to be sent".
5. Force-stop the app and start it again (still offline). It opens without the server: the
   list says "Offline copy · updated at …", Pending sync still shows **2**.
6. Turn airplane mode off. Within a few seconds (or tap **Sync now**) the list empties:
   "Nothing waiting". The banner disappears.
7. On the web (dispatcher), open the same request: **one** note and **one** photo, not two.

### B. Reassigned while offline → conflict (E2E-05)

1. On the phone, open an open job of Timur that shows **Add note** (e.g. the job from A after
   another `reset-demo --yes`), so it is cached. Turn airplane mode on.
2. **Add note** → "Customer asked to come after 15:00." → **Save offline**.
3. On the web, the dispatcher opens the same request → **Remove assignment** → reason
   "Technician is sick" → confirm. (Or assign it to another technician.)
4. Turn airplane mode off on the phone. The sync sends the note; the server answers 404 (the
   job is no longer visible to Timur). The cloud icon turns red.
5. Open **Pending sync**: the card is red, "Conflict: needs your decision", with the reason
   "This job is no longer available to you: it was reassigned to someone else, unassigned or
   removed." The text of the note is still there.
6. Show the choices: **Retry** (sends the same command again → still refused, still kept),
   **Edit**, **Delete** → "Delete this note?" → **Keep** (nothing happens) / **Delete** (gone).
7. On the web: the request has **no** note from Timur — nothing was published silently.

What the automated tests cover of A and B: `mobile/test/offline_test.dart` ("E2E-04 …",
"E2E-05 …") and `mobile/test/outbox_sync_test.dart` (restart, replay, conflicts).
