#!/usr/bin/env python3
"""Regenerate branding/patches/06-update-check.patch: the SOULFLIX update prompt.

Builds a temp git repo holding only the upstream files this patch touches,
applies 01-05 to them (06 is applied after all five), makes the edits below
with exact-count replacements that fail loudly if upstream changed, and
writes `git diff --cached --full-index`.

    python3 scripts/make_update_check_patch.py

Upstream already has an update checker, so this repurposes it rather than
adding a second one:

  - AppUpdateService (lib/data/services/app_update_service.dart) asked
    api.github.com/repos/Moonfin-Client/Moonfin-Core/releases/latest and
    would have offered Moonfin's release to SOULFLIX users. It now fetches
    SoulflixUpdate.url (release/version.json served from the public repo's
    Releases; set with --dart-define=SOULFLIX_UPDATE_URL=..., default
    https://github.com/REPLACE_ME/soulflix-app/releases/latest/download/version.json,
    which scripts/release_check.py refuses to ship), compares versions with
    SoulflixUpdate.isNewer, and offers version.json's apk_url. Its other
    rules stay: at most one check a day (stored with upstream's preference
    store), the "update notifications" preference, and no offer when a store
    installed the app. The Moonfin host, path, user agent and per-platform
    asset picking are gone.
  - Android only (Fire TV, Google TV, phones): iOS, tvOS, macOS, Windows and
    Linux never check (TestFlight updates the Apple builds).
  - The upstream launch banner (AppUpdateBanner, a non-focusable pill on TV)
    is replaced in app.dart by SoulflixUpdatePrompt: 3 s after the first
    frame (the intro ends by 2 s), check; if newer, a dialog "Update
    available" with Update (focused by default) and Later, both d-pad
    reachable. Update opens apk_url externally (browser/Downloader installs
    it). A failed check shows nothing. "Later" asks again the next day,
    because the launch check no longer stays quiet about a version it has
    already announced.
  - Settings > About > check for updates (upstream's tile) uses the same
    service, with no day limit, and shows the same dialog.
The two prompt widgets are in lib/soulflix/soulflix_update.dart (rules, fetch)
and lib/soulflix/soulflix_update_prompt.dart (dialog, launch trigger).
New strings (en + en_GB; every other language gets the English text):
soulflixUpdateTitle, soulflixUpdateBody, soulflixUpdateAction,
soulflixUpdateLater.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_top_chips_patch as chips  # noqa: E402  (shared l10n helpers)
from make_top_chips_patch import PatchError, _after_getter_block, _dart_str, edit  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "branding/patches/06-update-check.patch"
EARLIER_PATCHES = tuple(REPO / "branding/patches" / name for name in (
    "01-identity.patch", "02-defaults.patch", "03-locked-server.patch",
    "04-top-chips.patch", "05-intro.patch"))

UPDATE_DART = "lib/soulflix/soulflix_update.dart"
PROMPT_DART = "lib/soulflix/soulflix_update_prompt.dart"
SERVICE = "lib/data/services/app_update_service.dart"
DIALOG = "lib/ui/widgets/app_update_dialog.dart"
APP = "lib/app.dart"
EN_ARB = chips.EN_ARB
EN_GB_ARB = chips.EN_GB_ARB
L10N_BASE = chips.L10N_BASE

DEFAULT_URL = "https://github.com/REPLACE_ME/soulflix-app/releases/latest/download/version.json"

# New strings, in order; they follow 04's last key.
AFTER_KEY = "homeCategoriesChip"
L10N_KEYS = {
    "soulflixUpdateTitle": "Update available",
    "soulflixUpdateBody": "A new version of SOULFLIX is ready. Update now?",
    "soulflixUpdateAction": "Update",
    "soulflixUpdateLater": "Later",
}
L10N_DESCRIPTIONS = {
    "soulflixUpdateTitle": "SOULFLIX title of the dialog offering a newer version of the app",
    "soulflixUpdateBody": "SOULFLIX body of the update dialog",
    "soulflixUpdateAction": "SOULFLIX update dialog button that opens the download of the new version",
    "soulflixUpdateLater": "SOULFLIX update dialog button that dismisses it until the next day",
}


def files() -> tuple[str, ...]:
    return (SERVICE, DIALOG, APP, EN_ARB, EN_GB_ARB, L10N_BASE, *chips.l10n_locale_files())


# --- new sources --------------------------------------------------------------

UPDATE_SOURCE = r"""// SOULFLIX: the update check's rules. AppUpdateService (upstream's checker,
// repurposed) asks SoulflixUpdate.fetch for release/version.json instead of
// the upstream project's GitHub releases. Added by 06-update-check.patch.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';

