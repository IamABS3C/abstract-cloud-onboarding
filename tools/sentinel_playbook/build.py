"""Build the Sentinel playbook page. Later tasks replace the placeholder views."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .catalog import SOURCES, catalog_json
from .shell import TABS, Edition, View, render


def placeholder_views() -> list[View]:
    views = []
    for tab_id, label, colour in TABS:
        if tab_id == "start":
            title = 'Others ship data.<br>We make Sentinel <span class="bar">work.</span>'
            body = ('<section class="blk"><div class="wrap"><svg viewBox="0 0 169 150" width="120" aria-hidden="true">'
                    "@@MARK@@</svg></div></section>")
        else:
            title = f'{label} <span class="bar">placeholder</span>'
            body = '<section class="blk"><div class="wrap"><p class="lead">Content arrives in a later task.</p></div></section>'
        views.append(View(tab_id, label, colour, f"{label}", title, "Placeholder view.", [], body))
    return views


HERE = Path(__file__).resolve().parent


def page_data() -> dict:
    return {
        "CATALOG": catalog_json(SOURCES),
        "PRICES": json.loads((HERE / "prices.json").read_text(encoding="utf-8")),
        "PROOF": json.loads((HERE / "proof.json").read_text(encoding="utf-8")),
    }


def build(out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    page = render(placeholder_views(), Edition("Public edition", None, None, True), page_data())
    target = out_dir / "index.html"
    target.write_text(page, encoding="utf-8")
    return target


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True, help="directory to write index.html into")
    args = ap.parse_args(argv)
    print(build(Path(args.out)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
