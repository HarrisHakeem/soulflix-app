from __future__ import annotations

import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from apply_branding import BrandingError, apply_branding, main  # noqa: E402

FIXTURE = REPO / "tests" / "fixtures" / "mini_upstream"
MINI_MAP = REPO / "tests" / "fixtures" / "mini_map.yaml"
# Random per run, so the literal never exists in a tracked file.
SECRET_URL = f"https://{uuid.uuid4().hex}.invalid:8920"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd, check=True, capture_output=True, text=True,
    ).stdout


def make_patch(work: Path, relpath: str, new_text: str) -> str:
    """Return a git diff that rewrites `relpath` in the git repo `work`, then commit it."""
    (work / relpath).write_text(new_text)
    diff = _git(work, "diff", "--full-index", "--", relpath)
    _git(work, "commit", "-qam", f"edit {relpath}")
    return diff


@pytest.fixture()
def work(tmp_path: Path) -> Path:
    """A git copy of the fixture to author patches against."""
    w = tmp_path / "author"
    shutil.copytree(FIXTURE, w)
    _git(w, "init", "-q")
    _git(w, "add", "-A")
    _git(w, "commit", "-qm", "base")
    return w


@pytest.fixture()
def layout(tmp_path: Path) -> dict[str, Path]:
    branding = tmp_path / "branding"
    (branding / "patches").mkdir(parents=True)
    env = branding / "private.env"
    env.write_text(f"SOULFLIX_SERVER_URL={SECRET_URL}\n")
    return {
        "root": tmp_path,
        "branding": branding,
        "env": env,
        "out": tmp_path / "build" / "out",
    }


def run(layout: dict[str, Path], map_file: Path = MINI_MAP) -> None:
    apply_branding(FIXTURE, layout["out"], layout["branding"], layout["env"], map_file=map_file)


def test_copies_and_applies_patches_in_order(layout, work):
    home = "lib/ui/screens/home/home_screen.dart"
    p1 = make_patch(work, home, "class HomeScreen {\n  final String title = 'SOULFLIX';\n}\n")
    # 02 only applies on top of 01, so it proves sorted order.
    p2 = make_patch(work, home, "class HomeScreen {\n  final String title = 'SOULFLIX Home';\n}\n")
    # Written in reverse so directory order can't accidentally be right.
    (layout["branding"] / "patches" / "02-home-suffix.patch").write_text(p2)
    (layout["branding"] / "patches" / "01-home-title.patch").write_text(p1)
    tests_dir = layout["branding"] / "tests"
    tests_dir.mkdir()
    (tests_dir / "branding_test.dart").write_text("void main() {}\n")
    # A stale file in out must be removed by a fresh copy.
    layout["out"].mkdir(parents=True)
    (layout["out"] / "stale.txt").write_text("old")

    run(layout)

    out = layout["out"]
    assert (out / home).read_text() == "class HomeScreen {\n  final String title = 'SOULFLIX Home';\n}\n"
    assert (out / "lib/main.dart").read_text() == (FIXTURE / "lib/main.dart").read_text()
    assert (out / "test" / "branding_test.dart").exists()
    assert (out / "test" / "upstream_smoke_test.dart").exists()
    assert not (out / "stale.txt").exists()
    # Upstream itself is untouched.
    assert "'Moonfin'" in (FIXTURE / home).read_text()


def test_missing_mapped_path_raises(layout, tmp_path):
    bad_map = tmp_path / "bad_map.yaml"
    bad_map.write_text(MINI_MAP.read_text() + "tvos_info_plist: tvos/Runner/Info.plist\n")
    with pytest.raises(BrandingError) as exc:
        run(layout, map_file=bad_map)
    msg = str(exc.value)
    assert "tvos_info_plist" in msg
    assert "tvos/Runner/Info.plist" in msg


def test_patch_that_does_not_apply_raises(layout, work):
    # Authored against content upstream does not have.
    make_patch(work, "lib/main.dart", "// diverged\n")
    bad = make_patch(work, "lib/main.dart", "// diverged twice\n")
    (layout["branding"] / "patches" / "01-broken-entry.patch").write_text(bad)
    with pytest.raises(BrandingError) as exc:
        run(layout)
    msg = str(exc.value)
    assert "01-broken-entry.patch" in msg
    assert "lib/main.dart" in msg  # git's own message is included


def test_server_url_never_written_to_repo(layout):
    run(layout)
    out = layout["out"]
    assert SECRET_URL in (out / ".soulflix.env").read_text()
    hits = []
    for dirpath, _dirs, files in os.walk(layout["root"]):
        for name in files:
            p = Path(dirpath) / name
            if p == layout["env"] or out in p.parents:
                continue
            try:
                if SECRET_URL in p.read_text(errors="ignore"):
                    hits.append(p)
            except OSError:
                pass
    assert hits == []
    # Nothing in the real repo's tracked files or the map either.
    tracked = subprocess.run(["git", "grep", "-l", SECRET_URL], cwd=REPO, capture_output=True, text=True)
    assert tracked.stdout == ""


def test_missing_private_env_raises(layout):
    layout["env"].unlink()
    with pytest.raises(BrandingError) as exc:
        run(layout)
    assert "private.env" in str(exc.value)


