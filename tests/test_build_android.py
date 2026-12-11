from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "build-android.sh"
sys.path.insert(0, str(REPO / "scripts"))

from write_version_json import main as wvj_main, read_version  # noqa: E402


def text() -> str:
    return SCRIPT.read_text()


def gitignore_lines() -> list[str]:
    return [l.strip() for l in (REPO / ".gitignore").read_text().splitlines()]


def test_script_is_valid_bash_and_executable_in_git():
    assert subprocess.run(["bash", "-n", str(SCRIPT)]).returncode == 0
    out = subprocess.run(["git", "ls-files", "-s", "scripts/build-android.sh"], cwd=REPO,
                         capture_output=True, text=True, check=True).stdout
    # Not yet tracked on the first run of the TDD cycle; the commit step fixes that.
    assert out == "" or out.startswith("100755"), out
    assert SCRIPT.stat().st_mode & 0o111 or out.startswith("100755")


def test_uses_strict_mode_and_homebrew_like_test_sh():
    t = text()
    assert "set -euo pipefail" in t
    assert "/opt/homebrew/bin/brew shellenv" in t


def test_build_command_flags():
    t = text()
    assert "flutter build apk --release --flavor mobile" in t
    assert "--android-skip-build-dependency-validation" in t
    for define in ("SOULFLIX_SERVER_URL", "DISTRIBUTION_CHANNEL=apk",
                   "SOULFLIX_UPDATE_URL", "SOULFLIX_UPDATE_CODE"):
        assert f"--dart-define={define}" in t, define
    assert "https://github.com/HarrisHakeem/soulflix-app/releases/latest/download/version.json" in t
    assert "mobile-beta" not in t


def test_pipeline_steps_in_order():
    t = text()
    order = ["scripts/release_check.py", "scripts/apply_branding.py",
             "release.keystore", "flutter build apk", "write_version_json.py", "apksigner"]
    pos = [t.index(s) for s in order]
    assert pos == sorted(pos), dict(zip(order, pos))
    assert "dist/soulflix.apk" in t and "dist/version.json" in t
    assert "build-logs/android-" in t and "tee" in t


def test_never_reads_or_prints_private_env_wholesale():
    t = text()
    assert "cat branding/private.env" not in t
    assert "cat \"$REPO/branding/private.env\"" not in t
    assert "private.env" in t  # read through sed for the one value only
    for bad in ("rm branding/private.env", "mv branding/private.env", "> branding/private.env"):
        assert bad not in t


def test_never_echoes_the_password():
    t = text()
    for line in t.splitlines():
        s = line.strip()
        if s.startswith("#"):
            continue
        if s.startswith("echo \"storePassword=") or s.startswith("echo \"keyPassword="):
            continue  # inside the { ... } > "$KEYPROPS" group, never the terminal/log
        if s.startswith(("echo", "printf")) or "| tee" in s:
            assert "PASSWORD" not in s.upper() or "never" in s.lower() or "storePassword" not in s, s
            assert "$pw" not in s and "${pw" not in s and "$SOULFLIX_STORE_PW" not in s, s
    assert "openssl rand" in t
    assert "chmod 600" in t
    assert '} > "$tmp_props"' in t
    assert ":env" in t  # keytool reads the password from the environment, not argv


def test_key_lives_outside_repo_and_is_never_overwritten():
    t = text()
    assert "$HOME/Documents/SOULFLIX App/signing" in t
    assert "soulflix-release.jks" in t and "keystore.properties" in t
    assert "-alias soulflix" in t and "-keysize 4096" in t and "-validity 10000" in t
    assert "CN=SOULFLIX, O=Hakeem Harris, L=Atlanta, ST=GA, C=US" in t
    assert "-f " in t or "[ -e" in t  # existence guard before keytool -genkeypair
    assert t.index("genkeypair") > t.index("exists")  # guarded by an existence check


