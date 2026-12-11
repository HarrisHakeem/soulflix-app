from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from apply_branding import apply_branding  # noqa: E402
from make_top_chips_patch import L10N_KEYS, build_patch, l10n_locale_files  # noqa: E402

PATCH = REPO / "branding" / "patches" / "04-top-chips.patch"
PATCH_TEXT = PATCH.read_text(encoding="utf-8") if PATCH.exists() else ""
HOME = "lib/ui/screens/home/home_screen.dart"
CHIPS = "lib/soulflix/soulflix_top_chips.dart"


def _block(path: str) -> str:
    parts = PATCH_TEXT.split(f"diff --git a/{path} ")
    assert len(parts) == 2, f"{path} not in the patch"
    return parts[1].split("\ndiff --git")[0]


def _added(block: str) -> list[str]:
    return [l[1:] for l in block.splitlines() if l.startswith("+") and not l.startswith("+++")]


def test_labels_are_verbatim():
    # Movies reuses upstream's "movies" key; the other two are new.
    assert L10N_KEYS == {"homeShowsChip": "Shows", "homeCategoriesChip": "Categories"}


def test_generator_is_deterministic_and_matches_the_committed_patch():
    first = build_patch()
    assert first == build_patch()
    assert first == PATCH_TEXT


@pytest.mark.parametrize("line", [
    # The widget: phones only, three chips from the user's libraries.
    "class SoulflixTopChips extends StatelessWidget {",
    "if (!PlatformDetection.useMobileUi) return const SizedBox.shrink();",
    "label: l10n.movies,",
    "label: l10n.homeShowsChip,",
    "label: l10n.homeCategoriesChip,",
    "final movies = _firstOfType(libraries, 'movies');",
    "final shows = _firstOfType(libraries, 'tvshows');",
    # Upstream's own routes: a library tile's route, and the all-genres screen.
    "static String _routeOf(AggregatedLibrary lib) => libraryRoute(",
    "onTap: () => _open(context, Destinations.allGenres),",
    "context.navigateTopLevel(route);",
    # The phone Libraries tab's sources.
    "return getIt<UserViewsRepository>().getUserViews();",
    ".getAggregatedLibraries();",
    # Theme tokens, not literal colours.
    "color: spec.colors.surface,",
    "side: spec.borders.cardBorder,",
    "final radius = spec.borders.chipRadius;",
    "color: spec.colors.onSurface,",
    "if (AppColorScheme.isGlass && GlassSettings.blursBackdrop) {",
    # Home: on phones only, over the top of the list.
    "import '../../../soulflix/soulflix_top_chips.dart';",
    "Widget _soulflixWithTopChips(Widget child, double safeTop) {",
    "if (!PlatformDetection.useMobileUi) return child;",
    "top: safeTop + 8,",
    "fit: StackFit.passthrough,",
    "child: const SoulflixHomeChips(),",
    "PlatformDetection.useMobileUi && !includeMediaBar && !showInfoOverlay;",
    "top: soulflixChipsInTopSlot ? 0.0 : listTopPadding,",
    "return _soulflixWithTopChips(bar, safeTop);",
    "child: _soulflixWithTopChips(",
    "height: listTopPadding,",
    "static void debugClearCache() => _lastLibraries = const [];",
    '"homeShowsChip": "Shows",',
    '"homeCategoriesChip": "Categories",',
    '"homeShowsChip": "Shows",',
    '"homeCategoriesChip": "Categories"',
    "String get homeShowsChip;",
    "String get homeCategoriesChip => 'Categories';",
])
def test_patch_adds(line):
    assert line in [l.strip() for l in _added(PATCH_TEXT)]


def test_home_puts_the_chips_inside_the_lists_first_item():
    """Inside the list, not an overlay above it: drags and pull to refresh
    reach the list and its spinner paints above the chips. The item keeps its
    size, so no row offset moves."""
    block = _block(HOME)
    added = "\n".join(_added(block))
    removed = [l[1:].strip() for l in block.splitlines()
               if l.startswith("-") and not l.startswith("---")]
    # Only these upstream lines change: the list's top padding, the media
    # bar's two returns and nothing else.
    assert sorted(removed) == sorted([
        "top: listTopPadding,",
        "if (_rowPeek == 0) return bar;",
        "child: bar,",
    ])
    assert "AnimatedBuilder" not in added and "_scrollController" not in added
    assert "Positioned(" in added  # only inside _soulflixWithTopChips's Stack
    assert added.count("const SoulflixHomeChips()") == 1
    # Both returns of the media bar item and the top slot wrap their child.
    assert added.count("_soulflixWithTopChips(") == 4  # definition + 3 uses


def test_no_hard_coded_colours_in_the_widget():
    added = "\n".join(_added(_block(CHIPS)))
    assert "Color(0x" not in added and "Colors." not in added


def test_every_language_gets_the_english_text():
    for rel in l10n_locale_files():
        added = _added(_block(rel))
        want = 2 if rel.endswith("_en.dart") else 1  # en and its en_GB subclass
        for key, text in L10N_KEYS.items():
            assert added.count(f"  String get {key} => '{text}';") == want, (rel, key)


def test_no_moonfin_in_added_text():
    for l in PATCH_TEXT.splitlines():
        if l.startswith("+") and not l.startswith("+++"):
            assert "Moonfin" not in l.split("//")[0], l


def test_chips_test_has_the_required_cases():
    text = (REPO / "branding/tests/soulflix_chips_test.dart").read_text(encoding="utf-8")
    for name in ("shows_movies_shows_categories_chips", "movies_opens_first_movies_library",
                 "shows_opens_first_shows_library", "categories_opens_genre_list",
                 "vertical_drag_on_chips_scrolls_the_list",
                 "absent_at_tv_form_factor", "no_shows_chip_without_shows_library"):
        assert f"testWidgets('{name}'" in text, name


def test_shebang_scripts_are_executable_in_git():
    out = subprocess.run(["git", "ls-files", "-s", "scripts/"], cwd=REPO,
                         capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        mode, rel = line.split()[0], line.split()[3]
        if (REPO / rel).read_bytes().startswith(b"#!"):
            assert mode == "100755", rel


def test_applies_after_01_to_03_against_real_upstream(tmp_path):
    env = tmp_path / "private.env"
    env.write_text("SOULFLIX_SERVER_URL=https://example.invalid:8920\n")
    out = tmp_path / "out"
    apply_branding(REPO / "upstream", out, REPO / "branding", env)
    chips = (out / CHIPS).read_text()
    assert "class SoulflixHomeChips extends StatefulWidget {" in chips
    home = (out / HOME).read_text()
    assert "const SoulflixHomeChips()" in home
    en = (out / "lib/l10n/app_localizations_en.dart").read_text(encoding="utf-8")
    # 01 and 03 are still in effect underneath.
    assert "String get appTitle => 'SOULFLIX';" in en
    assert "String get signInTooManySessions =>" in en
    assert "String get homeShowsChip => 'Shows';" in en
    assert (out / "test/soulflix_chips_test.dart").is_file()
    en_arb = json.loads((out / "lib/l10n/app_en.arb").read_text(encoding="utf-8"))
    gb_arb = json.loads((out / "lib/l10n/app_en_GB.arb").read_text(encoding="utf-8"))
    for key, text in L10N_KEYS.items():
        assert en_arb[key] == text and en_arb[f"@{key}"]["description"]
        assert gb_arb[key] == text
    assert en_arb["movies"] == "Movies"
