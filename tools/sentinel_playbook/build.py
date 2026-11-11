"""Build the Sentinel playbook page: one self-contained index.html.

Start, Discover, Plan, Prove, How others do it, Automate and Resources are real views (tools/sentinel_playbook/views).
Build, Sources and Content stay placeholders until the guide's content moves in."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .catalog import SOURCES, catalog_json
from .shell import Edition, render
from .views import Ctx, all_views, load_ctx
from .views.plan import EXAMPLE_VOLUMES, FAMILY_COLOURS
from .views.start import architecture_uri

HERE = Path(__file__).resolve().parent


def page_data(ctx: Ctx | None = None, edition: Edition | None = None) -> dict:
    ctx = ctx or load_ctx()
    data = {
        "CATALOG": catalog_json(SOURCES),
        "PRICES": json.loads((HERE / "prices.json").read_text(encoding="utf-8")),
        "PROOF": ctx.proof,
        "LANES": ctx.lanes,
        "EXAMPLE_VOLUMES": EXAMPLE_VOLUMES,
        "FAMILY_COLOURS": FAMILY_COLOURS,
    }
    if edition is not None and edition.report:
        data["REPORT"] = edition.report
    return data


def build(out_dir: Path, edition: Edition | None = None) -> Path:
    edition = edition or Edition("Public edition", None, None, True)
    ctx = load_ctx()
    out_dir.mkdir(parents=True, exist_ok=True)
    page = render(all_views(edition, ctx), edition, page_data(ctx, edition), cover_image=architecture_uri())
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
