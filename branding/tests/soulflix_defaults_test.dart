// SOULFLIX built-in defaults (branding/patches/02-defaults.patch).
//
// Copied into build/test/ by scripts/apply_branding.py and run with the rest
// of the suite by scripts/test.sh. Only defaults are checked: a value the user
// saved must still win, which the last group proves.
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:jellyfin_preference/jellyfin_preference.dart';
import 'package:moonfin/auth/repositories/session_repository.dart';
import 'package:moonfin/data/models/home_row.dart';
import 'package:moonfin/data/models/media_segment.dart';
import 'package:moonfin/data/utils/media_segment_actions.dart';
import 'package:moonfin/l10n/app_localizations_en.dart';
import 'package:moonfin/preference/bottom_nav_tabs.dart';
import 'package:moonfin/preference/home_section_config.dart';
import 'package:moonfin/preference/preference_constants.dart';
import 'package:moonfin/preference/seerr_preferences.dart';
import 'package:moonfin/preference/user_preferences.dart';
import 'package:moonfin/ui/theme/app_theme_controller.dart';
import 'package:moonfin/ui/util/home_row_title_localizer.dart';
import 'package:moonfin_design/moonfin_design.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _Session extends Fake implements SessionRepository {
  @override
  String? get activeUserId => 'user1';
}

Future<(UserPreferences, PreferenceStore)> _prefs() async {
  SharedPreferences.setMockInitialValues({});
  final store = PreferenceStore();
  await store.init();
  return (UserPreferences(store), store);
}

HomeSectionConfig _section(HomeSectionType type) =>
    HomeSectionConfig.defaults().firstWhere((c) => c.type == type);

