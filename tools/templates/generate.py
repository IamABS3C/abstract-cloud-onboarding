"""Write, or check, every generated file. Generated files are never edited by hand."""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

import yaml

from . import guide_page, guides, homes, links, references, sentinel, steps
from .model import Template, load_all
from .params import compile_bicep

BANNER = "<!-- Generated from template.yml by `python -m tools.templates generate`. Do not edit. -->"


def _page_has_anchor(page: str, anchor: str) -> bool:
    """True when a site guide page has an element with this id or a view (data-view) of this name: the targets its hash router
    opens. An old-id alias in the router does not count; a README links the real name."""
    return bool(re.search(rf'(?<![\w-])(?:id|data-view)="{re.escape(anchor)}"', page))


def compile_arm(t: Template) -> str:
    return json.dumps(compile_bicep(t.path / "main.bicep"), indent=2) + "\n"


def _example(p) -> object:
    if p.secret or p.type == "securestring":
        return f"<{p.name}>"
    if p.example is not None:
        return p.example
    if p.default is not None and not (isinstance(p.default, str) and p.default.startswith("[")):
        return p.default
    return f"<{p.name}>"


def _cell(text: str) -> str:
    """Prose for a table cell or list item: HTML-escaped, except inside `code` spans, which
    GitHub renders literally (an escaped entity there would show as text)."""
    parts = " ".join(str(text).split()).split("`")
    if len(parts) % 2 == 0:                       # unbalanced backtick: treat it all as prose
        parts = ["`".join(parts)]
    out = [seg if i % 2 else html.escape(seg, quote=False) for i, seg in enumerate(parts)]
    return "`".join(out).replace("|", "\\|")


def _code(text: str) -> str:
    """A code span for a table cell. GitHub does not decode entities inside a code span, so
    the command keeps its real characters; only `|` is escaped, and a backtick in the command
    widens the fence so the span is not cut short."""
    body = " ".join(str(text).split()).replace("|", "\\|")
    if "`" in body:
        return f"`` {body} ``"
    return f"`{body}`"


def _verify_table(rows: list[dict]) -> list[str]:
    """The Verify table. A one-line command sits in its cell; a multi-line one cannot, because a
    table cell is one line and folding it there joins every command into one (a `PROBE=...` assignment
    became a prefix and each later command an argument to the first). Its cell says "see below", and
    the commands follow the table as a fenced block under the check's name, one command per line."""
    out = ["| Check | Command | Healthy when |", "|---|---|---|"]
    blocks: list[str] = []
    for v in rows:
        cmd = str(v.get("command") or "").strip()
        lines = [line.strip() for line in cmd.splitlines() if line.strip()]
        if len(lines) > 1:
            cell = "see below"
            blocks += ["", f"**{_cell(v['check'])}:**", "", "```bash", *lines, "```"]
        else:
            cell = _code(cmd) if cmd else ""
        out.append(f"| {_cell(v['check'])} | {cell} | {_cell(v.get('healthy', ''))} |")
    return out + blocks


