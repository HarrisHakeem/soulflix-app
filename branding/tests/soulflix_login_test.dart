// SOULFLIX: the app is locked to one Jellyfin server (03-locked-server.patch).
// The lock is set through SoulflixLock.debugServerUrl, so these tests don't
// need --dart-define; scripts/test.sh passes the real URL to the whole run.
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';
import 'package:jellyfin_preference/jellyfin_preference.dart';
import 'package:mocktail/mocktail.dart';
import 'package:moonfin/auth/models/login_state.dart';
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
import 'package:moonfin/soulflix/soulflix_lock.dart';
import 'package:moonfin/ui/navigation/destinations.dart';
import 'package:moonfin/ui/screens/auth/add_server_dialog.dart';
import 'package:moonfin/ui/screens/auth/login_screen.dart';
import 'package:moonfin/ui/screens/auth/server_select_screen.dart';
import 'package:moonfin/ui/theme/app_theme.dart';
import 'package:moonfin_design/moonfin_design.dart';
import 'package:server_core/server_core.dart';
import 'package:shared_preferences/shared_preferences.dart';

const _lockedUrl = 'https://watch.soulflix.invalid';
const _maxSessionsText =
    "Can't sign in — too many devices are signed in, or your account is paused. Ask Soul.";
// Jellyfin's SessionManager: throw new SecurityException(...) -> HTTP 403,
// whose body outside development is only _jellyfinGeneric403.
const _jellyfinGeneric403 = 'Error processing request.';
const _jellyfinMaxSessions = 'User is at their maximum number of sessions.';

class _MockServerRepository extends Mock implements ServerRepository {}

class _MockSessionRepository extends Mock implements SessionRepository {}

class _MockClientFactory extends Mock implements MediaServerClientFactory {}

class _MockAuthStore extends Mock implements AuthenticationStore {}

class _MockAuthPrefs extends Mock implements AuthenticationPreferences {}

class _FakeAuthApi extends Fake implements AuthApi {
  Object? signInFailure;

  @override
  Future<Map<String, dynamic>> initiateQuickConnect() async => {
    'Code': '123456',
    'Secret': 'qc-secret',
  };

  @override
  Future<Map<String, dynamic>> checkQuickConnect(String secret) async => {
    'Authenticated': false,
  };

  @override
  Future<Map<String, dynamic>> authenticateByName(
    String username,
    String password,
  ) => Future.error(signInFailure ?? StateError('no sign in expected'));
}

class _FakeClient extends Fake implements MediaServerClient {
  _FakeClient(this.authApi);

  @override
  final AuthApi authApi;
}

// AuthRepository's failure path touches none of these.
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

final _otherServer = Server(
  id: 'other-server',
  name: 'Other Server',
  address: 'http://192.168.1.50:8096',
  version: '10.10.7',
  serverType: ServerType.jellyfin,
  dateAdded: DateTime(2026),
);

DioException _refusal(int status, Object? body) {
  final request = RequestOptions(path: '/Users/AuthenticateByName');
  return DioException(
    requestOptions: request,
    type: DioExceptionType.badResponse,
    response: Response(requestOptions: request, statusCode: status, data: body),
  );
}

