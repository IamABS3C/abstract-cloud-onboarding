#!/usr/bin/env python3
"""Render the official Abstract logo as coloured ASCII art for the abstract-sentinel banner.

  python tools/sentinel-solution/cli/banner/make_banner.py            write banner.json and preview.png beside this file
  python tools/sentinel-solution/cli/banner/make_banner.py --check    exit 1 when banner.json differs from what it renders

Needs rsvg-convert and Pillow, so it runs by hand when the logo changes; build_cli.py reads only banner.json (no image
library at build or run time). Sources are the official SVGs in tools/sentinel-solution/brand/assets, never redrawn:
official-mark.svg (the A) and abstract-logo-white.svg (the white lockup, whose mark is pink).

Each character cell is sampled 4 x 4 at a terminal cell's 1:2 aspect. A cell the logo covers less than 12% of is a space,
more than 82% is "#", and the rest take a character from where the ink sits in the cell: _ o (low), " ^ (high), / \
(diagonal), [ ] (one side), * % (spread). Each character carries the logo's own colour there, alpha-weighted.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parents[1] / "brand" / "assets"
BG = (6, 6, 8)
LAYOUTS = {   # layout: (source svg, width in columns)
    "B": ("official-mark.svg", 36),     # default: the A beside the text
    "C": ("official-mark.svg", 16),     # compact, under 90 columns
    "A": ("abstract-logo-white.svg", 104),   # the full lockup, 110 columns or wider
}


def raster(svg: Path, width: int) -> tuple[Image.Image, int, int]:
    with tempfile.TemporaryDirectory() as d:
        png = Path(d) / "x.png"
        subprocess.run(["rsvg-convert", "-w", str(width * 16), "-o", str(png), str(svg)], check=True)   # render large, then reduce
        im = Image.open(png).convert("RGBA")
        im.load()
    h = round(im.height * width / im.width * 0.5)   # a terminal cell is about twice as tall as it is wide
    return im.resize((width * 4, h * 4), Image.LANCZOS), width, h


def hexc(p) -> str:
    return "%02x%02x%02x" % p


def cells(sm: Image.Image, w: int, h: int) -> list[list]:
    px = sm.load()
    rows = []
    for cy in range(h):
        row = []
        for cx in range(w):
            cov = [[px[cx * 4 + i, cy * 4 + j][3] / 255 for i in range(4)] for j in range(4)]
            tot = sum(map(sum, cov)) / 16
            if tot < 0.12:
                row.append([" ", None])
                continue
            r = g = b = a = 0
            for j in range(4):
                for i in range(4):
                    q = px[cx * 4 + i, cy * 4 + j]
                    r += q[0] * q[3]; g += q[1] * q[3]; b += q[2] * q[3]; a += q[3]
            col = hexc((r // a, g // a, b // a))
            if tot > 0.82:
                ch = "#"
            else:
                top = sum(cov[0]) + sum(cov[1]); bot = sum(cov[2]) + sum(cov[3])
                lef = sum(cov[j][0] + cov[j][1] for j in range(4)); rig = sum(cov[j][2] + cov[j][3] for j in range(4))
                tl = cov[0][0] + cov[0][1] + cov[1][0]; br = cov[3][3] + cov[3][2] + cov[2][3]
                tr = cov[0][3] + cov[0][2] + cov[1][3]; bl = cov[3][0] + cov[3][1] + cov[2][0]
                if bot > top * 2.2:
                    ch = "_" if tot < 0.35 else "o"
                elif top > bot * 2.2:
                    ch = '"' if tot < 0.35 else "^"
                elif (tr + bl) > (tl + br) * 1.6:
                    ch = "/"
                elif (tl + br) > (tr + bl) * 1.6:
                    ch = "\\"
                elif lef > rig * 2:
                    ch = "["
                elif rig > lef * 2:
                    ch = "]"
                else:
                    ch = "*" if tot < 0.5 else "%"
            row.append([ch, col])
        while row and row[-1][0] == " ":
            row.pop()
        rows.append(row)
    while rows and not rows[0]:
        rows.pop(0)
    while rows and not rows[-1]:
        rows.pop()
    return rows


def render() -> dict:
    out = {"generated_by": "tools/sentinel-solution/cli/banner/make_banner.py", "background": hexc(BG), "sources": {}, "layouts": {}}
    for k, (svg, w) in LAYOUTS.items():
        p = ASSETS / svg
        out["sources"][svg] = hashlib.sha256(p.read_bytes()).hexdigest()
        rows = cells(*raster(p, w))
        out["layouts"][k] = {"source": svg, "columns": max(len(r) for r in rows), "rows": rows}
    return out


def preview(data: dict, path: Path) -> None:
    from PIL import ImageDraw, ImageFont
    font = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 14) if Path("/System/Library/Fonts/Menlo.ttc").exists() else ImageFont.load_default()
    cw, ch, pad = 8.5, 17, 16
    blocks = list(data["layouts"].values())
    W = int(max(v["columns"] for v in blocks) * cw) + 2 * pad
    H = sum(len(v["rows"]) * ch + pad for v in blocks) + pad
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    y = pad
    for v in blocks:
        for row in v["rows"]:
            for c, (chr_, fg) in enumerate(row):
                if fg:
                    d.text((pad + c * cw, y), chr_, font=font, fill=tuple(int(fg[i:i + 2], 16) for i in (0, 2, 4)))
            y += ch
        y += pad
    img.save(path)


def main(argv: list[str]) -> int:
    data = render()
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    target = HERE / "banner.json"
    if "--check" in argv:
        if target.read_text() != text:
            print("banner.json is out of date: run python tools/sentinel-solution/cli/banner/make_banner.py")
            return 1
        return 0
    target.write_text(text)
    preview(data, HERE / "preview.png")
    for k, v in data["layouts"].items():
        print(f"{k}: {v['columns']} columns x {len(v['rows'])} rows from {v['source']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
