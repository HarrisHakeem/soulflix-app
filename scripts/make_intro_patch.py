#!/usr/bin/env python3
"""Regenerate branding/patches/05-intro.patch: the SOULFLIX launch intro.

Builds a temp git repo holding only the upstream files this patch touches,
applies 01-04 to them (05 is applied after all four), makes the edits below
with exact-count replacements that fail loudly if upstream changed, and
writes `git diff --cached --full-index`.

    python3 scripts/make_intro_patch.py

The intro is a widget, SoulflixIntro (lib/soulflix/soulflix_intro.dart), that
main() wraps around the app: runApp(const SoulflixIntro(child: MoonfinApp())).
It is silent and has no new dependency. It draws the SOULFLIX wordmark
(assets/images/logo_and_text.png, replaced by Task 4) on #0A0A0C: it fades
in while it scales 0.85 -> 1.0, pulses a red (#DE0506) glow, then fades out
to the app, 1.8 s in all (reduced motion: the still logo for 0.5 s).

  - Startup is not delayed: the app is built under the intro in the same
    first frame, so its startup screen, session restore and server check
    run while the intro plays. The intro waits on nothing.
  - A 2 s timer ends it whatever happens (no frames, slow decode...).
  - Tap, any key or remote button, or system back skips it at once; the
    key stops there (FocusManager's early key handler), so it does not
    also press anything in the app below.
  - Once per process (a static flag), so once per cold start: never on
    resume, navigation or a rebuilt root.
No upstream test pumps main() or MoonfinApp, so upstream's suite never sees
it; SoulflixIntro.debugDisabled is there for any test that would.
scripts/make_intro_preview.py renders a preview with the same timing.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "branding/patches/05-intro.patch"
EARLIER_PATCHES = tuple(REPO / "branding/patches" / name for name in (
    "01-identity.patch", "02-defaults.patch", "03-locked-server.patch", "04-top-chips.patch"))
INTRO_DART = "lib/soulflix/soulflix_intro.dart"
MAIN = "lib/main.dart"
FILES = (MAIN,)


class PatchError(Exception):
    pass


def edit(root: Path, rel: str, old: str, new: str, count: int = 1) -> None:
    p = root / rel
    if not p.is_file():
        raise PatchError(f"{rel}: not in FILES (or missing upstream)")
    text = p.read_text(encoding="utf-8")
    n = text.count(old)
    if n != count:
        raise PatchError(f"{rel}: expected {count} of {old!r}, found {n}")
    p.write_text(text.replace(old, new), encoding="utf-8")


# --- the intro ----------------------------------------------------------------
# The *Ms constants are mirrored by scripts/make_intro_preview.py (TIMING);
# tests/test_intro_patch.py checks they agree.

INTRO_SOURCE = """\
// SOULFLIX: the launch intro. main() wraps the app in it, so it plays once
// per cold start over whatever the app shows first, while the app starts
// underneath. Silent. Added by 05-intro.patch.
import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/foundation.dart' show visibleForTesting;
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

/// Plays the SOULFLIX wordmark over [child] the first time it is built in
/// this process, then gets out of the way. [child] is built at once, below
/// the intro, so nothing the app does at startup waits for it.
class SoulflixIntro extends StatefulWidget {
  const SoulflixIntro({super.key, required this.child});

  final Widget child;

  static const background = Color(0xFF0A0A0C);
  static const accent = Color(0xFFDE0506);
  static const logoAsset = 'assets/images/logo_and_text.png';

  /// The animation, start to finish.
  static const total = Duration(milliseconds: 1800);

  /// Ends the intro whatever else happens (no frames drawn, slow decode).
  static const deadline = Duration(milliseconds: 2000);

  /// With animations turned off: the still logo, this long.
  static const reducedMotionHold = Duration(milliseconds: 500);

  static const overlayKey = Key('soulflix-intro');

  /// Tests that pump the app root can turn the intro off.
  @visibleForTesting
  static bool debugDisabled = false;

  static bool _played = false;

  /// Forgets that the intro has played, as a new process would.
  @visibleForTesting
  static void debugReset() {
    _played = false;
    debugDisabled = false;
  }

  @override
  State<SoulflixIntro> createState() => _SoulflixIntroState();
}

