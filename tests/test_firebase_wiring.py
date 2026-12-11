"""apply_branding's Firebase step: the owner's config in, Moonfin's out."""
from __future__ import annotations

import json
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from apply_branding import (  # noqa: E402
    GRADLE_PLUGIN_OFF, GRADLE_PLUGIN_ON, BrandingError, apply_branding,
)

UPSTREAM = REPO / "upstream"
BUNDLE = "com.hakeemharris.soulflix"
MOONFIN_IDS = ("moonfin-500020", "441057924978")
OWNER_PROJECT = "soulflix-test-0000"
UPSTREAM_PLUGIN = ('    id("com.google.gms.google-services")\n'
                   '        .apply(System.getenv("MOONFIN_TEST_ID_SUFFIX").isNullOrEmpty())\n')
REAL_FILES = ("pubspec.yaml", "firebase.json", "lib/firebase_options.dart",
              "android/app/google-services.json", "ios/Runner/GoogleService-Info.plist",
              "ios/Runner.xcodeproj/project.pbxproj")


@pytest.fixture()
def upstream(tmp_path: Path) -> Path:
    """Upstream's real Firebase files, with the Gradle plugin turned off as patch 01 does."""
    up = tmp_path / "upstream"
    for rel in REAL_FILES:
        (up / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(UPSTREAM / rel, up / rel)
    gradle = (UPSTREAM / "android/app/build.gradle.kts").read_text()
    assert gradle.count(UPSTREAM_PLUGIN) == 1
    (up / "android/app/build.gradle.kts").write_text(gradle.replace(UPSTREAM_PLUGIN, GRADLE_PLUGIN_OFF))
    return up


@pytest.fixture()
def branding(tmp_path: Path) -> Path:
    b = tmp_path / "branding"
    (b / "firebase").mkdir(parents=True)
    (b / "config.yaml").write_text(f"app_name: SOULFLIX\nbundle_id: {BUNDLE}\n")
    (b / "private.env").write_text("SOULFLIX_SERVER_URL=https://example.invalid\n")
    (b / "upstream-map.yaml").write_text("{}\n")
    (b / "firebase" / "README.md").write_text("not a config\n")
    return b


def google_services(package: str = BUNDLE) -> str:
    return json.dumps({
        "project_info": {"project_number": "123456789012", "project_id": OWNER_PROJECT,
                         "storage_bucket": f"{OWNER_PROJECT}.firebasestorage.app"},
        "client": [{
            "client_info": {"mobilesdk_app_id": "1:123456789012:android:abc",
                            "android_client_info": {"package_name": package}},
            "api_key": [{"current_key": "AIzaFakeAndroidKey"}],
        }],
        "configuration_version": "1",
    })


def service_plist(bundle: str = BUNDLE) -> bytes:
    return plistlib.dumps({
        "API_KEY": "AIzaFakeIosKey", "GCM_SENDER_ID": "123456789012", "BUNDLE_ID": bundle,
        "PROJECT_ID": OWNER_PROJECT, "STORAGE_BUCKET": f"{OWNER_PROJECT}.firebasestorage.app",
        "GOOGLE_APP_ID": "1:123456789012:ios:def", "IS_GCM_ENABLED": True,
    })


def build(upstream: Path, branding: Path, tmp_path: Path) -> Path:
    out = tmp_path / "build" / "out"
    apply_branding(upstream, out, branding, branding / "private.env")
    return out


def moonfin_leftovers(out: Path) -> list[str]:
    return [str(f.relative_to(out)) for f in out.rglob("*") if f.is_file()
            and any(i.encode() in f.read_bytes() for i in MOONFIN_IDS)]


def test_owner_configs_are_copied_and_plugin_turned_on(upstream, branding, tmp_path):
    (branding / "firebase/google-services.json").write_text(google_services())
    (branding / "firebase/GoogleService-Info.plist").write_bytes(service_plist())
    out = build(upstream, branding, tmp_path)

    assert (out / "android/app/google-services.json").read_text() == google_services()
    assert (out / "ios/Runner/GoogleService-Info.plist").read_bytes() == service_plist()
    gradle = (out / "android/app/build.gradle.kts").read_text()
    assert GRADLE_PLUGIN_ON in gradle and GRADLE_PLUGIN_OFF not in gradle
    assert (out / "ios/Runner.xcodeproj/project.pbxproj").read_text() == \
        (UPSTREAM / "ios/Runner.xcodeproj/project.pbxproj").read_text()
    opts = (out / "lib/firebase_options.dart").read_text()
    assert "class DefaultFirebaseOptions" in opts
    assert opts.count(f"projectId: '{OWNER_PROJECT}'") == 2
    assert "appId: '1:123456789012:android:abc'" in opts
    assert "iosBundleId: 'com.hakeemharris.soulflix'" in opts
    assert "case TargetPlatform.android:\n        return android;" in opts
    assert "case TargetPlatform.iOS:\n        return ios;" in opts
    assert not (out / "firebase.json").exists()
    assert moonfin_leftovers(out) == []


def test_without_configs_push_is_off_and_moonfin_project_is_gone(upstream, branding, tmp_path):
    out = build(upstream, branding, tmp_path)

    gradle = (out / "android/app/build.gradle.kts").read_text()
    assert GRADLE_PLUGIN_OFF in gradle and GRADLE_PLUGIN_ON not in gradle
    assert not (out / "android/app/google-services.json").exists()
    assert not (out / "ios/Runner/GoogleService-Info.plist").exists()
    assert "GoogleService-Info.plist" not in (out / "ios/Runner.xcodeproj/project.pbxproj").read_text()
    assert not (out / "firebase.json").exists()
    opts = (out / "lib/firebase_options.dart").read_text()
    assert "class DefaultFirebaseOptions" in opts and "static FirebaseOptions get currentPlatform" in opts
    assert "static const FirebaseOptions" not in opts
    assert "case TargetPlatform.android:\n        throw UnsupportedError(_noPush);" in opts
    assert "case TargetPlatform.iOS:\n        throw UnsupportedError(_noPush);" in opts
    assert "Moonfin" not in opts
    assert moonfin_leftovers(out) == []


def test_android_only_leaves_ios_without_push(upstream, branding, tmp_path):
    (branding / "firebase/google-services.json").write_text(google_services())
    out = build(upstream, branding, tmp_path)

    assert GRADLE_PLUGIN_ON in (out / "android/app/build.gradle.kts").read_text()
    assert not (out / "ios/Runner/GoogleService-Info.plist").exists()
    opts = (out / "lib/firebase_options.dart").read_text()
    assert "case TargetPlatform.android:\n        return android;" in opts
    assert "case TargetPlatform.iOS:\n        throw UnsupportedError(_noPush);" in opts
    assert moonfin_leftovers(out) == []


def test_ios_only_keeps_plugin_off(upstream, branding, tmp_path):
    (branding / "firebase/GoogleService-Info.plist").write_bytes(service_plist())
    out = build(upstream, branding, tmp_path)

    assert GRADLE_PLUGIN_OFF in (out / "android/app/build.gradle.kts").read_text()
    assert not (out / "android/app/google-services.json").exists()
    assert (out / "ios/Runner/GoogleService-Info.plist").read_bytes() == service_plist()
    assert moonfin_leftovers(out) == []


def test_owner_flutterfire_options_are_used_as_is(upstream, branding, tmp_path):
    mine = "class DefaultFirebaseOptions { /* flutterfire output */ }\n"
    (branding / "firebase/google-services.json").write_text(google_services())
    (branding / "firebase/firebase_options.dart").write_text(mine)
    out = build(upstream, branding, tmp_path)
    assert (out / "lib/firebase_options.dart").read_text() == mine


def test_flutterfire_options_without_the_class_raises(upstream, branding, tmp_path):
    (branding / "firebase/firebase_options.dart").write_text("// empty\n")
    with pytest.raises(BrandingError, match="DefaultFirebaseOptions"):
        build(upstream, branding, tmp_path)


@pytest.mark.parametrize("with_configs", [False, True])
def test_missing_gradle_anchor_raises(upstream, branding, tmp_path, with_configs):
    # Upstream's own plugin block, i.e. patch 01 did not turn it off.
    shutil.copyfile(UPSTREAM / "android/app/build.gradle.kts", upstream / "android/app/build.gradle.kts")
    if with_configs:
        (branding / "firebase/google-services.json").write_text(google_services())
    with pytest.raises(BrandingError, match="google-services plugin"):
        build(upstream, branding, tmp_path)


def test_missing_gradle_file_raises(upstream, branding, tmp_path):
    (upstream / "android/app/build.gradle.kts").unlink()
    with pytest.raises(BrandingError, match="build.gradle.kts is missing"):
        build(upstream, branding, tmp_path)


def test_pbxproj_without_plist_entries_raises_when_stripping(upstream, branding, tmp_path):
    pbx = upstream / "ios/Runner.xcodeproj/project.pbxproj"
    pbx.write_text("".join(ln for ln in pbx.read_text().splitlines(keepends=True)
                           if "GoogleService-Info.plist" not in ln))
    with pytest.raises(BrandingError, match="expected 4 lines"):
        build(upstream, branding, tmp_path)


def test_missing_firebase_options_raises(upstream, branding, tmp_path):
    (upstream / "lib/firebase_options.dart").unlink()
    with pytest.raises(BrandingError, match="firebase_options.dart is missing"):
        build(upstream, branding, tmp_path)


def test_google_services_for_another_package_raises(upstream, branding, tmp_path):
    (branding / "firebase/google-services.json").write_text(google_services("org.moonfin.androidtv"))
    with pytest.raises(BrandingError, match=f"no Android app for {BUNDLE}"):
        build(upstream, branding, tmp_path)


def test_plist_for_another_bundle_raises(upstream, branding, tmp_path):
    (branding / "firebase/GoogleService-Info.plist").write_bytes(service_plist("org.moonfin.app"))
    with pytest.raises(BrandingError, match="org.moonfin.app"):
        build(upstream, branding, tmp_path)


def test_garbled_google_services_raises(upstream, branding, tmp_path):
    (branding / "firebase/google-services.json").write_text("{not json")
    with pytest.raises(BrandingError, match="not a google-services.json"):
        build(upstream, branding, tmp_path)


def test_configs_without_firebase_in_upstream_raise(upstream, branding, tmp_path):
    (upstream / "pubspec.yaml").write_text("name: x\n")
    (branding / "firebase/google-services.json").write_text(google_services())
    with pytest.raises(BrandingError, match="does not use firebase_core"):
        build(upstream, branding, tmp_path)


def test_patch_01_turns_the_plugin_off_with_the_expected_text():
    patch = (REPO / "branding/patches/01-identity.patch").read_text()
    added = "".join(ln[1:] + "\n" for ln in patch.splitlines() if ln.startswith("+    ")
                    and ("google-services" in ln or "SOULFLIX: off" in ln or "project and has no client" in ln))
    assert added == GRADLE_PLUGIN_OFF


def test_upstream_bundles_moonfin_plist_once_in_xcode():
    pbx = (UPSTREAM / "ios/Runner.xcodeproj/project.pbxproj").read_text()
    assert sum("/* GoogleService-Info.plist" in ln for ln in pbx.splitlines()) == 4


def test_owner_config_is_gitignored_but_readme_is_not():
    def ignored(rel: str) -> bool:
        return subprocess.run(["git", "check-ignore", "-q", "--no-index", rel], cwd=REPO).returncode == 0
    for rel in ("branding/firebase/google-services.json", "branding/firebase/GoogleService-Info.plist",
                "branding/firebase/firebase_options.dart", "branding/firebase/service-account.json"):
        assert ignored(rel), rel
    assert not ignored("branding/firebase/README.md")