def _cfn_value(v: object) -> str:
    """The AWS CLI parameters-file format has only ever a string ParameterValue, even for a
    List<...>/CommaDelimitedList parameter (which CloudFormation parses by splitting on commas)
    or a boolean-by-convention one. str(v) on a Python list or bool prints the Python repr
    ("['a', 'b']", "True") into the file verbatim -- not valid CFN input."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (list, tuple)):
        return ",".join(str(x) for x in v)
    return str(v)


def _tfvalue(v: object) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, (list, dict)):
        return json.dumps(v)
    return json.dumps(str(v))


def _params_example(t: Template, arm: dict | None) -> tuple[str, str] | None:
    if t.cloud == "azure":
        keep = [p for p in t.parameters if p.required or p.example is not None]
        doc = {"$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#",
               "contentVersion": "1.0.0.0",
               "parameters": {p.name: {"value": _example(p)} for p in keep}}
        return "parameters.example.json", json.dumps(doc, indent=2) + "\n"
    if t.cloud == "aws" and "cloudformation" in t.formats:
        doc = [{"ParameterKey": p.name, "ParameterValue": _cfn_value(_example(p))} for p in t.parameters]
        return "parameters.example.json", json.dumps(doc, indent=2) + "\n"
    if t.cloud == "aws" and "terraform" not in t.formats:
        return None  # a script-only AWS template (a wrapper around a sibling) has no parameters file of its own
    if t.cloud == "gcp":
        return "terraform.tfvars.example", _tfvars(t)
    lines = [f"{p.name} = {_tfvalue(_example(p))}" for p in t.parameters]
    return "terraform.tfvars.example", "\n".join(lines) + "\n"


def _tfvars(t: Template) -> str:
    """Each variable's description as `#` lines above it; a required one set to its example, or else to its name in
    UPPERCASE (a placeholder deploy.sh refuses, and a shell never reads as a redirection), an optional one commented out
    at its example or default, so copying the file to terraform.tfvars changes nothing the customer did not choose."""
    blocks = []
    for p in t.parameters:
        words, lines, line = " ".join(str(p.description).split()).split(" "), [], "#"
        for w in words:
            if len(line) + 1 + len(w) > 100 and line != "#":
                lines.append(line)
                line = "#"
            line += " " + w
        lines.append(line)
        if p.secret or p.type == "securestring":
            lines.append(f"{p.name} = {_tfvalue(p.name.upper())}")           # a secret is never written down
        elif p.required:
            lines.append(f"{p.name} = {_tfvalue(p.example if p.example is not None else p.name.upper())}")
        else:
            shown = p.example if p.example is not None else p.default
            lines.append(f"# {p.name} = {'null' if shown is None else _tfvalue(shown)}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


# What each Azure deploy.sh takes before its own flags, by deployment scope.
AZURE_SCOPE_ARGS = {"resource-group": "RESOURCE_GROUP", "subscription": "LOCATION",
                    "management-group": "MANAGEMENT_GROUP_ID LOCATION", "tenant": "LOCATION"}


# The official Abstract lockup, from the mirror's docs/brand (docs/public/brand here): white on GitHub's dark theme,
# black on the light one. Byte copies of the official files; never redrawn.
# A destination kit's README loads them from its own home (homes.json maps docs/public/brand there).
def readme_logo(t: Template) -> str:
    black = homes.raw_file("docs/public/brand/abstract-logo-black.svg") if homes.home_of_template(t.id) == "destinations" \
        else f"https://raw.githubusercontent.com/{links.MIRROR}/{links.BRANCH}/docs/brand/abstract-logo-black.svg"
    white = black.replace("abstract-logo-black.svg", "abstract-logo-white.svg")
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="{white}">'
            f'<img src="{black}" alt="Abstract Security" height="40"></picture>')



def _readme(t: Template) -> str:
    r = t.raw
    out = [f"# {t.title}", "", BANNER, ""]
    if r.get("not_for_customers"):
        out += ["> [!WARNING]", f"> {_cell(r['not_for_customers'])}", ""]
    if r.get("not_kept_by_abstract"):
        out += ["> [!WARNING]", f"> {_cell(r['not_kept_by_abstract'])}", ""]
    if r.get("abstract_requires"):
        out += ["> [!NOTE]", f"> {_cell(r['abstract_requires'])}", ""]
    # After the callouts, which open the README by contract. Only where publish ships the lockups (docs/public/brand),
    # so the README never links a file the mirror lacks.
    brand = t.path.parents[2] / "docs" / "public" / "brand"
    if all((brand / f"abstract-logo-{v}.svg").is_file() for v in ("black", "white")):
        out += [readme_logo(t), ""]
    out += [r["summary"], "",
           f"**Cloud:** {t.cloud} · **Role:** {t.role} · **Scope:** {r['scope']}", ""]
    if (t.path / "diagram.png").is_file():
        # Rendered by tools/diagrams/render.py; diagram.drawio beside it opens in diagrams.net.
        out += [f"![How {_cell(t.title)} fits together](diagram.png)", "",
                "Editable source: [diagram.drawio](diagram.drawio)", ""]
    if r.get("when_to_use"):
        out += ["## When to use", "", _cell(r["when_to_use"]), ""]
        if r.get("when_not_to_use"):
            out += [f"**Not for:** {_cell(r['when_not_to_use'])}", ""]
    if (t.path.parents[2] / "docs" / "public" / t.cloud / "GUIDE.md").is_file():
        out += [f"Not sure this is the right one, or what to deploy before it? Answer a few questions in "
                f"[the setup guide](https://github.com/{links.MIRROR}/blob/{links.BRANCH}/docs/{t.cloud}/GUIDE.md).", ""]
    if r.get("site_guide"):
        folder, _, tab = r["site_guide"].partition("#")
        page = t.path.parents[2] / "docs" / "public" / folder / "index.html"
        if not page.is_file():
            raise ValueError(f"{t.cloud}/{t.id}: site_guide {r['site_guide']!r} has no docs/public/{folder}/index.html")
        if tab and not _page_has_anchor(page.read_text(encoding="utf-8"), tab):
            raise ValueError(f"{t.cloud}/{t.id}: site_guide {r['site_guide']!r}: docs/public/{folder}/index.html has no "
                             f"id or view named {tab!r}, so the link would open the page at its start")
        out += [f"**Step by step, with a screenshot of every screen:** [the setup guide for this template]"
                f"({homes.guide_site(folder)}{'#' + tab if tab else ''}).", ""]
    if not r.get("not_for_customers"):
        # A build input (not_for_customers) gets no Deploy section: no button and no deploy.sh command.
        out += _deploy_section(t)
    if r.get("guided_installer"):
        out += ["## Guided installer", "", *guide_page.installer_block(t)]
    if r.get("prerequisites"):
        out += ["## Prerequisites", ""] + [f"- {_cell(x)}" for x in r["prerequisites"]] + [""]
    if r.get("cost"):
        out += ["## Cost", "", _cell(r["cost"]), ""]
    out += ["## Parameters", "", "| Name | Type | Required | Description | Find it |", "|---|---|---|---|---|"]
    for p in t.parameters:
        find = _code(p.find_it) if p.find_it else ""
        out.append(f"| `{p.name}` | {p.type} | {'yes' if p.required else 'no'} | {_cell(p.description)} | {find} |")
    out += ["", "## Permissions", ""] + [f"- **{_cell(x['role'])}** on {_cell(x['where'])}: {_cell(x['why'])}" for x in r["permissions"]]
    out += ["", "## Creates", ""] + [f"- {_cell(x)}" for x in r["creates"]]
    out += ["", "## Never touches", ""] + [f"- {_cell(x)}" for x in r["never_touches"]]
    out += ["", "## Outputs", ""] + [f"- `{o}`" for o in t.outputs]
    # the same files params.check validates and publish SUBDIR_GLOBS ships
    examples = sorted((t.path / "examples").glob("*.parameters.json")) if (t.path / "examples").is_dir() else []
    if examples:
        out += ["", "## Example parameter profiles", ""] + [f"- `{e.name}`" for e in examples if e.is_file()]
    if r.get("verify"):
        rows = [v for v in r["verify"] if isinstance(v, dict)]
        plain = [v for v in r["verify"] if isinstance(v, str)]
        out += ["", "## Verify", ""]
        used = sorted({v for r in rows for v in re.findall(r'\$([A-Z][A-Z_]*)\b', str(r.get("command", "")))})
        if t.cloud == "gcp" and used:
            # A shell reads <log-project-id> as a redirection, so the commands use the guided setup's answers.
            names = ", ".join(used[:-1]) + " and " + used[-1] if len(used) > 1 else used[0]
            out += [f"These read, and change nothing. They use {names} from the guided setup's answers: run "
                    "`source ~/.abstract-gcp-setup.env` first, or `export` each one. An UPPERCASE word such as "
                    "YOUR_BUCKET or BILLING_ACCOUNT_ID is yours to replace.", ""]
        if rows:
            out += _verify_table(rows)
        if rows and plain:
            out.append("")
        if plain:
            out += ["```bash"] + plain + ["```"]
    if r.get("references"):
        out += ["", "## Google documentation", "", *_doc_list(t)]
    return "\n".join(out) + "\n"


def _deploy_section(t: Template) -> list[str]:
    """The Deploy section: the buttons the template has, then its deploy.sh commands."""
    r = t.raw
    out: list[str] = []
    out += ["## Deploy", ""]
    # A tenant-scope deployment from a plain template-URI portal button is unproven (spec footnote
    # dagger), so at tenant scope the button appears only with a declared portal form.
    button = False
    if (azure := links.azure_button(t)) is not None:
        out += [f"[![Deploy to Azure](https://aka.ms/deploytoazurebutton)]({azure})", ""]
        button = True
    if (launch := links.launch_stack_url(t)) is not None:
        out += [f"[![Launch Stack]({links.LAUNCH_BADGE})]({launch})", "",
                f"Opens the CloudFormation console in {links.LAUNCH['region']}. For another Region, change "
                f"`{links.LAUNCH['region']}` in both places in the link, or use the Region picker in the onboarding app.", ""]
        button = True
    if "cloud-shell" in t.formats:
        out += [f"[![Open in Cloud Shell](https://gstatic.com/cloudssh/images/open-btn.svg)]({links.cloud_shell(t)})", ""]
        button = True
    if "script" in t.formats and t.cloud == "azure" and r["scope"] in AZURE_SCOPE_ARGS:
        # The live test (2026-10-25) found `./deploy.sh` alone fails on the missing scope argument, and nothing said
        # that it only previews, or that a resource group must exist first.
        args = AZURE_SCOPE_ARGS[r["scope"]]
        cmds = (["az group create -n RESOURCE_GROUP -l LOCATION   # skip if it exists"] if r["scope"] == "resource-group" else [])
        out += [f"{'Or from' if button else 'From'} a shell, in this folder:", "", "```bash", *cmds, f"./deploy.sh {args}",
                f"./deploy.sh {args} --yes", "```", "",
                f"`./deploy.sh {args}` previews the change with what-if and changes nothing; adding `--yes` deploys. "
                "Add `--parameters NAME=VALUE` after the scope to override a parameter.", ""]
    elif "script" in t.formats:
        out += [f"{'Or from' if button else 'From'} a shell, in this folder:", "", "```bash", "./deploy.sh", "```", ""]
        if t.cloud == "gcp":
            out += ["In Cloud Shell, create `backend.tf` first (TUTORIAL.md, the Terraform section, step 1): the session's "
                    "files, Terraform state included, are deleted when it ends, so `./deploy.sh` stops there without it.", ""]
    return out


def _doc_list(t: Template) -> list[str]:
    """Google's pages on what the template builds, page titles as link text, with a line saying whose
    pages they are: the Terraform registry pages are the provider's, not Google's."""
    docs = references.resolve(t.raw["references"], references.index(), f"{t.cloud}/{t.id}")
    tf = any("registry.terraform.io" in d["url"] for d in docs)
    intro = ("Google's own pages on what this template sets up" +
             (", and the Terraform provider's pages for the resources it creates:" if tf else ":"))
    return [intro, "", *(f"- [{d['title']}]({d['url']})" + (f". {n}" if (n := references.note(d["url"])) else "")
                         for d in docs)]


def expected_files(t: Template, arm: dict | None = None) -> dict[str, str]:
    files: dict[str, str] = {}
    if t.assembled is not None:
        # banner + dump(specialize(load(assemble.from), assemble.set)), computed by model at load
        files["template.yaml"] = t.assembled
    if t.cloud == "azure" and "bicep" in t.formats:
        text = json.dumps(arm, indent=2) + "\n" if arm is not None else compile_arm(t)
        if "arm" in t.formats:
            files["azuredeploy.json"] = text
    elif t.cloud == "azure" and "arm" in t.formats:
        # authored ARM (a content-pack mainTemplate.json): a byte copy, so every link and ARM-TTK stays uniform
        files["azuredeploy.json"] = (t.path / "mainTemplate.json").read_text(encoding="utf-8")
    example = _params_example(t, arm)
    if example:
        files[example[0]] = example[1]
    files["README.md"] = _readme(t)
    tutorial = _tutorial(t)
    if tutorial is not None:
        files["TUTORIAL.md"] = tutorial
    return files


def _guide_pages(root: Path) -> dict[Path, str]:
    """docs/public/<cloud>/GUIDE.md for each tools/guides/<cloud>.yml beside this templates root."""
    folder = root.parent / "tools" / "guides"
    if not folder.is_dir():
        return {}
    templates = {t.id: t for t in load_all(root)}
    return {root.parent / "docs" / "public" / cloud / "GUIDE.md": guide_page.render(g, templates)
            for cloud, g in guides.load_all(folder).items()}


def run(root: Path, check: bool) -> list[str]:
    changed: list[str] = []
    # Guide pages first: a template README links to its cloud's guide only once the page exists.
    for target, content in {**_guide_pages(root), **steps.pages(root.parent)}.items():
        if target.is_file() and target.read_text(encoding="utf-8") == content:
            continue
        changed.append(str(target.relative_to(root.parent)))
        if not check:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
    # Sentinel modules before the templates: the Sentinel templates embed the generated route file when they compile.
    modules = root / "azure" / "_modules" / "sentinel"
    if modules.is_dir():
        for name, content in sentinel.expected_files(modules).items():
            target = modules / name
            if target.is_file() and target.read_text(encoding="utf-8") == content:
                continue
            changed.append(f"{root.name}/azure/_modules/sentinel/{name}")
            if not check:
                target.write_text(content, encoding="utf-8")
    for t in load_all(root):
        for rel, content in expected_files(t).items():
            target = t.path / rel
            current = target.read_text(encoding="utf-8") if target.is_file() else None
            if current == content:
                continue
            changed.append(f"{t.cloud}/{t.id}/{rel}")
            if not check:
                target.write_text(content, encoding="utf-8")
    return changed


# ── GCP Cloud Shell tutorials ────────────────────────────────────────────────
# A tutorial is written by hand, except its shared sections, which sit between
# <!-- abstract:<name> --> markers and are generated here. They used to be copied by hand,
# and the copies drifted: three ways to deploy offered as equals, and a Terraform path that
# wrote a partial terraform.tfvars through a heredoc, stopped at `terraform plan`, and kept
# its state in a session Google deletes. One generator means one way, complete, everywhere.
#
# The Terraform path is three generated blocks, so a page can say in its own words what goes in
# terraform.tfvars (between `terraform` and `tfapply`, once the file exists) and what to do after the apply
# (between `tfapply` and `tfremove`). Nothing about Terraform appears before the Terraform heading on a page
# whose default path is the guided script (review of 2026-10-12, G4).
_BLOCK = re.compile(r"<!-- abstract:(\w+) -->.*?<!-- /abstract:\1 -->", re.S)
_GUIDE = Path(__file__).resolve().parents[1] / "guides" / "gcp.yml"


def _guide_steps() -> list[dict]:
    if not _GUIDE.is_file():
        return []
    g = yaml.safe_load(_GUIDE.read_text(encoding="utf-8"))
    return [*g.get("before", []), *g.get("after", []), *(s for p in g.get("plans", []) for s in p["steps"])]


def guided_step(t: Template) -> int | None:
    """The guided setup step that deploys this template, from tools/guides/gcp.yml, or None."""
    for s in _guide_steps():
        m = re.search(r"--step (\d+)", s.get("commands", ""))
        if s.get("template") == t.id and m:
            return int(m.group(1))
    return None


# Why a page the guided script does not deploy uses Terraform, when no guide card gives a "This step uses Terraform,
# because" reason of its own (a template listed in the guide but not planned). The guide's card wins when it has one.
_TF_WHY = {
    "gcp-source-network-threat-logs": "the guided setup script builds only the audit-log sink, and this is a second "
                                      "sink with its own filter and topic",
    "gcp-source-security-command-center-findings": "Security Command Center publishes through a notification config "
                                                   "of its own, not a log sink, and the guided setup script builds only "
                                                   "the sink",
    "gcp-source-asset-and-iam-changes": "Cloud Asset Inventory publishes through an organization feed of its own, not "
                                        "a log sink, and the guided setup script builds only the sink",
}


def terraform_why(t: Template) -> str | None:
    """Why a page the guided script does not deploy uses Terraform: the guide card's own sentence, else _TF_WHY."""
    for s in _guide_steps():
        do = " ".join(str(s.get("do", "")).split())
        if s.get("template") == t.id and do.startswith("This step uses Terraform, because "):
            return "This page" + do[len("This step"):].split(". ", 1)[0].rstrip(".") + "."
    why = _TF_WHY.get(t.id)
    return f"This page uses Terraform, because {why}." if why else None


