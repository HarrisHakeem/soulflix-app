from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from apply_branding import apply_branding  # noqa: E402
from make_server_lock_patch import (  # noqa: E402
    L10N_KEY, L10N_TEXT, build_patch, l10n_locale_files,
)

PATCH = REPO / "branding" / "patches" / "03-locked-server.patch"
PATCH_TEXT = PATCH.read_text(encoding="utf-8") if PATCH.exists() else ""
MESSAGE = "Can't sign in — too many devices are signed in, or your account is paused. Ask Soul."
# The same, as a Dart single-quoted literal (what gen-l10n writes).
DART_MESSAGE = "'" + MESSAGE.replace("'", "\\'") + "'"


def _block(path: str) -> str:
    parts = PATCH_TEXT.split(f"diff --git a/{path} ")
    assert len(parts) == 2, f"{path} not in the patch"
    return parts[1].split("\ndiff --git")[0]


def _added(block: str) -> list[str]:
    return [l[1:] for l in block.splitlines() if l.startswith("+") and not l.startswith("+++")]


def test_message_is_verbatim():
    assert L10N_TEXT == MESSAGE
    assert "—" in L10N_TEXT  # an em dash, not a hyphen
    assert "Can't" in L10N_TEXT  # a straight apostrophe


def test_generator_is_deterministic_and_matches_the_committed_patch():
    first = build_patch()
    second = build_patch()
    assert first == second
    assert first == PATCH_TEXT


@pytest.mark.parametrize("line", [
    # The URL is compiled in; empty means upstream behaviour.
    "+  static const String compiledServerUrl = String.fromEnvironment(",
    "+    'SOULFLIX_SERVER_URL',",
    "+  static bool get isLocked => serverUrl.isNotEmpty;",
    # Server picker: straight to the locked server's sign in, nothing else shown.
    "+    if (SoulflixLock.isLocked) {",
    "+      unawaited(_openLockedServer());",
    "+          await _addServerWithoutAutoNavigation(SoulflixLock.serverUrl);",
    "+    if (server == null || server.serverType != ServerType.jellyfin) {",
    "+        path: Destinations.login,",
    "+    if (SoulflixLock.isLocked) return _buildLocked(context);",
    # Select Server hidden elsewhere; the router keeps other servers out.
    "+                if (!SoulflixLock.isLocked)",
    "+      if (!PlatformDetection.isWeb && !SoulflixLock.isLocked)",
    # Locked, with nothing behind the sign in / user list: no Back button,
    # Back closes the app on Android and is left to the system elsewhere.
    "+  bool get _backLeavesApp =>",
    "+    if (_backLeavesApp && !PlatformDetection.isAndroid) return child;",
    "+      if (PlatformDetection.isAndroid) unawaited(SystemNavigator.pop());",
    "+        if (!_backLeavesApp) ...[",
    "+            if (!_backLeavesApp)",
    "+      if (!PlatformDetection.isAndroid) return _buildContent(context);",
    # dart format style for the hidden Select Server buttons.
    "+                if (!SoulflixLock.isLocked)\n+                  _pillButton(",
    "+            if (!SoulflixLock.isLocked)\n+              TextButton(",
    "+    if (_authRoutes.contains(path)) return _soulflixLockedAuthRedirect(state);",
    "+  if (path == Destinations.embyConnect || path == Destinations.plexSignIn) {",
    # Session limit.
    "+class TooManySessions extends LoginState {",
    "+    if (SoulflixLock.isMaxSessionsRefusal(",
    "+      e.response?.statusCode,",
    "+      (status == 403 ||",
    "+          TooManySessions() => l10n.signInTooManySessions,",
    "+          _finishLoginWithError(l10n.signInTooManySessions);",
    f'+  "{L10N_KEY}": "{MESSAGE}",',
    f'+    "{L10N_KEY}": "{MESSAGE}"',
    f"+  String get {L10N_KEY};",
    f"+  String get {L10N_KEY} =>\n+      {DART_MESSAGE};",
])
def test_patch_contains(line):
    assert line in PATCH_TEXT


def test_max_sessions_check_comes_before_the_generic_403():
    block = _block("lib/auth/repositories/auth_repository.dart")
    assert block.index("isMaxSessionsRefusal") < block.index(" if (isSignInForbidden(e)) {")


