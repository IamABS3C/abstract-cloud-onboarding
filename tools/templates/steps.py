"""The step-by-step guide: every setup step, written for the console, the command line and Infrastructure Manager.

tools/guides/steps/<cloud>.yml is the one source for the app's step-by-step page (steps.json) and the public
repository's docs/<cloud>/STEP-BY-STEP.md. The roles each step needs come from
tools/gcp-guided-setup/permissions.json, the list the guided script's --grant reads, so the page, the docs and the
script can never ask for different roles. The gate here keeps every command one a person can paste: one command,
on one line, no comment, no shell variable, no <angle> placeholder, a scope on every scoped gcloud command, never a
write of a whole IAM policy; every placeholder is a value the page asks for; every Google link is a reviewed one.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import jsonschema
import yaml

from . import references

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "tools" / "guides" / "steps"
SCHEMA = json.loads((FOLDER / "schema.json").read_text(encoding="utf-8"))
MATRIX = ROOT / "tools" / "gcp-guided-setup" / "permissions.json"
SHOTS = ROOT / "app" / "web" / "public" / "guide"
PATHS = ("console", "cli", "infra")
PATH_LABEL = {"console": "Google Cloud console", "cli": "Command line", "infra": "Infrastructure Manager"}

PLACEHOLDER = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b")
# Words in commands that look like placeholders and are not: Google's own constants.
CONSTANTS = {"ADMIN_READ", "DATA_READ", "DATA_WRITE"}
SCOPED = re.compile(r"^\s*gcloud\s+(?:alpha\s+|beta\s+)?(compute|dns|ids|pubsub|logging|iam|services|scc|asset|network-management|org-policies|infra-manager)\b")
SCOPE_FLAG = re.compile(r"--(project|organization|folder|billing-account)\b|--iam-account=|--deployment=projects/|\bprojects/[^/\s]+/")
SCOPE_FREE = re.compile(r"^\s*gcloud\s+iam\s+roles\s+describe\s+roles/")
NEVER = [(re.compile(r"\bset-iam-policy\b"), "writes a whole IAM policy: add one binding with add-iam-policy-binding"),
         (re.compile(r"^\s*export\s"), "sets a shell variable a later block would need"),
         (re.compile(r"\$[A-Za-z_{]"), "reads a shell variable: write the value in, as a placeholder the page fills"),
         (re.compile(r"<[A-Za-z][\w .-]*>"), "an <angle> placeholder is a shell redirection"),
         (re.compile(r"(^|\s)#"), "a comment: a pasted comment can swallow the command"),
         (re.compile(r"\\\s*$"), "a line continuation")]


class StepsError(Exception):
    pass


def load(path: Path) -> dict:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    errors = sorted(jsonschema.Draft202012Validator(SCHEMA).iter_errors(doc), key=lambda e: list(e.path))
    if errors:
        raise StepsError("; ".join(f"{'/'.join(map(str, e.path)) or '(root)'}: {e.message}" for e in errors))
    return doc


def load_all(folder: Path = FOLDER) -> dict[str, dict]:
    return {d["cloud"]: d for d in (load(p) for p in sorted(folder.glob("*.yml")))}


def matrix() -> dict:
    return json.loads(MATRIX.read_text(encoding="utf-8"))


def items(step: dict, path: str) -> list[dict]:
    """What a step says on a path: its own list, or for Infrastructure Manager the command line's."""
    return step.get(path) or (step.get("cli", []) if path == "infra" else [])


def lines(doc: dict):
    """(where, item) for every item of every path of every step."""
    for s in doc["steps"]:
        for p in PATHS:
            for i, it in enumerate(s.get(p, [])):
                yield f"{doc['cloud']} step {s['id']} {p} {i + 1}", it


def command_problems(cmd: str) -> list[str]:
    out = [why for rx, why in NEVER if rx.search(cmd)]
    if "\n" in cmd.strip():
        out.append("more than one line: one command per item")
    if SCOPED.match(cmd) and not SCOPE_FLAG.search(cmd) and not SCOPE_FREE.match(cmd):
        out.append("a gcloud command on project resources names no --project, --organization or --folder")
    return out


def _when_problems(where: str, when: dict | None, choices: dict[str, set[str]]) -> list[str]:
    out = []
    for k, v in (when or {}).items():
        vals = [v] if isinstance(v, str) else v
        if k not in choices:
            out.append(f"{where}: when names no choice {k!r}")
        else:
            out += [f"{where}: when {k}={x!r} is no option" for x in vals if x not in choices[k]]
    return out


