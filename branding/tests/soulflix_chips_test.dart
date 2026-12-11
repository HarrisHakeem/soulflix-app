// SOULFLIX: the Movies / Shows / Categories chips at the top of Home on phones
// (04-top-chips.patch). The chips take the user's libraries, so these tests
// pass them in, and stub upstream's library and genre routes to see where a
// tap goes.
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:moonfin/data/models/aggregated_library.dart';
import 'package:moonfin/l10n/app_localizations.dart';
import 'package:moonfin/soulflix/soulflix_top_chips.dart';
import 'package:moonfin/ui/navigation/destinations.dart';
import 'package:moonfin/util/platform_detection.dart';

const _server = 'server-1';

AggregatedLibrary _lib(String id, String name, String type) => AggregatedLibrary(
  id: id,
  name: name,
  collectionType: type,
  serverId: _server,
);

final _music = _lib('music-1', 'Music', 'music');
final _movies = _lib('movies-1', 'Films', 'movies');
final _movies4k = _lib('movies-2', 'Films 4K', 'movies');
final _shows = _lib('shows-1', 'TV', 'tvshows');
final _shows2 = _lib('shows-2', 'Anime', 'tvshows');

final _phone = TargetPlatformVariant.only(TargetPlatform.iOS);

Widget _app(Widget home) {
  final router = GoRouter(
    initialLocation: Destinations.home,
    routes: [
      GoRoute(
        path: Destinations.home,
        builder: (context, state) => Scaffold(body: home),
      ),
      GoRoute(
        path: Destinations.libraryBrowse,
        builder: (context, state) => Scaffold(
          body: Text(
            'library ${state.pathParameters['libraryId']} '
            'on ${state.uri.queryParameters['serverId']}',
          ),
        ),
      ),
      GoRoute(
        path: Destinations.allGenres,
        builder: (context, state) => const Scaffold(body: Text('all genres')),
      ),
    ],
  );
  return MaterialApp.router(
    routerConfig: router,
    localizationsDelegates: AppLocalizations.localizationsDelegates,
    supportedLocales: AppLocalizations.supportedLocales,
  );
}

Future<void> _pumpChips(WidgetTester tester, List<AggregatedLibrary> libraries) async {
  await tester.pumpWidget(_app(SoulflixTopChips(libraries: libraries)));
  await tester.pumpAndSettle();
}

