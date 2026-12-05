#!/usr/bin/env python3
"""Assessment and comparison output for one Sentinel workspace: JSON for the installer, and an HTML page to show.

    python3 compare.py --workspace-resource <workspace resource id> [--days 7] [--out-dir DIR]
                       [--price-per-gb 4.3] [--reduction-pct 30] [--keep-pct 20]

It runs the entries of assessment-catalog.json (the same queries the four workbooks show), then reads the analytics rules,
hunting queries and automation rules from Azure Resource Manager to count what depends on Microsoft-only features and which
rules read each source family. Every number in the output carries a label: Measured (read from the tenant) or Modelled
(a list price or a rate you set, with its source). The Microsoft facts it quotes come from
tools/sentinel-solution/content/workbooks/facts/assessment-facts.json, each with its source line; it lists no Abstract claims.

Needs `az login` with Microsoft Sentinel Reader, Log Analytics Reader and Reader on the subscription. Reads only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
WB = REPO / "tools" / "sentinel-solution" / "content" / "workbooks"
sys.path.insert(0, str(WB))
import suite_gate as gate  # noqa: E402  (the same query runners the workbook gate uses)

CATALOG = json.loads((HERE / "assessment-catalog.json").read_text())
FACTS = json.loads((WB / "facts" / "assessment-facts.json").read_text())
BRAND = json.loads((REPO / "tools" / "sentinel-solution" / "brand" / "brand.json").read_text())
sys.path.insert(0, str(REPO))
from tools.templates import homes  # noqa: E402  the solution's public home (tools/templates/homes.json)
LOGO = homes.raw_file("templates/azure/azure-destination-sentinel-solution/" + BRAND["hosting"]["formLogoFile"])
ASSETS = REPO / "tools" / "sentinel-solution" / "brand" / "assets"


def logo_svgs() -> str:
    """The official lockups, unchanged, inline at the run report's 40 px: black on a light page, white on a dark one."""
    out = ""
    for name, cls in (("abstract-logo-black.svg", "logo logo-light"), ("abstract-logo-white.svg", "logo logo-dark")):
        svg = (ASSETS / name).read_text().strip()
        out += svg.replace("<svg ", f'<svg class="{cls}" role="img" aria-label="Abstract Security" ', 1)
    return out


FAMILY_OF = [  # the same families as the workbooks (suite.FAMILY_CASE), for rule-to-table attribution
    ("Windows and endpoint", lambda t: t in ("SecurityEvent", "WindowsEvent", "Event", "WindowsFirewall", "SysmonEvent") or t.startswith(("ASimProcess", "ASimRegistry", "ASimFile"))),
    ("Defender and Microsoft 365", lambda t: t.startswith(("Device", "Email", "Identity")) or t in ("CloudAppEvents", "AlertInfo", "AlertEvidence", "UrlClickEvents", "OfficeActivity")),
    ("Azure and Entra ID", lambda t: t in ("AzureActivity", "AzureDiagnostics", "SigninLogs", "AADNonInteractiveUserSignInLogs", "AuditLogs", "AADServicePrincipalSignInLogs", "AADManagedIdentitySignInLogs", "MicrosoftGraphActivityLogs") or t.startswith(("AZ", "Storage", "AKS"))),
    ("Network, CEF and Syslog", lambda t: t in ("CommonSecurityLog", "Syslog") or t.startswith(("ASimNetwork", "ASimDns", "ASimWeb", "AWSVPC"))),
    ("Custom and SaaS (_CL)", lambda t: t.endswith("_CL")),
    ("Sentinel and workspace", lambda t: t in ("SecurityAlert", "SecurityIncident", "SentinelHealth", "SentinelAudit", "Usage", "Operation", "Heartbeat")),
    ("Normalized (ASIM)", lambda t: t.startswith("ASim")),
]
MICROSOFT_ONLY_KINDS = {"Fusion", "MLBehaviorAnalytics", "MicrosoftSecurityIncidentCreation", "ThreatIntelligence"}


def family(table):
    return next((f for f, test in FAMILY_OF if test(table)), "Other")


