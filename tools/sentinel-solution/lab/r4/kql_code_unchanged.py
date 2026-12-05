#!/usr/bin/env python3
"""Round 4: show that the comment rewording changed only comments. For every changed text file (git diff against a base,
default origin/main), drop every // comment (after unescaping JSON/HTML strings) and compare what is left.

  python tools/sentinel-solution/lab/r4/kql_code_unchanged.py [base] [path...]     exit 1 when any non-comment line differs
"""
import html
import re
import subprocess
import sys

COMMENT = re.compile(r"(?<![:\w])//.*$")
# What a changed comment changes by construction, shown as derived values and not compared: the bicep build's
# templateHash, file SHA-256 digests (full or shortened) and byte counts.
DERIVED = [(re.compile(r'"templateHash":\s*"\d+"'), '"templateHash":"<derived>"'),
           (re.compile(r"\b[0-9a-f]{64}\b|\b[0-9a-f]{16}(?=…)"), "<sha256>"),
           (re.compile(r'"bytes":\s*\d+|\b[\d,]+ bytes\b'), "<bytes>")]


def code(text: str) -> list[str]:
    t = html.unescape(text.replace("\\r", "").replace("\\n", "\n").replace('\\"', '"').replace("\\'", "'"))
    out = []
    for l in t.split("\n"):
        l = COMMENT.sub("", l).rstrip()
        for rx, rep in DERIVED:
            l = rx.sub(rep, l)
        out.append(l)
    return out


def main():
    args = sys.argv[1:]
    base = args.pop(0) if args and not args[0].startswith(("docs", "templates", "tools")) else "origin/main"
    files = subprocess.run(["git", "diff", "--name-only", base, "--", *(args or ["."])], capture_output=True, text=True,
                           check=True).stdout.split()
    changed, skipped, same = [], [], 0
    for f in files:
        if f.endswith((".zip", ".pdf", ".png", ".webp")):
            skipped.append(f)
            continue
        try:
            old = subprocess.run(["git", "show", f"{base}:{f}"], capture_output=True, text=True, check=True).stdout
            new = open(f, encoding="utf-8").read()
        except (subprocess.CalledProcessError, FileNotFoundError, UnicodeDecodeError):
            skipped.append(f)
            continue
        a, b = code(old), code(new)
        # A reworded comment can change how a JSON string wraps; compare the non-empty code lines.
        if [x for x in a if x.strip()] != [x for x in b if x.strip()]:
            changed.append(f)
        else:
            same += 1
    print(f"{len(files)} files differ from {base}: {same} differ only in // comments, {len(changed)} differ outside comments, "
          f"{len(skipped)} not compared (binary or new)")
    for f in changed:
        print("  outside comments:", f)
    for f in skipped:
        print("  not compared:", f)
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