def _deploy_steps(step: int) -> list[int]:
    """The guided steps a tutorial runs. The pipeline (step 4) cannot stand alone: it stops without
    the logging project from step 3, and Abstract cannot read it without the account from step 5."""
    if step == 4:
        return [3, 4, 5, 9, 10]
    # Workspace: in a fresh session step 7 stops at "finish step 3 first", and step 3 needs the scope from
    # step 1. Step 10 prints the values for Abstract and the key download.
    if step == 7:
        return [1, 3, 7, 10]
    return [step]


def _deploy_intro(step: int) -> str:
    how = "Each step prints its commands, asks before it changes anything, and checks the result. Run it again " \
          "at any time: it only adds what is missing. [Clean up](#clean-up), below, undoes what it made."
    if step == 4:
        return ("Run script steps 3, 4 and 5 of the guided setup: the logging project, then the pipeline, then the "
                "account Abstract reads with. Script step 4 prints the sink's filter before it asks to create the sink. "
                "Script step 9 then sends a test event and checks it reaches the topic from the sink, and script step 10 "
                "prints the values to enter in Abstract and the commands that download the key from this temporary "
                f"session. Delete every copy of the key once Abstract has it. {how}")
    if step in (6, 8):
        return (f"Run script step {step} of the guided setup. It needs the log pipeline from script steps 3 to 5; "
                f"run those first. {how}")
    if step == 7:
        return ("Run script steps 1, 3, 7 and 10 of the guided setup: your scope, the logging project, then the "
                "Workspace account. Script step 7 prints the Client ID and the scope a Workspace super admin enters, "
                "and script step 10 prints the values to enter in Abstract and the commands that download its key from "
                f"this temporary session. Delete every copy of the key once Abstract has it. {how}")
    return f"Run script step {step} of the guided setup. {how}"


