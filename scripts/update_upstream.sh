#!/usr/bin/env bash
# Move SOULFLIX to another Moonfin-Core tag: regenerate the six patches against
# it, run the Python suite, and confirm the patches apply. Never commits.
#
#   scripts/update_upstream.sh <tag>             update for real
#   scripts/update_upstream.sh --dry-run <tag>   rehearse in a temp copy; changes nothing
#
# See docs/updating.md for the fix flow when a generator fails.
set -uo pipefail

GENERATORS=(
  make_identity_patch.py
  make_defaults_patch.py
  make_server_lock_patch.py
  make_top_chips_patch.py
  make_intro_patch.py
  make_update_check_patch.py
)

usage() {
  cat <<'USAGE'
usage: scripts/update_upstream.sh [--dry-run] <tag>

Moves the upstream/ submodule to <tag>, regenerates branding/patches/01..06
with scripts/make_*_patch.py (stops at the first failure and names it), runs
the Python suite, checks that apply_branding.py applies every patch, and sets
upstream_tag in branding/config.yaml. It does not commit.

  --dry-run   do the same in a temp clone of upstream: the real submodule and
              branding/ are left alone. Reports whether the patches would
              regenerate cleanly and whether they differ from the committed ones.
  -h, --help  show this text

Needs a clean working tree. Afterwards: ./scripts/test.sh on the Mac, then commit.
USAGE
}

DRY=0
TAG=
while [ "$#" -gt 0 ]; do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --dry-run) DRY=1 ;;
    -*) echo "unknown option: $1" >&2; usage >&2; exit 2 ;;
    *) if [ -n "$TAG" ]; then echo "only one tag allowed" >&2; usage >&2; exit 2; fi; TAG=$1 ;;
  esac
  shift
done
if [ -z "$TAG" ]; then usage >&2; exit 2; fi
case "$TAG" in
  *[!0-9A-Za-z._-]*|-*) echo "bad tag name: $TAG" >&2; exit 2 ;;
esac

cd "$(dirname "$0")/.." || exit 1
REPO=$PWD

# (a) clean tree
if [ -n "$(git status --porcelain 2>&1)" ]; then
  echo "refusing to run: the working tree is not clean (commit or stash first):" >&2
  git status --short >&2
  exit 1
fi

if [ -x .venv/bin/python3 ]; then PY=$REPO/.venv/bin/python3; else PY=python3; fi

export SOULFLIX_UPDATE_RUNNING=1   # lets tests skip the slow self-rehearsal when run from here
TMP=$(mktemp -d "${TMPDIR:-/tmp}/soulflix-update.XXXXXX") || exit 1
trap 'rm -rf "$TMP"' EXIT

OLD_TAG=$(git -C upstream describe --tags --exact-match 2>/dev/null || echo "")
[ -z "$OLD_TAG" ] && OLD_TAG=$(sed -n 's/^upstream_tag:[[:space:]]*"\{0,1\}\([^"# ]*\).*/\1/p' branding/config.yaml)

rollback_help() {
  [ "$DRY" -eq 1 ] && return 0
  cat >&2 <<ROLL

To roll back:
  git -C upstream checkout ${OLD_TAG:-<old tag>}
  git checkout -- branding/
Not run for you: git clean -fd branding/ (only needed if untracked files appeared there).
build/ is generated and can be deleted safely.
ROLL
}

fail() {
  echo >&2
  echo "FAILED: $*" >&2
  rollback_help
  exit 1
}

# (b) get <tag> into a checkout: the real submodule, or a temp clone for --dry-run
UPSTREAM_URL=$(git -C upstream remote get-url origin 2>/dev/null || echo "")
if [ "$DRY" -eq 1 ]; then
  echo "== dry run: temp clone of upstream at $TAG (submodule stays at ${OLD_TAG:-?})"
  git -c advice.detachedHead=false clone -q upstream "$TMP/upstream" || fail "could not clone upstream"
  UP_GIT=(git -C "$TMP/upstream")
  FETCH_FROM=${UPSTREAM_URL:-origin}
