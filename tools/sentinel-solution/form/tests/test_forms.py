#!/usr/bin/env python3
"""Static checks for the two portal forms. Standard library only. Run: python3 tests/test_forms.py   (exit 1 on any failure)

What it catches, each check being a defect that happened while building these forms (2026-11-08):
  - an output that is not a template parameter, or a template parameter the form never sets;
  - a function the portal's form language does not have (union): "Unknown function", the form stops loading;
  - bracket indexing inside an expression: the form stops loading;
  - parse() of cut-up text: if() evaluates both branches and parse('') stops the form;
  - first(filter(...)).member: first() of an empty array is null and a member of null stops the form;
  - a Key Vault secret URI output without ?api-version: the playbooks GET the URI as written;
  - generated files that are stale against build_forms.py;
  - help text written as a label chain ("What: ... When: ...") with no recommendation or reason (product owner, 2026-12-05).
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

sys.path.insert(0, str(HERE))
import help_text  # noqa: E402
import cuidef_eval  # noqa: E402

failures: list[str] = []

# The help text's wording rules (help_text.py). Words this project does not use, matched as whole words in any case; the
# real names that contain one are kept: a hunting query, and the two setup menu choices a preset form names.
UNUSED = re.compile(r"(?<![\w-])(seamless(?:ly)?|robust|leverag\w*|empower\w*|only|first|best|by far|lanes?|catch-all|data plane)(?![\w-])",
                    re.I)
KEPT_NAMES = ["Sources stored only in the Abstract table", "Azure resources only", "Content only"]
LABELS = re.compile(r"\b(?:What|When|Consequence|Portal):")
OTHER_VENDORS = re.compile(r"\b(?:Cribl|Splunk|Datadog|Elastic|Logstash|Fluentd|Fluent Bit|Sumo Logic|Edge Delta|Observo|Tenzir|Vector)\b")
REASON = re.compile(r"\b(?:because|so|since|to avoid|to keep|which means)\b", re.I)


def banned_words(text: str) -> list:
    for name in KEPT_NAMES:
        text = text.replace(name, "")
    return [m.group(0) for m in UNUSED.finditer(text)]


def mean_sentence_words(text: str) -> float:
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]
    return sum(len(s.split()) for s in sentences) / max(1, len(sentences))


def visible_prose(expr: str) -> str:
    """The literals an expression shows: what concat() joins and what if() and coalesce() return, never a condition."""
    out = []
    def walk(n):
        if n[0] == "lit" and isinstance(n[1], str):
            out.append(n[1])
        elif n[0] == "call" and n[1] in ("concat", "coalesce"):
            for a in n[2]:
                walk(a)
        elif n[0] == "call" and n[1] == "if":
            for a in n[2][1:]:
                walk(a)
    walk(cuidef_eval.parse_expr(expr[1:-1]))
    return " ".join(out)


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
    check("four preset forms, one per fixed menu choice", len(presets) == 4, f"{[p.name for p in presets]}")
    for pf in presets:
        doc = json.loads(pf.read_text())
        outs = set(doc["parameters"]["outputs"])
        bad = refs_ok(doc)
        text = pf.read_text()
        check(f"{pf.name}: outputs are template parameters, references resolve, the menu is fixed",
              outs <= template and not bad and "basics('choice')" not in text
              and {"deployDataPlane", "deployContent"} <= outs,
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

    # Help text (help_text.py): every control a customer fills in has an entry whose four parts are filled in, and whose
    # recommendation gives its reason. The selector's tips are per sub-field; its password tip is help_text's "sp".
    skip_types = {"Microsoft.Solutions.ArmApiControl", "Microsoft.Solutions.GraphApiControl", "Microsoft.Common.TextBlock", "Microsoft.Common.InfoBox", "Microsoft.Common.Section"}
    def flat(els):
        for el in els:
            if el["type"] == "Microsoft.Common.Section":
                yield from flat(el["elements"])
            else:
                yield el
    controls = list(flat(cuid["parameters"]["basics"] + [e for st in cuid["parameters"]["steps"] for e in st["elements"]]))
    filled_in = [el for el in controls if el["type"] not in skip_types and not el["name"].endswith("Block")]   # a blocker: nothing to fill in
    bad_help = []
    for el in filled_in:
        entry = help_text.HELP.get(el["name"])
        if not entry or not all((entry.get(p) or "").strip() for p in help_text.PARTS) or not REASON.search(entry["recommend"]):
            bad_help.append(el["name"])
    check("every control a customer fills in has a help_text entry: does, creates, recommend (with its reason), watch",
          not bad_help, f"bad={bad_help}")

    # Every rendered tooltip and info box reads as plain sentences: no field labels, none of the words this project does not
    # use, no other pipeline vendor, and sentences of 22 words or fewer on average. An info box built from an expression is
    # read through its visible literals (the ones concat() joins and if() returns, not its conditions).
    texts = []
    for doc_name, doc in [("createUiDefinition", cuid)] + [(pf.name, json.loads(pf.read_text())) for pf in presets]:
        p = doc["parameters"]
        for el in flat(p["basics"] + [e for st in p["steps"] for e in st["elements"]]):
            tip = el.get("toolTip")
            tips = [tip] if isinstance(tip, str) else [t for t in (tip or {}).values() if isinstance(t, str)]
            texts += [(doc_name, el["name"], "tooltip", t) for t in tips]
            if el["type"] in ("Microsoft.Common.InfoBox", "Microsoft.Common.TextBlock"):
                t = el["options"]["text"]
                kind = "info box" if el["type"].endswith("InfoBox") else "text block"
                texts.append((doc_name, el["name"], kind, visible_prose(t) if t.startswith("[") else t))
        texts.append((doc_name, "location", "tooltip", p["config"]["basics"]["location"]["toolTip"]))
    worded, long_ = [], []
    for doc_name, name, kind, t in texts:
        if LABELS.search(t) or banned_words(t) or OTHER_VENDORS.search(t):
            worded.append(f"{doc_name}:{name}:{(LABELS.findall(t) + banned_words(t) + OTHER_VENDORS.findall(t))}")
        if kind != "text block" and mean_sentence_words(t) > 22:   # a text block may carry a list as one sentence
            long_.append(f"{doc_name}:{name}:{mean_sentence_words(t):.1f}")
    check("tooltips and info boxes carry no field labels, no unused words and no other pipeline vendor", not worded,
          f"{worded[:8]}")
    check("tooltips and info boxes average 22 words a sentence or fewer", not long_, f"{long_[:8]}")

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
