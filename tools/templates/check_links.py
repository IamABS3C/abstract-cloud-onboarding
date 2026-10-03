#!/usr/bin/env python3
"""Fail if any relative link or image in an exported repo points at a file that is not there.

  python -m tools.templates.check_links <exported-repo-dir> [...]

Checks Markdown links, images and <img src> in every .md file. Links inside `code spans`,
absolute URLs, anchors and template placeholders are skipped. Run it on the export output,
not the master: the export moves folders, so a link can be right in one and wrong in the other.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

LINK = re.compile(r'(?:\]\(|src=")([^)"#\s]+)')
CODE = re.compile(r"`[^`\n]*`")
SKIP = re.compile(r"^(https?:|mailto:|data:|#|\{)")


def broken(root: Path) -> tuple[int, list[str]]:
    checked, bad = 0, []
    for md in sorted(root.rglob("*.md")):
        if ".git" in md.parts:
            continue
        text = CODE.sub("", md.read_text(encoding="utf-8", errors="replace"))
        for m in LINK.finditer(text):
            target = m.group(1)
            if SKIP.match(target):
                continue
            checked += 1
            if not (md.parent / target).resolve().exists():
                bad.append(f"{md.relative_to(root)} -> {target}")
    return checked, bad


def main() -> int:
    failed = False
    for arg in sys.argv[1:]:
        checked, bad = broken(Path(arg))
        print(f"{arg}: {checked} relative links, {len(bad)} broken")
        for b in bad:
            print(f"  BROKEN {b}")
        failed |= bool(bad)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
