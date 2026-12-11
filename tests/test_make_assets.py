from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from make_assets import BG_HEX, make_assets, pixels  # noqa: E402

SRC = REPO / "branding" / "logo-source.png"
UPSTREAM = REPO / "upstream"


@pytest.fixture(scope="module")
def outputs(tmp_path_factory) -> dict[str, Path]:
    out = tmp_path_factory.mktemp("generated")
    return make_assets(SRC, out)


def _size(p: Path) -> tuple[int, int]:
    with Image.open(p) as im:
        return im.size


EXPECTED_SIZES = {
    "ios_icon_1024": (1024, 1024),
    "tvos_icon_small_front_1x": (400, 240),
    "tvos_icon_small_back_1x": (400, 240),
    "tvos_icon_small_front_2x": (800, 480),
    "tvos_icon_small_back_2x": (800, 480),
    "tvos_icon_large_front_1x": (1280, 768),
    "tvos_icon_large_back_1x": (1280, 768),
    "tvos_icon_large_front_2x": (2560, 1536),
    "tvos_icon_large_back_2x": (2560, 1536),
    "tvos_top_shelf_wide_1x": (2320, 720),
    "tvos_top_shelf_wide_2x": (4640, 1440),
    "tvos_top_shelf_1x": (1920, 720),
    "tvos_top_shelf_2x": (3840, 1440),
    "android_tv_banner": (320, 180),
    "android_launcher_mdpi": (48, 48),
    "android_launcher_hdpi": (72, 72),
    "android_launcher_xhdpi": (96, 96),
    "android_launcher_xxhdpi": (144, 144),
    "android_launcher_xxxhdpi": (192, 192),
    "android_foreground_mdpi": (108, 108),
    "android_foreground_hdpi": (162, 162),
    "android_foreground_xhdpi": (216, 216),
    "android_foreground_xxhdpi": (324, 324),
    "android_foreground_xxxhdpi": (432, 432),
    "launch_splash": (1920, 1080),
}


def test_outputs_exact_sizes(outputs):
    for key, size in EXPECTED_SIZES.items():
        assert key in outputs, key
        assert outputs[key].is_file(), key
        assert _size(outputs[key]) == size, key


def test_ios_appiconset_matches_upstream_contents(outputs):
    """Every icon file the upstream AppIcon.appiconset lists exists at the right pixel size."""
    contents = UPSTREAM / "ios/Runner/Assets.xcassets/AppIcon.appiconset/Contents.json"
    images = json.loads(contents.read_text())["images"]
    out_dir = outputs["ios_icon_1024"].parent
    for img in images:
        pt = float(img["size"].split("x")[0])
        px = round(pt * int(img["scale"].rstrip("x")))
        f = out_dir / img["filename"]
        assert f.is_file(), img["filename"]
        assert _size(f) == (px, px), img["filename"]


def test_icon_has_no_transparency(outputs):
    """Apple rejects an alpha channel on the iOS icon; tvOS back layers must be opaque too."""
    ios_dir = outputs["ios_icon_1024"].parent
    opaque = list(ios_dir.glob("*.png")) + [
        outputs[k] for k in outputs if "_back_" in k or "top_shelf" in k or "launcher_" in k
    ] + [outputs["android_tv_banner"]]
    for p in opaque:
        with Image.open(p) as im:
            assert im.mode == "RGB", f"{p.name} has mode {im.mode}"


def test_icon_background_and_red_s(outputs):
    with Image.open(outputs["ios_icon_1024"]) as im:
        bg = "#%02X%02X%02X" % im.getpixel((4, 4))
        assert bg == BG_HEX
        # Something red sits in the middle (the S).
        reds = [p for p in pixels(im.resize((64, 64))) if p[0] > 150 and p[1] < 60 and p[2] < 60]
        assert len(reds) > 64 * 64 * 0.05


def test_wordmark_background_transparent(outputs):
    with Image.open(outputs["logo_wordmark"]) as im:
        assert im.mode == "RGBA"
        w, h = im.size
        for xy in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]:
            assert im.getpixel(xy)[3] == 0, xy
        alphas = [p[3] for p in pixels(im)]
        assert max(alphas) == 255
        # No white or near-white pixel is visible.
        visible_white = [p for p in pixels(im) if p[3] > 16 and min(p[:3]) > 200]
        assert visible_white == []


def test_wordmark_strips_white_background(tmp_path):
    """A logo on solid white comes out with that white made transparent."""
    from make_assets import make_wordmark

    src = Image.new("RGB", (200, 80), (255, 255, 255))
    for x in range(40, 160):
        for y in range(20, 60):
            src.putpixel((x, y), (229, 9, 20))
    src_path = tmp_path / "white.png"
    src.save(src_path)
    wm = make_wordmark(Image.open(src_path))
    assert wm.mode == "RGBA"
    assert wm.getpixel((0, 0))[3] == 0
    cx, cy = wm.size[0] // 2, wm.size[1] // 2
    assert wm.getpixel((cx, cy)) == (229, 9, 20, 255)
    # Trimmed to the mark plus a small margin.
    assert wm.size[0] < 200 and wm.size[0] >= 120


def test_generated_assets_replace_existing_upstream_files():
    """Every committed generated file lands on a file upstream already has (no orphans)."""
    import yaml

    gen = REPO / "branding" / "assets" / "generated"
    entries = yaml.safe_load((REPO / "branding" / "assets-map.yaml").read_text())
    covered = set()
    for e in entries:
        src = gen / e["from"]
        files = [f for f in src.rglob("*") if f.is_file()] if src.is_dir() else [src]
        for f in files:
            rel = f.relative_to(src) if src.is_dir() else Path()
            dest = UPSTREAM / e["to"] / rel
            assert dest.is_file(), f"{f.relative_to(gen)} -> {dest.relative_to(UPSTREAM)}"
            covered.add(f)
    all_files = {f for f in gen.rglob("*") if f.is_file()}
    assert all_files == covered, sorted(str(f.relative_to(gen)) for f in all_files - covered)


def test_vector_s_files_are_real_paths(outputs):
    for key in ("icon_svg", "flutter_logo_svg", "android_notification_icon"):
        text = outputs[key].read_text()
        assert "<image" not in text and "base64" not in text, key
        assert "Moonfin" not in text and "moonfin" not in text.split("-->")[-1], key
        d = text.split('d="')[-1] if key != "android_notification_icon" else text.split('pathData="')[-1]
        assert d.startswith("M") and d.count("Z") >= 1 and len(d) > 200, key
    assert "@android:color/white" in outputs["android_notification_icon"].read_text()
    assert 'viewBox="0 0 1024 1024"' in outputs["flutter_logo_svg"].read_text()


def test_vector_s_matches_raster_s(outputs):
    """The traced S lines up with the raster icon's S (IoU > 0.97)."""
    cairosvg = pytest.importorskip("cairosvg")
    import io

    import numpy as np

    ras = Image.open(outputs["ios_icon_1024"]).convert("RGB").resize((512, 512))
    vec = Image.open(io.BytesIO(cairosvg.svg2png(
        url=str(outputs["icon_svg"]), output_width=512, output_height=512))).convert("RGB")
    a, b = np.array(ras)[..., 0] > 120, np.array(vec)[..., 0] > 120
    assert (a & b).sum() / (a | b).sum() > 0.97
