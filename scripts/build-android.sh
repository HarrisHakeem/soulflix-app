#!/usr/bin/env bash
# Build the signed SOULFLIX Android APK (Fire TV, Google TV, phones) on Soul's Mac.
#   scripts/build-android.sh --setup     one time: install the Android tools, make the signing key
#   scripts/build-android.sh             build dist/soulflix.apk + dist/version.json
#   scripts/build-android.sh --publish   build, then publish a GitHub release (HarrisHakeem/soulflix-app)
# Everything is logged to build-logs/android-<timestamp>.log.
# Works with macOS's bash 3.2.
set -euo pipefail

cd "$(dirname "$0")/.."
REPO_ROOT=$(pwd)

GITHUB_REPO=HarrisHakeem/soulflix-app
DEFAULT_UPDATE_URL=https://github.com/HarrisHakeem/soulflix-app/releases/latest/download/version.json
FLAVOR=mobile
SIGN_DIR="$HOME/Documents/SOULFLIX App/signing"
KEYSTORE="$SIGN_DIR/soulflix-release.jks"
KEYPROPS="$SIGN_DIR/keystore.properties"
ANDROID_STUDIO_JBR="/Applications/Android Studio.app/Contents/jbr/Contents/Home"
# From upstream/android/app/build.gradle.kts (compileSdk = 36); build-tools match.
SDK_PLATFORM="platforms;android-36"
SDK_BUILD_TOOLS="build-tools;36.0.0"

MODE=build
PUBLISH=0

usage() {
  cat <<'USAGE'
usage: scripts/build-android.sh [--setup | --publish | --help]
  (no flag)  build dist/soulflix.apk and dist/version.json
  --setup    one time: install JDK + Android SDK (brew/sdkmanager), accept licenses, create the signing key
  --publish  after a successful build, create the GitHub release (refuses if the tag exists)
USAGE
}

for arg in "$@"; do
  case "$arg" in
    --setup) MODE=setup ;;
    --publish) PUBLISH=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown option: $arg" >&2; usage >&2; exit 2 ;;
  esac
done

use_homebrew() {
  if [ -x /opt/homebrew/bin/brew ]; then
    eval "$(/opt/homebrew/bin/brew shellenv)"
  fi
}

say() { echo "== $*"; }
die() { echo "ERROR: $*" >&2; exit 1; }

# ---------- JDK ----------
java_major() { # $1 = path to a java binary; prints the major version or nothing
  local v
  v=$("$1" -version 2>&1 | sed -n 's/.*version "\([0-9][0-9]*\)\(\.\([0-9][0-9]*\)\)\{0,1\}.*/\1 \3/p' | head -n 1) || return 0
  [ -n "$v" ] || return 0
  set -- $v
  if [ "$1" = "1" ]; then echo "${2:-1}"; else echo "$1"; fi
}

# Sets JAVA_HOME to a JDK 17-21 if one can be found (newer ones can trip Gradle/Kotlin). Returns 1 otherwise.
find_jdk() {
  local home major cand
  for cand in "${JAVA_HOME:-}" "$ANDROID_STUDIO_JBR" \
              "$(/usr/libexec/java_home -v 17+ 2>/dev/null || true)" \
              /Library/Java/JavaVirtualMachines/zulu-17.jdk/Contents/Home \
              /opt/homebrew/opt/openjdk@17; do
    home=$cand
    [ -n "$home" ] && [ -x "$home/bin/java" ] || continue
    major=$(java_major "$home/bin/java")
    if [ -n "$major" ] && [ "$major" -ge 17 ] && [ "$major" -le 21 ] 2>/dev/null; then
      export JAVA_HOME=$home
      export PATH="$JAVA_HOME/bin:$PATH"
      return 0
    fi
  done
  return 1
}

