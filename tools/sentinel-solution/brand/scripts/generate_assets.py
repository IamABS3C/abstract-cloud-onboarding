#!/usr/bin/env python3
"""Generate the brand assets from the official Abstract Security logo SVGs. Never redraws.

mark.svg is the official mark with its gradient id changed to a UUID (Microsoft's Logos checklist) and its path
coordinates rounded only as far as needed to reach 5,000 bytes. Command order, path order and every fill are unchanged.
Everything else is rendered from mark.svg or copied byte for byte.

Run: python3 scripts/generate_assets.py [--source DIR]    needs rsvg-convert and Pillow for the PNGs.
The source defaults to assets/ (official-mark.svg is the official abstract-logo-mark.svg, vendored byte for byte);
--source can point at the official logo folder instead. tests/test_brand_assets.py checks the output.
"""
import argparse
import pathlib
import re
import shutil
import subprocess
import sys
import uuid

HERE = pathlib.Path(__file__).resolve().parents[1]
ASSETS = HERE / "assets"
DEFAULT_SOURCE = HERE / "assets"   # official-mark.svg and the two lockups, vendored byte for byte
LIMIT = 5000                     # bytes. Microsoft's Logos checklist says "<= 5 KB"; 5,000 is the strict reading.
GRAD_ID = uuid.uuid5(uuid.NAMESPACE_URL, "abstract-mark-gradient")
BG = "#060608"                  # official near-black, for the one surface that needs a solid background
PNGS = [("partner-large-300.png", 300, None), ("partner-medium-90.png", 90, None), ("partner-small-48.png", 48, None),
        ("integration-icon-300.png", 300, None), ("entra-app-215.png", 215, BG)]


def round_path(d, places):
    def fix(m):
        v = round(float(m.group(0)), places)
        s = f"{v:.{places}f}".rstrip("0").rstrip(".")
        return "0" if s in ("", "-0") else s
    return re.sub(r"-?\d+\.\d+|-?\d+", fix, d)


def minify(svg, places):
    svg = re.sub(r"\s*\n\s*", "", svg)
    svg = svg.replace('id="abm-grad"', f'id="{GRAD_ID}"').replace('url(#abm-grad)', f'url(#{GRAD_ID})')
    return re.sub(r' d="([^"]+)"', lambda m: f' d="{round_path(m.group(1), places)}"', svg)


def render(svg_path, out, size, bg):
    inner = int(size * 0.88)     # clear space around the mark, so it is not cut against the tile edge
    args = ["rsvg-convert", "-w", str(inner), "-h", str(inner), "--keep-aspect-ratio", "-o", str(out)]
    if bg:
        args += ["--background-color", bg]
    subprocess.run(args + [str(svg_path)], check=True)


def square(path, size, bg):
    """Centre the mark on a square canvas: the official mark is 1.13:1 and a stretched logo is what Microsoft forbids."""
    from PIL import Image
    src = Image.open(path).convert("RGBA")
    canvas = Image.new("RGBA", (size, size), bg if bg else (0, 0, 0, 0))
    canvas.alpha_composite(src, ((size - src.width) // 2, (size - src.height) // 2))
    canvas.save(path, optimize=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=str(DEFAULT_SOURCE))
    a = ap.parse_args()
    src = pathlib.Path(a.source)
    ASSETS.mkdir(exist_ok=True)
    official = ((src / "official-mark.svg") if (src / "official-mark.svg").is_file() else (src / "abstract-logo-mark.svg")).read_text()
    for places in (4, 3, 2, 1):
        svg = minify(official, places)
        if len(svg.encode()) <= LIMIT:
            break
    else:
        sys.exit("cannot reach the byte limit without visible change; stopped rather than altering the mark further")
    out = ASSETS / "mark.svg"
    out.write_text(svg)
    print(f"mark.svg  {len(svg.encode())} bytes, path coordinates rounded to {places} decimal places (official: {len(official.encode())} bytes)")
    for name, size, bg in PNGS:
        p = ASSETS / name
        render(out, p, size, bg)
        square(p, size, bg)
        print(f"{name}  {p.stat().st_size} bytes")
    for lockup in ("abstract-logo-black.svg", "abstract-logo-white.svg"):
        if (src / lockup).resolve() != (ASSETS / lockup).resolve():
            shutil.copyfile(src / lockup, ASSETS / lockup)
        print(f"{lockup} copied byte for byte")


if __name__ == "__main__":
    main()
