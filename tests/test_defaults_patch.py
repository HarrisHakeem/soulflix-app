from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from apply_branding import apply_branding  # noqa: E402
from make_defaults_patch import build_patch, css_color, theme_dart  # noqa: E402

PATCH = REPO / "branding" / "patches" / "02-defaults.patch"
THEME = json.loads((REPO / "branding" / "theme.json").read_text())


def test_palette_is_the_live_web_theme_verbatim():
    assert THEME["palette"] == {
        "bg": "#0a0a0c",
        "glass": "rgba(38,38,44,.58)",
        "glassHi": "rgba(255,255,255,.14)",
        "line": "rgba(255,255,255,.09)",
        "text": "#f5f5f7",
        "dim": "rgba(235,235,245,.62)",
        "accent": "#DE0506",
    }
    assert THEME["radius"] == 14
    assert THEME["id"] == "soulflix"


@pytest.mark.parametrize("css, argb", [
    ("#0a0a0c", 0xFF0A0A0C),
    ("#DE0506", 0xFFDE0506),
    ("rgba(38,38,44,.58)", 0x9426262C),
    ("rgba(255,255,255,.14)", 0x24FFFFFF),
    ("rgba(255,255,255,.09)", 0x17FFFFFF),
    ("rgba(235,235,245,.62)", 0x9EEBEBF5),
    ("rgba(0, 0, 0, 1)", 0xFF000000),
])
def test_css_color(css, argb):
    assert css_color(css) == argb


@pytest.mark.parametrize("bad", ["#abc", "red", "rgba(1,2,3)", "rgba(300,0,0,1)", "rgba(0,0,0,1.5)"])
def test_css_color_rejects_bad_values(bad):
    with pytest.raises(ValueError):
        css_color(bad)


def test_theme_dart_takes_its_colours_from_the_palette():
    dart = theme_dart(THEME)
    for line in (
        "const soulflixThemeSpec = ThemeSpec(",
        "  id: 'soulflix',",
        "  displayName: 'SOULFLIX',",
        "  isGlass: true,",
        "    background: Color(0xFF0A0A0C),",
        "    surface: Color(0x9426262C),",
        "    surfaceVariant: Color(0x24FFFFFF),",
        "    onSurface: Color(0xFFF5F5F7),",
        "    accent: Color(0xFFDE0506),",
        "    onButtonDisabled: Color(0x9EEBEBF5),",
        "    cardBorder: BorderSide(color: Color(0x17FFFFFF), width: 1),",
        "    cardRadius: BorderRadius.all(Radius.circular(14)),",
    ):
        assert line in dart, line


def test_theme_dart_rejects_an_unknown_token():
    bad = json.loads(json.dumps(THEME))
    bad["tokens"]["colors"]["accent"] = "notAPaletteName"
    with pytest.raises(ValueError):
        theme_dart(bad)


def test_generator_is_deterministic_and_matches_the_committed_patch():
    first = build_patch()
    second = build_patch()
    assert first == second
    assert first == PATCH.read_text()


PATCH_TEXT = PATCH.read_text() if PATCH.exists() else ""


