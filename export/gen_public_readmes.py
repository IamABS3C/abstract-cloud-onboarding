#!/usr/bin/env python3
"""Write export/public-README.md. Every cloud's templates are now published from templates/<cloud>/
by `python -m tools.templates publish`, whose mirror README is generated there, so this file keeps
only the one-paragraph README the legacy all-clouds exporter installs.

  python3 export/gen_public_readmes.py          # writes export/public-README.md
  python3 export/gen_public_readmes.py --check  # exits 1 if the committed README is stale
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT = ("# Abstract Cloud Templates\n\n"
        "Every template is published from `templates/<cloud>/` by `python -m tools.templates publish`.\n")


def main() -> int:
    target = ROOT / "export" / "public-README.md"
    if "--check" in sys.argv:
        if not target.is_file() or target.read_text(encoding="utf-8") != TEXT:
            print("stale: export/public-README.md", file=sys.stderr)
            return 1
        return 0
    target.write_text(TEXT, encoding="utf-8")
    print("wrote export/public-README.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