import '../util/app_distribution.dart';

/// What release/version.json says: {"version":"1.0.0","build":1,"apk_url":"..."}.
class SoulflixRelease {
  const SoulflixRelease({
    required this.version,
    required this.build,
    required this.apkUrl,
  });

  final String version;
  final int build;

  /// Where the new APK is (opened in the external browser or Downloader).
  final String apkUrl;

  /// The release in [body], or null if it isn't valid JSON of that shape,
  /// has a version that isn't major.minor.patch, or an apk_url that isn't https.
  static SoulflixRelease? tryParse(String body) {
    try {
      final decoded = jsonDecode(body);
      if (decoded is! Map) return null;
      final version = decoded['version'];
      final apk = decoded['apk_url'];
      if (version is! String || apk is! String) return null;
      if (SoulflixUpdate.parse(version) == null) return null;
      final uri = Uri.tryParse(apk.trim());
      if (uri == null || !uri.isScheme('https') || uri.host.isEmpty) return null;
      final build = decoded['build'];
      return SoulflixRelease(
        version: version.trim(),
        build: build is int ? build : 0,
        apkUrl: uri.toString(),
      );
    } catch (_) {
      return null;
    }
  }
}

abstract final class SoulflixUpdate {
  static const defaultUrl =
      'https://github.com/REPLACE_ME/soulflix-app/releases/latest/download/version.json';

  /// Where version.json is. Release builds pass
  /// --dart-define=SOULFLIX_UPDATE_URL=<the public repo's version.json URL>.
  static const url = String.fromEnvironment(
    'SOULFLIX_UPDATE_URL',
    defaultValue: defaultUrl,
  );

  /// Whether this build checks for updates: Android only (Fire TV, Google TV,
  /// phones), not a Play Store bundle. iOS and tvOS update through TestFlight.
  static bool get supported {
    if (kIsWeb || defaultTargetPlatform != TargetPlatform.android) return false;
    final channel = AppDistribution.channel;
    return channel == DistributionChannel.apk ||
        channel == DistributionChannel.unknown;
  }

  static final _semver = RegExp(
    r'^[vV]?(\d+)\.(\d+)\.(\d+)(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$',
  );

  /// [major, minor, patch] of [raw] ("1.2.3", "v1.2.3", "1.2.3+4"), or null
  /// when it isn't a semantic version.
  static List<int>? parse(String raw) {
    final m = _semver.firstMatch(raw.trim());
    if (m == null) return null;
    final parts = [for (var i = 1; i <= 3; i++) int.tryParse(m.group(i)!)];
    if (parts.contains(null)) return null;
    return [for (final p in parts) p!];
  }

  /// Whether [remote] is a newer version than [local]. A malformed version on
  /// either side, or a pre-release remote ("1.1.0-beta"), is not newer.
  static bool isNewer(String remote, String local) {
    final r = parse(remote);
    final l = parse(local);
    if (r == null || l == null) return false;
    if (remote.contains('-')) return false;
    for (var i = 0; i < 3; i++) {
      if (r[i] != l[i]) return r[i] > l[i];
    }
    return false;
  }

