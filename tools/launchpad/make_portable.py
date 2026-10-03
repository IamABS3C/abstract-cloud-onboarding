#!/usr/bin/env python3
"""Build the portable single-file distribution of Abstract AWS Launchpad.

    python3 make_portable.py            → dist/abstract-launchpad.pyz  (+ .sha256)

The .pyz is a Python zipapp: one file, runs anywhere Python 3.8+ exists:
    python3 abstract-launchpad.pyz
No install, no pip, no venv. Assets (SPA, logos, content packs) are embedded
via a generated `launchpad_assets` module so `read_asset()` finds them inside
the archive.
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import zipapp

HERE = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.join(HERE, "dist")
def static_assets():
    """EVERY file under static/, discovered rather than listed.

    The list used to be hardcoded, so static/index-light.html and the black logo were
    added to the repo and silently left out of the zipapp — the shared build then served
    a 500 for the light page and a broken logo in light mode, while running perfectly
    from the source directory. A file that exists but is not shipped is the worst kind
    of packaging bug: it cannot be reproduced where it was written.
    """
    out = []
    root_dir = os.path.join(HERE, "static")
    for root, _, files in os.walk(root_dir):
        for f in sorted(files):
            if f.startswith("."):
                continue
            out.append(os.path.relpath(os.path.join(root, f), HERE).replace(os.sep, "/"))
    return sorted(out)

def data_assets():
    """Every JSON under data/, including nested dirs like data/runbooks/."""
    out = []
    for root, _, files in os.walk(os.path.join(HERE, "data")):
        for f in files:
            if f.endswith(".json"):
                rel = os.path.relpath(os.path.join(root, f), HERE)
                out.append(rel.replace(os.sep, "/"))
    return sorted(out)

def main():
    os.makedirs(DIST, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(os.path.join(HERE, "launchpad.py"), os.path.join(tmp, "launchpad.py"))
        # embed assets as a package with get_data-compatible resources
        pkg = os.path.join(tmp, "launchpad_assets")
        os.makedirs(pkg)
        with open(os.path.join(pkg, "__init__.py"), "w") as f:
            f.write("")
        assets = static_assets() + data_assets()
        # A zipapp resource name cannot contain "/", so nested paths are flattened —
        # which means two different source paths can land on the same embedded name
        # (data/runbooks/x.json and data/runbooks__x.json both -> data__runbooks__x.json).
        # shutil.copy would silently overwrite one with the other and the manifest would
        # list two entries pointing at one blob: a runbook serving another file's body,
        # visible only in the .pyz. Detect it and fail the build instead.
        flat = {}
        for rel in assets:
            src = os.path.join(HERE, rel)
            if not os.path.isfile(src):
                print(f"  ! missing {rel} — skipped")
                continue
            name = rel.replace("/", "__")
            if name in flat:
                raise SystemExit(
                    f"  ✗ asset name collision: {flat[name]!r} and {rel!r} both flatten to "
                    f"{name!r}. Rename one — a '__' in a filename is indistinguishable from "
                    f"a directory separator once embedded.")
            flat[name] = rel
            shutil.copy(src, os.path.join(pkg, name))
        # manifest so the zipapp knows which data files exist without a filesystem walk
        with open(os.path.join(pkg, "manifest.json"), "w") as f:
            json.dump({"data": [a for a in assets if a.startswith("data/")]}, f)
        print(f"  embedded {len(assets)} asset(s): "
              + ", ".join(a for a in assets if a.startswith("data/")))
        with open(os.path.join(tmp, "__main__.py"), "w") as f:
            f.write("import launchpad, sys\nsys.exit(launchpad.main())\n")
        # Leak gate: the pyz ships to customers, and a customer name or another
        # tenant's account id inside it is a disclosure, not a bug. This exact
        # failure shipped once (tenant→account mappings in api-contract.json).
        FORBIDDEN = ["Sequoia", "sequoia", "Caesars", "caesars", "Yum", "OneMain",
                     "027053844615", "489287384955", "442767638729",
                     "471112964660", "710271909689", "866443111155", "c-5bmo3sME"]
        for root, _dirs, files in os.walk(tmp):
            for n in files:
                fp = os.path.join(root, n)
                try:
                    text = open(fp, "rb").read().decode("utf-8", "ignore")
                except OSError:
                    continue
                hits = [w for w in FORBIDDEN if w in text]
                if hits:
                    raise SystemExit(f"  ✗ LEAK GATE: {os.path.relpath(fp, tmp)} contains "
                                     f"{hits} — scrub before building.")
        print("  leak gate: no customer identifiers in the payload")
        # Reproducible build. zipapp stamps each entry with its file mtime, and
        # shutil.copy does not preserve mtimes — so every build produced a different
        # archive for byte-identical content, and the tracked .sha256 changed on every
        # run of the gate. That churn trains you to ignore a diff that would otherwise
        # tell you the shipped artifact really had changed.
        stamp = int(os.environ.get("SOURCE_DATE_EPOCH", "1577836800"))   # 2020-01-01Z
        for root, dirs, files in os.walk(tmp):
            for n in list(dirs) + list(files):
                os.utime(os.path.join(root, n), (stamp, stamp))
        out = os.path.join(DIST, "abstract-launchpad.pyz")
        zipapp.create_archive(tmp, out, interpreter="/usr/bin/env python3")
    sha = hashlib.sha256(open(out, "rb").read()).hexdigest()
    with open(out + ".sha256", "w") as f:
        f.write(f"{sha}  abstract-launchpad.pyz\n")
    print(f"  ✓ {out}  ({os.path.getsize(out)//1024} KB)\n  ✓ sha256 {sha[:16]}…")
    print("  run:  python3 dist/abstract-launchpad.pyz")

if __name__ == "__main__":
    sys.exit(main())
