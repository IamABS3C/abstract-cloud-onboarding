"""Prove a wording change to the Sentinel solution's form and template changed text only.

    python tools/sentinel-solution/form/check_wording_only.py [git ref, default origin/main] [--pairs]

Form files (createUiDefinition.json, the forms/ presets, the Template Spec's uiFormDefinition.json and the form inside
templateSpec.installer.json): the old and new JSON must be equal once the visible text is masked: label, toolTip, text,
placeholder, subLabel, allowed-value labels and descriptions, and validation messages. A text that is an ARM expression
keeps its code: only its prose literals are masked. A defaultValue may differ only where it is an option's label and the
new value is the new label of the same option. The outputs block is compared with nothing masked.

Compiled template (azuredeploy.json and the template inside the installer): equal once every parameter's and output's
metadata.description, and the bicep templateHash, are masked at every nesting level.

Not run by CI: a checkout there may not have the ref. Exit 1 on any difference."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SOL = "templates/azure/azure-destination-sentinel-solution"
FORMS = [f"{SOL}/createUiDefinition.json", *(f"{SOL}/forms/createUiDefinition.{p}.json" for p in
         ("content", "dataplane", "dataplane-content", "discovery-only", "everything")),
         f"{SOL}/content/template-spec/uiFormDefinition.json"]
INSTALLER = f"{SOL}/content/template-spec/templateSpec.installer.json"
TEMPLATE = f"{SOL}/azuredeploy.json"
TEXT_KEYS = {"label", "toolTip", "text", "placeholder", "subLabel", "description", "message", "infoMessages"}
LITERAL = re.compile(r"'(?:[^']|'')*'")
MASK = "<text>"


def mask_text(v):
    if isinstance(v, str):
        if not v.startswith("["):
            return MASK
        # In an expression only the prose literals are masked (letters and a space, not JSON); code literals such as
        # step names, option values and JSON fallbacks are compared as they are.
        prose = lambda t: " " in t and re.search(r"[A-Za-z]", t) and not t[1:].lstrip().startswith(("{", "["))  # noqa: E731
        return LITERAL.sub(lambda m: "'" + MASK + "'" if prose(m.group(0)) else m.group(0), v)
    if isinstance(v, dict):
        return {k: mask_text(x) for k, x in v.items()}
    if isinstance(v, list):
        return [mask_text(x) for x in v]
    return v


def form_mask(node):
    """The node with its visible text masked."""
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            out[k] = mask_text(v) if k in TEXT_KEYS and not isinstance(v, (bool, int)) else form_mask(v)
        return out
    if isinstance(node, list):
        return [form_mask(x) for x in node]
    return node


def defaults_by_label(node, out, path=""):
    """{element path: (defaultValue, {label: value})} for every element whose options carry labels."""
    if isinstance(node, dict):
        av = (node.get("constraints") or {}).get("allowedValues") if isinstance(node.get("constraints"), dict) else None
        if "defaultValue" in node and isinstance(av, list) and av and all(isinstance(a, dict) and "label" in a for a in av):
            out[path] = (node["defaultValue"], {a["label"]: a.get("value") for a in av})
        for k, v in node.items():
            defaults_by_label(v, out, f"{path}.{k}")
    elif isinstance(node, list):
        for i, x in enumerate(node):
            defaults_by_label(x, out, f"{path}[{i}]")
    return out


def strip_label_defaults(old, new):
    """A defaultValue that is an option label: replace it, on both sides, by that option's value when the values match."""
    o, n = defaults_by_label(old, {}), defaults_by_label(new, {})
    problems = []
    for p in o.keys() & n.keys():
        (od, olab), (nd, nlab) = o[p], n[p]
        if isinstance(od, str) and od in olab and isinstance(nd, str) and nd in nlab:
            if olab[od] != nlab[nd]:
                problems.append(f"{p}: default option changed from {olab[od]!r} to {nlab[nd]!r}")
            set_at(old, p, olab[od])
            set_at(new, p, nlab[nd])
    return problems


def set_at(root, path, value):
    node = root
    for part in re.findall(r"\.([^.\[]+)|\[(\d+)\]", path):
        node = node[part[0]] if part[0] else node[int(part[1])]
    node["defaultValue"] = value


def text_pairs(old, new, out, path=""):
    """Every visible text that changed, as (path, old, new)."""
    if isinstance(old, dict) and isinstance(new, dict):
        for k in old.keys() & new.keys():
            if k in TEXT_KEYS and old[k] != new[k]:
                if isinstance(old[k], dict) and isinstance(new[k], dict):
                    for s in old[k].keys() | new[k].keys():
                        if old[k].get(s) != new[k].get(s):
                            out.append((f"{path}.{k}.{s}", old[k].get(s), new[k].get(s)))
                else:
                    out.append((f"{path}.{k}", old[k], new[k]))
            else:
                text_pairs(old[k], new[k], out, f"{path}.{k}" if "name" not in old else f"{old['name']}.{k}")
    elif isinstance(old, list) and isinstance(new, list):
        for i, (a, b) in enumerate(zip(old, new)):
            text_pairs(a, b, out, f"{path}[{i}]")
    return out


