from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from apply_branding import apply_branding  # noqa: E402
from make_update_check_patch import (  # noqa: E402
    APP, DEFAULT_URL, DIALOG, L10N_KEYS, PROMPT_DART, SERVICE, UPDATE_DART, build_patch)
from release_check import check_release_ready  # noqa: E402

PATCH = REPO / "branding" / "patches" / "06-update-check.patch"
PATCH_TEXT = PATCH.read_text(encoding="utf-8") if PATCH.exists() else ""
DART_TEST = REPO / "branding/tests/soulflix_update_test.dart"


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


def test_patch_touches_the_expected_files_with_full_index():
    files = re.findall(r"^diff --git a/(\S+) ", PATCH_TEXT, re.M)
    non_l10n = [f for f in files if not f.startswith("lib/l10n/")]
    assert sorted(non_l10n) == sorted([UPDATE_DART, PROMPT_DART, SERVICE, DIALOG, APP])
    l10n = [f for f in files if f.startswith("lib/l10n/")]
    assert "lib/l10n/app_en.arb" in l10n and "lib/l10n/app_en_GB.arb" in l10n
    assert "lib/l10n/app_localizations.dart" in l10n
    for new in (UPDATE_DART, PROMPT_DART):
        assert "--- /dev/null" in _block(new)
        assert "index 0000000000000000000000000000000000000000.." in _block(new)
    assert re.search(r"^index [0-9a-f]{40}\.\.[0-9a-f]{40}", _block(SERVICE), re.M)


def test_moonfin_github_lookup_is_removed_from_the_service():
    removed = "\n".join(_removed(_block(SERVICE)))
    assert "api.github.com" in removed
    assert "Moonfin-Client/Moonfin-Core/releases/latest" in removed
    assert "MoonfinUpdateChecker" in removed
    added = "\n".join(_added(_block(SERVICE)) + _added(_block(UPDATE_DART)))
    assert "api.github.com" not in added and "Moonfin" not in added


def test_service_uses_version_json_android_only_once_a_day():
    added = "\n".join(_added(_block(SERVICE)))
    assert "SoulflixUpdate.fetch" in added
    assert "SoulflixUpdate.isNewer(release.version, currentVersion)" in added
    assert "SoulflixUpdate.supported" in added
    assert "Uri.parse(release.apkUrl)" in added
    # The 24 h limit (upstream's) is untouched.
    assert "_checkCooldown" not in "\n".join(_removed(_block(SERVICE)))
    update = "\n".join(_added(_block(UPDATE_DART)))
    assert "defaultTargetPlatform != TargetPlatform.android" in update
    assert "String.fromEnvironment(\n    'SOULFLIX_UPDATE_URL'," in update
    assert f"'{DEFAULT_URL}'" in update


def test_app_swaps_the_banner_for_the_prompt():
    block = _block(APP)
    assert any("AppUpdateBanner()" in l for l in _removed(block))
    assert any("SoulflixUpdatePrompt(" in l for l in _added(block))
    assert not any("AppUpdateBanner" in l for l in _added(block))


def test_prompt_waits_for_the_intro_and_focuses_update():
    src = "\n".join(_added(_block(PROMPT_DART)))
    assert "defaultAfterIntro = Duration(seconds: 3)" in src  # intro ends by 2 s
    assert "addPostFrameCallback" in src
    assert "autofocus: true" in src
    assert "LaunchMode.externalApplication" in src
    assert src.rindex("autofocus: true") > src.index("soulflixUpdateLater")  # Update is the primary


def test_new_strings_in_en_and_en_gb_only():
    for arb in ("lib/l10n/app_en.arb", "lib/l10n/app_en_GB.arb"):
        added = "\n".join(_added(_block(arb)))
        for key, value in L10N_KEYS.items():
            assert f'"{key}": {json.dumps(value)}' in added, (arb, key)
    assert L10N_KEYS["soulflixUpdateTitle"] == "Update available"
    assert L10N_KEYS["soulflixUpdateBody"] == "A new version of SOULFLIX is ready. Update now?"
    assert L10N_KEYS["soulflixUpdateAction"] == "Update"
    assert L10N_KEYS["soulflixUpdateLater"] == "Later"
    assert "lib/l10n/app_fr.arb" not in PATCH_TEXT


def test_install_instructions_strings_and_placeholders():
    assert L10N_KEYS["soulflixUpdateDownloaderCode"] == "Open the Downloader app and enter code {code}"
    assert L10N_KEYS["soulflixUpdateVisitUrl"] == "On your phone or computer, go to {url}"
    assert L10N_KEYS["soulflixUpdateOk"] == "OK"
    arb = "\n".join(_added(_block("lib/l10n/app_en.arb")))
    assert '"placeholders": {' in arb and '"code": {' in arb and '"url": {' in arb
    base = "\n".join(_added(_block("lib/l10n/app_localizations.dart")))
    assert "String soulflixUpdateDownloaderCode(String code);" in base
    assert "String soulflixUpdateVisitUrl(String url);" in base
    fr = "\n".join(_added(_block("lib/l10n/app_localizations_fr.dart")))
    assert "return 'Open the Downloader app and enter code $code';" in fr
    assert "return 'On your phone or computer, go to $url';" in fr
    update = "\n".join(_added(_block(UPDATE_DART)))
    assert "String.fromEnvironment('SOULFLIX_UPDATE_CODE')" in update


