# Upstream map notes (Moonfin-Core 3.1.1)

Findings behind `branding/upstream-map.yaml`. All paths are relative to `upstream/`.

## Target layout
- One Flutter codebase in `lib/` (plus local packages in `packages/`, e.g. `packages/design` for theme specs) serves every platform. The UI picks phone vs TV layouts at runtime.
- **iOS**: `ios/` (Runner.xcodeproj). Bundle id and display name come from `ios/Flutter/Shared.xcconfig` (`MOONFIN_BUNDLE_IDENTIFIER = org.moonfin.app`, `MOONFIN_BUNDLE_DISPLAY_NAME = Moonfin`, `MOONFIN_DEVELOPMENT_TEAM`). `Info.plist` uses `$(MOONFIN_BUNDLE_DISPLAY_NAME)`, but `CFBundleName` is the literal `Moonfin`. The RunnerTests id is hard-coded in the pbxproj.
- **tvOS**: a separate Xcode project in `tvos/` built with the `flutter-tvos` toolchain against the same `lib/`. It does not use the xcconfig variables: `tvos/Runner/Info.plist` hard-codes `CFBundleDisplayName` `Moonfin` and `CFBundleName` `moonfin`, and `tvos/Runner.xcodeproj/project.pbxproj` hard-codes `PRODUCT_BUNDLE_IDENTIFIER = org.moonfin.app` (3 build configs) and `org.moonfin.app.topshelf` for the `MoonfinTopShelf` extension. App icons and Top Shelf images live in `tvos/Runner/Assets.xcassets/AppIcon.brandassets`.
- **Android + Android TV**: one module, `android/app`. There is no separate TV flavor; phones, tablets and TVs share one APK. `main/AndroidManifest.xml` declares `leanback` (not required), `LEANBACK_LAUNCHER`, and `android:banner="@drawable/moonfin_tv_banner"` (`res/drawable-nodpi/moonfin_tv_banner.png`).

## Android flavors
`android/app/build.gradle.kts`, dimension `device`:
- `mobile`: applicationId `org.moonfin.androidtv` (+ optional `MOONFIN_TEST_ID_SUFFIX`), appName `Moonfin`.
- `mobile-beta`: `org.moonfin.androidtv.beta`, appName `Moonfin Beta`.
`baseAppId` / `baseAppName` are local vals. The label reaches the manifest through `manifestPlaceholders["appName"]`. `namespace` is also `org.moonfin.androidtv`; leave it alone, because the Kotlin sources use that package. Every build command needs `--flavor mobile`.

## Settings defaults
- `lib/preference/user_preferences.dart` (about 5000 lines) defines every preference as a `static final x = Preference(key: 'pref_...', defaultValue: ...)` or `EnumPreference`. Defaults are changed here.
- Bottom navbar: `UserPreferences.bottomNavbarTabs` (`pref_bottom_navbar_tabs`, default `''` = automatic). The enum, the 3-pin limit and the automatic order (`_autoOrder`: search, libraries, favorites, liveTv, discover, genres, calendar) are in `lib/preference/bottom_nav_tabs.dart`. Home and You are always shown; up to 3 tabs are pinned between them.
- "Since You Watched" home rows: prefs `sinceYouWatched1Enabled`..`5Enabled`, `sinceYouWatchedSource*`, `sinceYouWatchedNumRows` and `sinceYouWatchedIncludeWatched` in `user_preferences.dart`. Section types `HomeSectionType.sinceYouWatched1..5` are in `lib/preference/home_section_config.dart`. Rows are built in `lib/ui/screens/home/home_view_model.dart` and `lib/data/services/row_data_source.dart`, and titles are localized in `lib/ui/util/home_row_title_localizer.dart`.
- Some keys are also mirrored from the server plugin (`lib/data/services/plugin_sync_service.dart`), so a server-side setting can override a local default.

## Branding touchpoints
- App name in Dart: `appTitle` in `lib/l10n/app_*.arb`. The `app_localizations*.dart` files are generated and checked in, so patch both or regenerate them.
- Logos: `assets/images/logo_and_text.png` is shown by `startup_screen.dart`, the auth screens and the About screen. Icons are under `assets/icons/` (`app_icon.png`, `moonfin.png`, `moonfin_logo.svg`).
- Native launch: `android/.../drawable/launch_background.xml` and `ios/Runner/Assets.xcassets/LaunchImage.imageset`.
- About: `lib/ui/screens/settings/panel/about_category_screen.dart` links to GitHub, issues, Discord and "Support Moonfin".
- Entry: `lib/main.dart` ends with `runApp(const MoonfinApp())`. The `MoonfinApp` widget is in `lib/app.dart`.
