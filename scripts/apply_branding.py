#!/usr/bin/env python3
"""Build a branded SOULFLIX tree from the pinned Moonfin-Core upstream.

Steps: fresh copy of upstream into `out` (without .git), check every path in
branding/upstream-map.yaml exists, apply branding/patches/NN-*.patch in sorted
order with `git apply --3way`, copy generated image assets over upstream's
per branding/assets-map.yaml, swap upstream's Firebase config for the owner's
(branding/firebase/, see docs/push-setup.md), copy branding/tests/* into
out/test/, and write out/.soulflix.env from the private env file. The server
URL is only ever written to out/ (which lives under the gitignored build/).
"""
from __future__ import annotations

import argparse
import json
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

ENV_KEY = "SOULFLIX_SERVER_URL"
_GIT_ID = ["-c", "user.name=soulflix-branding", "-c", "user.email=branding@soulflix.invalid",
           "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false"]


class BrandingError(Exception):
    """Branding could not be applied; the message says why."""


def _load_map(map_file: Path) -> dict[str, str]:
    if not map_file.is_file():
        raise BrandingError(f"upstream map not found: {map_file}")
    try:
        data = yaml.safe_load(map_file.read_text()) or {}
    except yaml.YAMLError as e:
        raise BrandingError(f"upstream map {map_file} is not valid YAML: {e}") from e
    if not isinstance(data, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in data.items()
    ):
        raise BrandingError(f"upstream map {map_file} must map logical names to path strings")
    return data


def _read_private_env(private_env: Path) -> str:
    if not private_env.is_file():
        raise BrandingError(
            f"private env file not found: {private_env} "
            f"(copy branding/private.env.example to branding/private.env and set {ENV_KEY})"
        )
    text = private_env.read_text()
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip()
    if not values.get(ENV_KEY):
        raise BrandingError(f"{private_env} must set {ENV_KEY}")
    return text


def _check_out_is_safe(out: Path, upstream: Path, branding: Path) -> None:
    o = out.resolve()
    for other in (upstream.resolve(), branding.resolve(), Path.cwd().resolve()):
        if o == other or o in other.parents:
            raise BrandingError(f"refusing to replace {out}: it is or contains {other}")


def _load_asset_map(asset_map: Path) -> list[tuple[str, str]]:
    try:
        data = yaml.safe_load(asset_map.read_text()) or []
    except yaml.YAMLError as e:
        raise BrandingError(f"{asset_map} is not valid YAML: {e}") from e
    ok = isinstance(data, list) and all(
        isinstance(e, dict) and set(e) == {"from", "to"}
        and isinstance(e["from"], str) and isinstance(e["to"], str)
        for e in data
    )
    if not ok:
        raise BrandingError(f"{asset_map} must be a list of {{from: <asset>, to: <path in out>}} entries")
    return [(e["from"], e["to"]) for e in data]


def _copy_assets(branding: Path, out: Path) -> None:
    """Copy branding/assets/generated/<from> to out/<to>.

    A file entry replaces one file; a directory entry copies every file under
    it to the same relative path under `to`. The destination folder must
    already exist in upstream, so an upstream rename fails loudly instead of
    leaving the new asset somewhere nothing reads it.
    """
    asset_map = branding / "assets-map.yaml"
    gen = branding / "assets" / "generated"
    if not asset_map.is_file():
        if gen.is_dir():
            raise BrandingError(
                f"{gen} exists but {asset_map} is missing, so no generated asset would be copied")
        return
    for src_rel, dest_rel in _load_asset_map(asset_map):
        src = gen / src_rel
        if not src.exists():
            raise BrandingError(f"asset '{src_rel}' (for {dest_rel}) not found in {gen}")
        if src.is_dir():
            pairs = [(f, Path(dest_rel) / f.relative_to(src), f"{src_rel}/{f.relative_to(src).as_posix()}")
                     for f in sorted(src.rglob("*")) if f.is_file()]
            if not pairs:
                raise BrandingError(f"asset folder '{src_rel}' (for {dest_rel}) has no files")
        else:
            pairs = [(src, Path(dest_rel), src_rel)]
        for f, dest, label in pairs:
            target = out / dest
            if not target.parent.is_dir():
                raise BrandingError(
                    f"asset '{label}' target folder is missing in upstream: {dest.as_posix()}")
            shutil.copyfile(f, target)


def _git(out: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *_GIT_ID, *args], cwd=out, capture_output=True, text=True)


