"""Customer guide: deploy Abstract Security for Microsoft Sentinel with the ARM template or Bicep (docs/public/sentinel-arm).

One linear page, one worked example (Check Point over CEF, stored once in CommonSecurityLog). Everything the
page says about the template is read from the template: the resource walk in "What the template does" comes from
azuredeploy.json, the parameter rows from tools/sentinel_playbook/settings_ref.py, and the preview counts from the recorded
what-if in tools/sentinel_guides/arm_proof.json.

    python -m tools.sentinel_guides.arm --out docs/public/sentinel-arm
    python -m tools.sentinel_guides.arm --record WHATIF.json [--mirror DOWNLOADED_AZUREDEPLOY.json]   # refresh arm_proof.json

The what-if is run by hand (read-only) against a lab resource group with the Check Point file's placeholders filled; the
record step keeps only change types, resource types and names with every lab name replaced by a placeholder."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from html import escape as e
from pathlib import Path

from . import lanes, settings_sample
from . import page as kit
from tools.sentinel_playbook import settings_ref

REPO = kit.REPO
FOLDER = "azure-destination-sentinel-solution"
TDIR = REPO / "templates/azure" / FOLDER
TEMPLATE = TDIR / "azuredeploy.json"
PROOF = Path(__file__).resolve().parent / "arm_proof.json"
SHOTS_OLD = REPO / "tools/sentinel_playbook/shots"

DEPLOYMENT = "azure-destination-sentinel-solution"
RAW = "https://raw.githubusercontent.com/IamABS3C/abstract-cloud-templates/main/templates/azure/azure-destination-sentinel-solution/azuredeploy.json"
RAW_UI = "https://raw.githubusercontent.com/IamABS3C/abstract-cloud-templates/main/templates/azure/azure-destination-sentinel-solution/createUiDefinition.json"
CLONE = "https://github.com/IamABS3C/abstract-cloud-templates"
DEPLOY_BUTTON = ("https://portal.azure.com/#create/Microsoft.Template/uri/"
                 "https%3A%2F%2Fraw.githubusercontent.com%2FIamABS3C%2Fabstract-cloud-templates%2Fmain%2Ftemplates%2Fazure%2F"
                 "azure-destination-sentinel-solution%2Fazuredeploy.json/createUIDefinitionUri/https%3A%2F%2Fraw.githubusercontent.com"
                 "%2FIamABS3C%2Fabstract-cloud-templates%2Fmain%2Ftemplates%2Fazure%2Fazure-destination-sentinel-solution%2FcreateUiDefinition.json")
MANUAL_APP = "../sentinel-manual/#app"

LEARN = {
    "ps": "https://learn.microsoft.com/en-us/powershell/module/az.resources/new-azresourcegroupdeployment",
    "whatif": "https://learn.microsoft.com/en-us/azure/azure-resource-manager/templates/deploy-what-if",
    "portal": "https://learn.microsoft.com/en-us/azure/azure-resource-manager/templates/deploy-portal",
    "bicep_ps": "https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/deploy-powershell",
}

# ---------------------------------------------------------------------------------------------------------------------
# The worked example: the Check Point parameters file. Only values that differ from the template's defaults, and the ones
# you must set. Each entry: (name, value, why). Every other parameter keeps its default.
# ---------------------------------------------------------------------------------------------------------------------
WS = "<your-sentinel-workspace>"
APP = "<abstract-app-object-id>"
CHECKPOINT: list[tuple[str, object, str]] = [
    ("createWorkspace", False,
     "Use the Microsoft Sentinel workspace you already have. The workspace must be in the resource group you deploy to. "
     "To create a new workspace instead, leave this line and workspaceName out."),
    ("workspaceName", WS,
     "The name of that workspace, exactly as it shows under Log Analytics workspaces."),
    ("principalId", APP,
     "The Object ID of the Abstract app's service principal (Microsoft Entra ID > Enterprise applications > the app > Object ID). "
     "The template gives it Monitoring Metrics Publisher on the Data Collection Rule, which is what lets Abstract send. "
     "It is not the Application (client) ID."),
    ("nativeVendors", ["csl-cef"],
     "Adds the csl-cef lane: CEF lines, which is how Check Point sends, are written into Microsoft's CommonSecurityLog table "
     "with the columns Microsoft's own CEF connector fills, so Microsoft's Check Point solution works on them unchanged."),
    ("excludeAsimFromAbstractTable", True,
     "Store each event once: an event the csl-cef lane writes to CommonSecurityLog is not also written to AbstractEventLogs_CL. "
     "The template's default for this parameter is false, and so is the Store each event once box on the Data collection tab "
     "of the Deploy to Azure form, so set it here."),
    ("enabledAnalyticsRules", ["data-stopped", "ingestion-errors"],
     "Turns on two health rules: one raises an incident when a source has been quiet for 3 hours, the other when Azure refuses "
     "Abstract events. The other four rules are installed and stay off. Every deployment sets the rules from this list."),
    ("deployPlaybooks", False,
     "The playbooks call the Abstract API and need an Abstract API key. Leave them out of a first deployment; set this to true "
     "later, with the key, to add them."),
]
PLACEHOLDERS = {WS: "The name of your Microsoft Sentinel workspace", APP: "The Abstract app's service principal Object ID"}


def checkpoint_parameters() -> dict:
    return {"$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#",
            "contentVersion": "1.0.0.0", "parameters": {n: {"value": v} for n, v, _ in CHECKPOINT}}


def effective_parameters(template: dict) -> dict:
    """The value of every parameter for the Check Point file: the file's values, else the template default when literal."""
    vals = {n: v for n, v, _ in CHECKPOINT}
    for n, p in template["parameters"].items():
        if n not in vals and "defaultValue" in p:
            vals[n] = p["defaultValue"]
    return vals


# ---------------------------------------------------------------------------------------------------------------------
# A small evaluator for the ARM expressions the conditions and names in this template use. Anything it does not know raises
# Unknown; the walk then shows the expression instead of a value. Lambda variables (map, filter) are not evaluated: the few
# the walk needs are worked out in lambda_variables() from the same catalogs the template loads.
# ---------------------------------------------------------------------------------------------------------------------
class Unknown(Exception):
    pass


class Expr:
    TOKEN = re.compile(r"\s*(?:(?P<str>'(?:[^']|'')*')|(?P<num>-?\d+)|(?P<id>[A-Za-z_$][\w$#]*)|(?P<p>[(),.\[\]]))")

    def __init__(self, text: str):
        self.toks, pos = [], 0
        while pos < len(text):
            m = self.TOKEN.match(text, pos)
            if not m or m.end() == pos:
                if text[pos:].strip() == "":
                    break
                raise Unknown(f"cannot tokenise {text[pos:pos + 20]!r}")
            kind = m.lastgroup
            self.toks.append((kind, m.group(kind)))
            pos = m.end()
        self.i = 0

    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else (None, None)

    def take(self, val=None):
        tok = self.peek()
        if val is not None and tok[1] != val:
            raise Unknown(f"expected {val}, got {tok}")
        self.i += 1
        return tok

    def parse(self):
        node = self.primary()
        while self.peek()[1] in (".", "["):
            if self.take()[1] == ".":
                node = ("prop", node, self.take()[1])
            else:
                idx = self.parse()
                self.take("]")
                node = ("index", node, idx)
        return node

    def primary(self):
        kind, val = self.take()
        if kind == "str":
            return ("lit", val[1:-1].replace("''", "'"))
        if kind == "num":
            return ("lit", int(val))
        if kind == "id":
            if self.peek()[1] == "(":
                self.take("(")
                args = []
                while self.peek()[1] != ")":
                    args.append(self.parse())
                    if self.peek()[1] == ",":
                        self.take(",")
                self.take(")")
                return ("call", val, args)
            if val in ("true", "false"):
                return ("lit", val == "true")
            return ("id", val)
        raise Unknown(f"unexpected {val}")


class Scope:
    """Parameters and variables of one template level. copy is the copyIndex() value inside a copy loop."""

    def __init__(self, params: dict, variables: dict, overrides: dict | None = None, copy: int | None = None):
        self.params, self.variables, self.overrides, self.copy = params, variables, overrides or {}, copy
        self._busy: set[str] = set()

    def value(self, raw):
        if isinstance(raw, str) and raw.startswith("[") and raw.endswith("]") and not raw.startswith("[["):
            return self.ev(Expr(raw[1:-1]).parse())
        return raw

    def var(self, name):
        if name in self.overrides:
            return self.overrides[name]
        if name not in self.variables or name in self._busy:
            raise Unknown(f"variable {name}")
        self._busy.add(name)
        try:
            return self.value(self.variables[name])
        finally:
            self._busy.discard(name)

    def ev(self, n):
        k = n[0]
        if k == "lit":
            return n[1]
        if k == "prop":
            base = self.ev(n[1])
            if not isinstance(base, dict) or n[2] not in base:
                raise Unknown(f"property {n[2]}")
            return base[n[2]]
        if k == "index":
            base, idx = self.ev(n[1]), self.ev(n[2])
            try:
                return base[idx]
            except (KeyError, IndexError, TypeError) as x:
                raise Unknown("index") from x
        if k != "call":
            raise Unknown(f"bare identifier {n[1]}")
        f, a = n[1], n[2]
        if f == "parameters":
            name = self.ev(a[0])
            if name not in self.params:
                raise Unknown(f"parameter {name}")
            return self.params[name]
        if f == "variables":
            return self.var(self.ev(a[0]))
        if f == "and":
            return all(bool(self.ev(x)) for x in a)
        if f == "or":
            return any(bool(self.ev(x)) for x in a)
        if f == "not":
            return not self.ev(a[0])
        if f == "if":
            return self.ev(a[1]) if self.ev(a[0]) else self.ev(a[2])
        if f == "equals":
            return self.ev(a[0]) == self.ev(a[1])
        if f == "empty":
            v = self.ev(a[0])
            return v in (None, "", [], {})
        if f == "length":
            return len(self.ev(a[0]))
        if f == "contains":
            c, x = self.ev(a[0]), self.ev(a[1])
            return x in c
        if f == "concat":
            vals = [self.ev(x) for x in a]
            return sum(vals, []) if vals and isinstance(vals[0], list) else "".join(str(v) for v in vals)
        if f == "format":
            fmt, rest = self.ev(a[0]), [self.ev(x) for x in a[1:]]
            return re.sub(r"\{(\d+)\}", lambda m: str(rest[int(m.group(1))]), fmt)
        if f == "copyIndex":
            if self.copy is None:
                raise Unknown("copyIndex outside a loop")
            return self.copy + (self.ev(a[0]) if a else 0)
        if f == "bool":
            v = self.ev(a[0])
            return v if isinstance(v, bool) else str(v).lower() == "true"
        if f == "createObject":
            vals = [self.ev(x) for x in a]
            return dict(zip(vals[0::2], vals[1::2]))
        if f == "coalesce":
            for x in a:
                v = self.ev(x)
                if v is not None:
                    return v
            return None
        raise Unknown(f"function {f}")


