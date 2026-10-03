#!/usr/bin/env python3
"""
ingest_runbook.py — turn an exported doc into a Launchpad runbook.

    python3 bin/ingest_runbook.py <export.md|export.html> [--id my-runbook] [--title "..."]
    python3 bin/ingest_runbook.py --stdin --id my-runbook < export.md

Writes data/runbooks/<id>.json, which the Launchpad picks up on next start —
no code change, no rebuild of the SPA. Re-run make_portable.py to fold it into
the portable .pyz.

Why this exists: Abstract's canonical AWS setup docs live in Notion/docs behind a
login, so they can't be fetched programmatically. Export the page (Notion:
••• → Export → Markdown & CSV, or Print → HTML), point this at the file, then
review and edit the generated JSON — this does structural extraction, not
comprehension. Anything it can't classify lands in `phases[].steps` so nothing
is lost silently.

Mapping:
    H1                     → title (first one) / a phase
    H2 / H3                → phase boundaries
    list items, paragraphs → steps within the current phase
    fenced code blocks     → that phase's snippet (first one wins; the rest
                             become their own single-snippet phases)
    a table whose header mentions symptom/issue/error and cause/fix
                           → troubleshooting rows
Stdlib only.
"""
import argparse
import html as html_mod
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(HERE, "data", "runbooks")

TROUBLE_KEYS = ("symptom", "issue", "error", "problem", "failure")
FIX_KEYS = ("fix", "cause", "resolution", "remediation", "action")


def strip_html(raw):
    """HTML → markdown-ish text, keeping headings, list items, code and tables."""
    t = raw
    t = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", t)
    t = re.sub(r"(?is)<pre[^>]*>(.*?)</pre>", lambda m: "\n```\n" + re.sub(r"(?is)<[^>]+>", "", m.group(1)) + "\n```\n", t)
    t = re.sub(r"(?is)<code[^>]*>(.*?)</code>", r"`\1`", t)
    for n in (1, 2, 3, 4):
        t = re.sub(r"(?is)<h%d[^>]*>(.*?)</h%d>" % (n, n), lambda m, n=n: "\n" + "#" * n + " " + m.group(1) + "\n", t)
    t = re.sub(r"(?is)<li[^>]*>(.*?)</li>", r"\n- \1", t)
    t = re.sub(r"(?is)</(p|div|tr|table|ul|ol)>", "\n", t)
    t = re.sub(r"(?is)</t[dh]>\s*<t[dh][^>]*>", " | ", t)
    t = re.sub(r"(?is)<t[dh][^>]*>", "| ", t)
    t = re.sub(r"(?is)<br\s*/?>", "\n", t)
    t = re.sub(r"(?is)<[^>]+>", "", t)
    return html_mod.unescape(t)


def split_code_blocks(text):
    """Return (text_without_code, [(lang, code), ...]) preserving order markers."""
    blocks = []

    def take(m):
        blocks.append((m.group(1) or "", m.group(2).strip()))
        return f"\n\x00CODE{len(blocks) - 1}\x00\n"

    return re.sub(r"```(\w+)?\n(.*?)```", take, text, flags=re.S), blocks


def parse_tables(text):
    """Pull markdown pipe tables out; return (text_without_tables, [rows...])."""
    trouble = []
    lines = text.splitlines()
    keep, i = [], 0
    while i < len(lines):
        ln = lines[i]
        if ln.count("|") >= 2 and i + 1 < len(lines) and re.match(r"^\s*\|?[\s:|-]+\|", lines[i + 1] or ""):
            header = [c.strip().lower() for c in ln.strip().strip("|").split("|")]
            is_trouble = (any(k in " ".join(header) for k in TROUBLE_KEYS)
                          and any(k in " ".join(header) for k in FIX_KEYS))
            i += 2
            rows = []
            while i < len(lines) and lines[i].count("|") >= 2:
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if any(cells):
                    rows.append(cells)
                i += 1
            if is_trouble:
                for cells in rows:
                    d = dict(zip(header, cells))
                    def pick(keys, default=""):
                        for k in d:
                            if any(x in k for x in keys):
                                return d[k]
                        return default
                    trouble.append({
                        "symptom": pick(TROUBLE_KEYS) or (cells[0] if cells else ""),
                        "cause": pick(("cause", "why")) or "",
                        "check": pick(("check", "verify", "diagnos")) or "",
                        "fix": pick(("fix", "resolution", "remediation", "action")) or (cells[-1] if len(cells) > 1 else ""),
                    })
            else:  # keep non-troubleshooting tables as readable text
                keep.append(" | ".join(header))
                keep += [" | ".join(r) for r in rows]
            continue
        keep.append(ln)
        i += 1
    return "\n".join(keep), trouble


