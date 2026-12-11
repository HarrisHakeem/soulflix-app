#!/usr/bin/env bash
# Build the branded tree and run the Flutter test suite (on Soul's Mac).
# Everything is also written to build-logs/test-latest.log.
#   scripts/test.sh
set -uo pipefail

cd "$(dirname "$0")/.."
mkdir -p build-logs
LOG=build-logs/test-latest.log

run() {
  echo "== $(date '+%Y-%m-%d %H:%M:%S') $*"
  "$@"
}

# Python for scripts/: a local .venv, refreshed when requirements-dev.txt changes.
setup_python() {
  if [ ! -x .venv/bin/python3 ]; then
    run python3 -m venv .venv || return 1
  fi
  # shellcheck disable=SC1091
  . .venv/bin/activate || return 1
  local stamp=.venv/.requirements-dev.sha
  local want
  want=$(shasum -a 256 requirements-dev.txt 2>/dev/null || sha256sum requirements-dev.txt)
  if [ ! -f "$stamp" ] || [ "$(cat "$stamp")" != "$want" ]; then
    run pip install -q -r requirements-dev.txt || return 1
    echo "$want" > "$stamp"
  fi
}

main() {
  # Homebrew's flutter (and friends) when this runs outside a login shell.
  if [ -x /opt/homebrew/bin/brew ]; then
    eval "$(/opt/homebrew/bin/brew shellenv)"
  fi
  setup_python || return 1
  if [ ! -f branding/private.env ]; then
    echo "branding/private.env is missing: copy branding/private.env.example and set SOULFLIX_SERVER_URL"
    return 1
  fi
  run python3 scripts/apply_branding.py || return 1
  (cd build && run flutter pub get && run flutter test) || return 1
}

main 2>&1 | tee "$LOG"
status=${PIPESTATUS[0]}
if [ "$status" -eq 0 ]; then
  echo "PASS (log: $LOG)" | tee -a "$LOG"
else
  echo "FAIL (log: $LOG)" | tee -a "$LOG"
fi
exit "$status"