Color _hex(int argb) => Color(argb);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // Defaults that depend on the platform are read once, on first use, so read
  // them all as a phone before any test touches UserPreferences.
  late NavbarPosition phoneNavbarPosition;
  late DetailScreenStyle phoneDetailStyle;
  setUpAll(() {
    debugDefaultTargetPlatformOverride = TargetPlatform.iOS;
    phoneNavbarPosition = UserPreferences.navbarPosition.defaultValue;
    phoneDetailStyle = UserPreferences.detailScreenStyle.defaultValue;
    debugDefaultTargetPlatformOverride = null;
  });

  group('theme', () {
    test('SOULFLIX is the default theme on every platform', () {
      expect(UserPreferences.visualTheme.defaultValue, VisualThemeId.soulflix);
      expect(
        AppThemeController.builtInThemeIdFor(VisualThemeId.soulflix),
        ThemeRegistry.soulflixId,
      );
    });

    test('is a built-in theme with the SOULFLIX web colours', () {
      expect(ThemeRegistry.builtInIds, contains('soulflix'));
      final spec = ThemeRegistry.resolveById('soulflix');
      expect(spec.id, 'soulflix');
      expect(spec.displayName, 'SOULFLIX');
      expect(spec.isGlass, isTrue);
      expect(spec.colors.background, _hex(0xFF0A0A0C)); // bg #0a0a0c
      expect(spec.colors.surface, _hex(0x9426262C)); // glass rgba(38,38,44,.58)
      expect(spec.colors.surfaceVariant, _hex(0x24FFFFFF)); // glassHi
      expect(spec.colors.onSurface, _hex(0xFFF5F5F7)); // text #f5f5f7
      expect(spec.colors.onButtonDisabled, _hex(0x9EEBEBF5)); // dim
      expect(spec.colors.accent, _hex(0xFFDE0506)); // logo red
      expect(spec.borders.cardBorder.color, _hex(0x17FFFFFF)); // line
      expect(
        spec.borders.cardRadius,
        const BorderRadius.all(Radius.circular(14)),
      );
    });

    test('a fresh install starts on the SOULFLIX theme', () async {
      final (prefs, _) = await _prefs();
      final controller = AppThemeController.fromPreferences(prefs);
      expect(controller.activeThemeId, VisualThemeId.soulflix);
      expect(controller.activeSpec.id, 'soulflix');
    });
  });

  group('navigation', () {
    test('phones use the bottom bar', () {
      expect(phoneNavbarPosition, NavbarPosition.bottom);
    });

    test('Search and Discover (Seerr) are pinned after Home', () {
      final raw = UserPreferences.bottomNavbarTabs.defaultValue;
      expect(parsePinnedBottomNavTabs(raw), [
        BottomNavTab.search,
        BottomNavTab.discover,
      ]);
      // Home is always the first item on the bar, ahead of the pins.
      final gates = const BottomNavTabGates(seerrAvailable: true);
      expect(gates.resolvePins(raw), [
        BottomNavTab.search,
        BottomNavTab.discover,
      ]);
    });
  });

  group('detail screen', () {
    test('uses Modern, on phones and everywhere else', () {
      expect(phoneDetailStyle, DetailScreenStyle.modern);
      expect(
        UserPreferences.detailScreenStyle.defaultValue,
        DetailScreenStyle.modern,
      );
    });
  });

  group('home rows', () {
    test('Since You Watched rows 1 to 3 are on', () {
      expect(UserPreferences.displaySinceYouWatchedRows.defaultValue, isTrue);
      expect(
        UserPreferences.sinceYouWatchedNumRows.defaultValue,
        SinceYouWatchedNumRows.three,
      );
      for (final pref in [
        UserPreferences.sinceYouWatched1Enabled,
        UserPreferences.sinceYouWatched2Enabled,
        UserPreferences.sinceYouWatched3Enabled,
      ]) {
        expect(pref.defaultValue, isTrue, reason: pref.key);
      }
      for (final type in [
        HomeSectionType.sinceYouWatched1,
        HomeSectionType.sinceYouWatched2,
        HomeSectionType.sinceYouWatched3,
      ]) {
        expect(_section(type).enabled, isTrue, reason: type.name);
      }
      expect(_section(HomeSectionType.sinceYouWatched4).enabled, isFalse);
      expect(UserPreferences.sinceYouWatched4Enabled.defaultValue, isFalse);
    });

    test('are on a fresh install home screen', () async {
      final (prefs, _) = await _prefs();
      final active = prefs.activeHomeSections;
      expect(active, containsAll([
        HomeSectionType.favoriteMovies,
        HomeSectionType.favoriteSeries,
        HomeSectionType.sinceYouWatched1,
        HomeSectionType.sinceYouWatched2,
        HomeSectionType.sinceYouWatched3,
      ]));
    });

    test('Since You Watched reads "Because you watched {title}"', () {
      final l10n = AppLocalizationsEn();
      expect(l10n.sinceYouWatchedItemRowTitle('Dune'), 'Because you watched Dune');
      expect(l10n.sinceYouWatchedRowTitle, 'Because you watched');
      // The data layer still titles the row in English with the item quoted.
      expect(
        localizeHomeRowTitle(
          row: const HomeRow(
            id: 'sinceYouWatched1',
            title: 'Since you watched "Dune"',
            rowType: HomeRowType.latestMedia,
          ),
          l10n: l10n,
        ),
        'Because you watched Dune',
      );
    });

    test('My List is the movie and series Favorites rows, on', () {
      expect(UserPreferences.displayFavoritesRows.defaultValue, isTrue);
      expect(_section(HomeSectionType.favoriteMovies).enabled, isTrue);
      expect(_section(HomeSectionType.favoriteSeries).enabled, isTrue);
    });
  });

  group('playback', () {
    test('Skip Intro shows the skip button', () {
      final actions = parseMediaSegmentActions(
        UserPreferences.mediaSegmentActions.defaultValue,
      );
      expect(actions[MediaSegmentType.intro], MediaSegmentAction.askToSkip);
    });

    test('the next episode autoplays', () {
      expect(UserPreferences.autoplayNextEpisode.defaultValue, isTrue);
    });
  });

  group('integrations', () {
    test('Moonbase plugin sync is on', () {
      expect(UserPreferences.pluginSyncEnabled.defaultValue, isTrue);
    });

    test('Seerr is on, in both of its switches', () async {
      expect(UserPreferences.seerrEnabled.defaultValue, isTrue);
      final (_, store) = await _prefs();
      expect(SeerrPreferences(store, _Session()).enabled, isTrue);
    });
  });

  group('a saved setting still wins', () {
    test('over every SOULFLIX default', () async {
      final (prefs, store) = await _prefs();
      await prefs.set(UserPreferences.visualTheme, VisualThemeId.neonPulse);
      await prefs.set(UserPreferences.bottomNavbarTabs, 'genres');
      await prefs.set(
        UserPreferences.detailScreenStyle,
        DetailScreenStyle.classic,
      );
      await prefs.set(UserPreferences.displayFavoritesRows, false);
      await prefs.set(UserPreferences.sinceYouWatched1Enabled, false);
      await prefs.set(
        UserPreferences.sinceYouWatchedNumRows,
        SinceYouWatchedNumRows.one,
      );
      await prefs.set(UserPreferences.pluginSyncEnabled, false);
      await prefs.set(UserPreferences.seerrEnabled, false);
      final seerr = SeerrPreferences(store, _Session());
      await seerr.setEnabled(false);

      expect(prefs.get(UserPreferences.visualTheme), VisualThemeId.neonPulse);
      expect(prefs.get(UserPreferences.bottomNavbarTabs), 'genres');
      expect(
        prefs.get(UserPreferences.detailScreenStyle),
        DetailScreenStyle.classic,
      );
      expect(prefs.get(UserPreferences.displayFavoritesRows), isFalse);
      expect(prefs.get(UserPreferences.sinceYouWatched1Enabled), isFalse);
      expect(
        prefs.get(UserPreferences.sinceYouWatchedNumRows),
        SinceYouWatchedNumRows.one,
      );
      expect(prefs.get(UserPreferences.pluginSyncEnabled), isFalse);
      expect(prefs.get(UserPreferences.seerrEnabled), isFalse);
      expect(seerr.enabled, isFalse);
      expect(
        AppThemeController.fromPreferences(prefs).activeThemeId,
        VisualThemeId.neonPulse,
      );
    });

    test('over the home layout', () async {
      final (prefs, _) = await _prefs();
      await prefs.setHomeSectionsConfig([
        for (final c in HomeSectionConfig.defaults())
          c.type == HomeSectionType.favoriteMovies
              ? c.copyWith(enabled: false)
              : c,
      ]);
      expect(
        prefs.activeHomeSections,
        isNot(contains(HomeSectionType.favoriteMovies)),
      );
    });
  });
}
