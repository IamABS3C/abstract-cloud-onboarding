#!/usr/bin/env python3
"""Rebuild generators/_assets.json — the payload gen_site.py inlines.

This existed as a file with no generator, which meant the console could silently
serve template content older than templates/ on disk. That is exactly the failure
it caused: variables.tf gained discovery hints and the console kept rendering the
version without them, with nothing anywhere reporting a mismatch.

Run it before gen_site.py. `--check` exits 1 if the payload is stale, so CI can
catch the drift instead of a reader noticing it.

NEVER inline terraform state. `*.tfstate` holds real resource identifiers from a
real environment, and can hold secrets outright; the allowlist below is why it is
excluded, so keep it an allowlist and never turn it into a deny-list.
"""
import base64
import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TEXT_OK = {".bicep", ".json", ".sh", ".py", ".ps1", ".yaml", ".yml", ".tf"}
SKIP_NAMES = {".DS_Store"}
SKIP_PARTS = {".terraform", "__pycache__", ".git"}
MAX_TEXT = 400_000          # a single inlined file; the whole page must stay under 16MB


def _skip(p: pathlib.Path) -> bool:
    if p.name in SKIP_NAMES or p.name.startswith("._"):
        return True
    if any(part in SKIP_PARTS for part in p.parts):
        return True
    # belt and braces: state never gets inlined whatever its extension
    return ".tfstate" in p.name or p.name.endswith(".backup")


def _tracked(base):
    """Only files git tracks are inlined: a local parameter file or tfvars with real values
    sits untracked next to the templates and must never reach a published payload."""
    import subprocess
    out = subprocess.run(["git", "ls-files", "-z", "--", str(base)], cwd=ROOT, capture_output=True, check=True).stdout
    return {ROOT / f for f in out.decode().split("\0") if f}


def build_files():
    out = {}
    base = ROOT / "templates"
    tracked = _tracked(base)
    for p in sorted(base.rglob("*")):
        if not p.is_file() or _skip(p) or p.suffix not in TEXT_OK or p not in tracked or p.name.endswith(".tfvars"):
            continue
        try:
            t = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if len(t) > MAX_TEXT:
            print(f"  skip (too large, {len(t)}b): {p.relative_to(base)}")
            continue
        out[str(p.relative_to(base))] = t
    return out


def build_diagrams():
    out = {}
    d = ROOT / "assets/diagrams"
    if not d.is_dir():
        return out
    for p in sorted(d.glob("*.png")):
        out[p.stem] = "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode()
    return out


# The official Abstract mark, tracked, so a clean checkout builds the same site.
MARK = ROOT / "templates/gcp/terraform/brand/abstract-logo-mark.svg"


def main():
    prev_raw = None
    target = ROOT / "generators/_assets.json"
    if target.exists():
        prev_raw = target.read_text()
    prev = json.loads(prev_raw) if prev_raw else {}

    payload = {"files": build_files(),
               "diagrams": build_diagrams(),
               "mark": MARK.read_text(encoding="utf-8") if MARK.is_file() else ""}
    if not payload["mark"]:
        print(f"  WARNING: {MARK.relative_to(ROOT)} is missing — the header logo will be empty")

    raw = json.dumps(payload, sort_keys=True)
    if "--check" in sys.argv:
        same = prev_raw is not None and json.dumps(prev, sort_keys=True) == raw
        print("_assets.json is " + ("current" if same else "STALE — run gen_assets.py"))
        return 0 if same else 1

    target.write_text(json.dumps(payload))
    h = hashlib.sha256(raw.encode()).hexdigest()[:12]
    print(f"  wrote {target.relative_to(ROOT)}  files={len(payload['files'])} "
          f"diagrams={len(payload['diagrams'])} sha={h}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
