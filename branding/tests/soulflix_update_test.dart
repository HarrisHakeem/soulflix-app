// SOULFLIX: the update prompt (06-update-check.patch). Upstream's update
// checker, repurposed: it reads release/version.json instead of Moonfin's
// GitHub releases, on Android only, at most once a day.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:jellyfin_preference/jellyfin_preference.dart';
import 'package:moonfin/data/services/app_update_service.dart';
import 'package:moonfin/l10n/app_localizations.dart';
import 'package:moonfin/preference/user_preferences.dart';
import 'package:moonfin/soulflix/soulflix_update.dart';
import 'package:moonfin/soulflix/soulflix_update_prompt.dart';
import 'package:moonfin/util/platform_detection.dart';
import 'package:shared_preferences/shared_preferences.dart';

const _apk = 'https://example.invalid/releases/latest/download/soulflix.apk';
const _release = SoulflixRelease(version: '1.0.1', build: 2, apkUrl: _apk);

final _t0 = DateTime.utc(2026, 1, 1, 12);

Future<AppUpdateService> _service({
  required Future<SoulflixRelease?> Function() fetch,
  DateTime Function()? clock,
  String version = '1.0.0',
}) async {
  SharedPreferences.setMockInitialValues(<String, Object>{});
  final store = PreferenceStore();
  await store.init();
  return AppUpdateService(
    store,
    UserPreferences(store),
    fetchRelease: fetch,
    currentVersion: () async => version,
    clock: clock ?? () => _t0,
  );
}

