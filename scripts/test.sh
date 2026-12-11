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

main() {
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
