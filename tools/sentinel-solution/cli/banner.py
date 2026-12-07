"""The abstract-sentinel banner: ASCII art drawn from the official logo SVGs (brand/assets/, the official files, unchanged), each character carrying the logo's colour at that spot.

Pure Python and deterministic, so build_cli.py --check gives the same bytes on every machine: the SVG paths (absolute
M, L, H, V, C and Z, the only commands the two logos use) are flattened and filled with the nonzero rule on an 8 by 8
sample grid per character cell; a cell's character comes from where in the cell the logo covers (the character set
# % o _ ^ / \\ [ ] " *), its colour from the average of the covered samples (the mark's gradient is sampled per point).

  python tools/sentinel-solution/cli/banner.py           print the three layouts in colour
"""
from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

BRAND = Path(__file__).resolve().parent.parent / "brand" / "assets"   # the official logo files, unchanged
MARK = BRAND / "official-mark.svg"
LOCKUP = BRAND / "abstract-logo-white.svg"
NS = "{http://www.w3.org/2000/svg}"
SUB = 8          # samples per cell side
ASPECT = 0.5     # a terminal cell is about twice as tall as it is wide
PALETTE_KEYS = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    if c.lower() == "white":
        return (255, 255, 255)
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


def _numbers(text: str) -> list[float]:
    return [float(x) for x in re.findall(r"-?\d*\.?\d+(?:e-?\d+)?", text)]


def path_polygons(d: str) -> list[list[tuple[float, float]]]:
    """Absolute M L H V C Z into closed polygons, each cubic flattened into 16 segments."""
    polys, cur, x, y = [], [], 0.0, 0.0
    for cmd, args in re.findall(r"([MLHVCZmlhvcz])([^MLHVCZmlhvcz]*)", d):
        n = _numbers(args)
        if cmd.islower():
            raise ValueError(f"relative path command {cmd} is not used by the logos")
        if cmd == "M":
            if cur:
                polys.append(cur)
            x, y = n[0], n[1]
            cur = [(x, y)]
            for i in range(2, len(n), 2):
                x, y = n[i], n[i + 1]
                cur.append((x, y))
        elif cmd == "L":
            for i in range(0, len(n), 2):
                x, y = n[i], n[i + 1]
                cur.append((x, y))
        elif cmd == "H":
            for v in n:
                x = v
                cur.append((x, y))
        elif cmd == "V":
            for v in n:
                y = v
                cur.append((x, y))
        elif cmd == "C":
            for i in range(0, len(n), 6):
                x1, y1, x2, y2, x3, y3 = n[i:i + 6]
                x0, y0 = x, y
                for k in range(1, 17):
                    t = k / 16
                    u = 1 - t
                    cur.append((u ** 3 * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t ** 3 * x3,
                                u ** 3 * y0 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t ** 3 * y3))
                x, y = x3, y3
        elif cmd == "Z":
            if cur:
                polys.append(cur)
            cur = []
    if cur:
        polys.append(cur)
    return polys


def load(svg: Path):
    """(width, height, shapes): shapes in paint order, each (polygons, fill) where fill is an RGB or a gradient."""
    root = ET.parse(svg).getroot()
    vb = [float(v) for v in root.get("viewBox").split()]
    grads = {}
    for g in root.iter(f"{NS}linearGradient"):
        stops = [(float(s.get("offset", "0")), _hex(s.get("stop-color"))) for s in g.iter(f"{NS}stop")]
        grads[g.get("id")] = (float(g.get("x1")), float(g.get("y1")), float(g.get("x2")), float(g.get("y2")), stops)
    shapes = []

    def walk(node, inside_defs=False):
        for child in node:
            tag = child.tag.replace(NS, "")
            if tag in ("defs", "mask", "clipPath"):
                continue   # the logos' mask and clip are the full view box
            if tag == "g":
                walk(child)
            elif tag == "path":
                fill = child.get("fill", "#000000")
                if fill.startswith("url(#"):
                    fill = grads[fill[5:-1]]
                else:
                    fill = _hex(fill)
                shapes.append((path_polygons(child.get("d")), fill))
    walk(root)
    return vb[2], vb[3], shapes


def _colour(fill, px: float, py: float) -> tuple[int, int, int]:
    if not isinstance(fill[0], float):
        return fill
    x1, y1, x2, y2, stops = fill
    dx, dy = x2 - x1, y2 - y1
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
    if t <= stops[0][0]:
        return stops[0][1]
    for (o0, c0), (o1, c1) in zip(stops, stops[1:]):
        if t <= o1:
            f = (t - o0) / (o1 - o0) if o1 > o0 else 0
            return tuple(round(a + (b - a) * f) for a, b in zip(c0, c1))
    return stops[-1][1]


def _crossings(polys, sy: float) -> list[tuple[float, int]]:
    out = []
    for poly in polys:
        n = len(poly)
        for i in range(n):
            (ax, ay), (bx, by) = poly[i], poly[(i + 1) % n]
            if (ay <= sy < by) or (by <= sy < ay):
                out.append((ax + (sy - ay) * (bx - ax) / (by - ay), 1 if by > ay else -1))
    out.sort()
    return out


