from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from apply_branding import apply_branding  # noqa: E402
from make_intro_patch import INTRO_DART, build_patch  # noqa: E402
import make_intro_preview as preview  # noqa: E402

PATCH = REPO / "branding" / "patches" / "05-intro.patch"
PATCH_TEXT = PATCH.read_text(encoding="utf-8") if PATCH.exists() else ""
MAIN = "lib/main.dart"


def _block(path: str) -> str:
    parts = PATCH_TEXT.split(f"diff --git a/{path} ")
    assert len(parts) == 2, f"{path} not in the patch"
    return parts[1].split("\ndiff --git")[0]


def _added(block: str) -> list[str]:
    return [l[1:] for l in block.splitlines() if l.startswith("+") and not l.startswith("+++")]


def _removed(block: str) -> list[str]:
    return [l[1:] for l in block.splitlines() if l.startswith("-") and not l.startswith("---")]


def test_generator_is_deterministic_and_matches_the_committed_patch():
    first = build_patch()
    assert first == build_patch()
    assert first == PATCH_TEXT


def test_patch_touches_only_main_and_the_new_widget():
    files = re.findall(r"^diff --git a/(\S+) ", PATCH_TEXT, re.M)
    assert sorted(files) == sorted([INTRO_DART, MAIN])
    assert "--- /dev/null" in _block(INTRO_DART)
    assert "index 0000000000000000000000000000000000000000.." in _block(INTRO_DART)  # --full-index


def test_main_wraps_the_app_and_changes_nothing_else():
    block = _block(MAIN)
    assert [l.strip() for l in _removed(block)] == ["runApp(const MoonfinApp());"]
    added = [l.strip() for l in _added(block)]
    assert "import 'soulflix/soulflix_intro.dart';" in added
    assert "runApp(const SoulflixIntro(child: MoonfinApp()));" in added
    # Every startup step still runs before runApp, exactly as upstream: the
    # intro is built in the same first frame as the app, beside it.
    assert all(not l.startswith("await") for l in added)


@pytest.mark.parametrize("line", [
    "class SoulflixIntro extends StatefulWidget {",
    "static const background = Color(0xFF0A0A0C);",
    "static const accent = Color(0xFFDE0506);",
    "static const logoAsset = 'assets/images/logo_and_text.png';",
    "static const total = Duration(milliseconds: 1800);",
    "static const deadline = Duration(milliseconds: 2000);",
    "static const reducedMotionHold = Duration(milliseconds: 500);",
    "static bool debugDisabled = false;",
    "static void debugReset() {",
    "_still = MediaQuery.maybeDisableAnimationsOf(context) ?? false;",
    "HardwareKeyboard.instance.addHandler(_onHardwareKey);",
    "HardwareKeyboard.instance.removeHandler(_onHardwareKey);",
    "FocusManager.instance.addEarlyKeyEventHandler(_onFocusKey);",
    "FocusManager.instance.removeEarlyKeyEventHandler(_onFocusKey);",
    "static const _backFollowUp = Duration(milliseconds: 500);",
    "if (key == LogicalKeyboardKey.guide || key.isRecordingsKey) return false;",
    "return PlatformDetection.isAndroid && key == LogicalKeyboardKey.goBack;",
    "if (_heldKeyIsBack) _armBackAbsorber();",
    "scheduleMicrotask(_releaseHeldKey);",
    "Future<bool> didPopRoute() async {",
    "_deadlineTimer = Timer(SoulflixIntro.deadline, _finish);",
    "behavior: HitTestBehavior.opaque,",
    "onTap: _finish,",
    "fit: StackFit.expand,",
    "widget.child,",
])
def test_intro_widget_has(line):
    assert line in [l.strip() for l in _added(_block(INTRO_DART))]


def test_no_audio_and_no_new_dependency():
    added = "\n".join(_added(_block(INTRO_DART)))
    for word in ("audio", "Audio", "lottie", "Lottie", "AudioPlayer", "SystemSound"):
        assert word not in added
    assert "pubspec.yaml" not in PATCH_TEXT