def test_tv_or_unopenable_link_shows_instructions_and_player_defers():
    src = "\n".join(_added(_block(PROMPT_DART)))
    assert "PlatformDetection.isTV" in src
    assert "opened = await widget.launch(" in src
    assert src.index("_showInstructions();") < src.index("opened = await widget.launch(")
    assert "Destinations.isPlayerRoute(" in src
    assert "routeChanges?.addListener" in src
    app = "\n".join(_added(_block(APP)))
    assert "currentConfiguration" in app and "routeChanges: appRouter.routerDelegate" in app


def test_day_is_stored_only_after_a_successful_fetch():
    block = _block(SERVICE)
    # upstream's write before the fetch is gone, a later one added
    assert any("await _store.setInt(_lastCheckMsKey" in l for l in _removed(block))
    added = "\n".join(_added(block))
    assert added.index("SoulflixUpdate.fetch)()") < added.index("await _store.setInt(_lastCheckMsKey")
    # and it still isn't written for a null release
    new_write = block.index("+    await _store.setInt(_lastCheckMsKey")
    assert block.index("checkFailed", block.index("SoulflixUpdate.fetch)()")) < new_write


def test_no_moonfin_in_user_visible_strings():
    for key, value in L10N_KEYS.items():
        assert "moonfin" not in value.lower(), key
    for rel in (UPDATE_DART, PROMPT_DART):
        assert "moonfin" not in "\n".join(_added(_block(rel))).lower()


def test_version_json_schema():
    data = json.loads((REPO / "release/version.json").read_text(encoding="utf-8"))
    assert data == {
        "version": "1.0.0",
        "build": 1,
        "apk_url": "https://github.com/REPLACE_ME/soulflix-app/releases/latest/download/soulflix.apk",
    }
    assert list(data) == ["version", "build", "apk_url"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", data["version"])
    assert isinstance(data["build"], int)
    assert data["apk_url"].startswith("https://") and data["apk_url"].endswith(".apk")


def test_release_check_flags_the_placeholder_url_in_this_patch(tmp_path):
    problems = check_release_ready(REPO / "branding/patches")
    mine = [p for p in problems if p.startswith("06-update-check.patch:")]
    assert mine and all("REPLACE_ME" in p for p in mine), problems
    assert any("version.json" in p for p in mine)
    # release/version.json is scanned too.
    assert any(p.startswith("release/version.json:1:") for p in
               check_release_ready(REPO / "branding/patches", REPO / "release"))
    # And with the placeholder filled in, the patch is clean.
    (tmp_path / "06-update-check.patch").write_text(
        PATCH_TEXT.replace("REPLACE_ME", "soul"), encoding="utf-8")
    assert check_release_ready(tmp_path) == []


def test_dart_test_has_the_required_cases():
    text = DART_TEST.read_text(encoding="utf-8")
    for needle in ("'1.0.1', '1.0.0'", "'1.0.0', '1.0.0'", "'1.10.0', '1.9.0'",
                   "TargetPlatform.iOS", "debugDefaultTargetPlatformOverride",
                   "api.github.com", "Moonfin-Client", "checkFailed", "hours: 23",
                   "Downloader app and enter code 12345", "/player/video", "opens: false"):
        assert needle in text, needle


def test_shebang_scripts_are_executable_in_git():
    out = subprocess.run(["git", "ls-files", "-s", "scripts/"], cwd=REPO,
                         capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        mode, rel = line.split()[0], line.split()[3]
        if (REPO / rel).read_bytes().startswith(b"#!"):
            assert mode == "100755", rel


def test_applies_after_01_to_05_against_real_upstream(tmp_path):
    env = tmp_path / "private.env"
    env.write_text("SOULFLIX_SERVER_URL=https://example.invalid:8920\n")
    out = tmp_path / "out"
    apply_branding(REPO / "upstream", out, REPO / "branding", env)
    service = (out / SERVICE).read_text(encoding="utf-8")
    assert "Moonfin" not in service and "api.github.com" not in service
    assert "class _LatestRelease" not in service and service.endswith("}\n")
    assert "class SoulflixUpdate" in (out / UPDATE_DART).read_text(encoding="utf-8")
    app = (out / APP).read_text(encoding="utf-8")
    assert "AppUpdateBanner" not in app and "SoulflixUpdatePrompt(" in app
    en = (out / "lib/l10n/app_localizations_en.dart").read_text(encoding="utf-8")
    assert "String get soulflixUpdateBody => 'A new version of SOULFLIX is ready. Update now?';" in en
    fr = (out / "lib/l10n/app_localizations_fr.dart").read_text(encoding="utf-8")
    assert "String get soulflixUpdateLater => 'Later';" in fr
    # 01-05 still in effect underneath.
    assert "String get appTitle => 'SOULFLIX';" in en
    assert (out / "lib/soulflix/soulflix_intro.dart").is_file()
    assert (out / "test/soulflix_update_test.dart").is_file()
    # Upstream's own banner and its test are untouched.
    assert (out / "lib/ui/widgets/app_update_banner.dart").is_file()
