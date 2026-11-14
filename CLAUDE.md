# FixFlow — instructions for Claude Code

## Context

- This folder is a competition submission: FixFlow, a multi-tenant field-service platform
  (Python API + PostgreSQL, Next.js web, Flutter Android). Full spec with requirement IDs
  (e.g. `LIFE-04`, `SCHED-03`): `_private/SPEC_RU.md` (Russian; original PDF next to it).
  The spec is the source of truth. If an interpretation is unclear, ask the user and record
  the decision in `docs/PRODUCT_DECISIONS.md`.
- Hard deadline: Sunday 2026-11-15 18:00 Asia/Bishkek. Working, tested and honestly documented
  beats many half-finished features.
- The user is a beginner (basic Python only). She directs and verifies the work.
  **Talk to her in Russian. Everything in the repo is English**: code, comments, API fields,
  commit messages, `docs/`, README (spec DOC-07).
- Work only inside this folder. Never create or edit files outside it. There must be no `.git`
  inside this folder: the git repository root is the parent folder.
- `_private/` is git-ignored (spec, notes, drafts). Do not edit it, except writing learning
  notes to `_private/learn/` and when the user asks.

## Layout (spec DEL-04)

```
README.md  compose.yaml  .env.example  .gitignore  .gitattributes  CLAUDE.md
backend/   pyproject.toml uv.lock alembic/ app/ tests/ Dockerfile
           app/main.py, app/api/ (routers /api/v1), app/models/, app/schemas/,
           app/services/ (business logic), app/domain/ (pure functions: lifecycle, sla,
           money, slot_finder), app/cli.py (seed, reset-demo, sla-scan, pm-generate)
web/       Next.js app (package.json, bun.lock)
mobile/    Flutter app (pubspec.yaml, pubspec.lock, lib/, test/, android/)
scripts/   verify-all.sh, smoke.sh (+ dev helpers)
docs/      ARCHITECTURE.md API.md PRODUCT_DECISIONS.md KNOWN_LIMITATIONS.md
           VERIFICATION.md AI_USAGE.md PROGRESS.md
```

Files the user writes herself — use them, do not overwrite them; if they contain an error,
tell her instead of silently fixing:
`backend/app/domain/lifecycle_rules.py`, `backend/app/domain/money.py`,
`backend/app/seed_data.py`, `_private/sla_examples.md`, `docs/AI_USAGE.md`.

## Fixed stack decisions (do not change without asking)

- **Backend**: Python 3.13, uv, FastAPI, SQLAlchemy 2.x (sync sessions, psycopg 3),
  Alembic, Pydantic v2 + pydantic-settings, argon2-cffi, Pillow, python-multipart.
  Dev: pytest, httpx, ruff, ty (pin the exact ty version — it is still 0.0.x beta).
- **DB**: PostgreSQL 17 (`postgres:17-alpine`), extension `btree_gist`.
- **Web**: Next.js 16.x (App Router), React, TypeScript strict (pin a stable version), Bun,
  TanStack Query, react-hook-form + zod, Tailwind + shadcn/ui, Recharts, Vitest +
  Testing Library + jsdom. ESLint via CLI with flat config (`next lint` was removed in Next 16).
- **Mobile**: Flutter stable, Riverpod (the single documented state approach), dio,
  sqflite (+ sqflite_common_ffi in tests), flutter_secure_storage, image_picker,
  connectivity_plus, uuid, path_provider.
- **Infra**: one `compose.yaml`, services `db`, `backend`, `web`; ports from env
  (`API_PORT`=8000, `WEB_PORT`=3000, `DB_PORT`=5432); `depends_on: condition: service_healthy`,
  healthchecks, no arbitrary sleeps; backend runs `alembic upgrade head` then
  `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2`; named volumes `pgdata`,
  `uploads`.

## Engineering rules (graders will attack exactly these)