  /// version.json, or null on any failure (offline, timeout, not 2xx, bad
  /// JSON): a failed check is silent.
  static Future<SoulflixRelease?> fetch({
    Uri? uri,
    HttpClient Function()? clientFactory,
  }) async {
    final client = (clientFactory ?? () => HttpClient())()
      ..userAgent = 'SOULFLIXUpdateChecker/1.0'
      ..connectionTimeout = const Duration(seconds: 10);
    try {
      final request = await client.getUrl(uri ?? Uri.parse(url));
      request.headers.set(HttpHeaders.acceptHeader, 'application/json');
      final response = await request.close().timeout(const Duration(seconds: 10));
      if (response.statusCode < 200 || response.statusCode >= 300) {
        await response.drain<void>();
        return null;
      }
      final body = await response
          .transform(utf8.decoder)
          .join()
          .timeout(const Duration(seconds: 10));
      return SoulflixRelease.tryParse(body);
    } catch (_) {
      return null;
    } finally {
      client.close(force: true);
    }
  }
}
"""

PROMPT_SOURCE = r"""// SOULFLIX: the "Update available" dialog and what raises it at launch.
// Added by 06-update-check.patch.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:url_launcher/url_launcher.dart';

import '../data/services/app_update_service.dart';
import '../l10n/app_localizations.dart';

typedef SoulflixUpdateCheck = Future<DesktopUpdateInfo?> Function();
typedef SoulflixUrlLauncher = Future<bool> Function(Uri uri);

Future<bool> _launchExternally(Uri uri) =>
    launchUrl(uri, mode: LaunchMode.externalApplication);

/// "Update available / A new version of SOULFLIX is ready. Update now?" with
/// Update and Later. Update (focused when it opens, so OK on the remote
/// takes it; left goes to Later) opens the APK link outside the app.
Future<void> showSoulflixUpdateDialog(
  BuildContext context,
  DesktopUpdateInfo update, {
  SoulflixUrlLauncher launch = _launchExternally,
}) async {
  final accepted = await showDialog<bool>(
    context: context,
    builder: (ctx) {
      final l10n = AppLocalizations.of(ctx);
      return AlertDialog(
        title: Text(l10n.soulflixUpdateTitle),
        content: Text(l10n.soulflixUpdateBody),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: Text(l10n.soulflixUpdateLater),
          ),
          FilledButton(
            autofocus: true,
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(l10n.soulflixUpdateAction),
          ),
        ],
      );
    },
  );
  if (accepted != true) return;
  try {
    await launch(update.downloadUri);
  } catch (_) {}
}

/// Checks for an update once the launch intro is over and offers it. Draws
/// nothing. Sits in the app shell (app.dart), where the intro (05) plays
/// over the app: the intro ends by 2 s, this waits [afterIntro] after the
/// first frame, so the dialog never shows under or through it.
class SoulflixUpdatePrompt extends StatefulWidget {
  const SoulflixUpdatePrompt({
    super.key,
    required this.dialogContext,
    this.checkForUpdate,
    this.launch = _launchExternally,
    this.afterIntro = defaultAfterIntro,
  });

  static const defaultAfterIntro = Duration(seconds: 3);

  /// A context under the app's navigator, to show the dialog from.
  final BuildContext? Function() dialogContext;

  /// Overrides the lookup in tests. Defaults to the registered
  /// [AppUpdateService]'s once-a-day check.
  final SoulflixUpdateCheck? checkForUpdate;

  final SoulflixUrlLauncher launch;
  final Duration afterIntro;

  @override
  State<SoulflixUpdatePrompt> createState() => _SoulflixUpdatePromptState();
}

class _SoulflixUpdatePromptState extends State<SoulflixUpdatePrompt> {
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      _timer = Timer(widget.afterIntro, () => unawaited(_run()));
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _run() async {
    try {
      final check =
          widget.checkForUpdate ??
          GetIt.instance<AppUpdateService>().checkForUpdateIfDue;
      final update = await check();
      if (!mounted || update == null) return;
      final context = widget.dialogContext();
      if (context == null || !context.mounted) return;
      await showSoulflixUpdateDialog(context, update, launch: widget.launch);
    } catch (_) {}
  }

