"""Finish a printed playbook PDF: proper bookmark titles, a named first bookmark, metadata, and images recompressed
to fit a 15 MB upload while staying sharp.   python3 pdffinish.py <pdf> <html> "<title>" [dpi]"""
import html as H
import os
import re
import sys

import fitz

pdf, page_html, title = sys.argv[1], sys.argv[2], sys.argv[3]
dpi = int(sys.argv[4]) if len(sys.argv) > 4 else 300
quality = int(sys.argv[5]) if len(sys.argv) > 5 else 90

# Chrome builds the outline from line boxes and drops the space at each line wrap; map back to the real heading text
src = open(page_html, encoding="utf-8").read()
src = re.sub(r"<(script|style)\b.*?</\1>", " ", src, flags=re.S)
heads = {}
for m in re.finditer(r"<h[1-4][^>]*>(.*?)</h[1-4]>", src, flags=re.S):
    text = re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", m.group(1)))).strip()
    heads.setdefault(re.sub(r"\s+", "", text).lower(), text)

doc = fitz.open(pdf)
toc = []
for lvl, t, page in doc.get_toc():
    t = heads.get(re.sub(r"\s+", "", t).lower(), t)
    toc.append([lvl, t, page])
if toc and toc[0][0] == 1:
    toc[0][1] = "Cover"
doc.set_toc(toc)
dark = 0
for pg in doc:
    pm = pg.get_pixmap(matrix=fitz.Matrix(.2, .2), clip=fitz.Rect(0, 30, 40, 70))
    if sum(pm.pixel(pm.width // 2, pm.height // 2)) > 60:
        continue
    dark += 1
    # paint the whole page dark underneath, so no sliver of white shows at any edge
    # Chrome paints the page white first, so an underlay never shows: cover the last sub-point strips at the right and bottom edges
    R = pg.rect
    for strip in (fitz.Rect(R.x1 - 1.2, 0, R.x1, R.y1), fitz.Rect(0, R.y1 - 1.6, R.x1, R.y1)):
        pg.draw_rect(strip, color=None, fill=(6 / 255, 6 / 255, 8 / 255), overlay=True)
    H = pg.rect.height
    band = [b for b in pg.get_text("dict")["blocks"] if b["bbox"][3] < 36 or b["bbox"][1] > H - 36]
    rects = [fitz.Rect(b["bbox"]) for b in band]
    # the header's small logo mark is vector art, not text: take the small shapes inside the top band too
    rects += [d["rect"] for d in pg.get_drawings() if d["rect"].y1 < 36 and d["rect"].width < 30 and d["rect"].height > 2]
    for r in rects:
        pg.add_redact_annot(r + (-1, -1, 1, 1), fill=(6 / 255, 6 / 255, 8 / 255))
    pg.apply_redactions(images=fitz.PDF_REDACT_IMAGE_REMOVE, graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED)
print("dark pages cleaned:", dark)
doc.set_metadata({"title": title, "author": "Abstract Security", "subject": "Microsoft telemetry to CrowdStrike Falcon through Abstract",
                  "creator": "Abstract Security", "producer": "Abstract Security"})
# NOT doc.rewrite_images: it rewrites the resource dictionaries of every form XObject and turns the logo mark's /Pattern into
# "/Shading << /P13 null >>", so the gradient top of the Abstract mark paints nothing (MuPDF) or white (pdf.js, VS Code).
# Re-encode the big opaque screenshots in place instead: only each image's own stream and dictionary change.
import io
from PIL import Image as PILImage
shrunk = 0
for xref in range(1, doc.xref_length()):
    if doc.xref_get_key(xref, "Subtype")[1] != "/Image" or doc.xref_get_key(xref, "SMask")[0] != "null":
        continue
    if doc.xref_get_key(xref, "Filter")[1] != "/FlateDecode" or doc.xref_get_key(xref, "BitsPerComponent")[1] != "8":
        continue
    try:
        pix = fitz.Pixmap(doc, xref)
    except Exception:
        continue
    if pix.n != 3 or pix.alpha or pix.width * pix.height < 250_000:
        continue
    im = PILImage.frombytes("RGB", (pix.width, pix.height), pix.samples)
    if max(im.size) > 1800:
        k = 1800 / max(im.size)
        im = im.resize((round(im.width * k), round(im.height * k)), PILImage.LANCZOS)
        doc.xref_set_key(xref, "Width", str(im.width))
        doc.xref_set_key(xref, "Height", str(im.height))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality, optimize=True, subsampling=0)
    if buf.tell() >= len(doc.xref_stream_raw(xref)):
        continue
    doc.update_stream(xref, buf.getvalue(), compress=False)
    doc.xref_set_key(xref, "Filter", "/DCTDecode")
    doc.xref_set_key(xref, "DecodeParms", "null")
    doc.xref_set_key(xref, "ColorSpace", "/DeviceRGB")
    shrunk += 1
print("screens re-encoded:", shrunk)
doc.save(pdf + ".tmp", garbage=4, deflate=True, clean=True)
doc.close()
os.replace(pdf + ".tmp", pdf)
print(pdf, round(os.path.getsize(pdf) / 1e6, 1), "MB,", len(toc), "bookmarks")
