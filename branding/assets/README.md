# SOULFLIX brand assets

Everything here is generated from `branding/logo-source.png` (the red arched
"SOULFLIX" wordmark) by:

    python3 scripts/make_assets.py

Re-run it after changing the logo, then commit the results. Builds use the
committed files; they do not need Pillow.

## Colours
| Name | Value | Notes |
|---|---|---|
| SOULFLIX red | `#DE0506` | Median of the wordmark's opaque pixels. The logo has a slight top-to-bottom gradient (brighter red at the top, darker at the bottom); this is its middle. |
| Background | `#0A0A0C` | Icon, banner, top shelf and launch background. |

## Files
- `logo-wordmark.png` - the logo with its background made transparent (alpha from each pixel's distance to white) and trimmed to a small margin.
- `icon-S.svg` - the app icon as a true vector SVG: the dark square plus the wordmark's own "S", traced from the logo (potrace via the `potracer` package) and filled with the logo's top-to-bottom red gradient (#ED0607 to #D00405).
- `preview/icon-preview.png` - review sheet: iOS icon (square and rounded), Android adaptive icon (circle mask), small icon, Android TV banner, tvOS Top Shelf and tvOS icon.
- `generated/` - every platform file, using upstream's own folder and file names. `branding/assets-map.yaml` says where each folder is copied; `scripts/apply_branding.py` does the copying.

| Generated | Size | Goes to |
|---|---|---|
| `ios/AppIcon.appiconset/*` | 20-1024 px, no alpha | iOS app icon |
| `ios/LaunchImage.imageset/*` | 240 pt wide wordmark @1x/2x/3x | iOS launch screen |
| `tvos/AppIcon.brandassets/App Icon.imagestack` | 400x240 / 800x480, Front (S) + Back (dark) | tvOS home screen icon |
| `tvos/AppIcon.brandassets/App Icon - App Store.imagestack` | 1280x768 / 2560x1536 | tvOS App Store icon |
| `tvos/AppIcon.brandassets/Top Shelf Image Wide.imageset` | 2320x720 / 4640x1440 | tvOS Top Shelf (wide) |
| `tvos/AppIcon.brandassets/Top Shelf Image.imageset` | 1920x720 / 3840x1440 | tvOS Top Shelf |
| `android/res/mipmap-*/ic_launcher.png` | 48-192 px | Android legacy launcher icon |
| `android/res/mipmap-*/ic_launcher_foreground.png` | 108-432 px, transparent | Android adaptive icon foreground and Android 12+ splash icon |
| `android/res/drawable-nodpi/moonfin_tv_banner.png` | 320x180 | Android TV launcher banner (file name kept so the manifest needs no change) |
| `flutter/images/logo_and_text.png` | wordmark | In-app logo: startup, sign-in, server screens, About, screensaver |
| `flutter/images/splash.png` | 1920x1080 | Launch splash image |
| `flutter/icons/moonfin_logo.svg` | vector, 1024 viewBox | Replaces the Moonfin logo SVG: playback loading spinner (default "Logo" animation) and admin shell. File name kept so no Dart change is needed. |
| `android/res/drawable/ic_notification.xml` | vector, 24dp | Android notification small icon (white S) |
