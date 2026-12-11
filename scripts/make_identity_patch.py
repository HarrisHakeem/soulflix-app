#!/usr/bin/env python3
"""Regenerate branding/patches/01-identity.patch from upstream + config.yaml.

Copies upstream into a temp git repo, makes the SOULFLIX identity edits with
exact-text replacements (each one fails loudly if upstream changed), and
writes `git diff --full-index` so apply_branding.py's `git apply --3way` works.

    python3 scripts/make_identity_patch.py

The patch is committed; this script is only needed when upstream or
branding/config.yaml changes. Images are not patched: see branding/assets-map.yaml.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SOURCE_URL = "https://github.com/REPLACE_ME/soulflix-app"  # TODO: real repo URL
MIN_APPLE_OS = 18.0
VERSION = "1.0.0+1"


class PatchError(Exception):
    pass


def edit(root: Path, rel: str, old: str, new: str, count: int | None = 1) -> None:
    """Replace `old` with `new` in root/rel. `count` = exact number of hits expected (None = 1+)."""
    p = root / rel
    if not p.is_file():
        raise PatchError(f"{rel}: file missing in upstream (edit anchor {old[:60]!r})")
    text = p.read_text()
    n = text.count(old)
    if (count is None and n == 0) or (count is not None and n != count):
        raise PatchError(f"{rel}: expected {count or '1+'} of {old!r}, found {n}")
    p.write_text(text.replace(old, new))


def edit_re(root: Path, rel: str, pattern: str, repl: str) -> None:
    """Regex edit (MULTILINE) that must hit exactly once; `repl` is literal text."""
    p = root / rel
    text, n = re.subn(pattern, lambda m: repl, p.read_text(), flags=re.M)
    if n != 1:
        raise PatchError(f"{rel}: expected 1 match of {pattern!r}, found {n}")
    p.write_text(text)


VERSION_LINE = r"^version: \d+\.\d+\.\d+\+\d+$"


def sub(root: Path, rel: str, pattern: str, repl, min_count: int = 1) -> None:
    p = root / rel
    text, n = re.subn(pattern, repl, p.read_text())
    if n < min_count:
        raise PatchError(f"{rel}: pattern {pattern!r} matched {n} times")
    p.write_text(text)


def check_min_os(root: Path) -> None:
    for rel, key in (("ios/Runner.xcodeproj/project.pbxproj", "IPHONEOS_DEPLOYMENT_TARGET"),
                     ("tvos/Runner.xcodeproj/project.pbxproj", "TVOS_DEPLOYMENT_TARGET")):
        vals = [float(v) for v in re.findall(rf"{key} = ([\d.]+);", (root / rel).read_text())]
        if not vals or min(vals) < MIN_APPLE_OS:
            raise PatchError(f"{rel}: {key} values {vals} below {MIN_APPLE_OS}; add an edit")
    for rel, plat in (("ios/Podfile", "ios"), ("tvos/Podfile", "tvos")):
        m = re.search(rf"platform :{plat}, '([\d.]+)'", (root / rel).read_text())
        if not m or float(m.group(1)) < MIN_APPLE_OS:
            raise PatchError(f"{rel}: platform below {MIN_APPLE_OS}")


# --- English UI strings -----------------------------------------------------
# User-visible "Moonfin" in the English .arb values (and the matching generated
# Dart getters) becomes the app name. Keys are never changed, only values.
# These stay "Moonfin" on purpose, because they really are about Moonfin
# (credits, Moonfin's own services and links, or the server plugin, which is
# still called Moonbase / the Moonfin plugin):
EN_EXCLUDED_KEYS = {
    "sourceCodeUrl": "URL of Moonfin's repository",
    "settingsSupportMoonfin": "credit: donate to the Moonfin developer",
    "settingsPrivacyPolicySubtitle": "links to Moonfin's own privacy policy (moonfin.io)",
    "settingsCheckForUpdatesSubtitle": "checks Moonfin's GitHub releases",
    "savedThemesDescription": "themes come from the Moonfin server plugin",
    "setupMoonbaseHint": "about the Moonbase server plugin",
    "setupMoonbaseIntro": "about the Moonbase server plugin",
    "themeEditorSubtitle": "the Theme Editor is served by the Moonfin server plugin",
    "watchPartyInviteHint": "the invite page is served by the server plugin",
}
# Any other value that mentions these is also left alone (printed when hit).
EN_EXCLUDED_PATTERNS = (r"Moonbase", r"\bplugin\b", r"https?://", r"moonfin\.io")
# Values replaced outright instead of a word swap.
EN_FIXED_VALUES = {
    "themeMoonfin": "Classic",
    "themeMoonfinSubtitle": "The original clean default theme.",
}
EN_L10N = (("app_en.arb", "class AppLocalizationsEn "), ("app_en_GB.arb", "class AppLocalizationsEnGb "))


def en_value_change(key: str, value: str, app_name: str) -> str | None:
    """New value for an English l10n entry, or None to leave it."""
    if key.startswith("@") or "Moonfin" not in value or key in EN_EXCLUDED_KEYS:
        return None
    if key in EN_FIXED_VALUES:
        return EN_FIXED_VALUES[key]
    if any(re.search(pat, value) for pat in EN_EXCLUDED_PATTERNS):
        print(f"  l10n: kept {key!r} (matches an excluded pattern): {value[:70]}")
        return None
    return re.sub(r"\bMoonfin\b", app_name, value)


def rebrand_arb(text: str, app_name: str) -> tuple[str, dict[str, str]]:
    """Rewrite values in .arb text line by line, keeping keys and formatting.

    Returns the new text and {key: new value} for every value changed.
    """
    import json
    data = json.loads(text)
    changed: dict[str, str] = {}
    lines = text.split("\n")
    for i, line in enumerate(lines):
        m = re.match(r'^(\s*)"([^"@][^"]*)": (".*")(,?)$', line)
        if not m or m.group(2) not in data or not isinstance(data[m.group(2)], str):
            continue
        key = m.group(2)
        new = en_value_change(key, data[key], app_name)
        if new is None:
            continue
        lines[i] = f'{m.group(1)}"{key}": {json.dumps(new, ensure_ascii=False)}{m.group(4)}'
        changed[key] = new
    out = "\n".join(lines)
    if json.loads(out).keys() != data.keys():
        raise PatchError("arb keys changed while rebranding")
    return out, changed


def rebrand_l10n_dart(text: str, class_header: str, changed: dict[str, str], app_name: str) -> str:
    """Apply the same value changes to one generated AppLocalizations* class."""
    start = text.index(class_header)
    nxt = text.find("\nclass ", start + 1)
    end = len(text) if nxt == -1 else nxt
    body = text[start:end]
    for key in changed:
        m = re.search(rf"\n  @override\n  String (?:get )?{re.escape(key)}\b", body)
        if not m:
            raise PatchError(f"{class_header.strip()}: no member for {key}")
        stop = body.find("\n  @override", m.end())
        stop = len(body) if stop == -1 else stop
        member = body[m.start():stop]
        if key in EN_FIXED_VALUES:
            new_member, n = re.subn(r"=>\s*'(?:[^'\\]|\\.)*'",
                                    lambda _: "=> " + repr_dart(EN_FIXED_VALUES[key]), member, count=1)
        else:
            new_member = re.sub(r"\bMoonfin\b", app_name, member)
        # The member's name may contain "Moonfin" (e.g. themeMoonfin); its text may not.
        if new_member == member or "Moonfin" in re.sub(rf"\b{re.escape(key)}\b", "", new_member):
            raise PatchError(f"{class_header.strip()}.{key}: could not rewrite {member!r}")
        body = body[:m.start()] + new_member + body[stop:]
    return text[:start] + body + text[end:]


def repr_dart(s: str) -> str:
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'").replace("$", "\\$") + "'"


def rebrand_en_l10n(root: Path, app_name: str) -> None:
    dart_rel = "lib/l10n/app_localizations_en.dart"
    dart = (root / dart_rel).read_text()
    for arb_name, class_header in EN_L10N:
        arb = root / "lib/l10n" / arb_name
        new_text, changed = rebrand_arb(arb.read_text(), app_name)
        arb.write_text(new_text)
        dart = rebrand_l10n_dart(dart, class_header, changed, app_name)
        print(f"  l10n: {arb_name}: {len(changed)} values changed, "
              f"{len(EN_EXCLUDED_KEYS)} keys excluded by name")
    (root / dart_rel).write_text(dart)


def identity_edits(root: Path, app_name: str, bundle_id: str) -> None:
    # --- iOS ---------------------------------------------------------------
    edit(root, "ios/Flutter/Shared.xcconfig",
         "MOONFIN_BUNDLE_IDENTIFIER = org.moonfin.app\nMOONFIN_BUNDLE_DISPLAY_NAME = Moonfin\n",
         f"MOONFIN_BUNDLE_IDENTIFIER = {bundle_id}\nMOONFIN_BUNDLE_DISPLAY_NAME = {app_name}\n")
    plist = "ios/Runner/Info.plist"
    edit(root, plist, "<key>CFBundleName</key>\n\t<string>Moonfin</string>",
         f"<key>CFBundleName</key>\n\t<string>{app_name}</string>")
    edit(root, plist, "<string>org.moonfin.app</string>", f"<string>{bundle_id}</string>")
    # Permission prompts the user sees: "Moonfin needs ..." -> "SOULFLIX needs ...".
    sub(root, plist, r"(<string>[^<]*)\bMoonfin\b([^<]*</string>)",
        lambda m: m.group(0).replace("Moonfin", app_name), min_count=7)
    edit(root, "ios/Runner.xcodeproj/project.pbxproj",
         "PRODUCT_BUNDLE_IDENTIFIER = org.moonfin.app.RunnerTests;",
         f"PRODUCT_BUNDLE_IDENTIFIER = {bundle_id}.RunnerTests;", count=3)
    # Launch screen: dark background, image box sized to the SOULFLIX launch image.
    with Image.open(REPO / "branding/assets/generated/ios/LaunchImage.imageset/LaunchImage.png") as im:
        lw, lh = im.size
    sb = "ios/Runner/Base.lproj/LaunchScreen.storyboard"
    edit(root, sb,
         '<color key="backgroundColor" red="1" green="1" blue="1" alpha="1" colorSpace="custom" customColorSpace="sRGB"/>',
         '<color key="backgroundColor" red="0.039215686274509803" green="0.039215686274509803" '
         'blue="0.047058823529411764" alpha="1" colorSpace="custom" customColorSpace="sRGB"/>')
    edit(root, sb, '<image name="LaunchImage" width="168" height="185"/>',
         f'<image name="LaunchImage" width="{lw}" height="{lh}"/>')

    # --- tvOS (own Xcode project; literals, not xcconfig variables) ----------
    tplist = "tvos/Runner/Info.plist"
    edit(root, tplist, "<key>CFBundleDisplayName</key>\n  <string>Moonfin</string>",
         f"<key>CFBundleDisplayName</key>\n  <string>{app_name}</string>")
    edit(root, tplist, "<key>CFBundleName</key>\n  <string>moonfin</string>",
         f"<key>CFBundleName</key>\n  <string>{app_name}</string>")
    edit(root, tplist, "<string>org.moonfin.app</string>", f"<string>{bundle_id}</string>")
    edit(root, tplist, "<string>Moonfin uses the local network",
         f"<string>{app_name} uses the local network")
    edit(root, "tvos/MoonfinTopShelf/Info.plist", "<string>Moonfin Top Shelf</string>",
         f"<string>{app_name} Top Shelf</string>")
    tpbx = "tvos/Runner.xcodeproj/project.pbxproj"
    edit(root, tpbx, "PRODUCT_BUNDLE_IDENTIFIER = org.moonfin.app.topshelf;",
         f"PRODUCT_BUNDLE_IDENTIFIER = {bundle_id}.topshelf;", count=3)
    edit(root, tpbx, "PRODUCT_BUNDLE_IDENTIFIER = org.moonfin.app;",
         f"PRODUCT_BUNDLE_IDENTIFIER = {bundle_id};", count=3)
    # The app <-> Top Shelf app group must belong to our own team / bundle id.
    group = f"group.{bundle_id}"
    for rel in ("tvos/Runner/Runner.entitlements", "tvos/MoonfinTopShelf/MoonfinTopShelf.entitlements"):
        edit(root, rel, "<string>group.org.moonfin.app</string>", f"<string>{group}</string>")
    for rel in ("tvos/Runner/TopShelfChannel.swift", "tvos/MoonfinTopShelf/ServiceProvider.swift"):
        edit(root, rel, '"group.org.moonfin.app"', f'"{group}"')

    # --- Android (phones, tablets and Android TV share one APK) --------------
    g = "android/app/build.gradle.kts"
    edit(root, g, 'val baseAppId = "org.moonfin.androidtv"', f'val baseAppId = "{bundle_id}"')
    edit(root, g, 'val baseAppName = "Moonfin"', f'val baseAppName = "{app_name}"')
    # google-services.json only has clients for org.moonfin.*, so the plugin would
    # fail the build ("No matching client found"). Push setup is try/caught in
    # Dart, so without it the app simply runs without push (see Task 9).
    edit(root, g,
         '    id("com.google.gms.google-services")\n'
         '        .apply(System.getenv("MOONFIN_TEST_ID_SUFFIX").isNullOrEmpty())\n',
         '    // SOULFLIX: off - google-services.json belongs to Moonfin\'s Firebase\n'
         '    // project and has no client for the SOULFLIX application id.\n'
         '    id("com.google.gms.google-services").apply(false)\n')
    edit(root, "android/app/src/main/res/values/ic_launcher_background.xml",
         '<color name="ic_launcher_background">#0a0a0a</color>',
         '<color name="ic_launcher_background">#0A0A0C</color>')

    # --- Flutter -------------------------------------------------------------
    # Upstream's version line changes every release, so match its shape, not its value.
    edit_re(root, "pubspec.yaml", VERSION_LINE, f"version: {VERSION}")
    l10n = root / "lib/l10n"
    arbs = sorted(l10n.glob("app_*.arb"))
    darts = sorted(l10n.glob("app_localizations_*.dart"))
    for f in arbs:
        if '"appTitle"' not in f.read_text():
            continue  # e.g. app_es_DO.arb falls back to app_es.arb
        edit(root, f"lib/l10n/{f.name}", '"appTitle": "Moonfin",', f'"appTitle": "{app_name}",')
    for f in darts:
        edit(root, f"lib/l10n/{f.name}", "String get appTitle => 'Moonfin';",
             f"String get appTitle => '{app_name}';", count=None)
    rebrand_en_l10n(root, app_name)
    # The player recognises playback_silo's fixed refusal text and swaps in
    # l10n.siloPlaybackUpdateRequired; test/l10n/silo_strings_test.dart checks
    # both say the same in English, so the source text follows the .arb.
    edit(root, "packages/playback_silo/lib/src/silo_media_stream_resolver.dart",
         "'This Silo server needs a newer version of Moonfin to play.';",
         f"'This Silo server needs a newer version of {app_name} to play.';")
    # Upstream's own tests that expect the English strings changed above.
    edit(root, "test/ui/widgets/playback/playback_tab_title_test.dart",
         "Moonfin');", f"{app_name}');", count=4)
    t = "test/util/silo_failure_message_test.dart"
    edit(root, t, "'This Silo server needs a newer version of Moonfin. '",
         f"'This Silo server needs a newer version of {app_name}. '")
    edit(root, t, "'Update Moonfin to use it.'", f"'Update {app_name} to use it.'")
    edit(root, t, "'This Silo server is too old for this version of Moonfin. '",
         f"'This Silo server is too old for this version of {app_name}. '")
    edit(root, "test/playback/audio_handler_car_messages_test.dart",
         "const _signInTitle = 'Sign in to Moonfin on your phone';",
         f"const _signInTitle = 'Sign in to {app_name} on your phone';")
    t = "test/playback/remote_media_notification_service_test.dart"
    edit(root, t, "expect(active.activityLabel, 'Watching on Moonfin');",
         f"expect(active.activityLabel, 'Watching on {app_name}');", count=2)
    edit(root, t, "expect(active.activityLabel, 'Listening on Moonfin');",
         f"expect(active.activityLabel, 'Listening on {app_name}');")
    # Fallback profile name when the server returns none.
    edit(root, "lib/ui/screens/auth/server_select_screen.dart",
         ": 'Moonfin User',", f": '{app_name} User',")
    # Other SOULFLIX devices replace the phrase in live remote search just like
    # Moonfin's (same code), so keep that on now the client name changed.
    edit(root, "lib/ui/widgets/remote_control_dialog.dart",
         "          liveUpdates: (session['Client']?.toString() ?? '')\n"
         "              .toLowerCase()\n"
         "              .contains('moonfin'),\n",
         "          liveUpdates: _isCoreClient(session['Client']?.toString()),\n")
    edit(root, "lib/ui/widgets/remote_control_dialog.dart",
         "import 'remote_navigation_pad.dart';\n",
         "import 'remote_navigation_pad.dart';\n\n"
         "/// Moonfin and builds of it (SOULFLIX) share the receiver behaviour.\n"
         "bool _isCoreClient(String? client) {\n"
         "  final c = (client ?? '').toLowerCase();\n"
         f"  return c.contains('moonfin') || c.contains('{app_name.lower()}');\n"
         "}\n")
    # Remaining user-visible literals.
    edit(root, "lib/ui/screens/after_hours/after_hours_screen.dart",
         "const AhKicker('Moonfin'),", f"const AhKicker('{app_name}'),")
    edit(root, "lib/playback/remote_media_notification_service.dart",
         "title: nowPlaying['Name'] as String? ?? 'Moonfin',",
         f"title: nowPlaying['Name'] as String? ?? '{app_name}',")
    edit(root, "lib/playback/mpris_service.dart",
         "return const DBusString('Moonfin');", f"return const DBusString('{app_name}');")
    # Client name the Jellyfin server shows in Dashboard > Devices / Activity.
    src = (root / "lib/di/injection.dart").read_text()
    a = src.index("String _clientName() {")
    b = src.index("\n}\n", a)
    fn = src[a:b]
    if fn.count("'Moonfin") != 10:
        raise PatchError(f"lib/di/injection.dart: _clientName has {fn.count(chr(39) + 'Moonfin')} names, expected 10")
    (root / "lib/di/injection.dart").write_text(src[:a] + fn.replace("'Moonfin", f"'{app_name}") + src[b:])
    # Sign-in footer said "Moonfin version X"; show "Version X" instead.
    edit(root, "lib/ui/screens/auth/server_select_screen.dart",
         "l10n.appVersionFooter(AppBeta.label(_deviceInfo.appVersion)),",
         "l10n.versionValue(AppBeta.label(_deviceInfo.appVersion)),")
    about_edits(root, app_name)


def about_edits(root: Path, app_name: str) -> None:
    about = "lib/ui/screens/settings/panel/about_category_screen.dart"
    edit(root, about, "part of '../settings_side_panel.dart';\n",
         "part of '../settings_side_panel.dart';\n\n"
         f"// {app_name} source code (GPL-3.0 requires offering it).\n"
         f"const _soulflixSourceUrl = '{SOURCE_URL}';\n")
    edit(root, about,
         "                subtitle: Text(l10n.sourceCodeUrl),\n"
         "                onTap: () => showQrOrLaunch(\n"
         "                  context,\n"
         "                  url: 'https://github.com/Moonfin-Client/Moonfin-Core',\n",
         "                subtitle: const Text(_soulflixSourceUrl),\n"
         "                onTap: () => showQrOrLaunch(\n"
         "                  context,\n"
         "                  url: _soulflixSourceUrl,\n")
    edit(root, about,
         "url: 'https://github.com/Moonfin-Client/Moonfin-Core/issues',",
         "url: '$_soulflixSourceUrl/issues',")
    edit(root, about,
         "          _SectionHeader(l10n.settingsLegal),\n",
         "          const _SectionHeader('Credits'),\n"
         "          adaptiveListSection(\n"
         "            children: [\n"
         "              _TvSettingsListTile(\n"
         "                leading: const Icon(Icons.nightlight_round),\n"
         "                title: const Text('Built on Moonfin'),\n"
         "                subtitle: const Text(\n"
         f"                  '{app_name} is a build of the open-source Moonfin app '\n"
         "                  '(GPL-3.0). Thank you to the Moonfin developers.',\n"
         "                ),\n"
         "                onTap: () => showQrOrLaunch(\n"
         "                  context,\n"
         "                  url: 'https://github.com/Moonfin-Client/Moonfin-Core',\n"
         "                  title: 'Moonfin',\n"
         "                ),\n"
         "              ),\n"
         "              _TvSettingsListTile(\n"
         "                leading: const Icon(Icons.dns_outlined),\n"
         "                title: const Text('Powered by Jellyfin'),\n"
         "                subtitle: const Text('The free software media system'),\n"
         "                onTap: () => showQrOrLaunch(\n"
         "                  context,\n"
         "                  url: 'https://jellyfin.org',\n"
         "                  title: 'Jellyfin',\n"
         "                ),\n"
         "              ),\n"
         "            ],\n"
         "          ),\n"
         "          _SectionHeader(l10n.settingsLegal),\n")


def _git(cwd: Path, *args: str) -> str:
    r = subprocess.run(["git", "-c", "user.name=soulflix", "-c", "user.email=soulflix@invalid",
                        "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
                       cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise PatchError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def main() -> int:
    cfg = yaml.safe_load((REPO / "branding/config.yaml").read_text())
    app_name, bundle_id = cfg["app_name"], cfg["bundle_id"]
    out = REPO / "branding/patches/01-identity.patch"
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "up"
        shutil.copytree(REPO / "upstream", work, symlinks=True, ignore=shutil.ignore_patterns(".git"))
        _git(work, "init", "-q")
        _git(work, "add", "-A", "-f")
        _git(work, "commit", "-q", "--no-verify", "-m", "upstream")
        try:
            check_min_os(work)
            identity_edits(work, app_name, bundle_id)
        except PatchError as e:
            print(f"make_identity_patch: {e}", file=sys.stderr)
            return 1
        diff = _git(work, "diff", "--full-index")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(diff)
    print(f"make_identity_patch: wrote {out.relative_to(REPO)} "
          f"({diff.count('diff --git')} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