1. **Server is the source of truth.** Every role, org, ownership and state-transition check
   happens on the server. Hidden buttons are not authorization (ROLE-04).
2. **Org isolation.** Every org-owned table has `organization_id`. Every request carries
   `X-Org-Id`; a dependency `get_org_context` verifies an active membership and role on every
   request. Composite FKs `(organization_id, <parent>_id)` → parent `UNIQUE(organization_id, id)`
   make cross-org links impossible in the DB. Resources of another org → 404 (no existence leak).
   Notifications are scoped to recipient + org.
3. **Auth.** argon2id passwords. Opaque random session tokens; DB table `sessions` stores the
   SHA-256 hash, `expires_at`, `revoked_at`. Web: httpOnly cookie (SameSite=Lax) set by the API,
   CORS allowlist from env (default `http://localhost:3000`, credentials on). Mobile:
   `Authorization: Bearer`. Unsafe methods require `X-Org-Id` (doubles as CSRF guard); login and
   logout check `Origin`. Login rate limit stored in the DB. Disabled users cannot log in; their
   sessions are revoked. Never log passwords, full tokens or secrets.
4. **Concurrency lives in the database**, never in process memory (SEC-07):
   - lifecycle transitions: `SELECT ... FOR UPDATE`, validate, update, history + audit in one
     transaction; one central transition table (`lifecycle_rules.py`); illegal transition → 409;
   - assignments: `EXCLUDE USING gist (technician_id WITH =, tstzrange(start_at, end_at, '[)') WITH &&) WHERE (is_active)`;
     IntegrityError → 409 `ASSIGNMENT_CONFLICT`;
   - inventory: `UPDATE ... SET on_hand = on_hand - :q WHERE ... AND on_hand >= :q RETURNING`
     + `CHECK (on_hand >= 0)`; no row → 409;
   - estimate decisions: conditional `UPDATE ... WHERE status = 'AWAITING_APPROVAL'`;
   - PM generation: `UNIQUE(plan_id, occurrence_date)` + `ON CONFLICT DO NOTHING`;
   - SLA escalation: one notification per request via a UNIQUE constraint.
5. **Idempotency** (API-03/04): client command IDs (`client_command_id` field or
   `Idempotency-Key` header) stored in the DB with a hash of the payload and the original
   response. Same key + same payload → original result; same key + different payload → 409.
   Mandatory for notes, attachments and material usage; also used for assignment, estimate
   decision and PM generation.
6. **Money** = integer tyiyn (`BIGINT`), currency KGS, no floats anywhere. Use `domain/money.py`.
7. **Time** = `timestamptz` in UTC; display in the org IANA timezone (default `Asia/Bishkek`).
   SLA math is pure functions in `domain/sla.py` (weekly intervals, holidays, pauses), unit-tested.
   SLA budget: HIGH 8, NORMAL 24, LOW 48 working hours; default Mon–Fri 09:00–18:00.
   Active assignment statuses: SCHEDULED, ACCEPTED, IN_PROGRESS, BLOCKED.
8. **API shape**: REST under `/api/v1`, OpenAPI at `/docs`. Errors:
   `{"error": {"code": "...", "message": "...", "details": {...}, "request_id": "..."}}`.
   401 missing/invalid/expired/revoked session · 403 same org but role not allowed ·
   404 not found or other org · 409 conflict/race/illegal transition/idempotency mismatch ·
   422 validation. Never return success when an operation failed.
   Pagination `limit` (default 20, max 100) + `offset`; response `{items, total, limit, offset}`.
9. **Files**: JPEG/PNG/WebP ≤ 10 MiB, verified with Pillow (not by extension), max dimensions,
   UUID names under `/data/uploads/<org_id>/`, served only through an authorized endpoint.
   A failed upload leaves no visible half-written record.
10. **Live updates**: SSE endpoint per org with auth; cross-worker fan-out via PostgreSQL
    `LISTEN/NOTIFY`; clients refetch canonical state on reconnect. Web query keys include the
    org id; the query cache is cleared on org switch (WEB-07).