def problems(doc: dict, refs: dict[str, dict] | None = None) -> list[str]:
    refs = references.index() if refs is None else refs
    choices = {c["id"]: {o["id"] for o in c["options"]} for c in doc["choices"]}
    out: list[str] = []
    if choices.get("path") != set(PATHS):
        out.append(f"the first choice must be path, with options {', '.join(PATHS)}")
    keys = {v["key"] for v in doc["values"]}
    for v in doc["values"]:
        # A value goes into a command a person pastes into a shell, so its pattern may only admit plain characters.
        if "[^" in v["pattern"] or re.search(r"(?<!\\)\.(?![^\[]*\])", v["pattern"]):
            out.append(f"value {v['key']}: its pattern must list the characters it allows (no [^...] or bare .), "
                       "so nothing a shell would act on can pass it")
        if not re.fullmatch(v["pattern"], v["example"]):
            out.append(f"value {v['key']}: its example {v['example']!r} does not match its own pattern")
        out += _when_problems(f"value {v['key']}", v.get("when"), choices)
    seen = set()
    for s in doc["steps"]:
        where = f"step {s['id']}"
        if s["id"] in seen:
            out.append(f"{where}: the id is used twice")
        seen.add(s["id"])
        out += _when_problems(where, s.get("when"), choices)
        out += [f"{where}: unknown Google documentation id {d!r}" for d in s["docs"] if d not in refs]
        tpl = s.get("template")
        for name in ([tpl] if isinstance(tpl, str) else list((tpl or {}).values())):
            if not (ROOT / "templates" / doc["cloud"] / name / "template.yml").is_file():
                out.append(f"{where}: no template {name}")

        shown = s.get("when", {}).get("path", list(PATHS))
        for p in [shown] if isinstance(shown, str) else shown:
            if not items(s, p):
                out.append(f"{where}: shown on the {p} path, but says nothing there")
    for where, it in lines(doc):
        out += _when_problems(where, it.get("when"), choices)
        text = " ".join(str(it.get(k, "")) for k in ("say", "run", "paste", "note", "warn", "alt", "open", "label"))
        unknown = sorted(set(PLACEHOLDER.findall(text)) - keys - CONSTANTS)
        # Placeholders are filled from the values form, so each one must be a value the page asks for.
        out += [f"{where}: {u} is not a value the page asks for" for u in unknown]
        if "run" in it:
            out += [f"{where}: {why}: {it['run'][:90]}" for why in command_problems(it["run"])]
        if "shot" in it and not (SHOTS / doc["cloud"] / it["shot"]).is_file():
            out.append(f"{where}: screenshot {it['shot']} is not in app/web/public/guide/{doc['cloud']}/")
    return out


def roles_for(step: dict, m: dict) -> list[dict]:
    """The rows of permissions.json a step shows."""
    perm = step.get("permissions")
    if not perm:
        return []
    want = set(perm.get("steps", [])) or None
    return [r for r in m["roles"] if r["set"] in perm["sets"] and (want is None or want & set(r["steps"]))]


def with_links(doc: dict, refs: dict[str, dict] | None = None) -> dict:
    """The guide as the app reads it: documentation ids become {title, url}, and the role rows are attached."""
    refs = references.index() if refs is None else refs
    m = matrix()
    out = json.loads(json.dumps(doc))
    for s in out["steps"]:
        s["docs"] = [{"title": refs[d]["title"], "url": refs[d]["url"]} for d in s["docs"]]
        s["roles"] = roles_for(s, m)
    out["role_sets"] = m["sets"]
    out["bind"] = {k: v for k, v in m["bind"].items() if k != "about"}
    out["members"] = m["members"]
    return out


# ── docs/public/<cloud>/STEP-BY-STEP.md ──────────────────────────────────────────────────────────────────────

def _when_text(when: dict | None, doc: dict) -> str:
    if not when:
        return ""
    labels = {c["id"]: {o["id"]: o["label"] for o in c["options"]} for c in doc["choices"]}
    parts = []
    for k, v in when.items():
        if k == "path":
            continue
        vals = [v] if isinstance(v, str) else v
        parts.append(" or ".join(labels[k][x] for x in vals))
    return ", ".join(parts)


def _ui(text: str) -> str:
    return re.sub(r"\[\[(.+?)\]\]", r"**\1**", text)