def test_publish_is_opt_in_and_refuses_existing_tag():
    t = text()
    assert "PUBLISH=0" in t
    assert "--publish)" in t
    assert t.count("gh release create") == 1
    assert "HarrisHakeem/soulflix-app" in t
    assert "gh release view" in t
    # gh only runs inside the publish branch
    assert t.index("gh release create") > t.index('"$PUBLISH" = 1')


def test_setup_mode_steps():
    t = text()
    assert "--setup)" in t
    for s in ("brew install --cask android-commandlinetools", "sdkmanager",
              "platform-tools", "platforms;android-36", "build-tools;36.0.0",
              "flutter config --android-sdk", "--android-licenses", "zulu@17",
              "Android Studio.app/Contents/jbr/Contents/Home"):
        assert s in t, s


@pytest.mark.parametrize("pattern", ["dist/", "*.jks", "*.keystore", "keystore.properties"])
def test_gitignore_covers(pattern):
    assert pattern in gitignore_lines()


def test_compile_sdk_matches_docs():
    gradle = (REPO / "upstream/android/app/build.gradle.kts").read_text()
    assert "compileSdk = 36" in gradle
    assert 'flavor' in gradle and 'create("mobile")' in gradle


def test_docs_exist():
    guide = (REPO / "docs/install/firetv-googletv.md").read_text()
    assert "Downloader" in guide and "<CODE>" in guide
    assert "https://github.com/HarrisHakeem/soulflix-app/releases/latest/download/soulflix.apk" in guide
    assert "<!-- screenshot:" in guide
    dev = (REPO / "docs/build-android.md").read_text()
    for s in ("--setup", "--publish", "signing", "back up"):
        assert s.lower() in dev.lower(), s


# --- write_version_json.py ---

def pubspec(tmp_path, version):
    p = tmp_path / "pubspec.yaml"
    p.write_text(f"name: moonfin\ndescription: x\nversion: {version}\nenvironment:\n  sdk: '>=3.0.0'\n")
    return p


def test_read_version(tmp_path):
    assert read_version(pubspec(tmp_path, "1.2.3+7")) == ("1.2.3", 7)


@pytest.mark.parametrize("v", ["1.2.3", "abc+1", "1.2+3", "1.2.3+x"])
def test_read_version_rejects_bad(tmp_path, v):
    with pytest.raises(ValueError):
        read_version(pubspec(tmp_path, v))


def test_cli_writes_schema_matching_release_json(tmp_path, capsys):
    out = tmp_path / "dist" / "version.json"
    assert wvj_main([str(pubspec(tmp_path, "1.0.0+1")), str(out)]) == 0
    got = json.loads(out.read_text())
    want = json.loads((REPO / "release/version.json").read_text())
    assert got == want  # at 1.0.0+1 the output equals the checked-in file
    assert list(got) == ["version", "build", "apk_url"]
    assert isinstance(got["build"], int)


def test_cli_custom_apk_url_and_bad_url(tmp_path):
    out = tmp_path / "v.json"
    assert wvj_main([str(pubspec(tmp_path, "2.0.1+9")), str(out), "--apk-url", "https://e.x/a.apk"]) == 0
    assert json.loads(out.read_text()) == {"version": "2.0.1", "build": 9, "apk_url": "https://e.x/a.apk"}
    assert wvj_main([str(pubspec(tmp_path, "2.0.1+9")), str(out), "--apk-url", "http://e.x/a.apk"]) == 1


def test_cli_missing_pubspec(tmp_path):
    assert wvj_main([str(tmp_path / "nope.yaml"), str(tmp_path / "o.json")]) == 1


# --- behaviour with stubbed tools (failure paths) ---

import os  # noqa: E402
import shutil  # noqa: E402
import stat  # noqa: E402

SHEBANG = "#!/bin/bash\n"