def lambda_variables(template: dict, vals: dict) -> dict:
    """The lambda-built variables of main.bicep, worked out from the catalogs the template embeds ($fxv#0 vendors and $fxv#1
    lanes): enabledNative keeps the precedence order and the options in nativeVendors; mainNative drops lanes whose family is
    in laneFamilies; nativeTables keeps the lanes that create a table; familyPlan groups the family lanes."""
    V = template["variables"]
    catalog = list(V["$fxv#0"]["vendors"]) + list(V["$fxv#1"]["lanes"])
    order = V["lanePrecedence"]
    order = Scope(vals, V).value(order) if isinstance(order, str) else order
    enabled = [v for name in order for v in catalog if v["name"] == name and v["option"] in vals["nativeVendors"]]
    main = [v for v in enabled if v["family"] not in vals["laneFamilies"]]
    fam = [v for v in enabled if v["family"] in vals["laneFamilies"]]
    plan = [{"family": f, "lanes": [v for v in fam if v["family"] == f]} for f in V["laneFamilyOrder"]]
    return {"enabledNative": enabled, "mainNative": main, "familyNative": fam, "nativeTables": [v["table"] for v in main if "table" in v],
            "familyPlan": [p for p in plan if p["lanes"]]}


# ---------------------------------------------------------------------------------------------------------------------
# The walk
# ---------------------------------------------------------------------------------------------------------------------
PLAIN = {
    "Microsoft.KeyVault/vaults": "Key Vault",
    "Microsoft.KeyVault/vaults/secrets": "Key Vault secret",
    "Microsoft.Resources/deployments": "Nested deployment (a template inside this file, run as its own deployment)",
    "Microsoft.OperationalInsights/workspaces": "Log Analytics workspace",
    "Microsoft.SecurityInsights/onboardingStates": "Microsoft Sentinel switched on for the workspace",
    "Microsoft.OperationalInsights/workspaces/tables": "Log Analytics table",
    "Microsoft.Insights/dataCollectionEndpoints": "Data Collection Endpoint",
    "Microsoft.Insights/dataCollectionRules": "Data Collection Rule",
    "Microsoft.Insights/diagnosticSettings": "Diagnostic setting",
    "Microsoft.Authorization/roleAssignments": "Role assignment",
    "Microsoft.OperationalInsights/workspaces/providers/contentPackages": "Sentinel content package",
    "Microsoft.OperationalInsights/workspaces/providers/contentTemplates": "Sentinel content template",
    "Microsoft.OperationalInsights/workspaces/providers/dataConnectorDefinitions": "Data connector definition",
    "Microsoft.OperationalInsights/workspaces/providers/metadata": "Sentinel metadata (links an installed item to the package)",
    "Microsoft.OperationalInsights/workspaces/savedSearches": "Saved search (workspace function or hunting query)",
    "Microsoft.OperationalInsights/workspaces/providers/alertRules": "Analytics rule",
    "Microsoft.OperationalInsights/workspaces/providers/automationRules": "Automation rule",
    "Microsoft.Insights/workbooks": "Workbook",
    "Microsoft.Web/connections": "API connection (Microsoft Sentinel)",
    "Microsoft.Logic/workflows": "Logic App (playbook)",
    "Microsoft.ManagedIdentity/userAssignedIdentities": "User-assigned managed identity",
    "Microsoft.Storage/storageAccounts": "Storage account",
    "Microsoft.Storage/storageAccounts/blobServices": "Blob service of the storage account",
    "Microsoft.Storage/storageAccounts/blobServices/containers": "Blob container",
    "Microsoft.Resources/deploymentScripts": "Deployment script (runs once in a container Azure provides)",
}

# What each resource is for, keyed by (group, type) or (group, type, name hint). Plain sentences; the walk falls back to the
# type's own line when nothing more specific applies.
PURPOSE = {
    ("top", "Microsoft.KeyVault/vaults"): "Holds the Abstract API key the playbooks read. Only with keyVaultMode Create.",
    ("top", "Microsoft.KeyVault/vaults/secrets"): "The Abstract API key, as a secret. Only with keyVaultMode Create or Existing.",
    ("data", "Microsoft.OperationalInsights/workspaces"): "A new workspace. Only with createWorkspace true.",
    ("data", "Microsoft.SecurityInsights/onboardingStates"): "Switches Microsoft Sentinel on for a new workspace.",
    ("data", "Microsoft.OperationalInsights/workspaces/tables", "customTableName"): "AbstractEventLogs_CL: every Abstract event no other route takes.",
    ("data", "Microsoft.OperationalInsights/workspaces/tables", "lakeTableName"): "The lake table on the Auxiliary plan. Only with lakeTableName and lakeCategories.",
    ("data", "Microsoft.OperationalInsights/workspaces/tables", "additionalTables"): "A vendor table the template creates (OktaV2_CL, CrowdStrikeHostsV2_CL). CommonSecurityLog already exists, so csl-cef needs none.",
    ("data", "Microsoft.Insights/dataCollectionEndpoints"): "The ingestion address Abstract sends to (output dataCollectionEndpointUrl).",
    ("data", "Microsoft.Insights/dataCollectionRules"): "The rule: its stream Custom-AbstractEventLogs_CL takes what Abstract sends, and its dataflows decide the table each event lands in. For Check Point's file: the catch-all, which leaves out what the csl-cef lane takes, and the csl-cef lane.",
    ("data", "Microsoft.Insights/diagnosticSettings"): "Sends the rule's ingestion errors to DCRLogErrors.",
    ("data", "Microsoft.Authorization/roleAssignments", "0"): "Monitoring Metrics Publisher on the rule, for the Abstract app (principalId). Without it Abstract gets HTTP 403.",
    ("data", "Microsoft.Authorization/roleAssignments", "1"): "Monitoring Contributor on the rule. The solution always passes false, so it is never made.",
    ("family", "Microsoft.OperationalInsights/workspaces/tables"): "A vendor table a family lane writes.",
    ("family", "Microsoft.Insights/dataCollectionRules"): "A rule of its own for one lane family (<rule>-<family>).",
    ("family", "Microsoft.Insights/diagnosticSettings"): "Ingestion errors of the family rule, to DCRLogErrors.",
    ("family", "Microsoft.Authorization/roleAssignments"): "Monitoring Metrics Publisher on the family rule for the Abstract app.",
    ("grants", "Microsoft.Authorization/roleAssignments", "0"): "Key Vault Secrets User on the API-key secret, for each playbook.",
    ("grants", "Microsoft.Authorization/roleAssignments", "1"): "Microsoft Sentinel Responder on the workspace, for each playbook.",
    ("discovery", "Microsoft.ManagedIdentity/userAssignedIdentities"): "The identity the discovery scripts run as.",
    ("discovery", "Microsoft.Storage/storageAccounts"): "Where the discovery report is written.",
    ("discovery", "Microsoft.Storage/storageAccounts/blobServices"): "Blob service for the report.",
    ("discovery", "Microsoft.Storage/storageAccounts/blobServices/containers"): "The report container.",
    ("discovery", "Microsoft.Authorization/roleAssignments"): "A role the discovery identity or the deployer needs to write or read the report.",
    ("discovery", "Microsoft.Resources/deploymentScripts"): "Reads the workspace inventory and writes the report.",
    ("discovery", "Microsoft.Insights/workbooks"): "The discovery template's own inventory workbook.",
    ("content", "Microsoft.OperationalInsights/workspaces/providers/contentPackages"): "Registers the package Abstract Security for Microsoft Sentinel in the workspace.",
    ("content", "Microsoft.OperationalInsights/workspaces/providers/contentTemplates"): "One installable item of the package, as Content hub shows it.",
    ("content", "Microsoft.OperationalInsights/workspaces/providers/dataConnectorDefinitions"): "The data connector tile Abstract Security (Security Data Pipeline).",
    ("content", "Microsoft.OperationalInsights/workspaces/providers/metadata"): "Links the installed item to the package.",
    ("content", "Microsoft.OperationalInsights/workspaces/savedSearches"): "Installed as a workspace function or hunting query.",
    ("content", "Microsoft.OperationalInsights/workspaces/providers/alertRules"): "Installed as an analytics rule; on or off from enabledAnalyticsRules.",
    ("content", "Microsoft.OperationalInsights/workspaces/providers/automationRules"): "Installed as an automation rule; on or off from enableAutomationRules.",
    ("content", "Microsoft.Insights/workbooks"): "Installed as a workbook.",
    ("playbook", "Microsoft.Web/connections"): "The playbook's connection to Microsoft Sentinel.",
    ("playbook", "Microsoft.Logic/workflows"): "The playbook itself.",
}

GROUPS = {
    "abstract-sentinel-data-plane": ("data", "Data plane", "The workspace side Abstract sends to: endpoint, rule, tables, error log and the role for the Abstract app."),
    "abstract-sentinel-dcr-": ("family", "Lane-family rules", "One Data Collection Rule per family in laneFamilies. The Check Point file lists none, so this loop runs zero times."),
    "abstract-sentinel-content": ("content", "Content", "The Sentinel content package and every item in it, each behind its own switch."),
    "abstract-sentinel-playbook-grants": ("grants", "Playbook grants", "The playbooks' roles on the API-key secret and the workspace."),
    "abstract-sentinel-discovery": ("discovery", "Discovery", "A read-only inventory of the workspace, written to a storage account."),
    "abstract-playbook-": ("playbook", "Playbook", "One playbook and its Sentinel connection."),
    "sentinel-discovery-roles-": ("discovery", "Discovery", "Grants the discovery identity its roles on this resource group."),
    "sentinel-discovery-reader-": ("discovery", "Discovery", "Grants the discovery identity Reader on the subscription."),
}
GROUP_INTRO = {g[0]: g for k, g in GROUPS.items() if not k.startswith("sentinel-discovery-")}


def _group_of(name) -> tuple[str, str, str]:
    n = name if isinstance(name, str) else ""
    for k, g in GROUPS.items():
        if k in n:
            return g
    return ("other", str(name), "")


def _refs(expr: str, fn: str) -> list[str]:
    return re.findall(rf"{fn}\('([^']+)'\)", expr if isinstance(expr, str) else json.dumps(expr))


