#!/usr/bin/env python3
"""Check that the branding patches are ready for a release build.

    python3 scripts/release_check.py [branding/patches [release]]

Exits 1 and lists the problems if any are found. Today the only check is for
placeholders (REPLACE_ME, e.g. the source-code URL on the About screen) that
must be filled in before shipping. It also scans release/ (version.json and
any other text file there). Task 11 runs this before release builds.
"""
from __future__ import annotations

import sys
from pathlib import Path

PLACEHOLDERS = ("REPLACE_ME",)


TEXT_SUFFIXES = {".json", ".txt", ".md", ".yaml", ".yml", ".env", ".properties", ""}


def _release_dir_problems(release_dir: Path) -> list[str]:
    release_dir = Path(release_dir)
    if not release_dir.is_dir():
        return [f"release directory not found: {release_dir}"]
    problems = []
    for f in sorted(p for p in release_dir.rglob("*") if p.is_file()):
        if f.suffix.lower() not in TEXT_SUFFIXES:
            continue
        rel = f"{release_dir.name}/{f.relative_to(release_dir).as_posix()}"
        for n, line in enumerate(f.read_text(errors="replace").splitlines(), 1):
            for ph in PLACEHOLDERS:
                if ph in line:
                    problems.append(f"{rel}:{n}: placeholder {ph}: {line.strip()}")
    return problems


def check_release_ready(patch_dir: Path, release_dir: Path | None = None) -> list[str]:
    """Return human-readable problems (empty list = ready).

    release_dir, if given, is scanned too (every line counts there)."""
    patch_dir = Path(patch_dir)
    if not patch_dir.is_dir():
        return [f"patch directory not found: {patch_dir}"]
    problems = []
    for patch in sorted(patch_dir.glob("*.patch")):
        for n, line in enumerate(patch.read_text(errors="replace").splitlines(), 1):
            # Only lines the patch adds end up in the app.
            if not line.startswith("+") or line.startswith("+++"):
                continue
            for ph in PLACEHOLDERS:
                if ph in line:
                    problems.append(f"{patch.name}:{n}: placeholder {ph}: {line[1:].strip()}")
    if release_dir is not None:
        problems += _release_dir_problems(release_dir)
    return problems


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    repo = Path(__file__).resolve().parents[1]
    patch_dir = Path(args[0]) if args else repo / "branding/patches"
    release_dir = Path(args[1]) if len(args) > 1 else (None if args else repo / "release")
    problems = check_release_ready(patch_dir, release_dir)
    for p in problems:
        print(p)
    print("release_check: " + ("NOT READY" if problems else "ready"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
