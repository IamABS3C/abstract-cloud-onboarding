"""Write, or check, every generated file. Generated files are never edited by hand."""
from __future__ import annotations

import html
import json
from pathlib import Path

from . import links, sentinel
from .model import Template, load_all
from .params import compile_bicep

BANNER = "<!-- Generated from template.yml by `python -m tools.templates generate`. Do not edit. -->"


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
    """Each variable's description as `#` lines above it; a required one set to its example (or a
    <placeholder>), an optional one commented out at its example or default, so copying the file to
    terraform.tfvars changes nothing the customer did not choose."""
    blocks = []
    for p in t.parameters:
        words, lines, line = " ".join(str(p.description).split()).split(" "), [], "#"
        for w in words:
            if len(line) + 1 + len(w) > 100 and line != "#":
                lines.append(line)
                line = "#"
            line += " " + w
        lines.append(line)
        if p.required or p.secret or p.type == "securestring":
            lines.append(f"{p.name} = {_tfvalue(_example(p))}")
        else:
            shown = p.example if p.example is not None else p.default
            lines.append(f"# {p.name} = {'null' if shown is None else _tfvalue(shown)}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


def _readme(t: Template) -> str:
    r = t.raw
    out = [f"# {t.title}", "", BANNER, "", r["summary"], "",
           f"**Cloud:** {t.cloud} · **Role:** {t.role} · **Scope:** {r['scope']}", ""]
    if (t.path / "diagram.png").is_file():
        # Rendered by tools/diagrams/render.py; diagram.drawio beside it opens in diagrams.net.
        out += [f"![How {_cell(t.title)} fits together](diagram.png)", "",
                "Editable source: [diagram.drawio](diagram.drawio)", ""]
    if r.get("when_to_use"):
        out += ["## When to use", "", _cell(r["when_to_use"]), ""]
        if r.get("when_not_to_use"):
            out += [f"**Not for:** {_cell(r['when_not_to_use'])}", ""]
    if (t.path.parents[2] / "docs" / "public" / t.cloud / "CHOOSE.md").is_file():
        out += [f"Not sure this is the right one? See [the chooser](https://github.com/{links.MIRROR}/blob/"
                f"{links.BRANCH}/docs/{t.cloud}/CHOOSE.md).", ""]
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
    if "script" in t.formats:
        out += [f"{'Or from' if button else 'From'} a shell, in this folder:", "", "```bash", "./deploy.sh", "```", ""]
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
        if rows:
            out += ["| Check | Command | Healthy when |", "|---|---|---|"]
            out += [f"| {_cell(v['check'])} | {_code(v['command']) if v.get('command') else ''} "
                    f"| {_cell(v.get('healthy', ''))} |" for v in rows]
        if rows and plain:
            out.append("")
        if plain:
            out += ["```bash"] + plain + ["```"]
    return "\n".join(out) + "\n"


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
    return files


def run(root: Path, check: bool) -> list[str]:
    changed: list[str] = []
    for t in load_all(root):
        for rel, content in expected_files(t).items():
            target = t.path / rel
            current = target.read_text(encoding="utf-8") if target.is_file() else None
            if current == content:
                continue
            changed.append(f"{t.cloud}/{t.id}/{rel}")
            if not check:
                target.write_text(content, encoding="utf-8")
    modules = root / "azure" / "_modules" / "sentinel"
    if modules.is_dir():
        for name, content in sentinel.expected_files(modules).items():
            target = modules / name
            if target.is_file() and target.read_text(encoding="utf-8") == content:
                continue
            changed.append(f"{root.name}/azure/_modules/sentinel/{name}")
            if not check:
                target.write_text(content, encoding="utf-8")
    return changed
