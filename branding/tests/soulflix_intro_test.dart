// SOULFLIX: the launch intro (05-intro.patch). main() runs
// runApp(const SoulflixIntro(child: MoonfinApp())), so these tests wrap
// their app the same way. Everything runs on the fake test clock.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';
import 'package:jellyfin_preference/jellyfin_preference.dart';
import 'package:mocktail/mocktail.dart';
import 'package:moonfin/auth/models/server.dart';
import 'package:moonfin/auth/models/server_addition_state.dart';
import 'package:moonfin/auth/models/user.dart';
import 'package:moonfin/auth/repositories/auth_repository.dart';
import 'package:moonfin/auth/repositories/server_repository.dart';
import 'package:moonfin/auth/repositories/session_repository.dart';
import 'package:moonfin/auth/repositories/user_repository.dart';
import 'package:moonfin/auth/store/authentication_preferences.dart';
import 'package:moonfin/auth/store/authentication_store.dart';
import 'package:moonfin/data/services/media_server_client_factory.dart';
import 'package:moonfin/l10n/app_localizations.dart';
import 'package:moonfin/preference/user_preferences.dart';
import 'package:moonfin/soulflix/soulflix_intro.dart';
import 'package:moonfin/soulflix/soulflix_lock.dart';
import 'package:moonfin/ui/navigation/destinations.dart';
import 'package:moonfin/ui/screens/auth/login_screen.dart';
import 'package:moonfin/ui/screens/auth/server_select_screen.dart';
import 'package:moonfin/ui/theme/app_theme.dart';
import 'package:moonfin_design/moonfin_design.dart';
import 'package:server_core/server_core.dart';
import 'package:shared_preferences/shared_preferences.dart';

const _lockedUrl = 'https://watch.soulflix.invalid';

final _intro = find.byKey(SoulflixIntro.overlayKey);

class _MockServerRepository extends Mock implements ServerRepository {}

class _MockSessionRepository extends Mock implements SessionRepository {}

class _MockClientFactory extends Mock implements MediaServerClientFactory {}

class _MockAuthStore extends Mock implements AuthenticationStore {}

class _MockAuthPrefs extends Mock implements AuthenticationPreferences {}

class _FakeAuthApi extends Fake implements AuthApi {}

class _FakeClient extends Fake implements MediaServerClient {
  _FakeClient(this.authApi);

  @override
  final AuthApi authApi;
}

class _Store extends Fake implements AuthenticationStore {}

class _Prefs extends Fake implements AuthenticationPreferences {}

class _Sessions extends Fake implements SessionRepository {}

class _Users extends Fake implements UserRepository {}

final _soulflixServer = Server(
  id: 'soulflix-server',
  name: 'SOULFLIX',
  address: _lockedUrl,
  version: '10.10.7',
  serverType: ServerType.jellyfin,
  dateAdded: DateTime(2026),
);

/// Stands in for the app below: like MoonfinApp, it watches system back
/// (where the app asks whether to exit) and registers after the intro.
class _BackWatcher extends StatefulWidget {
  static int exits = 0;

  @override
  State<_BackWatcher> createState() => _BackWatcherState();
}

class _BackWatcherState extends State<_BackWatcher>
    with WidgetsBindingObserver {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  Future<bool> didPopRoute() async {
    _BackWatcher.exits++;
    return true;
  }

  @override
  Widget build(BuildContext context) => const Text('app');
}

/// Steps the fake clock in small frames up to [total].
Future<void> _advance(WidgetTester tester, Duration total) async {
  const step = Duration(milliseconds: 50);
  var left = total;
  while (left > Duration.zero) {
    final d = left < step ? left : step;
    await tester.pump(d);
    left -= d;
  }
}

