#!/usr/bin/env python3
"""Check that the branding patches are ready for a release build.

    python3 scripts/release_check.py [branding/patches]

Exits 1 and lists the problems if any are found. Today the only check is for
placeholders (REPLACE_ME, e.g. the source-code URL on the About screen) that
must be filled in before shipping. Task 11 runs this before release builds.
"""
from __future__ import annotations

import sys
from pathlib import Path

PLACEHOLDERS = ("REPLACE_ME",)


def check_release_ready(patch_dir: Path) -> list[str]:
    """Return human-readable problems (empty list = ready)."""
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
    return problems


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    patch_dir = Path(args[0]) if args else Path(__file__).resolve().parents[1] / "branding/patches"
    problems = check_release_ready(patch_dir)
    for p in problems:
        print(p)
    print("release_check: " + ("NOT READY" if problems else "ready"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