def arm_list(rid, path, api):
    r = subprocess.run(["az", "rest", "--method", "get", "--url", f"https://management.azure.com{rid}{path}?api-version={api}", "-o", "json"],
                       capture_output=True, text=True)
    return (json.loads(r.stdout).get("value", []), None) if r.returncode == 0 else ([], r.stderr.strip()[-300:])


def run_catalog(ws_id, rid, days, overrides):
    sub = rid.split("/")[2]
    CATALOG["defaults"].update(overrides)
    out = {}
    for e in CATALOG["entries"]:
        if e["engine"] == "la":
            rows, err, _ = gate.la(ws_id, gate.fill(e["query"], days, rid, sub), days)
        elif e["engine"] == "arg":
            rows, err = gate.arg(sub, gate.fill(e["query"], days, rid, sub))
        elif e["engine"] == "arm":
            rows, err = gate.arm(rid, json.loads(gate.fill(json.dumps(e["query"]), days, rid, sub)))
        else:
            continue
        out[e["id"]] = {"rows": rows or [], "error": err, "title": e["title"], "next_step": e["next_step"]}
    return out


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def assess(rid, days, overrides):
    ws = subprocess.run(["az", "monitor", "log-analytics", "workspace", "show", "--ids", rid, "--query", "customerId", "-o", "tsv"],
                        capture_output=True, text=True).stdout.strip()
    res = run_catalog(ws, rid, days, overrides)
    rules, rules_err = arm_list(rid, "/providers/Microsoft.SecurityInsights/alertRules", "2024-03-01")
    searches, s_err = arm_list(rid, "/savedSearches", "2020-08-01")
    autos, a_err = arm_list(rid, "/providers/Microsoft.SecurityInsights/automationRules", "2024-03-01")
    tables_with_data = {r["Table"] for r in res.get("o-tables", {}).get("rows", [])} | {r["Table"] for r in res.get("c-vol-tables", {}).get("rows", [])}
    usage = {r["Table"]: num(r.get("Billable GB a day")) or 0.0 for r in res.get("c-vol-tables", {}).get("rows", [])}

    # Rules: kinds, MITRE, ASIM use, the tables each reads.
    rule_rows = []
    for r in rules:
        p = r.get("properties", {})
        q = p.get("query") or ""
        reads = sorted({t for t in re.findall(r"\b([A-Za-z][A-Za-z0-9_]+)\b", q) if t in tables_with_data})
        rule_rows.append({"name": p.get("displayName"), "kind": r.get("kind"), "enabled": p.get("enabled"),
                          "tactics": p.get("tactics") or [], "asim": bool(re.search(r"\b(_Im_|_ASim_|im[A-Z]\w+\(|ASim\w+Logs)", q)),
                          "reads": reads, "families": sorted({family(t) for t in reads})})
    enabled = [r for r in rule_rows if r["enabled"]]
    custom = [r for r in rule_rows if r["kind"] in ("Scheduled", "NRT")]
    hunting = [s for s in searches if (s.get("properties", {}).get("category") or "").lower().startswith("hunting")]
    functions = [s for s in searches if s.get("properties", {}).get("functionAlias")]
    port = {
        "custom_rules": {"value": len(custom), "label": "Measured", "what": "Scheduled and NRT rules: KQL over Microsoft tables, rewrite before their tables move"},
        "microsoft_only_rules": {"value": sum(1 for r in rule_rows if r["kind"] in MICROSOFT_ONLY_KINDS), "label": "Measured",
                                 "what": "Fusion, ML, Microsoft security incident creation and threat intelligence rules: run only in Sentinel"},
        "rules_on_asim": {"value": sum(1 for r in rule_rows if r["asim"]), "label": "Measured", "what": "Rules that call ASIM parsers or read ASim tables"},
        "hunting_queries": {"value": len(hunting), "label": "Measured", "what": "Hunting queries: KQL over Microsoft tables"},
        "workspace_functions": {"value": len(functions), "label": "Measured", "what": "Saved functions, ASIM and other parsers among them"},
        "automation_rules": {"value": len(autos), "label": "Measured", "what": "Automation rules: Sentinel incident automation"},
        "playbooks": {"value": sum(1 for r in res.get("o-logic-apps", {}).get("rows", []) if str(r.get("Sentinel trigger")).lower() == "true"),
                      "label": "Measured", "what": "Logic Apps started by Sentinel"},
    }
    for r in res.get("a-port-data", {}).get("rows", []):
        port[re.sub(r"\W+", "_", r["Item"].lower()).strip("_")] = {"value": num(r.get("Count")), "gb_a_day": num(r.get("GB a day")),
                                                                     "label": "Measured", "what": r.get("Why")}

    routing = []
    for r in res.get("c-routing", {}).get("rows", []):
        fam = r["Family"]
        fam_rules = [x for x in enabled if fam in x["families"]]
        routing.append({"family": fam, "gb_a_day": {"value": num(r["GB a day"]), "label": "Measured"},
                        "usd_a_month": {k: {"value": num(r.get(k)), "label": "Modelled"} for k in
                                        ("Vendor or ASIM table, Analytics", "Abstract custom table, Analytics", "Basic plan", "Auxiliary plan", "Data lake tier only")},
                        "enabled_rules_reading_it": {"value": len(fam_rules), "label": "Measured", "examples": [x["name"] for x in fam_rules[:5]]},
                        "gives_up": r.get("Gives up when moved off Analytics")})

    scen = [{"scenario": r["Scenario"], "gb_a_day_analytics": {"value": num(r["GB a day into Analytics"]), "label": "Modelled from measured volume"},
             "gb_a_day_auxiliary": {"value": num(r["GB a day into Auxiliary"]), "label": "Modelled"},
             "usd_a_month": {"value": num(r["USD a month (Modelled)"]), "label": "Modelled"},
             "change_vs_today": {"value": num(r["Change vs today"]), "label": "Modelled"}, "changes": r["Changes"]}
            for r in res.get("c-scenarios", {}).get("rows", [])]
    # Scenario 4 (phased), with the measured volume and the rules each step touches.
    big = sorted(routing, key=lambda x: -(x["gb_a_day"]["value"] or 0))
    phased = [
        {"step": 1, "do": "Reduce and shape before ingest (scenario 1)", "affects_gb_a_day": {"value": round(sum(usage.values()), 3), "label": "Measured"},
         "move_first": "Nothing: every table and rule stays where it is."},
        {"step": 2, "do": "Move detections for the largest families, then send findings and only the raw data rules still need (scenario 2)",
         "affects_gb_a_day": {"value": round(sum((x["gb_a_day"]["value"] or 0) for x in big if x["family"] not in ("Defender and Microsoft 365", "Sentinel and workspace")), 3), "label": "Measured"},
         "move_first": {"custom_rules": port["custom_rules"]["value"], "hunting_queries": port["hunting_queries"]["value"],
                        "automation_rules": port["automation_rules"]["value"], "label": "Measured"}},
        {"step": 3, "do": "Optionally retire Sentinel ingestion for the moved families; keep Defender and free tables in Sentinel",
         "affects_gb_a_day": {"value": round(sum(v for t, v in usage.items() if family(t) not in ("Defender and Microsoft 365", "Sentinel and workspace")), 3), "label": "Measured"},
         "move_first": {"playbooks": port["playbooks"]["value"], "microsoft_only_rules_that_stay": port["microsoft_only_rules"]["value"], "label": "Measured"}},
    ]
    score = [{"check": r["Check"], "value": num(r["Value"]), "unit": r["Unit"], "score": r["Score"], "next_step": r["Next step"], "label": "Measured"}
             for r in res.get("a-score", {}).get("rows", [])]
    no_tactic = sum(1 for r in enabled if not r["tactics"] and r["kind"] in ("Scheduled", "NRT"))
    score.append({"check": "Enabled custom rules with a MITRE tactic", "value": len([r for r in enabled if r["tactics"]]), "unit": f"of {len(enabled)} enabled",
                  "score": "Pass" if no_tactic == 0 else "Watch", "next_step": "Keep" if no_tactic == 0 else f"Add tactics to {no_tactic} rules",
                  "label": "Measured"})
    roles = [{"role": r["Role"], "measure": r["Measure"], "value": num(r["Value"]), "label": r["Label"]} for r in res.get("c-compare", {}).get("rows", [])]
    dup = {"exact_copies": [r for r in res.get("c-dup-within", {}).get("rows", []) if (num(r.get("Extra copies")) or 0) > 0],
           "pairs": res.get("c-dup-pairs", {}).get("rows", []), "alerts": res.get("c-dup-alerts", {}).get("rows", []),
           "portal": res.get("c-dup-portal", {}).get("rows", []), "label": "Measured"}
    return {
        "workspace": rid, "days": days, "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "parameters": {k: {"value": v, "label": "Modelled", "source": src} for (k, v), src in zip(CATALOG["defaults"].items(),
                       ["Azure Retail Prices API, eastus (tools/sentinel_playbook/prices.json)", "entered by you", "entered by you", "time range"])},
        "comparison": roles, "scenarios": scen, "phased": phased, "routing": routing, "portability": port, "scorecard": score,
        "duplication": dup,
        "microsoft_facts": FACTS["microsoft_facts"],
        "errors": {k: v["error"] for k, v in res.items() if v["error"]} | ({"alertRules": rules_err} if rules_err else {})
                  | ({"savedSearches": s_err} if s_err else {}) | ({"automationRules": a_err} if a_err else {}),
    }