def _init_throwaway_repo(out: Path) -> None:
    for args in (("init", "-q"), ("add", "-A", "-f"), ("commit", "-q", "--no-verify", "-m", "upstream")):
        r = _git(out, *args)
        if r.returncode != 0:
            raise BrandingError(f"git {' '.join(args)} failed in {out}: {r.stderr.strip()}")


# --- Push notifications: the owner's own Firebase project -------------------
#
# Upstream ships Moonfin's Firebase config (android/app/google-services.json,
# ios/Runner/GoogleService-Info.plist, lib/firebase_options.dart, firebase.json).
# None of it is right for SOULFLIX, so it never reaches `out` as-is:
#   * branding/firebase/google-services.json present -> copied, and the
#     google-services Gradle plugin (kept off by patch 01) is switched back on.
#   * branding/firebase/GoogleService-Info.plist present -> copied over
#     Moonfin's; absent -> Moonfin's plist is deleted and taken out of the
#     Xcode project, because firebase_core's iOS plugin configures Firebase
#     from that plist at launch.
#   * lib/firebase_options.dart is always replaced: the owner's FlutterFire
#     file if given, otherwise one generated from the files above. A platform
#     with no config gets a getter that throws, which upstream's try/catch
#     around Firebase.initializeApp turns into "no push".
# See docs/push-setup.md.

FIREBASE_DIR = "firebase"
GRADLE = "android/app/build.gradle.kts"
ANDROID_JSON = "android/app/google-services.json"
IOS_PLIST = "ios/Runner/GoogleService-Info.plist"
IOS_PBXPROJ = "ios/Runner.xcodeproj/project.pbxproj"
FIREBASE_OPTIONS = "lib/firebase_options.dart"
FLUTTERFIRE_JSON = "firebase.json"  # FlutterFire CLI settings, not read by the build

GRADLE_PLUGIN_OFF = (
    '    // SOULFLIX: off - google-services.json belongs to Moonfin\'s Firebase\n'
    '    // project and has no client for the SOULFLIX application id.\n'
    '    id("com.google.gms.google-services").apply(false)\n'
)
GRADLE_PLUGIN_ON = (
    '    // SOULFLIX: on - google-services.json comes from branding/firebase/.\n'
    '    id("com.google.gms.google-services")\n'
    '        .apply(System.getenv("MOONFIN_TEST_ID_SUFFIX").isNullOrEmpty())\n'
)
PLIST_PBX_MARK = "/* GoogleService-Info.plist"
PLIST_PBX_LINES = 4  # build file, file reference, group child, resources phase
NO_PUSH = "Push notifications are not set up for this build (see docs/push-setup.md)."


def _firebase_configs(branding: Path) -> dict[str, Path]:
    d = branding / FIREBASE_DIR
    names = ("google-services.json", "GoogleService-Info.plist", "firebase_options.dart")
    return {n: d / n for n in names if (d / n).is_file()}


def _bundle_id(branding: Path) -> str:
    cfg = branding / "config.yaml"
    try:
        data = yaml.safe_load(cfg.read_text()) if cfg.is_file() else None
    except yaml.YAMLError as e:
        raise BrandingError(f"{cfg} is not valid YAML: {e}") from e
    bid = data.get("bundle_id") if isinstance(data, dict) else None
    if not isinstance(bid, str) or not bid:
        raise BrandingError(f"{cfg} must set bundle_id to check the Firebase config against")
    return bid


def _android_options(path: Path, bundle_id: str) -> dict[str, str]:
    try:
        data = json.loads(path.read_text())
        project = data["project_info"]
        for client in data["client"]:
            if client["client_info"]["android_client_info"]["package_name"] == bundle_id:
                opts = {
                    "apiKey": client["api_key"][0]["current_key"],
                    "appId": client["client_info"]["mobilesdk_app_id"],
                    "messagingSenderId": project["project_number"],
                    "projectId": project["project_id"],
                }
                if project.get("storage_bucket"):
                    opts["storageBucket"] = project["storage_bucket"]
                return opts
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise BrandingError(f"{path} is not a google-services.json file: {e!r}") from e
    raise BrandingError(
        f"{path} has no Android app for {bundle_id}: add that app in the Firebase console "
        f"and download google-services.json again")