# ---------- Android SDK ----------
find_sdk() { # prints the SDK path, or nothing
  local c
  for c in "${ANDROID_HOME:-}" "${ANDROID_SDK_ROOT:-}" "$HOME/Library/Android/sdk"; do
    if [ -n "$c" ] && [ -d "$c/platform-tools" -o -d "$c/build-tools" ]; then
      echo "$c"; return 0
    fi
  done
  return 0
}

latest_build_tools() { # $1 = sdk
  ls "$1/build-tools" 2>/dev/null | LC_ALL=C sort -t. -k1,1n -k2,2n -k3,3n | tail -n 1
}

# ---------- signing key ----------
random_password() { # 24 random letters/digits
  local p=""
  while [ "${#p}" -lt 24 ]; do
    p="$p$(openssl rand -base64 48 | tr -dc 'A-Za-z0-9')"
  done
  printf '%s' "${p:0:24}"
}

ensure_signing_key() {
  if [ -e "$KEYSTORE" ]; then
    if [ ! -f "$KEYPROPS" ]; then
      die "the signing key exists ($KEYSTORE) but keystore.properties is missing. I will not touch the key; restore keystore.properties from your backup."
    fi
    echo "Signing key found: $KEYSTORE"
    return 0
  fi
  command -v keytool >/dev/null 2>&1 || die "keytool not found (needs a JDK); run: scripts/build-android.sh --setup"
  [ ! -e "$KEYPROPS" ] || die "$KEYPROPS exists without a key; move it aside first (I never overwrite signing files)."
  mkdir -p "$SIGN_DIR"
  chmod 700 "$SIGN_DIR"
  # Make both files under temporary names, check keytool, then move them into place,
  # so an error or Ctrl-C never leaves a key without its password.
  local tmp_key="$SIGN_DIR/.soulflix-release.jks.tmp.$$"
  local tmp_props="$SIGN_DIR/.keystore.properties.tmp.$$"
  rm -f "$tmp_key" "$tmp_props"
  trap 'rm -f "$tmp_key" "$tmp_props"; exit 130' INT TERM
  local SOULFLIX_STORE_PW
  SOULFLIX_STORE_PW=$(random_password) || { rm -f "$tmp_key" "$tmp_props"; die "could not generate a password"; }
  export SOULFLIX_STORE_PW
  if ! keytool -genkeypair -keystore "$tmp_key" -storetype PKCS12 \
    -alias soulflix -keyalg RSA -keysize 4096 -validity 10000 \
    -dname "CN=SOULFLIX, O=Hakeem Harris, L=Atlanta, ST=GA, C=US" \
    -storepass:env SOULFLIX_STORE_PW -keypass:env SOULFLIX_STORE_PW >/dev/null; then
    unset SOULFLIX_STORE_PW
    rm -f "$tmp_key" "$tmp_props"
    die "keytool failed; no signing key was created."
  fi
  [ -s "$tmp_key" ] || { unset SOULFLIX_STORE_PW; rm -f "$tmp_key" "$tmp_props"; die "keytool produced no key file."; }
  if ! (
    umask 077
    {
      echo "storePassword=$SOULFLIX_STORE_PW"
      echo "keyPassword=$SOULFLIX_STORE_PW"
      echo "keyAlias=soulflix"
      echo "storeType=PKCS12"
    } > "$tmp_props"
  ); then
    unset SOULFLIX_STORE_PW
    rm -f "$tmp_key" "$tmp_props"
    die "could not write keystore.properties; no signing key was created."
  fi
  unset SOULFLIX_STORE_PW
  chmod 600 "$tmp_key" "$tmp_props"
  mv "$tmp_props" "$KEYPROPS" && mv "$tmp_key" "$KEYSTORE" || { rm -f "$tmp_key" "$tmp_props"; die "could not move the new key into place."; }
  trap - INT TERM
  cat <<WARN

################################################################
#  NEW SIGNING KEY CREATED - BACK IT UP NOW (one-time notice)  #
################################################################
  Folder: $SIGN_DIR
  Files:  soulflix-release.jks, keystore.properties

  Copy that whole folder somewhere safe (iCloud Drive, a USB stick, a password manager).
  If it is lost, every family device must UNINSTALL and reinstall SOULFLIX
  before it can accept a future update. The password is stored only in keystore.properties.
################################################################

WARN
}