def test_intro_never_waits_on_anything():
    """No network, no GetIt, no await: the intro only animates and times out."""
    added = "\n".join(_added(_block(INTRO_DART)))
    for word in ("await ", "GetIt", "http", "Dio", "Future.delayed"):
        assert word not in added, word


def test_no_moonfin_in_user_visible_strings():
    for l in _added(PATCH_TEXT):
        code = l.split("//")[0]
        for s in re.findall(r"'([^']*)'", code):
            assert "Moonfin" not in s and "moonfin" not in s.replace("package:moonfin/", ""), l


def test_intro_test_has_the_required_cases():
    text = (REPO / "branding/tests/soulflix_intro_test.dart").read_text(encoding="utf-8")
    for name in ("intro_finishes_within_2s", "tap_skips_intro", "intro_once_per_cold_start",
                 "server_unreachable_shows_retry_after_intro"):
        assert f"testWidgets('{name}'" in text, name


def test_dart_timing_matches_the_preview():
    """The preview renders with the same numbers the widget animates with."""
    source = (REPO / "scripts/make_intro_patch.py").read_text(encoding="utf-8")
    dart = dict(re.findall(r"static const (\w+Ms) = ([\d.]+);", source))
    assert {k: float(v) for k, v in dart.items()} == preview.TIMING


def test_frame_math():
    f0 = preview.frame_at(0)
    assert (f0.logo, f0.scale, f0.glow, f0.overlay) == (0.0, 0.85, 0.0, 1.0)
    f_rise = preview.frame_at(preview.TIMING["riseMs"])
    assert f_rise.logo == 1.0 and f_rise.scale == 1.0
    peak = preview.TIMING["glowStartMs"] + preview.TIMING["glowMs"] / 2
    assert preview.frame_at(peak).glow == pytest.approx(1.0)
    assert preview.frame_at(preview.TIMING["totalMs"]).overlay == 0.0
    # The wordmark is gone before the background starts to fade, so it never
    # shows over the app's own logo.
    logo_gone = preview.TIMING["logoFadeStartMs"] + preview.TIMING["logoFadeMs"]
    assert preview.frame_at(logo_gone).logo == 0.0
    assert preview.TIMING["fadeStartMs"] < logo_gone
    for ms in range(int(preview.TIMING["fadeStartMs"]), 1801, 10):
        f = preview.frame_at(ms)
        assert f.logo * f.overlay <= 0.25, ms
    assert preview.TIMING["totalMs"] <= 1800


def test_preview_files():
    frames = sorted((REPO / "branding/assets/preview/intro").glob("frame-*.png"))
    assert len(frames) == preview.FRAME_COUNT == 12
    from PIL import Image
    for f in frames:
        assert Image.open(f).size == (540, 960)
    gif = REPO / "branding/assets/preview/intro-preview.gif"
    assert gif.is_file() and gif.stat().st_size <= 2 * 1024 * 1024


def test_shebang_scripts_are_executable_in_git():
    out = subprocess.run(["git", "ls-files", "-s", "scripts/"], cwd=REPO,
                         capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        mode, rel = line.split()[0], line.split()[3]
        if (REPO / rel).read_bytes().startswith(b"#!"):
            assert mode == "100755", rel


def test_applies_after_01_to_04_against_real_upstream(tmp_path):
    env = tmp_path / "private.env"
    env.write_text("SOULFLIX_SERVER_URL=https://example.invalid:8920\n")
    out = tmp_path / "out"
    apply_branding(REPO / "upstream", out, REPO / "branding", env)
    main = (out / MAIN).read_text(encoding="utf-8")
    assert main.count("runApp(const SoulflixIntro(child: MoonfinApp()));") == 1
    assert "runApp(const MoonfinApp());" not in main
    assert "class SoulflixIntro extends StatefulWidget {" in (out / INTRO_DART).read_text()
    # 01-04 still in effect underneath.
    en = (out / "lib/l10n/app_localizations_en.dart").read_text(encoding="utf-8")
    assert "String get appTitle => 'SOULFLIX';" in en
    assert "String get homeShowsChip => 'Shows';" in en
    assert (out / "lib/soulflix/soulflix_top_chips.dart").is_file()
    assert (out / "test/soulflix_intro_test.dart").is_file()
