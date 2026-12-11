#!/usr/bin/env bash
# Build the branded tree and run the Flutter test suite (on Soul's Mac).
# Everything is also written to build-logs/test-latest.log.
#   scripts/test.sh
#
# Baseline mode: run the given tests against unpatched upstream (no branding),
# to tell our regressions from upstream's own failures. Paths are relative to
# upstream/, e.g. test/l10n/silo_strings_test.dart. Logs to
# build-logs/baseline-latest.log.
#   scripts/test.sh --baseline FILE...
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

use_homebrew() {
  if [ -x /opt/homebrew/bin/brew ]; then
    eval "$(/opt/homebrew/bin/brew shellenv)"
  fi
}

baseline() {
  use_homebrew
  if [ "$#" -eq 0 ]; then
    echo "usage: scripts/test.sh --baseline FILE...  (paths relative to upstream/)"
    return 2
  fi
  local rc=0
  (cd upstream && run flutter pub get && run flutter test "$@") || rc=1
  # pub get may rewrite upstream's tracked pubspec.lock; keep the submodule clean.
  git -C upstream checkout -- pubspec.lock 2>/dev/null || true
  return "$rc"
}

# SOULFLIX_SERVER_URL from branding/private.env (last assignment wins).
server_url() {
  local url
  url=$(sed -n 's/^[[:space:]]*SOULFLIX_SERVER_URL[[:space:]]*=[[:space:]]*//p' branding/private.env |
    tail -n 1 | sed 's/[[:space:]]*$//')
  if [ -z "$url" ]; then
    echo "branding/private.env does not set SOULFLIX_SERVER_URL" >&2
    return 1
  fi
  printf '%s' "$url"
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
  local url
  url=$(server_url) || return 1
  (cd build && run flutter pub get) || return 1

  # SOULFLIX's own tests: whatever branding/tests holds (apply_branding copies
  # it into build/test/).
  local ours=() f
  for f in branding/tests/*_test.dart; do
    [ -e "$f" ] && ours+=("test/$(basename "$f")")
  done
  # (Also keeps "${ours[@]}" non-empty, which macOS's bash 3.2 needs under set -u.)
  if [ "${#ours[@]}" -eq 0 ]; then
    echo "no SOULFLIX tests in branding/tests"
    return 1
  fi

  # Phase 1: upstream's suite without the define, so the app is unlocked and
  # behaves as upstream (its own tests keep their meaning).
  local upstream_tests=() rc=0
  while IFS= read -r f; do
    upstream_tests+=("$f")
  done < <(cd build && find test -name '*_test.dart' | LC_ALL=C sort | while IFS= read -r t; do
    skip=
    for o in "${ours[@]}"; do [ "$t" = "$o" ] && skip=1; done
    [ -z "$skip" ] && echo "$t"
  done)
  echo "== phase 1: upstream tests (${#upstream_tests[@]} files), no SOULFLIX_SERVER_URL"
  if (cd build && run flutter test "${upstream_tests[@]}"); then
    echo "== phase 1: PASS"
  else
    echo "== phase 1: FAIL"
    rc=1
  fi

  # Phase 2: SOULFLIX's tests with the server URL compiled in
  # (lib/soulflix/soulflix_lock.dart). The URL is passed but never echoed, so
  # it stays out of build-logs/.
  echo "== phase 2: SOULFLIX tests (${ours[*]}), SOULFLIX_SERVER_URL=<from branding/private.env>"
  echo "== $(date '+%Y-%m-%d %H:%M:%S') flutter test --dart-define=SOULFLIX_SERVER_URL=<hidden> ${ours[*]}"
  if (cd build && flutter test --dart-define=SOULFLIX_SERVER_URL="$url" "${ours[@]}"); then
    echo "== phase 2: PASS"
  else
    echo "== phase 2: FAIL"
    rc=1
  fi
  return "$rc"
}

if [ "${1:-}" = "--baseline" ]; then
  shift
  LOG=build-logs/baseline-latest.log
  baseline "$@" 2>&1 | tee "$LOG"
else
  main 2>&1 | tee "$LOG"
fi
status=${PIPESTATUS[0]}
if [ "$status" -eq 0 ]; then
  echo "PASS (log: $LOG)" | tee -a "$LOG"
else
  echo "FAIL (log: $LOG)" | tee -a "$LOG"
fi
exit "$status"
