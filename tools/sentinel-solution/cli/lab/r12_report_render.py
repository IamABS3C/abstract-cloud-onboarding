"""Render an assessment.json as the report page in both themes and as print, in headless Chrome, for looking at.
  python r12_report_render.py <assessment.json> <out dir>
Writes light.png and dark.png (full page, 1100 px wide), print-light.pdf, and print-<n>.png for each printed page
(rasterized with PyMuPDF when it is importable). Chrome is the installed Google Chrome; nothing is sent anywhere except
the page's own Google Fonts request."""
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "tools" / "sentinel-discovery"))
import compare  # noqa: E402

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def chrome(*args):
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--virtual-time-budget=4000", *args],
                   capture_output=True, text=True, timeout=180)


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    page = compare.page(json.loads(src.read_text()))
    for theme in ("light", "dark"):
        f = out / f"{theme}.html"
        f.write_text(page.replace("<html lang='en'>", f"<html lang='en' data-theme='{theme}'>", 1))
        chrome("--window-size=1100,9000", f"--screenshot={out / (theme + '.png')}", f.resolve().as_uri())
        chrome("--no-pdf-header-footer", f"--print-to-pdf={out / ('print-' + theme + '.pdf')}", f.resolve().as_uri())
    try:
        import fitz
    except ImportError:
        print("PyMuPDF missing: PDFs written, pages not rasterized")
        return
    for theme in ("light", "dark"):
        doc = fitz.open(out / f"print-{theme}.pdf")
        for i, pg in enumerate(doc, 1):
            pg.get_pixmap(dpi=70).save(out / f"print-{theme}-{i:02d}.png")
        print(theme, "pages:", len(doc))


if __name__ == "__main__":
    main()