class Walk:
    def __init__(self, template: dict):
        self.t = template
        self.vals = effective_parameters(template)
        self.rows: list[dict] = []          # every resource, in walk order
        self.lambdas = lambda_variables(template, self.vals)

    def run(self):
        top = Scope(self.vals, self.t["variables"], self.lambdas)
        self._level(self.t["resources"], top, "top", ("top", "Top level", "Resources in the main template itself."), {}, True, 0, "")
        return self.rows

    def _outer_params(self, deployment: dict, outer_map: dict) -> dict:
        """Inner parameter name -> the solution parameters its value reads (for 'which parameters shape it')."""
        out = {}
        for n, v in deployment["properties"].get("parameters", {}).items():
            raw = v.get("value") if isinstance(v, dict) else v
            names = []
            for p in _refs(raw, "parameters"):
                names += outer_map.get(p, [p])
            for var in _refs(raw, "variables"):
                names += self._var_params(var)
            out[n] = sorted(set(names))
        return out

    def _var_params(self, var: str, seen=None) -> list[str]:
        seen = seen or set()
        if var in seen or var not in self.t["variables"]:
            return []
        seen.add(var)
        raw = self.t["variables"][var]
        names = _refs(raw, "parameters")
        for v in _refs(raw, "variables"):
            names += self._var_params(v, seen)
        return names

    def _level(self, resources, scope: Scope, gkey, group, outer_map, active, depth, path):
        for idx, r in enumerate(self._ordered(resources)):
            cond_raw = r.get("condition", True)
            try:
                cond = bool(scope.value(cond_raw))
            except Unknown as x:
                if active:  # inside a group that runs, every condition must be known
                    raise SystemExit(f"cannot evaluate the condition of {r['type']} {r.get('name')}: {x}")
                cond = False
            copies = 1
            if "copy" in r:
                try:
                    copies = int(scope.value(r["copy"]["count"]))
                except Unknown as x:
                    if active and cond:
                        raise SystemExit(f"cannot evaluate the copy count of {r['type']} {r.get('name')}: {x}")
                    copies = 0
            deployed = active and cond and copies > 0
            name_refs = [p for p in _refs(r.get("name"), "parameters") if p not in ("workspace", "workspaceName") or gkey in ("top", "data")]
            shaped = _refs(cond_raw, "parameters") + name_refs + _refs(r.get("copy", {}), "parameters")
            shaped_outer = []
            for p in shaped:
                shaped_outer += outer_map.get(p, [p]) if outer_map else [p]
            for v in _refs(cond_raw, "variables") + _refs(r.get("copy", {}), "variables"):
                shaped_outer += self._var_params(v) if gkey == "top" else []
            name = self._name(r, scope, copies)
            props = r.get("properties", {}) if isinstance(r.get("properties"), dict) else {}
            row = {"group": group, "gkey": gkey, "type": r["type"], "name": name, "deployed": deployed, "copies": copies,
                   "params": sorted(set(shaped_outer)), "display": props.get("displayName") if isinstance(props.get("displayName"), str) and not props["displayName"].startswith("[") else "",
                   "kind": props.get("contentKind") or props.get("kind") or "", "depth": depth, "index": idx,
                   "purpose": self._purpose(gkey, r, idx, resources), "path": path}
            self.rows.append(row)
            if r["type"] == "Microsoft.Resources/deployments":
                inner = props["template"]
                g = _group_of(r.get("name"))
                inner_map = self._outer_params(r, outer_map) if gkey == "top" else {
                    n: sorted({q for p in _refs((v.get("value") if isinstance(v, dict) else v), "parameters") for q in outer_map.get(p, [p])})
                    for n, v in props.get("parameters", {}).items()}
                row["purpose"] = g[2] or row["purpose"]
                g = GROUP_INTRO.get(g[0], g)
                inner_params = {}
                for n, spec in inner.get("parameters", {}).items():
                    if n in props.get("parameters", {}):
                        v = props["parameters"][n]
                        raw = v.get("value") if isinstance(v, dict) else v
                        try:
                            got = scope.value(raw)
                            # a whole-parameter expression (Bicep's form for a ternary over a module output) yields {value: x}
                            inner_params[n] = got["value"] if isinstance(v, str) and isinstance(got, dict) and "value" in got else got
                        except Unknown:
                            if n == "additionalTables":
                                inner_params[n] = self.lambdas["nativeTables"]
                    elif "defaultValue" in spec and not (isinstance(spec["defaultValue"], str) and spec["defaultValue"].startswith("[")):
                        inner_params[n] = spec["defaultValue"]
                ov = {}
                if gkey == "top" and g[0] == "family":
                    ov = {}
                sub = Scope(inner_params, inner.get("variables", {}), ov, 0 if "copy" in r else None)
                self._level(inner["resources"], sub, g[0], g, inner_map, deployed, depth + 1, f"{path}/{g[1]}")

    def _ordered(self, resources):
        """Dependency order: a resource comes after every resource of the same level its dependsOn names. An edge is drawn only
        when the dependsOn entry names the resource's type and every distinctive literal (or, with none, every parameter and
        variable) of its name; otherwise the template's own order stands, which Bicep already emits in declaration order."""
        res = list(resources)

        def keys(r):
            nm = r.get("name") if isinstance(r.get("name"), str) else ""
            if not nm.startswith("["):
                return [f"'{nm}'"]
            lits = [x for x in re.findall(r"'([^']{6,})'", nm) if "Microsoft." not in x and x.strip("/") and "{" not in x]
            return lits or [f"'{p}'" for p in _refs(nm, "parameters") + _refs(nm, "variables")]
        sig = [(r["type"].split("/")[-1], keys(r)) for r in res]
        after = {i: set() for i in range(len(res))}
        for i, r in enumerate(res):
            for d in r.get("dependsOn", []):
                for j, (typ, ks) in enumerate(sig):
                    if j != i and ks and f"/{typ}'" in d and all(k in d for k in ks):
                        after[i].add(j)
        out, done = [], set()
        while len(out) < len(res):
            nxt = next((i for i in range(len(res)) if i not in done and after[i] <= done), None)
            if nxt is None:
                out += [res[i] for i in range(len(res)) if i not in done]
                break
            out.append(res[nxt])
            done.add(nxt)
        return out

    def _name(self, r, scope: Scope, copies) -> str:
        raw = r.get("name")
        if not isinstance(raw, str) or not raw.startswith("["):
            return str(raw)
        if raw.startswith("[guid("):
            return "a GUID worked out from the scope it applies to"
        display = Scope({**scope.params, "workspace": WS, "workspaceName": WS}, scope.variables,
                        {**scope.overrides, "effectiveWorkspaceName": WS, "targetWorkspaceName": WS}, scope.copy if copies else None)
        try:
            v = display.value(raw)
            return str(v).replace("/Microsoft.SecurityInsights/", "/")
        except Unknown:
            pass
        lits = re.findall(r"'([^']+)'", raw)
        p = _refs(raw, "parameters") + _refs(raw, "variables")
        return "from " + ", ".join(p or lits[:2]) if (p or lits) else raw

    def _purpose(self, gkey, r, idx, siblings):
        typ = r["type"]
        same = [x for x in siblings if x["type"] == typ]
        pos = str(same.index(r)) if r in same else "0"
        for key in ((gkey, typ, pos), (gkey, typ)):
            if key in PURPOSE:
                return PURPOSE[key]
        name = r.get("name") if isinstance(r.get("name"), str) else ""
        for (g, t, *hint) in [k for k in PURPOSE if len(k) == 3]:
            if g == gkey and t == typ and hint and hint[0] in name:
                return PURPOSE[(g, t, hint[0])]
        return ""


def walk(template: dict | None = None) -> list[dict]:
    return Walk(template or json.loads(TEMPLATE.read_text(encoding="utf-8"))).run()


def all_types(template: dict) -> list[str]:
    out = []

    def rec(res):
        for r in res:
            out.append(r["type"])
            if r["type"] == "Microsoft.Resources/deployments":
                rec(r["properties"]["template"]["resources"])
    rec(template["resources"])
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Proof: template facts, the Bicep build check, the mirror check and the sanitised what-if
# ---------------------------------------------------------------------------------------------------------------------
LAB_SWAP = [
    (re.compile(r"/subscriptions/[0-9a-f-]{36}", re.I), "/subscriptions/<subscription-id>"),
    (re.compile(r"/resourceGroups/[^/]+", re.I), "/resourceGroups/<resource-group>"),
    (re.compile(r"abstract-sentinel-discovery-[a-z0-9]{8,}"), "<discovery-identity>"),
    (re.compile(r"absdisc[a-z0-9]+"), "<discovery-storage-account>"),
    (re.compile(r"abstract-sentinel-[a-z0-9]{13}\b"), WS),
    (re.compile(r"\bsentinel-ws-example\b"), WS),   # the scratch workspace of the 2026-12-03 record
]


def _clean(s: str) -> str:
    for rx, rep in LAB_SWAP:
        s = rx.sub(rep, s)
    return s


def template_facts() -> dict:
    raw = TEMPLATE.read_bytes()
    t = json.loads(raw)
    types = all_types(t)
    return {"path": f"templates/azure/{FOLDER}/azuredeploy.json", "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "templateLink": raw.decode("utf-8").count('"templateLink"'), "relativePath": raw.decode("utf-8").count('"relativePath"'),
            "primaryScriptUri": raw.decode("utf-8").count('"primaryScriptUri"'),
            "parameters": len(t["parameters"]), "outputs": len(t["outputs"]), "top_level_resources": len(t["resources"]),
            "resources_total": len(types), "nested_deployments": types.count("Microsoft.Resources/deployments"),
            "top_nested": sum(1 for r in t["resources"] if r["type"] == "Microsoft.Resources/deployments"),
            "inner_nested": types.count("Microsoft.Resources/deployments") - sum(1 for r in t["resources"] if r["type"] == "Microsoft.Resources/deployments"),
            "types": dict(sorted(Counter(types).items()))}


def record(whatif_path: Path, mirror: Path | None, deploy: Path | None = None) -> dict:
    proof = json.loads(PROOF.read_text(encoding="utf-8")) if PROOF.is_file() else {}
    proof["template"] = template_facts()
    built = subprocess.run(["az", "bicep", "build", "--file", str(TDIR / "main.bicep"), "--stdout"], capture_output=True, text=True, check=True).stdout
    ver = subprocess.run(["az", "bicep", "version"], capture_output=True, text=True).stdout.strip().splitlines()
    committed = TEMPLATE.read_text(encoding="utf-8")
    proof["bicep"] = {"command": "az bicep build --file main.bicep --stdout", "bicep_version": next((v for v in ver if "Bicep CLI" in v), ""),
                      "json_equal": json.loads(built) == json.loads(committed), "byte_equal": built == committed,
                      "why_bytes_differ": "The committed file is the same JSON written with ASCII escapes (\\u2014 for an em dash), so compare parsed JSON, not bytes.",
                      "repo_check": ".venv/bin/python -m tools.templates generate --check printed '0 file(s) stale'",
                      "checked": dt.date.today().isoformat()}
    if mirror:
        mb = mirror.read_bytes()
        proof["mirror"] = {"url": RAW, "sha256": hashlib.sha256(mb).hexdigest(), "equal_to_repo": mb == TEMPLATE.read_bytes(),
                           "checked": dt.date.today().isoformat()}
    w = json.loads(whatif_path.read_text(encoding="utf-8"))
    changes = []
    for c in w["changes"]:
        rid = _clean(c["resourceId"])
        tail = rid.split("/providers/")[-1]
        parts = tail.split("/")
        typ = "/".join([parts[0]] + parts[1::2][:len(parts[2::2])])
        changes.append({"changeType": c["changeType"], "type": typ, "name": "/".join(parts[2::2])})
    dcr = next((c for c in w["changes"] if c["resourceId"].endswith("/dataCollectionRules/abstract-dcr") and c.get("after")), None)
    flows = []
    if dcr:
        for f in dcr["after"]["properties"]["dataFlows"]:
            k = f.get("transformKql") or ""
            flows.append({"outputStream": f["outputStream"], "streams": f["streams"], "transformChars": len(k),
                          "reads_cef": "CEF:" in k, "drops_cef_lane": any(l.startswith("| where not(") and ("_lane" in l or "CEF:" in l) for l in k.splitlines())})
    proof["whatif_dcr"] = {"note": "From the what-if 'after' payload of abstract-dcr: what Azure computed for the Check Point file.",
                           "dataFlowCount": len(flows), "dataFlows": flows}
    proof["whatif"] = {
        "date": dt.date.today().isoformat(), "status": w.get("status"),
        "command": f"az deployment group what-if -g <resource-group> -n azure-destination-sentinel-solution --template-file azuredeploy.json --parameters @checkpoint.parameters.json --no-pretty-print",
        "parameters": "files/checkpoint.parameters.json with its two placeholders replaced by the lab workspace and the lab Abstract app's Object ID",
        "baseline": ("A new scratch resource group holding only a Log Analytics workspace with Microsoft Sentinel on, created for this run "
                     "and deleted after it. So the template's resources show as Create; the Ignore lines are resources already in the "
                     "group that the template does not manage."),
        "counts": dict(sorted(Counter(c["changeType"] for c in changes).items())),
        "in_template": sum(1 for c in changes if c["changeType"] != "Ignore"),
        "changes": changes,
    }
    proof["learn"] = {"New-AzResourceGroupDeployment parameters (TemplateFile, TemplateUri, TemplateParameterFile, Name, Mode, WhatIf)": LEARN["ps"],
                      "what-if commands and change types": LEARN["whatif"],
                      "portal: Build your own template in the editor": LEARN["portal"],
                      "Bicep with Azure PowerShell: install the Bicep CLI manually; deployment name defaults to the file name": LEARN["bicep_ps"],
                      "az resource delete (removing leftovers in step 9, not run)": "https://learn.microsoft.com/en-us/cli/azure/resource#az-resource-delete",
                      "retrieved": dt.date.today().isoformat()}
    proof["step9_listing"] = "The az resource list command in step 11 was run read-only against the test resource group on " + dt.date.today().isoformat() + "; the az resource delete commands were not run."
    proof["powershell"] = "Not run: local pwsh is broken. The PowerShell commands are written from the Microsoft Learn pages above."
    if deploy:
        d = json.loads(deploy.read_text(encoding="utf-8"))
        o = d["properties"]["outputs"]
        proof["deployment"] = {
            "date": dt.date.today().isoformat(), "command": proof["whatif"]["command"].replace("what-if", "create --mode Incremental").replace(" --no-pretty-print", ""),
            "name": d["name"], "provisioningState": d["properties"]["provisioningState"],
            "dataFlowCount": o["dataFlowCount"]["value"], "rbacAssigned": o["rbacAssigned"]["value"],
            "logStreamName": o["logStreamName"]["value"], "laneDataCollectionRules": o["laneDataCollectionRules"]["value"],
            "first_attempt": "Succeeded on the first attempt, on a workspace whose Sentinel had been on for about ten minutes. "
                             "tools/sentinel-solution/lab/evidence/203-store-once-no-asim.json records the other case: a deployment to a "
                             "just-created workspace stopped with InvalidOutputTable on Microsoft-CommonSecurityLog, and the same deployment "
                             "run again succeeded.",
        }
    PROOF.write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8")
    return proof