// flutter_test sends every simulated key twice: as KeyData (which needs a
// PhysicalKeyboardKey named like the logical key) and as a raw platform
// message (which needs the key in that platform's keyCode and scanCode maps;
// see event_simulation.dart). Remote keys such as Go Back, Guide and DVR have
// no same-named physical key and no entry in the Android scanCode map, so
// the default lookup asserts. These give each such key an explicit physical
// key that the Android scanCode map knows; the logical key (what the intro
// and the app decide on) is unchanged and still goes out with its real
// Android keyCode. The intro matches a key's up to its down by physical key,
// so each stand-in is distinct and is never another key used in these tests.
// Browser Back has no Android keyCode at all, so its raw message is sent with
// the Windows keymap, which has both its keyCode and its scanCode.
final _standInPhysical = <LogicalKeyboardKey, PhysicalKeyboardKey>{
  LogicalKeyboardKey.goBack: PhysicalKeyboardKey.exit,
  LogicalKeyboardKey.guide: PhysicalKeyboardKey.info,
  LogicalKeyboardKey.dvr: PhysicalKeyboardKey.mediaLast,
};

String _keymapFor(LogicalKeyboardKey key) =>
    key == LogicalKeyboardKey.browserBack ? 'windows' : 'android';

Future<bool> _keyDown(WidgetTester tester, LogicalKeyboardKey key) =>
    tester.sendKeyDownEvent(
      key,
      platform: _keymapFor(key),
      physicalKey: _standInPhysical[key],
    );

Future<bool> _keyUp(WidgetTester tester, LogicalKeyboardKey key) =>
    tester.sendKeyUpEvent(
      key,
      platform: _keymapFor(key),
      physicalKey: _standInPhysical[key],
    );

