"""Build the Sentinel playbook page: one self-contained index.html.

Every tab is a real view (tools/sentinel_playbook/views). Build, Sources, Content and Discover's steps come from the committed
guide snapshot (guide_parts.json); `--refresh-guide` re-reads the guide folder (GUIDE_DIR) and rewrites it. The page is index.html plus
shots/ and files/ (and diagrams/, when the guide snapshot has any) copied next to it.

The page source is public, so it carries only a projection of proof.json and prices.json (public_proof, public_prices): the
numbers the page shows, never a run id, an evidence path or an internal note.

The released PDF (files/Abstract-Sentinel-Playbook.pdf) is printed from a served build by
`python -m tools.sentinel_playbook.print_pdf`, which builds, serves, prints with Chrome and checks the PDF's links."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import zipfile
from pathlib import Path

from .catalog import SOURCES, catalog_json
from .shell import Edition, render
from .views import Ctx, all_views, load_ctx
from .views.plan import EXAMPLE_VOLUMES, FAMILY_COLOURS
from .views.start import architecture_uri

HERE = Path(__file__).resolve().parent
ASSET_DIRS = ("shots", "diagrams", "files")


# What ui.js reads from a proof.json source entry: the numbers on the card's proof line. `measured_on` names what the lab
# sent when the source is a schema rather than one product (user changes: Oracle Cloud IAM).
PUBLIC_PROOF_KEYS = ("table", "rows_sent", "rows_landed", "refused", "measured_on", "rest_to", "basis")


def public_proof(proof: dict) -> dict:
    """The part of proof.json the page needs, and nothing else: no run ids, evidence paths or notes, and no facts (the views
    render those server-side). A note on a source only says why some rows went elsewhere; the page reads that as a flag."""
    out = {}
    for sid, src in (proof.get("sources") or {}).items():
        entry = {k: src[k] for k in PUBLIC_PROOF_KEYS if k in src}
        # Flag "the rest landed in the Abstract table" only for a shortfall with no named table whose evidence says so.
        if src["rows_landed"] < src["rows_sent"] and not src.get("rest_to") and "AbstractEventLogs_CL" in (src.get("note") or ""):
            entry["rest_to_abstract"] = True
        out[sid] = entry
    return {"sources": out}


def public_prices(prices: dict) -> dict:
    """prices.json with a neutral source line: where the prices were read, never the internal file they were copied from."""
    out = {k: v for k, v in prices.items() if k not in ("source",)}
    out["source"] = f"Azure retail prices API, {prices.get('region', '')}, retrieved {str(prices.get('retrieved_utc', ''))[:10]}"
    return out


def page_data(ctx: Ctx | None = None, edition: Edition | None = None) -> dict:
    ctx = ctx or load_ctx()
    data = {
        "CATALOG": catalog_json(SOURCES),
        "PRICES": public_prices(json.loads((HERE / "prices.json").read_text(encoding="utf-8"))),
        "PROOF": public_proof(ctx.proof),
        "LANES": ctx.lanes,
        "EXAMPLE_VOLUMES": EXAMPLE_VOLUMES,
        "FAMILY_COLOURS": FAMILY_COLOURS,
        "WIZARD": ctx.wizard,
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
        if (HERE / sub).is_dir():  # git tracks no empty folder: a fresh checkout has no diagrams/
            shutil.copytree(HERE / sub, out_dir / sub, dirs_exist_ok=True)
    write_manual_downloads(out_dir)
    return target


def write_manual_downloads(out_dir: Path) -> list[str]:
    """The files the Settings tab's manual steps load, generated from the template, plus one zip of them all."""
    from .manual_steps import build_downloads
    from .views.setup import DOWNLOAD_DIR, DOWNLOAD_ZIP
    folder = out_dir / DOWNLOAD_DIR
    names = build_downloads(folder)
    zpath = out_dir / DOWNLOAD_ZIP
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for n in sorted(names):
            info = zipfile.ZipInfo(f"abstract-manual/{n}", date_time=(2026, 1, 1, 0, 0, 0))  # fixed time: the zip is reproducible
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, (folder / n).read_bytes())
    return names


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