# ---------- setup ----------
do_setup() {
  use_homebrew
  command -v brew >/dev/null 2>&1 || die "Homebrew not found. Install it from https://brew.sh first."
  command -v flutter >/dev/null 2>&1 || die "flutter not found on PATH (see docs/toolchain.md)."

  if ! find_jdk; then
    say "Installing JDK 17: brew install --cask zulu@17"
    brew install --cask zulu@17
    find_jdk || die "JDK 17 still not found after install. Open a new Terminal and re-run --setup."
  fi
  echo "JDK: $JAVA_HOME"

  local sdk
  sdk=$(find_sdk)
  if [ -z "$sdk" ]; then
    sdk="$HOME/Library/Android/sdk"
    mkdir -p "$sdk"
  fi
  if ! command -v sdkmanager >/dev/null 2>&1 && [ ! -x "$sdk/cmdline-tools/latest/bin/sdkmanager" ]; then
    say "Installing Android command-line tools: brew install --cask android-commandlinetools"
    brew install --cask android-commandlinetools
  fi
  local sdkmanager
  sdkmanager=$(command -v sdkmanager || echo "$sdk/cmdline-tools/latest/bin/sdkmanager")
  say "Installing SDK packages into $sdk"
  "$sdkmanager" --sdk_root="$sdk" "platform-tools" "$SDK_PLATFORM" "$SDK_BUILD_TOOLS" "ndk;28.2.13676358" "cmake;3.22.1"
  say "flutter config --android-sdk $sdk"
  flutter config --android-sdk "$sdk"
  say "Accepting Android licenses (interactive: answer y to each)"
  flutter doctor --android-licenses || true
  ensure_signing_key
  say "Setup done. Next: scripts/build-android.sh"
}

# ---------- build ----------
server_url() { # the one value from branding/private.env; never printed
  local url
  url=$(sed -n 's/^[[:space:]]*SOULFLIX_SERVER_URL[[:space:]]*=[[:space:]]*//p' branding/private.env |
    tail -n 1 | sed 's/[[:space:]]*$//')
  [ -n "$url" ] || die "branding/private.env does not set SOULFLIX_SERVER_URL"
  printf '%s' "$url"
}

setup_python() {
  if [ ! -x .venv/bin/python3 ]; then
    python3 -m venv .venv
  fi
  # shellcheck disable=SC1091
  . .venv/bin/activate
  local stamp=.venv/.requirements-dev.sha want
  want=$(shasum -a 256 requirements-dev.txt 2>/dev/null || sha256sum requirements-dev.txt)
  if [ ! -f "$stamp" ] || [ "$(cat "$stamp")" != "$want" ]; then
    pip install -q -r requirements-dev.txt
    echo "$want" > "$stamp"
  fi
}