/// What the intro looks like [ms] milliseconds in.
class SoulflixIntroFrame {
  const SoulflixIntroFrame({
    required this.logo,
    required this.scale,
    required this.glow,
    required this.overlay,
  });

  static const riseMs = 600.0;
  static const glowStartMs = 550.0;
  static const glowMs = 600.0;
  static const fadeStartMs = 1400.0;
  static const fadeMs = 400.0;
  static const totalMs = 1800.0;

  /// The wordmark's opacity, 0-1.
  final double logo;

  /// The wordmark's scale, 0.85-1.
  final double scale;

  /// The red glow behind the wordmark, 0-1.
  final double glow;

  /// The whole intro's opacity over the app, 1 then down to 0.
  final double overlay;

  static const still = SoulflixIntroFrame(
    logo: 1,
    scale: 1,
    glow: 0,
    overlay: 1,
  );

  factory SoulflixIntroFrame.at(double ms) {
    double unit(double x) => x < 0 ? 0 : (x > 1 ? 1 : x);
    // Ease out (cubic): quick at first, settling into place.
    final rise = 1 - math.pow(1 - unit(ms / riseMs), 3).toDouble();
    final pulse = unit((ms - glowStartMs) / glowMs);
    final glow = pulse <= 0 || pulse >= 1 ? 0.0 : math.sin(math.pi * pulse);
    // Smoothstep out to the app.
    final out = unit((ms - fadeStartMs) / fadeMs);
    return SoulflixIntroFrame(
      logo: rise,
      scale: 0.85 + 0.15 * rise,
      glow: glow,
      overlay: 1 - out * out * (3 - 2 * out),
    );
  }
}