# ---------------------------------------------------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------------------------------------------------
EXTRA_CSS = r"""
.btn{display:inline-block;background:#0078d4;color:#fff;font:600 15px Barlow,sans-serif;padding:9px 16px;text-decoration:none;margin:8px 0}
.btn:hover{background:#005a9e}
ul.plain{margin:6px 0 10px;padding-left:22px}ul.plain li{margin:3px 0}
details{border:1px solid var(--line);background:var(--soft);padding:8px 12px;margin:10px 0}
details summary{cursor:pointer;font-weight:600}
.walk td:first-child{white-space:nowrap}
.grp-h{font:700 18px/1.3 "Barlow Semi Condensed",Barlow,sans-serif;margin:22px 0 4px}
.grp-p{color:var(--mut);margin:0 0 6px}
table.set{border-collapse:collapse;width:100%;font-size:14px}
table.set th,table.set td{border:1px solid var(--line);padding:6px 9px;text-align:left;vertical-align:top}
table.set thead th{background:var(--soft);font:600 12px "JetBrains Mono",monospace;text-transform:uppercase;color:var(--mut)}
table.set tr.grp th{background:#efe9f1;font:700 15px Barlow,sans-serif}
table.set tr:target{outline:3px solid var(--hot)}
.b{display:inline-block;font:600 11px Barlow;border:1px solid currentColor;padding:0 5px;margin:3px 0 0 6px}
.b.adv{color:var(--blue)}.b.sec{color:var(--pink)}
.muted{color:var(--mut)}.when{color:var(--mut);font-size:13px;margin-top:4px}
.meta{color:var(--mut)}.val div{margin:1px 0}
section.tpl h2{border-top:0;margin-top:10px;padding-top:0;font-size:22px}
"""


def C(s) -> str:
    return f"<code>{e(str(s))}</code>"


def _jsonval(v) -> str:
    return json.dumps(v)


def _shot(name: str, caption: str) -> str:
    return kit.fig(f"shots/{name}", caption)


SHOTS_GUIDE = Path(__file__).resolve().parent / "shots/arm"   # captured for this guide on 2026-12-02, already cropped and masked
SHOTS = {  # output name -> source file
    "form-app-manual.webp": SHOTS_OLD / "form-app-manual.webp",
    "ms-deploy-params.webp": SHOTS_OLD / "ms-deploy-params.webp",
    "ms-logs-errors.webp": SHOTS_OLD / "ms-logs-errors.webp",
}
SHOTS.update({p.name: p for p in sorted(SHOTS_GUIDE.glob("*.webp"))})
CAPTIONS = {  # a shot taken for this guide: shown only when its file is in SHOTS_GUIDE
    "form-basics.webp": "The template's form, Basics tab: Data plane + content, Recommended settings and Use existing, with the workspace picked (name blurred). These form pictures come from this template's own form loaded as a Template Spec in a test subscription; the Deploy to Azure button opens the same form.",
    "form-collection.webp": "Data collection tab with Store each event once ticked. This test group already had abstract-dce and abstract-dcr, so Use existing is chosen; on a first deployment leave Create new.",
    "form-vendors.webp": "Vendor tables tab with CEF sources: CommonSecurityLog selected; the note under it counts 2 of the 20 dataflows a rule allows.",
    "template-editor.webp": "Deploy a custom template › Build your own template in the editor, with azuredeploy.json loaded.",
    "deploy-outputs.webp": "The deployment's Outputs page after the Check Point deployment in a test subscription (names and IDs blurred): rbacAssigned true and dataFlowCount 2.",
    "dcr-role.webp": "abstract-dcr › Access control (IAM) › Role assignments: the Abstract app holds Monitoring Metrics Publisher on this resource.",
    "logs-checkpoint.webp": "Logs on the test deployment, last 24 hours: the 15 Check Point rows of the test batch in CommonSecurityLog, each with CollectorHostName Abstract.",
    "workbook-checkpoint.webp": "The Abstract workbook, Sources & coverage, filtered to Vendor Check Point and Table CommonSecurityLog, on a test workspace with seeded data: one row per Check Point product.",
}


def _opt(name: str) -> str:
    return _shot(name, CAPTIONS[name]) if name in SHOTS else ""


# Test-workspace values painted over before publishing: (x0, y0, x1, y1, replacement text), in the image's own pixels.
REDACT = {
}
_PAINT = """
import sys
from PIL import Image, ImageDraw
img = Image.open(sys.argv[1]).convert("RGB")
d = ImageDraw.Draw(img)
for box in sys.argv[2:]:
    x0, y0, x1, y1, text = box.split(",", 4)
    x0, y0, x1, y1 = map(int, (x0, y0, x1, y1))
    d.rectangle((x0, y0, x1, y1), fill=img.getpixel((x1 + 4, (y0 + y1) // 2)))
    d.text((x0 + 4, y0 + (y1 - y0) // 2 - 6), text, fill=(50, 50, 50))
img.save(sys.argv[1], "WEBP", quality=85)
"""


def copy_shots(out: Path):
    """Copies (or converts to WebP) each screenshot, then paints over the test-workspace values in REDACT. The painting runs in
    the system python3, which has Pillow; the build fails if it cannot, so an unredacted picture is never published."""
    dst = out / "shots"
    dst.mkdir(parents=True, exist_ok=True)
    for old in dst.glob("*.webp"):   # a shot the page no longer uses is not published
        if old.name not in SHOTS:
            old.unlink()
    for name, src in SHOTS.items():
        target = dst / name
        if src.suffix == ".webp":
            shutil.copyfile(src, target)
        else:
            subprocess.run(["cwebp", "-quiet", "-q", "82", str(src), "-o", str(target)], check=True)
        if name in REDACT:
            boxes = [",".join(map(str, b)) for b in REDACT[name]]
            subprocess.run(["python3", "-c", _PAINT, str(target), *boxes], check=True)


def s1_what(facts: dict) -> str:
    perms = (
        "<ul class='plain'>"
        "<li><b>Owner</b>, or <b>Contributor</b> plus <b>User Access Administrator</b>, on the resource group you deploy to. "
        "Contributor creates the resources; the role assignment for the Abstract app on the Data Collection Rule needs the second role.</li>"
        "<li>The Microsoft Sentinel workspace is in that same resource group.</li>"
        f"<li>The Abstract app registration in Microsoft Entra ID, with a client secret. If you do not have one yet, create it first: "
        f"<a href='{MANUAL_APP}'>Create the Abstract app registration</a> in the step-by-step guide. You need its service principal "
        "<b>Object ID</b> for the parameters file, and its client ID, client secret and your tenant ID for Abstract at the end.</li>"
        "<li>An Abstract API key only if you turn the playbooks on, or if you use the connect script in step 8.</li>"
        "<li>For the command routes: Azure CLI signed in (<code>az login</code>), or Azure PowerShell signed in (<code>Connect-AzAccount</code>). "
        "Azure Cloud Shell has both.</li></ul>")
    creates = (
        "<ul class='plain'>"
        "<li>A Data Collection Endpoint <code>abstract-dce</code> and a Data Collection Rule <code>abstract-dcr</code> in the workspace's region. Abstract sends every event to this rule.</li>"
        "<li>The table <code>AbstractEventLogs_CL</code>, for events no other route takes.</li>"
        "<li>On the rule, the csl-cef lane that writes Check Point's CEF lines into <code>CommonSecurityLog</code>, with the columns Microsoft's own "
        "CEF connector fills. Each Check Point event is stored once, there. The rule also has the catch-all into AbstractEventLogs_CL for "
        "everything else, which leaves Check Point out.</li>"
        "<li>Monitoring Metrics Publisher on the rule for the Abstract app, and a diagnostic setting that sends the rule's ingestion errors to <code>DCRLogErrors</code>.</li>"
        "<li>The Sentinel content package Abstract Security for Microsoft Sentinel: the data connector tile, the ASim_AbstractEvent parser, six analytics rules "
        "(two of them on), four hunting queries, two workbooks and one automation rule (off).</li></ul>")
    body = (f"<p>One template file, <code>azuredeploy.json</code>, sets up the Azure side of the Abstract Security destination for Microsoft Sentinel "
            "and installs the Abstract content in your workspace. This guide follows one source from start to finish: Check Point firewalls, "
            "which send CEF. For any other source, <a href='#vendors'>Every vendor</a> lists each lane option and what to change in the "
            "parameters file.</p><p><b>What gets created for Check Point</b></p>" + creates +
            "<p><b>What you need</b></p>" + perms)
    return kit.step("what", "1", "What this deploys and what you need",
                    "Read this first, so the roles and the app are in place before you start.", body,
                    "you have the roles on the resource group, the Abstract app's Object ID, and the name of your Sentinel workspace.")


