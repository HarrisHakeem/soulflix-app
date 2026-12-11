from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from release_check import check_release_ready, main  # noqa: E402


def test_clean_patches_have_no_problems(tmp_path):
    (tmp_path / "01-a.patch").write_text("+const url = 'https://github.com/soul/soulflix-app';\n")
    assert check_release_ready(tmp_path) == []


def test_replace_me_placeholder_is_reported(tmp_path):
    (tmp_path / "01-a.patch").write_text("context\n+const url = 'https://github.com/REPLACE_ME/x';\n")
    (tmp_path / "02-b.patch").write_text("fine\n")
    problems = check_release_ready(tmp_path)
    assert len(problems) == 1
    assert "01-a.patch:2" in problems[0] and "REPLACE_ME" in problems[0]


def test_missing_patch_dir_is_a_problem(tmp_path):
    problems = check_release_ready(tmp_path / "nope")
    assert problems and "nope" in problems[0]


def test_cli_exit_codes(tmp_path, capsys):
    (tmp_path / "01-a.patch").write_text("ok\n")
    assert main([str(tmp_path)]) == 0
    (tmp_path / "02-b.patch").write_text("+REPLACE_ME\n")
    assert main([str(tmp_path)]) == 1
    assert "REPLACE_ME" in capsys.readouterr().out


def test_real_patches_only_have_known_placeholders():
    """Passes today; Task 11 makes release builds require check_release_ready() == []."""
    problems = check_release_ready(REPO / "branding" / "patches")
    assert all("REPLACE_ME" in p for p in problems), problems


def test_release_dir_is_scanned_with_file_and_line(tmp_path):
    patches = tmp_path / "patches"
    patches.mkdir()
    release = tmp_path / "release"
    release.mkdir()
    (release / "version.json").write_text('{"version":"1.0.0",\n"apk_url":"https://github.com/REPLACE_ME/x.apk"}\n')
    (release / "soulflix.apk").write_bytes(b"REPLACE_ME binary is skipped")
    problems = check_release_ready(patches, release)
    assert len(problems) == 1
    assert problems[0].startswith("release/version.json:2: placeholder REPLACE_ME")
    # Without release_dir nothing in it is looked at.
    assert check_release_ready(patches) == []
    (release / "version.json").write_text('{"version":"1.0.0"}\n')
    assert check_release_ready(patches, release) == []


def test_cli_scans_the_release_dir_by_default_and_when_given(tmp_path, capsys):
    patches = tmp_path / "patches"
    patches.mkdir()
    release = tmp_path / "release"
    release.mkdir()
    (release / "version.json").write_text("REPLACE_ME\n")
    assert main([str(patches), str(release)]) == 1
    assert "release/version.json:1" in capsys.readouterr().out
    assert main([str(patches)]) == 0
