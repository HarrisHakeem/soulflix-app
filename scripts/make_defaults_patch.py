#!/usr/bin/env python3
"""Regenerate branding/patches/02-defaults.patch: SOULFLIX theme + Netflix-style defaults.

Builds a temp git repo holding only the upstream files this patch touches,
applies 01-identity.patch to them (02 is applied after 01), then makes the
edits below with exact-count replacements that fail loudly if upstream
changed, and writes `git diff --cached --full-index`.

    python3 scripts/make_defaults_patch.py

Sources of truth: branding/theme.json (theme colours; emitted as a Dart
ThemeSpec) and branding/config.yaml (app_name, bottom_tabs). Only built-in
defaults change: a value the user (or the Moonbase server profile) saved
still wins, because UserPreferences only falls back to defaultValue.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "branding/patches/02-defaults.patch"
IDENTITY_PATCH = REPO / "branding/patches/01-identity.patch"
THEME_DART = "packages/design/lib/src/theme/themes/soulflix_theme_spec.dart"

# Every existing upstream file this patch edits. An edit to a file not listed
# here fails (the file is not in the temp repo), so the list stays honest.
FILES = (
    "packages/design/lib/src/theme/theme_registry.dart",
    "lib/preference/preference_constants.dart",
    "lib/preference/user_preferences.dart",
    "lib/preference/seerr_preferences.dart",
    "lib/preference/home_section_config.dart",
    "lib/ui/theme/app_theme_controller.dart",
    "lib/ui/screens/setup/setup_wizard_screen.dart",
    "lib/ui/screens/settings/appearance_theme_screen.dart",
    "lib/ui/screens/home/home_view_model.dart",
    "lib/ui/screens/settings/home_sections_screen.dart",
    "lib/ui/screens/settings/home_rows_image_type_screen.dart",
    "lib/l10n/app_en.arb",
    "lib/l10n/app_localizations.dart",
    "lib/l10n/app_localizations_en.dart",
    # Upstream tests whose fixtures assumed Moonfin's defaults.
    "test/ui/util/home_row_title_localizer_test.dart",
    "test/preference/bottom_nav_tabs_test.dart",
    "test/ui/widgets/bottom_nav/bottom_nav_fakes.dart",
    "test/data/services/plugin_sync_home_rows_test.dart",
    "test/ui/setup_wizard_screen_test.dart",
    "test/ui/screens/settings/home_sections_grouping_test.dart",
    "test/ui/screens/settings/settings_live_preview_test.dart",
    "test/ui/theme/app_theme_controller_oled_test.dart",
)

# config.yaml bottom_tabs name -> BottomNavTab wire name (lib/preference/bottom_nav_tabs.dart).
BOTTOM_TAB_NAMES = {"search": "search", "libraries": "libraries", "favorites": "favorites",
                    "genres": "genres", "livetv": "liveTv", "discover": "discover",
                    "calendar": "calendar"}


class PatchError(Exception):
    pass


# --- colours / theme.json -----------------------------------------------------

def css_color(value: str) -> int:
    """'#rrggbb' or 'rgba(r,g,b,a)' -> 0xAARRGGBB."""
    v = value.strip()
    m = re.fullmatch(r"#([0-9a-fA-F]{6})", v)
    if m:
        return 0xFF000000 | int(m.group(1), 16)
    m = re.fullmatch(r"rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([0-9]*\.?[0-9]+)\s*\)", v)
    if m:
        r, g, b = (int(m.group(i)) for i in (1, 2, 3))
        a = float(m.group(4))
        if max(r, g, b) > 255 or not 0 <= a <= 1:
            raise ValueError(f"colour out of range: {value!r}")
        return (int(a * 255 + 0.5) << 24) | (r << 16) | (g << 8) | b
    raise ValueError(f"not a #rrggbb or rgba() colour: {value!r}")


def _resolve(theme: dict, ref: str) -> str:
    palette = theme["palette"]
    if ref in palette:
        return f"Color(0x{css_color(palette[ref]):08X})"
    if ref.startswith("#") or ref.startswith("rgba("):
        return f"Color(0x{css_color(ref):08X})"
    raise ValueError(f"{ref!r} is neither a palette name nor a colour")


COLOR_TOKENS = (
    "background", "onBackground", "surface", "onSurface", "surfaceVariant", "scrim",
    "accent", "onAccent", "buttonNormal", "buttonFocused", "buttonDisabled", "buttonActive",
    "onButtonNormal", "onButtonFocused", "onButtonDisabled", "inputBackground", "inputFocused",
    "inputBorder", "inputBorderFocused", "rangeTrack", "rangeProgress", "rangeThumb",
    "seekbarBuffered", "badgeBackground", "onBadge", "badgeUnplayed", "badgeWatched",
    "recordingActive", "recordingScheduled",
)
SEMANTIC_TOKENS = ("statusAvailable", "statusRequested", "statusPending", "statusDownloading",
                   "statusError", "mediaTypeBadgeMovie", "mediaTypeBadgeShow")


def _dart_str(s: str) -> str:
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'").replace("$", "\\$") + "'"


def _num(x) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def theme_dart(theme: dict) -> str:
    """The Dart ThemeSpec for theme.json (only reads palette names / literal colours)."""
    tok = theme["tokens"]
    colors, semantic, borders = tok["colors"], tok["semantic"], tok["borders"]
    if set(colors) != set(COLOR_TOKENS):
        raise ValueError(f"theme.json colors must be exactly {COLOR_TOKENS}")
    if set(semantic) != set(SEMANTIC_TOKENS):
        raise ValueError(f"theme.json semantic must be exactly {SEMANTIC_TOKENS}")

    def side(spec: dict) -> str:
        return f"BorderSide(color: {_resolve(theme, spec['color'])}, width: {_num(spec['width'])})"

    def radius(r) -> str:
        return f"BorderRadius.all(Radius.circular({_num(r)}))"

    glow = []
    for g in borders["focusGlow"]:
        extra = f", spreadRadius: {_num(g['spreadRadius'])}" if "spreadRadius" in g else ""
        glow.append(f"      BoxShadow(color: {_resolve(theme, g['color'])}, "
                    f"blurRadius: {_num(g['blurRadius'])}{extra}),")
    lines = [
        "// GENERATED by scripts/make_defaults_patch.py from branding/theme.json.",
        "// Edit theme.json and regenerate; do not edit by hand.",
        "import 'package:flutter/material.dart';",
        "",
        "import '../theme_spec.dart';",
        "",
        "const soulflixThemeSpec = ThemeSpec(",
        f"  id: {_dart_str(theme['id'])},",
        f"  displayName: {_dart_str(theme['displayName'])},",
        f"  description: {_dart_str(theme['description'])},",
        f"  isGlass: {'true' if theme['isGlass'] else 'false'},",
        f"  transparentNavbarSurface: {'true' if theme['transparentNavbarSurface'] else 'false'},",
        "  semantic: ThemeSemanticTokens(",
        *[f"    {k}: {_resolve(theme, semantic[k])}," for k in SEMANTIC_TOKENS],
        "  ),",
        "  colors: ThemeColorTokens(",
        *[f"    {k}: {_resolve(theme, colors[k])}," for k in COLOR_TOKENS],
        "  ),",
        "  borders: ThemeBorderTokens(",
        f"    cardBorder: {side(borders['cardBorder'])},",
        f"    chipBorder: {side(borders['chipBorder'])},",
        f"    focusBorder: {side(borders['focusBorder'])},",
        f"    navBorder: {side(borders['navBorder'])},",
        f"    cardRadius: {radius(theme['radius'])},",
        f"    chipRadius: {radius(borders['chipRadius'])},",
        f"    chipBackground: {_resolve(theme, borders['chipBackground'])},",
        "    focusGlow: [",
        *glow,
        "    ],",
        "  ),",
        ");",
        "",
    ]
    return "\n".join(lines)


# --- edit helpers -------------------------------------------------------------

def edit(root: Path, rel: str, old: str, new: str, count: int = 1) -> None:
    p = root / rel
    if not p.is_file():
        raise PatchError(f"{rel}: not in FILES (or missing upstream)")
    text = p.read_text(encoding="utf-8")
    n = text.count(old)
    if n != count:
        raise PatchError(f"{rel}: expected {count} of {old!r}, found {n}")
    p.write_text(text.replace(old, new), encoding="utf-8")


def set_default(root: Path, rel: str, name: str, old: str, new: str) -> None:
    """Change `defaultValue: old` to `new` inside `static final <name> = (Enum)Preference(...)`."""
    p = root / rel
    text = p.read_text(encoding="utf-8")
    m = list(re.finditer(rf"\n  static final {re.escape(name)} = (?:Enum)?Preference\(\n", text))
    if len(m) != 1:
        raise PatchError(f"{rel}: expected one declaration of {name}, found {len(m)}")
    start = m[0].end()
    end = text.index("\n  );\n", start)
    block = text[start:end]
    if block.count(old) != 1:
        raise PatchError(f"{rel}: {name}: expected one {old!r} in {block!r}")
    p.write_text(text[:start] + block.replace(old, new) + text[end:], encoding="utf-8")


def enable_section(root: Path, type_name: str) -> None:
    edit(root, "lib/preference/home_section_config.dart",
         f"      type: HomeSectionType.{type_name},\n      enabled: false,\n",
         f"      type: HomeSectionType.{type_name},\n      enabled: true,\n")


# --- the edits ----------------------------------------------------------------

def theme_edits(root: Path, theme: dict, app_name: str) -> None:
    (root / THEME_DART).write_text(theme_dart(theme), encoding="utf-8")
    reg = "packages/design/lib/src/theme/theme_registry.dart"
    edit(root, reg, "import 'themes/eightbit_hero_theme_spec.dart';\n",
         "import 'themes/eightbit_hero_theme_spec.dart';\nimport 'themes/soulflix_theme_spec.dart';\n")
    edit(root, reg, "  static const String eightbitHeroId = '8bit_hero';\n",
         "  static const String eightbitHeroId = '8bit_hero';\n"
         f"  static const String soulflixId = {_dart_str(theme['id'])};\n")
    edit(root, reg, "    eightbitHeroId,\n  };\n", "    eightbitHeroId,\n    soulflixId,\n  };\n")
    edit(root, reg, "    eightbitHeroId: eightbitHeroThemeSpec,\n",
         "    eightbitHeroId: eightbitHeroThemeSpec,\n    soulflixId: soulflixThemeSpec,\n")

    # Appended, so the existing values keep their names and positions (synced by name).
    edit(root, "lib/preference/preference_constants.dart",
         "enum VisualThemeId {\n  moonfin,\n  neonPulse,\n  glass,\n  eightbitHero,\n}\n",
         "enum VisualThemeId {\n  moonfin,\n  neonPulse,\n  glass,\n  eightbitHero,\n  soulflix,\n}\n")

    ctl = "lib/ui/theme/app_theme_controller.dart"
    edit(root, ctl, "      VisualThemeId.eightbitHero => ThemeRegistry.eightbitHeroId,\n",
         "      VisualThemeId.eightbitHero => ThemeRegistry.eightbitHeroId,\n"
         "      VisualThemeId.soulflix => ThemeRegistry.soulflixId,\n")
    edit(root, ctl, "      ThemeRegistry.eightbitHeroId => VisualThemeId.eightbitHero,\n",
         "      ThemeRegistry.eightbitHeroId => VisualThemeId.eightbitHero,\n"
         "      ThemeRegistry.soulflixId => VisualThemeId.soulflix,\n")
    edit(root, ctl, "      VisualThemeId.eightbitHero => AppTheme.eightBitGold,\n",
         "      VisualThemeId.eightbitHero => AppTheme.eightBitGold,\n"
         "      VisualThemeId.soulflix => AppTheme.white,\n")
    # A theme that disappeared (e.g. a removed server theme) falls back to SOULFLIX.
    edit(root, ctl, "      await applyThemeSelection(prefs, VisualThemeId.moonfin);\n",
         "      await applyThemeSelection(prefs, VisualThemeId.soulflix);\n")

    wiz = "lib/ui/screens/setup/setup_wizard_screen.dart"
    edit(root, wiz, "      for (final theme in VisualThemeId.values)\n",
         "      // SOULFLIX first, then the rest in their usual order.\n"
         "      for (final theme in [\n"
         "        VisualThemeId.soulflix,\n"
         "        ...VisualThemeId.values.where((t) => t != VisualThemeId.soulflix),\n"
         "      ])\n")
    edit(root, wiz, "            VisualThemeId.eightbitHero => l10n.theme8BitHero,\n",
         "            VisualThemeId.eightbitHero => l10n.theme8BitHero,\n"
         f"            VisualThemeId.soulflix => {_dart_str(app_name)},\n")

    app = "lib/ui/screens/settings/appearance_theme_screen.dart"
    edit(root, app, "      ThemeRegistry.eightbitHeroId => l10n.theme8BitHero,\n",
         "      ThemeRegistry.eightbitHeroId => l10n.theme8BitHero,\n"
         f"      ThemeRegistry.soulflixId => {_dart_str(app_name)},\n")
    edit(root, app, "      ThemeRegistry.eightbitHeroId => l10n.theme8BitHeroSubtitle,\n",
         "      ThemeRegistry.eightbitHeroId => l10n.theme8BitHeroSubtitle,\n"
         "      ThemeRegistry.soulflixId => spec.description,\n")
    edit(root, app, "    if (id == ThemeRegistry.moonfinId) return 0;\n",
         "    if (id == ThemeRegistry.soulflixId) return -1;\n"
         "    if (id == ThemeRegistry.moonfinId) return 0;\n")

    set_default(root, "lib/preference/user_preferences.dart", "visualTheme",
                "defaultValue: PlatformDetection.isApple || PlatformDetection.isAppleTV\n"
                "        ? VisualThemeId.glass\n"
                "        : VisualThemeId.moonfin,",
                "defaultValue: VisualThemeId.soulflix,")


def pref_edits(root: Path, bottom_tabs: list[str]) -> None:
    up = "lib/preference/user_preferences.dart"
    if not bottom_tabs or bottom_tabs[0] != "home":
        raise PatchError("config.yaml bottom_tabs must start with home (always shown first)")
    try:
        pins = [BOTTOM_TAB_NAMES[t.lower()] for t in bottom_tabs[1:]]
    except KeyError as e:
        raise PatchError(f"config.yaml bottom_tabs: unknown tab {e}") from e
    if not 1 <= len(pins) <= 3:
        raise PatchError("config.yaml bottom_tabs: 1-3 tabs after home (kMaxPinnedBottomNavTabs)")
    # Home and You are always on the bar; these are pinned between them.
    set_default(root, up, "bottomNavbarTabs", "defaultValue: '',",
                f"defaultValue: '{','.join(pins)}',")
    set_default(root, up, "detailScreenStyle",
                "defaultValue: PlatformDetection.useMobileUi\n"
                "        ? DetailScreenStyle.modern\n"
                "        : DetailScreenStyle.frost,",
                "defaultValue: DetailScreenStyle.modern,")
    for name in ("displayFavoritesRows", "sinceYouWatched1Enabled", "sinceYouWatched2Enabled",
                 "sinceYouWatched3Enabled", "pluginSyncEnabled", "seerrEnabled"):
        set_default(root, up, name, "defaultValue: false,", "defaultValue: true,")
    set_default(root, up, "sinceYouWatchedNumRows", "defaultValue: SinceYouWatchedNumRows.one,",
                "defaultValue: SinceYouWatchedNumRows.three,")
    # Seerr keeps a second, per-account switch next to the synced one; on too,
    # so the two agree before the plugin ever answers.
    edit(root, "lib/preference/seerr_preferences.dart",
         "  bool get enabled => _store.getBool(_userKey('enabled')) ?? false;\n",
         "  bool get enabled => _store.getBool(_userKey('enabled')) ?? true;\n")
    for t in ("favoriteMovies", "favoriteSeries", "sinceYouWatched1", "sinceYouWatched2",
              "sinceYouWatched3"):
        enable_section(root, t)


def my_list_edits(root: Path) -> None:
    edit(root, "lib/ui/screens/home/home_view_model.dart",
         "    final filter = _favoriteFilterForSection(type);\n"
         "    return 'Favorite ${filter.displayName}';\n",
         "    final filter = _favoriteFilterForSection(type);\n"
         "    // SOULFLIX: the movie and series favourites are the \"My List\" rows.\n"
         "    return switch (type) {\n"
         "      HomeSectionType.favoriteMovies ||\n"
         "      HomeSectionType.favoriteSeries => 'My List · ${filter.displayName}',\n"
         "      _ => 'Favorite ${filter.displayName}',\n"
         "    };\n")
    for rel, ind in (("lib/ui/screens/settings/home_sections_screen.dart", "      "),
                     ("lib/ui/screens/settings/home_rows_image_type_screen.dart", "        ")):
        edit(root, rel,
             f"{ind}HomeSectionType.favoriteMovies =>\n"
             f"{ind}  'Favorite ${{FavoriteTypeFilter.movie.displayName}}',\n"
             f"{ind}HomeSectionType.favoriteSeries =>\n"
             f"{ind}  'Favorite ${{FavoriteTypeFilter.series.displayName}}',\n",
             f"{ind}HomeSectionType.favoriteMovies => 'My List · Movies',\n"
             f"{ind}HomeSectionType.favoriteSeries => 'My List · Series',\n")


def l10n_edits(root: Path) -> None:
    # Keys stay; only the English values change. en_GB has no own value for
    # these and inherits AppLocalizationsEn.
    arb = "lib/l10n/app_en.arb"
    edit(root, arb, '  "sinceYouWatchedRowTitle": "Since you watched",\n',
         '  "sinceYouWatchedRowTitle": "Because you watched",\n')
    edit(root, arb, '  "sinceYouWatchedItemRowTitle": "Since you watched \\"{title}\\"",\n',
         '  "sinceYouWatchedItemRowTitle": "Because you watched {title}",\n')
    en = "lib/l10n/app_localizations_en.dart"
    edit(root, en, "  String get sinceYouWatchedRowTitle => 'Since you watched';\n",
         "  String get sinceYouWatchedRowTitle => 'Because you watched';\n")
    edit(root, en, "    return 'Since you watched \\\"$title\\\"';\n",
         "    return 'Because you watched $title';\n")
    base = "lib/l10n/app_localizations.dart"
    edit(root, base, "  /// **'Since you watched'**\n  String get sinceYouWatchedRowTitle;\n",
         "  /// **'Because you watched'**\n  String get sinceYouWatchedRowTitle;\n")
    edit(root, base, "  /// **'Since you watched \\\"{title}\\\"'**\n",
         "  /// **'Because you watched {title}'**\n")


def upstream_test_edits(root: Path) -> None:
    edit(root, "test/ui/util/home_row_title_localizer_test.dart",
         "    test('reads the same in English as before', () {\n"
         "      expect(\n"
         "        titleOf('Since you watched \"Dune\"', english: true),\n"
         "        'Since you watched \"Dune\"',\n"
         "      );\n"
         "      expect(titleOf('Since you watched', english: true), 'Since you watched');\n",
         "    test('reads \"Because you watched\" in English (SOULFLIX)', () {\n"
         "      expect(\n"
         "        titleOf('Since you watched \"Dune\"', english: true),\n"
         "        'Because you watched Dune',\n"
         "      );\n"
         "      expect(titleOf('Since you watched', english: true), 'Because you watched');\n")
    edit(root, "test/preference/bottom_nav_tabs_test.dart",
         "      expect(gates.resolvePins(prefs.get(UserPreferences.bottomNavbarTabs)), [\n"
         "        BottomNavTab.search,\n"
         "        BottomNavTab.libraries,\n"
         "        BottomNavTab.genres,\n"
         "      ]);\n",
         "      // SOULFLIX pins Search and Discover by default; Discover needs Seerr,\n"
         "      // which this account doesn't have, so only Search is left.\n"
         "      expect(gates.resolvePins(prefs.get(UserPreferences.bottomNavbarTabs)), [\n"
         "        BottomNavTab.search,\n"
         "      ]);\n"
         "      // Automatic pins still follow the toggles.\n"
         "      expect(gates.resolvePins(''), [\n"
         "        BottomNavTab.search,\n"
         "        BottomNavTab.libraries,\n"
         "        BottomNavTab.genres,\n"
         "      ]);\n")
    edit(root, "test/ui/widgets/bottom_nav/bottom_nav_fakes.dart",
         "  await prefs.set(UserPreferences.bottomNavbarStyle, style);\n"
         "  return (prefs: prefs, playback: playback);\n",
         "  await prefs.set(UserPreferences.bottomNavbarStyle, style);\n"
         "  // These tests cover Moonfin's automatic pins; SOULFLIX's default pins them.\n"
         "  await prefs.set(UserPreferences.bottomNavbarTabs, '');\n"
         "  return (prefs: prefs, playback: playback);\n")
    edit(root, "test/data/services/plugin_sync_home_rows_test.dart",
         "    prefs = UserPreferences(store);\n\n    final session = _MockSessionRepository();\n",
         "    prefs = UserPreferences(store);\n"
         "    // These tests start from Moonfin's one Since You Watched row; SOULFLIX\n"
         "    // ships three.\n"
         "    await prefs.set(\n"
         "      UserPreferences.sinceYouWatchedNumRows,\n"
         "      SinceYouWatchedNumRows.one,\n"
         "    );\n"
         "    for (final pref in [\n"
         "      UserPreferences.sinceYouWatched1Enabled,\n"
         "      UserPreferences.sinceYouWatched2Enabled,\n"
         "      UserPreferences.sinceYouWatched3Enabled,\n"
         "    ]) {\n"
         "      await prefs.set(pref, false);\n"
         "    }\n\n"
         "    final session = _MockSessionRepository();\n")
    # Under flutter test the platform is Android, so upstream starts on Moonfin
    # (index 0 of 4): 3 presses down the themes, then the Playback header and
    # the Moonbase row. SOULFLIX is inserted first and selected, so it is one
    # more theme to pass: 6. The focus check makes a wrong count fail here
    # rather than on the dialog text.
    edit(root, "test/ui/setup_wizard_screen_test.dart",
         "      for (var i = 0; i < 5; i++) {\n"
         "        await press(tester, LogicalKeyboardKey.arrowDown);\n"
         "      }\n"
         "      await press(tester, LogicalKeyboardKey.enter);\n",
         "      // SOULFLIX adds a theme ahead of the others, so one more press.\n"
         "      for (var i = 0; i < 6; i++) {\n"
         "        await press(tester, LogicalKeyboardKey.arrowDown);\n"
         "      }\n"
         "      final focused = FocusManager.instance.primaryFocus?.context;\n"
         "      expect(\n"
         "        find.descendant(\n"
         "          of: find.byElementPredicate((e) => e == focused),\n"
         "          matching: find.text('Add Moonbase to your server'),\n"
         "        ),\n"
         "        findsOneWidget,\n"
         "        reason: 'the Moonbase row should hold focus before Enter',\n"
         "      );\n"
         "      await press(tester, LogicalKeyboardKey.enter);\n")


# Rows SOULFLIX turns on that Moonfin ships off (see pref_edits).
_SOULFLIX_ROWS_DART = (
    "HomeSectionType.favoriteMovies,\n"
    "HomeSectionType.favoriteSeries,\n"
    "HomeSectionType.sinceYouWatched1,\n"
    "HomeSectionType.sinceYouWatched2,\n"
    "HomeSectionType.sinceYouWatched3,\n"
)


def _indent(block: str, n: int) -> str:
    return "".join(" " * n + line + "\n" for line in block.splitlines())


def upstream_test_edits_round2(root: Path) -> None:
    """Tests from the Mac run (checkpoint 2) that relied on Moonfin's defaults.

    Each one pins the Moonfin default it was written against, so the test keeps
    checking what it was about.
    """
    # Drags across Moonfin's four default rows by index.
    g = "test/ui/screens/settings/home_sections_grouping_test.dart"
    edit(root, g, "import 'package:moonfin/l10n/app_localizations.dart';\n",
         "import 'package:moonfin/l10n/app_localizations.dart';\n"
         "import 'package:moonfin/preference/home_section_config.dart';\n")
    edit(root, g,
         "    await prefs.set(UserPreferences.displayCollectionsRows, true);\n"
         "    GetIt.instance.registerSingleton<UserPreferences>(prefs);\n",
         "    await prefs.set(UserPreferences.displayCollectionsRows, true);\n"
         "    // These tests reorder Moonfin's four default rows. SOULFLIX also turns\n"
         "    // on My List and three Since You Watched rows, so put those back off.\n"
         "    const soulflixRows = {\n"
         + _indent(_SOULFLIX_ROWS_DART, 6) +
         "    };\n"
         "    await prefs.setHomeSectionsConfig([\n"
         "      for (final c in HomeSectionConfig.defaults())\n"
         "        soulflixRows.contains(c.type) ? c.copyWith(enabled: false) : c,\n"
         "    ]);\n"
         "    await prefs.set(UserPreferences.displayFavoritesRows, false);\n"
         "    GetIt.instance.registerSingleton<UserPreferences>(prefs);\n")

    lp = "test/ui/screens/settings/settings_live_preview_test.dart"
    # Automatic pins (from the nav button switches) are what this test covers.
    edit(root, lp,
         "  testWidgets('the bottom navbar takes its tabs from the button switches', (\n"
         "    tester,\n"
         "  ) async {\n",
         "  testWidgets('the bottom navbar takes its tabs from the button switches', (\n"
         "    tester,\n"
         "  ) async {\n"
         "    // SOULFLIX pins its own tabs by default; Moonfin's automatic ones are\n"
         "    // what follow the switches.\n"
         "    await GetIt.instance<UserPreferences>().set(\n"
         "      UserPreferences.bottomNavbarTabs,\n"
         "      '',\n"
         "    );\n")
    # homeRows() means "only these rows": a saved layout gets missing built-ins
    # appended with their default state, and SOULFLIX's are on.
    edit(root, lp,
         "            for (final (order, type) in on.indexed)\n"
         "              HomeSectionConfig(type: type, order: order),\n"
         "          ]),\n",
         "            for (final (order, type) in on.indexed)\n"
         "              HomeSectionConfig(type: type, order: order),\n"
         "            // SOULFLIX turns these on by default; keep them out.\n"
         "            for (final type in const [\n"
         + _indent(_SOULFLIX_ROWS_DART, 14) +
         "            ])\n"
         "              if (!on.contains(type))\n"
         "                HomeSectionConfig(\n"
         "                  type: type,\n"
         "                  enabled: false,\n"
         "                  order: on.length + type.index,\n"
         "                ),\n"
         "          ]),\n")

    # Full crush of surface and card is the non-glass behaviour; glass themes
    # (SOULFLIX included) keep their panes by design (oled_derivation.dart).
    edit(root, "test/ui/theme/app_theme_controller_oled_test.dart",
         "  await store.init();\n  return UserPreferences(store);\n}\n",
         "  await store.init();\n"
         "  final prefs = UserPreferences(store);\n"
         "  // Written against Moonfin's flat default theme. SOULFLIX's is glass,\n"
         "  // which OLED Mode deliberately crushes only halfway.\n"
         "  await prefs.set(UserPreferences.visualTheme, VisualThemeId.moonfin);\n"
         "  return prefs;\n"
         "}\n")


def all_edits(root: Path, theme: dict, cfg: dict) -> None:
    theme_edits(root, theme, cfg["app_name"])
    pref_edits(root, list(cfg["bottom_tabs"]))
    my_list_edits(root)
    l10n_edits(root)
    upstream_test_edits(root)
    upstream_test_edits_round2(root)


# --- driver -------------------------------------------------------------------

def _git(cwd: Path, *args: str) -> str:
    r = subprocess.run(["git", "-c", "user.name=soulflix", "-c", "user.email=soulflix@invalid",
                        "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
                       cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise PatchError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def build_patch() -> str:
    cfg = yaml.safe_load((REPO / "branding/config.yaml").read_text())
    theme = json.loads((REPO / cfg.get("theme_file", "branding/theme.json")).read_text())
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "up"
        for rel in FILES:
            src = REPO / "upstream" / rel
            if not src.is_file():
                raise PatchError(f"upstream file missing: {rel}")
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, work / rel)
        _git(work, "init", "-q")
        _git(work, "add", "-A", "-f")
        _git(work, "commit", "-q", "--no-verify", "-m", "upstream")
        # 02 applies on top of 01, so author it against 01's result.
        includes = [f"--include={rel}" for rel in FILES]
        _git(work, "apply", "--whitespace=nowarn", *includes, str(IDENTITY_PATCH))
        _git(work, "add", "-A", "-f")
        _git(work, "commit", "-q", "--no-verify", "--allow-empty", "-m", "identity")
        (work / THEME_DART).parent.mkdir(parents=True, exist_ok=True)
        all_edits(work, theme, cfg)
        _git(work, "add", "-A", "-f")
        return _git(work, "diff", "--cached", "--full-index")


def main() -> int:
    try:
        diff = build_patch()
    except (PatchError, ValueError) as e:
        print(f"make_defaults_patch: {e}", file=sys.stderr)
        return 1
    OUT.write_text(diff, encoding="utf-8")
    print(f"make_defaults_patch: wrote {OUT.relative_to(REPO)} ({diff.count('diff --git')} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