  @override
  Widget build(BuildContext context) => const SizedBox.shrink();
}
"""


# --- edits --------------------------------------------------------------------

def cut(root: Path, rel: str, start: str, end: str | None, new: str = "") -> None:
    """Replace [start, end) (to end of file when end is None) with new."""
    p = root / rel
    text = p.read_text(encoding="utf-8")
    if text.count(start) != 1 or (end is not None and text.count(end) != 1):
        raise PatchError(f"{rel}: expected one {start!r}" + (f" and one {end!r}" if end else ""))
    a = text.index(start)
    b = len(text) if end is None else text.index(end)
    if b < a:
        raise PatchError(f"{rel}: {end!r} is before {start!r}")
    p.write_text(text[:a] + new + text[b:], encoding="utf-8")


def service_edits(root: Path) -> None:
    r = SERVICE
    edit(root, r, "import 'dart:convert';\nimport 'dart:io';\n\n", "")
    edit(root, r, "import '../../util/app_distribution.dart';\n",
         "import '../../soulflix/soulflix_update.dart';\n"
         "import '../../util/app_distribution.dart';\n")
    edit(root, r,
         "  static const _latestReleaseHost = 'api.github.com';\n"
         "  static const _latestReleasePath = '/repos/Moonfin-Client/Moonfin-Core/releases/latest';\n", "")
    edit(root, r, "  AppUpdateService(this._store, this._userPreferences);\n",
         "  /// The three overrides are for tests: where version.json comes from, the\n"
         "  /// running version, and the clock.\n"
         "  AppUpdateService(\n"
         "    this._store,\n"
         "    this._userPreferences, {\n"
         "    Future<SoulflixRelease?> Function()? fetchRelease,\n"
         "    Future<String> Function()? currentVersion,\n"
         "    DateTime Function()? clock,\n"
         "  }) : _fetchOverride = fetchRelease,\n"
         "       _currentVersionOverride = currentVersion,\n"
         "       _clock = clock;\n")
    edit(root, r, "  final UserPreferences _userPreferences;\n",
         "  final UserPreferences _userPreferences;\n"
         "  final Future<SoulflixRelease?> Function()? _fetchOverride;\n"
         "  final Future<String> Function()? _currentVersionOverride;\n"
         "  final DateTime Function()? _clock;\n")
    # "Later" in the launch dialog asks again tomorrow, so a version already
    # announced is announced again (the day limit still applies).
    edit(root, r,
         "      respectNotificationPreference: true,\n"
         "      suppressIfAlreadyNotified: true,\n",
         "      respectNotificationPreference: true,\n"
         "      suppressIfAlreadyNotified: false,\n")
    edit(root, r, "    if (!AppDistribution.supportsInAppUpdates) {\n",
         "    if (!SoulflixUpdate.supported) {\n")
    edit(root, r, "    final now = DateTime.now().toUtc();\n",
         "    final now = (_clock ?? DateTime.now)().toUtc();\n")
    edit(root, r, "    final release = await _fetchLatestRelease();\n",
         "    final release = await (_fetchOverride ?? SoulflixUpdate.fetch)();\n")
    edit(root, r, "    final currentVersion = await _currentAppVersion();\n",
         "    final currentVersion =\n"
         "        await (_currentVersionOverride ?? _currentAppVersion)();\n")
    edit(root, r, "    if (!_isNewerVersion(release.version, currentVersion)) {\n",
         "    if (!SoulflixUpdate.isNewer(release.version, currentVersion)) {\n")
    edit(root, r,
         "    final asset = _selectAsset(release.assets);\n"
         "    return DesktopUpdateCheckResult(\n"
         "      status: DesktopUpdateCheckStatus.updateAvailable,\n"
         "      update: DesktopUpdateInfo(\n"
         "        version: release.version,\n"
         "        downloadUri: asset != null\n"
         "            ? Uri.parse(asset.downloadUrl)\n"
         "            : Uri.parse(release.releaseNotesUrl),\n"
         "        releaseNotesUrl: release.releaseNotesUrl,\n"
         "      ),\n"
         "    );\n",
         "    return DesktopUpdateCheckResult(\n"
         "      status: DesktopUpdateCheckStatus.updateAvailable,\n"
         "      update: DesktopUpdateInfo(\n"
         "        version: release.version,\n"
         "        downloadUri: Uri.parse(release.apkUrl),\n"
         "        releaseNotesUrl: release.apkUrl,\n"
         "      ),\n"
         "    );\n")
    # Moonfin's GitHub lookup, asset picking and semver code.
    cut(root, r, "  Future<_LatestRelease?> _fetchLatestRelease() async {\n",
        "  String _normalizeVersion(String? raw) {\n")
    cut(root, r, "\nclass _LatestRelease {\n", None)


def dialog_edits(root: Path) -> None:
    r = DIALOG
    edit(root, r, "import 'dart:io';\n", "")
    edit(root, r, "import 'package:path_provider/path_provider.dart';\n", "")
    edit(root, r, "import 'package:url_launcher/url_launcher.dart';\n", "")
    edit(root, r, "import '../../util/platform_detection.dart';\n", "")
    edit(root, r, "import 'track_selector_dialog.dart';\n", "")
    edit(root, r, "import '../../l10n/app_localizations.dart';\n",
         "import '../../l10n/app_localizations.dart';\n"
         "import '../../soulflix/soulflix_update_prompt.dart';\n")
    cut(root, r, "Future<void> showAppUpdateDialog(\n", None,
        "Future<void> showAppUpdateDialog(\n"
        "  BuildContext context,\n"
        "  DesktopUpdateInfo update,\n"
        ") => showSoulflixUpdateDialog(context, update);\n")


def app_edits(root: Path) -> None:
    edit(root, APP, "import 'ui/widgets/app_update_banner.dart';\n", "")
    edit(root, APP, "import 'ui/navigation/app_router.dart';\n",
         "import 'soulflix/soulflix_update_prompt.dart';\n"
         "import 'ui/navigation/app_router.dart';\n")
    edit(root, APP,
         "                                  const Align(\n"
         "                                    alignment: Alignment.topCenter,\n"
         "                                    child: Column(\n"
         "                                      mainAxisSize: MainAxisSize.min,\n"
         "                                      children: [\n"
         "                                        OfflineBanner(),\n"
         "                                        AppUpdateBanner(),\n",
         "                                  Align(\n"
         "                                    alignment: Alignment.topCenter,\n"
         "                                    child: Column(\n"
         "                                      mainAxisSize: MainAxisSize.min,\n"
         "                                      children: [\n"
         "                                        const OfflineBanner(),\n"
         "                                        // SOULFLIX: update prompt in place of upstream's\n"
         "                                        // launch banner.\n"
         "                                        SoulflixUpdatePrompt(\n"
         "                                          dialogContext: () => appRouter\n"
         "                                              .routerDelegate\n"
         "                                              .navigatorKey\n"
         "                                              .currentContext,\n"
         "                                        ),\n")


def l10n_edits(root: Path) -> None:
    p = root / EN_ARB
    text = p.read_text(encoding="utf-8")
    anchor = f'  "@{AFTER_KEY}": {{\n'
    at = text.find(anchor)
    if at < 0 or text.count(anchor) != 1:
        raise PatchError(f"{EN_ARB}: no single @{AFTER_KEY} (is 04 applied?)")
    end = text.index("\n  },\n", at) + len("\n  },\n")
    added = "".join(
        f'  "{k}": {json.dumps(v)},\n'
        f'  "@{k}": {{\n'
        f'    "description": {json.dumps(L10N_DESCRIPTIONS[k])}\n'
        '  },\n'
        for k, v in L10N_KEYS.items())
    p.write_text(text[:end] + added + text[end:], encoding="utf-8")

    gb = root / EN_GB_ARB
    text = gb.read_text(encoding="utf-8")
    if not text.endswith("\n}\n") or f'"{AFTER_KEY}"' not in text:
        raise PatchError(f"{EN_GB_ARB}: unexpected end of file (is 04 applied?)")
    gb.write_text(text[: -len("\n}\n")] + ",\n"
                  + ",\n".join(f'    "{k}": {json.dumps(v)}' for k, v in L10N_KEYS.items())
                  + "\n}\n", encoding="utf-8")

    p = root / L10N_BASE
    text = p.read_text(encoding="utf-8")
    anchor = f"  String get {AFTER_KEY};\n"
    if text.count(anchor) != 1:
        raise PatchError(f"{L10N_BASE}: expected 1 of {anchor!r}")
    added = "".join(
        "\n"
        f"  /// {L10N_DESCRIPTIONS[k]}\n"
        "  ///\n"
        "  /// In en, this message translates to:\n"
        f"  /// **{_dart_str(v)}**\n"
        f"  String get {k};\n"
        for k, v in L10N_KEYS.items())
    p.write_text(text.replace(anchor, anchor + added), encoding="utf-8")

    getters = "\n\n".join(f"  @override\n  String get {k} => {_dart_str(v)};"
                          for k, v in L10N_KEYS.items())
    for rel in chips.l10n_locale_files():
        p = root / rel
        text = p.read_text(encoding="utf-8")
        at = text.find(f"  String get {AFTER_KEY} =>")
        if at < 0:
            raise PatchError(f"{rel}: no {AFTER_KEY} getter (is 04 applied?)")
        header = text.rfind("\nclass ", 0, at)
        if not text.startswith(" extends AppLocalizations {", text.index(" extends", header)):
            raise PatchError(f"{rel}: first {AFTER_KEY} is not in the language's base class")
        end = _after_getter_block(text, rel, at)
        p.write_text(text[:end] + "\n\n" + getters + text[end:], encoding="utf-8")

    en = root / "lib/l10n/app_localizations_en.dart"
    text = en.read_text(encoding="utf-8")
    last = text.rfind("\nclass ")
    if not text.startswith("\nclass AppLocalizationsEnGb extends AppLocalizationsEn {", last):
        raise PatchError("app_localizations_en.dart: en_GB is not the last class")
    if not text.endswith("\n}\n") or f"  String get {AFTER_KEY} =>" not in text[last:]:
        raise PatchError("app_localizations_en.dart: unexpected en_GB class end (is 04 applied?)")
    en.write_text(text[: -len("}\n")] + "\n" + getters + "\n}\n", encoding="utf-8")


def all_edits(root: Path) -> None:
    for rel, src in ((UPDATE_DART, UPDATE_SOURCE), (PROMPT_DART, PROMPT_SOURCE)):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(src, encoding="utf-8")
    service_edits(root)
    dialog_edits(root)
    app_edits(root)
    l10n_edits(root)


# --- driver -------------------------------------------------------------------

def _git(cwd: Path, *args: str) -> str:
    r = subprocess.run(["git", "-c", "user.name=soulflix", "-c", "user.email=soulflix@invalid",
                        "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
                       cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise PatchError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def build_patch() -> str:
    rels = files()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "up"
        for rel in rels:
            src = REPO / "upstream" / rel
            if not src.is_file():
                raise PatchError(f"upstream file missing: {rel}")
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, work / rel)
        _git(work, "init", "-q")
        _git(work, "add", "-A", "-f")
        _git(work, "commit", "-q", "--no-verify", "-m", "upstream")
        # 06 applies on top of 01-05, so author it against their result.
        includes = [f"--include={rel}" for rel in (*rels, UPDATE_DART, PROMPT_DART)]
        for patch in EARLIER_PATCHES:
            _git(work, "apply", "--whitespace=nowarn", *includes, str(patch))
            _git(work, "add", "-A", "-f")
            _git(work, "commit", "-q", "--no-verify", "--allow-empty", "-m", patch.name)
        for rel in (UPDATE_DART, PROMPT_DART):
            if (work / rel).exists():
                raise PatchError(f"{rel} already exists after 01-05")
        all_edits(work)
        _git(work, "add", "-A", "-f")
        return _git(work, "diff", "--cached", "--full-index")


def main() -> int:
    try:
        diff = build_patch()
    except PatchError as e:
        print(f"make_update_check_patch: {e}", file=sys.stderr)
        return 1
    OUT.write_text(diff, encoding="utf-8")
    print(f"make_update_check_patch: wrote {OUT.relative_to(REPO)} "
          f"({diff.count('diff --git')} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