/// A full press, down then up, like [WidgetTester.sendKeyEvent].
Future<bool> _keyPress(WidgetTester tester, LogicalKeyboardKey key) =>
    tester.sendKeyEvent(
      key,
      platform: _keymapFor(key),
      physicalKey: _standInPhysical[key],
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SoulflixIntro.debugReset();
    _BackWatcher.exits = 0;
  });
  tearDown(SoulflixIntro.debugReset);

  group('timing', () {
    testWidgets('intro_finishes_within_2s', (tester) async {
      await tester.pumpWidget(const SoulflixIntro(child: Text('app')));

      // The app is built underneath from the very first frame.
      expect(_intro, findsOneWidget);
      expect(find.text('app'), findsOneWidget);

      await _advance(tester, const Duration(milliseconds: 1000));
      expect(_intro, findsOneWidget);

      await _advance(tester, const Duration(milliseconds: 900));
      await tester.pump();
      expect(_intro, findsNothing, reason: 'gone by 1.9 s');
      expect(find.text('app'), findsOneWidget);
    });

    testWidgets('the 2 s deadline ends it even with no frames', (tester) async {
      await tester.pumpWidget(const SoulflixIntro(child: Text('app')));
      // One jump, as if the engine drew nothing for two seconds.
      await tester.pump(SoulflixIntro.deadline);
      await tester.pump();
      expect(_intro, findsNothing);
    });

    testWidgets('reduced motion shows the still logo briefly', (tester) async {
      await tester.pumpWidget(
        const MediaQuery(
          data: MediaQueryData(disableAnimations: true),
          child: SoulflixIntro(child: Text('app')),
        ),
      );
      expect(_intro, findsOneWidget);
      expect(find.byType(AnimatedBuilder), findsNothing);
      await tester.pump(const Duration(milliseconds: 600));
      await tester.pump();
      expect(_intro, findsNothing);
    });

    test('frames: rise, red pulse, fade out', () {
      final start = SoulflixIntroFrame.at(0);
      expect(start.logo, 0);
      expect(start.scale, closeTo(0.85, 1e-9));
      expect(start.overlay, 1);
      final risen = SoulflixIntroFrame.at(SoulflixIntroFrame.riseMs);
      expect(risen.logo, 1);
      expect(risen.scale, 1);
      final peak = SoulflixIntroFrame.at(
        SoulflixIntroFrame.glowStartMs + SoulflixIntroFrame.glowMs / 2,
      );
      expect(peak.glow, closeTo(1, 1e-9));
      expect(SoulflixIntroFrame.at(SoulflixIntroFrame.totalMs).overlay, 0);
      // The wordmark is gone before the background fades, so it never shows
      // over the app's own logo.
      final logoGone =
          SoulflixIntroFrame.logoFadeStartMs + SoulflixIntroFrame.logoFadeMs;
      expect(SoulflixIntroFrame.at(logoGone).logo, 0);
      expect(SoulflixIntroFrame.at(logoGone).overlay, greaterThan(0.5));
      expect(
        SoulflixIntroFrame.totalMs,
        SoulflixIntro.total.inMilliseconds.toDouble(),
      );
    });
  });

  group('skipping', () {
    testWidgets('tap_skips_intro', (tester) async {
      var appTaps = 0;
      await tester.pumpWidget(
        SoulflixIntro(
          child: GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTap: () => appTaps++,
            child: const SizedBox.expand(),
          ),
        ),
      );
      await tester.pump(const Duration(milliseconds: 200));
      expect(_intro, findsOneWidget);

      await tester.tap(_intro);
      await tester.pump();
      expect(_intro, findsNothing);
      // The tap ended the intro; it did not also reach the app below.
      expect(appTaps, 0);
    });

    for (final key in [
      LogicalKeyboardKey.select,
      LogicalKeyboardKey.enter,
      LogicalKeyboardKey.goBack,
    ]) {
      testWidgets('remote ${key.debugName} skips the intro', (tester) async {
        var appKeys = 0;
        await tester.pumpWidget(
          SoulflixIntro(
            child: Focus(
              autofocus: true,
              onKeyEvent: (node, event) {
                appKeys++;
                return KeyEventResult.handled;
              },
              child: const Text('app'),
            ),
          ),
        );
        await tester.pump(const Duration(milliseconds: 200));
        expect(_intro, findsOneWidget);

        expect(await _keyDown(tester, key), isTrue);
        await tester.pump();
        expect(_intro, findsNothing);
        // Its key up is swallowed too (handled, so Android raises no back
        // from it), and the app's focused widget saw neither...
        expect(await _keyUp(tester, key), isTrue);
        expect(appKeys, 0);
        // ...but it sees the next press, down and up.
        await _keyPress(tester, key);
        expect(appKeys, 2);
      });
    }

    testWidgets('a key skips even with nothing focused yet', (tester) async {
      await tester.pumpWidget(const SoulflixIntro(child: Text('app')));
      // Nothing in the tree can take focus, so no focused widget sees keys.
      await tester.pump(const Duration(milliseconds: 100));

      expect(await _keyDown(tester, LogicalKeyboardKey.select), isTrue);
      await tester.pump();
      expect(_intro, findsNothing);
      expect(await _keyUp(tester, LogicalKeyboardKey.select), isTrue);
    });

    // The app acts on these by itself at its first screen and every key
    // handler sees every key, so they leave the intro to finish on its own.
    for (final key in [
      LogicalKeyboardKey.escape,
      LogicalKeyboardKey.browserBack,
      LogicalKeyboardKey.backspace,
      LogicalKeyboardKey.gameButtonB,
      LogicalKeyboardKey.guide,
      LogicalKeyboardKey.dvr,
    ]) {
      testWidgets('${key.debugName} does not skip the intro', (tester) async {
        await tester.pumpWidget(const SoulflixIntro(child: Text('app')));
        await tester.pump(const Duration(milliseconds: 200));
        await _keyPress(tester, key);
        await tester.pump();
        expect(_intro, findsOneWidget);
        await _advance(tester, SoulflixIntro.deadline);
        expect(_intro, findsNothing);
      });
    }

    group('Back that skips the intro does not reach the app', () {
      testWidgets('key down, key up, then the system back', (tester) async {
        final app = _BackWatcher();
        await tester.pumpWidget(SoulflixIntro(child: app));
        await tester.pump(const Duration(milliseconds: 200));
        expect(_intro, findsOneWidget);

        expect(
          await _keyDown(tester, LogicalKeyboardKey.goBack),
          isTrue,
        );
        await tester.pump();
        expect(_intro, findsNothing);
        // Handled: before Android 13 no system back follows.
        expect(await _keyUp(tester, LogicalKeyboardKey.goBack), isTrue);
        await tester.pump(const Duration(milliseconds: 100));

        // Android 13+ sends one anyway: dropped, no exit dialog.
        expect(await tester.binding.handlePopRoute(), isTrue);
        expect(_BackWatcher.exits, 0);

        // Exactly one: the next back is the app's.
        expect(await tester.binding.handlePopRoute(), isTrue);
        expect(_BackWatcher.exits, 1);
      });

      testWidgets('no system back follows: the next one is the app\'s', (
        tester,
      ) async {
        await tester.pumpWidget(SoulflixIntro(child: _BackWatcher()));
        await tester.pump(const Duration(milliseconds: 200));
        await _keyPress(tester, LogicalKeyboardKey.goBack);
        await tester.pump();
        expect(_intro, findsNothing);

        // Past the 500 ms window, Back is the app's again.
        await tester.pump(const Duration(milliseconds: 600));
        expect(await tester.binding.handlePopRoute(), isTrue);
        expect(_BackWatcher.exits, 1);
      });
    });

    testWidgets('system back during the intro skips it, not the app', (
      tester,
    ) async {
      await tester.pumpWidget(const SoulflixIntro(child: Text('app')));
      await tester.pump(const Duration(milliseconds: 100));
      final handled = await tester.binding.handlePopRoute();
      await tester.pump();
      expect(handled, isTrue);
      expect(_intro, findsNothing);
    });
  });

  testWidgets('intro_once_per_cold_start', (tester) async {
    await tester.pumpWidget(
      const SoulflixIntro(key: ValueKey('first'), child: Text('app')),
    );
    expect(_intro, findsOneWidget);
    await _advance(tester, SoulflixIntro.deadline);
    expect(_intro, findsNothing);

    // Back from the background: no intro.
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump(const Duration(milliseconds: 100));
    expect(_intro, findsNothing);

    // Even a new root (as a rebuilt widget tree would be) plays nothing:
    // once per process, i.e. per cold start.
    await tester.pumpWidget(
      const SoulflixIntro(key: ValueKey('second'), child: Text('app')),
    );
    await tester.pump(const Duration(milliseconds: 100));
    expect(_intro, findsNothing);
    expect(find.text('app'), findsOneWidget);

    // A new process (debugReset stands in for one) plays it again.
    SoulflixIntro.debugReset();
    await tester.pumpWidget(
      const SoulflixIntro(key: ValueKey('third'), child: Text('app')),
    );
    expect(_intro, findsOneWidget);
    await _advance(tester, SoulflixIntro.deadline);
  });

  testWidgets('debugDisabled shows no intro', (tester) async {
    SoulflixIntro.debugDisabled = true;
    await tester.pumpWidget(const SoulflixIntro(child: Text('app')));
    expect(_intro, findsNothing);
    expect(find.text('app'), findsOneWidget);
  });

  group('server unreachable at launch (Review Focus 3)', () {
    late AppLocalizations l10n;
    late _MockServerRepository serverRepo;
    late List<Server> saved;
    late Duration failAfter;
    late int addServerCalls;

    setUpAll(() async {
      l10n = await AppLocalizations.delegate.load(const Locale('en'));
      registerFallbackValue(ServerType.jellyfin);
      registerFallbackValue(_soulflixServer);
    });

    setUp(() async {
      SoulflixLock.debugReset();
      SoulflixLock.debugServerUrl = _lockedUrl;
      await GetIt.instance.reset();
      SharedPreferences.setMockInitialValues({});
      final store = PreferenceStore();
      await store.init();
      GetIt.instance.registerSingleton<UserPreferences>(UserPreferences(store));
      ThemeRegistry.setActiveById(ThemeRegistry.soulflixId);

      saved = [];
      addServerCalls = 0;
      failAfter = Duration.zero;
      serverRepo = _MockServerRepository();
      when(() => serverRepo.loadStoredServers()).thenAnswer((_) async {});
      when(() => serverRepo.servers).thenAnswer((_) => List.unmodifiable(saved));
      when(() => serverRepo.getServer(any())).thenAnswer(
        (inv) => saved
            .where((s) => s.id == inv.positionalArguments.first)
            .firstOrNull,
      );
      when(
        () => serverRepo.withCheckedType(any()),
      ).thenAnswer((inv) async => inv.positionalArguments.first as Server);
      when(
        () => serverRepo.additionState,
      ).thenAnswer((_) => const Stream<ServerAdditionState>.empty());
      when(() => serverRepo.lastFailure).thenReturn(null);
      // The server can't be reached: the add fails after [failAfter].
      when(
        () => serverRepo.addServer(
          any(),
          offerSiloNative: any(named: 'offerSiloNative'),
        ),
      ).thenAnswer((_) {
        addServerCalls++;
        return Future<Server?>.delayed(failAfter, () => null);
      });
      GetIt.instance.registerSingleton<ServerRepository>(serverRepo);

      final clientFactory = _MockClientFactory();
      when(
        () => clientFactory.getClient(
          serverId: any(named: 'serverId'),
          serverType: any(named: 'serverType'),
          baseUrl: any(named: 'baseUrl'),
        ),
      ).thenReturn(_FakeClient(_FakeAuthApi()));
      GetIt.instance.registerSingleton<MediaServerClientFactory>(clientFactory);

      final authStore = _MockAuthStore();
      when(() => authStore.getUsers(any())).thenReturn(<PrivateUser>[]);
      GetIt.instance.registerSingleton<AuthenticationStore>(authStore);
      GetIt.instance.registerSingleton<AuthenticationPreferences>(
        _MockAuthPrefs(),
      );
      GetIt.instance.registerSingleton<SessionRepository>(
        _MockSessionRepository(),
      );
      GetIt.instance.registerSingleton<AuthRepository>(
        AuthRepository(_Store(), _Prefs(), _Sessions(), _Users()),
      );
      GetIt.instance.registerSingleton<DeviceInfo>(
        const DeviceInfo(
          id: 'test-device',
          name: 'Test',
          appName: 'SOULFLIX',
          appVersion: '1.0.0',
        ),
      );
    });

    tearDown(() async {
      SoulflixLock.debugReset();
      await GetIt.instance.reset();
    });

    GoRouter router() => GoRouter(
      initialLocation: Destinations.serverSelect,
      routes: [
        GoRoute(
          path: Destinations.serverSelect,
          builder: (context, state) => const ServerSelectScreen(),
        ),
        GoRoute(
          path: Destinations.server,
          builder: (context, state) => const Text('user list'),
        ),
        GoRoute(
          path: Destinations.login,
          builder: (context, state) => LoginScreen(
            serverId: state.uri.queryParameters['serverId'] ?? '',
          ),
        ),
      ],
    );

    Future<void> pumpLaunch(WidgetTester tester) async {
      tester.view.physicalSize = const Size(1200, 2000);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        SoulflixIntro(
          child: MaterialApp.router(
            theme: AppTheme.buildTheme(ThemeRegistry.active),
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            routerConfig: router(),
          ),
        ),
      );
    }

    Future<void> unmount(WidgetTester tester) async {
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 6));
    }

    testWidgets('server_unreachable_shows_retry_after_intro', (tester) async {
      failAfter = const Duration(milliseconds: 300);
      await pumpLaunch(tester);
      await tester.pump(const Duration(milliseconds: 50));

      // Startup is not held back by the intro: the server check is already
      // under way while the intro plays.
      expect(_intro, findsOneWidget);
      expect(addServerCalls, 1);

      await _advance(tester, const Duration(milliseconds: 1950));
      await tester.pump();
      expect(_intro, findsNothing, reason: 'the intro ends within 2 s');
      expect(find.byType(ServerSelectScreen), findsOneWidget);
      expect(find.text(l10n.unableToConnectToServer), findsOneWidget);
      expect(find.text(l10n.retry), findsOneWidget);

      // Retry works once the intro is gone.
      await tester.tap(find.text(l10n.retry));
      await _advance(tester, const Duration(milliseconds: 400));
      expect(addServerCalls, 2);
      expect(find.text(l10n.retry), findsOneWidget);

      await unmount(tester);
    });

    testWidgets('a server that hangs does not hold the intro', (tester) async {
      failAfter = const Duration(seconds: 8);
      await pumpLaunch(tester);

      await _advance(tester, SoulflixIntro.deadline);
      await tester.pump();
      expect(_intro, findsNothing);
      // Still connecting: the picker's own spinner, not the intro.
      expect(find.byType(ServerSelectScreen), findsOneWidget);
      expect(find.byType(CircularProgressIndicator), findsOneWidget);
      expect(find.text(l10n.retry), findsNothing);

      await _advance(tester, const Duration(seconds: 7));
      expect(find.text(l10n.unableToConnectToServer), findsOneWidget);
      expect(find.text(l10n.retry), findsOneWidget);

      await unmount(tester);
    });
  });
}
