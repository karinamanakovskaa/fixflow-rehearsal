# FixFlow — Karina Manakovskaia

> Demo video: _to be added_

FixFlow is a multi-tenant field-service platform: a Python API with PostgreSQL, a Next.js web app
and a Flutter Android app (technician, works offline).

## Requirements

- Docker Desktop (Compose v2+)
- For running checks on the host: [uv](https://docs.astral.sh/uv/) ≥ 0.13, [Bun](https://bun.sh) 1.4.x,
  Flutter stable 3.50 + Android SDK,
  Git Bash on Windows

## Quick start

```bash
cp .env.example .env            # demo-only values; adjust ports if they are busy
docker compose up --build -d    # starts db, backend (runs migrations), web
```

| What | URL |
|---|---|
| Web | http://localhost:3000 (shows the API readiness status) |
| API docs (OpenAPI) | http://localhost:8000/docs |
| Liveness | http://localhost:8000/api/v1/health/live |
| Readiness (checks the DB) | http://localhost:8000/api/v1/health/ready |

Ports are configurable in `.env`: `API_PORT` (8000), `WEB_PORT` (3000), `DB_PORT` (5432).
If you change `API_PORT`, also set `NEXT_PUBLIC_API_URL` and `CORS_ORIGINS` accordingly and rebuild `web`.

Migrations run automatically when the backend starts (`alembic upgrade head`). To run them by hand:

```bash
docker compose exec backend alembic upgrade head
```

## Android app (technician)

Requirements: Flutter stable (tested with 3.50.0 / Dart 3.14), Android SDK, an emulator or a
phone with USB debugging. The API must be running (`docker compose up -d`).

```bash
cd mobile
flutter pub get
flutter build apk --debug
# APK: mobile/build/app/outputs/flutter-apk/app-debug.apk
adb install -r build/app/outputs/flutter-apk/app-debug.apk
adb shell monkey -p kg.fixflow.fixflow_technician -c android.intent.category.LAUNCHER 1
```

API address used by the app:

| Device | Address |
|---|---|
| Android emulator (default) | `http://10.0.2.2:8000` (10.0.2.2 = the host machine) |
| USB phone | run `adb reverse tcp:8000 tcp:8000`, then use `http://localhost:8000` |
| Phone on the same Wi-Fi | `http://<computer LAN IP>:8000` (allow port 8000 in the firewall) |

The default is baked in at build time and can be changed:
`flutter build apk --debug --dart-define=API_BASE_URL=http://localhost:8000`.
It can also be changed at runtime: gear icon → **API settings** → Save. If `API_PORT` in `.env`
is not 8000, use that port instead.

Plain HTTP is allowed only in the debug build (`android/app/src/debug/AndroidManifest.xml`).
The APK contains no secrets: the only configuration is the API address.

What the app does (phase 11, online): sign in (`client: "mobile"`, Bearer token kept in Android
secure storage), choose the organization (only if you are a technician in several), list of my
jobs (Open / Done / All), job details (address, access notes, property, equipment, category,
priority, visit time in the org time zone, SLA, estimate, photos, materials, notes, history), the
actions the server offers in `allowed_actions` (accept, decline, start, blocked, resume, complete),
notes, work photos (camera or gallery), material write-off, notifications, profile with "my week"
(working hours, time off, visits), switch organization, sign out. Completing checks the final note
(≥ 20 characters) and a work photo of this visit on screen before sending; the server checks again.

Offline mode (phase 12):

- the job list (first page of each filter) and every opened job are kept in SQLite on the phone
  and shown without a network with "Offline copy · updated at …"; the app also starts offline
  with the last confirmed profile;
- notes and work photos are written to an **outbox** first (photos as files) and sent when the
  API answers again — on reconnect, on app start or with **Sync now**; each entry keeps its
  `client_command_id`, so a replay never creates a duplicate;
- **Pending sync** (cloud icon with a counter on the job list and the job screen) shows every
  unsent entry with its queue time, state and the server's reason; Retry / Edit / Delete;
- if the server refuses an entry (job reassigned, closed, access lost) it becomes a conflict
  with the reason and stays until the technician decides;
- accept, status changes, completing and material write-off are disabled offline with an
  explanation. Demo steps: [docs/DEMO.md](docs/DEMO.md#offline-scenarios-android-e2e-04-e2e-05).

**State management: Riverpod** — the one approach for the whole app:

- every piece of state is a provider (`flutter_riverpod`); screens are `ConsumerWidget`s that
  `watch` providers and show their loading / data / error state;
- `authControllerProvider` (`lib/src/auth/auth_controller.dart`) holds who is signed in and which
  organization is open; all org-scoped providers depend on it, so switching the organization or
  signing out rebuilds them and nothing of the old org stays on screen;
- data comes from repository providers (`lib/src/jobs/jobs_repository.dart`); screens only know the
  `JobsRepository` interface; `CachedJobsRepository` (`lib/src/offline/`) wraps the server API
  with the SQLite cache, and `outboxProvider` owns the queue and the sync;
- after any change the affected providers are invalidated and the canonical state is fetched again
  from the server (no optimistic "success").

## Demo data

```bash
docker compose exec backend uv run python -m app.cli seed               # safe to repeat
docker compose exec backend uv run python -m app.cli reset-demo --yes   # DESTRUCTIVE, local DB only
```

Accounts (all with the DEMO-ONLY password `demo-pass-2026`), the requests prepared for the demo
and every command: [docs/DEMO.md](docs/DEMO.md).

## Verification

```bash
./scripts/verify-all.sh
```

It starts the `db` service if needed (`docker compose up -d --wait db`), then runs:

- backend: `uv sync --frozen`, `ruff check`, `ruff format --check`, `ty check`, `pytest`
  (against a separate `fixflow_test` database; the suite refuses any DB name not ending in `_test`);
- web: `bun install --frozen-lockfile`, `lint`, `typecheck`, `test:ci`, `build`;
- mobile: `flutter pub get`, `dart format --set-exit-if-changed`, `flutter analyze`, `flutter test`,
  `flutter build apk --debug` (needs Flutter and the Android SDK on the host).

Against the running, seeded stack:

```bash
./scripts/smoke.sh       # full lifecycle to CLOSED + expected 403/404/409; exit 1 on surprises
./scripts/race-demo.sh   # parallel assignments, write-offs and offline replays
```

Recorded results: [docs/VERIFICATION.md](docs/VERIFICATION.md). Requirement status:
[docs/PROGRESS.md](docs/PROGRESS.md).

## Layout

```
backend/   FastAPI app (app/), Alembic migrations (alembic/), tests (tests/), Dockerfile
web/       Next.js app (src/), Vitest tests, Dockerfile
mobile/    Flutter Android app (lib/, test/, android/)
scripts/   verify-all.sh, smoke.sh, race-demo.sh
docs/      API, demo guide, decisions, limitations, progress tracker, verification log
compose.yaml, .env.example
```