def _exe(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(SHEBANG + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


@pytest.fixture
def sandbox(tmp_path):
    """A throwaway repo + HOME + fake toolchain; the real script runs against it."""
    repo, home, bin_, sdk, jdk = (tmp_path / n for n in ("repo", "home", "bin", "sdk", "jdk"))
    (repo / "scripts").mkdir(parents=True)
    shutil.copy(SCRIPT, repo / "scripts" / "build-android.sh")
    shutil.copy(REPO / "scripts/write_version_json.py", repo / "scripts/write_version_json.py")
    (repo / "branding").mkdir()
    (repo / "branding/private.env").write_text("SOULFLIX_SERVER_URL=https://example.invalid:8920\n")
    (repo / "release").mkdir()
    (repo / "release/version.json").write_text((REPO / "release/version.json").read_text())
    (repo / "scripts/release_check.py").write_text("raise SystemExit(0)\n")
    (repo / "scripts/apply_branding.py").write_text(
        "import os, sys\n"
        "if os.environ.get('STUB_BRANDING_FAIL'): sys.exit(1)\n"
        "os.makedirs('build/android/app', exist_ok=True)\n"
        "open('build/pubspec.yaml', 'w').write('name: x\\nversion: 1.0.0+1\\n')\n")
    (repo / "requirements-dev.txt").write_text("")
    # fake JDK 17, Android SDK, flutter, apksigner, keytool, gh
    _exe(jdk / "bin/java", 'echo \'openjdk version "17.0.9" 2024-01-01\' >&2\n')
    for d in ("platform-tools", "platforms/android-36"):
        (sdk / d).mkdir(parents=True)
    _exe(sdk / "build-tools/36.0.0/apksigner",
         'echo "Signer #1 certificate DN: CN=SOULFLIX, O=Hakeem Harris"\n'
         'echo "Signer #1 certificate SHA-256 digest: abc123"\n')
    _exe(bin_ / "flutter",
         'echo "$@" >> "$STUB_LOG_DIR/flutter-calls"\n'
         '[ -n "$STUB_FLUTTER_FAIL" ] && exit 1\n'
         'mkdir -p build/app/outputs/flutter-apk\n'
         'echo apk > build/app/outputs/flutter-apk/app-mobile-release.apk\n')
    _exe(bin_ / "keytool",
         'echo called >> "$STUB_LOG_DIR/keytool-calls"\n'
         '[ -n "$STUB_KEYTOOL_FAIL" ] && exit 1\n'
         'while [ $# -gt 0 ]; do [ "$1" = -keystore ] && { echo key > "$2"; }; shift; done\n')
    _exe(bin_ / "gh", 'echo "$@" >> "$STUB_LOG_DIR/gh-calls"\nexit 1\n')
    (home / "Documents/SOULFLIX App").mkdir(parents=True)
    env = dict(os.environ, HOME=str(home), JAVA_HOME=str(jdk), ANDROID_HOME=str(sdk),
               PATH=f"{bin_}:{os.environ['PATH']}", STUB_LOG_DIR=str(tmp_path),
               SOULFLIX_SKIP_PYTHON_SETUP="1")
    for k in ("STUB_FLUTTER_FAIL", "STUB_BRANDING_FAIL", "STUB_KEYTOOL_FAIL"):
        env.pop(k, None)

    class Box:
        pass

    b = Box()
    b.repo, b.home, b.env, b.tmp = repo, home, env, tmp_path
    b.signing = home / "Documents/SOULFLIX App/signing"

    def add_key():
        b.signing.mkdir(parents=True)
        (b.signing / "soulflix-release.jks").write_text("key")
        (b.signing / "keystore.properties").write_text("storePassword=x\nkeyAlias=soulflix\n")

    def run(*args, **extra):
        e = dict(env, **extra)
        return subprocess.run(["bash", "scripts/build-android.sh", *args], cwd=repo, env=e,
                              capture_output=True, text=True, timeout=60)

    b.add_key, b.run = add_key, run
    b.calls = lambda name: (tmp_path / name).read_text() if (tmp_path / name).exists() else ""
    return b


def test_stub_build_succeeds(sandbox):
    sandbox.add_key()
    r = sandbox.run()
    assert r.returncode == 0, r.stdout + r.stderr
    assert (sandbox.repo / "dist/soulflix.apk").is_file()
    assert json.loads((sandbox.repo / "dist/version.json").read_text())["version"] == "1.0.0"
    calls = sandbox.calls("flutter-calls")
    assert "--flavor mobile" in calls and "DISTRIBUTION_CHANNEL=apk" in calls
    assert "example.invalid" not in r.stdout + r.stderr  # server URL never printed


def _stale(sandbox):
    sandbox.add_key()
    dist = sandbox.repo / "dist"
    dist.mkdir()
    (dist / "soulflix.apk").write_text("STALE")
    (dist / "version.json").write_text('{"version":"0.0.1","build":1,"apk_url":"https://x/a"}')
    old = sandbox.repo / "build/build/app/outputs/flutter-apk"
    old.mkdir(parents=True)
    (old / "app-mobile-release.apk").write_text("STALE")
    return dist


def test_flutter_failure_stops_build_and_leaves_no_stale_output(sandbox):
    dist = _stale(sandbox)
    r = sandbox.run("--publish", STUB_FLUTTER_FAIL="1")
    assert r.returncode != 0, r.stdout
    assert not (dist / "soulflix.apk").exists()
    assert not (dist / "version.json").exists()
    assert "PASS" not in r.stdout
    assert sandbox.calls("gh-calls") == ""


def test_apply_branding_failure_stops_before_flutter(sandbox):
    sandbox.add_key()
    r = sandbox.run(STUB_BRANDING_FAIL="1")
    assert r.returncode != 0
    assert sandbox.calls("flutter-calls") == ""


def test_version_json_failure_stops_build(sandbox):
    sandbox.add_key()
    (sandbox.repo / "scripts/apply_branding.py").write_text(
        "import os\nos.makedirs('build/android/app', exist_ok=True)\n"
        "open('build/pubspec.yaml', 'w').write('name: x\\n')\n")
    r = sandbox.run("--publish")
    assert r.returncode != 0
    assert not (sandbox.repo / "dist/version.json").exists()
    assert sandbox.calls("gh-calls") == ""


def test_version_mismatch_with_release_json_stops_build(sandbox):
    sandbox.add_key()
    (sandbox.repo / "release/version.json").write_text(
        '{"version":"9.9.9","build":9,"apk_url":"https://x/a.apk"}')
    assert sandbox.run().returncode != 0


@pytest.mark.parametrize("content", ["", "OTHER=1\n", "SOULFLIX_SERVER_URL=\n"])
def test_missing_or_empty_server_url_aborts(sandbox, content):
    sandbox.add_key()
    (sandbox.repo / "branding/private.env").write_text(content)
    r = sandbox.run()
    assert r.returncode != 0
    assert "SOULFLIX_SERVER_URL" in r.stdout + r.stderr
    assert sandbox.calls("flutter-calls") == ""


def test_key_creation_succeeds_atomically(sandbox):
    r = sandbox.run()
    assert r.returncode == 0, r.stdout + r.stderr
    names = sorted(p.name for p in sandbox.signing.iterdir())
    assert names == ["keystore.properties", "soulflix-release.jks"]
    props = (sandbox.signing / "keystore.properties").read_text()
    pw = props.splitlines()[0].split("=", 1)[1]
    assert len(pw) == 24 and pw.isalnum()
    assert pw not in r.stdout + r.stderr
    assert "BACK IT UP" in r.stdout
    assert stat.S_IMODE((sandbox.signing / "keystore.properties").stat().st_mode) == 0o600


def test_keytool_failure_leaves_nothing_and_no_banner(sandbox):
    r = sandbox.run(STUB_KEYTOOL_FAIL="1")
    assert r.returncode != 0
    assert "BACK IT UP" not in r.stdout
    assert list(sandbox.signing.iterdir()) == []
    assert sandbox.calls("flutter-calls") == ""


def test_existing_key_is_never_regenerated(sandbox):
    sandbox.add_key()
    sandbox.run()
    assert sandbox.calls("keytool-calls") == ""
    assert (sandbox.signing / "soulflix-release.jks").read_text() == "key"
