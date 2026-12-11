#!/usr/bin/env python3
"""Regenerate branding/patches/03-locked-server.patch: one locked Jellyfin server.

Builds a temp git repo holding only the upstream files this patch touches,
applies 01-identity.patch and 02-defaults.patch to them (03 is applied after
both), makes the edits below with exact-count replacements that fail loudly
if upstream changed, and writes `git diff --cached --full-index`.

    python3 scripts/make_server_lock_patch.py

The server URL is compiled in with --dart-define=SOULFLIX_SERVER_URL=<url>
and read by lib/soulflix/soulflix_lock.dart. When the define is empty every
check is false and the app behaves like upstream (normal server picker), so
upstream's own tests keep their meaning. When it is set:
  - the server picker saves that server silently (if it isn't yet) and opens
    its sign in; saved and discovered servers and Add Server are not shown;
  - "Select Server" is gone from the user list and the user menu, and the
    router sends any other server's user list / sign in, Emby Connect and
    Plex sign in back to the picker (that is, to the locked server);
  - only a Jellyfin server is accepted at the URL;
  - any 403 on sign in, and Jellyfin's session-limit text ("User is at their
    maximum number of sessions.") with any status, reads "Can't sign in —
    too many devices are signed in, or your account is paused. Ask Soul."
    (l10n key signInTooManySessions, English in every locale). Jellyfin
    sends the session limit as a 403 whose body outside development is only
    "Error processing request.", so the 403 itself is the signal.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "branding/patches/03-locked-server.patch"
EARLIER_PATCHES = (REPO / "branding/patches/01-identity.patch",
                   REPO / "branding/patches/02-defaults.patch")
LOCK_DART = "lib/soulflix/soulflix_lock.dart"

L10N_KEY = "signInTooManySessions"
L10N_TEXT = "Can't sign in — too many devices are signed in, or your account is paused. Ask Soul."
L10N_DESCRIPTION = ("SOULFLIX sign in error when the locked server refuses the account with a 403: "
                    "the session limit (too many devices), or an access schedule or disabled "
                    "account, which Jellyfin doesn't tell apart outside development")

SERVER_SELECT = "lib/ui/screens/auth/server_select_screen.dart"
LOGIN = "lib/ui/screens/auth/login_screen.dart"
SERVER_SCREEN = "lib/ui/screens/auth/server_screen.dart"
USER_MENU = "lib/ui/widgets/user_menu_dialog.dart"
ROUTER = "lib/ui/navigation/app_router.dart"
AUTH_REPO = "lib/auth/repositories/auth_repository.dart"
LOGIN_STATE = "lib/auth/models/login_state.dart"
EN_ARB = "lib/l10n/app_en.arb"
EN_GB_ARB = "lib/l10n/app_en_GB.arb"
L10N_BASE = "lib/l10n/app_localizations.dart"


def l10n_locale_files() -> list[str]:
    """Every generated per-language file (app_localizations_xx.dart), sorted."""
    files = sorted(p.name for p in (REPO / "upstream/lib/l10n").glob("app_localizations_*.dart"))
    if not files:
        raise PatchError("no generated l10n files under upstream/lib/l10n")
    return [f"lib/l10n/{f}" for f in files]


class PatchError(Exception):
    pass


def files() -> tuple[str, ...]:
    # Every existing upstream file this patch edits. An edit to a file not
    # listed here fails (the file is not in the temp repo).
    return (SERVER_SELECT, LOGIN, SERVER_SCREEN, USER_MENU, ROUTER, AUTH_REPO, LOGIN_STATE,
            EN_ARB, EN_GB_ARB, L10N_BASE, *l10n_locale_files())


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


# --- the lock itself ------------------------------------------------------------

LOCK_SOURCE = """\
// SOULFLIX: the app is locked to one Jellyfin server, compiled in with
// --dart-define=SOULFLIX_SERVER_URL=<url> (see scripts/test.sh and the build
// scripts). Without the define every check here is false and the app behaves
// exactly like upstream.
import 'package:flutter/foundation.dart';

