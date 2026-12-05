#!/usr/bin/env python3
"""Cover the lab identity in a terminal screenshot: the signed-in account, the lab subscription's name and id, the
tenant id and the Cloud Shell home folder's user name. Each word OCR finds that matches is painted over with the
background colour sampled just left of it, then the image is OCR'd again and the script exits 1 if anything matching
is still readable.   redact_shot.py <in.png> <out.png>"""
import re, subprocess, sys
from pathlib import Path
from PIL import Image, ImageDraw
HERE = Path(__file__).resolve().parent
PAT = re.compile(r"@aliensfault|aliensfault|AliensFault|iammrherb|507fb9e4|adf6-4813|793198e23390|35939e4f|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}|/home/matt|\bmatt\b", re.I)


def words(p):
    out = subprocess.run(["swift", str(HERE / "ocr_boxes.swift"), str(p)], capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        x, y, w, h, t = line.split("\t", 4)
        yield float(x), float(y), float(w), float(h), t


src, dst = sys.argv[1], sys.argv[2]
img = Image.open(src).convert("RGB")
d = ImageDraw.Draw(img)
n = 0
for x, y, w, h, t in words(src):
    if PAT.search(t):
        bg = img.getpixel((max(0, int(x) - 4), int(y + h / 2)))
        d.rectangle([x - 3, y - 3, x + w + 3, y + h + 3], fill=bg)
        n += 1
img.save(dst)
left = [t for *_, t in words(dst) if PAT.search(t)]
print(f"{dst}: {n} words covered, {len(left)} still readable {left}")
sys.exit(1 if left else 0)
