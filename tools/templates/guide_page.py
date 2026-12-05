"""docs/public/<cloud>/GUIDE.md, rendered from tools/guides/<cloud>.yml.

The page and the app's /setup pages read the same data, so the questions, the plans and the order
of their steps can never disagree. Template links are absolute URLs on the public mirror, because
the page sits at a different depth here (docs/public/<cloud>) than it does there (docs/<cloud>).
"""
from __future__ import annotations

import re

from . import links, references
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


def plan_path(guide: dict, plan_id: str) -> list[int] | None:
    """The answers (option indexes) that lead from the first question to a plan, or None. The app's
    pathToPlan in app/web/src/guides.ts does the same, so the two links always agree."""
    questions = {q["id"]: q for q in guide["questions"]}

    def search(qid: str, seen: frozenset) -> list[int] | None:
        q = questions.get(qid)
        if q is None or qid in seen:
            return None
        for i, o in enumerate(q["options"]):
            if o["next"] == f"plan:{plan_id}":
                return [i]
            if not o["next"].startswith("plan:"):
                rest = search(o["next"], seen | {qid})
                if rest is not None:
                    return [i, *rest]
        return None
    return search(guide["start"], frozenset())


def plan_url(guide: dict, plan_id: str) -> str | None:
    path = plan_path(guide, plan_id)
    return None if path is None else f"{links.APP_URL}/setup/{guide['cloud']}?a={'.'.join(map(str, path))}"


def _template_link(t: Template) -> str:
    return f"[{t.title}]({links.public_links(t)['repo']})"


def _prose(text: str) -> str:
    """One line of step prose for Markdown. A placeholder such as <org-id> is an HTML tag to a Markdown
    renderer, and GitHub drops the tags it does not know, so `--organization=<org-id>` showed as
    `--organization=`. Commands sit in code fences and are left alone."""
    return " ".join(text.split()).replace("<", "&lt;")


def doc_line(docs: list[dict]) -> str:
    """One line of links, page titles as the text. A title can hold a comma, so they are not comma-separated."""
    notes = " ".join(n for d in docs if (n := references.note(d["url"])))
    return "Google documentation: " + " · ".join(f"[{d['title']}]({d['url']})" for d in docs) + (f". {notes}" if notes else "")


def installer_block(t: Template) -> list[str]:
    """The Guided installer text and commands for a template with guided_installer: clone the public mirror, then run
    the script from its folder. generate.py puts the same lines in the template's README."""
    g = t.raw["guided_installer"]
    if not (t.path / g["script"]).is_file():
        raise ValueError(f"{t.cloud}/{t.id}: guided_installer script {g['script']!r} is not in the template folder")
    folder, name = g["script"].rsplit("/", 1)
    home = links.home_repo(t)
    repo = home.split("/")[1]
    return [" ".join(g["text"].split()), "",
            "In Azure Cloud Shell (PowerShell), or in PowerShell 7.2 or later with the Azure CLI signed in:", "",
            "```powershell",
            f"git clone https://github.com/{home}",
            f"cd {repo}/{links.home_path(t, folder)}",
            f"./{name}",
            "```", "",
            "To run it again with the same choices, without prompts:", "",
            "```powershell",
            f"./{name} {g['replay']}",
            "```", ""]


def _step(n: int, s: dict, templates: dict[str, Template], refs: dict[str, dict]) -> list[str]:
    head = f"{n}. **{STAGES[s['stage']]}{' (optional)' if s.get('optional') else ''}.** {s['who']}, in {s['where']}."
    out = [head, "", f"   {_prose(s['do'])}", ""]
    if s.get("warning"):
        out += [f"   > **This changes:** {_prose(s['warning'])}", ""]
    if s.get("optional"):
        out += [f"   *Optional:* {_prose(s['note'])}", ""]
    elif s.get("note"):
        out += [f"   *Note:* {_prose(s['note'])}", ""]
    ids = step_templates(s)
    if len(ids) == 1:
        out += [f"   Template: {_template_link(templates[ids[0]])}", ""]
    elif ids:
        out += ["   Templates, one per source:", ""] + [f"   - {_template_link(templates[i])}" for i in ids] + [""]
    if s.get("set"):
        # A bool as the template takes it (false), never Python's False.
        out += ["   Set: " + ", ".join(f"`{k}` = `{str(v).lower() if isinstance(v, bool) else v}`"
                                     for k, v in s["set"].items()), ""]
    if s.get("commands"):
        out += ["   ```bash", *(f"   {line}" for line in s["commands"].strip().splitlines()), "   ```", ""]
    if s.get("abstract"):
        a = s["abstract"]
        # A list, not a table: a table inside a numbered step does not render on every Markdown viewer.
        # Some console names already end in "Integration"; never print "Integration integration".
        kind = "" if a["integration"].lower().endswith("integration") else " integration"
        out += [f"   In Abstract, add the **{a['integration']}**{kind} and fill in:", "",
                *(f"   - **{f['field']}:** {_prose(f['value'])}" for f in a["fields"]), ""]
    if s.get("verify"):
        out += [f"   **Check:** {_prose(s['verify'])}", ""]
    if s.get("docs"):
        out += [f"   {doc_line(references.resolve(s['docs'], refs, f'step {n}'))}", ""]
    return out


def _installer_templates(guide: dict, templates: dict[str, Template]) -> list[Template]:
    """The templates this guide names, plans first and then its other templates, that have a guided installer."""
    ids: list[str] = []
    for p in guide.get("plans", []):
        for st in resolve(guide, p):
            ids += step_templates(st)
    ids += [a["template"] for a in guide.get("advanced", [])]
    seen = list(dict.fromkeys(ids))
    return [templates[i] for i in seen if i in templates and templates[i].raw.get("guided_installer")]


def render(guide: dict, templates: dict[str, Template], refs: dict[str, dict] | None = None) -> str:
    refs = references.index() if refs is None else refs
    out = [f"# {guide['title']}", "", BANNER.format(cloud=guide["cloud"]), "", " ".join(guide["intro"].split()), "",
           "Answer the questions below. Each answer leads to the next question or to one plan: the steps in "
           "order, from checking what you have to cleaning it all up. The same questions are in the "
           f"[onboarding app]({links.APP_URL}/setup/{guide['cloud']}), which gives each plan a link you can share.", ""]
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
        if (url := plan_url(guide, p["id"])):
            out += [f"[Open this plan in the onboarding app]({url}). To send someone this plan, share this link.", ""]
        for r in p.get("ruled_out", []):
            out += [f"**Not chosen:** {r}", ""]
        for n, s in enumerate(resolve(guide, p), 1):
            out += _step(n, s, templates, refs)
    if guide.get("advanced"):
        out += ["## Other templates", "", "No plan above needs these on their own.", ""]
        out += [f"- {_template_link(templates[a['template']])}: {a['why']}" for a in guide["advanced"]] + [""]
    installers = _installer_templates(guide, templates)
    if installers:
        out += ["## Guided installer", ""]
        for t in installers:
            out += [f"For {_template_link(t)}:", "", *installer_block(t)]
    if guide.get("not_collected"):
        out += ["## Not collected by Abstract yet", "",
                "Abstract does not keep these records today, so deploying one of these templates costs money in the "
                "cloud and adds nothing in Abstract.", ""]
        out += [f"- {_template_link(templates[a['template']])}: {a['why']}" for a in guide["not_collected"]] + [""]
    if guide.get("gaps"):
        out += ["## Not covered yet", ""] + [f"- {g}" for g in guide["gaps"]] + [""]
    return "\n".join(out).rstrip() + "\n"