check_prereqs() {
  local missing=0
  use_homebrew
  if ! command -v flutter >/dev/null 2>&1; then
    echo "MISSING flutter: not on PATH. See docs/toolchain.md (brew install --cask flutter)."
    missing=1
  fi
  if ! find_jdk; then
    echo "MISSING JDK 17+. Fix: brew install --cask zulu@17"
    echo "   (or install Android Studio; its bundled JDK at \"$ANDROID_STUDIO_JBR\" is used automatically)"
    missing=1
  fi
  SDK=$(find_sdk)
  if [ -z "$SDK" ]; then
    echo "MISSING Android SDK (looked at ANDROID_HOME, ANDROID_SDK_ROOT, ~/Library/Android/sdk). Fix:"
    echo "   brew install --cask android-commandlinetools"
    echo "   sdkmanager \"platform-tools\" \"$SDK_PLATFORM\" \"$SDK_BUILD_TOOLS\""
    echo "   flutter config --android-sdk \"$HOME/Library/Android/sdk\""
    echo "   flutter doctor --android-licenses"
    echo "   or just run: scripts/build-android.sh --setup"
    missing=1
  elif [ ! -d "$SDK/platforms/android-36" ] || [ -z "$(latest_build_tools "$SDK")" ]; then
    echo "MISSING Android SDK packages in $SDK (need $SDK_PLATFORM and $SDK_BUILD_TOOLS). Fix:"
    echo "   scripts/build-android.sh --setup"
    missing=1
  else
    export ANDROID_HOME=$SDK
    export ANDROID_SDK_ROOT=$SDK
  fi
  command -v openssl >/dev/null 2>&1 || { echo "MISSING openssl"; missing=1; }
  [ -f branding/private.env ] || {
    echo "MISSING branding/private.env: copy branding/private.env.example and set SOULFLIX_SERVER_URL"
    missing=1
  }
  [ "$missing" -eq 0 ] || die "fix the items above, then run again."
}

do_build() {
  # Run under `set -e` (see the bottom of the file): any failing step stops the build.
  check_prereqs
  if [ "${SOULFLIX_SKIP_PYTHON_SETUP:-}" != 1 ]; then setup_python; fi

  # The server URL first: a build without the lock would ship unlocked.
  local url update_url update_code
  url=$(server_url) || die "branding/private.env does not set SOULFLIX_SERVER_URL; refusing to build an unlocked app."
  [ -n "$url" ] || die "SOULFLIX_SERVER_URL in branding/private.env is empty; refusing to build an unlocked app."
  update_url=${SOULFLIX_UPDATE_URL:-$DEFAULT_UPDATE_URL}
  update_code=${SOULFLIX_UPDATE_CODE:-}

  say "release_check"
  python3 scripts/release_check.py || die "release_check failed: fix the placeholders above before building."

  say "apply_branding"
  python3 scripts/apply_branding.py || die "apply_branding failed."

  ensure_signing_key
  # The keystore goes into the (gitignored) build/ tree where upstream's gradle expects it.
  cp "$KEYSTORE" build/android/app/release.keystore || die "could not copy the keystore into build/."
  cp "$KEYPROPS" build/android/keystore.properties || die "could not copy keystore.properties into build/."
  chmod 600 build/android/app/release.keystore build/android/keystore.properties

  # Remove anything left by an earlier build so a failure can never publish stale output.
  rm -f dist/soulflix.apk dist/version.json
  rm -rf build/build/app/outputs/flutter-apk
  mkdir -p build-logs
  local stamp=build-logs/.android-build-start
  : > "$stamp"

  say "flutter build apk --release --flavor $FLAVOR (SOULFLIX_SERVER_URL=<hidden>)"
  # Moonfin 3.1.1 pins Android Gradle Plugin 9.1.0; Flutter 3.50 asks for >= 9.1.1.
  # Upstream ships with 9.1.0, so skip that version gate rather than patch Gradle.
  (cd build && flutter build apk --release --flavor mobile \
    --android-skip-build-dependency-validation \
    --dart-define=SOULFLIX_SERVER_URL="$url" \
    --dart-define=DISTRIBUTION_CHANNEL=apk \
    --dart-define=SOULFLIX_UPDATE_URL="$update_url" \
    --dart-define=SOULFLIX_UPDATE_CODE="$update_code") || die "flutter build failed; see the log above."

  local built=build/build/app/outputs/flutter-apk/app-mobile-release.apk
  [ -f "$built" ] || built=$(find build/build/app/outputs -name '*mobile*release*.apk' 2>/dev/null | head -n 1)
  [ -n "$built" ] && [ -f "$built" ] || die "the APK was not produced; see the log above."
  [ ! "$stamp" -nt "$built" ] || die "the APK is older than this build ($built); refusing to use it."
  mkdir -p dist
  cp "$built" dist/soulflix.apk || die "could not copy the APK to dist/."
  python3 scripts/write_version_json.py build/pubspec.yaml dist/version.json || die "could not write dist/version.json."
  check_version_sync

  verify_apk
  report
  if [ "$PUBLISH" = 1 ]; then
    publish_release
  fi
}