class _SoulflixIntroState extends State<SoulflixIntro>
    with SingleTickerProviderStateMixin, WidgetsBindingObserver {
  bool _showing = false;
  bool _started = false;
  bool _still = false;
  AnimationController? _controller;
  Timer? _deadlineTimer;
  Timer? _holdTimer;

  @override
  void initState() {
    super.initState();
    if (SoulflixIntro._played || SoulflixIntro.debugDisabled) return;
    SoulflixIntro._played = true;
    _showing = true;
    FocusManager.instance.addEarlyKeyEventHandler(_onKey);
    WidgetsBinding.instance.addObserver(this);
    _deadlineTimer = Timer(SoulflixIntro.deadline, _finish);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_showing || _started) return;
    _started = true;
    _still = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    if (_still) {
      _holdTimer = Timer(SoulflixIntro.reducedMotionHold, _finish);
      return;
    }
    _controller = AnimationController(vsync: this, duration: SoulflixIntro.total)
      ..addStatusListener((status) {
        if (status == AnimationStatus.completed) _finish();
      })
      ..forward();
  }

  /// Any key or remote button skips the intro (select, enter and back
  /// included). Runs before the focus tree, and the key stops here: it does
  /// not also press whatever the app below has focused, and back does not
  /// leave the app.
  KeyEventResult _onKey(KeyEvent event) {
    if (!_showing) return KeyEventResult.ignored;
    // After this dispatch: not while the focus manager walks its handlers.
    if (event is KeyDownEvent) scheduleMicrotask(_finish);
    return KeyEventResult.handled;
  }

  /// System back while the intro shows skips it rather than leaving the app.
  @override
  Future<bool> didPopRoute() async {
    if (!_showing) return false;
    _finish();
    return true;
  }

  void _stopListening() {
    _deadlineTimer?.cancel();
    _holdTimer?.cancel();
    _controller?.stop();
    FocusManager.instance.removeEarlyKeyEventHandler(_onKey);
    WidgetsBinding.instance.removeObserver(this);
  }

  void _finish() {
    if (!_showing) return;
    _stopListening();
    if (mounted) {
      setState(() => _showing = false);
    } else {
      _showing = false;
    }
  }

  @override
  void dispose() {
    if (_showing) _stopListening();
    _controller?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Directionality(
      textDirection: TextDirection.ltr,
      child: Stack(
        fit: StackFit.expand,
        children: [
          widget.child,
          if (_showing) _overlay(),
        ],
      ),
    );
  }

  Widget _overlay() {
    final controller = _controller;
    final Widget frame;
    if (_still || controller == null) {
      frame = _frame(_still ? SoulflixIntroFrame.still : SoulflixIntroFrame.at(0));
    } else {
      frame = AnimatedBuilder(
        animation: controller,
        builder: (context, _) => _frame(
          SoulflixIntroFrame.at(controller.value * SoulflixIntroFrame.totalMs),
        ),
      );
    }
    return GestureDetector(
      key: SoulflixIntro.overlayKey,
      behavior: HitTestBehavior.opaque,
      onTap: _finish,
      child: Semantics(label: 'SOULFLIX', child: frame),
    );
  }

  Widget _frame(SoulflixIntroFrame f) {
    return Opacity(
      opacity: f.overlay,
      child: ColoredBox(
        color: SoulflixIntro.background,
        child: LayoutBuilder(
          builder: (context, box) {
            final width = math.min(box.maxWidth * 0.62, 520.0);
            return Center(
              child: Transform.scale(
                scale: f.scale,
                child: Stack(
                  alignment: Alignment.center,
                  clipBehavior: Clip.none,
                  children: [
                    SizedBox.square(
                      dimension: width * 1.1,
                      child: DecoratedBox(
                        decoration: BoxDecoration(
                          gradient: RadialGradient(
                            colors: [
                              SoulflixIntro.accent.withValues(
                                alpha: 0.45 * f.glow,
                              ),
                              SoulflixIntro.accent.withValues(alpha: 0),
                            ],
                          ),
                        ),
                      ),
                    ),
                    Opacity(
                      opacity: f.logo,
                      child: Image.asset(
                        SoulflixIntro.logoAsset,
                        width: width,
                        fit: BoxFit.contain,
                        errorBuilder: (context, error, stack) => Text(
                          'SOULFLIX',
                          style: TextStyle(
                            color: SoulflixIntro.accent,
                            fontSize: width / 7,
                            fontWeight: FontWeight.w900,
                            letterSpacing: 2,
                          ),
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            );
          },
        ),
      ),
    );
  }
}
"""


# --- edits ----------------------------------------------------------------------

def main_edits(root: Path) -> None:
    edit(root, MAIN, "import 'app.dart';\n",
         "import 'app.dart';\n"
         "import 'soulflix/soulflix_intro.dart';\n")
    edit(root, MAIN, "  runApp(const MoonfinApp());\n",
         "  // SOULFLIX: the launch intro plays over the app while it starts.\n"
         "  runApp(const SoulflixIntro(child: MoonfinApp()));\n")


def all_edits(root: Path) -> None:
    (root / INTRO_DART).parent.mkdir(parents=True, exist_ok=True)
    (root / INTRO_DART).write_text(INTRO_SOURCE, encoding="utf-8")
    main_edits(root)


# --- driver -------------------------------------------------------------------

def _git(cwd: Path, *args: str) -> str:
    r = subprocess.run(["git", "-c", "user.name=soulflix", "-c", "user.email=soulflix@invalid",
                        "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
                       cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise PatchError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def build_patch() -> str:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "up"
        for rel in FILES:
            src = REPO / "upstream" / rel
            if not src.is_file():
                raise PatchError(f"upstream file missing: {rel}")
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, work / rel)
        _git(work, "init", "-q")
        _git(work, "add", "-A", "-f")
        _git(work, "commit", "-q", "--no-verify", "-m", "upstream")
        # 05 applies on top of 01-04, so author it against their result.
        includes = [f"--include={rel}" for rel in (*FILES, INTRO_DART)]
        for patch in EARLIER_PATCHES:
            _git(work, "apply", "--whitespace=nowarn", *includes, str(patch))
            _git(work, "add", "-A", "-f")
            _git(work, "commit", "-q", "--no-verify", "--allow-empty", "-m", patch.name)
        if (work / INTRO_DART).exists():
            raise PatchError(f"{INTRO_DART} already exists after 01-04")
        all_edits(work)
        _git(work, "add", "-A", "-f")
        return _git(work, "diff", "--cached", "--full-index")


def main() -> int:
    try:
        diff = build_patch()
    except PatchError as e:
        print(f"make_intro_patch: {e}", file=sys.stderr)
        return 1
    OUT.write_text(diff, encoding="utf-8")
    print(f"make_intro_patch: wrote {OUT.relative_to(REPO)} "
          f"({diff.count('diff --git')} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
