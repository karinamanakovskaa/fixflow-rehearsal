#!/usr/bin/env bash
# Race demo (spec SEED-06): parallel assignments, stock write-offs and offline replays
# against the running, seeded stack - no external services. Exit code 0 = PostgreSQL
# picked exactly one winner in every race.
#
# Usage (Git Bash / Linux / macOS):  ./scripts/race-demo.sh [--parallel N]
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/_python.sh"
run_python "$(dirname "${BASH_SOURCE[0]}")/race_demo.py" "$@"
