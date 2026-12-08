#!/usr/bin/env python3
"""The snapshot of Abstract's integration list in source-coverage.json (abstract_index.names), kept apart from
source_coverage.py because only a maintainer runs it: the installer ships source_coverage.py and a trimmed
source-coverage.json, never this.

    python3 index_snapshot.py --refresh-index "<path>/INTEGRATION-INDEX.md"   # rewrite the snapshot of integration names
    python3 index_snapshot.py --check-index "<path>/INTEGRATION-INDEX.md"     # exit 1 when the snapshot is stale
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import source_coverage as sc  # noqa: E402


def parse_index(md: str) -> list[str]:
    """The integration names in the 'source integrations' table of INTEGRATION-INDEX.md."""
    m = re.search(r"^## source integrations.*?$(.*?)(?=^## |\Z)", md, re.S | re.M)
    if not m:
        raise ValueError("INTEGRATION-INDEX.md has no 'source integrations' section")
    return [n.strip() for n in re.findall(r"^\|\s*\*\*(.+?)\*\*\s*\|", m.group(1), re.M)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh-index", type=Path)
    ap.add_argument("--check-index", type=Path)
    a = ap.parse_args()
    if a.refresh_index:
        sc.DATA["abstract_index"]["names"] = sorted(parse_index(a.refresh_index.read_text()))
        sc.DATA["abstract_index"]["retrieved"] = dt.date.today().isoformat()
        sc.DATA_FILE.write_text(json.dumps(sc.DATA, indent=1) + "\n")
        print(f"{len(sc.DATA['abstract_index']['names'])} source integrations")
    if a.check_index:
        now = sorted(parse_index(a.check_index.read_text()))
        if now != sorted(sc.DATA["abstract_index"]["names"]):
            sys.exit(f"stale: {len(set(now) ^ set(sc.DATA['abstract_index']['names']))} names differ; run --refresh-index")
        print("index snapshot current")


if __name__ == "__main__":
    main()
