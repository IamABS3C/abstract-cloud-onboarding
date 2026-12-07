"""Print the ready-made PDFs of the setup playbook and the Sentinel Discovery page from their Export PDF books.

    PWC=<path to playwright-core> python -m tools.sentinel_walkthrough.print_pdfs

One PDF per method and one with every method, for each page, into docs/public/<page>/pdf/. Each is the page's own print
book (kit/print_book.mjs opens index.html?print=...&with=..., the same as a reader's Save as PDF). Needs Node, playwright-core
and Google Chrome, so it runs by hand after the pages are built, never inside tools.templates generate.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from tools.sentinel_discovery_page import page as D
from tools.sentinel_walkthrough import page as P


def jobs() -> dict[Path, list[dict]]:
    w = [{"out": f"{P.PDF_DIR}/{f}", "print": ms, "with": ss} for f, _l, ms, ss in P.ready_pdfs()]
    d = [{"out": f"{D.PDF_DIR}/{f}", "print": ms, "with": ss} for f, _l, ms, ss in D.ready_pdfs(D.Ctx())]
    return {P.OUT: w, D.OUT: d}


def finish(pdf: Path, title: str) -> None:
    """Re-encode the large screenshots as JPEG at most 1600 pixels wide, so the files stay small enough to download, and
    give the PDF fixed metadata (no dates), so printing the same book again gives the same bytes where Chrome allows."""
    import io

    import fitz
    from PIL import Image

    doc = fitz.open(pdf)
    for xref in range(1, doc.xref_length()):
        if doc.xref_get_key(xref, "Subtype")[1] != "/Image" or doc.xref_get_key(xref, "SMask")[0] != "null":
            continue
        if doc.xref_get_key(xref, "Filter")[1] != "/FlateDecode" or doc.xref_get_key(xref, "BitsPerComponent")[1] != "8":
            continue
        try:
            pix = fitz.Pixmap(doc, xref)
        except Exception:
            continue
        if pix.n != 3 or pix.alpha or pix.width * pix.height < 120_000:
            continue
        im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        if max(im.size) > 1600:
            k = 1600 / max(im.size)
            im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
            doc.xref_set_key(xref, "Width", str(im.width))
            doc.xref_set_key(xref, "Height", str(im.height))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=82, optimize=True)
        if buf.tell() >= len(doc.xref_stream_raw(xref)):
            continue
        doc.update_stream(xref, buf.getvalue(), compress=False)
        doc.xref_set_key(xref, "Filter", "/DCTDecode")
    doc.set_metadata({"title": title, "author": "Abstract Security", "creator": "Abstract Security", "producer": "Abstract Security",
                      "creationDate": "", "modDate": ""})
    tmp = pdf.with_suffix(".tmp.pdf")
    doc.save(tmp, garbage=4, deflate=True, no_new_id=True)
    doc.close()
    tmp.replace(pdf)


def main() -> int:
    script = P.KIT / "print_book.mjs"
    for folder, js in jobs().items():
        (folder / P.PDF_DIR).mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(js, f)
        r = subprocess.run(["node", str(script), str(folder), f.name], env=dict(os.environ))
        os.unlink(f.name)
        if r.returncode:
            return r.returncode
        title = "Abstract Security for Microsoft Sentinel" if folder == P.OUT else "Sentinel Discovery"
        for j in js:
            finish(folder / j["out"], title)
            print(j["out"], f"{(folder / j['out']).stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
