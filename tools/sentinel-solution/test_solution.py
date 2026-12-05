#!/usr/bin/env python3
"""Static checks for the Abstract Security for Microsoft Sentinel solution. Standard library only.

Run from anywhere: python3 tools/sentinel-solution/test_solution.py   (exit 1 on any failure). The repo pytest runs it
too, through tools/templates/tests/test_sentinel_solution.py.

Checks:
  1. No GitHub or IamABS3C reference in azuredeploy.json or createUiDefinition.json, except the hosted official mark.
  2. Dataflows: the worst case (catch-all + every ASIM route + lake + every vendor lane) is at most 20, every
     transformation is at most 15,360 characters, and main.bicep carries the deploy-time fail() guard.
  3. Every contentTemplate contentId is unique, and every one is listed in the package's dependencies.
  4. No analytics-rule query (live rule or rule template) calls a workspace function: ASim_AbstractEvent, _Im_*,
     _ASim_*, im<Schema>( or ASim<Schema>( ; Defender custom detections cannot call them.
  5. createUiDefinition outputs name only real template parameters, and cover every content and routing switch.
  6. The Competitive & TCO workbook is not in the package.
  7. content/content.json and azuredeploy.json are current (rebuilt from their sources).
  8. NOTICE.md carries the Microsoft source commit and the MIT licence.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HERE = REPO / "templates" / "azure" / "azure-destination-sentinel-solution"   # the template folder
MAIN = HERE / "azuredeploy.json"
UI = HERE / "createUiDefinition.json"
CONTENT = HERE / "content" / "content.json"
VENDORS = HERE / "content" / "native-vendors.json"
LANES = HERE / "content" / "native-lanes.generated.json"
ASIM = HERE.parent / "_modules" / "sentinel" / "sentinel-asim-routes.generated.json"
DCR_FLOW_LIMIT = 20
TRANSFORM_LIMIT = 15360
FUNCTION_CALL = re.compile(r"ASim_AbstractEvent|\b_Im_\w+|\b_ASim_\w+|\bim[A-Z]\w*\s*\(|\bASim[A-Z][A-Za-z]*\s*\(")

results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))


def walk(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v)


def main():
    # 1. grep acceptance
    # The one GitHub URL allowed: the official mark published in a template folder of the public mirror (brand.json
    # hosting), which workbook headers and the forms load because a data URI does not render there.
    hosted = re.compile(r"https://raw\.githubusercontent\.com/IamABS3C/abstract-cloud-templates/main/templates/azure/[a-z0-9-]+/abstract-logo-(?:white|black)\.svg")
    for f in (MAIN, UI):
        text = f.read_text(encoding="utf-8")
        rest = hosted.sub("", text)
        count = len(re.findall(r"(?i)github|IamABS3C", rest))
        check(f"no GitHub or IamABS3C reference in {f.name} except the hosted mark", count == 0,
              f"count={count}, hosted marks={len(hosted.findall(text))}")

    # 2. dataflows, per rule: the main rule and one rule per lane family (laneFamilies), each at its worst case, computed
    # exactly by lanes/scripts/dcr_model.py (checked against the compiled template by lanes/tests/test_families.py).
    sys.path.insert(0, str(Path(__file__).resolve().parent / "lanes" / "scripts"))
    import dcr_model
    asim = json.loads(ASIM.read_text())["routes"]
    vendors = json.loads(VENDORS.read_text())["vendors"] + json.loads(LANES.read_text())["lanes"]
    cat, order_, routes_, schema_ = dcr_model.load()
    for rule, (count, lengths) in dcr_model.worst_cases(cat, order_, routes_, schema_).items():
        longest = max(lengths)
        check(f"{rule} rule worst case: at most {DCR_FLOW_LIMIT} dataflows, every transformation at most {TRANSFORM_LIMIT} characters",
              count <= DCR_FLOW_LIMIT and longest[0] <= TRANSFORM_LIMIT, f"{count} dataflows, longest {longest[1]} = {longest[0]}")
    check("every catalog lane names a family the template knows", all(v.get("family") in
          ("main", "csl", "syslog", "windows", "cloud", "endpoint", "saas") for v in vendors), str({v["name"]: v.get("family") for v in vendors}))
    bicep = (HERE / "main.bicep").read_text()
    # Lane precedence: each lane takes only what no earlier enabled lane takes, so an event lands in one lane table.
    order = json.loads((HERE / "content" / "lane-precedence.json").read_text())["order"]
    check("lane-precedence.json lists every catalog lane exactly once", sorted(order) == sorted(v["name"] for v in vendors)
          and len(order) == len(set(order)), f"order={order}")
    check("main.bicep orders the lanes by lane-precedence.json and excludes earlier lanes from later ones, on every rule",
          "loadJsonContent('content/lane-precedence.json').order" in bicep and "take(mainNative, i)" in bicep and "take(plan.lanes, i)" in bicep)
    check("main.bicep gives each lane family in laneFamilies its own rule (family-dcr.bicep) and outputs it",
          "param laneFamilies array = []" in bicep and "module familyDcr 'family-dcr.bicep'" in bicep and "output laneDataCollectionRules array" in bicep
          and (HERE / "family-dcr.bicep").is_file())
    # Each lane minus the earlier lanes of its own rule: covered exactly by the per-rule worst cases above (dcr_model.py).
    # The ASIM exclusion is the lane's own selection: if they drift, events are lost or stored twice.
    for v in vendors:
        check(f"{v['name']}: selectKql is the lane's own where clause",
              bool(v.get("selectKql")) and f"| where {v['selectKql']}\n" in v["transformKql"], v.get("selectKql", ""))
    check("main.bicep passes the lane selection to the data plane, behind excludeNativeVendorsFromAsim",
          "asimExcludeKql: nativeSelection" in bicep and "param excludeNativeVendorsFromAsim bool = true" in bicep)
    okta = next(v for v in vendors if v["name"] == "okta")
    check("the okta lane carries the DomainName literal main.bicep fills from oktaDomain",
          okta["transformKql"].count('DomainName = ""') == 1 and "'DomainName = \"\"', 'DomainName = \"${oktaDomain}\"')" in bicep
          and "oktaDomainUnsafe ? fail(" in bicep)
    check("main.bicep fails the deployment above 20 dataflows",
          "dataFlowCount > 20 ? fail(" in bicep and "additionalDataFlows: checkedNativeFlows" in bicep)
    main_t = json.loads(MAIN.read_text())
    nv = main_t["parameters"]["nativeVendors"]
    desc = nv.get("metadata", {}).get("description", "")
    # No allowedValues: with an empty default the portal form marks the field required. Unknown names fail in bicep instead.
    check("nativeVendors has no allowedValues, names every catalog option, and rejects unknown names",
          "allowedValues" not in nv and all(v.get("option", v["name"]) in desc for v in vendors) and "unknownVendors" in bicep
          and "nativeVendors has unsupported values" in bicep, f"options={sorted({v.get('option', v['name']) for v in vendors})}")

    # The parser is filled in from what the deployment stored; every placeholder must be substituted.
    kql = (HERE / "content" / "parsers" / "ASim_AbstractEvent.kql").read_text()
    check("parser KQL carries both deployment placeholders", "__ABSTRACT_READ_ASIM__" in kql and "__ABSTRACT_NATIVE_VENDORS__" in kql)
    check("parser reads the Abstract table, the ASim tables and the vendor table",
          all(t in kql for t in ["AbstractEventLogs_CL", "ASimAuthenticationEventLogs", "ASimWebSessionLogs", "OktaV2_CL"]))
    # Store-once keeps the asim-* lanes' events out of AbstractEventLogs_CL with no ASIM route too, so their rows are read
    # whenever the lane is listed, not only when the ASIM routes are (readAsim).
    asim_lanes = {"asim-alert": "ASimAlertEventLogs", "asim-dhcp": "ASimDhcpEventLogs",
                  "asim-user-management": "ASimUserManagementActivityLogs"}
    check("parser reads each asim-* lane's rows whenever the lane is listed, with or without the ASIM routes",
          all(f"== '{t}' and set_has_element(nativeVendors, '{n}'))" in kql for n, t in asim_lanes.items()))
    check("main.bicep tells the parser what the routes stored",
          "parserReadsAsim: parserReadsAsim" in bicep and "parserNativeVendors: parserNativeVendors" in bicep)

    # 3. contentId uniqueness
    content = json.loads(CONTENT.read_text())
    cts = [r for r in content["resources"] if r["type"].endswith("contentTemplates")]
    ids = [r["properties"]["contentId"] for r in cts]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    check("contentTemplate contentIds unique", not dupes, f"{len(ids)} templates, duplicates={dupes}")
    pkg = next(r for r in content["resources"] if r["type"].endswith("contentPackages"))
    listed = {c["contentId"] for c in pkg["properties"]["dependencies"]["criteria"]}
    check("every contentTemplate listed in the package dependencies", set(ids) == listed,
          f"missing={sorted(set(ids) - listed)} extra={sorted(listed - set(ids))}")
    nested = [r for r in walk(main_t) if isinstance(r.get("type"), str) and r["type"].endswith("contentTemplates")]
    nested_ids = [r["properties"]["contentId"] for r in nested]
    # The Abstract API connector (round 5) is its own Content hub package, deployed by content.json as a nested template:
    # its two contentTemplates are not the solution's.
    api_pkg = json.loads((REPO / "tools" / "sentinel-ccf" / "pull" / "mainTemplate.json").read_text())
    api_ids = {r["properties"]["contentId"] for r in walk(api_pkg) if isinstance(r.get("type"), str) and r["type"].endswith("contentTemplates")}
    nested_ids = [i for i in nested_ids if i not in api_ids]
    check("compiled azuredeploy.json carries the same unique contentIds",
          sorted(nested_ids) == sorted(ids) and len(set(nested_ids)) == len(nested_ids), f"{len(nested_ids)} in azuredeploy.json")

    # 4. rule queries
    rules = [r for r in walk(main_t) if isinstance(r.get("type"), str)
             and (r["type"].endswith("/alertRules") or r["type"] == "Microsoft.SecurityInsights/AlertRuleTemplates")]
    # A rule query is an ARM expression over a content.json variable; check the KQL it resolves to.
    def rule_kql(q):
        m = re.search(r"variables\('(\w+)'\)", q)
        return content["variables"][m.group(1)] if q.startswith("[") and m else q
    bad = [(r["properties"]["displayName"], m.group(0)) for r in rules for m in [FUNCTION_CALL.search(rule_kql(r["properties"]["query"]))] if m]
    # A rule that reads a vendor table must take the deployment's vendor list (the ingestion-errors rule reads only
    # DCRLogErrors, so it has none to take).
    vendor_tables = ("OktaV2_CL", "CommonSecurityLog", "Syslog", "AWSCloudTrail", "CrowdStrikeHostsV2_CL")
    readers = [r for r in rules if any(t in rule_kql(r["properties"]["query"]) for t in vendor_tables)]
    check("every rule query that reads a vendor table carries the vendor-table placeholder",
          len(readers) >= 4 and all("__ABSTRACT_NATIVE_VENDORS__" in rule_kql(r["properties"]["query"]) for r in readers),
          f"{len(readers)} of {len(rules)} rule objects read a vendor table")
    check("no rule query calls a workspace function (ASim_AbstractEvent, _Im_*, im*/ASim* parsers)",
          bool(rules) and not bad, f"{len(rules)} rule objects checked; offenders={bad}")

    # 4b. rule state comes from the deployment, so a redeploy keeps a rule on (measured 2026-11-10: a rule enabled in the
    # portal was disabled again by the next deployment when enabled was a literal false).
    live_rules = [r for r in content["resources"] if isinstance(r.get("type"), str) and r["type"].endswith("/alertRules")]
    tmpl_rules = [r for r in walk(content) if r.get("type") == "Microsoft.SecurityInsights/AlertRuleTemplates"]
    check("every live analytics rule takes enabled from enabledAnalyticsRules",
          len(live_rules) == 6 and all(str(r["properties"]["enabled"]).startswith("[contains(parameters('enabledAnalyticsRules'), '")
                                       for r in live_rules), f"{len(live_rules)} live rules")
    check("the rule templates stay disabled", bool(tmpl_rules) and all(r["properties"]["enabled"] is False for r in tmpl_rules),
          f"{len(tmpl_rules)} templates")
    live_auto = [r for r in content["resources"] if isinstance(r.get("type"), str) and r["type"].endswith("/automationRules")]
    check("every automation rule takes isEnabled from enableAutomationRules",
          bool(live_auto) and all(r["properties"]["triggeringLogic"]["isEnabled"] == "[parameters('enableAutomationRules')]" for r in live_auto),
          f"{len(live_auto)} automation rules")

    # 5. createUiDefinition outputs
    ui = json.loads(UI.read_text())
    outputs = set(ui["parameters"]["outputs"])
    params = set(main_t["parameters"])
    must = {"createWorkspace", "workspaceName", "principalId", "enableAsim", "asimSchemas",
            "excludeAsimFromAbstractTable", "lakeTableName", "lakeCategories", "nativeVendors", "deployPlaybooks",
            "deployDataConnectors", "deployParsers", "deployAnalyticsRules", "deployHuntingQueries", "deployWorkbooks",
            "deployAutomationRules", "deployPlaybookAutomationRules",
            "enabledAnalyticsRules", "enableAutomationRules"}
    check("createUiDefinition outputs are all template parameters", outputs <= params, f"unknown={sorted(outputs - params)}")
    check("createUiDefinition covers routing, vendor and content switches", must <= outputs, f"missing={sorted(must - outputs)}")
    steps = [s["label"] for s in ui["parameters"]["steps"]]
    check("createUiDefinition step order", steps == ["Abstract app", "Data collection", "ASIM", "Data lake", "Vendor tables", "Content", "Playbooks", "What gets installed"],
          f"steps={steps}")

    # 6. TCO excluded
    text = MAIN.read_text()
    check("Competitive & TCO workbook excluded", "f2a3b4c5-6d7e-5f8a-9b0c-1d2e3f4a5b6c" not in text
          and "TCO Command Center" not in text)

    # 6b. The tabbed workbook (replaced Pipeline Overview, Value & ROI, Data Health and Cost by Table), and the Terraform wrapper.
    prices = json.loads((REPO / "tools" / "sentinel_playbook" / "prices.json").read_text())["tiers"]
    wbs = {r["properties"]["displayName"]: r for r in content["resources"] if r["type"] == "Microsoft.Insights/workbooks"}
    names = ["Abstract Security for Microsoft Sentinel: " + n for n in ("Operations", "Detection & Response", "Cost & Value", "Discovery & Assessment")]
    retired = ["Abstract Security - Pipeline Overview", "Abstract Security - Value & ROI", "Abstract Security - Data Health",
               "Abstract Security - Cost by Table", "Abstract Security for Microsoft Sentinel"]
    check("four linked workbooks installed behind deployWorkbooks, one Content hub template each; the old ones gone",
          all(n in wbs and wbs[n].get("condition") == "[parameters('deployWorkbooks')]" for n in names)
          and all(sum(1 for r in content["resources"] if r["type"].endswith("contentTemplates") and r["properties"]["displayName"] == n) == 1 for n in names)
          and not any(n in wbs for n in retired), str(sorted(wbs)))
    wbtext = "".join(v for k, v in sorted(content.get("variables", {}).items()) if k.startswith("wb"))
    check("the workbooks read ASim_AbstractEvent, DCRLogErrors and Usage, price from prices.json and label Modelled figures",
          all(s in wbtext for s in ["ASim_AbstractEvent", "DCRLogErrors", "Usage", "IsBillable", "SecurityIncident", "__WORKSPACE_ID__"])
          and all(str(v["ingest_per_gb"]) in wbtext for v in prices.values()) and wbtext.count("Modelled") >= 3)
    tfd = HERE / "terraform"
    tf_ok = all((tfd / f).is_file() for f in ["main.tf", "variables.tf", "outputs.tf", "tests/plan.tftest.hcl"])
    tf_text = "".join((tfd / f).read_text() for f in ["main.tf", "variables.tf", "outputs.tf"]) if tf_ok else ""
    check("terraform wrapper deploys azuredeploy.json and passes the outputs through",
          tf_ok and "azurerm_resource_group_template_deployment" in tf_text and "azuredeploy.json" in tf_text
          and all(v in tf_text for v in ["nativeVendors", "enabledAnalyticsRules", "enableAutomationRules", "extra_parameters", "abstractDestination"]))

    # 7. generated files current
    rc = subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "build_content.py"), "--check"], capture_output=True, text=True)
    check("content.json current (build_content.py --check)", rc.returncode == 0, (rc.stdout + rc.stderr).strip())
    az = shutil.which("az")
    if az:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "main.json"
            b = subprocess.run([az, "bicep", "build", "--file", str(HERE / "main.bicep"), "--outfile", str(out)],
                               capture_output=True, text=True)
            same = b.returncode == 0 and json.loads(out.read_text()).get("resources") == main_t.get("resources") \
                and json.loads(out.read_text()).get("parameters") == main_t.get("parameters")
            check("azuredeploy.json current (az bicep build)", same, "" if b.returncode == 0 else b.stderr.strip()[:200])
    else:
        print("SKIP  azuredeploy.json current (az not installed)")

    # 8. NOTICE
    notice = (HERE / "NOTICE.md").read_text()
    ref = json.loads(VENDORS.read_text())["ref"]
    check("NOTICE.md names the Microsoft source commit and the MIT licence", ref in notice and "MIT License" in notice
          and "Copyright (c) Microsoft Corporation" in notice, ref)

    print(f"\n{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
