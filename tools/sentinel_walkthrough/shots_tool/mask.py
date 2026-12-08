"""Paint over account names, lab names and lab paths in Cloud Shell captures, then save them as WebP for the guides.

    python tools/sentinel_walkthrough/shots_tool/mask.py <in.png> <out.webp> [--crop x,y,w,h] [--width N]

It reads each word's box from ocr_boxes.swift (macOS Vision). A word that names the lab account, subscription, workspace,
resource group or home folder is painted over with the line's background and rewritten with a neutral name in a monospace
face; a line that holds a lab-only command (a local install base, a lab settings file) is blanked. Run
tools/sentinel-solution/lab/r4/ocr.swift and shots_old_names.py on the result: both must report nothing.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
FONT = "/System/Library/Fonts/Menlo.ttc"
KILL_LINE = re.compile(r"^(Account|Subscription|Log file)\b(?!.*\|)|ABSTRACT_SENTINEL_(BASE|ARGS)|urce-group|r6\.json|abs6|no-update-check|ARGS=|templates/azure/_c", re.I)
# Lines removed outright (their rows are cut from the picture): the banner's account block, the status bar that names the
# account, subscription and workspace, and the shell prompt that started the tool in the lab.
CUT_LINE = re.compile(r"^(Version|Account|Workspace|Subscription|Log ?file)\b|Account\b.*\b(Subscription|Workspace)|Subscription\b.*\|"
                      r"|PS ?/h|^P\S? ?/h|^(m|rn|n)att \[|^user \[|@\S+\s*\||\bas (--start|discovery|diagnose|intake)\b", re.I)
SWAPS = [   # Vision misreads small terminal text (m as rn or n, o as 0), so the patterns allow for it
    (re.compile(r"\S*@\S*(fault|guilt)\S*|\S*a[l1]iens(fault|guilt)\.\S*|ia[mn]+r?herb\S*", re.I), "user@contoso.com"),
    (re.compile(r"^a[l1]iens\w*", re.I), "Contoso"),
    (re.compile(r"abs-r\d+-[\w-]*[wk]s\b", re.I), "sentinel-ws"),
    (re.compile(r"abs-r\d+-[\w-]+", re.I), "sentinel-rg"),
    (re.compile(r"/?h[o0][mnr]+e/(m|rn|n)att", re.I), "/home/user"),
    (re.compile(r"^(m|rn|n)att\b", re.I), "user"),
    (re.compile(r"herbert\S*", re.I), "user"),
    (re.compile(r"[0-9a-z]{8}-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{12}", re.I), "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"),
    (re.compile(r"abstract-sentinel-rdkarswaom\w*|rdkarswaom\w*|z2jneaoqp2alu\w*", re.I), "sentinel-ws"),
]


def boxes(path: Path, scale: int = 2) -> list[dict]:
    out = json.loads(subprocess.run(["swift", str(HERE / "ocr_boxes.swift"), str(path)], capture_output=True, text=True, check=True).stdout)
    for line in out:
        line["box"] = [v // scale for v in line["box"]]
        for wd in line["words"]:
            wd["box"] = [v // scale for v in wd["box"]]
    return out


def colours(img: Image.Image, box: list[int]) -> tuple[tuple, tuple]:
    x, y, w, h = box
    px = img.load()
    counts: dict = {}
    for xx in range(max(0, x), min(img.width, x + w)):
        for yy in range(max(0, y), min(img.height, y + h)):
            counts[px[xx, yy]] = counts.get(px[xx, yy], 0) + 1
    bg = max(counts, key=counts.get) if counts else px[max(0, x), max(0, y)]   # the background covers most of a word's box
    fg, best = bg, -1
    for p in counts:
        d = sum(abs(a - b) for a, b in zip(p[:3], bg[:3]))
        if d > best:
            fg, best = p, d
    return bg, fg


def paint(img: Image.Image, box: list[int], text: str | None, old: str = "") -> None:
    x, y, w, h = box
    bg, fg = colours(img, box)
    d = ImageDraw.Draw(img)
    d.rectangle([x - 1, y - 1, x + w + 1, y + h + 1], fill=bg)
    if text:
        cell = w / max(1, len(old))   # a terminal is monospace: match the old characters' width
        size = 6
        while ImageFont.truetype(FONT, size + 1).getlength("M") <= cell and size < 40:
            size += 1
        d.text((x, y + h / 2), text, fill=fg, font=ImageFont.truetype(FONT, size), anchor="lm")


def mask(src: Path, passes: int = 3) -> tuple[Image.Image, list[str]]:
    """Vision reads a line a little differently each time, so mask, read the result again, and repeat until a pass finds nothing."""
    img = Image.open(src).convert("RGB")
    done: list[str] = []
    tmp = src.parent / f".mask-{src.stem}.png"
    for _ in range(passes):
        n = len(done)
        for scale in (1, 2):   # Vision misses some small terminal text at 1x and reads other text only at 1x
            img.resize((img.width * scale, img.height * scale), Image.LANCZOS).save(tmp)
            _mask_once(img, tmp, done, scale)
        if len(done) == n:
            break
    tmp.unlink(missing_ok=True)
    return img, done


def _mask_once(img: Image.Image, src: Path, done: list[str], scale: int) -> None:
    for line in boxes(src, scale):
        if KILL_LINE.search(line["text"]):
            paint(img, line["box"], None)
            done.append("line: " + line["text"][:60])
            continue
        for wd in line["words"]:
            t = wd["t"]
            x, y, w, h = wd["box"]
            for rx, to in SWAPS:   # paint over the matched characters only (a terminal is monospace), never the whole word
                for mt in rx.finditer(t):
                    i, j = mt.span()
                    if mt.group(0) == to:
                        continue
                    sub = [x + round(w * i / len(t)), y, max(1, round(w * (j - i) / len(t))), h]
                    paint(img, sub, to, mt.group(0))
                    done.append(f"{mt.group(0)} -> {to}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--crop", help="x,y,w,h after masking")
    ap.add_argument("--width", type=int, default=0)
    ap.add_argument("--blank", action="append", default=[], help="x,y,w,h in the source: paint over with the colour at its top-left (repeatable)")
    ap.add_argument("--keep-identity", action="store_true", help="keep the banner account block, status bar and prompt rows")
    ap.add_argument("--squash", help="y1,y2: remove the empty rows between y1 and y2 (an empty terminal area)")
    a = ap.parse_args()
    rows: set[int] = set()
    if not a.keep_identity:
        src_img = Image.open(a.src).convert("RGB")
        tmp = a.src.parent / f".cut-{a.src.stem}.png"
        for scale in (1, 2):
            src_img.resize((src_img.width * scale, src_img.height * scale), Image.LANCZOS).save(tmp)
            for line in boxes(tmp, scale):
                if CUT_LINE.search(line["text"].strip()) and line["box"][1] > 85:
                    x, y, w, h = line["box"]
                    rows.update(range(max(86, y - 1), min(src_img.height, y + h + 1)))
        tmp.unlink(missing_ok=True)
    img, done = mask(a.src)
    for b in a.blank:
        x, y, w, h = (int(v) for v in b.split(","))
        ImageDraw.Draw(img).rectangle([x, y, x + w, y + h], fill=img.getpixel((max(0, x - 1), max(0, y - 1))))
        done.append(f"blank {b}")
    if rows:
        keep = [yy for yy in range(img.height) if yy not in rows]
        out = Image.new("RGB", (img.width, len(keep)))
        for i, yy in enumerate(keep):
            out.paste(img.crop((0, yy, img.width, yy + 1)), (0, i))
        img = out
        done.append(f"cut {len(rows)} rows")
    if not a.squash:   # the longest run of plain rows below the Cloud Shell toolbar, kept at 16 rows
        px, run, best = img.load(), None, (0, 0)
        for yy in range(90, img.height):
            plain = len({px[xx, yy] for xx in range(0, img.width, 4)}) == 1
            if plain and run is None:
                run = yy
            if (not plain or yy == img.height - 1) and run is not None:
                if yy - run > best[1] - best[0]:
                    best = (run, yy)
                run = None
        if best[1] - best[0] > 60:
            a.squash = f"{best[0] + 8},{best[1] - 8}"
    if a.squash:
        y1, y2 = (int(v) for v in a.squash.split(","))
        out = Image.new("RGB", (img.width, img.height - (y2 - y1)))
        out.paste(img.crop((0, 0, img.width, y1)), (0, 0))
        out.paste(img.crop((0, y2, img.width, img.height)), (0, y1))
        img = out
    if a.crop:
        x, y, w, h = (int(v) for v in a.crop.split(","))
        img = img.crop((x, y, x + w, y + h))
    if a.width and img.width > a.width:
        img = img.resize((a.width, round(img.height * a.width / img.width)), Image.LANCZOS)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    img.save(a.out, "WEBP", quality=88, method=6)
    print(json.dumps({"out": str(a.out), "masked": done}))


if __name__ == "__main__":
    main()