def _ios_options(path: Path, bundle_id: str) -> dict[str, str]:
    try:
        data = plistlib.loads(path.read_bytes())
        opts = {
            "apiKey": data["API_KEY"],
            "appId": data["GOOGLE_APP_ID"],
            "messagingSenderId": data["GCM_SENDER_ID"],
            "projectId": data["PROJECT_ID"],
        }
        found = data.get("BUNDLE_ID")
    except (plistlib.InvalidFileException, ValueError, KeyError, TypeError) as e:
        raise BrandingError(f"{path} is not a GoogleService-Info.plist file: {e!r}") from e
    if found != bundle_id:
        raise BrandingError(
            f"{path} is for bundle id {found!r}, not {bundle_id}: add an iOS app for "
            f"{bundle_id} in the Firebase console and download its plist")
    if data.get("STORAGE_BUCKET"):
        opts["storageBucket"] = data["STORAGE_BUCKET"]
    opts["iosBundleId"] = bundle_id
    return opts


def _dart_str(s: str) -> str:
    return "'" + str(s).replace("\\", "\\\\").replace("'", "\\'").replace("$", "\\$") + "'"


def firebase_options_dart(android: dict[str, str] | None, ios: dict[str, str] | None) -> str:
    """lib/firebase_options.dart for the given platforms; any other platform throws."""
    def case(platform: str, name: str, opts: dict[str, str] | None) -> str:
        body = f"return {name};" if opts else "throw UnsupportedError(_noPush);"
        return f"      case TargetPlatform.{platform}:\n        {body}\n"

    def const(name: str, opts: dict[str, str] | None) -> str:
        if not opts:
            return ""
        fields = "".join(f"    {k}: {_dart_str(v)},\n" for k, v in opts.items())
        return f"\n  static const FirebaseOptions {name} = FirebaseOptions(\n{fields}  );\n"

    return (
        "// Generated by scripts/apply_branding.py from branding/firebase/.\n"
        "// Do not edit: see docs/push-setup.md.\n"
        "// ignore_for_file: type=lint\n"
        "import 'package:firebase_core/firebase_core.dart' show FirebaseOptions;\n"
        "import 'package:flutter/foundation.dart'\n"
        "    show defaultTargetPlatform, kIsWeb, TargetPlatform;\n"
        "\n"
        f"const String _noPush =\n    {_dart_str(NO_PUSH)};\n"
        "\n"
        "/// Firebase options for SOULFLIX's own Firebase project.\n"
        "class DefaultFirebaseOptions {\n"
        "  static FirebaseOptions get currentPlatform {\n"
        "    if (kIsWeb) throw UnsupportedError(_noPush);\n"
        "    switch (defaultTargetPlatform) {\n"
        + case("android", "android", android)
        + case("iOS", "ios", ios)
        + "      default:\n"
        "        throw UnsupportedError(_noPush);\n"
        "    }\n"
        "  }\n"
        + const("android", android)
        + const("ios", ios)
        + "}\n"
    )


def _read_required(out: Path, rel: str) -> str:
    p = out / rel
    if not p.is_file():
        raise BrandingError(f"Firebase wiring: {rel} is missing in upstream")
    return p.read_text()


def _drop_ios_plist(out: Path) -> None:
    """Delete Moonfin's GoogleService-Info.plist and its Xcode project entries."""
    text = _read_required(out, IOS_PBXPROJ)
    lines = text.splitlines(keepends=True)
    keep = [ln for ln in lines if PLIST_PBX_MARK not in ln]
    if len(lines) - len(keep) != PLIST_PBX_LINES:
        raise BrandingError(
            f"Firebase wiring: expected {PLIST_PBX_LINES} lines naming GoogleService-Info.plist "
            f"in {IOS_PBXPROJ}, found {len(lines) - len(keep)}")
    (out / IOS_PBXPROJ).write_text("".join(keep))
    (out / IOS_PLIST).unlink(missing_ok=True)