else
  echo "== moving upstream/ from ${OLD_TAG:-?} to $TAG"
  UP_GIT=(git -C upstream)
  FETCH_FROM=origin
fi
"${UP_GIT[@]}" fetch -q --tags "$FETCH_FROM" || echo "warning: could not fetch tags (offline?); using tags already present" >&2
"${UP_GIT[@]}" rev-parse -q --verify "refs/tags/$TAG^{commit}" >/dev/null || fail "tag $TAG not found in upstream"
co_out=$("${UP_GIT[@]}" checkout -q "refs/tags/$TAG" 2>&1) || { echo "$co_out" >&2; fail "could not check out $TAG in upstream"; }

# Where the generators run. For --dry-run that is a mirror of this repo whose
# upstream/ is the temp clone (the generators resolve everything from their
# own location, so nothing in the real tree is touched).
if [ "$DRY" -eq 1 ]; then
  WORK=$TMP/work
  mkdir -p "$WORK"
  cp -a scripts branding tests release "$WORK"/ || fail "could not mirror the repo"
  [ -f requirements-dev.txt ] && cp -a requirements-dev.txt "$WORK"/
  rm -f "$WORK/branding/private.env"
  find "$WORK" -name __pycache__ -type d -prune -exec rm -rf {} +
  # Some tests ask git about file modes, so the mirror is a git repo too
  # (everything but upstream/, which the tests only read).
  git -C "$WORK" init -q \
    && git -C "$WORK" add -A -f \
    && git -C "$WORK" -c user.name=soulflix -c user.email=soulflix@invalid -c commit.gpgsign=false commit -q --no-verify -m mirror \
    || fail "could not set up the temp mirror"
  mv "$TMP/upstream" "$WORK/upstream"
  CHECK_OUT=$TMP/check
else
  WORK=$REPO
  CHECK_OUT=$TMP/check   # removed on exit (the brief names /tmp/soulflix-update-check; same command, cleaned up)
fi
cd "$WORK" || exit 1

# (c) regenerate the patches in order, stop at the first failure
for g in "${GENERATORS[@]}"; do
  echo "== scripts/$g"
  "$PY" "scripts/$g" || fail "scripts/$g did not regenerate against $TAG (the message above names the edit that no longer matches; see docs/updating.md)"
done

# (d) Python suite
echo "== python suite"
"$PY" -m pytest -q tests || fail "python suite failed against $TAG"

# (e) every patch must apply
echo "== apply_branding to $CHECK_OUT"
rm -rf "$CHECK_OUT"
"$PY" scripts/apply_branding.py --out "$CHECK_OUT" --private-env branding/private.env.example \
  || fail "apply_branding.py could not apply the patches to $TAG"

if [ "$DRY" -eq 1 ]; then
  echo
  echo "== dry run result for $TAG: all six generators ran, the suite passed, patches apply"
  changed=0
  for p in "$REPO"/branding/patches/*.patch; do
    n=$(basename "$p")
    if cmp -s "$p" "$WORK/branding/patches/$n"; then
      echo "   $n: byte-identical to the committed patch"
    else
      changed=1
      echo "   $n: DIFFERS from the committed patch ($(diff "$p" "$WORK/branding/patches/$n" | grep -c '^[<>]') changed lines)"
    fi
  done
  [ "$changed" -eq 0 ] && echo "   nothing would change" || echo "   a real run would rewrite the patches marked DIFFERS"
  exit 0
fi

# (f) record the tag
sed "s/^upstream_tag:.*/upstream_tag: \"$TAG\"/" branding/config.yaml > "$TMP/config.yaml" \
  && cat "$TMP/config.yaml" > branding/config.yaml || fail "could not update upstream_tag"

# (g) next step
echo
echo "== upstream is now at $TAG; patches regenerated; python suite and patch apply pass"
git status --short
echo
echo "Run ./scripts/test.sh on the Mac, then commit."
