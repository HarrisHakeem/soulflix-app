#!/usr/bin/env python3
"""Generate SOULFLIX icons, banners and splash images from the logo.

The only input is the red "SOULFLIX" wordmark (branding/logo-source.png). The
app icon is the wordmark's own first letter, the "S", cropped out and centred
on the SOULFLIX near-black background, so it matches the logo's letterform
exactly. The S is also traced into a real vector path (potracer, pure
Python) for the in-app SVG logo and the Android notification icon. No Cairo
needed (pip install --user -r requirements-dev.txt).

    python3 scripts/make_assets.py          # writes branding/assets/...

make_assets(src, out) writes every generated file under `out` using the same
folder and file names as the upstream asset catalogs, and returns a dict of
logical name -> path. branding/assets-map.yaml says where each one is copied
in the branded tree.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image

BG_HEX = "#0A0A0C"
BG = (0x0A, 0x0A, 0x0C)

# Pixels at least this far from white (max channel distance) are fully opaque.
_FULL_ALPHA_DISTANCE = 180
# Faint haze below this alpha is dropped; near-opaque pixels are snapped to 255.
_ALPHA_FLOOR = 10
_ALPHA_CEIL = 245

# iOS AppIcon.appiconset (matches upstream ios/Runner/Assets.xcassets/AppIcon.appiconset/Contents.json).
_IOS_ICONS = {
    "Icon-App-20x20@1x.png": 20, "Icon-App-20x20@2x.png": 40, "Icon-App-20x20@3x.png": 60,
    "Icon-App-29x29@1x.png": 29, "Icon-App-29x29@2x.png": 58, "Icon-App-29x29@3x.png": 87,
    "Icon-App-40x40@1x.png": 40, "Icon-App-40x40@2x.png": 80, "Icon-App-40x40@3x.png": 120,
    "Icon-App-60x60@2x.png": 120, "Icon-App-60x60@3x.png": 180,
    "Icon-App-76x76@1x.png": 76, "Icon-App-76x76@2x.png": 152,
    "Icon-App-83.5x83.5@2x.png": 167,
    "Icon-App-1024x1024@1x.png": 1024,
}
_ANDROID_DENSITIES = {"mdpi": 1.0, "hdpi": 1.5, "xhdpi": 2.0, "xxhdpi": 3.0, "xxxhdpi": 4.0}
_TVOS_BRAND = "tvos/AppIcon.brandassets"


def _clamp(v: float) -> int:
    return max(0, min(255, int(round(v))))


def make_wordmark(src: Image.Image, margin_frac: float = 0.03) -> Image.Image:
    """Return the logo with white made transparent and trimmed to a small margin.

    Alpha comes from each pixel's distance to white, so anti-aliased edges
    blend cleanly; the colour is then un-blended from white. Any alpha the
    source already has is kept (multiplied in).
    """
    im = src.convert("RGBA")
    px = im.load()
    w, h = im.size
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    opx = out.load()
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            d = max(255 - r, 255 - g, 255 - b)
            wa = min(1.0, d / _FULL_ALPHA_DISTANCE)
            alpha = wa * (a / 255.0)
            a8 = _clamp(alpha * 255)
            if a8 < _ALPHA_FLOOR or wa == 0:
                continue
            if wa < 1.0:  # un-blend from white
                r, g, b = (_clamp((c - (1 - wa) * 255) / wa) for c in (r, g, b))
            opx[x, y] = (r, g, b, 255 if a8 >= _ALPHA_CEIL else a8)
    bbox = out.getbbox()
    if bbox is None:
        raise ValueError("logo source has no visible pixels")
    l, t, r_, b_ = bbox
    m = max(2, int(round(max(r_ - l, b_ - t) * margin_frac)))
    l, t, r_, b_ = max(0, l - m), max(0, t - m), min(w, r_ + m), min(h, b_ + m)
    cropped = out.crop((l, t, r_, b_))
    # Pad if the margin ran off the source edge, so the border is transparent.
    canvas = Image.new("RGBA", (cropped.width + 2, cropped.height + 2), (0, 0, 0, 0))
    canvas.paste(cropped, (1, 1))
    return canvas


def pixels(img: Image.Image) -> list[tuple[int, ...]]:
    """All pixels as tuples (getdata() is deprecated in newer Pillow)."""
    if hasattr(img, "get_flattened_data"):
        return list(img.get_flattened_data())
    return list(img.getdata())


def sample_red(wordmark: Image.Image) -> str:
    """Median colour of the wordmark's fully opaque pixels, as #RRGGBB."""
    reds = [p[:3] for p in pixels(wordmark) if p[3] == 255]
    if not reds:
        raise ValueError("wordmark has no opaque pixels")
    med = [sorted(c[i] for c in reds)[len(reds) // 2] for i in range(3)]
    return "#%02X%02X%02X" % tuple(med)


def crop_first_letter(wordmark: Image.Image) -> Image.Image:
    """Crop the leftmost letter (the "S") using the column gap after it."""
    alpha = wordmark.getchannel("A")
    w, h = alpha.size
    ap = alpha.load()
    solid = [any(ap[x, y] > 128 for y in range(h)) for x in range(w)]
    start = solid.index(True)
    end = start
    while end < w and solid[end]:
        end += 1
    # Widen to the faint edge pixels, stopping halfway into the gap.
    gap_end = end
    while gap_end < w and not solid[gap_end]:
        gap_end += 1
    right = (end + gap_end) // 2
    left = max(0, start - (gap_end - end) // 2)
    letter = wordmark.crop((left, 0, right, h))
    bbox = letter.getbbox()
    return letter.crop(bbox)


def _fit(img: Image.Image, max_w: float, max_h: float) -> Image.Image:
    s = min(max_w / img.width, max_h / img.height)
    size = (max(1, round(img.width * s)), max(1, round(img.height * s)))
    return img.resize(size, Image.LANCZOS)


def _compose(size: tuple[int, int], mark: Image.Image, frac_w: float, frac_h: float,
             bg: tuple[int, int, int] | None) -> Image.Image:
    W, H = size
    m = _fit(mark, W * frac_w, H * frac_h)
    canvas = Image.new("RGBA", size, (*bg, 255) if bg else (0, 0, 0, 0))
    canvas.alpha_composite(m, ((W - m.width) // 2, (H - m.height) // 2))
    return canvas.convert("RGB") if bg else canvas


def _save(img: Image.Image, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, optimize=True)
    return path


_TRACE_UPSCALE = 4
_TRACE_PAD = 8


def trace_letter(letter: Image.Image) -> list[list[tuple]]:
    """Trace the letter's alpha into closed outlines, in the letter's pixel coordinates.

    Uses potracer (pure-Python potrace). Returns one list per outline of
    segments: ("M", p) / ("L", p) / ("C", c1, c2, p), with points as (x, y).
    """
    import numpy as np
    import potrace  # pip install potracer

    k, pad = _TRACE_UPSCALE, _TRACE_PAD
    a = letter.getchannel("A").resize((letter.width * k, letter.height * k), Image.BICUBIC)
    solid = np.pad(np.array(a) > 127, pad)
    # potracer traces the False ("dark") pixels, so pass the inverse.
    traced = potrace.Bitmap(~solid).trace(turdsize=10, alphamax=1.0, opticurve=True,
                                          opttolerance=0.2)

    def pt(p) -> tuple[float, float]:
        return ((p.x - pad) / k, (p.y - pad) / k)

    outlines = []
    for curve in traced.curves:
        segs: list[tuple] = [("M", pt(curve.start_point))]
        for seg in curve.segments:
            if seg.is_corner:
                segs += [("L", pt(seg.c)), ("L", pt(seg.end_point))]
            else:
                segs.append(("C", pt(seg.c1), pt(seg.c2), pt(seg.end_point)))
        outlines.append(segs)
    if not outlines:
        raise ValueError("nothing to trace")
    return outlines


def path_d(outlines: list[list[tuple]], scale: float, dx: float, dy: float,
           digits: int = 2) -> str:
    """SVG / Android pathData string for the outlines, scaled then shifted."""
    def f(p) -> str:
        x, y = p[0] * scale + dx, p[1] * scale + dy
        return f"{round(x, digits):g},{round(y, digits):g}"

    parts = []
    for segs in outlines:
        for op, *pts in segs:
            parts.append(op + " ".join(f(p) for p in pts))
        parts.append("Z")
    return "".join(parts)


def _placement(letter: Image.Image, box_w: float, box_h: float, frac_h: float) -> tuple[float, float, float]:
    """Scale and offset that centre the letter in a box at frac_h of its height."""
    scale = box_h * frac_h / letter.height
    return scale, (box_w - letter.width * scale) / 2, (box_h - letter.height * scale) / 2


def _red_gradient(letter: Image.Image) -> tuple[str, str]:
    """Top and bottom red of the letter (the logo has a slight vertical gradient)."""
    px = pixels(letter)
    w = letter.width
    solid = [(i // w, p[:3]) for i, p in enumerate(px) if p[3] == 255]
    ys = [y for y, _ in solid]
    lo, hi = min(ys), max(ys)
    band = (hi - lo) // 12

    def med(cols):
        return "#%02X%02X%02X" % tuple(sorted(c[i] for c in cols)[len(cols) // 2] for i in range(3))

    return (med([c for y, c in solid if y <= lo + band]),
            med([c for y, c in solid if y >= hi - band]))


def s_svg(letter: Image.Image, outlines, size: int = 1024, frac_h: float = 0.8,
          background: str | None = None) -> str:
    """The S as a real vector SVG (gradient fill), optionally on a solid square."""
    scale, dx, dy = _placement(letter, size, size, frac_h)
    top, bottom = _red_gradient(letter)
    y0, y1 = dy, dy + letter.height * scale
    bg = f'  <rect width="{size}" height="{size}" fill="{background}"/>\n' if background else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" version="1.1" viewBox="0 0 {size} {size}">\n'
        '  <!-- SOULFLIX "S", traced from branding/logo-source.png by scripts/make_assets.py -->\n'
        '  <defs>\n'
        f'    <linearGradient id="soulflixRed" gradientUnits="userSpaceOnUse" x1="0" y1="{y0:.1f}" x2="0" y2="{y1:.1f}">\n'
        f'      <stop offset="0" style="stop-color:{top}"/>\n'
        f'      <stop offset="1" style="stop-color:{bottom}"/>\n'
        '    </linearGradient>\n'
        '  </defs>\n'
        f'{bg}'
        f'  <path style="fill:url(#soulflixRed);" fill-rule="nonzero" d="{path_d(outlines, scale, dx, dy)}"/>\n'
        '</svg>\n'
    )


def s_android_vector(letter: Image.Image, outlines, dp: int = 24, frac_h: float = 0.84) -> str:
    """White S as an Android vector drawable (notification small icon)."""
    scale, dx, dy = _placement(letter, dp, dp, frac_h)
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<!-- SOULFLIX "S", traced from branding/logo-source.png by scripts/make_assets.py -->\n'
        '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
        f'    android:width="{dp}dp"\n'
        f'    android:height="{dp}dp"\n'
        f'    android:viewportWidth="{dp}"\n'
        f'    android:viewportHeight="{dp}">\n'
        '  <path\n'
        '      android:fillColor="@android:color/white"\n'
        f'      android:pathData="{path_d(outlines, scale, dx, dy, digits=3)}"/>\n'
        '</vector>\n'
    )


def make_assets(src: Path, out: Path) -> dict[str, Path]:
    src, out = Path(src), Path(out)
    wordmark = make_wordmark(Image.open(src))
    s = crop_first_letter(wordmark)
    res: dict[str, Path] = {}

    res["logo_wordmark"] = _save(wordmark, out / "logo-wordmark.png")
    outlines = trace_letter(s)
    svg = out / "icon-S.svg"
    svg.write_text(s_svg(s, outlines, frac_h=0.70, background=BG_HEX))
    res["icon_svg"] = svg
    # In-app vector logo (playback loading spinner, admin shell) and notification icon.
    (out / "flutter/icons").mkdir(parents=True, exist_ok=True)
    res["flutter_logo_svg"] = out / "flutter/icons/moonfin_logo.svg"
    res["flutter_logo_svg"].write_text(s_svg(s, outlines, frac_h=0.80))
    (out / "android/res/drawable").mkdir(parents=True, exist_ok=True)
    res["android_notification_icon"] = out / "android/res/drawable/ic_notification.xml"
    res["android_notification_icon"].write_text(s_android_vector(s, outlines))

    # iOS app icon: opaque, S at ~70% of the height.
    base = _compose((1024, 1024), s, 0.80, 0.70, BG)
    for name, px in _IOS_ICONS.items():
        p = _save(base.resize((px, px), Image.LANCZOS) if px != 1024 else base,
                  out / "ios/AppIcon.appiconset" / name)
        res[f"ios_icon_{name}"] = p
    res["ios_icon_1024"] = out / "ios/AppIcon.appiconset/Icon-App-1024x1024@1x.png"

    # iOS native launch image (centred on the storyboard's dark background).
    for suffix, scale in (("", 1), ("@2x", 2), ("@3x", 3)):
        wm = _fit(wordmark, 240 * scale, 240 * scale)
        res[f"ios_launch{suffix or '@1x'}"] = _save(
            wm, out / f"ios/LaunchImage.imageset/LaunchImage{suffix}.png")

    # tvOS layered icon: back = solid dark, front = S on transparent.
    for stack, label, (w, h) in (("App Icon.imagestack", "small", (400, 240)),
                                 ("App Icon - App Store.imagestack", "large", (1280, 768))):
        fname = "App-Icon-Small" if label == "small" else "App-Icon-Large"
        for scale in (1, 2):
            size = (w * scale, h * scale)
            for layer in ("Front", "Back"):
                img = (_compose(size, s, 0.6, 0.62, None) if layer == "Front"
                       else Image.new("RGB", size, BG))
                p = _save(img, out / _TVOS_BRAND / stack / f"{layer}.imagestacklayer"
                          / "Content.imageset" / f"{fname}-{scale}x.png")
                res[f"tvos_icon_{label}_{layer.lower()}_{scale}x"] = p
    # Top Shelf: wordmark on dark.
    for setname, prefix, key, (w, h) in (
        ("Top Shelf Image Wide.imageset", "Top-Shelf-Wide", "tvos_top_shelf_wide", (2320, 720)),
        ("Top Shelf Image.imageset", "Top-Shelf", "tvos_top_shelf", (1920, 720)),
    ):
        for scale in (1, 2):
            img = _compose((w * scale, h * scale), wordmark, 0.45, 0.45, BG)
            res[f"{key}_{scale}x"] = _save(img, out / _TVOS_BRAND / setname / f"{prefix}-{scale}x.png")

    # Android launcher (legacy square + adaptive foreground) and TV banner.
    for d, k in _ANDROID_DENSITIES.items():
        n = round(48 * k)
        res[f"android_launcher_{d}"] = _save(
            base.resize((n, n), Image.LANCZOS), out / f"android/res/mipmap-{d}/ic_launcher.png")
        f = round(108 * k)
        # Upstream insets the foreground by 10dp; keep the S inside the 66dp safe circle.
        res[f"android_foreground_{d}"] = _save(
            _compose((f, f), s, 0.40, 0.56, None),
            out / f"android/res/mipmap-{d}/ic_launcher_foreground.png")
    res["android_tv_banner"] = _save(
        _compose((320, 180), wordmark, 0.80, 0.60, BG),
        out / "android/res/drawable-nodpi/moonfin_tv_banner.png")

    # In-app logo and the full-screen splash image.
    res["flutter_logo_and_text"] = _save(wordmark, out / "flutter/images/logo_and_text.png")
    res["launch_splash"] = _save(
        _compose((1920, 1080), wordmark, 0.40, 0.40, BG), out / "flutter/images/splash.png")
    return res


def main(argv: list[str] | None = None) -> int:
    repo = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--src", type=Path, default=repo / "branding/logo-source.png")
    ap.add_argument("--assets", type=Path, default=repo / "branding/assets")
    a = ap.parse_args(argv)
    gen = a.assets / "generated"
    res = make_assets(a.src, gen)
    # Copies that live at the top of branding/assets for people to look at.
    (a.assets / "logo-wordmark.png").write_bytes(res["logo_wordmark"].read_bytes())
    (a.assets / "icon-S.svg").write_text(res["icon_svg"].read_text())
    res["logo_wordmark"].unlink()
    res["icon_svg"].unlink()
    preview = a.assets / "preview"
    preview.mkdir(parents=True, exist_ok=True)
    _preview(res, preview / "icon-preview.png")
    red = sample_red(Image.open(a.assets / "logo-wordmark.png"))
    print(json.dumps({"generated": len(res) - 2, "red": red, "preview": str(preview / "icon-preview.png")}))
    return 0


def _preview(res: dict[str, Path], dest: Path) -> None:
    """One sheet: iOS icon (plain and iOS-rounded), Android adaptive circle, TV banner, top shelf."""
    from PIL import ImageDraw
    sheet = Image.new("RGB", (1800, 1000), (40, 40, 44))
    icon = Image.open(res["ios_icon_1024"]).convert("RGBA").resize((400, 400), Image.LANCZOS)
    sheet.paste(icon, (40, 40))
    mask = Image.new("L", (400, 400), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 399, 399), radius=90, fill=255)
    sheet.paste(icon, (480, 40), mask)
    fg = Image.open(res["android_foreground_xxxhdpi"]).convert("RGBA")
    adaptive = Image.new("RGBA", (432, 432), (*BG, 255))
    inset = fg.resize((352, 352), Image.LANCZOS)  # 10dp inset of 108dp
    adaptive.alpha_composite(inset, (40, 40))
    adaptive = adaptive.resize((400, 400), Image.LANCZOS)
    cmask = Image.new("L", (400, 400), 0)
    ImageDraw.Draw(cmask).ellipse((0, 0, 399, 399), fill=255)
    sheet.paste(adaptive, (920, 40), cmask)
    small = Image.open(res["ios_icon_Icon-App-60x60@3x.png"]).convert("RGB")
    sheet.paste(small, (1360, 40))
    banner = Image.open(res["android_tv_banner"]).convert("RGB")
    sheet.paste(banner, (1360, 260))
    shelf = Image.open(res["tvos_top_shelf_wide_1x"]).convert("RGB").resize((1160, 360), Image.LANCZOS)
    sheet.paste(shelf, (40, 500))
    tv = Image.open(res["tvos_icon_small_back_2x"]).convert("RGBA")
    tv.alpha_composite(Image.open(res["tvos_icon_small_front_2x"]).convert("RGBA"))
    sheet.paste(tv.convert("RGB").resize((500, 300), Image.LANCZOS), (1250, 530))
    sheet.save(dest, optimize=True)


if __name__ == "__main__":
    raise SystemExit(main())