11. **Audit**: immutable `AuditEvent` (actor, time, action, object, safe before/after) for
    transitions, admin changes, failed logins, role changes, session revocation, estimate
    decisions. Soft-delete (`is_active=false`) instead of deleting referenced data.
12. **Logs**: structured, with a `request_id` per request (also returned as `X-Request-ID`).

## Phases (track every requirement ID in docs/PROGRESS.md)

0 orientation · 1 skeleton (TECH, API-08) · 2 data model, auth, orgs (DATA, AUTH, ROLE, ORG) ·
3 assets, requests, lifecycle (ASSET, REQ, LIFE) · 4 technicians & assignments (SCHED) ·
5 estimates, inventory, notes, files, notifications, SSE (EST, INV, COMM, API-03..06) ·
6 SLA, PM, reports, audit (SLA, PM, REPORT) · 7 seed, backend tests, smoke (SEED, QA-01, QA-08) ·
8 web: shell + customer · 9 web: dispatcher · 10 web: admin, dashboard, live, original feature ·
11 mobile online · 12 mobile offline + sync conflicts · 13 docs, README, final verification.

## Definition of done for every phase

1. Run the checks of every component you touched and show the real output:
   - backend: `cd backend && uv run ruff check . && uv run ruff format --check . && uv run ty check . && uv run pytest -q`
   - web: `cd web && bun run lint && bun run typecheck && bun run test:ci && bun run build`
   - mobile: `cd mobile && dart format --output=none --set-exit-if-changed lib test && flutter analyze && flutter test`
2. Never weaken, skip or delete a test to make it pass; no empty or always-true tests (QA-06).
   If you believe a test is wrong, explain why to the user and wait.
3. Update `docs/PROGRESS.md`: `DONE` only if enforced on the server and covered by a test or a
   documented manual check; otherwise `PARTIAL`/`TODO` with a note. Never mark unfinished work done.
4. Commit with a meaningful conventional message, e.g. `feat(backend): atomic material write-off`.
5. Write `_private/learn/phase-NN.md` **in Russian for a beginner**: what was built, how one
   request flows through the code, the 3 most important places (`file:line`), which requirement
   IDs were covered, and what the user should check by hand.
6. End with a short Russian message: what was done, what is not done, what to click/run to verify.

## Useful commands

```bash
docker compose up --build -d            # start db, backend, web
docker compose logs -f backend
docker compose exec backend uv run alembic upgrade head
docker compose exec backend uv run python -m app.cli seed
docker compose exec backend uv run python -m app.cli sla-scan
docker compose exec backend uv run python -m app.cli pm-generate --as-of 2026-11-20
docker compose exec backend uv run python -m app.cli reset-demo --yes   # destructive, local only
./scripts/verify-all.sh
./scripts/smoke.sh
cd mobile && flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000
```

Tests use a real PostgreSQL via `TEST_DATABASE_URL` (a separate `*_test` database; refuse to run
if the database name does not end in `_test`). Concurrency tests use threads with separate
sessions/connections.

## Never

- Commit `.env`, secrets, `node_modules`, `.venv`, build outputs, APKs, local databases or real
  personal data. Seed data is fictional; demo passwords are marked demo-only.
- Use floats for money, in-memory locks/caches for correctness, or SQLite to test concurrency.
- Add paid or external services, production keys or closed APIs (PROD-05).
- Modify anything outside this folder.

## Windows notes

The user is likely on Windows. Shell scripts must keep LF line endings (see `.gitattributes`)
and run in Git Bash. Keep paths free of spaces. The Android emulator reaches the host API at
`http://10.0.2.2:8000`; a USB phone can use `adb reverse tcp:8000 tcp:8000` and
`http://localhost:8000`. Cleartext HTTP is allowed only in the debug build.
