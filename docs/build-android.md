# Building the Android app (Fire TV / Google TV / phones)

Everything runs on your Mac in Terminal from the repo folder.

## One time
```
./scripts/build-android.sh --setup
```
This installs a JDK (Zulu 17; the build accepts JDK 17 to 21) and the Android command-line tools with Homebrew, installs the SDK
packages (platform-tools, `platforms;android-36`, `build-tools;36.0.0`, NDK 28.2.13676358, CMake 3.22.1; a large download), points Flutter at the SDK, and runs
`flutter doctor --android-licenses` (answer `y` to each question). If Android Studio is installed, its bundled
JDK is used automatically. It also creates the signing key if there is none.

## Every release
1. Set the version in `scripts/make_identity_patch.py` (`VERSION`), regenerate the patch, and update
   `release/version.json` to match. The build number (`+N`) must go up on every release or Android refuses the update.
2. Build:
   ```
   ./scripts/build-android.sh
   ```
   It checks the prerequisites, runs `release_check.py`, applies the branding, signs the app, and writes
   `dist/soulflix.apk` and `dist/version.json`. It prints the APK size, version and the SHA-256 of the signing
   certificate. The log is in `build-logs/android-<time>.log`.
3. Publish (creates a GitHub release on `HarrisHakeem/soulflix-app`, refuses if the tag exists):
   ```
   ./scripts/build-android.sh --publish
   ```
   Needs `gh` signed in. Installed TVs find the update through
   `.../releases/latest/download/version.json`.

Optional environment variables: `SOULFLIX_UPDATE_CODE` (the Downloader code, empty until you have one) and
`SOULFLIX_UPDATE_URL` (defaults to the repo's `version.json`).

## The signing key
It lives outside the repo, in `~/Documents/SOULFLIX App/signing/` (`soulflix-release.jks` and
`keystore.properties`, which holds the password). The script never overwrites it.

**Back up that folder** (iCloud Drive, a USB stick, a password manager). If it is lost, every family device has
to uninstall and reinstall SOULFLIX before it accepts a future update.