def wire_firebase(branding: Path, out: Path) -> None:
    """Point push at the owner's Firebase project, or turn it off (see the note above)."""
    configs = _firebase_configs(branding)
    pubspec = out / "pubspec.yaml"
    if not (pubspec.is_file() and "firebase_core:" in pubspec.read_text()):
        if configs:
            raise BrandingError(
                f"{branding / FIREBASE_DIR} has Firebase config but upstream does not use firebase_core")
        return

    gradle = _read_required(out, GRADLE)
    if gradle.count(GRADLE_PLUGIN_OFF) != 1:
        raise BrandingError(
            f"Firebase wiring: {GRADLE} does not have the disabled google-services plugin "
            f"block from patch 01 exactly once")
    _read_required(out, FIREBASE_OPTIONS)

    bundle_id = _bundle_id(branding) if configs else ""
    json_src = configs.get("google-services.json")
    plist_src = configs.get("GoogleService-Info.plist")
    android = _android_options(json_src, bundle_id) if json_src else None
    ios = _ios_options(plist_src, bundle_id) if plist_src else None

    if json_src:
        shutil.copyfile(json_src, out / ANDROID_JSON)
        (out / GRADLE).write_text(gradle.replace(GRADLE_PLUGIN_OFF, GRADLE_PLUGIN_ON))
    else:
        (out / ANDROID_JSON).unlink(missing_ok=True)

    if plist_src:
        if not (out / IOS_PLIST).parent.is_dir():
            raise BrandingError(f"Firebase wiring: {Path(IOS_PLIST).parent} is missing in upstream")
        if PLIST_PBX_MARK not in _read_required(out, IOS_PBXPROJ):
            raise BrandingError(f"Firebase wiring: {IOS_PBXPROJ} no longer bundles GoogleService-Info.plist")
        shutil.copyfile(plist_src, out / IOS_PLIST)
    else:
        _drop_ios_plist(out)

    if "firebase_options.dart" in configs:
        text = configs["firebase_options.dart"].read_text()
        if "class DefaultFirebaseOptions" not in text:
            raise BrandingError(
                f"{configs['firebase_options.dart']} does not define DefaultFirebaseOptions")
        (out / FIREBASE_OPTIONS).write_text(text)
    else:
        (out / FIREBASE_OPTIONS).write_text(firebase_options_dart(android, ios))

    (out / FLUTTERFIRE_JSON).unlink(missing_ok=True)


def apply_branding(
    upstream: Path,
    out: Path,
    branding: Path,
    private_env: Path,
    *,
    map_file: Path | None = None,
) -> None:
    upstream, out, branding, private_env = map(Path, (upstream, out, branding, private_env))
    map_file = Path(map_file) if map_file is not None else branding / "upstream-map.yaml"

    env_text = _read_private_env(private_env)
    mapping = _load_map(map_file)
    if not upstream.is_dir():
        raise BrandingError(f"upstream directory not found: {upstream}")
    _check_out_is_safe(out, upstream, branding)

    # 1. Fresh copy, without git metadata (upstream/.git is a submodule gitlink file)
    #    or a .dart_tool cache left by `scripts/test.sh --baseline`.
    if out.exists() or out.is_symlink():
        shutil.rmtree(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(upstream, out, symlinks=True, ignore=shutil.ignore_patterns(".git", ".dart_tool"))

    # 2. Every mapped path must exist.
    for name, rel in mapping.items():
        if not (out / rel).exists():
            raise BrandingError(f"upstream-map entry '{name}' points to missing path: {rel}")

    # 3. Patches, in filename order.
    patches_dir = branding / "patches"
    patches = sorted(patches_dir.glob("*.patch")) if patches_dir.is_dir() else []
    if patches:
        _init_throwaway_repo(out)
        for patch in patches:
            r = _git(out, "apply", "--3way", "--whitespace=nowarn", str(patch.resolve()))
            if r.returncode != 0:
                detail = (r.stderr or r.stdout).strip()
                raise BrandingError(f"patch {patch.name} does not apply: {detail}")

    # 4. Generated icons/logos over upstream's binary assets.
    _copy_assets(branding, out)

    # 4b. Push goes through the owner's Firebase project, or is off.
    wire_firebase(branding, out)

    # 5. SOULFLIX's own tests join the upstream test suite.
    tests_dir = branding / "tests"
    if tests_dir.is_dir():
        dest = out / "test"
        dest.mkdir(exist_ok=True)
        for item in sorted(tests_dir.iterdir()):
            if item.is_dir():
                shutil.copytree(item, dest / item.name, dirs_exist_ok=True)
            else:
                shutil.copy2(item, dest / item.name)

    # 6. The only place the server URL is written.
    env_out = out / ".soulflix.env"
    env_out.write_text(env_text)
    os.chmod(env_out, 0o600)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--upstream", type=Path, default=Path("upstream"))
    ap.add_argument("--out", type=Path, default=Path("build"))
    ap.add_argument("--branding", type=Path, default=Path("branding"))
    ap.add_argument("--private-env", type=Path, default=Path("branding/private.env"))
    ap.add_argument("--map", type=Path, default=None, help="default: <branding>/upstream-map.yaml")
    a = ap.parse_args(argv)
    try:
        apply_branding(a.upstream, a.out, a.branding, a.private_env, map_file=a.map)
    except BrandingError as e:
        print(f"apply_branding: {e}", file=sys.stderr)
        return 1
    print(f"apply_branding: branded tree written to {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
