"""Build the Sentinel playbook page: one self-contained index.html.

Every tab is a real view (tools/sentinel_playbook/views). Build, Sources, Content and Discover's steps come from the committed
guide snapshot (guide_parts.json); `--refresh-guide` re-reads the guide folder (GUIDE_DIR) and rewrites it. The page is index.html plus
shots/, diagrams/ and files/ copied next to it."""
from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path

from .catalog import SOURCES, catalog_json
from .shell import Edition, render
from .views import Ctx, all_views, load_ctx
from .views.plan import EXAMPLE_VOLUMES, FAMILY_COLOURS
from .views.start import architecture_uri

HERE = Path(__file__).resolve().parent
ASSET_DIRS = ("shots", "diagrams", "files")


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
    for sub in ASSET_DIRS:  # the guide's screenshots, diagrams and download files, referenced relatively by the page
        shutil.copytree(HERE / sub, out_dir / sub, dirs_exist_ok=True)
    return target


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True, help="directory to write index.html into")
    ap.add_argument("--refresh-guide", action="store_true",
                    help="first re-read the guide folder (env GUIDE_DIR) and rewrite guide_parts.json, shots/, diagrams/ and files/")
    args = ap.parse_args(argv)
    if args.refresh_guide:
        from .guide_bridge import DEFAULT_GUIDE_DIR, refresh

        refresh(Path(os.environ.get("GUIDE_DIR", DEFAULT_GUIDE_DIR)))
    print(build(Path(args.out)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