void main() {
  final all = [_music, _shows, _movies, _shows2, _movies4k];

  setUp(SoulflixHomeChips.debugClearCache);

  testWidgets('shows_movies_shows_categories_chips', (tester) async {
    await _pumpChips(tester, all);

    expect(find.byKey(SoulflixTopChips.rowKey), findsOneWidget);
    final movies = find.text('Movies');
    final shows = find.text('Shows');
    final categories = find.text('Categories');
    expect(movies, findsOneWidget);
    expect(shows, findsOneWidget);
    expect(categories, findsOneWidget);
    // In that order, left to right.
    expect(tester.getCenter(movies).dx, lessThan(tester.getCenter(shows).dx));
    expect(tester.getCenter(shows).dx, lessThan(tester.getCenter(categories).dx));
  }, variant: _phone);

  testWidgets('movies_opens_first_movies_library', (tester) async {
    await _pumpChips(tester, all);

    await tester.tap(find.text('Movies'));
    await tester.pumpAndSettle();

    expect(find.text('library movies-1 on $_server'), findsOneWidget);
  }, variant: _phone);

  testWidgets('shows_opens_first_shows_library', (tester) async {
    await _pumpChips(tester, all);

    await tester.tap(find.text('Shows'));
    await tester.pumpAndSettle();

    expect(find.text('library shows-1 on $_server'), findsOneWidget);
  }, variant: _phone);

  testWidgets('categories_opens_genre_list', (tester) async {
    await _pumpChips(tester, all);

    await tester.tap(find.text('Categories'));
    await tester.pumpAndSettle();

    expect(find.text('all genres'), findsOneWidget);
  }, variant: _phone);

  // On Home the chips sit inside the list's first item (04-top-chips.patch),
  // so a vertical drag that starts on them must still scroll the list (and
  // reach pull to refresh); only their own strip scrolls sideways.
  testWidgets('vertical_drag_on_chips_scrolls_the_list', (tester) async {
    final controller = ScrollController();
    addTearDown(controller.dispose);
    await tester.pumpWidget(_app(ListView(
      controller: controller,
      children: [
        SoulflixTopChips(libraries: all),
        const SizedBox(height: 3000),
      ],
    )));
    await tester.pumpAndSettle();

    await tester.drag(find.text('Shows'), const Offset(0, -300));
    await tester.pumpAndSettle();

    expect(controller.offset, greaterThan(200));
    // A drag is not a tap: nothing opened.
    expect(find.textContaining('library '), findsNothing);
  }, variant: _phone);

  testWidgets('absent_at_tv_form_factor', (tester) async {
    PlatformDetection.setTvMode(true);
    addTearDown(() => PlatformDetection.setTvMode(false));
    expect(PlatformDetection.useMobileUi, isFalse);

    await _pumpChips(tester, all);

    expect(find.byKey(SoulflixTopChips.rowKey), findsNothing);
    expect(find.text('Movies'), findsNothing);
    expect(find.text('Shows'), findsNothing);
    expect(find.text('Categories'), findsNothing);
  }, variant: TargetPlatformVariant.only(TargetPlatform.android));

  testWidgets('absent_on_desktop_layout', (tester) async {
    expect(PlatformDetection.useMobileUi, isFalse);

    await _pumpChips(tester, all);

    expect(find.byKey(SoulflixTopChips.rowKey), findsNothing);
  }, variant: TargetPlatformVariant.only(TargetPlatform.macOS));

  testWidgets('no_shows_chip_without_shows_library', (tester) async {
    await _pumpChips(tester, [_music, _movies]);

    expect(find.text('Movies'), findsOneWidget);
    expect(find.text('Shows'), findsNothing);
    expect(find.text('Categories'), findsOneWidget);
  }, variant: _phone);

  testWidgets('no_movies_chip_without_movies_library', (tester) async {
    await _pumpChips(tester, [_shows]);

    expect(find.text('Movies'), findsNothing);
    expect(find.text('Shows'), findsOneWidget);
    expect(find.text('Categories'), findsOneWidget);
  }, variant: _phone);

  testWidgets('row_hidden_without_movies_or_shows', (tester) async {
    await _pumpChips(tester, [_music]);

    expect(find.byKey(SoulflixTopChips.rowKey), findsNothing);
    expect(find.text('Categories'), findsNothing);
  }, variant: _phone);

  testWidgets('home_chips_load_the_users_libraries', (tester) async {
    final reload = ValueNotifier<int>(0);
    addTearDown(reload.dispose);
    var libraries = [_music];
    var loads = 0;

    await tester.pumpWidget(_app(SoulflixHomeChips(
      loadLibraries: () async {
        loads++;
        return libraries;
      },
      reloadOn: reload,
    )));
    await tester.pumpAndSettle();
    expect(loads, 1);
    expect(find.byKey(SoulflixTopChips.rowKey), findsNothing);

    // The libraries changed (UserViewsRepository notifies): load again.
    libraries = [_movies, _shows];
    reload.value++;
    await tester.pumpAndSettle();
    expect(loads, 2);
    expect(find.text('Movies'), findsOneWidget);
    expect(find.text('Shows'), findsOneWidget);

    await tester.tap(find.text('Shows'));
    await tester.pumpAndSettle();
    expect(find.text('library shows-1 on $_server'), findsOneWidget);
  }, variant: _phone);

  testWidgets('home_chips_do_not_load_on_tv', (tester) async {
    PlatformDetection.setTvMode(true);
    addTearDown(() => PlatformDetection.setTvMode(false));
    var loads = 0;

    await tester.pumpWidget(_app(SoulflixHomeChips(
      loadLibraries: () async {
        loads++;
        return [_movies, _shows];
      },
    )));
    await tester.pumpAndSettle();

    expect(loads, 0);
    expect(find.byKey(SoulflixTopChips.rowKey), findsNothing);
  }, variant: TargetPlatformVariant.only(TargetPlatform.android));
}
