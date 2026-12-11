#!/usr/bin/env python3
"""Write dist/version.json (what the app's update check reads) from a pubspec.

    python3 scripts/write_version_json.py build/pubspec.yaml dist/version.json [--apk-url URL]

version/build come from the pubspec's `version: X.Y.Z+N`. The output has the
same shape as release/version.json: {"version", "build", "apk_url"}.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

DEFAULT_APK_URL = "https://github.com/HarrisHakeem/soulflix-app/releases/latest/download/soulflix.apk"
_VERSION = re.compile(r"^version:\s*(\d+\.\d+\.\d+)\+(\d+)\s*$", re.M)


def read_version(pubspec: Path) -> tuple[str, int]:
    m = _VERSION.search(Path(pubspec).read_text(encoding="utf-8"))
    if not m:
        raise ValueError(f"{pubspec}: no 'version: X.Y.Z+N' line")
    return m.group(1), int(m.group(2))


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    apk_url = DEFAULT_APK_URL
    if "--apk-url" in args:
        i = args.index("--apk-url")
        if i + 1 >= len(args):
            print("--apk-url needs a value", file=sys.stderr)
            return 2
        apk_url = args[i + 1]
        del args[i:i + 2]
    if len(args) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    pubspec, out = Path(args[0]), Path(args[1])
    if not apk_url.startswith("https://"):
        print(f"apk_url must be https: {apk_url}", file=sys.stderr)
        return 1
    try:
        version, build = read_version(pubspec)
    except (OSError, ValueError) as e:
        print(f"write_version_json: {e}", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"version": version, "build": build, "apk_url": apk_url},
                              separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"wrote {out}: {version}+{build}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
