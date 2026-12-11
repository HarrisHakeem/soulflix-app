# branding/firebase/ - your own Firebase project's config

SOULFLIX's "ready to watch" push alerts go through **your own** Firebase
project. Put that project's config files here. Everything in this folder
except this README is gitignored, so your project's identifiers never land
in the public repo.

| File | What it is | Where you get it |
|---|---|---|
| `google-services.json` | Android config for app `com.hakeemharris.soulflix` | Firebase console -> Project settings -> Your apps -> the Android app -> **google-services.json** |
| `GoogleService-Info.plist` | iPhone config for app `com.hakeemharris.soulflix` | Firebase console -> Project settings -> Your apps -> the iOS app -> **GoogleService-Info.plist** |
| `firebase_options.dart` | *Optional.* Output of `flutterfire configure` | Leave it out unless you already use the FlutterFire CLI; the build writes this file for you from the two files above. |

Step-by-step instructions, including the server side, are in
[docs/push-setup.md](../../docs/push-setup.md).

What `scripts/apply_branding.py` does with this folder:

- `google-services.json` present: copied to `android/app/` and the Google
  services Gradle plugin is switched back on. The file must contain an
  Android app with package name `com.hakeemharris.soulflix`, or the build stops
  with an error.
- `GoogleService-Info.plist` present: copied to `ios/Runner/`. Its `BUNDLE_ID`
  must be `com.hakeemharris.soulflix`.
- A file missing: that platform is built **without push**. The app works
  normally otherwise, and it never talks to anyone else's Firebase project.

Do not put the Firebase **service-account key** here. That one belongs on the
server only (see docs/push-setup.md).
