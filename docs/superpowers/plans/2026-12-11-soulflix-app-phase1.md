# SOULFLIX App — Phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a SOULFLIX-branded build of Moonfin for iPhone, Apple TV and Fire TV / Google TV, with the server built in, Netflix-style defaults, a Movies/Shows/Categories row, an intro, and request alerts.

**Architecture:** A `soulflix-app` git repo holds Moonfin-Core as a pinned submodule (`upstream/`) plus a branding layer (`branding/` assets, config, patches, extra tests). `scripts/apply_branding.py` copies upstream to `build/`, applies the layer, and fails loudly if anything doesn't apply. Builds run from `build/`.

**Tech Stack:** Flutter (stable ≥ 3.47, Dart 3.13), flutter-tvos toolchain, Xcode + CocoaPods, Android SDK/NDK, Python 3.11+ (pytest, Pillow, cairosvg) for the branding scripts.

**Spec:** `~/Documents/SOULFLIX App/2026-12-11 SOULFLIX app design (draft).md`

## Global Constraints

- Platforms: iPhone, Apple TV (iOS/tvOS minimum **18.0**), Fire TV (**Fire OS 6+**) and Google/Android TV from the Android TV build.
- App name **SOULFLIX**. Bundle/package ID: `com.otkusupply.soulflix` if the Apple team is Otku Supply, else `com.<apple-team-prefix>.soulflix`. Decided in Task 1; written to `branding/config.yaml`.
- Server `<SOULFLIX_SERVER_URL from branding/private.env>` lives only in `branding/private.env` (gitignored), never committed. The repo is public (GPL-3.0).
- Keep Moonfin and Jellyfin credits plus a source link on the About screen. No Netflix logo, name or audio anywhere.
- Every upstream change is a patch in `branding/patches/`. Never hand-edit `upstream/` or `build/`.
- `apply_branding.py` exits non-zero if any patch, asset target or mapped path is missing.
- Mac reality: Claude's shell on the Mac is a Linux VM that can't run Xcode. Apple builds run when **Soul runs `scripts/build-apple.sh` in Terminal**. Android builds may run in the VM if the SDK installs there; otherwise Soul runs `scripts/build-android.sh` too.
- Project root: `~/Documents/SOULFLIX App/soulflix-app/`.

## Review Focus