# release/version.json (scanned by release_check) must match what was built.
check_version_sync() {
  python3 - <<'PY' || die "release/version.json does not match build/pubspec.yaml; update it (docs/build-android.md), then build again."
import json, sys
a = json.load(open("dist/version.json"))
b = json.load(open("release/version.json"))
sys.exit(0 if (a["version"], a["build"]) == (b["version"], b["build"]) else 1)
PY
}

verify_apk() {
  say "verify signature"
  local bt apksigner out
  bt=$(latest_build_tools "$SDK")
  apksigner="$SDK/build-tools/$bt/apksigner"
  [ -x "$apksigner" ] || die "apksigner not found at $apksigner"
  out=$("$apksigner" verify --print-certs dist/soulflix.apk) || die "apksigner verify FAILED"
  case "$out" in
    *"CN=SOULFLIX"*) ;;
    *) die "the APK is not signed with the SOULFLIX key (debug signing?). Check build/android/keystore.properties." ;;
  esac
  SHA256=$(printf '%s\n' "$out" | sed -n 's/.*certificate SHA-256 digest: *//p' | head -n 1)
}

report() {
  local ver build size
  ver=$(sed -n 's/.*"version":"\([^"]*\)".*/\1/p' dist/version.json)
  build=$(sed -n 's/.*"build":\([0-9]*\).*/\1/p' dist/version.json)
  VERSION=$ver
  size=$(du -h dist/soulflix.apk | cut -f1)
  say "built SOULFLIX $ver (build $build)"
  echo "   APK:    dist/soulflix.apk ($size)"
  echo "   JSON:   dist/version.json"
  echo "   SHA-256 of signing certificate: ${SHA256:-unknown}"
}

publish_release() {
  command -v gh >/dev/null 2>&1 || die "gh not found (brew install gh, then gh auth login)"
  local tag="v$VERSION" out head
  head=$(git rev-parse HEAD)
  [ -z "$(git status --porcelain --untracked-files=no)" ] || die "uncommitted changes; commit them before publishing."
  [ -n "$(git branch -r --contains "$head" 2>/dev/null)" ] || die "commit ${head:0:9} is not pushed; push it first so the tag matches the built source."
  if out=$(gh release view "$tag" --repo "$GITHUB_REPO" 2>&1); then
    die "release $tag already exists on $GITHUB_REPO. Bump the version first (docs/build-android.md)."
  fi
  case "$out" in
    *"not found"*|*"Not Found"*) ;;
    *) die "could not check for an existing $tag release (is gh signed in?): $out" ;;
  esac
  say "publishing $tag to $GITHUB_REPO"
  gh release create "$tag" dist/soulflix.apk dist/version.json \
    --repo "$GITHUB_REPO" --target "$head" \
    --title "SOULFLIX $VERSION" \
    --notes "SOULFLIX $VERSION for Fire TV, Google TV and Android. SHA-256 of the signing certificate: ${SHA256:-unknown}"
}

if [ "$MODE" = setup ]; then
  do_setup
  exit 0
fi

mkdir -p build-logs
LOG="build-logs/android-$(date '+%Y%m%d-%H%M%S').log"
SDK=""
SHA256=""
VERSION=""
# The subshell re-enables -e: a plain `set +e` here would leak into do_build.
set +e
( set -e; do_build ) 2>&1 | tee "$LOG"
status=${PIPESTATUS[0]}
set -e
if [ "$status" -eq 0 ]; then
  echo "PASS (log: $LOG)" | tee -a "$LOG"
else
  echo "FAIL (log: $LOG)" | tee -a "$LOG"
fi
exit "$status"
