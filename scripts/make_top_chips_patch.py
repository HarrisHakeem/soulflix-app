#!/usr/bin/env python3
"""Regenerate branding/patches/04-top-chips.patch: Movies / Shows / Categories.

Builds a temp git repo holding only the upstream files this patch touches,
applies 01-identity, 02-defaults and 03-locked-server to them (04 is applied
after all three), makes the edits below with exact-count replacements that
fail loudly if upstream changed, and writes `git diff --cached --full-index`.

    python3 scripts/make_top_chips_patch.py

On phones (PlatformDetection.useMobileUi: hidden on TV and the desktop
layout) Home gets a row of three glass pill chips at the top, inside the
list's first item (over the media bar, or in the top slot without one):
  - Movies opens the user's first movies library, Shows the first tvshows
    library, through upstream's libraryRoute (what a library tile opens);
  - Categories opens upstream's all-genres screen (Destinations.allGenres,
    the Genres tab), which covers movies and series in every library.
A user without a movies (or tvshows) library gets no Movies (Shows) chip;
without either, and no mixed library that could hold genres, no row.
The libraries come from the same place as the phone's Libraries tab.
Movies uses upstream's `movies` string; Shows and Categories are new keys
(en + en_GB; every other language gets the English text).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "branding/patches/04-top-chips.patch"
EARLIER_PATCHES = (REPO / "branding/patches/01-identity.patch",
                   REPO / "branding/patches/02-defaults.patch",
                   REPO / "branding/patches/03-locked-server.patch")
CHIPS_DART = "lib/soulflix/soulflix_top_chips.dart"

HOME = "lib/ui/screens/home/home_screen.dart"
EN_ARB = "lib/l10n/app_en.arb"
EN_GB_ARB = "lib/l10n/app_en_GB.arb"
L10N_BASE = "lib/l10n/app_localizations.dart"

# New strings, in order. "Movies" is upstream's own `movies` key.
L10N_KEYS = {"homeShowsChip": "Shows", "homeCategoriesChip": "Categories"}
L10N_DESCRIPTIONS = {
    "homeShowsChip": "SOULFLIX Home chip (phones) that opens the first TV shows library",
    "homeCategoriesChip": "SOULFLIX Home chip (phones) that opens the genre list for all libraries",
}
# 03-locked-server's key; ours follow it in the arb and the generated files.
AFTER_KEY = "signInTooManySessions"


class PatchError(Exception):
    pass


def l10n_locale_files() -> list[str]:
    """Every generated per-language file (app_localizations_xx.dart), sorted."""
    files = sorted(p.name for p in (REPO / "upstream/lib/l10n").glob("app_localizations_*.dart"))
    if not files:
        raise PatchError("no generated l10n files under upstream/lib/l10n")
    return [f"lib/l10n/{f}" for f in files]


def files() -> tuple[str, ...]:
    # Every existing upstream file this patch edits.
    return (HOME, EN_ARB, EN_GB_ARB, L10N_BASE, *l10n_locale_files())


def edit(root: Path, rel: str, old: str, new: str, count: int = 1) -> None:
    p = root / rel
    if not p.is_file():
        raise PatchError(f"{rel}: not in FILES (or missing upstream)")
    text = p.read_text(encoding="utf-8")
    n = text.count(old)
    if n != count:
        raise PatchError(f"{rel}: expected {count} of {old!r}, found {n}")
    p.write_text(text.replace(old, new), encoding="utf-8")


def insert_after(root: Path, rel: str, anchor: str, added: str) -> None:
    edit(root, rel, anchor, anchor + added)


def insert_before(root: Path, rel: str, anchor: str, added: str) -> None:
    edit(root, rel, anchor, added + anchor)


# --- the chips ------------------------------------------------------------------

CHIPS_SOURCE = """\
// SOULFLIX: Movies / Shows / Categories chips at the top of Home, on phones
// only (PlatformDetection.useMobileUi, so not on TV or the desktop layout).
// Added by 04-top-chips.patch.
import 'dart:async';
import 'dart:ui' show ImageFilter;

import 'package:flutter/foundation.dart' show visibleForTesting;
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:moonfin_design/moonfin_design.dart';

