#!/usr/bin/env python3
"""Render a preview of the SOULFLIX launch intro (05-intro.patch) for review.

    python3 scripts/make_intro_preview.py

Writes branding/assets/preview/intro/frame-01.png .. frame-12.png (540x960
phone frames, evenly spaced from 0 to 1.8 s) and
branding/assets/preview/intro-preview.gif (25 fps, then a short hold on the
app). The preview is only for approving the look; the app animates the same
numbers in Dart (SoulflixIntroFrame in scripts/make_intro_patch.py) and does
not use these files. Needs Pillow and numpy.

What shows under the intro here is a stand-in for the app's own start
screen (the wordmark, small, on the same background).
"""
from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LOGO = REPO / "branding/assets/logo-wordmark.png"
OUT_DIR = REPO / "branding/assets/preview/intro"
GIF = REPO / "branding/assets/preview/intro-preview.gif"

SIZE = (540, 960)
FRAME_COUNT = 12
GIF_FPS = 25
BACKGROUND = (0x0A, 0x0A, 0x0C)
ACCENT = (0xDE, 0x05, 0x06)

# Same names and values as SoulflixIntroFrame's *Ms constants.
TIMING = {
    "riseMs": 600.0,
    "glowStartMs": 550.0,
    "glowMs": 600.0,
    "logoFadeStartMs": 1400.0,
    "logoFadeMs": 200.0,
    "fadeStartMs": 1550.0,
    "fadeMs": 250.0,
    "totalMs": 1800.0,
}


@dataclass(frozen=True)
class Frame:
    logo: float
    scale: float
    glow: float
    overlay: float


def _unit(x: float) -> float:
    return 0.0 if x < 0 else (1.0 if x > 1 else x)


def frame_at(ms: float) -> Frame:
    """SoulflixIntroFrame.at, line for line."""
    t = TIMING
    def smooth(x: float) -> float:
        return x * x * (3 - 2 * x)

    rise = 1 - (1 - _unit(ms / t["riseMs"])) ** 3
    pulse = _unit((ms - t["glowStartMs"]) / t["glowMs"])
    glow = 0.0 if pulse <= 0 or pulse >= 1 else math.sin(math.pi * pulse)
    logo_out = smooth(_unit((ms - t["logoFadeStartMs"]) / t["logoFadeMs"]))
    out = smooth(_unit((ms - t["fadeStartMs"]) / t["fadeMs"]))
    return Frame(logo=rise * (1 - logo_out), scale=0.85 + 0.15 * rise, glow=glow,
                 overlay=1 - out)


def _logo(width: float):
    from PIL import Image
    im = Image.open(LOGO).convert("RGBA")
    w = max(1, round(width))
    return im.resize((w, max(1, round(im.height * w / im.width))), Image.LANCZOS)


def _under():
    """Stand-in for the app's start screen."""
    from PIL import Image
    canvas = Image.new("RGBA", SIZE, BACKGROUND + (255,))
    logo = _logo(56 * 1639 / 510)  # startup_screen: 56 high on phones
    canvas.alpha_composite(logo, ((SIZE[0] - logo.width) // 2, (SIZE[1] - logo.height) // 2 - 28))
    return canvas


def render(ms: float, under=None):
    import numpy as np
    from PIL import Image
    f = frame_at(ms)
    width = min(SIZE[0] * 0.62, 520.0)
    over = Image.new("RGBA", SIZE, BACKGROUND + (255,))
    cx, cy = SIZE[0] / 2, SIZE[1] / 2
    if f.glow > 0:
        # RadialGradient(accent @ 0.45*glow -> accent @ 0), radius = half the
        # 1.1*width square, scaled with the wordmark.
        radius = width * 1.1 / 2 * f.scale
        yy, xx = np.mgrid[0:SIZE[1], 0:SIZE[0]]
        r = np.sqrt((xx + 0.5 - cx) ** 2 + (yy + 0.5 - cy) ** 2) / radius
        a = np.clip(1 - r, 0, 1) * 0.45 * f.glow
        base = np.array(over, dtype=np.float32)
        for c in range(3):
            base[..., c] = base[..., c] * (1 - a) + ACCENT[c] * a
        over = Image.fromarray(base.astype(np.uint8), "RGBA")
    if f.logo > 0:
        logo = _logo(width * f.scale)
        alpha = logo.getchannel("A").point(lambda v: round(v * f.logo))
        logo.putalpha(alpha)
        over.alpha_composite(logo, (round(cx - logo.width / 2), round(cy - logo.height / 2)))
    canvas = (under or _under()).copy()
    over.putalpha(round(255 * f.overlay))
    canvas.alpha_composite(over)
    return canvas.convert("RGB")


def main() -> int:
    try:
        from PIL import Image  # noqa: F401
        import numpy  # noqa: F401
    except ImportError as e:
        print(f"make_intro_preview: needs Pillow and numpy ({e})", file=sys.stderr)
        return 1
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    under = _under()
    total = TIMING["totalMs"]
    for i in range(FRAME_COUNT):
        ms = total * i / (FRAME_COUNT - 1)
        render(ms, under).save(OUT_DIR / f"frame-{i + 1:02d}.png", optimize=True)
    step = 1000 / GIF_FPS
    frames = [render(i * step, under) for i in range(int(total / step) + 1)]
    frames += [frames[-1]] * GIF_FPS  # a second on the app
    pal = [f.quantize(colors=128, method=Image.Quantize.MEDIANCUT) for f in frames]
    pal[0].save(GIF, save_all=True, append_images=pal[1:], duration=round(step),
                loop=0, optimize=True, disposal=1)
    print(f"make_intro_preview: wrote {FRAME_COUNT} frames to {OUT_DIR.relative_to(REPO)} "
          f"and {GIF.relative_to(REPO)} ({GIF.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