import '../auth/models/server.dart';
import '../util/server_url.dart';

class SoulflixLock {
  SoulflixLock._();

  static const String compiledServerUrl = String.fromEnvironment(
    'SOULFLIX_SERVER_URL',
  );

  /// Tests set this instead of passing --dart-define. Null uses the compiled
  /// value; an empty string unlocks.
  @visibleForTesting
  static String? debugServerUrl;

  /// The id the locked server is saved under, once the picker has seen it.
  static String? _serverId;

  /// The locked server's address, normalized; empty when not locked.
  static String get serverUrl =>
      normalizeServerBaseUrl(debugServerUrl ?? compiledServerUrl);

  static bool get isLocked => serverUrl.isNotEmpty;

  static void rememberServer(Server server) => _serverId = server.id;

  @visibleForTesting
  static void debugReset() {
    debugServerUrl = null;
    _serverId = null;
  }

  /// Whether [server] is the locked one: the id it was saved under, or the
  /// same host, port and path as the compiled-in URL (any scheme).
  static bool isLockedServer(Server? server) {
    if (!isLocked || server == null) return false;
    if (_serverId != null && server.id == _serverId) return true;
    final want = _endpoint(serverUrl);
    final shown = server.displayAddress;
    return _endpoint(server.address) == want ||
        (shown != null && _endpoint(shown) == want);
  }

  static String _endpoint(String address) {
    final normalized = normalizeServerBaseUrl(address);
    final uri = Uri.tryParse(
      normalized.contains('://') ? normalized : 'https://$normalized',
    );
    if (uri == null || uri.host.isEmpty) return normalized.toLowerCase();
    final port = uri.hasPort && uri.port != 80 && uri.port != 443
        ? ':${uri.port}'
        : '';
    return '${uri.host.toLowerCase()}$port${uri.path}';
  }

  /// Part of the text Jellyfin's SessionManager refuses a sign in with when
  /// the user's session limit is reached: "User is at their maximum number
  /// of sessions." (a SecurityException, which Jellyfin answers with a 403).
  static const maxSessionsServerText = 'maximum number of sessions';