import '../data/models/aggregated_library.dart';
import '../data/repositories/multi_server_repository.dart';
import '../data/repositories/user_views_repository.dart';
import '../data/services/library_scope_service.dart';
import '../l10n/app_localizations.dart';
import '../preference/user_preferences.dart';
import '../ui/navigation/destinations.dart';
import '../util/game_library.dart';
import '../util/platform_detection.dart';

/// The chips for [libraries]: Movies opens the first movies library, Shows the
/// first TV shows library (each only when there is one), and Categories the
/// genre list across all libraries. Nothing at all off phones, or when none
/// of the libraries holds movies or shows.
class SoulflixTopChips extends StatelessWidget {
  const SoulflixTopChips({super.key, required this.libraries});

  final List<AggregatedLibrary> libraries;

  static const rowKey = Key('soulflix-top-chips');

  static AggregatedLibrary? _firstOfType(
    List<AggregatedLibrary> libraries,
    String collectionType,
  ) {
    for (final lib in libraries) {
      if (lib.collectionType.toLowerCase() == collectionType &&
          !isGameLibrary(lib.id, lib.collectionType, lib.name)) {
        return lib;
      }
    }
    return null;
  }

  /// Whether the genre list has anything to show: it lists movie and series
  /// genres, which live in movies, TV shows and mixed libraries.
  static bool _hasGenres(List<AggregatedLibrary> libraries) =>
      libraries.any((lib) {
        final type = lib.collectionType.toLowerCase();
        final videoType =
            type == 'movies' ||
            type == 'tvshows' ||
            type.isEmpty ||
            type == 'mixed';
        return videoType && !isGameLibrary(lib.id, lib.collectionType, lib.name);
      });

  void _open(BuildContext context, String route) {
    if (!context.mounted) return;
    context.navigateTopLevel(route);
  }

  @override
  Widget build(BuildContext context) {
    if (!PlatformDetection.useMobileUi) return const SizedBox.shrink();
    final movies = _firstOfType(libraries, 'movies');
    final shows = _firstOfType(libraries, 'tvshows');
    final genres = _hasGenres(libraries);
    if (movies == null && shows == null && !genres) {
      return const SizedBox.shrink();
    }
    final l10n = AppLocalizations.of(context);
    final chips = <Widget>[
      if (movies != null)
        _SoulflixChip(
          label: l10n.movies,
          onTap: () => _open(context, _routeOf(movies)),
        ),
      if (shows != null)
        _SoulflixChip(
          label: l10n.homeShowsChip,
          onTap: () => _open(context, _routeOf(shows)),
        ),
      if (genres)
        _SoulflixChip(
          label: l10n.homeCategoriesChip,
          onTap: () => _open(context, Destinations.allGenres),
        ),
    ];
    return Padding(
      key: rowKey,
      padding: const EdgeInsets.symmetric(horizontal: 16),
      child: Align(
        alignment: Alignment.centerLeft,
        child: SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              for (var i = 0; i < chips.length; i++) ...[
                if (i > 0) const SizedBox(width: 8),
                chips[i],
              ],
            ],
          ),
        ),
      ),
    );
  }

  /// The route a library tile opens for [lib] (upstream's libraryRoute).
  static String _routeOf(AggregatedLibrary lib) => libraryRoute(
    lib.id,
    lib.collectionType,
    lib.name,
    serverId: lib.serverId,
  );
}

/// A glass pill: the theme's surface, its card border (SOULFLIX: the web's
/// `line`), its pill radius and its text colour.
class _SoulflixChip extends StatelessWidget {
  const _SoulflixChip({required this.label, required this.onTap});

  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final spec = ThemeRegistry.active;
    final radius = spec.borders.chipRadius;
    Widget chip = Material(
      color: spec.colors.surface,
      shape: RoundedRectangleBorder(
        borderRadius: radius,
        side: spec.borders.cardBorder,
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
          child: Text(
            label,
            style: TextStyle(
              color: spec.colors.onSurface,
              fontSize: 14,
              fontWeight: FontWeight.w600,
            ),
          ),
        ),
      ),
    );
    if (AppColorScheme.isGlass && GlassSettings.blursBackdrop) {
      chip = ClipRRect(
        borderRadius: radius,
        child: BackdropFilter(
          filter: ImageFilter.blur(
            sigmaX: GlassSettings.capSigma(16),
            sigmaY: GlassSettings.capSigma(16),
          ),
          child: chip,
        ),
      );
    }
    return Semantics(button: true, child: chip);
  }
}

