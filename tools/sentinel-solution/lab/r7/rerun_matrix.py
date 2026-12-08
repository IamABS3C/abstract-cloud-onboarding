#!/usr/bin/env python3
"""Re-run matrix for Abstract Security for Microsoft Sentinel: deploy, deploy again, change, and read back what is left.

    python tools/sentinel-solution/lab/r7/rerun_matrix.py --matrix tools/sentinel-solution/lab/r7/matrix-universal.json \
        --rg <scratch group> --evidence 550 [--from-step N] [--new-rg]

A matrix file is a list of steps run in order in one scratch resource group. Each step is one of:

  {"do": "deploy",   "id": "...", "template": "<repo path>" | "git:<ref>:<repo path>", "params": "<file>",
                     "set": {k: v}, "unset": [k], "secrets": {"param": "@dummy"}, "expect": "Succeeded"|"Failed"}
  {"do": "customise", "id": "...", "rule": "<display name>", "enable": true, "severity": "Low"}   # what an admin does by hand
  {"do": "delete-key-vault", "id": "..."}                                                      # soft-delete every vault in the group
  {"do": "manual-grant", "id": "...", "rule": "abstract-dcr"}                                  # a hand-made role assignment
  {"do": "identity",  "id": "...", "name": "<uami name>"}                                      # a user-assigned identity to stand in for the Abstract app

After every step the script reads the group back (inventory()) and writes one evidence file:
<evidence>-<step id>.json, with the deployment record, the inventory, and the problems found against the previous
inventory: duplicates by display name, items still present after their switch was turned off, settings that changed
without being asked for (rule enabled state and severity, retention, plans), API connections not Connected, role
assignments that differ only by name (a duplicate grant), deleted Key Vaults holding a name the template wants, and
deployment scripts that ran again.

Secure parameters: '@dummy' sends a fixed placeholder; '@keychain:<account>' reads a real key from the macOS keychain
inside this process and sends it in the request body only (never a file, a command line or the evidence). Scratch resource groups
only; the lab's read-only group is refused. Standard library and the az CLI (for a token) only.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
EVIDENCE = HERE.parent / "evidence"
SUB = "507fb9e4-adf6-4813-aee4-793198e23390"
READ_ONLY = {"abstract-sentinel-solution-lab"}
ARM = "https://management.azure.com"
DUMMY = "lab-placeholder-not-a-real-key-r7"
SI = "providers/Microsoft.SecurityInsights"
_TOKEN = {"v": None, "at": 0.0}


def token():
    if not _TOKEN["v"] or time.time() - _TOKEN["at"] > 600:
        _TOKEN["v"] = subprocess.run(["az", "account", "get-access-token", "--subscription", SUB, "--query", "accessToken",
                                      "-o", "tsv"], capture_output=True, text=True, check=True).stdout.strip()
        _TOKEN["at"] = time.time()
    return _TOKEN["v"]


def arm(method, path, body=None, tries=6):
    url = path if path.startswith("http") else ARM + path
    data = json.dumps(body).encode() if body is not None else None
    delay = 5
    for attempt in range(1, tries + 1):
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Authorization": "Bearer " + token(), "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                raw = r.read().decode()
                return r.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            raw = e.read().decode(errors="replace")
            if e.code in (429, 500, 502, 503, 504) and attempt < tries:
                time.sleep(delay); delay *= 2; continue
            try:
                return e.code, json.loads(raw)
            except ValueError:
                return e.code, {"_text": raw[:2000]}
        except (urllib.error.URLError, TimeoutError):
            if attempt < tries:
                time.sleep(delay); delay *= 2; continue
            raise


def list_all(path):
    out, url = [], path
    while url:
        st, d = arm("GET", url)
        if st != 200:
            return {"_status": st, "_error": d}
        out += d.get("value", [])
        url = d.get("nextLink")
    return out


def rg_path(rg):
    return f"/subscriptions/{SUB}/resourceGroups/{rg}"


# --------------------------------------------------------------------------------------------------------- templates
def load_template(spec):
    if spec.startswith("git:"):
        _, ref, path = spec.split(":", 2)
        raw = subprocess.run(["git", "-C", str(REPO), "show", f"{ref}:{path}"], capture_output=True, check=True).stdout
        commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", ref], capture_output=True, text=True).stdout.strip()
    else:
        raw = (REPO / spec).read_bytes()
        commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(REPO), "status", "--porcelain", "--", spec], capture_output=True, text=True).stdout.strip()
        commit += "+dirty" if dirty else ""
    return json.loads(raw), hashlib.sha256(raw).hexdigest(), commit


def load_params(step, ctx):
    params = {}
    if step.get("params"):
        raw = json.loads((REPO / step["params"]).read_text())
        raw = raw.get("parameters", raw)
        params = {k: (v["value"] if isinstance(v, dict) and set(v) == {"value"} else v) for k, v in raw.items()}
    params.update(step.get("set", {}))
    for k in step.get("unset", []):
        params.pop(k, None)
    for k, v in list(params.items()):                      # @principal: the stand-in identity's object id
        if v == "@principal":
            params[k] = ctx.get("principal", "")
        if v == "@pbsecret":                                 # what the piece form sends: the installed playbook's value
            st, wf = arm("GET", f"{rg_path(ctx['rg'])}/providers/Microsoft.Logic/workflows/Abstract-Verdict?api-version=2019-05-01")
            params[k] = (((wf.get("properties") or {}).get("parameters") or {}).get("keyVaultSecretUri") or {}).get("value", "")
        if v == "@workspace":
            wss = list_all(f"{rg_path(ctx['rg'])}/providers/Microsoft.OperationalInsights/workspaces?api-version=2022-10-01")
            params[k] = wss[0]["name"] if isinstance(wss, list) and wss else ""
    return params


def deploy(rg, name, template, params, secrets):
    body_params = {k: {"value": v} for k, v in params.items()}
    for k, v in secrets.items():
        if v.startswith("@env:"):                  # a secret this process's parent put in the environment, never on disk
            body_params[k] = {"value": __import__("os").environ[v.split(":", 1)[1]]}
            continue
        if v.startswith("@keychain:"):           # a real key, read here and sent in the request body only
            kc = subprocess.run(["security", "find-generic-password", "-a", v.split(":", 1)[1], "-w"], capture_output=True, text=True)
            if kc.returncode != 0 or not kc.stdout.strip():
                sys.exit(f"keychain account {v.split(':', 1)[1]} not readable")
            body_params[k] = {"value": kc.stdout.strip()}
        else:
            body_params[k] = {"value": DUMMY if v == "@dummy" else v}
    tparams = template.get("parameters", {})
    body_params = {k: v for k, v in body_params.items() if k in tparams}   # pieces take fewer parameters
    dep = f"{rg_path(rg)}/providers/Microsoft.Resources/deployments/{name}?api-version=2021-04-01"
    start = dt.datetime.now(dt.timezone.utc)
    st0, cur0 = arm("GET", dep)
    if st0 == 200 and (cur0.get("properties") or {}).get("provisioningState") in ("Running", "Accepted"):
        st, body = 201, {}                                   # attach: a runner restarted while this deployment was in flight
        print(f"  attached to running deployment {name}", flush=True)
    else:
        st, body = arm("PUT", dep, {"properties": {"mode": "Incremental", "template": template, "parameters": body_params}})
    if st not in (200, 201):
        return {"state": "RejectedAtValidation", "error": body.get("error", body), "window": [start.isoformat(timespec="seconds")] * 2,
                "parameters_sent": sorted(body_params), "operations": []}
    while True:
        time.sleep(20)
        st, d = arm("GET", dep)
        props = d.get("properties", {})
        state = props.get("provisioningState")
        print(f"  {dt.datetime.now(dt.timezone.utc):%H:%M:%S} {name}: {state}", flush=True)
        if state in ("Succeeded", "Failed", "Canceled"):
            break
    end = dt.datetime.now(dt.timezone.utc)

    def ops(deployment, depth=0):
        rows = []
        for x in list_all(f"{rg_path(rg)}/providers/Microsoft.Resources/deployments/{deployment}/operations?api-version=2021-04-01") or []:
            if not isinstance(x, dict):
                continue
            p = x.get("properties", {})
            tr = p.get("targetResource") or {}
            row = {"type": tr.get("resourceType"), "name": tr.get("resourceName"), "op": p.get("provisioningOperation"),
                   "state": p.get("provisioningState"), "duration": p.get("duration")}
            if p.get("provisioningState") == "Failed":
                err = (p.get("statusMessage") or {}).get("error") or (p.get("statusMessage") or {})
                row["error"] = json.dumps(err)[:1500]
            rows.append(row)
            if tr.get("resourceType") == "Microsoft.Resources/deployments" and depth < 2 and tr.get("resourceName"):
                row["operations"] = ops(tr["resourceName"], depth + 1)
        return rows

    outputs = {k: v.get("value") for k, v in (props.get("outputs") or {}).items()}
    for k in list(outputs):
        if k.lower().endswith(("secret", "key", "apikey")):
            outputs[k] = "(withheld)"
    return {"state": state, "duration": props.get("duration"), "error": props.get("error"),
            "window": [start.isoformat(timespec="seconds"), end.isoformat(timespec="seconds")],
            "parameters_sent": sorted(body_params), "outputs": outputs, "operations": ops(name)}


# --------------------------------------------------------------------------------------------------------- inventory
def inventory(rg):
    base = rg_path(rg)
    inv = {"read_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    wss = list_all(f"{base}/providers/Microsoft.OperationalInsights/workspaces?api-version=2022-10-01")
    inv["workspaces"] = [{"name": w["name"], "retention": w["properties"].get("retentionInDays"),
                          "sku": (w["properties"].get("sku") or {}).get("name")} for w in wss] if isinstance(wss, list) else wss
    ws = {}
    for w in wss if isinstance(wss, list) else []:
        wp = f"{base}/providers/Microsoft.OperationalInsights/workspaces/{w['name']}"
        rules = list_all(f"{wp}/{SI}/alertRules?api-version=2024-09-01")
        autos = list_all(f"{wp}/{SI}/automationRules?api-version=2024-09-01")
        meta = list_all(f"{wp}/{SI}/metadata?api-version=2024-09-01")
        ctpl = list_all(f"{wp}/{SI}/contentTemplates?api-version=2024-09-01")
        cpkg = list_all(f"{wp}/{SI}/contentPackages?api-version=2024-09-01")
        dcd = list_all(f"{wp}/{SI}/dataConnectorDefinitions?api-version=2024-09-01")
        onb = list_all(f"{wp}/{SI}/onboardingStates?api-version=2024-09-01")
        ss = list_all(f"{wp}/savedSearches?api-version=2020-08-01")
        tables = list_all(f"{wp}/tables?api-version=2022-10-01")
        ws[w["name"]] = {
            "alertRules": [{"name": r["name"], "displayName": r["properties"].get("displayName"), "kind": r.get("kind"),
                            "enabled": r["properties"].get("enabled"), "severity": r["properties"].get("severity"),
                            "templateVersion": r["properties"].get("templateVersion"),
                            "alertRuleTemplateName": r["properties"].get("alertRuleTemplateName")}
                           for r in rules] if isinstance(rules, list) else rules,
            "automationRules": [{"name": r["name"], "displayName": r["properties"].get("displayName"),
                                 "enabled": (r["properties"].get("triggeringLogic") or {}).get("isEnabled"),
                                 "order": r["properties"].get("order")} for r in autos] if isinstance(autos, list) else autos,
            "metadata": sorted(m["name"] for m in meta) if isinstance(meta, list) else meta,
            "contentTemplates": [{"name": c["name"], "displayName": c["properties"].get("displayName"),
                                  "version": c["properties"].get("version"), "contentKind": c["properties"].get("contentKind"),
                                  "packageVersion": c["properties"].get("packageVersion")} for c in ctpl] if isinstance(ctpl, list) else ctpl,
            "contentPackages": [{"name": c["name"], "displayName": c["properties"].get("displayName"),
                                 "version": c["properties"].get("version")} for c in cpkg] if isinstance(cpkg, list) else cpkg,
            "dataConnectorDefinitions": [d["name"] for d in dcd] if isinstance(dcd, list) else dcd,
            "onboardingStates": [o["name"] for o in onb] if isinstance(onb, list) else onb,
            "savedSearches": [{"name": s["name"], "displayName": s["properties"].get("displayName"),
                               "category": s["properties"].get("category"), "functionAlias": s["properties"].get("functionAlias")}
                              for s in ss if isinstance(s, dict) and (
                                  "abstract" in json.dumps(s["properties"].get("category", "")).lower()
                                  or "abstract" in s["name"].lower() or "Abstract" in (s["properties"].get("displayName") or ""))]
            if isinstance(ss, list) else ss,
            "tables": [{"name": t["name"], "plan": t["properties"].get("plan"), "retention": t["properties"].get("retentionInDays"),
                        "totalRetention": t["properties"].get("totalRetentionInDays"),
                        "columns": len((t["properties"].get("schema") or {}).get("columns") or [])}
                       for t in tables if isinstance(t, dict) and (t["name"].endswith("_CL") or t["name"].startswith("ASim")
                                                                     or t["name"] in ("CommonSecurityLog", "Syslog", "SecurityEvent", "AWSCloudTrail", "AWSVPCFlow", "DCRLogErrors")
                                                                     )] if isinstance(tables, list) else tables,
        }
    inv["workspace"] = ws
    wb = list_all(f"{base}/providers/Microsoft.Insights/workbooks?category=sentinel&api-version=2022-04-01")
    inv["workbooks"] = [{"name": w["name"], "displayName": w["properties"].get("displayName"),
                         "version": w["properties"].get("version")} for w in wb] if isinstance(wb, list) else wb
    lf = list_all(f"{base}/providers/Microsoft.Logic/workflows?api-version=2019-05-01")
    inv["logicApps"] = [{"name": w["name"], "state": w["properties"].get("state"),
                         "parameters": {k: v.get("value") for k, v in (w["properties"].get("parameters") or {}).items()
                                        if k != "$connections"},
                         "identity": (w.get("identity") or {}).get("principalId"), "changedTime": w["properties"].get("changedTime")}
                        for w in lf] if isinstance(lf, list) else lf
    cn = list_all(f"{base}/providers/Microsoft.Web/connections?api-version=2016-06-01")
    inv["connections"] = [{"name": c["name"], "api": ((c["properties"].get("api") or {}).get("name")),
                           "overallStatus": c["properties"].get("overallStatus"),
                           "statuses": [s.get("status") for s in c["properties"].get("statuses") or []],
                           "parameterValueType": c["properties"].get("parameterValueType")} for c in cn] if isinstance(cn, list) else cn
    ca = list_all(f"{base}/providers/Microsoft.Web/customApis?api-version=2016-06-01")
    inv["customApis"] = [c["name"] for c in ca] if isinstance(ca, list) else ca
    dcr = list_all(f"{base}/providers/Microsoft.Insights/dataCollectionRules?api-version=2023-03-11")
    inv["dataCollectionRules"] = [{"name": d["name"], "immutableId": d["properties"].get("immutableId"),
                                   "streams": sorted((d["properties"].get("streamDeclarations") or {}).keys()),
                                   "dataFlows": len(d["properties"].get("dataFlows") or []),
                                   "outputs": sorted({o for f in d["properties"].get("dataFlows") or [] for o in [f.get("outputStream", "")]})}
                                  for d in dcr] if isinstance(dcr, list) else dcr
    dce = list_all(f"{base}/providers/Microsoft.Insights/dataCollectionEndpoints?api-version=2023-03-11")
    inv["dataCollectionEndpoints"] = [d["name"] for d in dce] if isinstance(dce, list) else dce
    ra = list_all(f"{base}/providers/Microsoft.Authorization/roleAssignments?api-version=2022-04-01")
    inv["roleAssignments"] = [{"name": r["name"], "principalId": r["properties"]["principalId"],
                               "role": r["properties"]["roleDefinitionId"].rsplit("/", 1)[-1],
                               "scope": r["properties"]["scope"].lower().replace(base.lower(), "<rg>")}
                              for r in ra if r["properties"]["scope"].lower().startswith(base.lower())] if isinstance(ra, list) else ra
    kv = list_all(f"{base}/providers/Microsoft.KeyVault/vaults?api-version=2023-07-01")
    inv["keyVaults"] = [{"name": v["name"], "softDelete": v["properties"].get("enableSoftDelete"),
                         "purgeProtection": v["properties"].get("enablePurgeProtection")} for v in kv] if isinstance(kv, list) else kv
    dkv = list_all(f"/subscriptions/{SUB}/providers/Microsoft.KeyVault/deletedVaults?api-version=2023-07-01")
    inv["deletedKeyVaultsFromThisGroup"] = [{"name": v["name"], "deletionDate": v["properties"].get("deletionDate"),
                                             "scheduledPurgeDate": v["properties"].get("scheduledPurgeDate"),
                                             "purgeProtection": v["properties"].get("purgeProtectionEnabled")}
                                            for v in dkv if isinstance(v, dict) and rg.lower() in (v["properties"].get("vaultId") or "").lower()] if isinstance(dkv, list) else dkv
    ds = list_all(f"{base}/providers/Microsoft.Resources/deploymentScripts?api-version=2023-08-01")
    inv["deploymentScripts"] = [{"name": s["name"], "state": s["properties"].get("provisioningState"),
                                 "startTime": (s["properties"].get("status") or {}).get("startTime"),
                                 "forceUpdateTag": s["properties"].get("forceUpdateTag"),
                                 "cleanupPreference": s["properties"].get("cleanupPreference")} for s in ds] if isinstance(ds, list) else ds
    res = list_all(f"{base}/resources?api-version=2021-04-01")
    inv["resources"] = sorted(f"{r['type']}/{r['name']}" for r in res) if isinstance(res, list) else res
    return inv


# --------------------------------------------------------------------------------------------------------- problems
def dupes(rows, key):
    c = collections.Counter(r.get(key) for r in rows if isinstance(r, dict) and r.get(key))
    return {k: n for k, n in c.items() if n > 1}


def problems(prev, cur, step, params):
    out = []
    for wsn, w in cur.get("workspace", {}).items():
        for kind, key in (("alertRules", "displayName"), ("automationRules", "displayName"), ("savedSearches", "displayName"),
                          ("contentTemplates", "displayName")):
            if isinstance(w.get(kind), list):
                rows = w[kind] if kind != "contentTemplates" else [dict(r, displayName=f"{r.get('displayName')} [{r.get('contentKind')}]") for r in w[kind]]
                for name, n in dupes(rows, key).items():
                    out.append({"class": "duplicate", "what": kind, "name": name, "count": n})
        pw = (prev or {}).get("workspace", {}).get(wsn, {})
        for kind in ("alertRules", "automationRules"):
            before = {r["name"]: r for r in pw.get(kind, []) if isinstance(r, dict)}
            for r in w.get(kind, []) if isinstance(w.get(kind), list) else []:
                b = before.get(r["name"])
                if b and (b.get("enabled") != r.get("enabled") or b.get("severity") != r.get("severity")):
                    out.append({"class": "setting-changed", "what": kind, "name": r["displayName"],
                                "before": {"enabled": b.get("enabled"), "severity": b.get("severity")},
                                "after": {"enabled": r.get("enabled"), "severity": r.get("severity")}})
        for t in w.get("tables", []) if isinstance(w.get("tables"), list) else []:
            b = next((x for x in pw.get("tables", []) if isinstance(x, dict) and x["name"] == t["name"]), None)
            if b and (b["plan"], b["retention"], b["totalRetention"], b["columns"]) != (t["plan"], t["retention"], t["totalRetention"], t["columns"]):
                out.append({"class": "table-changed", "name": t["name"], "before": b, "after": t})
    for name, n in dupes(cur.get("workbooks", []), "displayName").items():
        out.append({"class": "duplicate", "what": "workbooks", "name": name, "count": n})
    grants = collections.Counter((r["principalId"], r["role"], r["scope"]) for r in cur.get("roleAssignments", []) if isinstance(r, dict))
    for g, n in grants.items():
        if n > 1:
            out.append({"class": "duplicate", "what": "roleAssignments", "name": list(g), "count": n})
    for c in cur.get("connections", []) if isinstance(cur.get("connections"), list) else []:
        if c.get("overallStatus") not in ("Connected", "Ready", None) or any(s not in ("Connected", "Ready") for s in c.get("statuses") or []):
            out.append({"class": "connection-not-connected", "name": c["name"], "status": c.get("overallStatus"), "statuses": c.get("statuses")})
    for v in cur.get("deletedKeyVaultsFromThisGroup", []) if isinstance(cur.get("deletedKeyVaultsFromThisGroup"), list) else []:
        out.append({"class": "soft-deleted-key-vault", "name": v["name"], "scheduledPurgeDate": v["scheduledPurgeDate"],
                    "purgeProtection": v["purgeProtection"]})
    pla = {w["name"]: w for w in (prev or {}).get("logicApps", []) if isinstance(w, dict)}
    for w in cur.get("logicApps", []) if isinstance(cur.get("logicApps"), list) else []:
        b = pla.get(w["name"])
        if b and b.get("parameters") != w.get("parameters"):
            diff = {k: [b["parameters"].get(k), w["parameters"].get(k)] for k in set(b["parameters"]) | set(w["parameters"])
                    if b["parameters"].get(k) != w["parameters"].get(k)}
            out.append({"class": "playbook-parameters-changed", "name": w["name"], "diff": diff})
    pds = {s["name"]: s for s in (prev or {}).get("deploymentScripts", []) if isinstance(s, dict)}
    for s in cur.get("deploymentScripts", []) if isinstance(cur.get("deploymentScripts"), list) else []:
        if s["name"] in pds and pds[s["name"]].get("startTime") != s.get("startTime"):
            out.append({"class": "deployment-script-ran-again", "name": s["name"], "before": pds[s["name"]].get("startTime"), "after": s.get("startTime")})
    if prev:
        gone = sorted(set(prev.get("resources", [])) - set(cur.get("resources", [])))
        new = sorted(set(cur.get("resources", [])) - set(prev.get("resources", [])))
        if gone:
            out.append({"class": "resources-removed", "names": gone})
        if new:
            out.append({"class": "resources-added", "names": new})
    # Orphans: content whose switch this step turned off but which is still there.
    if step.get("do") == "deploy" and params:
        ws0 = next(iter(cur.get("workspace", {}).values()), {})
        checks = [("deployHuntingQueries", "savedSearches", lambda r: r.get("category") and "Hunting" in json.dumps(r) or r["name"].startswith("Abstract_")),
                  ("deployAnalyticsRules", "alertRules", lambda r: True),
                  ("deployAutomationRules", "automationRules", lambda r: True)]
        for switch, kind, pred in checks:
            if params.get(switch) is False and params.get("deployContent", True) and isinstance(ws0.get(kind), list):
                left = [r.get("displayName") for r in ws0[kind] if pred(r)]
                if left:
                    out.append({"class": "orphan-after-deselect", "switch": f"{switch}=false", "what": kind, "left": left})
        if params.get("deployWorkbooks") is False and cur.get("workbooks"):
            out.append({"class": "orphan-after-deselect", "switch": "deployWorkbooks=false", "what": "workbooks",
                        "left": [w["displayName"] for w in cur["workbooks"]]})
        if params.get("deployPlaybooks") is False and cur.get("logicApps"):
            out.append({"class": "orphan-after-deselect", "switch": "deployPlaybooks=false", "what": "logicApps",
                        "left": [w["name"] for w in cur["logicApps"]]})
        if params.get("deployPlaybookAutomationRules") is False and isinstance(ws0.get("automationRules"), list):
            left = [r["displayName"] for r in ws0["automationRules"] if "Verdict" in (r["displayName"] or "") or "Tune" in (r["displayName"] or "")]
            if left:
                out.append({"class": "orphan-after-deselect", "switch": "deployPlaybookAutomationRules=false", "what": "automationRules", "left": left})
        tables = {t["name"] for t in ws0.get("tables", []) if isinstance(t, dict)}
        if params.get("lakeTableName") == "" and "AbstractLake_CL" in tables:
            out.append({"class": "orphan-after-deselect", "switch": "lakeTableName=''", "what": "tables", "left": ["AbstractLake_CL"]})
        if "nativeVendors" in params and "okta" not in params["nativeVendors"] and "OktaV2_CL" in tables:
            out.append({"class": "orphan-after-deselect", "switch": "nativeVendors without okta", "what": "tables", "left": ["OktaV2_CL"]})
        if params.get("keyVaultMode") == "None" and cur.get("keyVaults"):
            out.append({"class": "orphan-after-deselect", "switch": "keyVaultMode=None", "what": "keyVaults",
                        "left": [v["name"] for v in cur["keyVaults"]]})
        for w in cur.get("dataCollectionRules", []) if isinstance(cur.get("dataCollectionRules"), list) else []:
            fam = w["name"].rsplit("-", 1)[-1]
            if w["name"].startswith("abstract-dcr-") and "laneFamilies" in params and fam not in params["laneFamilies"]:
                out.append({"class": "orphan-after-deselect", "switch": f"laneFamilies without {fam}", "what": "dataCollectionRules", "left": [w["name"]]})
    return out


# --------------------------------------------------------------------------------------------------------- steps
def customise(rg, step):
    """What an admin does in the portal: enable a rule and change its severity."""
    inv = inventory(rg)
    ws = next(iter(inv["workspace"]))
    wp = f"{rg_path(rg)}/providers/Microsoft.OperationalInsights/workspaces/{ws}/{SI}"
    done = []
    for r in inv["workspace"][ws]["alertRules"]:
        if r["displayName"] == step["rule"]:
            st, d = arm("GET", f"{wp}/alertRules/{r['name']}?api-version=2024-09-01")
            props = {k: v for k, v in d["properties"].items() if k not in ("lastModifiedUtc", "lastModifiedDateTime")}
            body = {"kind": d["kind"], "etag": d.get("etag"), "properties": props}
            if "enable" in step:
                body["properties"]["enabled"] = step["enable"]
            if "severity" in step:
                body["properties"]["severity"] = step["severity"]
            st2, d2 = arm("PUT", f"{wp}/alertRules/{r['name']}?api-version=2024-09-01", body)
            done.append({"rule": r["displayName"], "status": st2, "error": d2.get("error") if st2 >= 300 else None})
    for a in step.get("automation", []):
        for r in inv["workspace"][ws]["automationRules"]:
            if r["displayName"] == a:
                st, d = arm("GET", f"{wp}/automationRules/{r['name']}?api-version=2024-09-01")
                d["properties"]["triggeringLogic"]["isEnabled"] = True
                st2, d2 = arm("PUT", f"{wp}/automationRules/{r['name']}?api-version=2024-09-01", {"properties": d["properties"]})
                done.append({"automation": a, "status": st2, "error": d2.get("error") if st2 >= 300 else None})
    return {"customised": done}


def manual_grant(rg, step):
    """An admin grants the Abstract app Monitoring Metrics Publisher on a rule by hand (a random assignment name)."""
    import uuid
    dcr = f"{rg_path(rg)}/providers/Microsoft.Insights/dataCollectionRules/{step.get('rule', 'abstract-dcr')}"
    role = f"/subscriptions/{SUB}/providers/Microsoft.Authorization/roleDefinitions/3913510d-42f4-4e42-8a64-420c390055eb"
    principal = step.get("principal") or step["_ctx"]["principal"]
    st, d = arm("PUT", f"{dcr}/providers/Microsoft.Authorization/roleAssignments/{uuid.uuid4()}?api-version=2022-04-01",
                {"properties": {"roleDefinitionId": role, "principalId": principal, "principalType": "ServicePrincipal"}})
    return {"manual_grant": {"scope": step.get("rule", "abstract-dcr"), "status": st,
                             "error": (d.get("error") or {}).get("code") if st >= 300 else None}}


def delete_key_vaults(rg):
    vaults = list_all(f"{rg_path(rg)}/providers/Microsoft.KeyVault/vaults?api-version=2023-07-01")
    out = []
    for v in vaults:
        st, _ = arm("DELETE", f"{rg_path(rg)}/providers/Microsoft.KeyVault/vaults/{v['name']}?api-version=2023-07-01")
        out.append({"vault": v["name"], "delete_status": st})
    return {"deleted_vaults": out}


def identity(rg, step, ctx):
    p = f"{rg_path(rg)}/providers/Microsoft.ManagedIdentity/userAssignedIdentities/{step['name']}?api-version=2023-01-31"
    st, d = arm("PUT", p, {"location": "eastus", "tags": {"purpose": "sentinel-round7-lab"}})
    ctx["principal"] = d.get("properties", {}).get("principalId", "")
    time.sleep(30)                                         # Entra replication before a role assignment names it
    return {"identity": step["name"], "status": st, "principalId": ctx["principal"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--matrix", required=True)
    ap.add_argument("--rg", required=True)
    ap.add_argument("--evidence", required=True, help="evidence number prefix, e.g. 550")
    ap.add_argument("--from-step", type=int, default=0)
    ap.add_argument("--new-rg", action="store_true")
    ap.add_argument("--principal", default="", help="object id of the stand-in identity, when resuming after its step")
    a = ap.parse_args()
    if a.rg in READ_ONLY:
        sys.exit(f"{a.rg} is read-only")
    steps = json.loads(Path(a.matrix).read_text())["steps"]
    st, _ = arm("GET", rg_path(a.rg) + "?api-version=2021-04-01")
    if a.new_rg:
        if st == 200:
            sys.exit(f"{a.rg} already exists; --new-rg wants a brand-new group")
        arm("PUT", rg_path(a.rg) + "?api-version=2021-04-01", {"location": "eastus", "tags": {"purpose": "sentinel-round7-lab", "owner": "claude-r7"}})
        print(f"created {a.rg}", flush=True)
    elif st != 200:
        sys.exit(f"{a.rg} does not exist (pass --new-rg)")
    ctx = {"principal": a.principal, "rg": a.rg}
    prev = inventory(a.rg) if a.from_step else None
    summary = []
    for i, step in enumerate(steps):
        if i < a.from_step:
            continue
        sid = step["id"]
        print(f"[{i}] {sid}: {step['do']}", flush=True)
        rec, params = {}, None
        if step["do"] == "deploy":
            template, sha, commit = load_template(step["template"])
            params = load_params(step, ctx)
            rec = deploy(a.rg, step.get("deployment", f"r7-{sid}"), template, params, step.get("secrets", {}))
            rec.update({"template": step["template"], "template_sha256": sha, "template_commit": commit, "parameters": params})
        elif step["do"] == "customise":
            rec = customise(a.rg, step)
        elif step["do"] == "manual-grant":
            rec = manual_grant(a.rg, {**step, "_ctx": ctx})
        elif step["do"] == "delete-key-vault":
            rec = delete_key_vaults(a.rg)
        elif step["do"] == "identity":
            rec = identity(a.rg, step, ctx)
        time.sleep(step.get("settle", 15))
        cur = inventory(a.rg)
        found = problems(prev, cur, step, params)
        expect = step.get("expect", "Succeeded")
        verdict = None
        if step["do"] == "deploy":
            verdict = "as-expected" if rec.get("state") == expect else f"UNEXPECTED ({rec.get('state')}, wanted {expect})"
        doc = {"what": step.get("what", ""), "matrix": str(Path(a.matrix).resolve().relative_to(REPO)), "step": i, "id": sid,
               "do": step["do"], "resource_group": a.rg, "record": rec, "verdict": verdict, "problems": found, "inventory": cur}
        out = EVIDENCE / f"{a.evidence}-{sid}.json"
        out.write_text(json.dumps(doc, indent=1) + "\n")
        line = {"step": sid, "state": rec.get("state"), "verdict": verdict,
                "problems": collections.Counter(p["class"] for p in found)}
        summary.append(line)
        print(f"  -> {out.name}: {line}", flush=True)
        prev = cur
    (EVIDENCE / f"{a.evidence}-summary.json").write_text(json.dumps(summary, indent=1, default=dict) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
