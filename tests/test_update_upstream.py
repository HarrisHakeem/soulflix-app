from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "update_upstream.sh"


def run(args, cwd, **kw):
    return subprocess.run(["bash", *map(str, args)], cwd=cwd, capture_output=True, text=True, **kw)


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@invalid",
                    "-c", "commit.gpgsign=false", *args], cwd=cwd, check=True, capture_output=True)


def fixture_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / "branding").mkdir()
    shutil.copy(SCRIPT, repo / "scripts" / "update_upstream.sh")
    (repo / "branding" / "config.yaml").write_text('upstream_tag: "3.1.1"\n')
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "init")
    return repo


def test_script_is_valid_bash_and_executable_in_git():
    assert subprocess.run(["bash", "-n", str(SCRIPT)]).returncode == 0
    out = subprocess.run(["git", "ls-files", "-s", "scripts/update_upstream.sh"], cwd=REPO,
                         capture_output=True, text=True, check=True).stdout
    assert out.startswith("100755"), out


def test_help_text():
    r = run([SCRIPT, "--help"], REPO)
    assert r.returncode == 0
    assert "usage: scripts/update_upstream.sh [--dry-run] <tag>" in r.stdout
    assert "--dry-run" in r.stdout and "does not commit" in r.stdout


def test_requires_a_tag_and_rejects_bad_input():
    assert run([SCRIPT], REPO).returncode == 2
    assert run([SCRIPT, "--bogus", "3.1.1"], REPO).returncode == 2
    assert run([SCRIPT, "a b;c"], REPO).returncode == 2


def test_refuses_dirty_tree_untracked(tmp_path):
    repo = fixture_repo(tmp_path)
    (repo / "stray.txt").write_text("x")
    r = run([repo / "scripts" / "update_upstream.sh", "3.1.1"], repo)
    assert r.returncode == 1
    assert "not clean" in r.stderr


def test_refuses_dirty_tree_modified_in_dry_run(tmp_path):
    repo = fixture_repo(tmp_path)
    (repo / "branding" / "config.yaml").write_text('upstream_tag: "9.9.9"\n')
    r = run([repo / "scripts" / "update_upstream.sh", "--dry-run", "3.1.1"], repo)
    assert r.returncode == 1
    assert "not clean" in r.stderr
    assert (repo / "branding" / "config.yaml").read_text() == 'upstream_tag: "9.9.9"\n'


@pytest.mark.skipif(os.environ.get("SOULFLIX_UPDATE_RUNNING") == "1",
                    reason="already inside an update_upstream.sh run")
@pytest.mark.skipif(os.environ.get("SOULFLIX_SLOW_TESTS") != "1",
                    reason="slow (~2 min): set SOULFLIX_SLOW_TESTS=1")
def test_dry_run_leaves_submodule_and_branding_alone():
    if subprocess.run(["git", "status", "--porcelain"], cwd=REPO, capture_output=True,
                      text=True).stdout.strip():
        pytest.skip("working tree not clean, the script would refuse")
    head = lambda: subprocess.run(["git", "-C", "upstream", "rev-parse", "HEAD"], cwd=REPO,
                                  capture_output=True, text=True, check=True).stdout.strip()
    before = head()
    r = run([SCRIPT, "--dry-run", "3.1.1"], REPO, timeout=175)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    assert "nothing would change" in r.stdout
    assert head() == before
    assert subprocess.run(["git", "status", "--porcelain"], cwd=REPO, capture_output=True,
                          text=True).stdout.strip() == ""