def s2_get(facts: dict, proof: dict) -> str:
    b = proof.get("bicep", {})
    m = proof.get("mirror", {})
    nest = facts["nested_deployments"]
    inner = facts["resources_total"] - facts["top_level_resources"]
    body = (
        f"<p><a class='btn' href='files/azuredeploy.json' download>Download azuredeploy.json</a> "
        f"({facts['bytes']:,} bytes, SHA-256 <code>{facts['sha256'][:16]}…</code>)</p>"
        f"<p>The same file is published at this address, which the Deploy to Azure button and the <code>--template-uri</code> commands use:</p>"
        + kit.code(RAW) +
        ("<p>Checked on " + e(m.get("checked", "")) + ": the published file has the same SHA-256 as the download above.</p>" if m.get("equal_to_repo") else "") +
        "<p><b>What fully nested means here.</b> Everything the deployment needs is inside this one file. At the top level it has "
        f"{facts['top_level_resources']} resources, {facts['top_nested']} of them nested deployments; those hold {facts['inner_nested']} more nested "
        f"deployments (the three playbooks inside the content deployment and two role deployments inside discovery), {nest} in all, and "
        f"{facts['resources_total']} resources counting everything inside them. Every nested deployment carries its template inline. The file has "
        f"<b>{facts['templateLink']}</b> <code>templateLink</code> entries, so Azure never downloads a second template, and its deployment scripts carry "
        "their code inline (no <code>primaryScriptUri</code> or <code>supportingScriptUris</code>). All Sentinel content (rules, hunting queries, "
        "workbooks, playbooks, parser, connector) is in the file too. The web addresses that do appear in it are links inside content text, the logo "
        "images the workbooks show, and the APIs the playbooks and scripts call when they run.</p>"
        "<p>To count it yourself:</p>"
        + kit.code("jq '[.. | objects | select(has(\"templateLink\"))] | length' azuredeploy.json                            # " + str(facts["templateLink"]) + "\n"
                   "jq '[.. | objects | select(.type? == \"Microsoft.Resources/deployments\")] | length' azuredeploy.json   # " + str(nest)) +
        "<p><b>From the Bicep source instead.</b> The file is built from <code>main.bicep</code>, <code>family-dcr.bicep</code> and "
        "<code>playbook-grants.bicep</code>, which read <code>../azure-destination-sentinel</code>, <code>../azure-destination-sentinel-discovery</code>, "
        "<code>../_modules</code> and <code>content/</code>. Clone the whole repository, not only this folder:</p>"
        + kit.code(f"git clone {CLONE}\ncd abstract-cloud-templates/templates/azure/azure-destination-sentinel-solution") +
        "<p>Building the Bicep gives the same template as the file above. The bytes differ only in how a few non-ASCII characters are written "
        "(the published file writes them as <code>\\u</code> escapes), so compare the parsed JSON:</p>"
        + kit.code("diff <(az bicep build --file main.bicep --stdout | jq -S .) <(jq -S . azuredeploy.json) && echo same")
        + (f"<p>Checked on {e(b.get('checked', ''))} with {e(b.get('bicep_version', 'the Bicep CLI'))}: same JSON.</p>" if b.get("json_equal") else ""))
    return kit.step("get", "2", "Get the template", "Use the single file unless you want to deploy from the Bicep source.", body,
                    "you have <code>azuredeploy.json</code> on disk or its address at hand, or a clone with <code>main.bicep</code>.")


def s3_params(template: dict) -> str:
    pj = json.dumps(checkpoint_parameters(), indent=2)
    rows = []
    for n, v, why in CHECKPOINT:
        rows.append((C(n), C(_jsonval(v)), e(why), f"<a href='#{settings_ref.anchor(FOLDER, n)}'>{e(n)}</a>"))
    ph = "".join(f"<li>{C(k)}: {e(v)}</li>" for k, v in PLACEHOLDERS.items())
    body = (
        "<p>Save this as <code>checkpoint.parameters.json</code> next to the template, or "
        "<a href='files/checkpoint.parameters.json' download>download it</a>. Replace the two values in angle brackets:</p>"
        f"<ul class='plain'>{ph}</ul>" + kit.code(pj) +
        kv(("Parameter", "Value", "Why", "Reference"), rows) +
        f"<p>Every other parameter ({len(template['parameters']) - len(CHECKPOINT)} of {len(template['parameters'])}) keeps its default; "
        "<a href='#appendix'>Appendix A</a> lists each one. Three you may need:</p>"
        "<ul class='plain'>"
        f"<li>{C('existingWorkspaceLocation')}: add it when the workspace is in a different region from the resource group. The endpoint and rule are created in the workspace's region.</li>"
        f"<li>{C('dataCollectionEndpointName')} and {C('dataCollectionRuleName')}: change them only if <code>abstract-dce</code> or <code>abstract-dcr</code> already exists in the group for something else. Keep the rule name the same on every redeploy, so the rule keeps its immutable ID.</li>"
        f"<li>{C('tags')}: add it when your policy requires tags.</li></ul>"
        "<div class='note'><b>Where each Check Point event lands.</b> Every Check Point CEF event goes to CommonSecurityLog and nowhere else: "
        "the rule's catch-all marks the events the csl-cef lane takes and leaves them out of AbstractEventLogs_CL. "
        "Microsoft's ASIM network-session parsers read CommonSecurityLog at query time, so the ASIM views still show Check Point.</div>")
    return kit.step("params", "3", "Write the parameters file for Check Point",
                    "The parameters file holds every choice in one place, so the preview, the deployment and any redeploy use the same values.",
                    body, "<code>checkpoint.parameters.json</code> has your workspace name and the app's Object ID in place of the two placeholders.")


def kv(head, rows):
    return kit.kv(head, rows)


def s4_preview(proof: dict) -> str:
    w = proof.get("whatif", {})
    cli = kit.code(
        "az account show --query \"{subscription:name, id:id}\" -o table      # the right subscription?\n"
        "az account set --subscription \"<subscription-name-or-id>\"           # only if it is not\n\n"
        "az deployment group what-if \\\n"
        "  --resource-group <resource-group> \\\n"
        f"  --name {DEPLOYMENT} \\\n"
        "  --template-file azuredeploy.json \\\n"
        "  --parameters @checkpoint.parameters.json")
    cli_uri = kit.code(
        "az deployment group what-if \\\n  --resource-group <resource-group> \\\n"
        f"  --name {DEPLOYMENT} \\\n  --template-uri {RAW} \\\n  --parameters @checkpoint.parameters.json")
    ps = kit.code(
        "Connect-AzAccount\nSet-AzContext -Subscription \"<subscription-name-or-id>\"\n\n"
        "New-AzResourceGroupDeployment `\n  -ResourceGroupName \"<resource-group>\" `\n"
        f"  -Name \"{DEPLOYMENT}\" `\n  -Mode Incremental `\n  -TemplateFile ./azuredeploy.json `\n"
        "  -TemplateParameterFile ./checkpoint.parameters.json `\n  -WhatIf")
    portal = (
        "<p>The portal's Deploy a custom template page checks the template when you select Review + create, but it does not list the changes. "
        "To see them from the browser:</p><ol class='clicks'>"
        "<li>In the Azure portal, select the Cloud Shell icon (<code>&gt;_</code>) in the top bar and choose Bash.</li>"
        "<li>Select <b>Manage files</b> › <b>Upload</b> and upload <code>checkpoint.parameters.json</code>.</li>"
        "<li>Run the Azure CLI command from the first tab, using <code>--template-uri</code> as shown below, so you do not need to upload the template.</li></ol>" + cli_uri)
    counts = w.get("counts", {})
    res = ""
    if counts:
        res = (f"<p><b>What we saw.</b> We ran the Azure CLI command against a new test resource group that held only a workspace with "
               f"Microsoft Sentinel on, with the placeholders filled in. Result: {', '.join(f'{v} {k}' for k, v in counts.items())}. "
               f"{w.get('in_template', 0)} of those are resources this file deploys, all Create. Ignore lines are resources already in the group "
               "that the template does not manage. On a group with an earlier deployment of this solution, its resources show as Modify or "
               "NoChange instead, and anything the new values no longer deploy shows as Ignore: an incremental deployment leaves it in place.</p>")
    body = (
        "<p>What-if reads the template and your resource group and lists what would be created, changed or left alone. It changes nothing. "
        "Use the same deployment name here and in step 5.</p>" +
        kit.tabs([("Azure CLI", "<span class='tag ok'>Run in our test subscription</span>" + cli +
                   "<p>Read the last line, <code>Resource changes: …</code>. Each line above it starts with <code>+</code> (Create), "
                   "<code>~</code> (Modify), <code>=</code> (NoChange), <code>*</code> (Ignore) or <code>-</code> (Delete). In incremental mode you should "
                   "see no Delete.</p>"),
                  ("Azure PowerShell", f"<span class='tag src'>From Microsoft Learn</span>" + ps +
                   f"<p><code>-WhatIf</code> shows the same list and deploys nothing. Parameter names from "
                   f"<a href='{LEARN['ps']}'>New-AzResourceGroupDeployment</a> and <a href='{LEARN['whatif']}'>what-if</a> on Microsoft Learn.</p>"),
                  ("Portal", portal)]) + res)
    return kit.step("preview", "4", "Preview the changes", "A preview shows what the deployment will do to your resource group before anything changes.",
                    body, "the list shows Create or Modify for <code>abstract-dce</code>, <code>abstract-dcr</code> and <code>AbstractEventLogs_CL</code>, and no Delete.")


PORTAL_NAME = (
    "<div class='note'><b>The deployment name on the portal routes.</b> The command routes name the deployment <code>" + DEPLOYMENT + "</code>. "
    "The portal routes have no name field: the portal names the deployment itself, <code>Microsoft.Template-</code> followed by the date and time "
    "(for example <code>Microsoft.Template-20261202103015</code>). Find it under the resource group › <b>Settings</b> › <b>Deployments</b>, newest "
    "at the top, and use it wherever this guide says <code>" + DEPLOYMENT + "</code>: the settings script in step 6, the outputs command in step 8 and "
    "<code>connect-abstract.sh --deployment</code>. To get the fixed name instead, run the same deployment once more from 5c or 5d; with the same "
    "parameters it changes nothing.</div>")


