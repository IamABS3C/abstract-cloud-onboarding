#!/usr/bin/env python3
"""Release gate for a built PDF guide (and its workbook). Exits 1 on any finding.

  guide_gate.py out/Guide.pdf [--xlsx out/Guide.xlsx] [--deny terms.txt] [--allow-email-domain example.com]

Checks:
  fonts     only Barlow, Barlow Semi Condensed (BSC) and AbsMono are embedded; anything else means a glyph fell
            back to a system font (Hiragino, Arial, Andale, Helvetica) and the page looks wrong
  wording   no test narrative ("ran on your tenant", "tested", "measured", "verified"), no difficulty labels
            on examples, no typographic shorthand (section sign, arrows)
  internal  no internal ticket ids, tracker links, QA environment names or non-production hosts (the public
            production API address is allowed: customers type it into the template)
  emails    no email addresses except allowed domains
  deny      any term in --deny (one per line: tenant ids, staff names, other customers' names)
Needs pdffonts and pdftotext (poppler). Stdlib only.
"""
import argparse
import re
import subprocess
import sys
import zipfile

FONTS_OK = re.compile(r"^(Barlow|BSC|AbsMono)")
WORDING = [r"\bran on your tenant\b", r"\btested on\b", r"\bwas tested\b", r"\bhow this guide was tested\b",
           r"\bmeasured\b", r"\bverified on\b", r"\bExample (?:Basic|Advanced|Complex)\b", r"^\s*(?:BASIC|ADVANCED|COMPLEX)\s*$",
           "§", "→", "↑"]
# Non-production hosts are internal (abstractsecurity.dev, qa1). The production API address api.abstractsecurity.app is
# not: it is the default of the template's abstractBaseUrl and a value the customer types in, so the Sentinel guide must
# print it. Any other subdomain of abstractsecurity.app is still flagged.
INTERNAL = [r"\bAE-\d+\b", r"\bINT-\d+\b", r"linear\.app", r"\bqa1\b", r"abstractsecurity\.dev",
            r"\b(?!api\.)[a-z0-9-]+\.abstractsecurity\.app"]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def pdf_text(path):
    return subprocess.run(["pdftotext", "-layout", path, "-"], check=True, capture_output=True, text=True).stdout


def pdf_fonts(path):
    out = subprocess.run(["pdffonts", path], check=True, capture_output=True, text=True).stdout.splitlines()[2:]
    return sorted({ln.split()[0].split("+")[-1] for ln in out if ln.strip()})


def xlsx_text(path):
    with zipfile.ZipFile(path) as z:
        return "\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.startswith("xl/") and n.endswith(".xml"))


def scan(label, text, deny, allow_domains):
    hits = []
    for rx in WORDING:
        for m in re.finditer(rx, text, re.I | re.M):
            hits.append(f"{label}: wording '{m.group(0).strip()}'")
    for rx in INTERNAL:
        for m in re.finditer(rx, text, re.I):
            hits.append(f"{label}: internal '{m.group(0)}'")
    for m in EMAIL.finditer(text):
        if m.group(0).split("@")[-1].lower() not in allow_domains:
            hits.append(f"{label}: email '{m.group(0)}'")
    low = text.lower()
    for t in deny:
        if t.lower() in low:
            hits.append(f"{label}: denied term '{t}'")
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--xlsx")
    ap.add_argument("--deny", help="file with one term per line")
    ap.add_argument("--allow-email-domain", action="append", default=[])
    a = ap.parse_args()
    deny = [ln.strip() for ln in open(a.deny)] if a.deny else []
    deny = [t for t in deny if t and not t.startswith("#")]
    allow = {d.lower() for d in a.allow_email_domain}
    hits = [f"pdf: font '{f}'" for f in pdf_fonts(a.pdf) if not FONTS_OK.match(f)]
    hits += scan("pdf", pdf_text(a.pdf), deny, allow)
    if a.xlsx:
        hits += scan("xlsx", xlsx_text(a.xlsx), deny, allow)
    seen = []
    for h in hits:
        if h not in seen:
            seen.append(h)
    for h in seen[:60]:
        print("FAIL", h)
    print(f"guide gate: {'FAIL' if seen else 'PASS'} ({len(seen)} finding{'s' if len(seen) != 1 else ''})")
    sys.exit(1 if seen else 0)


if __name__ == "__main__":
    main()