def check_form(name, old, new, report):
    pairs = text_pairs(old, new, [])
    problems = strip_label_defaults(old, new)
    ob, nb = form_mask(old), form_mask(new)
    if json.dumps(ob) != json.dumps(nb):   # key order included: no sort_keys
        problems.append("structure differs once text is masked")
        for line in diff_paths(ob, nb):
            problems.append("  " + line)
    outs = lambda d: (d.get("parameters") or {}).get("outputs") or (d.get("view", {}).get("outputs"))  # noqa: E731
    if json.dumps(outs(old)) != json.dumps(outs(new)):
        problems.append("outputs differ")
    report.append((name, problems, pairs))


def diff_paths(a, b, path="", out=None, limit=20):
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if type(a) is not type(b):
        out.append(f"{path}: {str(a)[:120]} != {str(b)[:120]}")
    elif isinstance(a, dict):
        if list(a) != list(b):
            out.append(f"{path}: keys {list(a)} != {list(b)}")
        for k in a.keys() & b.keys():
            diff_paths(a[k], b[k], f"{path}.{k}", out, limit)
    elif isinstance(a, list):
        if len(a) != len(b):
            out.append(f"{path}: {len(a)} items != {len(b)}")
        for i, (x, y) in enumerate(zip(a, b)):
            diff_paths(x, y, f"{path}[{i}]", out, limit)
    elif a != b:
        out.append(f"{path}: {str(a)[:120]} != {str(b)[:120]}")
    return out


def template_mask(node):
    """The template with each parameter's and output's metadata.description and the bicep templateHash masked, at every
    nesting level (module deployments carry their own template)."""
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k in ("parameters", "outputs") and isinstance(v, dict) and all(isinstance(x, dict) for x in v.values()):
                out[k] = {}
                for n, p in v.items():
                    q = template_mask(p)
                    if isinstance(q.get("metadata"), dict) and "description" in q["metadata"]:
                        q["metadata"] = {**q["metadata"], "description": MASK}
                    out[k][n] = q
            elif k == "_generator" and isinstance(v, dict):
                out[k] = {**v, "templateHash": MASK}
            else:
                out[k] = template_mask(v)
        return out
    if isinstance(node, list):
        return [template_mask(x) for x in node]
    return node


def check_template(name, old, new, report):
    problems = []
    if json.dumps(template_mask(old)) != json.dumps(template_mask(new)):
        problems.append("template differs beyond parameter and output descriptions")
        problems += ["  " + x for x in diff_paths(template_mask(old), template_mask(new))]
    changed = [n for n, p in new.get("parameters", {}).items()
               if p.get("metadata", {}).get("description") != old.get("parameters", {}).get(n, {}).get("metadata", {}).get("description")]
    report.append((name, problems, [(f"parameters.{n}", None, None) for n in changed]))


def git_json(ref, path):
    return json.loads(subprocess.run(["git", "show", f"{ref}:{path}"], cwd=REPO, check=True, capture_output=True, text=True).stdout)


def main(argv):
    ref = next((a for a in argv if not a.startswith("-")), "origin/main")
    report = []
    for f in FORMS:
        check_form(f, git_json(ref, f), json.loads((REPO / f).read_text()), report)
    old_i, new_i = git_json(ref, INSTALLER), json.loads((REPO / INSTALLER).read_text())
    check_form(INSTALLER + " (uiFormText)", json.loads(old_i["variables"]["uiFormText"]), json.loads(new_i["variables"]["uiFormText"]), report)
    rest = lambda d: {**d, "variables": {k: MASK for k in d["variables"]}}  # noqa: E731
    if json.dumps(template_mask(rest(old_i))) != json.dumps(template_mask(rest(new_i))):
        report.append((INSTALLER, ["installer differs outside its two embedded texts"], []))
    check_template(TEMPLATE, git_json(ref, TEMPLATE), json.loads((REPO / TEMPLATE).read_text()), report)
    check_template(INSTALLER + " (mainTemplateText)", json.loads(old_i["variables"]["mainTemplateText"]),
                   json.loads(new_i["variables"]["mainTemplateText"]), report)
    bad = 0
    for name, problems, pairs in report:
        print(f"{'FAIL' if problems else 'ok  '} {name}: {len(pairs)} {'description' if '.json (' not in name and 'azuredeploy' in name or 'mainTemplate' in name else 'text'} change(s)")
        for p in problems:
            print("     " + p)
        bad += bool(problems)
        if "--pairs" in argv and name == FORMS[0]:
            for path, o, n in pairs:
                print(f"  {path}\n    - {o}\n    + {n}")
    print(f"{len(report) - bad} of {len(report)} files unchanged apart from text")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