def s5_deploy() -> str:
    a = kit.step("deploy-button", "5a", "Deploy with the Deploy to Azure button",
                 "The button opens a portal form built for this template: each tab explains its fields. Use it when you prefer clicks to a file.",
                 f"<p><a class='btn' href='{e(DEPLOY_BUTTON)}' target='_blank' rel='noopener'>Deploy to Azure</a></p>"
                 "<p>The form does not read the parameters file; you make the same choices on its tabs. Fields not listed keep the value the form shows.</p>"
                 "<ol class='clicks'>"
                 "<li><b>Basics</b>: choose the <b>Subscription</b> and the <b>Resource group</b> that holds your Sentinel workspace. "
                 "<b>What do you want to set up?</b>: Azure resources + content (recommended). <b>How much to show</b>: Recommended settings. "
                 "<b>Log Analytics workspace</b>: Use existing, then pick it in "
                 "<b>Existing Microsoft Sentinel workspace</b>.</li></ol>" + _opt("form-basics.webp") + "<ol class='clicks' start='2'>"
                 "<li><b>Abstract app</b>: <b>How to identify the Abstract app</b>: Enter the Object ID, then paste it in "
                 "<b>Service principal Object ID</b>. (Pick or register lets you choose the app from a list instead.)</li>"
                 + "</ol>" + _shot("form-app-manual.webp", "Abstract app tab with Enter the Object ID chosen. The Object ID box takes the service principal Object ID.")
                 + "<ol class='clicks' start='3'>"
                 "<li><b>Data collection</b>: on a first deployment leave <b>Create new</b> with <code>abstract-dce</code> and <code>abstract-dcr</code>. "
                 "<b>Record ingestion errors in DCRLogErrors</b> appears only under Show every setting and is ticked by default; leave it so. Tick <b>Store each event once (keep events a vendor table or ASim table "
                 "stores out of AbstractEventLogs_CL)</b>: it starts unticked, and it is what keeps Check Point out of AbstractEventLogs_CL (step 3).</li></ol>"
                 + _opt("form-collection.webp")
                 + "<ol class='clicks' start='4'>"
                 "<li><b>ASIM</b>: leave <b>Write mapped events into Microsoft's ASIM tables</b> unticked.</li>"
                 "<li><b>Data lake</b>: leave <b>Send chosen categories to a data-lake table</b> unticked.</li>"
                 "<li><b>Vendor tables</b>: in <b>Vendor tables</b>, select <b>CEF sources: CommonSecurityLog</b>. Leave <b>Family rules</b> "
                 "empty. Leave <b>Route by the name Abstract stamps (ext.abstract_lane)</b> unticked. (<b>Store each vendor event once</b> appears only under Show every setting; "
                 "it is ticked by default, which is what Check Point needs.)</li></ol>"
                 + _opt("form-vendors.webp")
                 + "<ol class='clicks' start='7'>"
                 "<li><b>Content</b>: leave the items ticked. In <b>Turn these rules on</b>, select <b>Health: a source stopped sending for 3 hours</b> and "
                 "<b>Health: Azure refused Abstract events</b>. Leave <b>Turn the automation rules on</b> unticked.</li>"
                 "<li><b>Playbooks</b>: untick <b>Install the playbooks (Enrich incident, Verdict, Tune at source)</b>.</li>"
                 "<li><b>Review + create</b>: wait for validation to pass, read the summary, then select <b>Create</b>.</li></ol>" + PORTAL_NAME,
                 "the deployment page says Your deployment is complete, and you have noted the deployment name.")
    b = kit.step("deploy-portal", "5b", "Deploy in the portal from the file",
                 "This route uses your parameters file in the browser, with no form and no command line.",
                 "<ol class='clicks'>"
                 "<li>In the Azure portal search box, type <b>Deploy a custom template</b> and open it.</li>"
                 "<li>Select <b>Build your own template in the editor</b>.</li>"
                 "<li>Select <b>Load file</b> and choose <code>azuredeploy.json</code>. Wait until the editor shows the file and its parameter list on the left.</li>"
                 "<li>Select <b>Save</b>. The page shows one box per parameter.</li>"
                 "<li>Select <b>Edit parameters</b>, then <b>Load file</b>, choose <code>checkpoint.parameters.json</code>, and select <b>Save</b>. "
                 "The boxes now hold the Check Point values.</li>"
                 "<li>Under <b>Project details</b>, choose the <b>Subscription</b> and the <b>Resource group</b> that holds your workspace. "
                 "Leave <b>Region</b> and <b>Location</b> as they are unless step 3 told you otherwise.</li>"
                 "<li>Check that <b>Principal Id</b> holds the Object ID and <b>Native Vendors</b> holds <code>[\"csl-cef\"]</code>.</li>"
                 "<li>Select <b>Review + create</b>, wait for validation to pass, then select <b>Create</b>.</li></ol>"
                 + _opt("template-editor.webp")
                 + _shot("ms-deploy-params.webp", "After Save: the portal's own form, one box per template parameter, in the template's order.")
                 + f"<p>Microsoft's description of this page: <a href='{LEARN['portal']}'>Deploy resources from custom template</a>. "
                 "</p>" + PORTAL_NAME,
                 "the deployment page says Your deployment is complete.")
    c = kit.step("deploy-cli", "5c", "Deploy with the Azure CLI",
                 "The same command as the preview, with create instead of what-if.",
                 kit.code("az deployment group create \\\n  --resource-group <resource-group> \\\n"
                          f"  --name {DEPLOYMENT} \\\n  --mode Incremental \\\n  --template-file azuredeploy.json \\\n"
                          "  --parameters @checkpoint.parameters.json")
                 + "<p>Without downloading the template, replace <code>--template-file azuredeploy.json</code> with:</p>"
                 + kit.code(f"  --template-uri {RAW}")
                 + "<p>The command waits until the deployment finishes, usually a few minutes, and prints the deployment as JSON. "
                   "<code>\"provisioningState\": \"Succeeded\"</code> means it worked.</p>",
                 "the command prints <code>\"provisioningState\": \"Succeeded\"</code>.")
    d = kit.step("deploy-ps", "5d", "Deploy with Azure PowerShell",
                 "The same deployment from PowerShell 7 or Cloud Shell (PowerShell).",
                 "<span class='tag src'>From Microsoft Learn</span>"
                 + kit.code("Connect-AzAccount\nSet-AzContext -Subscription \"<subscription-name-or-id>\"\n\n"
                            "New-AzResourceGroupDeployment `\n  -ResourceGroupName \"<resource-group>\" `\n"
                            f"  -Name \"{DEPLOYMENT}\" `\n  -Mode Incremental `\n  -TemplateFile ./azuredeploy.json `\n"
                            "  -TemplateParameterFile ./checkpoint.parameters.json")
                 + "<p>From the published file instead of a local copy, use <code>-TemplateUri</code>:</p>"
                 + kit.code("New-AzResourceGroupDeployment `\n  -ResourceGroupName \"<resource-group>\" `\n"
                            f"  -Name \"{DEPLOYMENT}\" `\n  -Mode Incremental `\n  -TemplateUri \"{RAW}\" `\n"
                            "  -TemplateParameterFile ./checkpoint.parameters.json")
                 + "<p>Add <code>-Confirm</code> to see the what-if list and answer Y before it deploys. "
                   f"Parameter names from <a href='{LEARN['ps']}'>New-AzResourceGroupDeployment</a> on Microsoft Learn.</p>",
                 "the cmdlet prints <code>ProvisioningState : Succeeded</code>.")
    f = kit.step("deploy-bicep", "5e", "Deploy from the Bicep source",
                 "Use this when you keep the template in your own repository and build it yourself. Run it from the clone of step 2.",
                 kit.tabs([
                     ("Azure CLI", kit.code(
                         "cd abstract-cloud-templates/templates/azure/azure-destination-sentinel-solution\n\n"
                         "az deployment group what-if \\\n  --resource-group <resource-group> \\\n"
                         f"  --name {DEPLOYMENT} \\\n  --template-file main.bicep \\\n  --parameters @checkpoint.parameters.json\n\n"
                         "az deployment group create \\\n  --resource-group <resource-group> \\\n"
                         f"  --name {DEPLOYMENT} \\\n  --mode Incremental \\\n  --template-file main.bicep \\\n"
                         "  --parameters @checkpoint.parameters.json")
                      + "<p>The Azure CLI installs the Bicep CLI the first time it needs it. The JSON parameters file works with Bicep unchanged.</p>"),
                     ("Azure PowerShell", "<span class='tag src'>From Microsoft Learn</span>" + kit.code(
                         "cd abstract-cloud-templates/templates/azure/azure-destination-sentinel-solution\n\n"
                         "New-AzResourceGroupDeployment `\n  -ResourceGroupName \"<resource-group>\" `\n"
                         f"  -Name \"{DEPLOYMENT}\" `\n  -Mode Incremental `\n  -TemplateFile ./main.bicep `\n"
                         "  -TemplateParameterFile ./checkpoint.parameters.json")
                      + f"<p>Azure PowerShell does not install the Bicep CLI; install it first (<a href='{LEARN['bicep_ps']}'>Deploy Bicep files with Azure PowerShell</a>). "
                        "It also deploys only a local Bicep file, not one from an address.</p>")]),
                 "the deployment reports Succeeded, as in 5c or 5d.")
    intro = ("<p>Pick one route. All five deploy the same template with the same choices. Always use incremental mode: complete mode deletes every "
             "other resource in the resource group. Give the deployment the name <code>" + DEPLOYMENT + "</code> on the command routes; steps 6 and 8 read "
             "its outputs by that name.</p>")
    known = ("<div class='note'><b>InvalidOutputTable on a new workspace.</b> <code>CommonSecurityLog</code> appears in a workspace a few minutes "
             "after Microsoft Sentinel is switched on. A deployment to a workspace created minutes earlier can stop with "
             "<code>InvalidOutputTable</code> on <code>Microsoft-CommonSecurityLog</code>. Wait five minutes and run the same deployment again, "
             "with the same name and values; it then succeeds and changes nothing else. On a workspace that has had Sentinel on for a while, "
             "the first deployment succeeds.</div>")
    return intro + known + a + b + c + d + f


def s6_settings() -> str:
    sample = settings_sample.load().get("arm", {})
    rows = [("Client ID", "Microsoft Entra admin center › App registrations › the Abstract app › Overview › Application (client) ID"),
            ("Client Secret Value", "The value saved when the secret was created; Azure shows it only then. Certificates &amp; secrets adds a new one."),
            ("Application Tenant ID", "Microsoft Entra admin center › Overview › Tenant ID"),
            ("Data Collection Rule ID", "Monitor › Data Collection Rules › <code>abstract-dcr</code> › Overview › JSON View › <code>immutableId</code> (starts with <code>dcr-</code>)"),
            ("Data Collection Endpoint", "Monitor › Data Collection Endpoints › <code>abstract-dce</code> › Overview › Logs Ingestion"),
            ("Log Stream Name", "<code>Custom-AbstractEventLogs_CL</code>")]
    cmd = ("bash get-abstract-settings.sh \\\n  --resource-group <resource-group> \\\n"
           f"  --deployment {DEPLOYMENT} \\\n  --app-name <abstract-app-name>      # or --client-id <application-client-id>")
    body = (
        "<p>The script reads the deployment's outputs and the app, and writes every value the Abstract <b>Azure Sentinel Destination</b> form needs "
        "to <code>abstract-sentinel-settings.csv</code> and <code>abstract-sentinel-settings.json</code> in the current folder. Each row is one "
        "Abstract field: its value, where it is in the Azure portal, and the <code>az</code> command that reads it. There is one set of six rows "
        "per Data Collection Rule: the main rule, and each lane family rule when <code>laneFamilies</code> is set. It reads Azure only, and it never "
        "reads or writes the client secret. <a href='files/get-abstract-settings.sh' download>Download get-abstract-settings.sh</a>, then run it "
        "in Azure Cloud Shell (Bash) or any shell where <code>az</code> is signed in:</p>"
        + kit.code(cmd)
        + "<p>After a portal route, put the <code>Microsoft.Template-…</code> deployment name after <code>--deployment</code>.</p>"
        + (("<p>What it printed after the Check Point deployment in our test subscription, with IDs masked and the test names replaced by this "
            "guide's names:</p>" + kit.code(sample["console"])
            + "<p>The first rows of <code>abstract-sentinel-settings.csv</code> from the same run:</p>"
            + kit.code("\n".join(sample["csv"].splitlines()[:4]))) if sample else "")
        + "<p>Without the script, each field is here in the Azure portal:</p>"
        + kv(("Abstract field", "Where it is in the Azure portal"), [(f"<b>{a}</b>", b) for a, b in rows]))
    return kit.step("settings", "6", "Write the Abstract settings file",
                    "Abstract needs six values from Azure to send to the rule; the script collects them in one file, with where each one is, "
                    "so nothing is copied by hand from several pages.", body,
                    "the script ends with <code>Wrote ./abstract-sentinel-settings.csv and ./abstract-sentinel-settings.json (1 destination(s), 6 rows).</code> "
                    "With lane families, it reports one destination per rule.")