def test_every_language_gets_the_english_text():
    """gen-l10n gives an untranslated key the template's text in every language."""
    for rel in l10n_locale_files():
        added = _added(_block(rel))
        want = 2 if rel.endswith("_en.dart") else 1  # en and its en_GB subclass
        assert added.count(f"  String get {L10N_KEY} =>") == want, rel
        assert added.count(f"      {DART_MESSAGE};") == want, rel


def test_no_moonfin_in_added_text():
    """Added lines may mention Moonfin only in comments (package:moonfin imports are lowercase)."""
    for l in PATCH_TEXT.splitlines():
        if l.startswith("+") and not l.startswith("+++"):
            assert "Moonfin" not in l.split("//")[0], l


def test_login_test_has_the_required_cases():
    text = (REPO / "branding/tests/soulflix_login_test.dart").read_text(encoding="utf-8")
    for name in ("opens_on_login_not_server_picker", "no_add_server_entry_point",
                 "quick_connect_button_visible", "max_sessions_error_shows_plain_message"):
        assert f"testWidgets('{name}'" in text, name
    assert MESSAGE in text
    assert "User is at their maximum number of sessions" in text


def test_test_sh_runs_upstream_unlocked_and_soulflix_tests_locked():
    text = (REPO / "scripts/test.sh").read_text()
    phase1 = text.index("# Phase 1:")
    phase2 = text.index("# Phase 2:")
    # Upstream's suite runs without the define, SOULFLIX's own tests with it.
    assert 'run flutter test "${upstream_tests[@]}"' in text[phase1:phase2]
    assert "--dart-define" not in text[phase1:phase2].split("\n# Phase 2:")[0].replace(
        "no SOULFLIX_SERVER_URL", "")
    assert 'flutter test --dart-define=SOULFLIX_SERVER_URL="$url" "${ours[@]}"' in text[phase2:]
    assert 'ours+=("test/$(basename "$f")")' in text
    # The URL is never echoed.
    assert 'echo "$url"' not in text and "run flutter test --dart-define" not in text


def test_shebang_scripts_are_executable_in_git():
    import subprocess
    out = subprocess.run(["git", "ls-files", "-s", "scripts/"], cwd=REPO,
                         capture_output=True, text=True, check=True).stdout
    modes = {line.split()[3]: line.split()[0] for line in out.splitlines()}
    for rel, mode in modes.items():
        if (REPO / rel).read_bytes().startswith(b"#!"):
            assert mode == "100755", rel


def _apply(tmp_path: Path) -> Path:
    env = tmp_path / "private.env"
    env.write_text("SOULFLIX_SERVER_URL=https://example.invalid:8920\n")
    out = tmp_path / "out"
    apply_branding(REPO / "upstream", out, REPO / "branding", env)
    return out


def test_applies_after_identity_and_defaults_against_real_upstream(tmp_path):
    out = _apply(tmp_path)
    lock = (out / "lib/soulflix/soulflix_lock.dart").read_text()
    assert "String.fromEnvironment(\n    'SOULFLIX_SERVER_URL'," in lock
    select = (out / "lib/ui/screens/auth/server_select_screen.dart").read_text()
    assert "Future<void> _openLockedServer() async {" in select
    # 01 is still in effect underneath, and 02.
    assert "'SOULFLIX User'" in select
    en = (out / "lib/l10n/app_localizations_en.dart").read_text(encoding="utf-8")
    assert "String get appTitle => 'SOULFLIX';" in en
    assert "return 'Because you watched $title';" in en
    assert f"String get {L10N_KEY} =>\n      {DART_MESSAGE};" in en
    assert (out / "test/soulflix_login_test.dart").is_file()
    # The arb files stay valid JSON with the new key (en + en_GB).
    en_arb = json.loads((out / "lib/l10n/app_en.arb").read_text(encoding="utf-8"))
    gb_arb = json.loads((out / "lib/l10n/app_en_GB.arb").read_text(encoding="utf-8"))
    assert en_arb[L10N_KEY] == MESSAGE
    assert en_arb[f"@{L10N_KEY}"]["description"]
    assert gb_arb[L10N_KEY] == MESSAGE
    # The URL itself only goes to out/.soulflix.env, never into the sources.
    assert "example.invalid" not in lock
