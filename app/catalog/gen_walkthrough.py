#!/usr/bin/env python3
"""Write the Cloud Shell walkthrough from app/catalog/guides.yml, so the walkthrough, the
app's guide page and scripts/abstract-gcp-setup.sh follow the same numbered steps.

  python3 app/catalog/gen_walkthrough.py          # writes templates/gcp/terraform/WALKTHROUGH.md
  python3 app/catalog/gen_walkthrough.py --check  # exits 1 if the committed file is stale

Cloud Shell renders each `##` heading as one page and puts a copy-to-terminal button on
every code block. Open it with:  cloudshell launch-tutorial WALKTHROUGH.md
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "templates/gcp/terraform/WALKTHROUGH.md"


def render(g: dict) -> str:
    L = [f"# {g['title']}", "", f'<walkthrough-tutorial-duration duration="{g["minutes"]}"></walkthrough-tutorial-duration>', "",
         "## Before you start", "", g["intro"], "",
         "Each step runs one part of the guided script. It prints what it will do, asks before it changes anything, "
         "and checks the result. You can stop at any step and come back; your answers are kept.", "",
         "Make the script runnable:", "", "```bash", f"chmod +x {g['script']}", "```", "",
         "Click **Start** to begin."]
    for s in g["steps"]:
        opt = " (optional)" if s.get("optional") else ""
        L += ["", f"## {s['n']}. {s['title']}{opt}", "", f"**What it does.** {s['what']}", "", f"**Why.** {s['why']}", ""]
        if s.get("choices"):
            L += [*[f"- {c}" for c in s["choices"]], ""]
        if s.get("needs"):
            L += ["**Permissions it checks:**", "", *[f"- {n['role']} on {n['where']}, for {n['for']}" for n in s["needs"]], ""]
        if s.get("creates"):
            L += ["**Creates:**", "", *[f"- {c}" for c in s["creates"]], ""]
        if s.get("manual"):
            L += [f"**A person must do this part:** {s['manual']}", ""]
        if s.get("note"):
            L += [f"_{s['note']}_", ""]
        L += ["```bash", f"./{g['script']} --step {s['n']}", "```", ""]
        if s.get("optional"):
            L += ["Answer **no** at the first question to skip it.", ""]
        L += [f"**You should see:** {s['verify']}"]
        if s.get("terraform"):
            L += ["", f"Prefer Terraform? The same piece is `{s['terraform']}`."]
    L += ["", "## Done", "", "<walkthrough-conclusion-trophy></walkthrough-conclusion-trophy>", "",
          "Check everything again at any time. It changes nothing:", "", "```bash", f"./{g['script']} --check", "```", "",
          "Delete the key files once they are uploaded to Abstract.", ""]
    return "\n".join(L)


def main() -> int:
    g = yaml.safe_load((ROOT / "app/catalog/guides.yml").read_text(encoding="utf-8"))["gcp"]
    text = render(g)
    if "--check" in sys.argv:
        if not OUT.is_file() or OUT.read_text(encoding="utf-8") != text:
            print(f"stale: {OUT.relative_to(ROOT)}", file=sys.stderr)
            return 1
        return 0
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(g['steps'])} steps)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