# ── Removing what Terraform built ────────────────────────────────────────────
# The topic, subscription and sink carry a hard-coded prevent_destroy, so a bare `terraform destroy` is
# refused. The removal text is derived from the modules a template calls, never written per template.
# Every value comes from the guided setup's answers file (sourced in the Terraform section) or is an uppercase
# placeholder the text names: a shell reads <org-id> as a redirection from a file called org-id.
_SINK_FLAG = {"organization": '--organization="$ORG_ID"', "folder": '--folder="$SCOPE_ID"',
              "project": '--project="$SCOPE_ID"', "billing_account": "--billing-account=BILLING_ACCOUNT_ID"}
_REF = re.compile(r"\$\{var\.(\w+)\}")


def _hcl_blocks(folder: Path, kind: str) -> dict:
    import hcl2
    out: dict = {}
    for f in sorted(folder.glob("*.tf")):
        with f.open(encoding="utf-8") as fh:
            for block in hcl2.load(fh).get(kind, []):
                for key, body in block.items():
                    if kind in ("resource", "data"):   # {type: {name: body}}, several blocks per type
                        out.setdefault(key, {}).update(body)
                    else:
                        out[key] = body
    return out


def _modules(t: Template) -> list[tuple[str, dict, Path]]:
    """(name, call arguments, module folder) for each local module the template calls."""
    if not (t.path / "main.tf").is_file():
        return []
    out = []
    for name, args in _hcl_blocks(t.path, "module").items():
        folder = (t.path / args.get("source", "")).resolve()
        if folder.is_dir():
            out.append((name, args, folder))
    return out


def _value(t: Template, args: dict, folder: Path, expr: str) -> str | None:
    """A module attribute that is var.X, resolved through the call to a literal or the template's default."""
    m = _REF.fullmatch(str(expr))
    if not m:
        return str(expr)
    arg = args.get(m.group(1))
    if arg is None:
        return _hcl_blocks(folder, "variable").get(m.group(1), {}).get("default")
    m = _REF.fullmatch(str(arg))
    if not m:
        return str(arg)
    p = next((p for p in t.parameters if p.name == m.group(1)), None)
    return None if p is None else (p.default if p.default is not None else p.example)


def _protected(t: Template) -> list[tuple[str, str, str | None, str | None]]:
    """(address, resource type, resource name value, sink scope) for each prevent_destroy resource built."""
    out = []
    for name, args, folder in _modules(t):
        for rtype, instances in _hcl_blocks(folder, "resource").items():
            for rname, body in instances.items():
                if not any(lc.get("prevent_destroy") is True for lc in body.get("lifecycle", [])):
                    continue
                address, scope = f"module.{name}.{rtype}.{rname}", None
                if "count" in body:
                    m = re.search(r'var\.sink_scope == "(\w+)"', str(body["count"]))
                    if m:
                        scope = m.group(1)
                        if _value(t, args, folder, "${var.sink_scope}") != scope:
                            continue
                    address += "[0]"
                out.append((address, rtype, _value(t, args, folder, body.get("name", "")), scope))
    order = {"google_pubsub_topic": 0, "google_pubsub_subscription": 1}
    return sorted(out, key=lambda r: order.get(r[1], 2))


def protected_addresses(t: Template) -> list[str]:
    return [a for a, *_ in _protected(t)]


def _kept_buckets(t: Template) -> bool:
    """Whether the template builds a Cloud Storage bucket Terraform cannot delete while it holds objects."""
    return any(body.get("force_destroy") is False
               for _, _, folder in _modules(t)
               for body in _hcl_blocks(folder, "resource").get("google_storage_bucket", {}).values())


def _no_audit_streams(t: Template) -> bool:
    """Whether the template routes no audit logs by default (network threats: the audit-log pipeline has them)."""
    return any(p.name == "audit_streams" and p.default == [] for p in t.parameters)


def _audit_config(t: Template) -> bool:
    return any(name == "audit_config" for name, *_ in _modules(t))


def _other_sinks(t: Template) -> list[tuple[str, str]]:
    """When the template takes sink_scope as a variable, the (address, gcloud scope flag) of each sink the
    other allowed scopes would build. The removal commands are written for the default scope."""
    out = []
    for name, args, folder in _modules(t):
        ref = _REF.fullmatch(str(args.get("sink_scope", "")))
        if not ref:
            continue
        chosen = _value(t, args, folder, "${var.sink_scope}")
        rule = str(_hcl_blocks(t.path, "variable").get(ref.group(1), {}).get("validation", ""))
        for rtype, instances in _hcl_blocks(folder, "resource").items():
            for rname, body in instances.items():
                m = re.search(r'var\.sink_scope == "(\w+)"', str(body.get("count", "")))
                if m and m.group(1) != chosen and re.search(rf"\b{m.group(1)}\b", rule) and m.group(1) in _SINK_FLAG:
                    out.append((f"module.{name}.{rtype}.{rname}[0]", _SINK_FLAG[m.group(1)]))
    return out


# ── Copy-safe command blocks ─────────────────────────────────────────────────
# Measured in Cloud Shell (2026-10-12): the tutorial pane's copy joins a block's lines with "; ", so a comment line
# swallows the command after it, and a trailing backslash arrives as "\; ". The pane also re-wraps long lines with
# its own " \" breaks. So every block holds exactly one command on one line, and the sentence above it says what it
# does and what to replace.
def _cmd(intro: str, command: str) -> list[str]:
    """One sentence, then a block holding one command."""
    return [intro, "", "```bash", command, "```", ""]


_STEP_WHAT = {1: "your organization and scope", 2: "the rights each step needs", 3: "the logging project, its billing and APIs",
              4: "the topic, the subscription and the sink", 5: "the account Abstract reads with, and its key",
              6: "the Data Access logs", 7: "the Workspace account and its key", 8: "the health alerts",
              9: "a test event, from the sink to the topic", 10: "the values to enter in Abstract"}
_TOP = ("Go to the top folder of the templates repository; the guided-setup commands run from there:",
        'cd "$(git rev-parse --show-toplevel)"')
_ANSWERS = ("The commands below use the guided setup's answers (LOG_PROJECT, ORG_ID, SCOPE_ID), saved in "
            "`~/.abstract-gcp-setup.env`. Load them in this terminal; without the guided setup, `export` each one instead:")