def test_cli_exits_1_with_message(layout, capsys):
    layout["env"].unlink()
    code = main([
        "--upstream", str(FIXTURE), "--out", str(layout["out"]),
        "--branding", str(layout["branding"]), "--private-env", str(layout["env"]),
        "--map", str(MINI_MAP),
    ])
    assert code == 1
    assert "private.env" in capsys.readouterr().err


def test_cli_exits_0_on_success(layout):
    code = main([
        "--upstream", str(FIXTURE), "--out", str(layout["out"]),
        "--branding", str(layout["branding"]), "--private-env", str(layout["env"]),
        "--map", str(MINI_MAP),
    ])
    assert code == 0


# --- Asset copy (branding/assets-map.yaml) -----------------------------------

def _asset_layout(layout: dict[str, Path], entries: str) -> Path:
    gen = layout["branding"] / "assets" / "generated"
    (gen / "ios").mkdir(parents=True)
    (gen / "ios" / "icon.png").write_bytes(b"NEW-ICON")
    (gen / "set").mkdir()
    (gen / "set" / "a.png").write_bytes(b"A")
    (gen / "set" / "screens").mkdir()
    (gen / "set" / "screens" / "b.png").write_bytes(b"B")
    (layout["branding"] / "assets-map.yaml").write_text(entries)
    return gen


def test_assets_are_copied_over_upstream_files(layout):
    _asset_layout(layout, (
        "- from: ios/icon.png\n  to: ios/Runner/Info.plist\n"
        "- from: set\n  to: lib/ui\n"
    ))
    run(layout)
    out = layout["out"]
    assert (out / "ios/Runner/Info.plist").read_bytes() == b"NEW-ICON"
    assert (out / "lib/ui/a.png").read_bytes() == b"A"
    assert (out / "lib/ui/screens/b.png").read_bytes() == b"B"
    # Upstream's own files beside them are kept.
    assert (out / "lib/ui/screens/home/home_screen.dart").exists()


def test_missing_asset_source_raises(layout):
    _asset_layout(layout, "- from: ios/nope.png\n  to: ios/Runner/icon.png\n")
    with pytest.raises(BrandingError) as exc:
        run(layout)
    msg = str(exc.value)
    assert "ios/nope.png" in msg
    assert "ios/Runner/icon.png" in msg


def test_missing_asset_destination_dir_raises(layout):
    _asset_layout(layout, "- from: ios/icon.png\n  to: tvos/Runner/Assets.xcassets/icon.png\n")
    with pytest.raises(BrandingError) as exc:
        run(layout)
    msg = str(exc.value)
    assert "ios/icon.png" in msg
    assert "tvos/Runner/Assets.xcassets/icon.png" in msg


def test_directory_asset_with_missing_destination_subdir_raises(layout):
    # set/sub/b.png would need lib/ui/sub/, which upstream does not have.
    _asset_layout(layout, "- from: set\n  to: lib/ui\n")
    sub = layout["branding"] / "assets" / "generated" / "set" / "sub"
    sub.mkdir()
    (sub / "b.png").write_bytes(b"B")
    with pytest.raises(BrandingError) as exc:
        run(layout)
    assert "sub/b.png" in str(exc.value)


def test_malformed_assets_map_raises(layout):
    _asset_layout(layout, "ios/icon.png: ios/Runner/icon.png\n")
    with pytest.raises(BrandingError) as exc:
        run(layout)
    assert "assets-map.yaml" in str(exc.value)


def test_cli_exits_1_when_asset_target_missing(layout, capsys):
    _asset_layout(layout, "- from: ios/icon.png\n  to: android/app/icon.png\n")
    code = main([
        "--upstream", str(FIXTURE), "--out", str(layout["out"]),
        "--branding", str(layout["branding"]), "--private-env", str(layout["env"]),
        "--map", str(MINI_MAP),
    ])
    assert code == 1
    assert "android/app/icon.png" in capsys.readouterr().err


def test_generated_assets_without_assets_map_raises(layout):
    gen = layout["branding"] / "assets" / "generated"
    gen.mkdir(parents=True)
    (gen / "icon.png").write_bytes(b"X")
    with pytest.raises(BrandingError) as exc:
        run(layout)
    assert "assets-map.yaml" in str(exc.value)


def test_directory_asset_with_no_files_raises(layout):
    gen = _asset_layout(layout, "- from: empty\n  to: lib/ui\n")
    (gen / "empty" / "nested").mkdir(parents=True)
    with pytest.raises(BrandingError) as exc:
        run(layout)
    msg = str(exc.value)
    assert "empty" in msg and "no files" in msg


def test_upstream_dart_tool_is_not_copied(layout, tmp_path):
    """`scripts/test.sh --baseline` runs pub get inside upstream/; its cache must not leak into build/."""
    up = tmp_path / "up"
    shutil.copytree(FIXTURE, up)
    (up / ".dart_tool").mkdir()
    (up / ".dart_tool" / "package_config.json").write_text("{}")
    apply_branding(up, layout["out"], layout["branding"], layout["env"], map_file=MINI_MAP)
    assert not (layout["out"] / ".dart_tool").exists()
    assert (layout["out"] / "lib/main.dart").exists()