/// [SoulflixTopChips] for the signed in user, with the libraries the phone's
/// Libraries tab shows (see BottomNavController), loaded again when they
/// change. Tests pass [loadLibraries] and [reloadOn].
///
/// It lives in Home's first list item, which the list drops when it scrolls
/// far away, so the last libraries are kept to show at once when it comes
/// back (and loaded again behind them).
class SoulflixHomeChips extends StatefulWidget {
  const SoulflixHomeChips({super.key, this.loadLibraries, this.reloadOn});

  final Future<List<AggregatedLibrary>> Function()? loadLibraries;
  final Listenable? reloadOn;

  static List<AggregatedLibrary> _lastLibraries = const [];

  @visibleForTesting
  static void debugClearCache() => _lastLibraries = const [];

  @override
  State<SoulflixHomeChips> createState() => _SoulflixHomeChipsState();
}

class _SoulflixHomeChipsState extends State<SoulflixHomeChips> {
  List<AggregatedLibrary> _libraries = SoulflixHomeChips._lastLibraries;
  Listenable? _listening;
  int _loadToken = 0;

  @override
  void initState() {
    super.initState();
    if (!PlatformDetection.useMobileUi) return;
    final getIt = GetIt.instance;
    _listening =
        widget.reloadOn ??
        (getIt.isRegistered<UserViewsRepository>()
            ? getIt<UserViewsRepository>()
            : null);
    _listening?.addListener(_reload);
    _reload();
  }

  @override
  void dispose() {
    _listening?.removeListener(_reload);
    super.dispose();
  }

  void _reload() => unawaited(_load());

  Future<void> _load() async {
    final token = ++_loadToken;
    try {
      final libraries = await (widget.loadLibraries ?? _loadForUser)();
      if (!mounted || token != _loadToken) return;
      SoulflixHomeChips._lastLibraries = libraries;
      setState(() => _libraries = libraries);
    } catch (_) {
      // Keep what is shown; the next change tries again.
    }
  }

  static Future<List<AggregatedLibrary>> _loadForUser() async {
    final getIt = GetIt.instance;
    final multiServer =
        getIt.isRegistered<UserPreferences>() &&
        getIt<UserPreferences>().get(UserPreferences.enableMultiServerLibraries);
    if (multiServer && getIt.isRegistered<MultiServerRepository>()) {
      final libraries = await getIt<MultiServerRepository>()
          .getAggregatedLibraries();
      if (!getIt.isRegistered<LibraryScopeService>()) return libraries;
      return getIt<LibraryScopeService>().withoutHiddenLibraries(libraries);
    }
    if (!getIt.isRegistered<UserViewsRepository>()) return const [];
    return getIt<UserViewsRepository>().getUserViews();
  }