_LOG_GUARD = 'echo "Logging project: ${LOG_PROJECT:?not set: run script step 3, or export LOG_PROJECT=LOGGING_PROJECT_ID}"'


def _removal(t: Template, here: str) -> list[str]:
    """The Terraform removal procedure for this template, as tutorial lines."""
    if _audit_config(t):
        return ["**To remove it later**, decide what should happen to the logging it turned on. To stop managing it "
                "and leave Data Access logging exactly as it is (the usual offboarding), remove it from the state; "
                "nothing changes in Google Cloud.", "",
                *_cmd("In this template's folder:", here),
                *_cmd("Forget the audit settings (Terraform stops managing them; Google Cloud is unchanged):",
                      "terraform state rm 'module.audit_config'"),
                "Run `terraform destroy` only to turn this logging off on purpose: the audit config is authoritative, "
                "so destroy removes the Data Access settings for every service this template manages, including any "
                "that existed before you applied it. Neither command puts back what was there before you applied: "
                "only the copy you saved before the plan records it."]
    items = _protected(t)
    if not items:
        if _kept_buckets(t):
            names = {p.name for p in t.parameters}
            retention = (" and a retention policy (`archive_retention_days`) keeps each object until its own retention "
                         "ends; a locked policy (`archive_retention_locked = true`) can never be shortened or removed, by "
                         "anyone, for the life of the bucket" if {"archive_retention_days", "archive_retention_locked"} <= names
                         else "")
            return ["**To remove it later**, run `terraform destroy` in this folder with the same `backend.tf`. It removes "
                    "what writes to the bucket, so nothing more arrives, but it cannot remove the bucket while the bucket "
                    "holds objects: `force_destroy` is false, so Google refuses" + retention + ". The bucket, and its "
                    "storage bill, stays until every object has passed its retention and been deleted; then run "
                    "`terraform destroy` again to remove it.", "",
                    *_cmd("In this template's folder:", here),
                    *(_cmd("Keep the bucket's name in ARCHIVE_BUCKET while Terraform still has it (read-only):",
                           'export ARCHIVE_BUCKET="$(terraform output -raw archive_bucket)"')
                      if "archive_bucket" in t.outputs else []),
                    *_cmd("Destroy what this template built (Terraform lists it and asks first):", "terraform destroy"),
                    *((_cmd("Only once you no longer need the archive: delete every object in it, every older version "
                            "included. This **permanently deletes the archived logs**; nothing brings them back. Google "
                            "refuses to delete an object still under its retention period, so run it after the retention "
                            "has passed; with no retention policy (the default), it deletes everything at once:",
                            'gcloud storage rm --recursive --all-versions "gs://$ARCHIVE_BUCKET/**"')
                       + _cmd("Then remove the empty bucket:", "terraform destroy"))
                      if "archive_bucket" in t.outputs else [])][:-1]
        return ["**To remove it later**, run `terraform destroy` in this folder with the same `backend.tf`."]
    sinks = [i for i in items if "_sink" in i[1]]
    subs = [i for i in items if i[1] == "google_pubsub_subscription"]
    topics = [i for i in items if i[1] == "google_pubsub_topic"]
    names = [x for x in ("the topic" if topics else "", "the subscription" if subs else "",
                         "the sink" if sinks else "") if x]
    what = ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0]
    deletes = [(f"Delete the sink {n}, so nothing more is written to the topic:", f"gcloud logging sinks delete {n} {_SINK_FLAG[s]} --quiet")
               for _, _, n, s in sinks]
    deletes += [(f"Delete the subscription {n}, and every event in it not yet read:",
                 f'gcloud pubsub subscriptions delete {n} --project="$LOG_PROJECT" --quiet') for _, _, n, _ in subs]
    deletes += [(f"Delete the topic {n}:", f'gcloud pubsub topics delete {n} --project="$LOG_PROJECT" --quiet') for _, _, n, _ in topics]
    billing = any(s == "billing_account" for *_, s in sinks)
    lines = [f"**To remove it later**, delete the integration in Abstract first. {what[0].upper() + what[1:]} carry "
             "`prevent_destroy`, so a stray `terraform destroy`, or a rename that would replace them, cannot drop security "
             "logs Abstract has not read yet; `terraform destroy` on its own is refused. Take them out of the state, "
             "destroy the rest, then delete them with gcloud"
             + (", the sink first so nothing is written to a topic that is about to go, then the subscription, then "
                "the topic" if sinks else ", the subscription first, then the topic")
             + ". Use your own names if you changed them in terraform.tfvars."
             + (" Replace BILLING_ACCOUNT_ID with the billing account the sink is on." if billing else ""), "",
             *_cmd(_ANSWERS, "source ~/.abstract-gcp-setup.env"),
             *_cmd("In this template's folder:", here),
             *_cmd("Take them out of the state (this deletes nothing):", "terraform state rm " + " ".join(f"'{a}'" for a, *_ in items)),
             *_cmd("Destroy the rest of what this template built (Terraform lists it and asks first):", "terraform destroy")]
    for intro, c in deletes:
        lines += _cmd(intro, c)
    others = _other_sinks(t)
    if others and sinks:
        lines += [f"These commands are for the default `sink_scope`, `{sinks[0][3]}`. With another scope, use that "
                  "scope's sink in both places: " + "; ".join(f"`'{a}'` and `{flag}`" for a, flag in others) + "."]
    while lines and lines[-1] == "":
        lines.pop()
    return lines


def _steps_blocks(step: int) -> list[str]:
    out = [*_cmd(*_TOP)]
    for n in _deploy_steps(step):
        out += _cmd(f"Script step {n}: {_STEP_WHAT[n]}.", f"./tools/gcp-guided-setup/abstract-gcp-setup.sh --step {n}")
    return out


# ── The roles a Terraform-only page needs ────────────────────────────────────
# `--grant` covers the guided setup's own roles, not a page the script never deploys (review G20). Each deployer
# role in template.yml becomes one binding, added and taken back the same way, at the scope its `where` names.
_PRINCIPAL = ("Replace PRINCIPAL with the person who deploys: `user:` and their email, `group:` and a group's email, or "
              "`serviceAccount:` and a service account's email.")


def _binding(where: str) -> tuple[str, str, str] | None:
    """(gcloud command start without the verb, what it is called in prose, extra flags) for a permission's `where`."""
    w = where.lower()
    if w.startswith("the organization"):
        return 'gcloud organizations {v}-iam-policy-binding "$ORG_ID"', "your organization (ORG_ID)", " --condition=None"
    if w.startswith("the logging project"):
        return 'gcloud projects {v}-iam-policy-binding "$LOG_PROJECT"', "your logging project (LOG_PROJECT)", " --condition=None"
    if w.startswith("the billing account"):
        return ("gcloud billing accounts {v}-iam-policy-binding BILLING_ACCOUNT_ID",
                "the billing account (replace BILLING_ACCOUNT_ID with its ID, from `gcloud billing accounts list`)", "")
    if w.startswith("each bucket"):
        return ("gcloud storage buckets {v}-iam-policy-binding gs://YOUR_BUCKET",
                "each bucket (replace YOUR_BUCKET with its name, and run it once per bucket)", "")
    return None