void _platform(TargetPlatform platform) {
  debugDefaultTargetPlatformOverride = platform;
  addTearDown(() => debugDefaultTargetPlatformOverride = null);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('isNewer', () {
    test('1.0.1 is newer than 1.0.0', () {
      expect(SoulflixUpdate.isNewer('1.0.1', '1.0.0'), isTrue);
    });
    test('1.0.0 is not newer than 1.0.0', () {
      expect(SoulflixUpdate.isNewer('1.0.0', '1.0.0'), isFalse);
    });
    test('1.10.0 is newer than 1.9.0 (numbers, not text)', () {
      expect(SoulflixUpdate.isNewer('1.10.0', '1.9.0'), isTrue);
      expect(SoulflixUpdate.isNewer('1.9.0', '1.10.0'), isFalse);
    });
    test('older and major/minor/patch ordering', () {
      expect(SoulflixUpdate.isNewer('1.0.0', '1.0.1'), isFalse);
      expect(SoulflixUpdate.isNewer('2.0.0', '1.99.99'), isTrue);
      expect(SoulflixUpdate.isNewer('1.2.0', '1.1.9'), isTrue);
    });
    test('a leading v and +build are ignored', () {
      expect(SoulflixUpdate.isNewer('v1.0.1', '1.0.0+1'), isTrue);
      expect(SoulflixUpdate.isNewer('1.0.0+9', '1.0.0+1'), isFalse);
    });
    test('malformed versions are not newer', () {
      for (final bad in ['', 'abc', '1', '1.0', '1.0.x', '1.0.0.0', '-1.0.0']) {
        expect(SoulflixUpdate.isNewer(bad, '1.0.0'), isFalse, reason: bad);
        expect(SoulflixUpdate.isNewer('2.0.0', bad), isFalse, reason: bad);
      }
    });
    test('a pre-release is not offered', () {
      expect(SoulflixUpdate.isNewer('1.1.0-beta', '1.0.0'), isFalse);
    });
  });

  group('version.json', () {
    test('parses the published shape', () {
      final r = SoulflixRelease.tryParse(
        '{"version":"1.0.1","build":2,"apk_url":"$_apk"}',
      );
      expect(r?.version, '1.0.1');
      expect(r?.build, 2);
      expect(r?.apkUrl, _apk);
    });
    test('anything else is null', () {
      for (final bad in [
        '',
        'not json',
        '[]',
        '{}',
        '{"version":"1.0.1"}',
        '{"version":"x","build":1,"apk_url":"$_apk"}',
        '{"version":"1.0.1","build":1,"apk_url":"http://example.invalid/a.apk"}',
        '{"version":"1.0.1","build":1,"apk_url":"nonsense"}',
      ]) {
        expect(SoulflixRelease.tryParse(bad), isNull, reason: bad);
      }
    });
    test('the default URL is SOULFLIX version.json and not upstream', () {
      expect(SoulflixUpdate.defaultUrl, endsWith('/releases/latest/download/version.json'));
      expect(SoulflixUpdate.url.toLowerCase(), isNot(contains('moonfin')));
    });
  });

  group('fetch (a local server)', () {
    setUpAll(() => HttpOverrides.global = null); // flutter_test blocks sockets

    Future<(HttpServer, List<String>)> serve(int status, String body) async {
      final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
      final paths = <String>[];
      server.listen((req) {
        paths.add(req.uri.path);
        req.response
          ..statusCode = status
          ..write(body);
        req.response.close();
      });
      addTearDown(() => server.close(force: true));
      return (server, paths);
    }

    test('reads version.json from the URL it is given', () async {
      final (server, paths) = await serve(
        200,
        '{"version":"1.2.3","build":4,"apk_url":"$_apk"}',
      );
      final r = await SoulflixUpdate.fetch(
        uri: Uri.parse('http://127.0.0.1:${server.port}/release/version.json'),
      );
      expect(r?.version, '1.2.3');
      expect(paths, ['/release/version.json']);
    });

    test('a server error, bad JSON or no server is null, never a throw', () async {
      final (bad, _) = await serve(500, 'oops');
      expect(
        await SoulflixUpdate.fetch(uri: Uri.parse('http://127.0.0.1:${bad.port}/v.json')),
        isNull,
      );
      final (junk, _) = await serve(200, '<html>');
      expect(
        await SoulflixUpdate.fetch(uri: Uri.parse('http://127.0.0.1:${junk.port}/v.json')),
        isNull,
      );
      final (gone, _) = await serve(200, '{}');
      final port = gone.port;
      await gone.close(force: true);
      expect(
        await SoulflixUpdate.fetch(uri: Uri.parse('http://127.0.0.1:$port/v.json')),
        isNull,
      );
    });
  });

  group('the service', () {
    test('offers a newer version on Android, with the APK link', () async {
      _platform(TargetPlatform.android);
      final service = await _service(fetch: () async => _release);
      final update = await service.checkForUpdateIfDue();
      expect(update?.version, '1.0.1');
      expect(update?.downloadUri, Uri.parse(_apk));
    });

    test('is up to date at the same version', () async {
      _platform(TargetPlatform.android);
      final service = await _service(
        fetch: () async => _release,
        version: '1.0.1',
      );
      final result = await service.checkForUpdateNowDetailed();
      expect(result.update, isNull);
      expect(result.status, DesktopUpdateCheckStatus.upToDate);
    });

    test('a network failure gives no update (and no throw)', () async {
      _platform(TargetPlatform.android);
      final service = await _service(fetch: () async => null);
      final result = await service.checkForUpdateNowDetailed();
      expect(result.update, isNull);
      expect(result.status, DesktopUpdateCheckStatus.checkFailed);
      expect(await service.checkForUpdateIfDue(), isNull);
    });

    for (final platform in [
      TargetPlatform.iOS, // iOS and tvOS (Flutter reports tvOS as iOS)
      TargetPlatform.macOS,
      TargetPlatform.windows,
      TargetPlatform.linux,
    ]) {
      test('never checks on $platform', () async {
        _platform(platform);
        var fetched = 0;
        final service = await _service(fetch: () async {
          fetched++;
          return _release;
        });
        expect(await service.checkForUpdateIfDue(), isNull);
        final result = await service.checkForUpdateNowDetailed();
        expect(result.status, DesktopUpdateCheckStatus.unsupportedPlatform);
        expect(fetched, 0);
      });
    }

    test('checks at most once a day', () async {
      _platform(TargetPlatform.android);
      var now = _t0;
      var fetched = 0;
      final service = await _service(
        clock: () => now,
        fetch: () async {
          fetched++;
          return _release;
        },
      );
      expect(await service.checkForUpdateIfDue(), isNotNull);
      expect(fetched, 1);

      now = _t0.add(const Duration(hours: 23));
      expect(await service.checkForUpdateIfDue(), isNull);
      expect(fetched, 1);
      expect(
        (await service.checkForUpdateNowDetailed()).status,
        DesktopUpdateCheckStatus.updateAvailable, // the manual check has no limit
      );
      expect(fetched, 2);

      now = _t0.add(const Duration(hours: 23) + const Duration(hours: 24));
      // The manual check above restarted the day.
      expect(await service.checkForUpdateIfDue(), isNotNull);
      expect(fetched, 3);
    });

    test('a failed check does not use up the day', () async {
      _platform(TargetPlatform.android);
      var now = _t0;
      var fetched = 0;
      SoulflixRelease? answer;
      final service = await _service(
        clock: () => now,
        fetch: () async {
          fetched++;
          return answer;
        },
      );
      expect(await service.checkForUpdateIfDue(), isNull); // offline
      expect(fetched, 1);

      now = _t0.add(const Duration(hours: 1));
      answer = _release;
      expect(await service.checkForUpdateIfDue(), isNotNull); // tried again
      expect(fetched, 2);

      now = _t0.add(const Duration(hours: 2));
      expect(await service.checkForUpdateIfDue(), isNull); // now it counts
      expect(fetched, 2);
    });

    test('Later asks again the next day: the same version is offered again', () async {
      _platform(TargetPlatform.android);
      var now = _t0;
      final service = await _service(clock: () => now, fetch: () async => _release);
      expect(await service.checkForUpdateIfDue(), isNotNull);
      now = _t0.add(const Duration(hours: 25));
      expect(await service.checkForUpdateIfDue(), isNotNull);
    });

    test("upstream's GitHub releases are never queried", () {
      for (final path in [
        'lib/data/services/app_update_service.dart',
        'lib/soulflix/soulflix_update.dart',
        'lib/soulflix/soulflix_update_prompt.dart',
        'lib/ui/widgets/app_update_dialog.dart',
      ]) {
        final text = File(path).readAsStringSync();
        expect(text, isNot(contains('api.github.com')), reason: path);
        expect(text, isNot(contains('Moonfin-Client')), reason: path);
        expect(text, isNot(contains('MoonfinUpdateChecker')), reason: path);
      }
    });
  });

  group('the prompt', () {
    final navKey = GlobalKey<NavigatorState>();
    final update = DesktopUpdateInfo(
      version: '1.0.1',
      downloadUri: Uri.parse(_apk),
      releaseNotesUrl: _apk,
    );

    Widget app({
      required SoulflixUpdateCheck check,
      required List<Uri> launched,
      Duration afterIntro = const Duration(seconds: 3),
      String code = '',
      bool opens = true,
      String Function()? currentPath,
      Listenable? routeChanges,
    }) {
      return MaterialApp(
        navigatorKey: navKey,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: SoulflixUpdatePrompt(
            dialogContext: () => navKey.currentContext,
            checkForUpdate: check,
            afterIntro: afterIntro,
            code: code,
            currentPath: currentPath,
            routeChanges: routeChanges,
            launch: (uri) async {
              launched.add(uri);
              return opens;
            },
          ),
        ),
      );
    }

    final title = find.text('Update available');
    final body = find.text('A new version of SOULFLIX is ready. Update now?');

    testWidgets('waits for the intro, then shows the dialog', (tester) async {
      final launched = <Uri>[];
      await tester.pumpWidget(app(check: () async => update, launched: launched));
      await tester.pump(); // first frame
      await tester.pump(const Duration(seconds: 2)); // the intro's longest
      expect(title, findsNothing);
      await tester.pump(const Duration(seconds: 1));
      await tester.pumpAndSettle();
      expect(title, findsOneWidget);
      expect(body, findsOneWidget);
      expect(find.text('Update'), findsOneWidget);
      expect(find.text('Later'), findsOneWidget);
    });

    testWidgets('OK on the remote takes Update, which opens the APK link', (tester) async {
      final launched = <Uri>[];
      await tester.pumpWidget(app(check: () async => update, launched: launched));
      await tester.pump();
      await tester.pump(const Duration(seconds: 3));
      await tester.pumpAndSettle();
      await tester.sendKeyEvent(LogicalKeyboardKey.select);
      await tester.pumpAndSettle();
      expect(launched, [Uri.parse(_apk)]);
      expect(title, findsNothing);
    });

    testWidgets('left then OK takes Later, which opens nothing', (tester) async {
      final launched = <Uri>[];
      await tester.pumpWidget(app(check: () async => update, launched: launched));
      await tester.pump();
      await tester.pump(const Duration(seconds: 3));
      await tester.pumpAndSettle();
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowLeft);
      await tester.pump();
      await tester.sendKeyEvent(LogicalKeyboardKey.select);
      await tester.pumpAndSettle();
      expect(launched, isEmpty);
      expect(title, findsNothing);
    });

    final okButton = find.widgetWithText(FilledButton, 'OK');

    Future<void> open(WidgetTester tester) async {
      await tester.pump();
      await tester.pump(const Duration(seconds: 3));
      await tester.pumpAndSettle();
    }

    testWidgets('on a TV, Update shows the Downloader code, not a link', (tester) async {
      PlatformDetection.setTvMode(true);
      addTearDown(() => PlatformDetection.setTvMode(false));
      final launched = <Uri>[];
      await tester.pumpWidget(app(
        check: () async => update,
        launched: launched,
        code: '12345',
      ));
      await open(tester);
      await tester.sendKeyEvent(LogicalKeyboardKey.select); // Update
      await tester.pumpAndSettle();
      expect(find.text('Open the Downloader app and enter code 12345'), findsOneWidget);
      expect(body, findsNothing);
      expect(okButton, findsOneWidget);
      expect(launched, isEmpty);
      await tester.sendKeyEvent(LogicalKeyboardKey.select); // OK is focused
      await tester.pumpAndSettle();
      expect(title, findsNothing);
    });

    testWidgets('on a TV without a code, the instructions give the address', (tester) async {
      PlatformDetection.setTvMode(true);
      addTearDown(() => PlatformDetection.setTvMode(false));
      await tester.pumpWidget(app(check: () async => update, launched: <Uri>[]));
      await open(tester);
      await tester.sendKeyEvent(LogicalKeyboardKey.select);
      await tester.pumpAndSettle();
      expect(
        find.text(
          'On your phone or computer, go to example.invalid/releases/latest/download/soulflix.apk',
        ),
        findsOneWidget,
      );
    });

    testWidgets('when the link will not open, the instructions show its address', (tester) async {
      final launched = <Uri>[];
      await tester.pumpWidget(app(
        check: () async => update,
        launched: launched,
        opens: false,
      ));
      await open(tester);
      await tester.sendKeyEvent(LogicalKeyboardKey.select);
      await tester.pumpAndSettle();
      expect(launched, [Uri.parse(_apk)]); // it was tried
      expect(
        find.text(
          'On your phone or computer, go to example.invalid/releases/latest/download/soulflix.apk',
        ),
        findsOneWidget,
      );
      expect(okButton, findsOneWidget);
      await tester.sendKeyEvent(LogicalKeyboardKey.select);
      await tester.pumpAndSettle();
      expect(title, findsNothing);
    });

    testWidgets('never over a player: it waits until the route leaves it', (tester) async {
      final routes = ValueNotifier<String>('/player/video');
      addTearDown(routes.dispose);
      await tester.pumpWidget(app(
        check: () async => update,
        launched: <Uri>[],
        currentPath: () => routes.value,
        routeChanges: routes,
      ));
      await open(tester);
      expect(title, findsNothing);

      routes.value = '/player/next-up/abc'; // still a player
      await tester.pumpAndSettle();
      expect(title, findsNothing);

      routes.value = '/home';
      await tester.pumpAndSettle();
      expect(title, findsOneWidget);
    });

    testWidgets('no update: nothing shows', (tester) async {
      final launched = <Uri>[];
      await tester.pumpWidget(app(check: () async => null, launched: launched));
      await tester.pump();
      await tester.pump(const Duration(seconds: 5));
      await tester.pumpAndSettle();
      expect(title, findsNothing);
      expect(launched, isEmpty);
    });

    testWidgets('a failed check shows no prompt and no error', (tester) async {
      final launched = <Uri>[];
      await tester.pumpWidget(app(
        check: () async => throw const SocketException('offline'),
        launched: launched,
      ));
      await tester.pump();
      await tester.pump(const Duration(seconds: 5));
      await tester.pumpAndSettle();
      expect(title, findsNothing);
      expect(find.byType(SnackBar), findsNothing);
      expect(tester.takeException(), isNull);
    });
  });
}
