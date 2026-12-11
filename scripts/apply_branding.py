#!/usr/bin/env python3
"""Build a branded SOULFLIX tree from the pinned Moonfin-Core upstream.

Steps: fresh copy of upstream into `out` (without .git), check every path in
branding/upstream-map.yaml exists, apply branding/patches/NN-*.patch in sorted
order with `git apply --3way`, copy generated image assets over upstream's
per branding/assets-map.yaml, copy branding/tests/* into out/test/, and write
out/.soulflix.env from the private env file. The server URL is only ever
written to out/ (which lives under the gitignored build/).
"""
from __future__ import annotations

import argparse
import os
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
