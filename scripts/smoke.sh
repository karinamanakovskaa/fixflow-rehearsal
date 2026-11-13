#!/usr/bin/env bash
# Smoke test of the running, seeded stack (spec QA-08): real HTTP requests, a full
# lifecycle up to CLOSED and the expected refusals. Exit code 0 = all as expected.
#
# Usage (Git Bash / Linux / macOS), after `docker compose up -d` and the seed:
#   ./scripts/smoke.sh
# Environment: API_BASE_URL (default http://localhost:${API_PORT:-8000}),
#              PYTHON (any Python >= 3.11; default: python3, python, or `uv run`).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/_python.sh"
run_python "$(dirname "${BASH_SOURCE[0]}")/smoke.py" "$@"
