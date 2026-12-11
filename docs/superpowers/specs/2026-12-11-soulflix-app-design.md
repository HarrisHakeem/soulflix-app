# SOULFLIX App — Design

Date: 2026-12-11 · Owner: Soul · Status: ready for approval

## Intent

Soul runs a family Jellyfin server branded **SOULFLIX** (hosted on ElfHosted at
`<SOULFLIX_SERVER_URL from branding/private.env>`, with Seerr for requests). The web
version already has a custom SOULFLIX look: dark background, red accent, glass
panels, red SOULFLIX logo.

He wants his own app, **SOULFLIX**, built from the open-source Moonfin client, so
that:

1. It looks and feels like SOULFLIX, not like a generic third-party app.
2. Family members, including non-technical ones (his mom), open it and only sign
   in — no server address to type, no plugin toggles, no separate Seerr sign-in.

## Goals

- One app named SOULFLIX on **iPhone, Apple TV and Fire TV** (Google TV / Android TV
  boxes come free from the same Android TV build — e.g. Troop's onn. box).
- Netflix-style phone experience built in by default (no user setup):
  - Big featured banner (media bar) at the top of Home.
  - "Because you watched X" rows — Moonfin's "Since You Watched 1–5" rows, renamed
    and enabled by default.
  - Bottom tabs: Home, Search, Discover (Seerr).
  - Modern detail screen style.
  - **One custom addition:** a row of three buttons at the top of Home —
    Movies, Shows, Categories (Categories opens the genre list). Small,
    self-contained patch in the branding layer.
- SOULFLIX branding: app name, icon, splash, logo in the app, red/dark/glass colour
  theme as the default (not something users have to pick).
- Server address `<SOULFLIX_SERVER_URL from branding/private.env>` built in. The
  "add server" step is skipped; the first screen is sign-in.
- Moonbase plugin integration and Seerr sign-in on by default, so requests work
  right after the user signs in with their SOULFLIX login (Seerr uses Jellyfin
  login through the Moonbase server-side proxy, already set up on the server).
- Easy to update: when Moonfin releases an update, re-apply branding and rebuild
  in under an hour.

- Extras approved 2026-12-11:
  1. **Square app icon:** a single red arched "S" monogram in the SOULFLIX logo
     style on black (the full wordmark is unreadable at icon size). Logo source:
     `~/Documents/SOULFLIX App/SOULFLIX logo original.png` (2172×724, red on
     white/transparent) — used for splash, in-app logo and Apple TV banner.
  2. **"Ta-dum" intro:** short SOULFLIX logo animation on app launch (≤2 s,
     skippable, no copied Netflix audio — original sting or silent).
  3. **Skip Intro + Autoplay next episode** on by default (TheIntroDB plugin
     already on the server).
  4. **"My List" row** on Home, built from Favorites.
  5. **"Ready to watch" push alerts** when a user's own request becomes available
     (Moonfin/Moonbase push + Seerr notifications).
- Server-side extras, not part of the app build (do any time): per-account age
  limits for kid accounts; announcement messages via Moonbase Messages.

## Non-goals

- Re-laying out screens to match the web version (banner style, home rows) —
  Soul chose the re-skin (option A).
- Roku, Samsung/LG, Android phones, Windows/Mac desktop builds. Roku users keep
  the official Jellyfin app and request from their phone.
- Phase 2+ items: Top 10 rows, "New & Hot" tab, "Who's watching?" profile picker,
  full Netflix-style phone re-layout, TV layouts matching the web version.
- Public App Store / Amazon Appstore listings.
- Supporting servers other than SOULFLIX.

## Anti-goals (would count as failure even if it "works")

- His mom sees any technical screen (server address, plugin settings, a second
  login) during normal setup.
- An update from Moonfin becomes a multi-day merge job, so the app gets abandoned
  and breaks when Jellyfin changes.
- The app looks half-branded (Moonfin name/logo visible on main screens).

## Constraints

- Moonfin-Core is Flutter (Dart) and is the unified client for Android, iOS
  (iPhone/iPad), macOS, Windows, Linux and web; Android TV, Fire TV and Apple TV
  ship from the same codebase. So iPhone is a target of the same repo, not new UI.
  Pin to the latest tagged Moonfin-Core release at build time (builder's call). Requires Flutter stable 3.47+. iOS/tvOS minimum 18.0; Fire TV
  minimum Fire OS 6.
- License GPL-3.0: the SOULFLIX fork must stay open source (public repo with
  source). Fine for a free family app. Keep Moonfin/Jellyfin credits in an About
  screen.
- Apple builds need Xcode + CocoaPods on Soul's Mac (Apple Silicon), plus the
  flutter-tvos toolchain for Apple TV. Android/Fire TV builds need Android SDK/NDK
  and use a `--flavor`.
- Apple Developer Program account ($99/yr) is required for TestFlight.
- Server-side pieces already exist: Moonbase 3.1.1 installed, Seerr enabled at
  `http://seerr:5055`, Seerr allows new Jellyfin sign-ins with Request/4K/
  Auto-Approve defaults, 2 concurrent streams per user.

## Approaches considered

1. **Branding layer on top of upstream Moonfin (chosen).** A separate `branding/`
   folder holds all SOULFLIX assets and settings, and a script applies them to a
   clean checkout of a pinned Moonfin version (replace assets, set app IDs/names,
   set defaults, apply a small set of patches). Updating = bump the pinned
   version, re-run the script, fix any patch that no longer applies, rebuild.
   Trade-off: slightly more setup up front; patches can break when upstream
   refactors, but failures are loud and local.
2. **Edit Moonfin's code directly in a fork.** Fastest the first time, but
   SOULFLIX changes get scattered through upstream files and every update becomes
   a growing merge. Rejected: works against "easy to update".
3. **Moonfin theme only (no custom app).** Free, already possible via the Moonbase
   theme upload. Rejected: can't change app name/icon or pre-fill the server, which
   are the main reasons for building the app.

## How it is built (decided)

- Re-skin only (option A), via the branding layer (approach 1).
- Platforms: iPhone, Apple TV, Fire TV.
- Distribution: **TestFlight** for iPhone and Apple TV (family install the
  TestFlight app, then SOULFLIX); **direct install (sideload) APK** for Fire TV.
- Work and builds happen on Soul's Mac, in `~/Documents/SOULFLIX App/`.

## The branding layer — what it changes

| Area | Change |
|---|---|
| App identity | Name "SOULFLIX"; own bundle ID / package name (proposed `com.otkusupply.soulflix` — builder's call, confirm with Soul) so it installs alongside Moonfin |
| Icons & splash | SOULFLIX icon set for iOS, tvOS (layered icons + top shelf), Android TV banner |
| In-app logo | SOULFLIX logo wherever the Moonfin logo appears on user-facing screens |
| Theme | SOULFLIX theme as the built-in default: near-black background, SOULFLIX red accent, glass/blurred panels, matching fonts where the theme system allows |
| Server | Server list pre-filled with SOULFLIX; add/edit server hidden; launch goes straight to sign-in |
| Integrations | Moonbase plugin enabled by default; Seerr sign-in automatic using the Jellyfin session (no separate Seerr login screen) where the client supports it |
| Sign-in | Quick Connect offered if the client supports it, so an admin can approve a TV sign-in from a phone |
| Credits | About screen keeps Moonfin and Jellyfin credits and a link to source |

## Soul's answers (2026-12-11)

- **Apple developer account:** Soul believes he already has one (personal vs.
  Otku Supply not confirmed). First build step: confirm the team in Xcode; if
  none exists, enroll as an individual (fastest) before Apple work starts.
- **Who installs:** each person installs on their own devices (Soul still sets
  up his mom's). So the build includes:
  - A one-page, picture-based install guide per platform (TestFlight on iPhone
    / Apple TV; Downloader app + "install unknown apps" on Fire TV / Google TV).
  - An in-app "Update available" prompt on Fire TV / Google TV (sideloaded
    builds don't auto-update; TestFlight handles iPhone/Apple TV updates).
- **Logo:** Soul has the high-res/original SOULFLIX logo file; he'll point to it
  at the start of the build.

## Calls made by Claude (Soul to check)

- **Server address kept out of the public repo.** GPL means the source is public;
  the address and other private settings live in a local, uncommitted config file
  that the branding script reads at build time.
- **Seerr fallback.** If automatic Seerr sign-in can't be made reliable, the
  fallback is the Moonbase plugin's one-time "sign in with Jellyfin" step, done
  by Soul when he sets up a family device. Requests are never hidden.
- **Colours** are taken from the SOULFLIX web theme's CSS on the server, so the
  app matches the web exactly.
- **Bundle ID** depends on the Apple account (see open items).

## Left to the builder

- Exact mechanism for each change (asset replacement, Dart constants, flavor
  config, small patch files) after reading the Moonfin-Core source.
- Whether automatic Seerr sign-in needs a client patch or is already possible via
  Moonbase SSO.
- Toolchain install steps and versions on the Mac.
- How the update script reports a patch that no longer applies.

## Testing / done when

- On Soul's iPhone, Apple TV and a Fire TV: fresh install → sign in with a
  SOULFLIX login → home screen in SOULFLIX theme → play a title → request a title
  through Seerr, with no other setup.
- No Moonfin branding on main user-facing screens.
- Re-running the branding script on a clean checkout produces the same build.