def rasterise(svg: Path, cols: int):
    """Rows of (char, rgb or None) cells for the logo drawn `cols` characters wide."""
    w, h, shapes = load(svg)
    rows = max(1, round(h * cols / w * ASPECT))
    sx_n, sy_n = cols * SUB, rows * SUB
    owner = [[-1] * sx_n for _ in range(sy_n)]   # topmost shape covering each sample
    for si, (polys, _fill) in enumerate(shapes):
        for j in range(sy_n):
            sy = (j + 0.5) * h / sy_n
            cr = _crossings(polys, sy)
            if not cr:
                continue
            row = owner[j]
            wind, k = 0, 0
            for i in range(sx_n):
                sx = (i + 0.5) * w / sx_n
                while k < len(cr) and cr[k][0] <= sx:
                    wind += cr[k][1]
                    k += 1
                if wind != 0:
                    row[i] = si
    out = []
    q = SUB // 4
    for cy in range(rows):
        line = []
        for cx in range(cols):
            cov = [[0.0] * 4 for _ in range(4)]
            r = g = b = n = 0
            for j in range(SUB):
                for i in range(SUB):
                    si = owner[cy * SUB + j][cx * SUB + i]
                    if si < 0:
                        continue
                    cov[j // q][i // q] += 1 / (q * q)
                    px, py = (cx * SUB + i + 0.5) * w / sx_n, (cy * SUB + j + 0.5) * h / sy_n
                    c = _colour(shapes[si][1], px, py)
                    r, g, b, n = r + c[0], g + c[1], b + c[2], n + 1
            tot = n / (SUB * SUB)
            if tot < 0.12:
                line.append((" ", None))
                continue
            col = (round(r / n), round(g / n), round(b / n))
            line.append((_char(cov, tot), col))
        out.append(line)
    while out and all(c == " " for c, _ in out[-1]):
        out.pop()
    while out and all(c == " " for c, _ in out[0]):
        out.pop(0)
    return out


def _char(cov, tot) -> str:
    if tot > 0.82:
        return "#"
    top = sum(cov[0]) + sum(cov[1])
    bot = sum(cov[2]) + sum(cov[3])
    lef = sum(cov[j][0] + cov[j][1] for j in range(4))
    rig = sum(cov[j][2] + cov[j][3] for j in range(4))
    tl = cov[0][0] + cov[0][1] + cov[1][0]
    br = cov[3][3] + cov[3][2] + cov[2][3]
    tr = cov[0][3] + cov[0][2] + cov[1][3]
    bl = cov[3][0] + cov[3][1] + cov[2][0]
    if bot > top * 2.2:
        return "_" if tot < 0.35 else "o"
    if top > bot * 2.2:
        return '"' if tot < 0.35 else "^"
    if (tr + bl) > (tl + br) * 1.6:
        return "/"
    if (tl + br) > (tr + bl) * 1.6:
        return "\\"
    if lef > rig * 2:
        return "["
    if rig > lef * 2:
        return "]"
    return "*" if tot < 0.5 else "%"


def logo_colours(svg: Path) -> list[tuple[int, int, int]]:
    """The logo's own colours: every flat fill and every gradient stop. A cell takes the nearest, so the banner uses the
    brand colours exactly (#FF216B, #E8005D, #C2004C and white) and never an in-between shade."""
    out = []
    for _polys, fill in load(svg)[2]:
        for c in ([s[1] for s in fill[4]] if isinstance(fill[0], float) else [fill]):
            if c not in out:
                out.append(c)
    return out


def nearest(rgb, colours):
    return min(colours, key=lambda c: sum((a - b) ** 2 for a, b in zip(c, rgb)))


LAYOUTS = {"mark36": (MARK, 36), "mark16": (MARK, 16), "lockup104": (LOCKUP, 104)}


def banner_data() -> dict:
    """{palette: [RRGGBB], layouts: {name: {text: [...], colour: [...]}}}: colour rows hold a palette key per cell."""
    palette: list[str] = []
    layouts = {}
    for name, (svg, cols) in LAYOUTS.items():
        logo = logo_colours(svg)
        text, colour = [], []
        for row in rasterise(svg, cols):
            t, c = "", ""
            for ch, rgb in row:
                t += ch
                if rgb is None:
                    c += " "
                    continue
                hx = "%02X%02X%02X" % nearest(rgb, logo)
                if hx not in palette:
                    palette.append(hx)
                c += PALETTE_KEYS[palette.index(hx)]
            text.append(t.rstrip())
            colour.append(c.rstrip())
        layouts[name] = {"text": text, "colour": colour, "width": max(len(t) for t in text)}
    if len(palette) > len(PALETTE_KEYS):
        raise SystemExit(f"banner palette has {len(palette)} colours; at most {len(PALETTE_KEYS)}")
    return {"palette": palette, "layouts": layouts}


def ansi(layout: dict, palette: list[str]) -> list[str]:
    out = []
    for t, c in zip(layout["text"], layout["colour"]):
        s = ""
        for ch, k in zip(t, c.ljust(len(t))):
            if k == " ":
                s += ch
            else:
                r, g, b = _hex(palette[PALETTE_KEYS.index(k)])
                s += f"\x1b[38;2;{r};{g};{b}m{ch}"
        out.append(s + "\x1b[0m")
    return out


if __name__ == "__main__":
    data = banner_data()
    for name, lay in data["layouts"].items():
        print(f"{name}: {lay['width']} x {len(lay['text'])}")
        print("\n".join(ansi(lay, data["palette"])))
    sys.exit(0)
