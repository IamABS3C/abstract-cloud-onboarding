"""Count internal-wording patterns over a publish output, PDFs included. python r12_wording.py <dir> [--lines]"""
import re, sys
from pathlib import Path
PATTERNS = {
    "round N": r"\b[Rr]ound \d+[A-Z]?\b",
    "evidence N / lab evidence / evidence <file>": r"\b(?:lab )?[Ee]vidence (?:\d+|content-hub-install\.json)",
    "lab workspace": r"\b[Ll]ab workspace",
    "the lab / the lab's": r"\b[Tt]he lab(?:'s)?\b",
    "lab subscription/tenant/run/group": r"\blab (?:subscription|tenant|run|group)s?\b",
    "cli/lab path": r"cli/lab/",
    "defect N": r"\b[Dd]efect \d+",
    "abs-rN- names": r"\babs-r\d+-",
}
root = Path(sys.argv[1]); total = {k: 0 for k in PATTERNS}; files = {k: set() for k in PATTERNS}
for f in root.rglob("*"):
    if not f.is_file() or f.suffix in (".png", ".webp", ".svg", ".zip", ".woff2"):
        continue
    if f.suffix == ".pdf":   # the PDFs ship too: their text, read with PyMuPDF
        import pymupdf
        t = " ".join(pg.get_text() for pg in pymupdf.open(f)).replace("\n", " ")
    else:
        t = f.read_text(errors="ignore")
    for k, p in PATTERNS.items():
        for m in re.finditer(p, t):
            total[k] += 1; files[k].add(str(f.relative_to(root)))
            if "--lines" in sys.argv:
                print(f"{f.relative_to(root)}: {t[max(0, m.start()-60):m.end()+40]!r}")
for k in PATTERNS:
    print(f"{total[k]:4d} in {len(files[k]):2d} files  {k}  /{PATTERNS[k]}/")
