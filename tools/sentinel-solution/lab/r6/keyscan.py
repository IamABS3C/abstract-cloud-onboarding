#!/usr/bin/env python3
"""Scan files for the lab's Abstract API keys before a commit.

  python3 tools/sentinel-solution/lab/r6/keyscan.py <dir> [<dir> ...]

Each key is read from the macOS keychain (service abstract-integrations-lab) inside this process and never printed.
The accounts are KEYSCAN_ACCOUNTS (comma separated) or the two lab tenants by default. Every listed key must load: a
scan that silently ran without one of its keys reported "hits 0" in round 6 while it could not have found that key, so a
key that cannot be loaded now stops the scan with exit 2 instead of a clean result.

Exit 0: no hit. Exit 1: a key, or a bearer token, is in a file. Exit 2: a key could not be loaded, so nothing is claimed.
"""
import os
import pathlib
import re
import subprocess
import sys

SERVICE = "abstract-integrations-lab"
DEFAULT_ACCOUNTS = ("profile:acme:api_key", "profile:QA:api_key")
BEARER = re.compile(r"(?i)bearer\s+eyJ[A-Za-z0-9_-]{20,}")


def load(account: str) -> str:
    try:   # no macOS keychain (a Linux CI runner): the key cannot be loaded, so the scan must not report clean
        r = subprocess.run(["security", "find-generic-password", "-s", SERVICE, "-a", account, "-w"], capture_output=True, text=True)
    except FileNotFoundError:
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def main(roots: list[str]) -> int:
    accounts = [a for a in os.environ.get("KEYSCAN_ACCOUNTS", ",".join(DEFAULT_ACCOUNTS)).split(",") if a]
    keys = {a: load(a) for a in accounts}
    missing = [a for a, k in keys.items() if len(k) < 20]
    if missing:
        print(f"keyscan: could not load {len(missing)} of {len(keys)} keys ({', '.join(missing)}); refusing to report clean")
        return 2
    hits = files = 0
    for root in roots:
        for p in pathlib.Path(root).rglob("*"):
            if not p.is_file():
                continue
            try:
                t = p.read_text(errors="ignore")
            except OSError:
                continue
            files += 1
            for a, k in keys.items():
                if k in t or k[:20] in t:
                    print("HIT", a, p)
                    hits += 1
            if BEARER.search(t):
                print("BEARER-SHAPE", p)
                hits += 1
    print(f"scanned {files} files, keys loaded {len(keys)}/{len(keys)}, hits {hits}")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
