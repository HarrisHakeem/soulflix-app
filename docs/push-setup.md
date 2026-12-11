# Push notifications ("ready to watch" alerts)

SOULFLIX can buzz your phone when something new is ready to watch. The alerts
travel through **your own** free Firebase project. Until you set it up, the
app works normally - it just doesn't send phone alerts (in-app notices still
show while the app is open).

There are two halves: the **app** needs your Firebase project's config files,
and the **server** needs a key so it can send through that project.

## 1. Create the Firebase project

1. Go to <https://console.firebase.google.com> and sign in with your Google account.
2. Click **Create a project**, name it `soulflix`, and finish the wizard.
   Google Analytics is not needed - you can turn it off.
3. Stay on the free **Spark** plan. Push notifications are free.

## 2. Android: add the Android app

1. In the project, click the **Android** icon ("Add app").
2. Android package name: `com.hakeemharris.soulflix` (exactly this).
3. Nickname: `SOULFLIX Android` (anything works). Skip the SHA-1 field.
4. Click **Register app**, then **Download google-services.json**.
5. Put it in this repo at `branding/firebase/google-services.json`.
6. Skip the rest of the wizard (the SDK steps are already done in SOULFLIX).

Only building the **beta** Android version (`mobile-beta`)? Add a second
Android app with package name `com.hakeemharris.soulflix.beta`, then download
`google-services.json` again - the new file covers both apps.

## 3. iPhone: add the iOS app

1. Back in Project settings, click **Add app** -> **iOS**.
2. Bundle ID: `com.hakeemharris.soulflix` (exactly this).
3. Click **Register app**, then **Download GoogleService-Info.plist**.
4. Put it in this repo at `branding/firebase/GoogleService-Info.plist`.
5. Skip the rest of the wizard.

**iPhone alerts also need Apple's push key**, which needs a paid Apple
Developer account ($99/year):

1. At <https://developer.apple.com/account> -> Certificates, IDs & Profiles ->
   **Keys**, create a key with **Apple Push Notifications service (APNs)**
   checked. Download the `.p8` file (you can only download it once) and note
   its Key ID and your Team ID.
2. In Firebase: Project settings -> **Cloud Messaging** -> Apple app
   configuration -> **APNs Authentication Key** -> Upload. Pick the `.p8` file
   and enter the Key ID and Team ID.

Without this step Android alerts still work; iPhone alerts don't.

## 4. Rebuild the app

Run the normal build (`scripts/test.sh`, or `scripts/apply_branding.py` and
then the Flutter build). The build picks up the files from
`branding/firebase/` by itself. If a file is for the wrong app (for example
a different package name), the build stops and says so.

Those two files are kept out of git on purpose. Keep a copy somewhere safe;
you need them on any Mac you build on.

## 5. Server: let Moonbase send through your project

1. In Firebase: Project settings -> **Service accounts** -> **Generate new
   private key** -> confirm. A `.json` file downloads.
   **Treat this file like a password.** Never put it in the repo or in
   `branding/firebase/`.
2. Open your SOULFLIX server's dashboard -> **Plugins** -> **Moonbase** ->
   **Integrations**.
3. Paste the whole contents of that `.json` file into **Push Service Account**.
4. Turn **OFF** "Send push notifications through the hosted Moonfin relay".
   (That relay only works for the original app, not for SOULFLIX.)
5. Save.

## 6. Check it

1. Install the new build on your phone and sign in.
2. Allow notifications when the phone asks.
3. Add something new to the library (or wait for a request to finish). The
   alert should arrive within a minute or so.

If nothing arrives: make sure notifications are allowed for SOULFLIX in the
phone's settings, that the relay switch in step 5 is off, and (iPhone) that
the APNs key from step 3 is uploaded.

## How it works (for the curious)

- After you sign in, the app asks the server whether it can send push. Only
  then does it start Firebase, get the phone's push token, and hand it to
  Moonbase (`PushMessagingService.registerWithCurrentToken` ->
  `PluginSyncService.registerPushDevice`). Signing out removes it again.
- Without your config files, the build removes the original app's Firebase
  config entirely, so the app never contacts any Firebase project and simply
  skips push.