LANG_BY_HINT = [("yaml", ("AWSTemplateFormatVersion", "Resources:", "- name:", "steps:")),
                ("json", ('"Version": "2012-10-17"', '"Statement"')),
                ("bash", ("aws ", "curl ", "#!/", "export ")),
                ("hcl", ("resource \"", "variable \"", "terraform {")),
                ("python", ("import ", "def ", "subprocess"))]


def guess_lang(code, declared):
    if declared:
        return declared
    for lang, hints in LANG_BY_HINT:
        if any(h in code for h in hints):
            return lang
    return "text"


def build(text, rid, title_override):
    text, code_blocks = split_code_blocks(text)
    text, trouble = parse_tables(text)

    title, subtitle = title_override, ""
    phases, cur = [], None
    verification = []

    def flush():
        nonlocal cur
        if cur and (cur["steps"] or cur.get("snippet")):
            phases.append(cur)
        cur = None

    for raw in text.splitlines():
        ln = raw.strip()
        if not ln:
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", ln)
        if m:
            level, head = len(m.group(1)), m.group(2).strip()
            if level == 1 and not title:
                title = head
                continue
            flush()
            cur = {"name": head, "steps": []}
            continue
        cm = re.match(r"^\x00CODE(\d+)\x00$", ln)
        if cm:
            lang, code = code_blocks[int(cm.group(1))]
            snip = {"label": (cur["name"] if cur else "snippet")[:60],
                    "lang": guess_lang(code, lang), "content": code}
            if cur is None:
                cur = {"name": "Reference", "steps": []}
            if "snippet" in cur:            # a phase holds one snippet — split the rest out
                phases.append(cur)
                cur = {"name": cur["name"] + " (cont.)", "steps": [], "snippet": snip}
            else:
                cur["snippet"] = snip
            continue
        step = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", ln)
        step = re.sub(r"\*\*([^*]+)\*\*", r"\1", step).strip()
        if not step:
            continue
        low = step.lower()
        if cur is None:
            if not subtitle and len(step) < 400:
                subtitle = step
                continue
            cur = {"name": "Overview", "steps": []}
        if (("verif" in low or "confirm" in low or low.startswith("check "))
                and any(c in step for c in ("aws ", "curl ", "GET ", "POST "))):
            verification.append(step)
            continue
        cur["steps"].append(step)
    flush()

    summary = subtitle or (phases[0]["steps"][0] if phases and phases[0]["steps"] else "")
    return {
        "id": rid,
        "title": title or rid.replace("-", " ").title(),
        "subtitle": subtitle if subtitle != summary else "",
        "source": f"Ingested via bin/ingest_runbook.py — REVIEW BEFORE SHIPPING (structural extraction, not comprehension). Original: {rid}",
        "summary": summary,
        "phases": phases,
        "troubleshooting": trouble,
        "verification": verification,
    }


def main():
    ap = argparse.ArgumentParser(description="Convert an exported doc into a Launchpad runbook JSON")
    ap.add_argument("path", nargs="?", help="exported .md or .html file")
    ap.add_argument("--stdin", action="store_true", help="read the export from stdin")
    ap.add_argument("--id", help="runbook id (filename stem); default = slugified source name")
    ap.add_argument("--title", help="override the title")
    ap.add_argument("--force", action="store_true", help="overwrite an existing runbook")
    a = ap.parse_args()

    if a.stdin:
        raw, name = sys.stdin.read(), (a.id or "ingested-runbook")
        is_html = raw.lstrip().lower().startswith(("<!doctype", "<html"))
    elif a.path:
        if not os.path.isfile(a.path):
            sys.exit(f"not a file: {a.path}")
        with open(a.path, encoding="utf-8", errors="replace") as f:
            raw = f.read()
        name = a.id or os.path.splitext(os.path.basename(a.path))[0]
        is_html = a.path.lower().endswith((".html", ".htm"))
    else:
        ap.error("give a file path or --stdin")

    rid = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "ingested-runbook"
    text = strip_html(raw) if is_html else raw
    doc = build(text, rid, a.title)

    if not doc["phases"]:
        sys.exit("extracted no phases — is this the right export? (Notion: ••• → Export → Markdown)")

    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, rid + ".json")
    if os.path.exists(out) and not a.force:
        sys.exit(f"{out} exists — pass --force to overwrite")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, ensure_ascii=False)
        f.write("\n")

    steps = sum(len(p["steps"]) for p in doc["phases"])
    snips = sum(1 for p in doc["phases"] if p.get("snippet"))
    print(f"  wrote {out}\n  title: {doc['title']}\n  {len(doc['phases'])} phase(s) · {steps} step(s) · "
          f"{snips} snippet(s) · {len(doc['troubleshooting'])} troubleshooting row(s) · "
          f"{len(doc['verification'])} verification line(s)")
    print("  NEXT: read the JSON and fix the phase names/summary, then re-run make_portable.py")


if __name__ == "__main__":
    main()