def _roles_section(t: Template) -> list[str]:
    deployer = [p for p in t.raw.get("permissions", []) if str(p["why"]).startswith("Deployer")]
    out = ["### The roles this page needs", "",
           "The guided setup's own grant option covers only the roles its script steps need, not these. The person "
           "who deploys this template needs:", "",
           *(f"- `{p['role']}` on {p['where'][0].lower() + p['where'][1:]}: {_cell(p['why'].split(':', 1)[1].strip())}"
             for p in deployer), ""]
    mapped = [(p, b) for p in deployer if (b := _binding(p["where"])) is not None]
    if not mapped:
        return out
    out += [f"Someone who can set IAM policy there adds each as one binding; nothing else in the policy changes. "
            f"{_PRINCIPAL}", ""]
    for p, (start, where, extra) in mapped:
        add, remove = (start.format(v=v) + f' --member="PRINCIPAL" --role="{p["role"]}"{extra}' for v in ("add", "remove"))
        out += _cmd(f"Add `{p['role']}` for PRINCIPAL on {where}:", add)
        out += _cmd(f"To take it back once the deploy is done (this removes only that binding):", remove)
        if "(or" in p["where"]:
            out += ["For a folder or project sink, grant it there instead: `gcloud resource-manager folders "
                    "add-iam-policy-binding FOLDER_ID` or `gcloud projects add-iam-policy-binding PROJECT_ID`, with the "
                    "same `--member` and `--role`.", ""]
    # Taking a role back is safe only until the removal: **To remove it later** deletes what these roles create.
    out += ["Removing this template later (**To remove it later**, at the end of the page) needs these roles again: "
            "add them back with the same commands first.", ""]
    return out


# ── The values a template needs ──────────────────────────────────────────────
_WHERE = {"log_project": "your logging project ID (LOG_PROJECT; `echo \"$LOG_PROJECT\"` prints it)",
          "org_id": "your organization ID (ORG_ID; `echo \"$ORG_ID\"` prints it)",
          "folder_id": "the folder's ID (SCOPE_ID, when script step 1 chose a folder)",
          "billing_account_id": "the billing account's ID, from `gcloud billing accounts list`",
          "workspace_admin_email": "the email of a Workspace admin Abstract acts as",
          "project_id": "the logging project's ID: an existing one, or the one to create",
          "sink_project": "the ID of the workload project whose logs the pilot exports",
          "archive_bucket_name": "a new bucket name, unique across all of Cloud Storage (start it with your organization's name)"}


def _values(t: Template) -> list[str]:
    req = [p for p in t.parameters if p.required]
    out = ["Each value is described in the file. The required ones are not commented out, and hold an UPPERCASE "
           "placeholder until you replace it. Terraform does not notice one left behind, so **3. Preview** below "
           "checks for them before the plan."]
    if req:
        out += ["", "Replace:", "", *(f"- `{p.name}`: {_WHERE.get(p.name) or _cell(p.description)}" for p in req)]
    return out + [""]


# ── The placeholder check before the plan (re-check G21) ─────────────────────
# A placeholder is a value in UPPERCASE words joined by "_": the required values in terraform.tfvars.example, and
# the ones in the page's own HCL snippets (YOUR_BUCKET, OBJECT_PREFIX, the archive's STREAMING_FILTER heredoc).
# The data-access log types are real values with the same shape.
_PLACEHOLDER = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b")
_REAL_VALUES = {"ADMIN_READ", "DATA_WRITE", "DATA_READ"}
_HCL = re.compile(r"^```hcl[^\n]*\n(.*?)^```", re.M | re.S)


def _placeholders(t: Template) -> list[str]:
    found = set()
    for p in t.parameters:
        if p.required and not (p.secret or p.type == "securestring"):
            found |= set(_PLACEHOLDER.findall(str(p.example if p.example is not None else p.name.upper())))
    page = t.path / "TUTORIAL.md"
    if page.is_file():
        for b in _HCL.findall(page.read_text(encoding="utf-8")):
            found |= set(_PLACEHOLDER.findall(b))
    return sorted(found - _REAL_VALUES)


def _placeholder_check(t: Template) -> list[str]:
    names = _placeholders(t)
    if not names:
        return []
    return _cmd("Check no placeholder is left (read-only). You should see nothing; a line it prints still holds a "
                "placeholder, so replace it in terraform.tfvars and run this again:",
                f"grep -nE '^[^#]*\\b({'|'.join(names)})\\b' terraform.tfvars")


# ── Connecting Abstract on the Terraform path ────────────────────────────────
_KEY_FILE = {"gcp-source-billing-account-logs": "abstract-billing-key.json",
             "gcp-source-cloud-storage-bucket-logs": "abstract-gcs-key.json",
             # Its own reader account: a key file of its own, so it never overwrites the audit-log key.
             "gcp-source-network-threat-logs": "abstract-network-key.json"}


def _connect_reused(t: Template, n: int) -> list[str]:
    """For a template whose subscription is read by the audit-log template's account: values only, no second key."""
    return [f"**{n}. Connect Abstract.** This subscription is read by the account the audit-log template made, so "
            "there is no new account and no new key.", "",
            *_cmd("Print the values for Abstract (read-only):", "terraform output abstract_onboarding"),
            "You should see `project_id`, your logging project, and `subscription_id`, this template's subscription. "
            "In Abstract, add a GCP Pub/Sub Source configuration of its own for them: one configuration per "
            "subscription, never this subscription on the audit-log configuration. For **Credentials**, upload a key "
            "of the audit-log reader account: the one you made for the audit-log configuration, or, if you deleted "
            "every copy after uploading it (as its page asks), a new key on that account, made the way that page's "
            "Connect Abstract step makes it.", ""]


def _connect(t: Template, n: int) -> list[str]:
    """Values, key, download, delete and revoke, for a template whose records Abstract keeps (review G10, G18)."""
    if "abstract_onboarding" not in t.outputs or t.raw.get("not_kept_by_abstract"):
        return []
    needs = ([f"Then, before you rely on it: {_cell(t.raw['abstract_requires'])}", ""]
             if t.raw.get("abstract_requires") else [])
    if any(p.name == "subscriber_service_account_email" for p in t.parameters):
        return _connect_reused(t, n) + needs
    key = f"~/abstract-keys/{_KEY_FILE.get(t.id, 'abstract-pubsub-key.json')}"
    return [f"**{n}. Connect Abstract.** Terraform makes no key for Abstract, so no key sits in the state; make it "
            "with gcloud, once.", "",
            *_cmd("Print the values for Abstract (read-only):", "terraform output abstract_onboarding"),
            "You should see `project_id`, your logging project: enter it as **Project ID** in Abstract's GCP Pub/Sub "
            "Source. `subscription_id` is the **Subscription ID**, the short name. `service_account_email` is the "
            "account the key below belongs to.", "",
            *_cmd("Keep the reader account's email in SA_EMAIL:",
                  'export SA_EMAIL="$(terraform output -json abstract_onboarding | jq -r .service_account_email)"'),
            *_cmd("Check it. You should see an address ending in @ and your logging project's ID, then "
                  ".iam.gserviceaccount.com:", 'echo "Reader account: ${SA_EMAIL:?not set: run the apply first}"'),
            *_cmd("Make a folder for the key outside the repository clone, readable only by you:", "mkdir -m 700 -p ~/abstract-keys"),
            *_cmd("Create the key, as a file only you can read. This adds one key to the reader account in your logging "
                  "project; anyone holding the file can read the subscription. The last command in this step revokes it:",
                  f'(umask 077 && gcloud iam service-accounts keys create {key} --iam-account="$SA_EMAIL" --project="$LOG_PROJECT")'),
            *_cmd("In Cloud Shell, save it to your computer:", f"cloudshell download {key}"),
            *_cmd("Upload it to Abstract with the two values above. Once Abstract has saved the integration, delete the "
                  "copy here, and the downloaded file on your computer:", f"rm -f {key}"),
            *_cmd("To revoke the key later (a rotation, or removing the integration), list the reader account's keys "
                  "(read-only). The one Abstract holds has the ID in the `private_key_id` of the file you uploaded:",
                  f'gcloud iam service-accounts keys list --iam-account="$SA_EMAIL" --project="$LOG_PROJECT" --managed-by=user'),
            *_cmd("Then delete it, replacing KEY_ID with that ID. Abstract can no longer read from that moment; nothing "
                  "else changes:", 'gcloud iam service-accounts keys delete KEY_ID --iam-account="$SA_EMAIL" --project="$LOG_PROJECT"'),
            *needs]