  @override
  Widget build(BuildContext context) =>
      SoulflixTopChips(libraries: _libraries);
}
"""


# --- edits ----------------------------------------------------------------------

def home_edits(root: Path) -> None:
    # The chips go inside the list's first item (the media bar, or the top
    # slot when there is none), so they scroll and fade with it, vertical drags
    # and pull to refresh still reach the list, and its spinner paints above.
    # No item changes size, so the row offsets Home works out stay the same.
    rel = HOME
    insert_after(root, rel, "import '../../widgets/skeleton/skeleton_shimmer.dart';\n",
                 "import '../../../soulflix/soulflix_top_chips.dart';\n")
    insert_before(root, rel, "  // Phones pull Home down to refresh it, the same as tapping Home.\n",
                  "  /// SOULFLIX: Movies / Shows / Categories over the top of [child], the\n"
                  "  /// list's first item, on phones.\n"
                  "  Widget _soulflixWithTopChips(Widget child, double safeTop) {\n"
                  "    if (!PlatformDetection.useMobileUi) return child;\n"
                  "    return Stack(\n"
                  "      // The item lays out as it would without the chips.\n"
                  "      fit: StackFit.passthrough,\n"
                  "      children: [\n"
                  "        child,\n"
                  "        Positioned(\n"
                  "          top: safeTop + 8,\n"
                  "          left: 0,\n"
                  "          right: 0,\n"
                  "          child: const SoulflixHomeChips(),\n"
                  "        ),\n"
                  "      ],\n"
                  "    );\n"
                  "  }\n"
                  "\n")
    insert_after(root, rel, "    final headerCount = (includeMediaBar ? 1 : 0) + 1;\n",
                 "    // SOULFLIX: without a media bar the list's top padding becomes the top\n"
                 "    // slot, which holds the chips (same height, so the rows don't move).\n"
                 "    final soulflixChipsInTopSlot =\n"
                 "        PlatformDetection.useMobileUi && !includeMediaBar && !showInfoOverlay;\n")
    edit(root, rel,
         "                  padding: EdgeInsets.only(\n"
         "                    top: listTopPadding,\n",
         "                  padding: EdgeInsets.only(\n"
         "                    top: soulflixChipsInTopSlot ? 0.0 : listTopPadding,\n")
    edit(root, rel,
         "                                          if (_rowPeek == 0) return bar;\n",
         "                                          if (_rowPeek == 0) {\n"
         "                                            return _soulflixWithTopChips(bar, safeTop);\n"
         "                                          }\n")
    edit(root, rel,
         "                                              child: bar,\n",
         "                                              child: _soulflixWithTopChips(\n"
         "                                                bar,\n"
         "                                                safeTop,\n"
         "                                              ),\n")
    edit(root, rel,
         "                    if (index == infoIndex) {\n"
         "                      return infoPlaceholderHeightBuilder;\n",
         "                    if (index == infoIndex) {\n"
         "                      if (soulflixChipsInTopSlot) {\n"
         "                        return SizedBox(\n"
         "                          height: listTopPadding,\n"
         "                          child: _soulflixWithTopChips(\n"
         "                            const SizedBox.expand(),\n"
         "                            safeTop,\n"
         "                          ),\n"
         "                        );\n"
         "                      }\n"
         "                      return infoPlaceholderHeightBuilder;\n")


def _dart_str(s: str) -> str:
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'").replace("$", "\\$") + "'"


def _after_getter_block(text: str, rel: str, at: int) -> int:
    end = text.find("\n\n", at)
    if end < 0:
        raise PatchError(f"{rel}: {AFTER_KEY} getter has no end")
    return end


def l10n_edits(root: Path) -> None:
    # The template (en) and en_GB carry the strings; gen-l10n gives every other
    # language the English text, which is what the generated files get here.
    p = root / EN_ARB
    text = p.read_text(encoding="utf-8")
    anchor = f'  "@{AFTER_KEY}": {{\n'
    at = text.find(anchor)
    if at < 0 or text.count(anchor) != 1:
        raise PatchError(f"{EN_ARB}: no single @{AFTER_KEY} (is 03 applied?)")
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
        raise PatchError(f"{EN_GB_ARB}: unexpected end of file (is 03 applied?)")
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
    for rel in l10n_locale_files():
        p = root / rel
        text = p.read_text(encoding="utf-8")
        at = text.find(f"  String get {AFTER_KEY} =>")
        if at < 0:
            raise PatchError(f"{rel}: no {AFTER_KEY} getter (is 03 applied?)")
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
        raise PatchError("app_localizations_en.dart: unexpected en_GB class end (is 03 applied?)")
    en.write_text(text[: -len("}\n")] + "\n" + getters + "\n}\n", encoding="utf-8")


def all_edits(root: Path) -> None:
    (root / CHIPS_DART).parent.mkdir(parents=True, exist_ok=True)
    (root / CHIPS_DART).write_text(CHIPS_SOURCE, encoding="utf-8")
    home_edits(root)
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
        # 04 applies on top of 01, 02 and 03, so author it against their result.
        includes = [f"--include={rel}" for rel in rels]
        for patch in EARLIER_PATCHES:
            _git(work, "apply", "--whitespace=nowarn", *includes, str(patch))
            _git(work, "add", "-A", "-f")
            _git(work, "commit", "-q", "--no-verify", "--allow-empty", "-m", patch.name)
        all_edits(work)
        _git(work, "add", "-A", "-f")
        return _git(work, "diff", "--cached", "--full-index")


def main() -> int:
    try:
        diff = build_patch()
    except PatchError as e:
        print(f"make_top_chips_patch: {e}", file=sys.stderr)
        return 1
    OUT.write_text(diff, encoding="utf-8")
    print(f"make_top_chips_patch: wrote {OUT.relative_to(REPO)} "
          f"({diff.count('diff --git')} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
