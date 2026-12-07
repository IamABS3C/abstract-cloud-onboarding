#!/usr/bin/env python3
"""Round 4: find internal words (lane, catch-all, data plane) in KQL comments and KQL code, in every file of the given
trees, including KQL carried inside JSON, HTML and script strings (escaped newlines are unescaped first).

  python tools/sentinel-solution/lab/r4/kql_words.py docs/public templates/azure      exit 1 when a KQL comment has one

A line is KQL when it is a // comment line in a .kql file or inside a string that carries KQL (a line holding a pipe
operator or a let statement nearby is not needed: every // comment outside .bicep, .sh, .ps1 and .js source is counted).
Bicep, shell, PowerShell and JavaScript source comments are template or script comments, not KQL, and are listed apart.
"""
import html
import re
import sys
from pathlib import Path

WORDS = re.compile(r"\blanes?\b|\blane's|\blanes'|catch-all|catch all|data plane|data-plane", re.I)
IDENT = re.compile(r"\b\w*lane\w*\b", re.I)
NOT_KQL = {".bicep", ".sh", ".ps1", ".js", ".py", ".tf", ".css"}
TEXT = {".kql", ".json", ".html", ".txt", ".md", ".yml", ".yaml"} | NOT_KQL


def lines(p: Path):
    t = p.read_text(errors="replace")
    t = html.unescape(t.replace("\\r", "").replace("\\n", "\n").replace('\\"', '"').replace("\\'", "'"))
    return t.split("\n")


def main(roots):
    kql_comment, other_comment = [], []
    for root in roots:
        for p in sorted(Path(root).rglob("*")):
            if not p.is_file() or p.suffix not in TEXT:
                continue
            for l in lines(p):
                for m in re.finditer(r"(?<![:\w])//(.*)", l):
                    c = m.group(1)
                    if c.startswith(("/", "www")) or " " not in c.strip()[:40] or not WORDS.search(c):
                        continue
                    (other_comment if p.suffix in NOT_KQL else kql_comment).append((str(p), c.strip()[:120]))
    print(f"KQL comment lines with an internal word: {len(kql_comment)}")
    for f, c in kql_comment[:40]:
        print("  ", f, "|", c)
    print(f"bicep/script source comments with an internal word (not KQL, not shown in a KQL block): {len(other_comment)}")
    if "-v" in sys.argv:
        for f, c in other_comment:
            print("  ", f, "|", c)
    return 1 if kql_comment else 0


if __name__ == "__main__":
    sys.exit(main([a for a in sys.argv[1:] if a != "-v"] or ["docs/public", "templates/azure"]))
