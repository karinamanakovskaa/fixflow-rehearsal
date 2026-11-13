# shellcheck shell=bash
# Shared by the dev scripts: find a working Python >= 3.11 (standard library only).
# Windows has a `python3` alias that only opens the Store, so every candidate is tested.
SCRIPTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPTS_DIR/.." && pwd)"

if [[ -f "$ROOT_DIR/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT_DIR/.env"
  set +a
fi

run_python() {
  local check='import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'
  if [[ -n "${PYTHON:-}" ]]; then
    "$PYTHON" "$@"
  elif python3 -c "$check" >/dev/null 2>&1; then
    python3 "$@"
  elif python -c "$check" >/dev/null 2>&1; then
    python "$@"
  elif command -v uv >/dev/null 2>&1; then
    uv run --project "$ROOT_DIR/backend" --quiet python "$@"
  else
    echo "Python 3.11+ not found: install Python or uv, or set PYTHON=..." >&2
    return 1
  fi
}