Future<LoginState> _signInFailingWith(DioException failure) {
  final api = _FakeAuthApi()..signInFailure = failure;
  return AuthRepository(_Store(), _Prefs(), _Sessions(), _Users()).authenticate(
    client: _FakeClient(api),
    serverId: _soulflixServer.id,
    username: 'mom',
    password: 'secret',
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppLocalizations l10n;
  late _MockServerRepository serverRepo;
  late _FakeAuthApi authApi;
  late List<Server> saved;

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

    saved = [_otherServer];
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
    when(
      () => serverRepo.addServer(
        any(),
        offerSiloNative: any(named: 'offerSiloNative'),
      ),
    ).thenAnswer((_) async {
      saved = [...saved, _soulflixServer];
      return _soulflixServer;
    });
    GetIt.instance.registerSingleton<ServerRepository>(serverRepo);

    authApi = _FakeAuthApi();
    final clientFactory = _MockClientFactory();
    when(
      () => clientFactory.getClient(
        serverId: any(named: 'serverId'),
        serverType: any(named: 'serverType'),
        baseUrl: any(named: 'baseUrl'),
      ),
    ).thenReturn(_FakeClient(authApi));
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

  GoRouter router(String initialLocation) => GoRouter(
    initialLocation: initialLocation,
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
        builder: (context, state) {
          final query = state.uri.queryParameters;
          return LoginScreen(
            serverId: query['serverId'] ?? '',
            prefillUsername: query['username'],
            backToServerList: query['noUsers'] == 'true',
          );
        },
      ),
      GoRoute(
        path: Destinations.home,
        builder: (context, state) => const Text('home'),
      ),
    ],
  );

  // Declared before pumpApp: a Dart local function cannot be used
  // above its declaration.
  /// Spinners never settle, so step the clock instead of pumpAndSettle.
  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 10; i++) {
      await tester.pump(const Duration(milliseconds: 50));
    }
  }

  Future<void> pumpApp(WidgetTester tester, String location) async {
    tester.view.physicalSize = const Size(1200, 2000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp.router(
        theme: AppTheme.buildTheme(ThemeRegistry.active),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: router(location),
      ),
    );
    await settle(tester);
  }

  /// Drops the screens, which stops the Quick Connect poll timer.
  Future<void> unmount(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 6));
  }

  testWidgets('opens_on_login_not_server_picker', (tester) async {
    await pumpApp(tester, Destinations.serverSelect);

    // The locked server was saved silently and its sign in opened.
    verify(
      () => serverRepo.addServer(
        _lockedUrl,
        offerSiloNative: any(named: 'offerSiloNative'),
      ),
    ).called(1);
    expect(find.byType(LoginScreen), findsOneWidget);
    expect(find.byType(ServerSelectScreen), findsNothing);
    expect(
      tester.widget<LoginScreen>(find.byType(LoginScreen)).serverId,
      _soulflixServer.id,
    );
    expect(find.text(l10n.connectingToServer('SOULFLIX')), findsOneWidget);
    // Other saved servers are never listed.
    expect(find.text('Other Server'), findsNothing);
    expect(find.text(l10n.savedServers), findsNothing);

    await unmount(tester);
  });

  testWidgets('an already saved locked server is opened without adding it', (
    tester,
  ) async {
    saved = [_otherServer, _soulflixServer];

    await pumpApp(tester, Destinations.serverSelect);

    verifyNever(
      () => serverRepo.addServer(
        any(),
        offerSiloNative: any(named: 'offerSiloNative'),
      ),
    );
    expect(
      tester.widget<LoginScreen>(find.byType(LoginScreen)).serverId,
      _soulflixServer.id,
    );

    await unmount(tester);
  });

  testWidgets('no_add_server_entry_point', (tester) async {
    // The server can't be reached, so the picker stays up: still only the
    // locked server, with a retry, and no way to add or pick another.
    when(
      () => serverRepo.addServer(
        any(),
        offerSiloNative: any(named: 'offerSiloNative'),
      ),
    ).thenAnswer((_) async => null);

    await pumpApp(tester, Destinations.serverSelect);

    expect(find.byType(ServerSelectScreen), findsOneWidget);
    expect(find.byType(LoginScreen), findsNothing);
    expect(find.byType(AddServerButton), findsNothing);
    expect(find.text(l10n.addServer), findsNothing);
    expect(find.text(l10n.savedServers), findsNothing);
    expect(find.text(l10n.discoveredServers), findsNothing);
    expect(find.text('Other Server'), findsNothing);
    expect(find.text(l10n.unableToConnectToServer), findsOneWidget);
    expect(find.text(l10n.retry), findsOneWidget);

    await unmount(tester);
  });

  testWidgets('no_back_button_when_locked_on_first_launch', (tester) async {
    // First launch: no stored users, so the picker opens the sign in with
    // nothing behind it. There is no server picker to go back to, so there
    // is no Back button (Back is left to the system / closes the app).
    await pumpApp(tester, Destinations.serverSelect);
    expect(find.byType(LoginScreen), findsOneWidget);
    expect(tester.widget<LoginScreen>(find.byType(LoginScreen)).backToServerList,
        isTrue);

    // Quick Connect is shown first...
    expect(find.text('123 456'), findsOneWidget);
    expect(find.widgetWithText(OutlinedButton, l10n.back), findsNothing);

    // ...and the password form has none either.
    final passwordToggle = find.widgetWithText(OutlinedButton, l10n.password);
    await tester.ensureVisible(passwordToggle);
    await tester.tap(passwordToggle);
    await settle(tester);
    expect(find.widgetWithText(OutlinedButton, l10n.signIn), findsOneWidget);
    expect(find.widgetWithText(OutlinedButton, l10n.back), findsNothing);

    await unmount(tester);
  });

  testWidgets('back button stays when a user list is behind the sign in', (
    tester,
  ) async {
    saved = [_soulflixServer];

    await pumpApp(
      tester,
      '${Destinations.login}?serverId=${_soulflixServer.id}',
    );

    expect(find.widgetWithText(OutlinedButton, l10n.back), findsOneWidget);

    await unmount(tester);
  });

  testWidgets('quick_connect_button_visible', (tester) async {
    saved = [_soulflixServer];

    await pumpApp(
      tester,
      '${Destinations.login}?serverId=${_soulflixServer.id}',
    );

    expect(find.text(l10n.quickConnect), findsOneWidget);
    // It is the method shown first, with a code to approve.
    expect(find.text('123 456'), findsOneWidget);

    await unmount(tester);
  });

  Future<void> signInFailingWith(
    WidgetTester tester,
    DioException failure,
  ) async {
    saved = [_soulflixServer];
    authApi.signInFailure = failure;

    await pumpApp(
      tester,
      '${Destinations.login}?serverId=${_soulflixServer.id}&username=mom',
    );

    final passwordToggle = find.widgetWithText(OutlinedButton, l10n.password);
    await tester.ensureVisible(passwordToggle);
    await tester.tap(passwordToggle);
    await settle(tester);

    await tester.enterText(find.byType(TextField), 'secret');
    final signIn = find.widgetWithText(OutlinedButton, l10n.signIn);
    await tester.ensureVisible(signIn);
    await tester.tap(signIn);
    await settle(tester);
  }

  testWidgets('max_sessions_error_shows_plain_message', (tester) async {
    // What a production Jellyfin sends for the session limit: a 403 that
    // doesn't say why.
    await signInFailingWith(tester, _refusal(403, _jellyfinGeneric403));

    expect(find.text(_maxSessionsText), findsOneWidget);
    expect(find.text(l10n.loginForbidden), findsNothing);

    await unmount(tester);
  });

  testWidgets('max_sessions_server_text_shows_plain_message', (tester) async {
    // A server (or proxy) that passes Jellyfin's own text through.
    await signInFailingWith(tester, _refusal(500, _jellyfinMaxSessions));

    expect(find.text(_maxSessionsText), findsOneWidget);

    await unmount(tester);
  });

  group('session limit refusal', () {
    test('is recognised whatever the status or body shape', () async {
      for (final failure in [
        _refusal(403, _jellyfinGeneric403),
        _refusal(403, null),
        _refusal(403, _jellyfinMaxSessions),
        _refusal(401, _jellyfinMaxSessions),
        _refusal(500, _jellyfinMaxSessions),
        _refusal(403, {'Message': _jellyfinMaxSessions}),
        _refusal(403, {'title': 'Forbidden', 'detail': _jellyfinMaxSessions}),
      ]) {
        expect(await _signInFailingWith(failure), isA<TooManySessions>());
      }
    });

    test('other refusals keep upstream handling', () async {
      expect(
        await _signInFailingWith(_refusal(401, _jellyfinGeneric403)),
        isA<ApiClientError>(),
      );
      expect(
        await _signInFailingWith(_refusal(500, 'Error')),
        isA<ApiClientError>(),
      );
    });

    test('without the lock it is reported as upstream does', () async {
      SoulflixLock.debugServerUrl = '';
      expect(SoulflixLock.isLocked, isFalse);
      for (final body in [_jellyfinMaxSessions, _jellyfinGeneric403]) {
        expect(
          await _signInFailingWith(_refusal(403, body)),
          isA<SignInForbidden>(),
        );
      }
    });

    test('reads the same in English, en_GB and other languages', () {
      for (final locale in const [
        Locale('en'),
        Locale('en', 'GB'),
        Locale('de'),
        Locale('ja'),
      ]) {
        expect(
          lookupAppLocalizations(locale).signInTooManySessions,
          _maxSessionsText,
          reason: '$locale',
        );
      }
    });
  });

  group('SoulflixLock', () {
    test('matches the locked server by host, port and path', () {
      expect(SoulflixLock.isLockedServer(_soulflixServer), isTrue);
      expect(SoulflixLock.isLockedServer(_otherServer), isFalse);
      SoulflixLock.debugServerUrl = 'watch.soulflix.invalid/';
      expect(SoulflixLock.isLockedServer(_soulflixServer), isTrue);
    });

    test('an empty URL means not locked', () {
      SoulflixLock.debugServerUrl = '';
      expect(SoulflixLock.isLocked, isFalse);
      expect(SoulflixLock.isLockedServer(_soulflixServer), isFalse);
    });
  });
}
