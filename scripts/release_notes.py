#!/usr/bin/env python3
"""Extract one version section from CHANGELOG.md for a GitHub Release body."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


class MissingSection(ValueError):
    pass


def extract(text: str, version: str) -> str:
    wanted = str(version or "").strip().lstrip("vV")
    if not wanted:
        raise MissingSection("缺少版本号")
    heading = re.compile(rf"^##\s+\[{re.escape(wanted)}\][^\n]*$", re.MULTILINE)
    match = heading.search(text)
    if match is None:
        raise MissingSection(f"CHANGELOG.md 没有 {wanted} 的条目")
    start = match.end()
    following = re.search(r"^##\s+\[", text[start:], re.MULTILINE)
    end = start + following.start() if following else len(text)
    body = text[start:end].strip()
    if not body:
        raise MissingSection(f"CHANGELOG.md 的 {wanted} 条目为空")
    return body + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("version")
    parser.add_argument("changelog", nargs="?", default="CHANGELOG.md")
    args = parser.parse_args()
    try:
        body = extract(Path(args.changelog).read_text(encoding="utf-8"), args.version)
    except (OSError, MissingSection) as exc:
        print(f"release_notes: {exc}", file=sys.stderr)
        return 1
    sys.stdout.write(body)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
