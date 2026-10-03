"""Compare two compiled ARM templates ignoring Bicep's metadata._generator stamp."""
from __future__ import annotations
import copy, difflib, json, sys
from pathlib import Path

def _strip(doc: dict) -> dict:
    d = copy.deepcopy(doc)
    (d.get("metadata") or {}).pop("_generator", None)
    if d.get("metadata") == {}:
        d.pop("metadata")
    return d

def equal_ignoring_generator(a: dict, b: dict) -> bool:
    return _strip(a) == _strip(b)

def main(argv=None) -> int:
    old, new = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (argv or sys.argv[1:])[:2])
    if equal_ignoring_generator(old, new):
        print("identical ignoring metadata._generator"); return 0
    a, b = (json.dumps(_strip(x), indent=2, sort_keys=True).splitlines() for x in (old, new))
    sys.stdout.write("\n".join(difflib.unified_diff(a, b, "old", "new", lineterm="")) + "\n"); return 1

if __name__ == "__main__":
    sys.exit(main())
