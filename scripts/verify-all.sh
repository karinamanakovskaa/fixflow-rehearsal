#!/usr/bin/env bash
# Runs every verification command (spec QA-05) and stops at the first failure.
# Usage (from anywhere, in Git Bash / Linux / macOS):  ./scripts/verify-all.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

step() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }

# Load .env (if present) so ports and credentials match the compose setup.
if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

DB_PORT="${DB_PORT:-5432}"
POSTGRES_USER="${POSTGRES_USER:-fixflow}"
POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-fixflow_demo_password}"
export TEST_DATABASE_URL="${TEST_DATABASE_URL:-postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@localhost:${DB_PORT}/fixflow_test}"

step "database: start db service if needed and wait until healthy"
docker compose up -d --wait db

step "backend"
(
  cd backend
  uv sync --frozen
  uv run ruff check .
  uv run ruff format --check .
  uv run ty check .
  uv run pytest -q
)

step "web"
(
  cd web
  bun install --frozen-lockfile
  bun run lint
  bun run typecheck
  bun run test:ci
  bun run build
)

step "mobile"
(
  cd mobile
  flutter pub get
  dart format --output=none --set-exit-if-changed lib test
  flutter analyze
  flutter test
  flutter build apk --debug
  ls -l build/app/outputs/flutter-apk/app-debug.apk
)

printf '\n\033[1;32mAll checks passed.\033[0m\n'