def page(a):
    e = html.escape

    def v(x):
        if isinstance(x, dict):
            val, lab = x.get("value"), x.get("label", "")
            val = "no data" if val is None else (f"{val:,.2f}".rstrip("0").rstrip(".") if isinstance(val, float) else e(str(val)))
            return f"{val} <span class='lab {e(lab.split()[0].lower()) if lab else ''}'>{e(lab)}</span>"
        return e(str(x))

    def table(head, rows):
        return ("<table><tr>" + "".join(f"<th>{e(h)}</th>" for h in head) + "</tr>" +
                "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</table>")

    parts = [
        f"<header>{logo_svgs()}<div class='titles'><h1>Sentinel assessment</h1>"
        f"<p>{e(a['workspace'].split('/')[-1])} · last {a['days']} days · {e(a['generated_utc'])}</p></div></header>",
        "<h2>The workspace in four roles</h2>",
        table(["Role", "Measured or modelled"],
              [[e(role), "<br>".join(f"{e(r['measure'])}: {v(r)}" for r in a["comparison"] if r["role"] == role)]
               for role in ("Data pipeline", "Detections", "SIEM storage", "SOC automation")]),
        "<h2>Scenarios</h2>", table(["Scenario", "GB a day, Analytics", "GB a day, Auxiliary", "USD a month", "Change", "What changes"],
                                    [[e(s["scenario"]), v(s["gb_a_day_analytics"]), v(s["gb_a_day_auxiliary"]), v(s["usd_a_month"]), v(s["change_vs_today"]), e(s["changes"])] for s in a["scenarios"]]),
        "<h3>Phased plan</h3>", table(["Step", "Do", "Volume it affects (GB a day)", "Move first"],
                                      [[str(p["step"]), e(p["do"]), v(p["affects_gb_a_day"]), e(json.dumps(p["move_first"]) if isinstance(p["move_first"], dict) else p["move_first"])] for p in a["phased"]]),
        "<h2>Routing options per source family</h2>", table(["Family", "GB a day", "Analytics", "Basic", "Auxiliary", "Data lake", "Enabled rules reading it", "Gives up"],
            [[e(r["family"]), v(r["gb_a_day"]), v(r["usd_a_month"]["Vendor or ASIM table, Analytics"]), v(r["usd_a_month"]["Basic plan"]),
              v(r["usd_a_month"]["Auxiliary plan"]), v(r["usd_a_month"]["Data lake tier only"]), v(r["enabled_rules_reading_it"]), e(r["gives_up"] or "")] for r in a["routing"]]),
        "<h2>Portability</h2>", table(["Item", "Count", "Why it matters"], [[e(k.replace('_', ' ')), v(x), e(x.get("what") or "")] for k, x in a["portability"].items()]),
        "<h2>SOC scorecard</h2>", table(["Check", "Value", "Score", "Next step"], [[e(s["check"]), v(s) + " " + e(s["unit"]), e(s["score"]), e(s["next_step"])] for s in a["scorecard"]]),
        "<h2>Duplicate data</h2>", table(["Pair", "Matched", "Tables present", "Next step"],
            [[e(p.get("Pair", "")), e(str(p.get("Matched", ""))), e(p.get("Tables present", "")), e(p.get("Next step", ""))] for p in a["duplication"]["pairs"]]),
        "<p>Exact copies inside one table: " + (", ".join(f"{e(r['Table'])} {e(str(r['Extra copies']))}" for r in a["duplication"]["exact_copies"]) or "none found") + " <span class='lab measured'>Measured</span></p>",
        "<h2>Microsoft billing facts used</h2><ul>" + "".join(f"<li>{e(f['fact'])} <a href='{e(f['url'])}'>source</a> ({e(f['page_date'])}, retrieved {e(f['retrieved'])})</li>" for f in a["microsoft_facts"]) + "</ul>",
        "<p class='small'>Measured: read from this workspace or from the Abstract API. Modelled: list prices (Azure Retail Prices API) or a rate you set.</p>",
    ]
    css = """:root{--bg:#ffffff;--fg:#060608;--pink:#FF216B;--mid:#E8005D;--deep:#C2004C;--teal:#01e69d;--amber:#f5c61e;--blue:#2e9bf0;--line:#e4e4ea}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#060608;--fg:#ffffff;--line:#2a2a33}}
:root[data-theme="dark"]{--bg:#060608;--fg:#ffffff;--line:#2a2a33}
body{background:var(--bg);color:var(--fg);font-family:Barlow,system-ui,sans-serif;margin:0 auto;max-width:1100px;padding:24px 16px}
h1,h2,h3{font-family:'Barlow Semi Condensed',Barlow,sans-serif}h2{border-bottom:2px solid var(--pink);padding-bottom:4px;margin-top:32px}
header{display:flex;gap:14px 28px;align-items:center;flex-wrap:wrap;border-bottom:4px solid #FF216B;padding-bottom:14px}
header .logo{height:40px;width:auto;max-width:100%;flex:0 0 auto;display:block}header .logo-dark{display:none}
header .titles{flex:1 1 320px;min-width:0}header h1{margin:0;overflow-wrap:anywhere}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]) header .logo-light{display:none}:root:not([data-theme="light"]) header .logo-dark{display:block}}header p{margin:0;opacity:.7}
table{border-collapse:collapse;width:100%;font-size:14px;display:block;overflow-x:auto}th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{color:var(--deep)}.lab{font-family:'JetBrains Mono',monospace;font-size:11px;padding:1px 5px;border-radius:4px;border:1px solid var(--line)}
.lab.measured{color:var(--teal);border-color:var(--teal)}.lab.modelled{color:var(--amber);border-color:var(--amber)}.small{font-size:12px;opacity:.7}a{color:var(--blue)}"""
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>Sentinel assessment</title><link rel='preconnect' href='https://fonts.googleapis.com'>"
            "<link href='https://fonts.googleapis.com/css2?family=Barlow:wght@400;600&family=Barlow+Semi+Condensed:wght@600&family=JetBrains+Mono&display=swap' rel='stylesheet'>"
            f"<style>{css}</style></head><body>" + "\n".join(parts) + "</body></html>\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace-resource", required=True)
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--out-dir", type=Path, default=Path("."))
    ap.add_argument("--price-per-gb")
    ap.add_argument("--reduction-pct")
    ap.add_argument("--keep-pct")
    a = ap.parse_args()
    over = {k: v for k, v in {"PricePerGB": a.price_per_gb, "ReductionPct": a.reduction_pct, "KeepPct": a.keep_pct}.items() if v}
    result = assess(a.workspace_resource, a.days, over)
    a.out_dir.mkdir(parents=True, exist_ok=True)
    (a.out_dir / "assessment.json").write_text(json.dumps(result, indent=1, default=str) + "\n")
    (a.out_dir / "assessment.html").write_text(page(result))
    print(json.dumps({"out": str(a.out_dir), "errors": result["errors"], "scorecard": len(result["scorecard"]),
                      "routing": len(result["routing"]), "portability": len(result["portability"])}))


if __name__ == "__main__":
    main()