@pytest.mark.parametrize("line", [
    # Theme: a built-in SOULFLIX theme, and the default.
    "+  static const String soulflixId = 'soulflix';",
    "+    soulflixId: soulflixThemeSpec,",
    "+  soulflix,",
    "+    defaultValue: VisualThemeId.soulflix,",
    "+      VisualThemeId.soulflix => ThemeRegistry.soulflixId,",
    "+      ThemeRegistry.soulflixId => VisualThemeId.soulflix,",
    "+            VisualThemeId.soulflix => 'SOULFLIX',",
    # Navigation: Home, Search, Discover (Seerr) pinned; bottom bar on phones is upstream's own default.
    "+    defaultValue: 'search,discover',",
    # Detail screen.
    "+    defaultValue: DetailScreenStyle.modern,",
    # Since You Watched rows 1-3, and their title.
    "+    defaultValue: SinceYouWatchedNumRows.three,",
    '+  "sinceYouWatchedItemRowTitle": "Because you watched {title}",',
    '+  "sinceYouWatchedRowTitle": "Because you watched",',
    "+    return 'Because you watched $title';",
    "+  String get sinceYouWatchedRowTitle => 'Because you watched';",
    # My List (Favorites) rows.
    "+      HomeSectionType.favoriteMovies => 'My List · Movies',",
    "+      HomeSectionType.favoriteSeries => 'My List · Series',",
    # Upstream tests keep their coverage.
    "+      for (var i = 0; i < 6; i++) {",
    "+          matching: find.text('Add Moonbase to your server'),",
    "+      expect(gates.resolvePins(''), [",
    "+  await prefs.set(UserPreferences.visualTheme, VisualThemeId.moonfin);",
    "+        soulflixRows.contains(c.type) ? c.copyWith(enabled: false) : c,",
    "+            // SOULFLIX turns these on by default; keep them out.",
    "+      UserPreferences.bottomNavbarTabs,",
    # Integrations.
    "+  bool get enabled => _store.getBool(_userKey('enabled')) ?? true;",
])
def test_patch_contains(line):
    assert line in PATCH_TEXT


def _block(path: str) -> str:
    return PATCH_TEXT.split(f"diff --git a/{path} ")[1].split("\ndiff --git")[0]


def test_preference_defaults_flip_only_default_values():
    block = _block("lib/preference/user_preferences.dart")
    added = [l for l in block.splitlines() if l.startswith("+") and not l.startswith("+++")]
    removed = [l for l in block.splitlines() if l.startswith("-") and not l.startswith("---")]
    # No key is renamed: every changed line is a defaultValue (or its comment).
    for l in added + removed:
        assert "key:" not in l, l
    for name in ("displayFavoritesRows", "sinceYouWatched1Enabled", "sinceYouWatched2Enabled",
                 "sinceYouWatched3Enabled", "pluginSyncEnabled", "seerrEnabled"):
        assert f"static final {name} = Preference(" in block, name
    assert block.count("+    defaultValue: true,") == 6
    # Rows 4 and 5 stay off: only their declarations may show up, as context.
    assert "since_you_watched_4_enabled" not in "".join(added + removed)


def test_home_sections_enable_my_list_and_three_since_you_watched_rows():
    block = _block("lib/preference/home_section_config.dart")
    assert block.count("+      enabled: true,") == 5
    for t in ("favoriteMovies", "favoriteSeries", "sinceYouWatched1", "sinceYouWatched2", "sinceYouWatched3"):
        assert f"type: HomeSectionType.{t}," in block, t


def test_theme_spec_file_is_added():
    block = _block("packages/design/lib/src/theme/themes/soulflix_theme_spec.dart")
    assert "new file mode 100644" in block
    assert "+    accent: Color(0xFFDE0506)," in block


def test_no_moonfin_in_added_text():
    """Added lines may mention Moonfin only in comments (package:moonfin imports are lowercase)."""
    for l in PATCH_TEXT.splitlines():
        if l.startswith("+") and not l.startswith("+++"):
            code = l.split("//")[0]
            assert "Moonfin" not in code, l


def test_applies_after_identity_against_real_upstream(tmp_path):
    env = tmp_path / "private.env"
    env.write_text("SOULFLIX_SERVER_URL=https://example.invalid:8920\n")
    out = tmp_path / "out"
    try:
        apply_branding(REPO / "upstream", out, REPO / "branding", env)
        prefs = (out / "lib/preference/user_preferences.dart").read_text()
        assert "defaultValue: VisualThemeId.soulflix," in prefs
        assert "defaultValue: 'search,discover'," in prefs
        assert (out / "packages/design/lib/src/theme/themes/soulflix_theme_spec.dart").is_file()
        en = (out / "lib/l10n/app_localizations_en.dart").read_text()
        assert "return 'Because you watched $title';" in en
        # 01 is still in effect underneath.
        assert "String get appTitle => 'SOULFLIX';" in en
        assert (out / "test/soulflix_defaults_test.dart").is_file()
    finally:
        env.unlink()