  /// Whether a failed sign in (HTTP [status], response [body]) gets the
  /// "too many devices, or account paused" message: any 403, since outside
  /// development Jellyfin's 403 body is only "Error processing request.",
  /// or the session-limit text with any status. Only on the locked server;
  /// a plain build reports it as upstream does.
  static bool isMaxSessionsRefusal(int? status, Object? body) =>
      isLocked &&
      (status == 403 ||
          (body != null &&
              body.toString().toLowerCase().contains(maxSessionsServerText)));
}
"""

IMPORT_FROM_SCREENS = "import '../../../soulflix/soulflix_lock.dart';\n"


# --- edits ----------------------------------------------------------------------

def server_select_edits(root: Path) -> None:
    rel = SERVER_SELECT
    insert_after(root, rel, "import '../../../util/web_diagnostics_failure.dart';\n",
                 IMPORT_FROM_SCREENS)
    edit(root, rel,
         "    _additionSub = _serverRepo.additionState.listen(_onAdditionState);\n"
         "    _loadServers();\n"
         "    _startDiscovery();\n",
         "    _additionSub = _serverRepo.additionState.listen(_onAdditionState);\n"
         "    // SOULFLIX: locked to one server, so nothing to discover or pick.\n"
         "    if (SoulflixLock.isLocked) {\n"
         "      unawaited(_openLockedServer());\n"
         "      return;\n"
         "    }\n"
         "    _loadServers();\n"
         "    _startDiscovery();\n")
    edit(root, rel, "  void _startDiscovery() {\n",
         "  /// SOULFLIX: saves the compiled-in server if it isn't saved yet (no other\n"
         "  /// saved server is shown) and opens its sign in. Only Jellyfin is taken.\n"
         "  Future<void> _openLockedServer() async {\n"
         "    if (_isConnecting) return;\n"
         "    setState(() {\n"
         "      _isConnecting = true;\n"
         "      _errorMessage = null;\n"
         "      _untrustedAddress = null;\n"
         "    });\n"
         "    Server? server;\n"
         "    try {\n"
         "      await _serverRepo.loadStoredServers();\n"
         "      server =\n"
         "          _serverRepo.servers.where(SoulflixLock.isLockedServer).firstOrNull ??\n"
         "          await _addServerWithoutAutoNavigation(SoulflixLock.serverUrl);\n"
         "    } catch (_) {\n"
         "      server = null;\n"
         "    }\n"
         "    if (!mounted) return;\n"
         "    final l10n = AppLocalizations.of(context);\n"
         "    if (server == null || server.serverType != ServerType.jellyfin) {\n"
         "      setState(() {\n"
         "        _isConnecting = false;\n"
         "        _errorMessage ??= l10n.unableToConnectToServer;\n"
         "      });\n"
         "      WidgetsBinding.instance.addPostFrameCallback((_) {\n"
         "        if (mounted) _addServerFocus.requestFocus();\n"
         "      });\n"
         "      return;\n"
         "    }\n"
         "    SoulflixLock.rememberServer(server);\n"
         "    setState(() => _isConnecting = false);\n"
         "    final noUsers = _authStore.getUsers(server.id).isEmpty;\n"
         "    context.go(\n"
         "      Uri(\n"
         "        path: Destinations.login,\n"
         "        queryParameters: {\n"
         "          'serverId': server.id,\n"
         "          if (noUsers) 'noUsers': 'true',\n"
         "        },\n"
         "      ).toString(),\n"
         "    );\n"
         "  }\n"
         "\n"
         "  void _startDiscovery() {\n")
    edit(root, rel,
         "    if (!mounted) return;\n"
         "    setState(() {\n"
         "      _isConnecting = true;\n"
         "      _errorMessage = null;\n"
         "      _untrustedAddress = null;\n"
         "    });\n"
         "    await _serverRepo.addServer(address);\n",
         "    if (!mounted) return;\n"
         "    if (SoulflixLock.isLocked) return _openLockedServer();\n"
         "    setState(() {\n"
         "      _isConnecting = true;\n"
         "      _errorMessage = null;\n"
         "      _untrustedAddress = null;\n"
         "    });\n"
         "    await _serverRepo.addServer(address);\n")
    # The retry button takes the focus node Add Server would have had.
    edit(root, rel,
         "    required String label,\n"
         "  }) {\n"
         "    return OutlinedButton.icon(\n"
         "      onPressed: onPressed,\n",
         "    required String label,\n"
         "    FocusNode? focusNode,\n"
         "  }) {\n"
         "    return OutlinedButton.icon(\n"
         "      focusNode: focusNode,\n"
         "      onPressed: onPressed,\n")
    edit(root, rel,
         "  @override\n"
         "  Widget build(BuildContext context) {\n"
         "    final servers = _serverRepo.servers;\n",
         "  @override\n"
         "  Widget build(BuildContext context) {\n"
         "    if (SoulflixLock.isLocked) return _buildLocked(context);\n"
         "    final servers = _serverRepo.servers;\n")
    edit(root, rel, "  Widget _buildSavedServerTile(Server server, {FocusNode? focusNode}) {\n",
         "  /// SOULFLIX: no saved or discovered servers and no Add Server, only the\n"
         "  /// locked server connecting, or why it couldn't with a retry.\n"
         "  Widget _buildLocked(BuildContext context) {\n"
         "    final l10n = AppLocalizations.of(context);\n"
         "    return LoginScaffold(\n"
         "      header: Padding(\n"
         "        padding: const EdgeInsets.only(bottom: 24),\n"
         "        child: Image.asset('assets/images/logo_and_text.png', height: 80),\n"
         "      ),\n"
         "      child: Column(\n"
         "        mainAxisSize: MainAxisSize.min,\n"
         "        children: [\n"
         "          if (_errorMessage == null)\n"
         "            const Padding(\n"
         "              padding: EdgeInsets.symmetric(vertical: 16),\n"
         "              child: Center(\n"
         "                child: SizedBox(\n"
         "                  height: 24,\n"
         "                  width: 24,\n"
         "                  child: CircularProgressIndicator(strokeWidth: 2),\n"
         "                ),\n"
         "              ),\n"
         "            )\n"
         "          else ...[\n"
         "            Text(\n"
         "              _errorMessage!,\n"
         "              textAlign: TextAlign.center,\n"
         "              style: TextStyle(color: _loginErrorColor, fontSize: 14),\n"
         "            ),\n"
         "            const SizedBox(height: 16),\n"
         "            if (_untrustedAddress != null) ...[\n"
         "              SizedBox(\n"
         "                width: double.infinity,\n"
         "                child: _buildFooterActionButton(\n"
         "                  onPressed: _isConnecting ? null : _allowSelfSignedAndRetry,\n"
         "                  icon: const Icon(Icons.gpp_maybe_outlined, size: 16),\n"
         "                  label: l10n.settingsAllowSelfSignedCerts,\n"
         "                ),\n"
         "              ),\n"
         "              const SizedBox(height: 8),\n"
         "            ],\n"
         "            SizedBox(\n"
         "              width: double.infinity,\n"
         "              child: _buildFooterActionButton(\n"
         "                focusNode: _addServerFocus,\n"
         "                onPressed: _isConnecting ? null : _openLockedServer,\n"
         "                icon: const Icon(Icons.refresh, size: 16),\n"
         "                label: l10n.retry,\n"
         "              ),\n"
         "            ),\n"
         "          ],\n"
         "        ],\n"
         "      ),\n"
         "    );\n"
         "  }\n"
         "\n"
         "  Widget _buildSavedServerTile(Server server, {FocusNode? focusNode}) {\n")


def login_edits(root: Path) -> None:
    rel = LOGIN
    insert_after(root, rel, "import '../../../util/web_diagnostics_failure.dart';\n",
                 IMPORT_FROM_SCREENS)
    insert_after(root, rel, "          SignInForbidden() => l10n.loginForbidden,\n",
                 f"          TooManySessions() => l10n.{L10N_KEY},\n")
    insert_after(root, rel,
                 "        case SignInForbidden():\n"
                 "          _finishLoginWithError(l10n.loginForbidden);\n",
                 "        case TooManySessions():\n"
                 f"          _finishLoginWithError(l10n.{L10N_KEY});\n")
    edit(root, rel,
         "  void _navigateBack() {\n"
         "    final server = _server;\n"
         "    if (server == null || widget.backToServerList) {\n",
         "  /// SOULFLIX: locked, with no user list behind this screen, there is\n"
         "  /// nothing to go back to (no server picker), so Back leaves the app and\n"
         "  /// the screen shows no Back button.\n"
         "  bool get _backLeavesApp =>\n"
         "      SoulflixLock.isLocked && (_server == null || widget.backToServerList);\n"
         "\n"
         "  /// Android closes the app on Back; on iOS and tvOS Back (Menu) is left to\n"
         "  /// the system, so no scope intercepts it.\n"
         "  Widget _backScope({required Widget child}) {\n"
         "    if (_backLeavesApp && !PlatformDetection.isAndroid) return child;\n"
         "    return SignInBackScope(onBack: _navigateBack, child: child);\n"
         "  }\n"
         "\n"
         "  void _navigateBack() {\n"
         "    final server = _server;\n"
         "    if (_backLeavesApp) {\n"
         "      if (PlatformDetection.isAndroid) unawaited(SystemNavigator.pop());\n"
         "      return;\n"
         "    }\n"
         "    if (server == null || widget.backToServerList) {\n")
    edit(root, rel,
         "      return SignInBackScope(\n"
         "        onBack: _navigateBack,\n"
         "        child: const Scaffold(body: Center(child: CircularProgressIndicator())),\n",
         "      return _backScope(\n"
         "        child: const Scaffold(body: Center(child: CircularProgressIndicator())),\n")
    edit(root, rel,
         "    return SignInBackScope(\n"
         "      onBack: _navigateBack,\n"
         "      child: LoginScaffold(\n",
         "    return _backScope(\n"
         "      child: LoginScaffold(\n")
    edit(root, rel,
         "        const SizedBox(height: 24),\n"
         "        _buildActionButton(\n"
         "          label: l10n.back,\n"
         "          focusNode: _backFocus,\n"
         "          onPressed: _navigateBack,\n"
         "        ),\n",
         "        if (!_backLeavesApp) ...[\n"
         "          const SizedBox(height: 24),\n"
         "          _buildActionButton(\n"
         "            label: l10n.back,\n"
         "            focusNode: _backFocus,\n"
         "            onPressed: _navigateBack,\n"
         "          ),\n"
         "        ],\n")
    edit(root, rel,
         "          children: [\n"
         "            _buildActionButton(\n"
         "              label: l10n.back,\n"
         "              focusNode: _backFocus,\n"
         "              onPressed: _navigateBack,\n"
         "            ),\n",
         "          children: [\n"
         "            if (!_backLeavesApp)\n"
         "              _buildActionButton(\n"
         "                label: l10n.back,\n"
         "                focusNode: _backFocus,\n"
         "                onPressed: _navigateBack,\n"
         "              ),\n")


def only_when_unlocked(root: Path, rel: str, block: str, indent: str) -> None:
    """Puts `if (!SoulflixLock.isLocked)` before a list element [block] (each
    line starting with [indent]), indented as dart format does."""
    lines = block.splitlines(keepends=True)
    if not all(l.startswith(indent) for l in lines):
        raise PatchError(f"{rel}: block is not indented by {len(indent)}")
    edit(root, rel, block,
         f"{indent}if (!SoulflixLock.isLocked)\n" + "".join("  " + l for l in lines))


def server_screen_edits(root: Path) -> None:
    rel = SERVER_SCREEN
    edit(root, rel, "import 'package:flutter/material.dart';\n",
         "import 'dart:async';\n\nimport 'package:flutter/material.dart';\n"
         "import 'package:flutter/services.dart';\n")
    insert_after(root, rel, "import '../../../l10n/app_localizations.dart';\n",
                 IMPORT_FROM_SCREENS)
    edit(root, rel,
         "  Widget build(BuildContext context) => SignInBackScope(\n"
         "    onBack: () => context.go(Destinations.serverSelect),\n"
         "    child: _buildContent(context),\n"
         "  );\n",
         "  Widget build(BuildContext context) {\n"
         "    // SOULFLIX: locked, there is no server picker behind the user list, so\n"
         "    // Back leaves the app: Android closes it, and on iOS and tvOS Back\n"
         "    // (Menu) is left to the system, so no scope intercepts it.\n"
         "    if (SoulflixLock.isLocked) {\n"
         "      if (!PlatformDetection.isAndroid) return _buildContent(context);\n"
         "      return SignInBackScope(\n"
         "        onBack: () => unawaited(SystemNavigator.pop()),\n"
         "        child: _buildContent(context),\n"
         "      );\n"
         "    }\n"
         "    return SignInBackScope(\n"
         "      onBack: () => context.go(Destinations.serverSelect),\n"
         "      child: _buildContent(context),\n"
         "    );\n"
         "  }\n")
    only_when_unlocked(root, rel,
                       "                _pillButton(\n"
                       "                  icon: Icons.home,\n"
                       "                  label: l10n.selectServer,\n"
                       "                  onPressed: () => context.go(Destinations.serverSelect),\n"
                       "                ),\n",
                       "                ")
    only_when_unlocked(root, rel,
                       "            TextButton(\n"
                       "              onPressed: () => context.go(Destinations.serverSelect),\n"
                       "              style: TextButton.styleFrom(\n"
                       "                foregroundColor: AppColorScheme.onSurface.withValues(alpha: 0.78),\n"
                       "                minimumSize: const Size(0, 44),\n"
                       "              ),\n"
                       "              child: Text(l10n.selectServer),\n"
                       "            ),\n",
                       "            ")


def user_menu_edits(root: Path) -> None:
    rel = USER_MENU
    insert_after(root, rel, "import '../../l10n/app_localizations.dart';\n",
                 "import '../../soulflix/soulflix_lock.dart';\n")
    edit(root, rel,
         "      if (!PlatformDetection.isWeb)\n"
         "        action(l10n.selectServer, _changeServer, icon: Icons.home),\n",
         "      if (!PlatformDetection.isWeb && !SoulflixLock.isLocked)\n"
         "        action(l10n.selectServer, _changeServer, icon: Icons.home),\n")


def router_edits(root: Path) -> None:
    rel = ROUTER
    insert_after(root, rel, "import '../../di/injection.dart';\n",
                 "import '../../soulflix/soulflix_lock.dart';\n")
    edit(root, rel, "    if (_authRoutes.contains(path)) return null;\n",
         "    if (_authRoutes.contains(path)) return _soulflixLockedAuthRedirect(state);\n")
    edit(root, rel, "/// Whether first-run setup still has something to ask about.\n",
         "/// SOULFLIX: with the server locked, the user list and sign in open only\n"
         "/// for that server, and Emby Connect and Plex sign in not at all. Anything\n"
         "/// else goes to the server picker, which opens the locked server's sign in.\n"
         "String? _soulflixLockedAuthRedirect(GoRouterState state) {\n"
         "  if (!SoulflixLock.isLocked) return null;\n"
         "  final path = state.uri.path;\n"
         "  if (path == Destinations.embyConnect || path == Destinations.plexSignIn) {\n"
         "    return Destinations.serverSelect;\n"
         "  }\n"
         "  if (path == Destinations.server || path == Destinations.login) {\n"
         "    final serverId = state.uri.queryParameters['serverId'];\n"
         "    final server = serverId == null\n"
         "        ? null\n"
         "        : GetIt.instance<ServerRepository>().getServer(serverId);\n"
         "    // An unknown id is left to the screen, which sends it to the picker.\n"
         "    if (server != null && !SoulflixLock.isLockedServer(server)) {\n"
         "      return Destinations.serverSelect;\n"
         "    }\n"
         "  }\n"
         "  return null;\n"
         "}\n"
         "\n"
         "/// Whether first-run setup still has something to ask about.\n")


def auth_edits(root: Path) -> None:
    insert_after(root, LOGIN_STATE,
                 "class SignInForbidden extends LoginState {\n  const SignInForbidden();\n}\n",
                 "\n"
                 "/// SOULFLIX: Jellyfin refused the sign in because the account is already\n"
                 "/// signed in on as many devices as its session limit allows.\n"
                 "class TooManySessions extends LoginState {\n"
                 "  const TooManySessions();\n"
                 "}\n")
    insert_after(root, AUTH_REPO, "import '../../util/network_errors.dart';\n",
                 "import '../../soulflix/soulflix_lock.dart';\n")
    edit(root, AUTH_REPO,
         "    if (isSignInForbidden(e)) {\n      const state = SignInForbidden();\n",
         "    // SOULFLIX: on the locked server a 403 (Jellyfin's session limit, or an\n"
         "    // access schedule or disabled account, which it doesn't tell apart)\n"
         "    // gets a message that says to ask Soul.\n"
         "    if (SoulflixLock.isMaxSessionsRefusal(\n"
         "      e.response?.statusCode,\n"
         "      e.response?.data,\n"
         "    )) {\n"
         "      return _emit(const TooManySessions());\n"
         "    }\n"
         "    if (isSignInForbidden(e)) {\n      const state = SignInForbidden();\n")


def _dart_str(s: str) -> str:
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'").replace("$", "\\$") + "'"


def l10n_edits(root: Path) -> None:
    # The template (en) and en_GB carry the string; gen-l10n gives every other
    # language the English text, which is what the generated files get here.
    import json
    insert_after(root, EN_ARB,
                 '  "@loginForbidden": {\n'
                 '    "description": "Sign in error when the server refuses the account with a 403, '
                 'which Jellyfin does for an access schedule, a lockout or a disabled account '
                 'without saying which"\n'
                 '  },\n',
                 f'  "{L10N_KEY}": {json.dumps(L10N_TEXT, ensure_ascii=False)},\n'
                 f'  "@{L10N_KEY}": {{\n'
                 f'    "description": {json.dumps(L10N_DESCRIPTION)}\n'
                 '  },\n')
    gb = root / EN_GB_ARB
    text = gb.read_text(encoding="utf-8")
    if not text.endswith("\n    }\n}\n"):
        raise PatchError(f"{EN_GB_ARB}: unexpected end of file")
    gb.write_text(text[: -len("\n}\n")] + ",\n"
                  f'    "{L10N_KEY}": {json.dumps(L10N_TEXT, ensure_ascii=False)}\n}}\n',
                  encoding="utf-8")

    insert_after(root, L10N_BASE, "  String get loginForbidden;\n",
                 "\n"
                 f"  /// {L10N_DESCRIPTION}\n"
                 "  ///\n"
                 "  /// In en, this message translates to:\n"
                 f"  /// **{_dart_str(L10N_TEXT)}**\n"
                 f"  String get {L10N_KEY};\n")

    # Wrapped as gen-l10n (dart format) writes a getter longer than a line.
    getter = f"  @override\n  String get {L10N_KEY} =>\n      {_dart_str(L10N_TEXT)};\n"
    for rel in l10n_locale_files():
        p = root / rel
        text = p.read_text(encoding="utf-8")
        at = text.find("  String get loginForbidden =>")
        if at < 0:
            raise PatchError(f"{rel}: no loginForbidden getter")
        header = text.rfind("\nclass ", 0, at)
        if not text.startswith(" extends AppLocalizations {", text.index(" extends", header)):
            raise PatchError(f"{rel}: first loginForbidden is not in the language's base class")
        end = text.find("\n\n", at)
        if end < 0:
            raise PatchError(f"{rel}: loginForbidden getter has no end")
        p.write_text(text[:end] + "\n\n" + getter.rstrip("\n") + text[end:], encoding="utf-8")

    en = root / "lib/l10n/app_localizations_en.dart"
    text = en.read_text(encoding="utf-8")
    last = text.rfind("\nclass ")
    if not text.startswith("\nclass AppLocalizationsEnGb extends AppLocalizationsEn {", last):
        raise PatchError("app_localizations_en.dart: en_GB is not the last class")
    if not text.endswith("\n}\n"):
        raise PatchError("app_localizations_en.dart: unexpected end of file")
    en.write_text(text[: -len("}\n")] + "\n" + getter + "}\n", encoding="utf-8")


def all_edits(root: Path) -> None:
    (root / LOCK_DART).parent.mkdir(parents=True, exist_ok=True)
    (root / LOCK_DART).write_text(LOCK_SOURCE, encoding="utf-8")
    server_select_edits(root)
    login_edits(root)
    server_screen_edits(root)
    user_menu_edits(root)
    router_edits(root)
    auth_edits(root)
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
        # 03 applies on top of 01 and 02, so author it against their result.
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
        print(f"make_server_lock_patch: {e}", file=sys.stderr)
        return 1
    OUT.write_text(diff, encoding="utf-8")
    print(f"make_server_lock_patch: wrote {OUT.relative_to(REPO)} "
          f"({diff.count('diff --git')} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
