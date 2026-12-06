#!/usr/bin/env python3
"""The abstract-sentinel option matrix: every option discovered from the code and templates, joined to its recorded result.

  option_matrix.py            print the matrix and tested / total; exit 1 if any discovered option has no row in
                              option-results.json, or a row names an option the code no longer has
  option_matrix.py --list     print the discovered option ids only (to seed new rows)
  option_matrix.py --derive   rebuild option-results.json from the evidence files and option-overrides.json

A result is derived, never typed. --derive reads every round-6 evidence file (516 and up). For each
`$ abstract-sentinel ...` line it takes the `# exit code N` that follows, and it reads the batch 3 what-if table
(`arm:NAME=VALUE <tab> exit N ... delete N`). An option is PASS when at least one exercising command exited 0 (an ARM
value also needs 0 Delete lines), and FAIL when every one failed. option-overrides.json may only add NOT RUN or PENDING
DECISION rows (each with its reason), or a PASS that names an evidence file and a "needle" the check proves is in it.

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
    for k in ("items", "sections", "vendors", "families", "asim", "lake"):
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
    # Rows Round 7's options.json names that the help-line parse above misses (checked against
    # templates/azure/azure-destination-sentinel-solution/content/options.json on sentinel-round7, 2026-12-06).
    for c in ("deploy", "status", "version", "help", "report"):
        opts[f"cmd:{c}"] = f"{c}"
    opts["autorule:Abstract Security - Label Abstract incidents"] = "automation rule from the content (deployAutomationRules), labels Abstract incidents"
    groups = sorted({a for i in m.get("items", []) for a in i.get("aliases", [])} | {"vendors", "families", "hub", "content-hub"})
    for g in groups:
        opts[f"group:{g}"] = f"--items group name {g}"
    for c in m["form"]["choices"]:
        opts[f"choice:{c['value']}"] = f"--choice {c['value']}"
    for a in m["form"]["asim"]:
        opts[f"asim:{a['id']}"] = f"--asim {a['id']}"
    for a in m["form"]["lake"]:
        opts[f"lake:{a['id']}"] = f"--lake-categories {a['id']}"
    for d in ("rest-inactive", "rest-active", "template-item", "arm-create-active", "arm-create-inactive"):
        opts[f"destination:{d}"] = f"destination creation path {d}"
    for mode in ("non-interactive", "interactive-local-pty", "input-file", "cloud-shell-spectre-pwsh", "cloud-shell-spectre-bash"):
        opts[f"mode:{mode}"] = f"CLI mode {mode}"
    for e in ("cli", "az"):
        opts[f"engine:{e}"] = f"engine {e}"
    return opts


EVIDENCE = REPO / "tools" / "sentinel-solution" / "lab" / "evidence"
# The flags run_r6.sh's as() adds to every command it runs (tools/sentinel-solution/cli/lab/run_r6.sh, function as).
# Flags the old menus' converter reads only after `if (-not $act) { return $Parsed }` (src/90-cli.ps1,
# ConvertFrom-AbsLegacy): without --action they are accepted and ignored, so only a command with --action exercises them.
LEGACY_ONLY = ("--what-if-only", "--template-base", "--log-file", "--log", "--playbooks", "--content", "--remove", "--run-in")
HARNESS_FLAGS = ("--engine", "--settings", "--report-dir", "--no-update-check", "--no-color", "--non-interactive")


def removed_nothing(lines, i):
    """True when the run record after line i (run_r6.sh appends it) lists nothing removed."""
    for j in range(i + 1, len(lines)):
        if lines[j].startswith("$ abstract-sentinel "):
            return False                      # no run record for this command: nothing to judge by
        if lines[j].startswith("# run record "):
            block = []
            for x in lines[j + 1:]:
                block.append(x)
                if x == "}":
                    break
            try:
                return json.loads("\n".join(block)).get("removed") == []
            except ValueError:
                return False
    return False


def exercised(opts):
    """{option id: [(evidence id, exit code, command)]} from the evidence files themselves."""
    hits = {}
    files = sorted(f for f in EVIDENCE.glob("*.txt") if re.match(r"^5(1[6-9]|[2-9]\d)-", f.name))
    for f in files:
        eid = f.name.split("-", 1)[0]
        lines = f.read_text(errors="replace").splitlines()
        harness = any(l.startswith("# abstract-sentinel round 6, engine") for l in lines[:3])
        for i, line in enumerate(lines):
            m = re.match(r"^arm:([^=\t]+)=([^\t]*)\texit (\d+)\tcreate \d+\tmodify \d+\tdelete (\d+)\tignore \d+\tsent ([^\t]*)", line)
            if m:
                # PASS needs exit 0, no Delete, and the requested value sent to every stack (the first batch 3 run, before
                # the --param fix, has no "sent" column and so never counts).
                want = m.group(2)
                sent = [x.strip('"') for x in m.group(5).split(",")] if m.group(5) != "none" else []
                ok = int(m.group(3)) == 0 and int(m.group(4)) == 0 and len(sent) == 2 and all(x == want for x in sent)
                rc = 0 if ok else (int(m.group(3)) or 1)
                cli_rc = int(m.group(3))
                m = re.match(r"^arm:(\S+)", line)
                hits.setdefault("arm:" + m.group(1), []).append((eid, rc, "intake install --items solution --param solution." + m.group(1) + " --what-if"))
                for o in ("cmd:intake install", "item:solution", "flag:--param", "flag:--what-if", "flag:--items"):
                    hits.setdefault(o, []).append((eid, cli_rc, "batch 3 what-if"))
                continue
            if not line.startswith("$ abstract-sentinel "):
                continue
            rc = next((int(x.split()[-1]) for x in lines[i + 1:] if x.startswith("# exit code ")), None)
            if rc is None:
                continue
            cmd = line[len("$ abstract-sentinel "):].strip()
            if cmd.startswith("KEY:"):
                cmd = cmd[4:]          # run_r6.sh marks a command that gets the tenant key for that one run
            w = cmd.split()
            # A remove that exits 0 having removed nothing has not exercised its delete path (round 6: intake remove and
            # --action remove found no record and reported success). Its run record's "removed" list says so.
            if rc == 0 and (w[0] in ("remove", "uninstall") or (len(w) > 1 and w[1] == "remove") or "--remove" in w or ("--action" in w and "remove" in w)):
                if removed_nothing(lines, i):
                    continue
            ids = set()
            if len(w) > 1 and f"cmd:{w[0]} {w[1]}" in opts:
                ids.add(f"cmd:{w[0]} {w[1]}")
            elif f"cmd:{w[0]}" in opts:
                ids.add(f"cmd:{w[0]}")
            # The same handler as an item of the same id (src/90-cli.ps1: discovery inventory|assessment|compare|export run
            # Invoke-AbsItem on that item; playbooks test calls Invoke-AbsPlaybookTest, the playbook-test item's handler).
            if w[0] == "discovery" and len(w) > 1 and w[1] in ("inventory", "assessment", "compare", "export"):
                ids.add(f"item:{w[1]}")
            # discovery deploy is Invoke-AbsDiscoveryDeploy, which is Invoke-AbsItem discovery-azure install
            # (src/76-discovery-azure.ps1).
            if w[:2] == ["discovery", "deploy"]:
                ids.add("item:discovery-azure")
            if w[:2] == ["playbooks", "test"]:
                ids.add("item:playbook-test")
            if w[0] == "browse" and len(w) > 1:
                ids.add(f"browse:{w[1]}")
            for j, t in enumerate(w):
                if t.startswith("--"):
                    if t.split("=")[0] in LEGACY_ONLY and "--action" not in w:
                        continue
                    ids.add(f"flag:{t.split('=')[0]}")
                    if t == "--items" and j + 1 < len(w):
                        ids.update(f"item:{x}" for x in w[j + 1].split(","))
                        ids.update(f"group:{x}" for x in w[j + 1].split(","))
                    if t == "--choice" and j + 1 < len(w):
                        ids.add(f"choice:{w[j + 1]}")
                    if t == "--asim" and j + 1 < len(w):
                        vals = [x for x in w[j + 1].split(",") if x]
                        ids.update(o for o in opts if o.startswith("asim:")) if vals == ["all"] else ids.update(f"asim:{x}" for x in vals)
                    if t == "--lake-categories" and j + 1 < len(w):
                        ids.update(f"lake:{x}" for x in w[j + 1].split(","))
            if harness:
                ids.update(f"flag:{x}" for x in HARNESS_FLAGS)
                ids.add("mode:non-interactive")   # as() passes --non-interactive to every command
                eng = re.search(r"^# abstract-sentinel round 6, engine (\w+)", "\n".join(lines[:3]), re.M)
                if eng:
                    ids.add(f"engine:{eng.group(1)}")
            if "--input-file" in w:
                ids.add("mode:input-file")
            for o in ids:
                if o in opts:
                    hits.setdefault(o, []).append((eid, rc, cmd[:160]))
    return hits


def derive(opts):
    hits = exercised(opts)
    ov_path = HERE / "option-overrides.json"
    overrides = json.loads(ov_path.read_text()) if ov_path.exists() else {}
    res = {}
    for o in opts:
        h = hits.get(o, [])
        ok = [x for x in h if x[1] == 0]
        if ok:
            res[o] = {"status": "PASS", "how": ok[0][2], "evidence": ",".join(sorted({x[0] for x in ok}))}
        elif h:
            res[o] = {"status": "FAIL", "how": f"exit {h[-1][1]}: {h[-1][2]}", "evidence": ",".join(sorted({x[0] for x in h}))}
    for o, r in overrides.items():
        assert o in opts, f"override for an option the code does not have: {o}"
        st = r["status"]
        if st == "PASS":
            for eid in str(r["evidence"]).split(","):
                f = next(EVIDENCE.glob(f"{eid.strip()}-*.txt"), None)
                assert f and r["needle"] in f.read_text(errors="replace"), f"{o}: needle not found in evidence {eid}"
        else:
            assert st in ("NOT RUN", "PENDING DECISION", "FAIL") and r.get("how"), f"{o}: an override is NOT RUN, PENDING DECISION or FAIL with its reason"
            if res.get(o, {}).get("status") == "PASS" and st != "FAIL":
                continue   # evidence beats a stale NOT RUN
        res[o] = {k: v for k, v in r.items() if k != "needle"}
    (HERE / "option-results.json").write_text(json.dumps(dict(sorted(res.items())), indent=1) + "\n")
    print(f"derived {sum(1 for o in res if o not in overrides)} rows from evidence, {len(overrides)} overrides")


def main():
    opts = discover()
    if "--list" in sys.argv:
        print("\n".join(opts))
        return 0
    if "--derive" in sys.argv:
        derive(opts)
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
