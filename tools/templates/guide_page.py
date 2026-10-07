"""docs/public/<cloud>/GUIDE.md, rendered from tools/guides/<cloud>.yml.

The page and the app's /setup pages read the same data, so the questions, the plans and the order
of their steps can never disagree. Template links are absolute URLs on the public mirror, because
the page sits at a different depth here (docs/public/<cloud>) than it does there (docs/<cloud>).
"""
from __future__ import annotations

import re

from . import links
from .guides import resolve, step_templates
from .model import Template

BANNER = "<!-- Generated from tools/guides/{cloud}.yml by `python -m tools.templates generate`. Do not edit. -->"
STAGES = {"assess": "Check first", "foundation": "Foundation", "source": "Set up", "verify": "Verify",
          "cleanup": "Clean up"}


def slug(heading: str) -> str:
    """The anchor GitHub gives a heading: lower case, punctuation dropped, spaces to hyphens."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def _target(guide: dict, nxt: str) -> str:
    if nxt.startswith("plan:"):
        title = next(p["title"] for p in guide["plans"] if p["id"] == nxt[5:])
    else:
        title = next(q["ask"] for q in guide["questions"] if q["id"] == nxt)
    return f"[{title}](#{slug(title)})"


def _template_link(t: Template) -> str:
    return f"[{t.title}]({links.public_links(t)['repo']})"


def _step(n: int, s: dict, templates: dict[str, Template]) -> list[str]:
    head = f"{n}. **{STAGES[s['stage']]}{' (optional)' if s.get('optional') else ''}.** {s['who']}, in {s['where']}."
    out = [head, "", f"   {' '.join(s['do'].split())}", ""]
    if s.get("optional"):
        out += [f"   *Optional:* {s['note']}", ""]
    elif s.get("note"):
        out += [f"   *Note:* {s['note']}", ""]
    ids = step_templates(s)
    if len(ids) == 1:
        out += [f"   Template: {_template_link(templates[ids[0]])}", ""]
    elif ids:
        out += ["   Templates, one per source:", ""] + [f"   - {_template_link(templates[i])}" for i in ids] + [""]
    if s.get("set"):
        out += ["   Set: " + ", ".join(f"`{k}` = `{v}`" for k, v in s["set"].items()), ""]
    if s.get("commands"):
        out += ["   ```bash", *(f"   {line}" for line in s["commands"].strip().splitlines()), "   ```", ""]
    if s.get("verify"):
        out += [f"   **Check:** {s['verify']}", ""]
    return out


def render(guide: dict, templates: dict[str, Template]) -> str:
    out = [f"# {guide['title']}", "", BANNER.format(cloud=guide["cloud"]), "", " ".join(guide["intro"].split()), "",
           "Answer the questions below. Each answer leads to the next question or to one plan: the steps in "
           "order, from checking what you have to cleaning it all up.", ""]
    if guide.get("walkthrough"):
        out += [f"[![Open in Cloud Shell](https://gstatic.com/cloudssh/images/open-btn.svg)]"
                f"({links.cloud_shell_walkthrough(guide['walkthrough'])})", "",
                "The button opens the guided setup in Cloud Shell, with every step below in a side panel.", ""]
    for q in guide["questions"]:
        out += [f"## {q['ask']}", ""]
        if q.get("help"):
            out += [q["help"], ""]
        for o in q["options"]:
            out.append(f"- **{o['label']}** → {_target(guide, o['next'])}")
            if o.get("help"):
                out.append(f"  {o['help']}")
        out.append("")
    for p in guide["plans"]:
        out += [f"## {p['title']}", "", f"**Fits when:** {p['fits']}", "", f"**Why this way:** {p['why']}", ""]
        for r in p.get("ruled_out", []):
            out += [f"**Not chosen:** {r}", ""]
        for n, s in enumerate(resolve(guide, p), 1):
            out += _step(n, s, templates)
    if guide.get("advanced"):
        out += ["## Other templates", "", "No plan above needs these on their own.", ""]
        out += [f"- {_template_link(templates[a['template']])}: {a['why']}" for a in guide["advanced"]] + [""]
    if guide.get("gaps"):
        out += ["## Not covered yet", ""] + [f"- {g}" for g in guide["gaps"]] + [""]
    return "\n".join(out).rstrip() + "\n"