def _tutorial_blocks(t: Template) -> dict[str, str]:
    step = guided_step(t)
    here = f'cd "$(git rev-parse --show-toplevel)/templates/gcp/{t.id}"'
    tf_title = "Terraform instead" if step else "Deploy with Terraform"
    tf_anchor = "#terraform-instead" if step else "#deploy-with-terraform"
    note = t.raw.get("cleanup_note")
    # Terraform cannot keep its state in a project it is about to create, so a template that can
    # create the logging project keeps its state bucket in a project that already exists.
    creates_project = (_cmd("Creating the logging project with Terraform (`create_project = true`)? It does not exist yet, "
                            "so keep the state in a project that does. Replace EXISTING_PROJECT_ID with its ID:",
                            "export STATE_PROJECT=EXISTING_PROJECT_ID")
                       if any(p.name == "create_project" for p in t.parameters) else [])
    filter_out = "effective_filter" in t.outputs
    blocks = {
        "signin": "\n".join([
            "## Sign in first", "",
            "Cloud Shell opened the public templates repository in a **temporary** session. Google gives a "
            "repository it does not own none of your credentials, and deletes the session's files when it ends. "
            "Sign in; `--update-adc` gives the scripts and Terraform the same sign-in:", "",
            "```bash", "gcloud auth login --update-adc", "```"]),
        "check": "\n".join([
            "## Check first", "",
            "Read-only: nothing changes. The estate audit lists your organization, folders, projects, and the log "
            "sinks and topics you already have. Script steps 1 and 2 of the guided setup record your scope in the "
            "answers file, `~/.abstract-gcp-setup.env`, and check the rights the sink needs; script step 3, in "
            "[Deploy](#deploy), checks the logging project and the organization policy that can block the "
            "service-account key.", "",
            *_cmd(*_TOP),
            *_cmd("List what you already have (read-only):", "./tools/gcp-guided-setup/audit-gcp-estate.sh"),
            *_cmd("Script step 1: your organization and scope.", "./tools/gcp-guided-setup/abstract-gcp-setup.sh --step 1"),
            *_cmd("Script step 2: the rights each step needs, asked of Google.", "./tools/gcp-guided-setup/abstract-gcp-setup.sh --step 2"),
            "If a permission row shows ✗, find the person who holds that role before you go on. Someone who can set "
            "IAM policy at your scope can grant exactly the roles the setup needs with "
            "`./tools/gcp-guided-setup/abstract-gcp-setup.sh --grant` and your email address. It records each role it "
            "adds; once the pipeline works, the clean-up lists the command that takes each one back."])
        if step else "\n".join([
            "## Check first", "",
            "Read-only, except the role grants at the end, which say what they add. The estate audit lists your "
            "organization, folders, projects, and the log sinks and topics you already have. Script step 1 of the "
            "guided setup records your organization and scope (ORG_ID, SCOPE_ID) in its answers file, "
            "`~/.abstract-gcp-setup.env`.", "",
            *_cmd(*_TOP),
            *_cmd("List what you already have (read-only):", "./tools/gcp-guided-setup/audit-gcp-estate.sh"),
            *_cmd("Script step 1: your organization and scope.", "./tools/gcp-guided-setup/abstract-gcp-setup.sh --step 1"),
            *_cmd("Load the answers into this terminal. It sets ORG_ID, and LOG_PROJECT if you ran the guided setup's "
                  "script step 3 before:", "source ~/.abstract-gcp-setup.env"),
            *_cmd("This page also needs your logging project, the project that holds the topic and subscription. Check "
                  "both are set. You should see your organization's number and your logging project's ID; \"not set\" "
                  "names what to do:",
                  'echo "Organization: ${ORG_ID:?not set: run script step 1} Logging project: '
                  '${LOG_PROJECT:?not set: export LOG_PROJECT=LOGGING_PROJECT_ID}"'),
            *_cmd("Only if it said the logging project is not set (you have not run script step 3): set it yourself, "
                  "replacing LOGGING_PROJECT_ID with its ID, then run the check above again:",
                  "export LOG_PROJECT=LOGGING_PROJECT_ID"),
            *_roles_section(t)]).rstrip(),
        "deploy": "\n".join([
            "## Deploy", "",
            _deploy_intro(step), "",
            *_steps_blocks(step),
            *_cmd("Load the answers the script saved into this terminal; the checks below use them (LOG_PROJECT, "
                  "ORG_ID, SCOPE_ID):", "source ~/.abstract-gcp-setup.env"),
            *_cmd("Check the logging project is set. You should see its ID; \"not set\" means script step 3 has not "
                  "run yet:", _LOG_GUARD),
            "Your team requires infrastructure as code? Use [Terraform instead](#terraform-instead) at the end of "
            "this page. Use one or the other, not both."]) if step else "\n".join([
            "## Deploy", "",
            "This piece is not part of the guided setup script. Deploy it with Terraform: follow "
            "[Deploy with Terraform](#deploy-with-terraform) at the end of this page, then come back here to verify."]),
        "cleanup": "\n".join([
            "## Clean up", "",
            "Delete the integration in Abstract first, so it stops reading. The clean-up needs the answers file "
            "the guided setup saved, `~/.abstract-gcp-setup.env`; in a new Cloud Shell session, upload the copy you "
            "downloaded at the end of the setup to your home folder.", "",
            *_cmd(*_TOP),
            *_cmd("List what the clean-up would remove. This deletes nothing:",
                  "./tools/gcp-guided-setup/abstract-gcp-setup.sh --state ~/.abstract-gcp-setup.env --remove"),
            *_cmd("When the list is right, remove it:",
                  "./tools/gcp-guided-setup/abstract-gcp-setup.sh --state ~/.abstract-gcp-setup.env --remove --confirm"),
            "It removes only what the guided setup recorded creating, and never the logging project. Roles that "
            "`--grant` added are listed by hand, each with the `remove-iam-policy-binding` command that takes it "
            "back. Lost the answers file? `--remove --project LOGGING_PROJECT_ID` lists everything that carries the "
            "setup's names, with the command to remove each, and deletes nothing itself. To start again from "
            "scratch, `--teardown` lists everything the setup and the templates make across the organization, and "
            "deletes it only with `--teardown --confirm`. If you deployed with Terraform instead, follow **To remove "
            "it later** at the end of [Terraform instead](#terraform-instead)."]) if step else "\n".join([
            "## Clean up", "",
            "Delete the integration in Abstract first, if this piece feeds one. Then follow **To remove it later** at "
            "the end of [Deploy with Terraform](#deploy-with-terraform), with the same `backend.tf`."]
            + (["", note] if note else [])),
        "terraform": "\n".join([
            f"## {tf_title}", "",
            ("Use this instead of the guided script, not as well. " if step else "") + "Run every command in this "
            "template's folder.", "",
            "**1. Keep the state outside this session.** Cloud Shell deletes its files when the session ends, "
            "state included. Create a versioned bucket in your logging project once, and point `backend.tf` at it. "
            "The state key in `backend.tf.example` is fixed: do not change it. The bucket goes in the logging project by "
            "default, and Google's Cloud Storage guides ask for billing on a project before you create a bucket in it "
            "(this repo has not tested a project without). If the logging project has no billing (the guided setup "
            "allows that), first run `export STATE_PROJECT=PROJECT_ID_WITH_BILLING`, with your own project ID, to put "
            "the bucket in a project that has it.", "",
            *creates_project,
            *_cmd("Go to this template's folder:", here),
            *_cmd("Load the guided setup's answers, if you ran it (it sets LOG_PROJECT and ORG_ID):", "source ~/.abstract-gcp-setup.env"),
            *_cmd("Check the logging project is set. If it says not set, run `export LOG_PROJECT=` and your logging "
                  "project ID first:", 'echo "Logging project: ${LOG_PROJECT:?not set}"'),
            *_cmd("Name the state bucket, in the logging project unless STATE_PROJECT is set:",
                  'export STATE_PROJECT="${STATE_PROJECT:-$LOG_PROJECT}" STATE_BUCKET="$LOG_PROJECT-abstract-tfstate"'),
            *_cmd("Choose where the state bucket lives. Replace LOCATION with a Cloud Storage location your organization "
                  "allows ([Bucket locations](https://docs.cloud.google.com/storage/docs/locations) lists them): the "
                  "multi-region or region your data-residency rules name. An organization policy on resource locations "
                  "refuses any other. A state bucket you created before stays where it is; this does not move it:",
                  "export STATE_LOCATION=LOCATION"),
            *_cmd("Create the bucket, in STATE_PROJECT at STATE_LOCATION (to undo it once nothing uses the state, "
                  "delete the bucket). If you made it before, Google answers that it already exists; go on:",
                  'gcloud storage buckets create "gs://$STATE_BUCKET" --project="$STATE_PROJECT" '
                  '--location="$STATE_LOCATION" --uniform-bucket-level-access'),
            *_cmd("Keep every version of the state:", 'gcloud storage buckets update "gs://$STATE_BUCKET" --versioning'),
            *_cmd("Point `backend.tf` at the bucket:", 'sed "s/acme-abstract-tfstate/$STATE_BUCKET/" backend.tf.example > backend.tf'),
            "**2. Fill in your values.**", "",
            *_cmd("Copy the example:", "cp terraform.tfvars.example terraform.tfvars"),
            *_values(t),
            *_cmd("Edit it in Cloud Shell's editor:", "cloudshell edit terraform.tfvars")]).rstrip(),
        "tfapply": "\n".join([
            "**3. Preview, then apply exactly what you previewed.**", "",
            *(_cmd("Save a copy of the audit settings at your scope before anything changes (read-only in Google Cloud; "
                   "it writes one file in your home folder). This is for the organization, with ORG_ID from the answers "
                   "file (if it says not set, `export ORG_ID=` and your organization's ID first); for a folder use "
                   "`gcloud resource-manager folders get-iam-policy FOLDER_ID --format=json`, and for a project `gcloud projects get-iam-policy PROJECT_ID --format=json`, with the same "
                   "`> ~/abstract-audit-config-before.json`:",
                   'gcloud organizations get-iam-policy "${ORG_ID:?not set: export ORG_ID=YOUR_ORG_ID}" --format=json '
                   '> ~/abstract-audit-config-before.json')
              if _audit_config(t) else []),
            *_placeholder_check(t),
            *_cmd("Download the providers and connect to the state bucket:", "terraform init"),
            *_cmd("Preview, and save the plan" + (". It ends with the outputs, `effective_filter` among them: the "
                                                  "filter the sink will use, which decides your coverage and your bill"
                                                  if filter_out else "") + ":", "terraform plan -out=abstract.tfplan"),
            *_cmd("Apply exactly that plan. It replaces the Data Access settings of every service you named with your "
                  "log_types and exempted_members. No command restores what was there before; the copy you saved "
                  "above is the record of it:" if _audit_config(t) else
                  "Apply exactly that plan. It creates what the plan listed; **To remove it later**, below, says what "
                  "`terraform destroy` cannot remove:" if _kept_buckets(t) else
                  "Apply exactly that plan. It creates what the plan listed; **To remove it later**, below, says how "
                  "to take it away:", "terraform apply abstract.tfplan"),
            *(_cmd("Print the filter the sink uses (read-only). You should see one Cloud Logging filter, " + (
                   "naming the sources you chose in `log_categories` and `platform_log_filters`, and no audit logs "
                   "(`cloudaudit.googleapis.com`): `audit_streams` is empty here because the audit-log templates route "
                   "those, and adding them would send a second copy, billed again" if _no_audit_streams(t) else
                   "naming the audit logs (`cloudaudit.googleapis.com`) and any other sources you chose")
                   + "; it is the filter that decides your coverage and your bill:", "terraform output -raw effective_filter")
              if filter_out else []),
            *_connect(t, 4)]).rstrip(),
        # On a guided page the note is about Terraform, so it sits with the Terraform removal, not the guided clean-up
        # (re-check G6); the audit-config removal already says what its note says.
        "tfremove": "\n".join(_removal(t, here) + (["", note] if note and step and not _audit_config(t) else [])),
        "needs": "\n".join([
            f"**{terraform_why(t)}**", "",
            "Needs: Terraform (Cloud Shell has it), a Cloud Storage bucket for its state (the Terraform section "
            "creates it), and the roles under [Check first](#check-first). "
            f"[{tf_title}]({tf_anchor}), at the end of this page, deploys it."]) if not step and terraform_why(t) else None,
    }
    blocks = {k: v for k, v in blocks.items() if v is not None}
    if t.raw.get("references"):
        blocks["references"] = "\n".join(["## Google documentation", "", *_doc_list(t)])
    return blocks


def _tutorial(t: Template) -> str | None:
    """The tutorial with its shared sections regenerated, or None when it has no markers."""
    path = t.path / "TUTORIAL.md"
    if t.cloud != "gcp" or not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    if not _BLOCK.search(text):
        return None
    blocks = _tutorial_blocks(t)
    return _BLOCK.sub(lambda m: (f"<!-- abstract:{m.group(1)} -->\n{blocks[m.group(1)]}\n<!-- /abstract:{m.group(1)} -->"
                                 if m.group(1) in blocks else m.group(0)), text)
