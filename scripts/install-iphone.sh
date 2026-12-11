#!/usr/bin/env bash
# Put SOULFLIX on Soul's own iPhone with his FREE Apple account (Xcode "Personal Team").
#   scripts/install-iphone.sh
# Limits of a free account (Apple's, not ours): the app stops opening after 7 days until this
# is run again, only your own devices, no push notifications. The paid Apple Developer Program
# (TestFlight) removes all three. Logged to build-logs/iphone-<timestamp>.log. Works with bash 3.2.
set -euo pipefail

cd "$(dirname "$0")/.."

# Personal-team builds use their own bundle id so the real one stays free for the paid account.
SIDELOAD_BUNDLE_ID=com.hakeemharris.soulflix.dev

say() { echo "== $*"; }
die() { echo "ERROR: $*" >&2; exit 1; }

[ -x /opt/homebrew/bin/brew ] && eval "$(/opt/homebrew/bin/brew shellenv)"

server_url() { # the one value from branding/private.env; never printed
  local url
  url=$(sed -n 's/^[[:space:]]*SOULFLIX_SERVER_URL[[:space:]]*=[[:space:]]*//p' branding/private.env |
    tail -n 1 | sed 's/[[:space:]]*$//')
  [ -n "$url" ] || die "branding/private.env does not set SOULFLIX_SERVER_URL"
  printf '%s' "$url"
}

team_id() { # the Team ID (certificate OU) of the first "Apple Development" certificate
  if [ -n "${SOULFLIX_TEAM_ID:-}" ]; then printf '%s' "$SOULFLIX_TEAM_ID"; return 0; fi
  security find-certificate -a -c "Apple Development" -p 2>/dev/null |
    openssl x509 -noout -subject -nameopt multiline 2>/dev/null |
    sed -n 's/^[[:space:]]*organizationalUnitName[[:space:]]*=[[:space:]]*//p' | head -n 1
}

iphone_id() { # first connected physical iOS device id
  flutter devices --machine 2>/dev/null | python3 -c '
import json, sys
try:
    devs = json.load(sys.stdin)
except Exception:
    devs = []
for d in devs:
    if d.get("targetPlatform") == "ios" and not d.get("emulator"):
        print(d["id"]); break
'
}

do_install() {
  command -v flutter >/dev/null 2>&1 || die "flutter is not on PATH (brew install --cask flutter)."
  [ -f branding/private.env ] || die "branding/private.env is missing."

  local url team dev
  url=$(server_url) || die "no SOULFLIX_SERVER_URL; refusing to build an unlocked app."
  [ -n "$url" ] || die "SOULFLIX_SERVER_URL is empty; refusing to build an unlocked app."

  team=$(team_id || true)
  if [ -z "$team" ]; then
    cat >&2 <<'MSG'
ERROR: no "Apple Development" certificate found on this Mac. One-time fix:
  1. Open Xcode > Settings > Accounts, select your Apple ID, click "Manage Certificates..."
  2. Click "+" > "Apple Development", then Done.
  3. Run this script again.
MSG
    exit 1
  fi
  say "signing team $team (free Personal Team is fine)"

  dev=$(iphone_id || true)
  if [ -z "$dev" ]; then
    cat >&2 <<'MSG'
ERROR: no iPhone found. Plug the iPhone into the Mac with a cable, unlock it, tap "Trust This
Computer" if asked, and turn on Settings > Privacy & Security > Developer Mode (the iPhone
restarts). Then run this script again.
MSG
    exit 1
  fi
  say "iPhone $dev"

  if [ -x .venv/bin/python3 ]; then . .venv/bin/activate; fi
  say "apply_branding"
  python3 scripts/apply_branding.py || die "apply_branding failed."

  # Upstream's hook for sideloaded builds: overrides team, bundle id and entitlements
  # (push/CarPlay/multicast are not allowed on a free team). build/ is gitignored.
  cat > build/ios/Flutter/Local.xcconfig <<XC
MOONFIN_BUNDLE_IDENTIFIER = $SIDELOAD_BUNDLE_ID
MOONFIN_BUNDLE_DISPLAY_NAME = SOULFLIX
MOONFIN_DEVELOPMENT_TEAM = $team
MOONFIN_ENTITLEMENTS = Runner/RunnerSideload.entitlements
XC

  say "flutter build ios --release (first time: 10-20 minutes)"
  (cd build && flutter build ios --release \
    --dart-define=SOULFLIX_SERVER_URL="$url") || die "the iPhone build failed; see the log above."

  say "installing on the iPhone"
  (cd build && flutter install --release -d "$dev") || die "install failed; see the log above."

  cat <<'DONE'
== DONE. First time only, on the iPhone:
   Settings > General > VPN & Device Management > tap your Apple ID under "Developer App" > Trust.
   Then open SOULFLIX. It keeps working for 7 days; run this script again to renew it.
DONE
}

mkdir -p build-logs
log="build-logs/iphone-$(date +%Y%m%d-%H%M%S).log"
set +e
( set -e; do_install ) 2>&1 | tee "$log"
status=${PIPESTATUS[0]}
set -e
if [ "$status" -eq 0 ]; then echo "PASS (log: $log)"; else echo "FAIL (log: $log)"; fi
exit "$status"
