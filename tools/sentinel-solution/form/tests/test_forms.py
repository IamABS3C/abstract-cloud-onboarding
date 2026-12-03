#!/usr/bin/env python3
"""Static checks for the two portal forms. Standard library only. Run: python3 tests/test_forms.py   (exit 1 on any failure)

What it catches, each check being a defect that happened while building these forms (2026-11-08):
  - an output that is not a template parameter, or a template parameter the form never sets;
  - a function the portal's form language does not have (union): "Unknown function", the form stops loading;
  - bracket indexing inside an expression: the form stops loading;
  - parse() of cut-up text: if() evaluates both branches and parse('') stops the form;
  - first(filter(...)).member: first() of an empty array is null and a member of null stops the form;
  - a Key Vault secret URI output without ?api-version: the playbooks GET the URI as written;
  - generated files that are stale against build_forms.py.
This proves the shape only. Whether a lookup returns rows is only ever proven in the portal: see README.md.
"""
from __future__ import annotations

import json
import re
import sys
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SOLUTION = HERE.parents[2] / "templates" / "azure" / "azure-destination-sentinel-solution"
CUID = SOLUTION / "createUiDefinition.json"
FORM = SOLUTION / "content" / "template-spec" / "uiFormDefinition.json"
INSTALLER = SOLUTION / "content" / "template-spec" / "templateSpec.installer.json"
MAIN = SOLUTION / "azuredeploy.json"

# https://learn.microsoft.com/azure/azure-resource-manager/managed-applications/create-uidefinition-functions (read 2026-11-08)
KNOWN = {"add", "and", "basics", "bool", "coalesce", "concat", "contains", "decodeBase64", "decodeUriComponent", "div", "empty",
         "encodeBase64", "encodeUriComponent", "endsWith", "equals", "filter", "first", "float", "greater", "greaterOrEquals",
         "guid", "if", "indexOf", "int", "last", "lastIndexOf", "length", "less", "lessOrEquals", "location", "map", "max", "min",
         "mod", "mul", "not", "or", "parse", "replace", "resourceGroup", "skip", "split", "startsWith", "steps", "string", "sub",
         "subscription", "substring", "take", "toLower", "toUpper", "utcNow"}

failures: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("PASS  " if ok else "FAIL  ") + name + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        failures.append(name)


def strip_strings(expr: str) -> str:
    """The expression with its quoted literals removed, so text inside a message or KQL is not read as code."""
    return re.sub(r"'(?:[^']|'')*'", "''", expr)


def expressions(node):
    if isinstance(node, dict):
        for v in node.values():
            yield from expressions(v)
    elif isinstance(node, list):
        for v in node:
            yield from expressions(v)
    elif isinstance(node, str) and node.startswith("[") and node.endswith("]"):
        yield node[1:-1]