def _item_md(it: dict, doc: dict) -> list[str]:
    cond = _when_text(it.get("when"), doc)
    lead = f"*{cond}:* " if cond else ""
    if "say" in it:
        return [f"{lead}{_ui(it['say'])}", ""]
    if "run" in it:
        return ([f"*{cond}:*", ""] if cond else []) + ["```bash", it["run"], "```", ""]
    if "paste" in it:
        return ([f"*{cond}:*", ""] if cond else []) + ["```text", it["paste"], "```", ""]
    if "note" in it:
        return [f"> {lead}{_ui(it['note'])}", ""]
    if "warn" in it:
        return [f"> **Warning.** {lead}{_ui(it['warn'])}", ""]
    if "open" in it:
        return [f"{lead}Open [{it['label']}]({it['open']}).", ""]
    # The screenshots live in the app, not in the public repository.
    return [f"{lead}*Screenshot in the app: {it['alt']}.*", ""]


def _role_rows(rows: list[dict], m: dict) -> list[str]:
    out = ["| Who | Role | Where | Needed | For |", "|---|---|---|---|---|"]
    where = {"scope": "the organization, folder or project of the sink", "project": "the logging project",
             "billing": "the billing account", "service_account": "the Infrastructure Manager service account"}
    for r in rows:
        scopes = f" ({', '.join(r['scopes'])} scope)" if r.get("scopes") else ""
        why = r["why"].replace("{scope_name}", "scope")
        out.append(f"| {m['sets'][r['set']]['title']} | `{r['role']}` {r['title']}{scopes} | {where[r['kind']]} | "
                   f"{r['need']} | {why} |")
    return out + [""]


def render(doc: dict, refs: dict[str, dict] | None = None) -> str:
    refs = references.index() if refs is None else refs
    m = matrix()
    out = [f"# {doc['title']}", "",
           "<!-- Generated from tools/guides/steps/gcp.yml by `python -m tools.templates generate`. Edit that file. -->", "",
           doc["intro"].strip(), "",
           "The same guide, with your own values filled into every command and every click, is in the onboarding app.",
           "Every placeholder in CAPITALS below is one of these values:", "",
           "| Value | What it is | Example |", "|---|---|---|"]
    out += [f"| `{v['key']}` | {v['label']}{('. ' + v['help']) if v.get('help') else ''} | `{v['example']}` |" for v in doc["values"]]
    out += [""]
    for c in doc["choices"]:
        out += [f"**{c['ask']}**", ""] + [f"- **{o['label']}.** {o['help']}" for o in c["options"]] + [""]
    out += ["## Steps", ""] + [f"{i}. [{s['title']}](#{_slug(s['title'])})" for i, s in enumerate(doc["steps"], 1)] + [""]
    for i, s in enumerate(doc["steps"], 1):
        cond = _when_text(s.get("when"), doc)
        paths = s.get("when", {}).get("path", list(PATHS))
        paths = [paths] if isinstance(paths, str) else paths
        out += [f"## {s['title']}", ""]
        meta = [f"Step {i}"] + ([f"guided script step {s['script_step']}"] if s.get("script_step") else []) \
            + (["optional"] if s.get("optional") else []) + ([f"only for: {cond}"] if cond else []) \
            + ([f"only with {PATH_LABEL[paths[0]]}"] if len(paths) == 1 else [])
        out += [f"*{' · '.join(meta)}*", "", s["lede"].strip(), ""]
        rows = roles_for(s, m)
        if rows:
            out += ["### Who needs what", ""] + _role_rows(rows, m)
        for p in paths:
            its = items(s, p)
            if its:
                out += [f"### {PATH_LABEL[p]}", ""]
                for it in its:
                    out += _item_md(it, doc)
        tpl = s.get("template")
        if isinstance(tpl, str):
            out += [f"The Terraform template that does the same: [`{tpl}`](../../templates/gcp/{tpl}/README.md).", ""]
        elif tpl:
            out += ["The Terraform template that does the same: " + ", ".join(
                f"[`{tpl[k]}`](../../templates/gcp/{tpl[k]}/README.md) ({k})" for k in ("organization", "folder", "project")) + ".", ""]
        if s.get("check"):
            out += ["### How you know it worked", "", _ui(s["check"].strip()), ""]
        if s.get("trouble"):
            out += ["### If it does not", "", "| If | Then |", "|---|---|"] + \
                   [f"| {t['if']} | {_ui(t['then'])} |" for t in s["trouble"]] + [""]
        out += ["Google documentation: " + " · ".join(f"[{refs[d]['title']}]({refs[d]['url']})" for d in s["docs"]), ""]
    return "\n".join(out).rstrip() + "\n"


def _slug(heading: str) -> str:
    return re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")


def pages(root: Path = ROOT) -> dict[Path, str]:
    folder = root / "tools" / "guides" / "steps"
    if not folder.is_dir():
        return {}
    return {root / "docs" / "public" / cloud / "STEP-BY-STEP.md": render(d) for cloud, d in load_all(folder).items()}