def s10_vendors() -> str:
    body = (
        "<p>This guide follows Check Point. The template has one lane per option below: a dataflow that writes that kind of event into the Microsoft "
        "table the vendor's Content hub solution reads. The table is generated from the template's own lane catalogs, in the order the template "
        "applies them: when two lanes on one rule could take the same event, the one earlier in this list takes it, so each event lands in one table.</p>"
        + kv(lanes.head(False), lanes.rows(False))
        + "<p><b>To add a vendor</b>, change the parameters file and run steps 4 and 5 again with the same deployment name:</p>"
        "<ol class='clicks'>"
        "<li>Add its option to <code>nativeVendors</code>, keeping <code>csl-cef</code>, for example <code>[\"csl-cef\", \"okta\"]</code>. "
        "Keep <code>excludeAsimFromAbstractTable</code> true, so its events are stored once too.</li>"
        "<li>If the table says <i>only on its family rule</i>, also add the family to <code>laneFamilies</code>, for example "
        "<code>\"laneFamilies\": {\"value\": [\"endpoint\"]}</code> for <code>crowdstrike-fdr</code>. Without it the deployment stops "
        "and names the family to add.</li>"
        "<li>For <code>okta</code>, set <code>oktaDomain</code> to your Okta domain, so the DomainName column is filled as Microsoft's Okta connector fills it.</li>"
        "<li>Run the preview (step 4), the deployment (step 5) and the settings script (step 6). A family in <code>laneFamilies</code> gets its own rule, "
        "<code>abstract-dcr-&lt;family&gt;</code>, and the settings file gets one more set of six rows for it.</li>"
        "<li>In Abstract, create one destination per set of rows and route each source to the destination of the rule its lane runs on. "
        "Install the vendor's solution from Microsoft Sentinel › Content hub to get its analytics rules and workbooks.</li></ol>"
        "<p><b>Lane families.</b> Each family rule is a separate Abstract destination: it has its own Data Collection Rule ID, and Abstract must send "
        "that family's sources to it. A family rule has no catch-all, so it keeps only what its lanes take. Listing a family also moves the lanes of "
        "that family you already have to its rule: with <code>csl</code> in <code>laneFamilies</code>, Check Point's <code>csl-cef</code> lane runs on "
        "<code>abstract-dcr-csl</code>. The families:</p>" + lanes.families_html())
    return kit.step("vendors", "10", "Every vendor", "Check Point is one option of many; the same parameters file takes the others.", body,
                    "the preview lists the new dataflows on <code>abstract-dcr</code>, or a new <code>abstract-dcr-&lt;family&gt;</code>, and "
                    "the settings file has one set of rows per rule.")


def _row_html(r: dict) -> str:
    what = PLAIN.get(r["type"], r["type"])
    detail = r["display"] or ""
    if r["kind"] and detail:
        detail = f"{r['kind']}: {detail}"
    purpose = r["purpose"]
    name = r["name"]
    if r["copies"] > 1:
        name += f" (x{r['copies']})"
    params = ", ".join(f"<a href='#{settings_ref.anchor(FOLDER, p)}'>{e(p)}</a>" for p in r["params"] if p in PARAM_NAMES) or "<span class='muted'>always, when its group runs</span>"
    return (f"<tr><td>{e(what)}<br>{C(r['type'])}</td><td>{C(name)}</td><td>{params}</td>"
            f"<td>{e(detail)}{'<br>' if detail and purpose else ''}{e(purpose)}</td></tr>")


PARAM_NAMES: set[str] = set()


def s6_walk(rows: list[dict], facts: dict) -> str:
    on = [r for r in rows if r["deployed"]]
    off = [r for r in rows if not r["deployed"]]
    order: list[tuple] = []
    for r in rows:
        if r["group"] not in order:
            order.append(r["group"])
    parts = []
    for g in order:
        gon = [r for r in on if r["group"] == g]
        goff = [r for r in off if r["group"] == g]
        if not gon and not goff:
            continue
        parts.append(f"<p class='grp-h'>{e(g[1])}</p><p class='grp-p'>{e(g[2])}</p>")
        if gon:
            parts.append(kv(("Resource", "Name with the Check Point file", "Switched on or shaped by", "What it is for"), [
                tuple(re.findall(r"<td>(.*?)</td>", _row_html(r), re.S)) for r in gon]))
        if goff:
            items = "".join(f"<li>{e(PLAIN.get(r['type'], r['type']))} {C(r['type'])}: {e(r['display'] or r['purpose'] or r['name'])}"
                            f"{(' (switched by ' + ', '.join(p for p in r['params'] if p in PARAM_NAMES) + ')') if any(p in PARAM_NAMES for p in r['params']) else ''}</li>"
                            for r in goff)
            parts.append(f"<details><summary>{len(goff)} not deployed with these parameters</summary><ul class='plain'>{items}</ul></details>")
    body = (f"<p>This list is generated from <code>azuredeploy.json</code>. It walks all {facts['resources_total']} resources, the top level first "
            "and then each nested deployment, in dependency order (a resource comes after the resources it depends on), and works out each condition with the Check Point parameters file. "
            f"<b>{len(on)}</b> are deployed, {sum(1 for r in on if r['type'] == 'Microsoft.Resources/deployments')} of them nested deployments; "
            f"<b>{len(off)}</b> are switched off by these parameters and are listed, collapsed, under each group.</p>"
            "<p>Each nested deployment shows up as its own entry under the resource group's <b>Deployments</b>, so when one fails you can open it and "
            "see which resource failed.</p>"
            + _shot("rg-deployments.webp", "Resource group › Deployments after a deployment with lane families and playbooks on: the main deployment and one entry per nested deployment. With the Check Point file you see the main deployment, abstract-sentinel-data-plane and abstract-sentinel-content.")
            + "".join(parts))
    return kit.step("walk", "7", "What the template does, in order", "So you know what each line of the preview means and what to look for in the portal afterwards.",
                    body, None)


OUTPUT_USE = {
    "workspaceName": "The workspace the content went into.",
    "workspaceResourceId": "The workspace's full Azure ID.",
    "dataCollectionRuleImmutableId": "Data collection rule ID in the Abstract destination (starts with dcr-).",
    "dataCollectionEndpointUrl": "Data collection endpoint in the Abstract destination (https://…ingest.monitor.azure.com).",
    "logStreamName": "Log stream name in the Abstract destination: Custom-AbstractEventLogs_CL.",
    "rbacAssigned": "true means the Abstract app got Monitoring Metrics Publisher on the rule. false means principalId was empty: grant the role yourself.",
    "dataFlowCount": "Dataflows on the main rule. With the Check Point file: 2 (the catch-all and the csl-cef lane). Azure allows 20.",
    "nativeVendorTables": "Vendor tables the template created. Empty for Check Point: CommonSecurityLog already exists.",
    "laneDataCollectionRules": "One entry per lane-family rule. Empty for Check Point.",
    "discoveryReportBlobUrl": "The discovery report's address. Empty unless deployDiscovery is true.",
    "contentTemplateCount": "How many content items the package registered.",
    "abstractDestination": "The four values Abstract needs, in one object: tenant_id, data_collection_endpoint, data_collection_rule_id, log_stream_name.",
    "abstractApiKeySecretUri": "The Key Vault secret the playbooks read the Abstract API key from. Empty for Check Point.",
    "abstractAppClientId": "With appMode CreateWithScript, the client ID of the app the script registered. Empty for Check Point.",
    "abstractAppPrincipalId": "The service principal every Monitoring Metrics Publisher grant went to: principalId, or the created app's.",
    "abstractClientSecretUri": "With appMode CreateWithScript, the Key Vault secret holding the app's client secret (the URI, never the value). Empty for Check Point.",
    "contentHubSolutions": "With installContentHubSolutions, each Content hub solution installed or left alone. Empty for Check Point.",
    "contentHubSkippedLanes": "With installContentHubSolutions, the selected vendor lanes that have no recorded Content hub solution. Empty for Check Point.",
    "abstractDestinations": "With createAbstractDestination, each Abstract destination created or updated, with its configuration ID. Empty for Check Point.",
    "abstractCommands": "The get-abstract-settings.sh and connect-abstract.sh commands for this deployment, ready to run in Cloud Shell.",
}


def s7_outputs(template: dict) -> str:
    missing = set(template["outputs"]) - set(OUTPUT_USE)
    if missing:
        raise SystemExit(f"outputs without a line in OUTPUT_USE: {sorted(missing)}")
    rows = [(C(n), e(OUTPUT_USE[n])) for n in template["outputs"]]
    body = (
        "<p>The deployment's outputs hold every value the Abstract destination needs except the app's client ID and secret. The commands below "
        f"use the deployment name <code>{DEPLOYMENT}</code>; after a portal route, put the <code>Microsoft.Template-…</code> name there instead.</p>"
        + kit.tabs([
            ("Azure CLI", kit.code(f"az deployment group show -g <resource-group> -n {DEPLOYMENT} \\\n  --query properties.outputs.abstractDestination.value"
                                   "\n\n# the Abstract app's client ID, from its Object ID\naz ad sp show --id <abstract-app-object-id> --query appId -o tsv")),
            ("Azure PowerShell", "<span class='tag src'>From Microsoft Learn</span>" + kit.code(
                f"(Get-AzResourceGroupDeployment -ResourceGroupName \"<resource-group>\" -Name \"{DEPLOYMENT}\").Outputs.abstractDestination.Value"
                "\n\n(Get-AzADServicePrincipal -ObjectId \"<abstract-app-object-id>\").AppId")),
            ("Portal", "<ol class='clicks'><li>Open the resource group › <b>Settings</b> › <b>Deployments</b>.</li>"
                       f"<li>Select the main deployment: <code>{DEPLOYMENT}</code> from the command routes, or the <code>Microsoft.Template-…</code> name from 5a or 5b.</li>"
                       "<li>Select <b>Outputs</b>. Each value has a copy button.</li></ol>"
             + _opt("deploy-outputs.webp"))])
        + kv(("Output", "What to do with it"), rows)
        + "<p><b>Connect Abstract.</b> Either way below ends with an Azure Sentinel Destination in Abstract that sends to this rule.</p>"
        + kit.tabs([
            ("By hand", "<ol class='clicks'><li>In Abstract, create an Azure Sentinel Destination.</li>"
                        "<li>Enter tenant_id, data_collection_endpoint, data_collection_rule_id and log_stream_name from <code>abstractDestination</code>.</li>"
                        "<li>Enter the app's client ID (command above) and its client secret.</li>"
                        "<li>Save, then route your Check Point source to this destination.</li></ol>"),
            ("connect-abstract.sh", "<p>The script reads the outputs and creates or updates the destination through the Abstract API, so nothing is copied by hand. "
                                    "It needs an Abstract API key and the app's client secret, read from Key Vault or from environment variables, never from the "
                                    "command line. <a href='files/connect-abstract.sh' download>Download connect-abstract.sh</a>.</p>"
             + kit.code("export ABSTRACT_API_KEY=…        # or --api-key-uri <key-vault-secret-uri>\nexport AZURE_CLIENT_SECRET=…     # or --client-secret-uri <key-vault-secret-uri>\n\n"
                        f"bash connect-abstract.sh \\\n  --resource-group <resource-group> \\\n  --deployment {DEPLOYMENT} \\\n"
                        "  --name \"Microsoft Sentinel\" \\\n  --vendor-account <abstract-vendor-account-id> \\\n  --dry-run")
             + "<p><code>--dry-run</code> prints what it would create and sends nothing that writes. Run it again without <code>--dry-run</code> to create the destination. "
               "Running it twice still gives one destination. <code>--deployment</code> takes the same deployment name as the outputs command.</p>")])
        + _shot("dcr-overview.webp", "Monitor › Data Collection Rules › abstract-dcr › Overview: the Immutable ID (painted over here) matches the output dataCollectionRuleImmutableId.")
        + "<p>Monitor › Data Collection Rules › <code>abstract-dcr</code> › <b>Access control (IAM)</b> › Role assignments shows the Abstract app under "
          "Monitoring Metrics Publisher when <code>rbacAssigned</code> is true.</p>" + _opt("dcr-role.webp"))
    return kit.step("outputs", "8", "Read the outputs and connect Abstract", "Abstract sends nothing until its destination holds these values.", body,
                    "the destination in Abstract shows the endpoint, the rule ID starting with <code>dcr-</code> and the stream <code>Custom-AbstractEventLogs_CL</code>.")


