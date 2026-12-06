#!/usr/bin/env python3
"""The complete list of options of Abstract Security for Microsoft Sentinel, read from the code, and the checks that hold
the help text and the item lists to it.

    python tools/sentinel-solution/options_catalog.py [--check]

Writes templates/azure/azure-destination-sentinel-solution/content/options.json and tools/sentinel-solution/lab/r7/options-list.md.
Every value comes from a generated file: the abstract-sentinel module (its help, its flag tables and its dispatch), its
manifest (the --items ids and aliases, the form choices), content/items.json (playbooks, automation rules, connectors),
the piece catalog and the compiled solution template (the destinations). Nothing is typed by hand except WAIVED below.

check() returns the mismatches: an option the code accepts that the help or a list leaves out, or one the help or a list
names that the code does not accept. WAIVED holds the gaps in the abstract-sentinel source (tools/sentinel-solution/cli,
owned by round 6); a waived entry that is no longer a gap is itself a mismatch, so the waiver cannot outlive the defect.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SOL = REPO / "templates" / "azure" / "azure-destination-sentinel-solution"
CLI = REPO / "templates" / "azure" / "_cli" / "abstract-sentinel"
PIECES = REPO / "templates" / "azure" / "_pieces" / "azure-destination-sentinel-solution"
OUT_JSON = SOL / "content" / "options.json"
OUT_MD = HERE / "lab" / "r7" / "options-list.md"

# Gaps in the abstract-sentinel source, which round 7 does not edit (tools/sentinel-solution/cli is round 6's).
# Key: (kind, value). Each must still be a gap, or check() reports it as stale.
WAIVED = {
    ("flag", "action"): "round 6: accepted, not in the help (legacy menu compatibility)",
    ("flag", "content"): "round 6: accepted, not in the help (legacy menu compatibility)",
    ("flag", "help"): "round 6: accepted, not in the help's Options block (the help names 'help' as a command)",
    ("flag", "legacy-menu"): "round 6: accepted, not in the help",
    ("flag", "list"): "round 6: accepted, not in the help (legacy --list pieces)",
    ("flag", "log"): "round 6: accepted, not in the help",
    ("flag", "log-file"): "round 6: accepted, not in the help",
    ("flag", "output-folder"): "round 6: accepted, not in the help",
    ("flag", "piece"): "round 6: accepted, not in the help (legacy menu compatibility)",
    ("flag", "piece-parameters"): "round 6: accepted, not in the help",
    ("flag", "playbooks"): "round 6: accepted, not in the help (legacy menu compatibility)",
    ("flag", "remove"): "round 6: accepted, not in the help (legacy menu compatibility)",
    ("flag", "run-in"): "round 6: accepted, not in the help",
    ("flag", "subscription-reader"): "round 6: accepted, not in the help",
    ("flag", "template-base"): "round 6: accepted, not in the help",
    ("flag", "what-if-only"): "round 6: accepted, not in the help",
    ("flag", "workspace-group"): "round 6: accepted, not in the help",
    ("list", "asim"): "round 6: 'list asim' works, the help lists items | sections | vendors | families",
    ("list", "lake"): "round 6: 'list lake' works, the help lists items | sections | vendors | families",
    ("action", "setup update"): "round 6: setup takes update, the help says status | install",
    ("action", "identity update"): "round 6: every section takes update, the help leaves it out here",
    ("action", "workspace update"): "round 6: every section takes update, the help leaves it out here",
    ("action", "abstract update"): "round 6: every section takes update, the help leaves it out here",
    ("action", "discovery update"): "round 6: every section takes update, the help leaves it out here",
    ("command", "report"): "round 6: 'report' is accepted as another name for 'reports', not in the help",
}


def _psm() -> str:
    return (CLI / "AbstractSentinel.psm1").read_text(encoding="utf-8")


def _need(rx: str, text: str, what: str, flags=re.S) -> re.Match:
    m = re.search(rx, text, flags)
    if not m:
        raise SystemExit(f"options_catalog: could not find {what} in AbstractSentinel.psm1; update the reader")
    return m


def _block(help_: str, header: str) -> str:
    """The lines under a help header, up to the next header (a line that starts in column 0). Blank lines inside the
    block do not end it: the flags kept from the earlier scripts were once in a paragraph after a blank line, and a
    reader that stopped there called them undocumented."""
    lines = help_.splitlines()
    try:
        start = lines.index(header) + 1
    except ValueError:
        raise SystemExit(f"options_catalog: the help has no '{header}' header; update the reader")
    out = []
    for line in lines[start:]:
        if line and not line[0].isspace():
            break
        out.append(line)
    return "\n".join(out)


def _without_block(help_: str, header: str) -> str:
    lines, out, skip = help_.splitlines(), [], False
    for line in lines:
        if line and not line[0].isspace():
            skip = line == header
        if not skip:
            out.append(line)
    return "\n".join(out)


def cli_facts() -> dict:
    t = _psm()
    help_ = _need(r"\$script:Help = @'\n(.*?)\n'@", t, "the help text").group(1)
    value = re.findall(r"'([a-z-]+)'", _need(r"\$script:ValueFlags = @\((.*?)\)", t, "ValueFlags").group(1))
    switch = re.findall(r"'([a-z-]+)'", _need(r"\$script:SwitchFlags = @\((.*?)\)", t, "SwitchFlags").group(1))
    options_block = _block(help_, "Options")
    sections_block = _block(help_, "Sections and actions")
    help_actions, help_list = {}, set()
    for line in sections_block.splitlines():
        m = re.match(r"\s{2}([a-z-]+(?:\s\|\s[a-z-]+)*)(?:\s{2,}(.*))?$", line)
        if not m:
            continue
        cmd, rest = m.group(1), m.group(2) or ""
        acts = re.match(r"((?:[a-z-]+)(?:\s\|\s[a-z-]+)*)", rest)
        if cmd == "list":
            help_actions["list"] = set()
            help_list = set(re.findall(r"[a-z-]+", acts.group(1))) if acts else set()
        elif " | " in cmd:          # "version | help": commands with no action
            for c in cmd.split(" | "):
                help_actions[c] = set()
        elif acts and " | " in acts.group(1) or (acts and cmd in ("update",)):
            help_actions[cmd] = set(re.findall(r"[a-z-]+", acts.group(1))) if " | " in acts.group(1) else set()
        else:
            help_actions[cmd] = set()
    # What the dispatch accepts.
    generic = set(re.findall(r"'(\w+)'", _need(r"if \(\$act -notin ('status', 'install', 'update', 'remove')\)", t,
                                                "the section action check").group(1)))
    sec_names = re.findall(r"'(\w+)'", _need(r"\{ \$_ -in ('identity'[^}]*?) \} \{\s*\$sec = \$P.Command", t, "the section list").group(1))
    code_actions = {s: set(generic) for s in sec_names}
    # Section actions handled before the generic check: if ($sec -eq 'playbooks' -and $act -eq 'test') ...
    for sec, act in re.findall(r"if \(\$sec -eq '(\w+)' -and \$act -eq '([\w-]+)'\)", t):
        code_actions.setdefault(sec, set()).add(act)
    code_actions["discovery"] |= set(re.findall(r"'(\w+)'", _need(r"\$act -in ('inventory'[^)]*?)\) \{ return \(Invoke-AbsItem", t,
                                                                  "the discovery run actions").group(1)))
    code_actions["setup"] = set(re.findall(r"'(\w+)'", _need(r"function Invoke-AbsSetup.*?ValidateSet\(([^)]*)\)", t, "setup's actions").group(1)))
    settings_block = _need(r"\n        'settings' \{(.*?)default \{ throw \"settings takes", t, "the settings dispatch").group(1)
    code_actions["settings"] = set(re.findall(r"\n\s+'([a-z-]+)' \{", settings_block))
    code_actions["update"] = set()
    list_block = _need(r"\n\s+'list' \{(.*?)default \{ throw 'list takes", t, "the list dispatch").group(1)
    code_list = set(re.findall(r"\n\s+'([a-z]+)' \{", list_block))
    top = set()
    for m in re.finditer(r"\n        (?:'([a-z]+)'|\{ \$_ -in ([^}]*?) \}) \{", _need(r"function Invoke-AbsCommand.*?\n    switch \(\$P.Command\) \{(.*?)\n        default \{ throw \"Unknown command", t, "the command dispatch").group(1)):
        top |= {m.group(1)} if m.group(1) else set(re.findall(r"'([a-z]+)'", m.group(2)))
    top |= {"version", "help"} if re.search(r"'version'", t) else set()
    special_items = set(re.findall(r"\$n -notin ([^)]*?)\)", _need(r"function Resolve-AbsItemList.*?\n\}", t, "Resolve-AbsItemList").group(0))[0].replace("'", "").replace(" ", "").split(","))
    return {"help": help_, "value_flags": value, "switch_flags": switch,
            # A flag counts as documented when any part of the help but the examples names it. The earlier reader took
            # the Options block only, so a later "Options kept from the earlier scripts" block read as undocumented.
            "help_flags": set(re.findall(r"--([a-z][a-z-]+)", _without_block(help_, "Examples"))),
            "help_actions": help_actions, "help_list": help_list, "code_actions": code_actions, "code_list": code_list,
            "commands": top, "special_items": special_items}


def gather() -> dict:
    cli = cli_facts()
    man = json.loads((CLI / "manifest.json").read_text(encoding="utf-8"))
    items = json.loads((SOL / "content" / "items.json").read_text(encoding="utf-8"))["items"]
    cat = json.loads((PIECES / "catalog.json").read_text(encoding="utf-8"))["pieces"]
    tpl = json.loads((SOL / "azuredeploy.json").read_text(encoding="utf-8"))
    by_id = {i["id"]: i for i in man["items"]}
    aliases = sorted({a for i in man["items"] for a in i.get("aliases", [])})
    families = [f["id"] for f in man["form"]["families"]]
    dests = [{"rule": "the main rule (dataCollectionRuleName, default abstract-dcr)", "kind": "Azure Sentinel Destination"}]
    dests += [{"rule": f"<dataCollectionRuleName>-{f}", "kind": "Azure Sentinel Destination"} for f in families]
    p = tpl["parameters"]
    return {
        "description": "Generated by tools/sentinel-solution/options_catalog.py from the abstract-sentinel module, its manifest, "
                       "content/items.json, the piece catalog and azuredeploy.json. Do not edit.",
        "commands": {c: sorted(cli["code_actions"].get(c, set())) for c in sorted(cli["commands"])},
        "listActions": sorted(cli["code_list"]),
        "items": [{"id": i["id"], "section": i["section"], "kind": i["kind"], "label": i["label"], "aliases": i.get("aliases", [])}
                  for i in man["items"]],
        "itemGroups": sorted(set(aliases) | cli["special_items"]),
        "valueFlags": sorted(cli["value_flags"]),
        "switches": sorted(cli["switch_flags"]),
        "choices": [c.get("id") or c.get("value") for c in man["form"]["choices"]],
        "vendors": [v["option"] for v in man["form"]["vendors"]],
        "families": families,
        "asimSchemas": [v["id"] for v in man["form"]["asim"]],
        "lakeCategories": [v["id"] for v in man["form"]["lake"]],
        "playbooks": [x["name"] for x in items["playbooks"]],
        "automationRules": [{"name": x["name"], "switch": x["switch"]} for x in items["automationRules"]],
        "dataConnectors": [x["name"] for x in items["dataConnectors"]],
        "destinations": {"type": "Azure Sentinel Destination (one Abstract configuration per Data Collection Rule, no routes)",
                         "perRule": dests, "switches": ["createAbstractDestination", "abstractDestinationActive"],
                         "integrationId": p.get("abstractIntegrationId", {}).get("defaultValue"),
                         "cli": [i for i in ("abstract-destination", "destination") if i in by_id]},
        "_cli": cli, "_man": man, "_items": items, "_cat": cat,
    }


def check(g: dict | None = None) -> list[str]:
    g = g or gather()
    cli, man, items, cat = g["_cli"], g["_man"], g["_items"], g["_cat"]
    bad, gaps = [], set()

    def gap(kind, value, msg):
        gaps.add((kind, value))
        if (kind, value) not in WAIVED:
            bad.append(msg)

    accepted = set(cli["value_flags"]) | set(cli["switch_flags"])
    for f in sorted(accepted - cli["help_flags"]):
        gap("flag", f, f"--{f} is accepted but the help does not name it")
    for f in sorted(cli["help_flags"] - accepted - {"items"} if "items" in accepted else cli["help_flags"] - accepted):
        bad.append(f"the help names --{f}, which the code does not accept")
    for a in sorted(cli["code_list"] - cli["help_list"]):
        gap("list", a, f"'list {a}' works but the help does not name it")
    for a in sorted(cli["help_list"] - cli["code_list"]):
        bad.append(f"the help names 'list {a}', which the code does not accept")
    for c in sorted(cli["commands"] - set(cli["help_actions"]) - {"deploy", "remove", "status"}):
        gap("command", c, f"command '{c}' works but the help does not name it")
    for c, acts in sorted(cli["code_actions"].items()):
        shown = cli["help_actions"].get(c)
        if shown is None:
            bad.append(f"section '{c}' is not in the help"); continue
        for a in sorted(acts - shown):
            gap("action", f"{c} {a}", f"'{c} {a}' works but the help does not name it")
        for a in sorted(shown - acts):
            bad.append(f"the help names '{c} {a}', which the code does not accept")
    ids = {i["id"] for i in man["items"]}
    names = ids | set(g["itemGroups"])
    for line in cli["help"].splitlines():
        for grp in re.findall(r"--items ([a-z0-9,\-]+)", line):
            for n in grp.split(","):
                if n and n not in names and n not in ("a", "b", "name"):
                    bad.append(f"the help's --items example names '{n}', which is not an item")
    # The manifest's items against the solution's own item list.
    def ids_with(prefix):
        return sorted(i[len(prefix):] for i in ids if i.startswith(prefix))
    if ids_with("rule-") != sorted(r["id"] for r in items["analyticsRules"]):
        bad.append(f"rule items {ids_with('rule-')} differ from items.json {[r['id'] for r in items['analyticsRules']]}")
    label = {p["id"]: p["label"] for p in cat}
    if sorted(label[f"hunt-{h}"] for h in ids_with("hunt-")) != sorted(h["name"] for h in items["huntingQueries"]):
        bad.append("hunting query items differ from items.json")
    wb = sorted(label[f"workbook-{w}"].replace("Workbook ", "") for w in ids_with("workbook-"))
    if wb != sorted(w["name"].split(": ", 1)[1] for w in items["workbooks"]):
        bad.append(f"workbook items {wb} differ from items.json")
    pb = sorted(label[f"playbook-{x}"].replace("Playbook ", "") for x in ids_with("playbook-") if f"playbook-{x}" in label and x != "connector")
    if pb != sorted(g["playbooks"]):
        bad.append(f"playbook items {pb} differ from items.json {g['playbooks']}")
    want_dc = {"data-connector": "Abstract Security", "api-connector": "Abstract Security (API connector)"}
    if sorted(want_dc[i] for i in ids if i in want_dc) != sorted(g["dataConnectors"]):
        bad.append(f"connector items differ from items.json {g['dataConnectors']}")
    cli_auto = sorted(r["properties"]["displayName"] for r in man.get("automationRules", []))
    pb_auto = sorted(r["name"] for r in items["automationRules"] if r["switch"] == "deployPlaybookAutomationRules")
    if cli_auto != pb_auto:
        bad.append(f"the CLI's automation rules {cli_auto} differ from the template's playbook rules {pb_auto}")
    label_rules = [r["name"] for r in items["automationRules"] if r["switch"] != "deployPlaybookAutomationRules"]
    content_what = next((i["what"] for i in man["items"] if i["id"] == "content"), "")
    if label_rules and "automation rul" not in content_what:
        bad.append(f"the label rule {label_rules} is installed by no CLI item")
    for prefix, values in (("vendor-", g["vendors"]), ("family-", g["families"])):
        if ids_with(prefix) != sorted(values):
            bad.append(f"{prefix}* items {ids_with(prefix)} differ from the form's {sorted(values)}")
    if not set(ids_with("hub-")) <= set(g["vendors"]):
        bad.append(f"hub items name vendors the form does not have: {sorted(set(ids_with('hub-')) - set(g['vendors']))}")
    # The portal form offers the same vendors, families and choices as the CLI.
    form = json.loads((SOL / "createUiDefinition.json").read_text(encoding="utf-8"))
    els = {}
    def walk(n):
        if isinstance(n, dict):
            if "name" in n and "type" in n:
                els.setdefault(n["name"], n)
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)
    walk(form["parameters"])
    def allowed(name):
        return sorted(o["value"] for o in els[name]["constraints"]["allowedValues"]) if name in els else None
    for ctl, values in (("ctLaneFamilies", g["families"]), ("choice", g["choices"])):
        got = allowed(ctl)
        if ctl == "choice" and got:      # the form's 'custom' picks parts; the CLI picks them with --items
            got = [x for x in got if x != "custom"]
        if got is None:
            bad.append(f"the portal form has no {ctl} control to compare"); continue
        if got != sorted(values):
            bad.append(f"the portal form's {ctl} {got} differs from the CLI's {sorted(values)}")
    for k in sorted(set(WAIVED) - gaps):
        bad.append(f"waived {k} is no longer a gap: remove it from WAIVED")
    return bad


def public(g: dict) -> dict:
    return {k: v for k, v in g.items() if not k.startswith("_")}


def markdown(g: dict) -> str:
    o = public(g)
    L = ["# Abstract Security for Microsoft Sentinel: every option", "",
         "Generated by `tools/sentinel-solution/options_catalog.py` from the code. Do not edit. Gaps waived for round 6 are at the end.", ""]
    L += ["## Commands and actions", ""] + [f"- `{c}`: {', '.join(a) if a else '(no action)'}" for c, a in o["commands"].items()]
    L += ["", f"`list` takes: {', '.join(o['listActions'])}", "", f"## --items values ({len(o['items'])} items)", ""]
    for sec in dict.fromkeys(i["section"] for i in o["items"]):
        L.append(f"- {sec}: " + ", ".join(f"`{i['id']}`" for i in o["items"] if i["section"] == sec))
    L += ["", "Group names (an alias for several items, or the ones in the settings): " + ", ".join(f"`{x}`" for x in o["itemGroups"]), ""]
    L += [f"## Flags", "", "Take a value: " + ", ".join(f"`--{x}`" for x in o["valueFlags"]), "",
          "Switches: " + ", ".join(f"`--{x}`" for x in o["switches"]), ""]
    L += ["## Choices and catalogs", "", "- choices: " + ", ".join(o["choices"]), "- vendors: " + ", ".join(o["vendors"]),
          "- families: " + ", ".join(o["families"]), "- ASIM schemas: " + ", ".join(o["asimSchemas"]),
          "- lake categories: " + ", ".join(o["lakeCategories"]), ""]
    L += ["## Playbooks", ""] + [f"- {p}" for p in o["playbooks"]]
    L += ["", "## Automation rules", ""] + [f"- {a['name']} ({a['switch']})" for a in o["automationRules"]]
    L += ["", "## Data connectors", ""] + [f"- {d}" for d in o["dataConnectors"]]
    d = o["destinations"]
    L += ["", "## Destinations", "", f"Type: {d['type']}. Switches: {', '.join(d['switches'])}. CLI items: {', '.join(d['cli'])}.", ""]
    L += [f"- {x['rule']}" for x in d["perRule"]]
    L += ["", "## Gaps waived for round 6 (the abstract-sentinel source)", ""] + [f"- {k[0]} `{k[1]}`: {v}" for k, v in sorted(WAIVED.items())]
    return "\n".join(L) + "\n"


def render() -> tuple[str, str]:
    g = gather()
    return json.dumps(public(g), indent=1, ensure_ascii=False) + "\n", markdown(g)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    js, md = render()
    if a.check:
        stale = [p.name for p, t in ((OUT_JSON, js), (OUT_MD, md)) if not p.is_file() or p.read_text(encoding="utf-8") != t]
        bad = check()
        for b in bad:
            print("MISMATCH", b)
        if stale:
            print("STALE", stale)
        return 1 if bad or stale else 0
    OUT_JSON.write_text(js, encoding="utf-8")
    OUT_MD.write_text(md, encoding="utf-8")
    bad = check()
    for b in bad:
        print("MISMATCH", b)
    print(f"wrote {OUT_JSON.relative_to(REPO)} and {OUT_MD.relative_to(REPO)}; {len(bad)} mismatch(es)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