1. **Moonfin update moves a patched file:** apply must fail with the patch name and file, never silently skip. Test in Task 3.
2. **Sign-in rejected for "maximum number of sessions"** (seen tonight on Troop's account): the sign-in screen shows a plain message ("Too many devices signed in — ask Soul"), not a generic error. Test in Task 6.
3. **Server unreachable at launch:** the intro still ends within 2 s and shows a retry screen instead of hanging. Test in Task 8.
4. **First-ever request from a user with no Seerr account:** the request succeeds with no extra login (anti-goal: a second login). Verified in Task 9.
5. **Device below the minimums** (iOS < 18, Fire OS < 6): the install guide says so up front and the build's minimum OS blocks the install. Checked in Tasks 10–11.

---

### Task 1: Toolchain and Apple account check

**Files:**
- Create: `docs/toolchain.md` (versions found, Apple team name/ID, chosen bundle ID)

**Interfaces:**
- Produces: `bundle_id` and `apple_team_id` values used by Task 4.

- [ ] **Step 1:** Soul runs in Terminal: `xcodebuild -version && flutter --version && pod --version`. Expected: Xcode present, Flutter ≥ 3.47. Install Flutter and CocoaPods if missing.
- [ ] **Step 2:** Soul opens Xcode → Settings → Accounts and reads off the team name and type (Individual or Organization). If there's no paid team, stop: Soul enrolls as an Individual ($99/yr) before Apple tasks.
- [ ] **Step 3:** Install flutter-tvos per Moonfin's wiki "Building from Source". Expected: `flutter-tvos doctor` shows no errors.
- [ ] **Step 4:** Record the versions, team and bundle ID in `docs/toolchain.md`, then commit.

### Task 2: Repo skeleton with pinned upstream

**Files:**
- Create: `.gitignore` (`build/`, `branding/private.env`), `branding/config.yaml`, `branding/private.env.example`, `README.md` (GPL notice, credits, build steps)
- Create: `upstream/` as a submodule → `https://github.com/Moonfin-Client/Moonfin-Core` at the latest release tag

**Interfaces:**
- Produces: `branding/config.yaml` keys `app_name`, `bundle_id`, `upstream_tag`, `bottom_tabs`, `theme_file`. `private.env` key `SOULFLIX_SERVER_URL`.

- [ ] **Step 1:** `git init`, add the submodule, and check out the latest tag. Expected: `git -C upstream describe --tags` prints the tag.
- [ ] **Step 2:** Build upstream unmodified for one target (Android TV debug APK). Expected: build succeeds, which proves the toolchain before any patching.
- [ ] **Step 3:** Commit.

### Task 3: Upstream map and the apply script

**Files:**
- Create: `branding/upstream-map.yaml` (logical name → upstream path, e.g. `ios_info_plist`, `tvos_info_plist`, `android_gradle`, `android_tv_banner`, `default_settings`, `server_select_screen`, `login_screen`, `home_screen`, `about_screen`, `app_entry`)
- Create: `scripts/apply_branding.py`
- Test: `tests/test_apply_branding.py` with fixture tree `tests/fixtures/mini_upstream/`

**Interfaces:**
- Produces: `apply_branding(upstream: Path, out: Path, branding: Path, private_env: Path) -> None`. It raises `BrandingError(str)` on a missing mapped path, a missing asset target, or a patch that won't apply. CLI: `python scripts/apply_branding.py` (exit 1 with the message on BrandingError).
- Patches are applied in filename order (`branding/patches/NN-name.patch`) with `git apply --3way` inside `out`.

- [ ] **Step 1:** Read the upstream source and fill in `upstream-map.yaml` with real paths, one entry per logical name above.
- [ ] **Step 2:** Write the failing tests:
  - `test_copies_and_applies_patches_in_order`
  - `test_missing_mapped_path_raises` (asserts the message contains the logical name and path)
  - `test_patch_that_does_not_apply_raises` (asserts the message contains the patch filename): **Review Focus 1**
  - `test_server_url_never_written_to_repo`: after apply, the URL appears only under `out/`
- [ ] **Step 3:** Run `pytest tests -v`. Expected: FAIL.
- [ ] **Step 4:** Implement `apply_branding`.
- [ ] **Step 5:** Run `pytest tests -v`. Expected: PASS. Then run against the real `upstream/`: exits 0 with no patches yet. Commit.

### Task 4: App identity and assets

**Files:**
- Create: `branding/assets/logo-wordmark.png` (copy of `SOULFLIX logo original.png`, white made transparent), `branding/assets/icon-S.svg` (red arched "S" monogram on `#0A0A0C`)
- Create: `scripts/make_assets.py`, `branding/patches/01-identity.patch`
- Test: `tests/test_make_assets.py`

**Interfaces:**
- Consumes: `bundle_id` from Task 1, mapped paths from Task 3.
- Produces: `make_assets(src: Path, out: Path) -> dict[str, Path]` generating the iOS AppIcon set (1024 base), the tvOS layered icon (front: S, back: black) plus top shelf at **2320×720** and **1920×720**, the Android TV banner at **320×180**, adaptive icons, and a launch splash.

- [ ] **Step 1:** Write the failing tests: `test_outputs_exact_sizes` (asserts each size above), `test_icon_has_no_transparency` (Apple rejects alpha on the iOS icon), `test_wordmark_background_transparent`.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement `make_assets`. Draw the S monogram as SVG matching the logo's arched, heavy-condensed letterform. Soul approves a PNG preview before continuing.
- [ ] **Step 4:** Write `01-identity.patch`: display name SOULFLIX, bundle/package IDs, minimum iOS/tvOS 18.0, version `1.0.0+1`, the SOULFLIX wordmark in place of the Moonfin logo on user-facing screens, and the About screen kept with Moonfin and Jellyfin credits plus a source link.
- [ ] **Step 5:** Tests pass, apply exits 0, and `build/` debug APK shows the SOULFLIX name and icon. Commit.

### Task 5: Theme and Netflix-style defaults

**Files:**
- Create: `branding/theme.json`, `branding/patches/02-defaults.patch`, `branding/tests/soulflix_defaults_test.dart` (copied into `build/test/` by apply)

**Interfaces:**
- Produces: built-in defaults that a user's own setting can still override.

- [ ] **Step 1:** Extract colours from the server's custom CSS (`--s-bg`, `--s-glass`, `--s-line`, the logo red) into `theme.json`.
- [ ] **Step 2:** Write the failing Dart tests asserting these defaults: theme is SOULFLIX; bottom tabs `[Home, Search, Discover (Seerr)]`; detail style `Modern`; "Since You Watched 1–3" rows on and titled `Because you watched {title}`; "My List" row (Favorites) on; Skip Intro on; Autoplay next episode on; Moonbase plugin integration on; Seerr integration on.
- [ ] **Step 3:** Run `flutter test test/soulflix_defaults_test.dart` in `build/`. Expected: FAIL.
- [ ] **Step 4:** Write `02-defaults.patch` against `default_settings` and the theme loader.
- [ ] **Step 5:** Tests pass. Commit.

### Task 6: Locked server and sign-in

**Files:**
- Create: `branding/patches/03-locked-server.patch`, `branding/tests/soulflix_login_test.dart`

**Interfaces:**
- Consumes: `SOULFLIX_SERVER_URL`, compiled in via `--dart-define`.
- Produces: the first launch goes straight to the sign-in screen for that server. Add and edit server are hidden.

- [ ] **Step 1:** Write the failing widget tests: `opens_on_login_not_server_picker`, `no_add_server_entry_point`, `quick_connect_button_visible`, `max_sessions_error_shows_plain_message` (mock auth returns the Jellyfin "maximum number of sessions" error; expects "Too many devices signed in — ask Soul"): **Review Focus 2**
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Write the patch against `server_select_screen`, `login_screen` and `app_entry`.
- [ ] **Step 4:** Tests pass. Commit.

### Task 7: Movies / Shows / Categories row

**Files:**
- Create: `branding/patches/04-top-chips.patch`, `branding/tests/soulflix_chips_test.dart`

**Interfaces:**
- Produces: `SoulflixTopChips` widget at the top of `home_screen`, phones only (hidden on TV layouts).

- [ ] **Step 1:** Write the failing tests: three chips labelled `Movies`, `Shows`, `Categories`. Tapping Movies or Shows opens the first library of that type. Categories opens the genre list. The row is absent at TV form factor. A user with no Shows library sees no Shows chip.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement and patch.
- [ ] **Step 4:** Tests pass. Commit.

### Task 8: SOULFLIX intro

**Files:**
- Create: `branding/assets/intro/` (animation frames or Lottie built from the wordmark, plus an original short sting or no audio), `branding/patches/05-intro.patch`, `branding/tests/soulflix_intro_test.dart`

- [ ] **Step 1:** Write the failing tests: `intro_finishes_within_2s`, `tap_skips_intro`, `intro_once_per_cold_start`, `server_unreachable_shows_retry_after_intro`: **Review Focus 3**
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement in `app_entry`.
- [ ] **Step 4:** Tests pass. Soul approves a screen recording. Commit.

### Task 9: "Ready to watch" alerts (server + app)

**Files:**
- Modify (server config, no repo files): Moonbase → Integrations push relay on. Seerr → Settings → Notifications: "Request Available" goes to the requester.
- Create: `docs/alerts.md` (what's configured and where)

- [ ] **Step 1:** Enable the push relay in Moonbase. Confirm Moonbase's Seerr webhook status reads Configured, setting the Public Server URL under Web Client if needed.
- [ ] **Step 2:** Verify with a test account on a SOULFLIX phone build. Request a title that account never requested before, with no prior Seerr login. Expected: the request goes through with no extra login (**Review Focus 4**), and a push arrives when it becomes Available.
- [ ] **Step 3:** Write `docs/alerts.md`. Commit.

### Task 10: Update prompt for Fire TV / Google TV

**Files:**
- Create: `branding/patches/06-update-check.patch`, `branding/tests/soulflix_update_test.dart`, `release/version.json` (`{"version":"1.0.0","build":1,"apk_url":"…/releases/latest/download/soulflix.apk"}`)

**Interfaces:**
- Produces: `isNewer(String remote, String local) -> bool` (semver). Android TV builds only, checked at launch at most once a day.

- [ ] **Step 1:** Write the failing tests: `1.0.1 > 1.0.0`, `1.0.0 !> 1.0.0`, `1.10.0 > 1.9.0`, network failure shows no prompt, never shown on iOS/tvOS.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement and patch. `version.json` is served from the public repo's GitHub Releases.
- [ ] **Step 4:** Tests pass. Commit.

### Task 11: Builds, distribution and install guides

**Files:**
- Create: `scripts/build-android.sh` (apply → `flutter build apk --flavor <androidtv flavor> --release --dart-define=SOULFLIX_SERVER_URL=…`), `scripts/build-apple.sh` (apply → iOS archive and tvOS archive → upload to TestFlight), `docs/install/iphone-appletv.md`, `docs/install/firetv-googletv.md`

- [ ] **Step 1:** Soul runs `scripts/build-android.sh`. Expected: a signed `soulflix.apk`. Publish it to GitHub Releases with `version.json`.
- [ ] **Step 2:** Soul runs `scripts/build-apple.sh`. Expected: iOS and tvOS builds appear in App Store Connect → TestFlight. Create an external tester group "Family" and submit for beta review.
- [ ] **Step 3:** Write both install guides with screenshots. Put the requirements at the top: iOS 18+ or Fire OS 6+ (**Review Focus 5**). The Fire TV guide uses the Downloader app with a short code.
- [ ] **Step 4:** Run the spec's done-when check on Soul's iPhone, an Apple TV and a Fire TV or Google TV: fresh install → sign in → SOULFLIX theme → play → request with no extra setup → no Moonfin branding on main screens.
- [ ] **Step 5:** Commit and tag `v1.0.0`.

### Task 12: Moonfin update routine

**Files:**
- Create: `scripts/update_upstream.sh <tag>` (moves the submodule to the tag → apply → `flutter test` in `build/`), `docs/updating.md`

- [ ] **Step 1:** Run it against the current tag. Expected: no changes, tests pass.
- [ ] **Step 2:** Run it against the previous upstream tag as a rehearsal. Expected: either a clean pass, or a BrandingError naming the exact patch. Record the fix flow in `docs/updating.md`.
- [ ] **Step 3:** Commit.