def main() -> int:
    template = set(json.loads(MAIN.read_text())["parameters"])
    cuid = json.loads(CUID.read_text())
    form = json.loads(FORM.read_text())
    outs = {"createUiDefinition": set(cuid["parameters"]["outputs"]), "uiFormDefinition": set(form["view"]["outputs"]["parameters"])}
    for name, got in outs.items():
        check(f"{name} sets every template parameter and nothing else", got == template,
              f"missing={sorted(template - got)} unknown={sorted(got - template)}")
    check("uiFormDefinition is kind ResourceGroup with scope outputs", form["view"]["outputs"].get("kind") == "ResourceGroup"
          and "resourceGroupId" in form["view"]["outputs"] and "location" in form["view"]["outputs"])

    # Every control a reference names exists, through its Section (a missing name stops the form, measured).
    def refs_ok(doc) -> list:
        p = doc["parameters"]
        steps = {st["name"]: st["elements"] for st in p["steps"]}
        bad = []
        def walk_path(elements, path):
            el = next((e for e in elements if e["name"] == path[0]), None)
            if el is None:
                return False
            if el["type"] == "Microsoft.Common.Section" and len(path) > 1:
                return walk_path(el["elements"], path[1:])
            return True
        for e in expressions(doc):
            for m in re.finditer(r"steps\('(\w+)'\)((?:\.[\w-]+)+)", e):
                path = m.group(2).strip(".").split(".")
                if m.group(1) not in steps or not walk_path(steps[m.group(1)], path):
                    bad.append(m.group(0))
            for m in re.finditer(r"basics\('(\w+)'\)", e):
                if not any(b["name"] == m.group(1) for b in p["basics"]):
                    bad.append(m.group(0))
        return sorted(set(bad))
    bad = refs_ok(cuid)
    check("every steps()/basics() reference names a real control", not bad, f"bad={bad[:8]}")
    presets = sorted((CUID.parent / "forms").glob("createUiDefinition.*.json"))
    check("five preset forms, one per fixed menu choice", len(presets) == 5, f"{[p.name for p in presets]}")
    for pf in presets:
        doc = json.loads(pf.read_text())
        outs = set(doc["parameters"]["outputs"])
        bad = refs_ok(doc)
        text = pf.read_text()
        check(f"{pf.name}: outputs are template parameters, references resolve, the menu is fixed",
              outs <= template and not bad and "basics('choice')" not in text
              and {"deployDataPlane", "deployContent", "deployDiscovery"} <= outs,
              f"unknown={sorted(outs - template)} bad={bad[:5]}")
        called_p = {m for c in (strip_strings(e) for e in expressions(doc)) for m in re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\s*\(", c)}
        check(f"{pf.name}: only documented form functions", called_p <= KNOWN, f"unknown={sorted(called_p - KNOWN)}")

    exprs = list(expressions(cuid)) + list(expressions(form))
    code = [strip_strings(e) for e in exprs]
    called = {m for c in code for m in re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\s*\(", c)}
    check("only documented form functions are called", called <= KNOWN, f"unknown={sorted(called - KNOWN)}")
    check("no bracket indexing", not [c for c in code if re.search(r"[\)\w]\[", c)])
    # parse(substring(...)) and parse(replace(...)) are the shapes that broke: on the branch not taken their text is empty or
    # malformed and parse() throws. The cut text must be chosen by an if() inside parse(), which then always gets valid JSON.
    check("cut-up text is never parsed unguarded", not [c for c in code if re.search(r"parse\((substring|replace)\(", c)])
    unsafe = [c for c in code if c.count("first(filter(") != c.count("coalesce(first(filter(")]
    check("every first(filter(...)) is coalesced to an object", not unsafe, f"{len(unsafe)} unguarded")

    # What, when, consequence and portal path on every control a customer fills in. The selector's tips are per sub-field.
    skip_types = {"Microsoft.Solutions.ArmApiControl", "Microsoft.Common.TextBlock", "Microsoft.Common.InfoBox", "Microsoft.Common.ServicePrincipalSelector"}
    missing = []
    def flat(els):
        for el in els:
            if el["type"] == "Microsoft.Common.Section":
                yield from flat(el["elements"])
            else:
                yield el
    for el in flat(cuid["parameters"]["basics"] + [e for st in cuid["parameters"]["steps"] for e in st["elements"]]):
        if el["type"] in skip_types or el["name"].endswith("Block"):   # a blocker: nothing to fill in
            continue
        tip = (el.get("toolTip") or "").lower()
        if not ("what:" in tip and "when" in tip and "consequence" in tip and ("portal" in tip or ">" in tip)):
            missing.append(el["name"])
    check("every control's tooltip gives what, when, consequence and portal path", not missing, f"missing={missing}")

    kv = cuid["parameters"]["outputs"]["keyVaultSecretUri"]
    check("the picked secret URI gets ?api-version", "?api-version=" in kv)

    # Text checks over the deployable files
    for path in (CUID, FORM):
        # The one allowed: the official mark the Basics description loads from the solution folder on the public mirror
        # (a data: URI there renders blank, measured 2026-11-08).
        text = re.sub(r"https://raw\.githubusercontent\.com/IamABS3C/abstract-cloud-templates/main/templates/azure/"
                      r"azure-destination-sentinel-solution/abstract-logo-(?:white|black)\.svg", "", path.read_text())
        check(f"{path.name} has no repository or lab reference except the hosted mark", not re.search(r"github|iamabs3c|aliensfault", text, re.I))

    inst = json.loads(INSTALLER.read_text())
    props = inst["resources"][1]["properties"]
    check("installer carries the template and form as text", props["mainTemplate"].startswith("[json(variables(")
          and json.loads(inst["variables"]["uiFormText"]) == form and json.loads(inst["variables"]["mainTemplateText"]) == json.loads(MAIN.read_text()))

    rc = subprocess.run([sys.executable, str(HERE / "build_forms.py"), "--check"], capture_output=True, text=True)
    check("createUiDefinition, uiFormDefinition and the installer are current (build_forms.py --check)", rc.returncode == 0, (rc.stdout + rc.stderr).strip())

    print(f"\n{len(failures)} failed" if failures else "\nall passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