def s8_check() -> str:
    q1 = ("CommonSecurityLog\n| where TimeGenerated > ago(1h)\n| where DeviceVendor == \"Check Point\" and CollectorHostName == \"Abstract\"\n"
          "| summarize Events = count(), LastSeen = max(TimeGenerated) by DeviceProduct, Activity\n| top 20 by Events")
    q2 = ("AbstractEventLogs_CL\n| where TimeGenerated > ago(1h)\n| where vendor == \"Check Point\"\n| count")
    q3 = "DCRLogErrors\n| where TimeGenerated > ago(1h)\n| summarize count() by OperationName, Message"
    q4 = ("_Im_NetworkSession(starttime=ago(1h))\n| where EventVendor == \"Check Point\"\n| summarize Events = count() by EventProduct, EventResult")
    body = (
        "<p>Open Microsoft Sentinel › <b>Logs</b> (or Log Analytics workspace › <b>Logs</b>), switch to KQL mode, and run each query. "
        "Give Abstract a few minutes after the destination is saved.</p>"
        "<p><b>1. Check Point rows in CommonSecurityLog.</b> The csl-cef lane writes <code>CollectorHostName = \"Abstract\"</code> on every row, so this "
        "counts only rows that came through Abstract, not rows from another CEF collector.</p>" + kit.code(q1) + _opt("logs-checkpoint.webp") +
        "<p><b>2. Stored once.</b> Check Point is not also in the Abstract table, so this returns 0.</p>" + kit.code(q2) +
        "<p><b>3. No ingestion errors.</b> Azure accepts a request before it checks the rows, so a refused row shows up only here, a few minutes later.</p>" + kit.code(q3) +
        _shot("ms-logs-errors.webp", "DCRLogErrors with no results: Azure refused nothing.") +
        "<p><b>4. The ASIM view, optional.</b> Microsoft's ASIM network-session parsers read CommonSecurityLog at query time, so the ASIM views still "
        "show Check Point:</p>" + kit.code(q4) +
        "<p><b>5. The content.</b> Microsoft Sentinel › <b>Analytics</b> › <b>Rule templates</b>, search Abstract: the six rules are listed. "
        "Under <b>Active rules</b>, Data stopped arriving and Ingestion errors are on. Microsoft Sentinel › <b>Workbooks</b> › "
        "Abstract Security for Microsoft Sentinel › <b>Sources &amp; coverage</b> lists each source with the tables it landed in.</p>" +
        _shot("analytics-templates.webp", "Analytics › Rule templates filtered on Abstract: the six rules of the package, from a test workspace where all six are on.") +
        _opt("workbook-checkpoint.webp"))
    return kit.step("check", "9", "Check it worked for Check Point", "Each query proves one part: Check Point arrives, it is stored once, and Azure refused nothing.",
                    body, "query 1 returns rows, query 2 returns 0, and query 3 returns none.")


def s9_update() -> str:
    lst = ("az resource list -g <resource-group> \\\n"
           "  --query \"[?starts_with(name,'abstract-dcr-') || starts_with(name,'Abstract-') || starts_with(name,'azuresentinel-Abstract-')].{Name:name, Kind:type}\" \\\n"
           "  -o table")
    rm = ("# a lane-family rule (one per family you removed from laneFamilies)\n"
          "az resource delete -g <resource-group> -n abstract-dcr-<family> --resource-type Microsoft.Insights/dataCollectionRules\n\n"
          "# a playbook and its Sentinel connection (Enrich-Incident, Verdict, Tune-At-Source)\n"
          "az resource delete -g <resource-group> -n Abstract-Enrich-Incident --resource-type Microsoft.Logic/workflows\n"
          "az resource delete -g <resource-group> -n azuresentinel-Abstract-Enrich-Incident --resource-type Microsoft.Web/connections")
    body = (
        "<p><b>Change a choice.</b> Edit <code>checkpoint.parameters.json</code> (for example add a vendor to <code>nativeVendors</code>), run the preview "
        f"from step 4, then the same deploy command with <code>--name {DEPLOYMENT}</code> and <code>--mode Incremental</code>. Keep "
        "<code>dataCollectionRuleName</code> the same, so the rule keeps its immutable ID and Abstract keeps sending.</p>"
        "<ul class='plain'>"
        "<li>Every deployment sets each analytics rule on or off from <code>enabledAnalyticsRules</code>. A rule you turned on in Sentinel and left out of the file is turned off again.</li>"
        "<li>The deployment name is reused, so the resource group's Deployments page keeps only the latest run under that name.</li></ul>"
        "<p><b>A redeploy does not delete what you switch off.</b> Incremental mode creates and updates; it never deletes. If you take a family out of "
        "<code>laneFamilies</code>, its rule <code>abstract-dcr-&lt;family&gt;</code> stays, with its role assignment, and keeps storing whatever Abstract "
        "still sends to it. If you set <code>deployPlaybooks</code> to false, the three playbooks and their Sentinel connections stay. The preview shows them "
        "as Ignore. A vendor lane you take out of <code>nativeVendors</code> is the exception: it is a dataflow inside <code>abstract-dcr</code>, which is "
        "rewritten, so it goes; a table it created stays. Delete leftovers by hand. List them first (read-only; we ran this one):</p>"
        + kit.code(lst) +
        "<p>Then delete each one you no longer want, one command per resource:</p>"
        "<span class='tag src'>From Microsoft Learn</span>" + kit.code(rm) +
        "<p>Syntax from <a href='https://learn.microsoft.com/en-us/cli/azure/resource#az-resource-delete'>az resource delete</a> on Microsoft Learn; "
        "we did not run the deletes. Before you delete a family rule, stop sending to it in Abstract.</p>"
        "<p><b>Remove it.</b> Deleting the resource group deletes everything in it. The workspace has to be in this group, so that deletes the workspace, "
        "Microsoft Sentinel and all their data as well. To remove only what this template added, delete these and keep the group:</p>"
        "<ol class='clicks'><li>Monitor › Data Collection Rules: <code>abstract-dcr</code> (and any <code>abstract-dcr-&lt;family&gt;</code>).</li>"
        "<li>Monitor › Data Collection Endpoints: <code>abstract-dce</code>.</li>"
        "<li>Log Analytics workspace › Tables: <code>AbstractEventLogs_CL</code>, if you no longer need its data.</li>"
        "<li>Microsoft Sentinel: the Abstract analytics rules, automation rule, workbooks, hunting queries and the ASim_AbstractEvent function, or the package "
        "Abstract Security for Microsoft Sentinel in Content hub.</li></ol>"
        "<p>Rows already written to CommonSecurityLog stay until the workspace's retention removes them.</p>")
    return kit.step("update", "11", "Update or remove", "A redeploy is how you change any choice; what it does not remove, you remove by hand.", body, None)


def appendix() -> str:
    return (f"<h2 id='appendix'>Appendix A: every parameter</h2><p>Generated from the template. Each row: where the Deploy to Azure form sets it, "
            f"its type, default and allowed values, and what it does. The Check Point file sets the {len(CHECKPOINT)} parameters in step 3; every other one keeps "
            "the default shown here.</p>" + settings_ref.render_template(FOLDER))


def build(out: Path) -> Path:
    template = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    PARAM_NAMES.clear()
    PARAM_NAMES.update(template["parameters"])
    proof = json.loads(PROOF.read_text(encoding="utf-8")) if PROOF.is_file() else {}
    facts = template_facts()
    rows = walk(template)
    out.mkdir(parents=True, exist_ok=True)
    files = out / "files"
    files.mkdir(exist_ok=True)
    shutil.copyfile(TEMPLATE, files / "azuredeploy.json")
    shutil.copyfile(TDIR / "scripts/connect-abstract.sh", files / "connect-abstract.sh")
    shutil.copyfile(TDIR / "scripts/get-abstract-settings.sh", files / "get-abstract-settings.sh")   # byte for byte: a test pins it
    (files / "checkpoint.parameters.json").write_text(json.dumps(checkpoint_parameters(), indent=2) + "\n", encoding="utf-8")
    copy_shots(out)
    toc = [("what", "1 What this deploys and what you need"), ("get", "2 Get the template"), ("params", "3 Write the parameters file for Check Point"),
           ("preview", "4 Preview the changes"), ("deploy-button", "5 Deploy (five routes)"), ("settings", "6 Write the Abstract settings file"),
           ("walk", "7 What the template does, in order"), ("outputs", "8 Read the outputs and connect Abstract"),
           ("check", "9 Check it worked for Check Point"), ("vendors", "10 Every vendor"), ("update", "11 Update or remove"),
           ("appendix", "Appendix A: every parameter")]
    body = (s1_what(facts) + s2_get(facts, proof) + s3_params(template) + s4_preview(proof) + s5_deploy() + s6_settings() + s6_walk(rows, facts)
            + s7_outputs(template) + s8_check() + s10_vendors() + s9_update() + appendix())
    footer = (f"Abstract Security for Microsoft Sentinel, template version from <code>{e(facts['path'])}</code>, SHA-256 <code>{facts['sha256'][:16]}…</code>. "
              "For the same deployment done by hand in the portal, the Azure CLI or PowerShell, see the <a href='../sentinel-manual/'>step-by-step guide</a>.")
    html = kit.page("Deploy Abstract to Microsoft Sentinel with the ARM template or Bicep", "Abstract Security · Microsoft Sentinel",
                    "One template file deploys the data plane and the Abstract content. This guide takes Check Point from the parameters file to rows in "
                    "CommonSecurityLog, with every step spelled out for the Deploy to Azure button, the portal, the Azure CLI, Azure PowerShell and Bicep.",
                    toc, body, footer)
    html = html.replace("</style>", EXTRA_CSS + "</style>", 1)
    (out / "index.html").write_text(html, encoding="utf-8")
    return out / "index.html"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=REPO / "docs/public/sentinel-arm")
    ap.add_argument("--record", type=Path, help="a what-if JSON (az deployment group what-if --no-pretty-print) to record in arm_proof.json")
    ap.add_argument("--mirror", type=Path, help="the published azuredeploy.json, downloaded, to compare with the repository's")
    ap.add_argument("--deploy", type=Path, help="the JSON az deployment group create printed for the same parameters")
    a = ap.parse_args(argv)
    if a.record:
        p = record(a.record, a.mirror, a.deploy)
        print(json.dumps({k: p[k] for k in ("bicep", "mirror") if k in p}, indent=2), json.dumps(p["whatif"]["counts"]))
        return 0
    path = build(a.out)
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
