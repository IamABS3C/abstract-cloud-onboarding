"""Compare two compiled ARM templates ignoring Bicep's metadata._generator stamps: the top-level one
and the one inside every nested module template (resources[].properties.template), so the same
Bicep compiled by two Bicep versions compares equal."""
from __future__ import annotations
import copy, difflib, json, sys
from pathlib import Path

USAGE = "usage: python -m tools.templates.armdiff <old.json> <new.json>"


def _strip_template(t: object) -> None:
    if not isinstance(t, dict):
        return
    meta = t.get("metadata")
    if isinstance(meta, dict):
        meta.pop("_generator", None)
        if meta == {}:
            t.pop("metadata")
    _strip_nested(t.get("resources"))


def _strip_nested(node: object) -> None:
    """Strip the stamp of every nested template below node (a resources list, or a dict in one)."""
    if isinstance(node, list):
        for v in node:
            _strip_nested(v)
    elif isinstance(node, dict):
        for k, v in node.items():
            if k == "template" and isinstance(v, dict):
                _strip_template(v)
            else:
                _strip_nested(v)


def _strip(doc: dict) -> dict:
    d = copy.deepcopy(doc)
    _strip_template(d)
    return d


def equal_ignoring_generator(a: dict, b: dict) -> bool:
    return _strip(a) == _strip(b)


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print(USAGE, file=sys.stderr); return 2
    docs = []
    for p in args:
        try:
            docs.append(json.loads(Path(p).read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError) as e:
            print(f"armdiff: cannot read {p}: {e}\n{USAGE}", file=sys.stderr); return 2
    old, new = docs
    if equal_ignoring_generator(old, new):
        print("identical ignoring metadata._generator"); return 0
    a, b = (json.dumps(_strip(x), indent=2, sort_keys=True).splitlines() for x in (old, new))
    sys.stdout.write("\n".join(difflib.unified_diff(a, b, "old", "new", lineterm="")) + "\n"); return 1


if __name__ == "__main__":
    sys.exit(main())
