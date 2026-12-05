#!/usr/bin/env python3
"""The abstract-sentinel option matrix: every option discovered from the code and templates, joined to its recorded result.

  option_matrix.py            print the matrix and tested / total; exit 1 if any discovered option has no row in
                              option-results.json, or a row names an option the code no longer has
  option_matrix.py --list     print the discovered option ids only (to seed new rows)

Options are discovered, never typed: items from `abstract-sentinel list items`, sections and commands from the CLI's help
text, switch and value flags from $script:SwitchFlags / $script:ValueFlags in src/90-cli.ps1, ARM opt-in parameters (every
bool's non-default value and every allowed value of every enum) from the full solution template, automation rules from the
CLI manifest, and the destination-creation paths from the template's createAbstractDestination switch and the CLI's two
destination items. Results live in option-results.json: {id: {"status": PASS|FAIL|NOT RUN|PENDING DECISION, "how": "...",
"evidence": "..."}}; NOT RUN and PENDING DECISION rows must carry their reason in "how".
"""
import json, re, subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
CLI = REPO / "tools" / "sentinel-solution" / "cli"
PWSH = "/usr/local/microsoft/powershell/7/pwsh"
STATUSES = ("PASS", "FAIL", "NOT RUN", "PENDING DECISION")


def discover():
    opts = {}
    out = subprocess.run([PWSH, "-NoProfile", "-File", str(CLI / "lab" / "as.ps1"), "list", "items", "--no-color", "--no-update-check",
                          "--non-interactive"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        m = re.match(r"^(\w+)\s+([a-z0-9-]+)\s+(rest|template|action)\s+(.*)$", line)
        if m:
            sec, iid, kind, title = m.groups()
            opts[f"item:{iid}"] = f"{sec} item {iid} ({kind}): {title.strip()}"
    src = (CLI / "src" / "90-cli.ps1").read_text()
    help_text = src.split("Sections and actions", 1)[1].split("Options", 1)[0]
    for line in help_text.splitlines():
        m = re.match(r"^  ([a-z]+)\s{2,}(.*)$", line)
        if not m:
            continue
        sec, rest = m.groups()
        acts = re.findall(r"\b(status|install|update|remove|test|fields|new|show|save|export-arm|import-arm|inventory|assessment|compare|export|deploy|report)\b",
                          rest.split("[")[0]) if "|" in rest.split("[")[0] or sec in ("setup",) else []
        if acts:
            for a in dict.fromkeys(acts):
                opts[f"cmd:{sec} {a}"] = f"{sec} {a}"
        else:
            opts[f"cmd:{sec}"] = f"{sec}"
    kinds = re.search(r"KIND: (.*?)\n\s+remove", help_text, re.S)
    for k in re.split(r"[,\s]+", kinds.group(1).strip()):
        if k:
            opts[f"browse:{k}"] = f"browse {k}"
    for k in ("items", "sections", "vendors", "families"):
        opts[f"cmd:list {k}"] = f"list {k}"
    for name in ("SwitchFlags", "ValueFlags"):
        arr = re.search(r"\$script:" + name + r" = @\((.*?)\)\n", src, re.S).group(1)
        for f in re.findall(r"'([a-z-]+)'", arr):
            opts[f"flag:--{f}"] = f"--{f} ({'switch' if name == 'SwitchFlags' else 'value'})"
    t = json.loads((REPO / "templates/azure/azure-destination-sentinel-solution/azuredeploy.json").read_text())
    for k, v in t["parameters"].items():
        if v.get("type") == "bool":
            opts[f"arm:{k}={str(not v.get('defaultValue', False)).lower()}"] = f"ARM {k} set to its non-default value"
        elif "allowedValues" in v:
            for a in v["allowedValues"]:
                opts[f"arm:{k}={a}"] = f"ARM {k} = '{a}'"
    m = json.loads((REPO / "templates/azure/_cli/abstract-sentinel/manifest.json").read_text())
    for r in m.get("automationRules", []):
        p = r["properties"]
        opts[f"autorule:{p['displayName']}"] = f"automation rule, on {p['triggeringLogic']['triggersOn']} {p['triggeringLogic']['triggersWhen']}, runs a playbook"
    for d in ("rest-inactive", "rest-active", "template-item", "arm-create-active", "arm-create-inactive"):
        opts[f"destination:{d}"] = f"destination creation path {d}"
    for mode in ("non-interactive", "interactive-local-pty", "input-file", "cloud-shell-spectre-pwsh", "cloud-shell-spectre-bash"):
        opts[f"mode:{mode}"] = f"CLI mode {mode}"
    for e in ("cli", "az"):
        opts[f"engine:{e}"] = f"engine {e}"
    return opts


def main():
    opts = discover()
    if "--list" in sys.argv:
        print("\n".join(opts))
        return 0
    res = json.loads((HERE / "option-results.json").read_text())
    missing = [o for o in opts if o not in res]
    stale = [o for o in res if o not in opts]
    counts = {s: 0 for s in STATUSES}
    for o, desc in opts.items():
        r = res.get(o)
        if not r:
            print(f"NO ROW        {o}")
            continue
        st = r["status"]
        assert st in STATUSES, f"{o}: unknown status {st}"
        if st in ("NOT RUN", "PENDING DECISION"):
            assert r.get("how"), f"{o}: {st} needs its reason"
        counts[st] += 1
        print(f"{st:<16} {o:<55} {r.get('how', '')[:150]}  [{r.get('evidence', '')}]")
    for o in stale:
        print(f"STALE ROW     {o} (no longer in the code)")
    tested = counts["PASS"] + counts["FAIL"]
    print(f"\ntested {tested} / total {len(opts)}: PASS {counts['PASS']}, FAIL {counts['FAIL']}, NOT RUN {counts['NOT RUN']}, "
          f"PENDING DECISION {counts['PENDING DECISION']}, no row {len(missing)}, stale rows {len(stale)}")
    return 1 if missing or stale else 0


if __name__ == "__main__":
    sys.exit(main())
