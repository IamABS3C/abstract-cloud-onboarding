#!/usr/bin/env python3
"""Generate the Azure portal forms (createUiDefinition.json) of the standalone Sentinel routes from routes.py and fields.py.

  discovery          templates/azure/azure-destination-sentinel-discovery/createUiDefinition.json
  dataplane-own-app  templates/azure/azure-destination-sentinel/createUiDefinition.json
  app-by-script      templates/azure/azure-destination-sentinel-app-by-script/createUiDefinition.json
  content-pack       templates/azure/azure-destination-sentinel-content-pack/createUiDefinition.json
  push-connector     tools/sentinel-ccf/push/createUiDefinition.json, with byte copies for the playbook's downloads

Each form opens Basics with the brand header (apply_brand.brand_document), the route's pitch and, when the route has
advanced settings, a setup-depth switch: "Recommended settings" or "Show every setting". The advanced settings of each
tab sit in a Microsoft.Common.Section that only "Show every setting" shows. Measured in the sandbox 2026-11-11: visible on
a whole step is ignored, and a required control inside a hidden Section does not block Create. Every output is therefore
written if(<shown>, <control>, <the template default>), so the payload is right whatever the portal does with hidden
controls. A parameter whose default no literal reproduces (forceUpdateTag, utcNow()) is not sent, so the template default
applies.

The existing workspace is picked from a live Azure Resource Graph list of the workspaces that run Microsoft Sentinel,
and its region is read from the picked row. The patterns (arg_post, SAFE, blocker, the TagsByResource cut) are the
measured ones from tools/sentinel-solution/form/build_forms.py.

Run: python3 -m tools.sentinel_wizards.forms [--check]   (--check exits 1 when a generated file is stale)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from . import fields as F
from . import model

REPO = model.REPO
BRAND_DIR = REPO / "tools" / "sentinel-solution" / "brand"
PUSH_DIR = REPO / "tools" / "sentinel-ccf" / "push"
PLAYBOOK_FILES = REPO / "tools" / "sentinel_playbook" / "files"
GUIDE_FILES = REPO / "docs" / "public" / "sentinel-guide" / "files"
PUSH_FORM_COPY = "abstract-sentinel-push-connector.form.json"

ROUTE_IDS = ["discovery", "dataplane-own-app", "app-by-script", "content-pack", "push-connector"]

DEPTH = "basics('depth')"
ALL = f"equals({DEPTH}, 'all')"
SECTION = "advanced"


def brand(doc: dict, template: str) -> dict:
    sys.path.insert(0, str(BRAND_DIR))
    import apply_brand
    return apply_brand.brand_document(doc, template=template)


def outputs_path(route_id: str) -> list[Path]:
    r = model.route(route_id)
    if r.template == F.PUSH:
        return [PUSH_DIR / "createUiDefinition.json", PLAYBOOK_FILES / PUSH_FORM_COPY, GUIDE_FILES / PUSH_FORM_COPY]
    return [model.AZURE / r.template / "createUiDefinition.json"]


# ---------------------------------------------------------------------------------------------------- form language
def q(text: str) -> str:
    """A string literal in the form language."""
    return "'" + str(text).replace("'", "''") + "'"


def literal(value) -> str:
    """A template default as a form-language expression."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return {"[resourceGroup().location]": "location()", "[resourceGroup().id]": "resourceGroup().id",
                "[resourceGroup().name]": "resourceGroup().name",
                "[subscription().subscriptionId]": "subscription().subscriptionId"}.get(value, q(value))
    return f"parse({q(json.dumps(value, separators=(',', ':')))})"


NO_LITERAL = {"[utcNow()]"}


def arg_post(query_expr: str) -> dict:
    """One Azure Resource Graph query, scoped to the chosen subscription; rows come back as data[]."""
    return {"method": "POST", "path": "/providers/Microsoft.ResourceGraph/resources?api-version=2022-10-01",
            "body": {"subscriptions": ["[subscription().subscriptionId]"], "query": f"[{query_expr}]",
                     "options": {"resultFormat": "objectArray"}}}


FALLBACK_ROW = '{"location":"","name":"","id":"","resourceGroup":"","subscriptionId":""}'


def SAFE(row: str) -> str:
    # first() of an empty array is null and a member of null stops the form (measured 2026-11-08), so every looked-up row
    # is coalesced to an object that carries the members the form reads.
    return "coalesce(" + row + ", parse('" + FALLBACK_ROW + "'))"


def info(name, text, icon="Info", visible=True):
    return {"name": name, "type": "Microsoft.Common.InfoBox", "visible": visible, "options": {"icon": icon, "text": text}}


def textblock(name, text, visible=True):
    return {"name": name, "type": "Microsoft.Common.TextBlock", "visible": visible, "options": {"text": text}}


def blocker(name, label, message, visible):
    """Stops the form when a pick list came back empty: its dropdown then holds only a placeholder whose value is empty,
    which a required dropdown accepts, so without this the form would send an empty name to the template."""
    return {"name": name, "type": "Microsoft.Common.TextBox", "label": label, "toolTip": message,
            "placeholder": "Nothing to select here. See the message above.",
            "constraints": {"required": True, "validations": [{"isValid": "[equals(1, 2)]", "message": message}]},
            "visible": visible}


def ws_query(rg_only: bool) -> str:
    """Workspaces of the chosen subscription (and resource group when rg_only), each marked when Microsoft Sentinel runs
    on it (its SecurityInsights solution exists), as in the solution form."""
    rg = "and resourceGroup =~ \"', resourceGroup().name, '\" " if rg_only else ""
    return ("concat('resources | where subscriptionId =~ \"', subscription().subscriptionId, '\" and type =~ "
            "\"microsoft.operationalinsights/workspaces\" " + rg + "| project name, location, resourceGroup, subscriptionId, "
            "id = tolower(id) | join kind=leftouter (resources | where type =~ \"microsoft.operationsmanagement/solutions\" "
            "and name startswith \"SecurityInsights(\" | project id = tolower(tostring(properties.workspaceResourceId)), "
            "hasSentinel = 1) on id | extend sentinel = iff(isnotnull(hasSentinel), \"yes\", \"no\") | project name, "
            "location, resourceGroup, subscriptionId, id, sentinel | order by name asc')")


# ---------------------------------------------------------------------------------------------------- presentation
GUID = "^[0-9a-fA-F]{8}-([0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"
# Text-box validations and placeholders, form presentation only. Taken from the forms these replace where they had one.
TEXT_RULES = {
    "customTableName": ("^[A-Za-z][A-Za-z0-9_]{0,43}_CL$",
                        "Letters, digits and underscores, starting with a letter and ending in _CL."),
    "dataCollectionEndpointName": ("^[A-Za-z0-9][A-Za-z0-9-_.]{2,43}[A-Za-z0-9]$",
                                   "3 to 44 letters, digits, hyphens, underscores and periods."),
    "dataCollectionRuleName": ("^[A-Za-z0-9][A-Za-z0-9-_.]{2,63}[A-Za-z0-9]$",
                               "3 to 64 letters, digits, hyphens, underscores and periods."),
    "tableColumns": ("^\\s*\\[[\\s\\S]*\\]\\s*$", "A JSON array of columns, or [] for the generated schema."),
    "principalId": ("^$|" + GUID, "A GUID (the service principal's Object ID), or empty to grant the role later."),
    "managedIdentityResourceId": ("^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/Microsoft.ManagedIdentity/"
                                  "userAssignedIdentities/[^/]+$",
                                  "The full resource ID of a user-assigned managed identity."),
    "appDisplayName": ("^.{1,120}$", "1 to 120 characters."),
    "keyVaultName": ("^$|^[a-z][a-z0-9-]{1,22}[a-z0-9]$",
                     "3 to 24 lowercase letters, digits and hyphens, starting with a letter, or empty to generate one."),
    "existingKeyVaultResourceId": ("^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/Microsoft\\.KeyVault/vaults/[^/]+$",
                                   "The full resource ID of an existing Key Vault."),
    "secretName": ("^[A-Za-z0-9-]{1,127}$", "1 to 127 letters, digits and hyphens."),
    "secretReaderObjectId": ("^$|" + GUID, "A GUID (the user's or group's Object ID), or empty."),
    "azCliVersion": ("^[0-9]+\\.[0-9]+\\.[0-9]+$", "A version such as 2.60.0."),
    "abstractBaseUrl": ("^https://[A-Za-z0-9.-]+(:[0-9]+)?$", "An https:// URL with no path or trailing slash."),
    "abstractVendorAccountId": ("^$|^[^\\s'\"]+$", "No spaces or quotes, or empty to set it later."),
    "keyVaultSecretUri": ("^$|^https://[A-Za-z0-9.-]+/secrets/[A-Za-z0-9-]+(/[A-Za-z0-9]+)?$",
                          "A Key Vault secret URI such as https://<vault>.vault.azure.net/secrets/<name>, or empty."),
    "customTableName@" + F.CONTENT_PACK: ("^[A-Za-z][A-Za-z0-9_]{0,43}_CL$",
                                          "Letters, digits and underscores, starting with a letter and ending in _CL."),
    "lakeTableName": ("^$|^[A-Za-z][A-Za-z0-9_]{0,40}_CL$", "A table name ending in _CL, such as AbstractLake_CL, or empty."),
    "lakeCategories": ("^$|^[A-Za-z_]+( *, *[A-Za-z_]+)*$", "Category names separated by commas, or empty."),
    "storageAccountName": ("^$|^[a-z0-9]{3,24}$", "3 to 24 lowercase letters and digits, or empty to generate one."),
    "scriptRetention": ("^P(1D|T([1-9]|1[0-9]|2[0-6])H)$", "An ISO 8601 duration from PT1H to PT26H, or P1D."),
}
PLACEHOLDER = {"principalId": "00000000-0000-0000-0000-000000000000",
               "secretReaderObjectId": "00000000-0000-0000-0000-000000000000",
               "managedIdentityResourceId": "/subscriptions/.../resourceGroups/.../providers/Microsoft.ManagedIdentity/"
                                            "userAssignedIdentities/abstract-deployer",
               "existingKeyVaultResourceId": "/subscriptions/.../resourceGroups/.../providers/Microsoft.KeyVault/vaults/...",
               "keyVaultName": "Leave empty to generate abskv-<suffix>", "storageAccountName": "Leave empty to generate one",
               "lakeTableName": "AbstractLake_CL", "lakeCategories": "network, dns",
               "abstractVendorAccountId": "Leave empty to set it later",
               "keyVaultSecretUri": "https://<vault>.vault.azure.net/secrets/abstract-api-key"}


def _days(values, zero_label=None):
    out = []
    for d in values:
        if d == 0 and zero_label:
            out.append({"label": zero_label, "value": 0})
            continue
        years = f" ({d // 365} year{'s' if d // 365 > 1 else ''})" if d >= 365 and d % 365 == 0 else ""
        out.append({"label": f"{d} days{years}", "value": d})
    return out


# Ints the template bounds but does not enumerate, shown as a pick list of presets inside its bounds (the forms these
# replace did the same). Every other bounded int is a slider.
INT_CHOICES = {
    "customTableRetentionDays": [{"label": "Keep the table's current retention", "value": 0}, {"label": "30 days", "value": 30},
                                 {"label": "90 days", "value": 90}, {"label": "180 days", "value": 180},
                                 {"label": "1 year", "value": 365}, {"label": "2 years", "value": 730},
                                 {"label": "7 years", "value": 2556}, {"label": "12 years", "value": 4383}],
    "lakeRetentionDays": _days([30, 90, 180, 365, 730, 1095, 1825, 2555, 3650, 4383]),
    "lookbackHours": [{"label": f"{h} hours" if h < 48 else f"{h // 24} days", "value": h} for h in (1, 4, 12, 24, 48, 72, 168)],
}

# Extra visibility the form adds beyond showIf (the builder shows these fields always; the help says when they apply).
KV_ON = "not(equals({keyVaultMode}, 'None'))"
FORM_SHOW = {F.APP_BY_SCRIPT: {"secretName": KV_ON, "secretReaderObjectId": KV_ON, "secretValidityYears": KV_ON,
                               "forceSecretRotation": KV_ON}}
# Parameters the form sends as a fixed value without showing them (the forms these replace did the same).
FORM_CONSTANTS = {F.DATAPLANE: {"principalType": "ServicePrincipal"}}
# A hidden field whose fallback is another output rather than the template default, to send what the replaced forms sent:
# enableSentinel false for an existing workspace (main.bicep: "the portal sends enableSentinel=false for it").
FORM_FALLBACK = {"enableSentinel": "{createWorkspace}"}
# Resource types the TagsByResource controls offer.
TAG_TYPES = {"tagsByResource": ["Microsoft.OperationalInsights/workspaces", "Microsoft.Insights/dataCollectionEndpoints",
                                "Microsoft.Insights/dataCollectionRules"],
             "tags": ["Microsoft.Storage/storageAccounts"]}

# Information shown on a step, by template and step id.
STEP_INFO = {
    (F.DATAPLANE, "ingestion"): [info(
        "ingestionInfo",
        "Abstract sends every event to one Data Collection Rule through one Data Collection Endpoint, into the Abstract "
        "table. The table has one column per top-level key of the Abstract Common Schema event, which is how the Abstract "
        "Azure Sentinel Destination sends it. The log stream name you enter in Abstract is Custom-<table name>.")],
    (F.APP_BY_SCRIPT, "ingestion"): "same",
    (F.DATAPLANE, "asim"): [info(
        "asimImpact",
        "ASIM tables are off by default. When on, every ASIM analytics rule, hunting query and workbook already running "
        "in this workspace also reads Abstract data: expect new alerts, duplicate events where Microsoft's own connector "
        "collects the same vendor, and a second billed copy of each mapped event unless you store ASIM events once. Turn "
        "it on in a staging workspace first, or one schema at a time.", icon="Warning")],
    (F.APP_BY_SCRIPT, "asim"): [info(
        "asimImpact",
        "ASIM tables are off by default. When on, every ASIM analytics rule, hunting query and workbook already running "
        "in this workspace also reads Abstract data: expect new alerts, duplicate events where Microsoft's own connector "
        "collects the same vendor, and a second billed copy of each mapped event. Turn it on in a staging workspace "
        "first, or one schema at a time.", icon="Warning")],
    (F.DATAPLANE, "access"): [info(
        "authInfo",
        "Abstract authenticates to Azure Monitor with an Entra app registration. ARM cannot create app registrations, so "
        "create the app and its client secret first. Enter the app's service principal Object ID below and the "
        "deployment grants it Monitoring Metrics Publisher on the Data Collection Rule. The client ID, client secret and "
        "tenant ID go into the Abstract destination, not here.")],
    (F.APP_BY_SCRIPT, "appreg"): [info(
        "appRegInfo",
        "The user-assigned identity you supply runs the provisioning script; it is separate from Abstract's runtime app. "
        "Before the deployment, a Global Administrator must grant it Microsoft Graph Application.ReadWrite.All "
        "(AppRoleAssignment.ReadWrite.All is not needed) with admin consent, once per tenant. With no Key Vault, no "
        "secret is created; create one in Entra after the deployment and copy its value once.", icon="Warning")],
    (F.CONTENT_PACK, "workspace"): [
        textblock("contentText",
                  "Installs the Abstract Security data connector tiles, the ASim_AbstractEvent parser, two analytics rules "
                  "and three automation rules (all installed disabled), three hunting queries, the Pipeline Overview and "
                  "Value & ROI workbooks, and three playbooks. Your own rules, workbooks and playbooks are not touched."),
        info("ingestionText",
             "This template installs content only. Deploy the Abstract data plane (Data Collection Endpoint, Data "
             "Collection Rule and AbstractEventLogs_CL) separately with the Sentinel destination template; the connector "
             "tile and workbooks read what it creates.")],
    (F.CONTENT_PACK, "automation"): [info(
        "autoInfo",
        "The API key itself is never entered in this form and never stored in the template. Store it as a secret in "
        "Azure Key Vault, give the secret's URI here, and grant each playbook's managed identity Key Vault Secrets User "
        "on it and Microsoft Sentinel Responder on the workspace. With the URI empty the playbooks install but fail until "
        "it is set. After the install, authorize each playbook's Microsoft Sentinel API connection.")],
}
STEP_INFO[(F.APP_BY_SCRIPT, "ingestion")] = STEP_INFO[(F.DATAPLANE, "ingestion")]

DISCOVERY_INFO = info(
    "readOnly",
    "Discovery is read-only. It changes no setting, table, rule or data in the workspace. It creates a managed identity "
    "with read-only roles, a storage account for the report and two deployment scripts, and the run takes 5 to 15 "
    "minutes. With Send a copy to Abstract off, nothing leaves your tenant.")


def push_info() -> dict:
    from tools.sentinel_playbook.views.automate import PUSH_LIMITS
    text = " ".join(f"{k}. {v}" for k, v in PUSH_LIMITS)
    return info("pushLimits", "Before you choose it. " + text, icon="Warning")


PUSH_NEXT = info(
    "pushNext",
    "This installs the connector, its content and the lake table into the workspace. It sends nothing and creates no app. "
    "Then open Microsoft Sentinel > Data connectors > Abstract Security (Push, one-click lanes) > Open connector page, "
    "and select Deploy there.")


# ---------------------------------------------------------------------------------------------------- the generator
class Form:
    def __init__(self, route: model.Route):
        self.r = route
        self.t = route.template
        self.params = model.arm(self.t)["parameters"]
        self.has_advanced = any(f.advanced for f in route.fields.values())
        self.out: dict[str, str] = {}          # param -> output expression (without brackets)
        self.claimed: set[str] = set()         # params a workspace widget sets

    # ------------------------------------------------------------------ helpers
    def raw_default(self, name):
        return self.params[name].get("defaultValue")

    def ref(self, name: str) -> str:
        """The value a parameter will have, as an expression: its output (shown or defaulted)."""
        return self.out[name]

    def cond(self, f: model.Field, with_depth=True) -> str | None:
        parts = []
        if with_depth and f.advanced and self.has_advanced:
            parts.append(ALL)
        parts += self.show_parts(f)
        if not parts:
            return None
        return parts[0] if len(parts) == 1 else f"and({', '.join(parts)})"

    def show_parts(self, f: model.Field) -> list[str]:
        parts = []
        for k, v in f.show_if.items():
            parts.append(self.ref(k) if v is True else f"not({self.ref(k)})" if v is False else f"equals({self.ref(k)}, {literal(v)})")
        extra = FORM_SHOW.get(self.t, {}).get(f.name)
        if extra:
            parts.append(extra.format(**{k: self.ref(k) for k in self.r.fields if "{" + k + "}" in extra}))
        return parts

    def visible(self, f: model.Field):
        parts = self.show_parts(f)
        return True if not parts else "[" + (parts[0] if len(parts) == 1 else f"and({', '.join(parts)})") + "]"

    # ------------------------------------------------------------------ controls
    def control(self, f: model.Field, path: str) -> tuple[dict, str]:
        """(element, expression of its value when shown)."""
        n, tip, label = f.name, f.tooltip(), f.label
        default = self.raw_default(n)
        el = {"name": n, "label": label, "toolTip": tip, "visible": self.visible(f)}
        if f.type == "bool":
            el.update(type="Microsoft.Common.CheckBox", defaultValue=bool(default))
            return el, path
        if f.secret:
            regex, msg = ("^$|^https://.+$", "An https:// URL.")
            el.update(type="Microsoft.Common.PasswordBox", label={"password": label, "confirmPassword": f"Confirm {label[0].lower()}{label[1:]}"},
                      constraints={"required": True, "regex": regex, "validationMessage": msg}, options={"hideConfirmation": False})
            return el, f"coalesce({path}, '')"
        if f.allowed is not None and f.type in ("string", "int"):
            items = [{"label": a["label"], "value": a["value"]} for a in f.allowed]
            dl = next((a["label"] for a in f.allowed if a["value"] == default), None)
            if len(items) <= 3 and f.type == "string":
                el.update(type="Microsoft.Common.OptionsGroup", constraints={"required": True, "allowedValues": items})
            else:
                el.update(type="Microsoft.Common.DropDown", constraints={"required": True, "allowedValues": items})
            if dl is not None:
                el["defaultValue"] = dl
            return el, path
        if f.type == "int":
            if n in INT_CHOICES:
                items = INT_CHOICES[n]
                el.update(type="Microsoft.Common.DropDown", constraints={"required": True, "allowedValues": items},
                          defaultValue=next(i["label"] for i in items if i["value"] == default))
                return el, f"coalesce({path}, {literal(default)})"
            el.update(type="Microsoft.Common.Slider", min=f.min, max=f.max, defaultValue=default, showStepMarkers=False)
            return el, f"coalesce({path}, {literal(default)})"
        if f.type == "array" and f.allowed is not None:
            items = [{"label": a["label"], "value": a["value"]} for a in f.allowed]
            el.update(type="Microsoft.Common.DropDown", multiselect=True, selectAll=True,
                      defaultValue=[a["value"] for a in f.allowed] if default == ["*"] else list(default or []),
                      constraints={"required": False, "allowedValues": items})
            return el, f"coalesce({path}, parse('[]'))"
        if f.type == "object":
            el.pop("label")
            el.update(type="Microsoft.Common.TagsByResource", resources=TAG_TYPES[n])
            return el, path
        # strings and the free-text arrays
        regex, msg = TEXT_RULES.get(f"{n}@{self.t}", TEXT_RULES.get(n, (None, None)))
        if regex is None:
            raise model.RouteError(f"{self.t}: text field {n} has no validation in forms.TEXT_RULES")
        dv = default if isinstance(default, str) and not default.startswith("[") else ""
        if n == "tableColumns":
            dv = json.dumps(default or [])
        # A text field whose template default is not empty cannot be sent empty: required, as in the forms these replace.
        required = bool(f.required) or (isinstance(default, str) and default != "" and not default.startswith("["))
        el.update(type="Microsoft.Common.TextBox", defaultValue=dv,
                  constraints={"required": required, "validations": [{"regex": regex, "message": msg}]})
        if n in PLACEHOLDER:
            el["placeholder"] = PLACEHOLDER[n]
        if n == "tableColumns":
            el["multiLine"] = True
            return el, f"if(empty(coalesce({path}, '')), '[]', {path})"     # parse('') stops the form (measured)
        return el, f"coalesce({path}, '')"

    def output_for(self, f: model.Field, value: str) -> str | None:
        raw = self.raw_default(f.name)
        if str(raw) in NO_LITERAL:
            return None
        c = self.cond(f)
        n = f.name
        if n == "tableColumns":       # parse() stays outside if(): if() evaluates both branches (measured)
            return f"parse(if({c}, {value}, '[]'))" if c else f"parse({value})"
        if n == "lakeCategories":
            arr = f"filter(split(replace({value}, ' ', ''), ','), (x) => not(empty(x)))"
            return f"if({c}, {arr}, parse('[]'))" if c else arr
        if n == "tags":
            return self.tags_output(value, c)
        fallback = FORM_FALLBACK.get(n)
        fallback = fallback.format(**{k: self.ref(k) for k in self.r.fields if "{" + k + "}" in fallback}) if fallback else literal(raw)
        return f"if({c}, {value}, {fallback})" if c else value

    def tags_output(self, value: str, c: str | None) -> str:
        # TagsByResource outputs {"<type>": {tags}}. Bracket indexing is not in the form language and parse('') stops the
        # form, so the one object is cut out of the JSON text with parse() outside the if() (solution form, measured).
        rtype = TAG_TYPES["tags"][0]
        prefix = '{"' + rtype + '":'
        safe = f"coalesce({value}, parse('{{\"_\":\"\"}}'))"
        text = f"string({safe})"
        has = f"contains({safe}, {q(rtype)})" + (f", {c}" if c else "")
        has = f"and({has})" if c else has
        return f"parse(if({has}, substring({text}, {len(prefix)}, sub(length({text}), {len(prefix) + 1})), '{{}}'))"

    # ------------------------------------------------------------------ workspace widgets
    def ws_rg(self, step: str) -> list:
        """createWorkspace + workspaceName + existingWorkspaceLocation: new, or an existing workspace in this resource group
        that runs Microsoft Sentinel (the data plane templates)."""
        s = f"steps('{step}')"
        rows = f"coalesce({s}.wsApi.data, parse('[]'))"
        sentinel = f"filter({rows}, (w) => equals(w.sentinel, 'yes'))"
        is_new = f"equals({s}.workspaceMode, 'new')"
        row = SAFE(f"first(filter({sentinel}, (w) => equals(toLower(w.name), toLower(coalesce({s}.workspaceExisting, '')))))")
        cw, wn = self.r.fields["createWorkspace"], self.r.fields["workspaceName"]
        items = (f"[if(empty({sentinel}), parse('[{{\"label\":\"No workspace in this resource group runs Microsoft Sentinel\","
                 f"\"value\":\"\"}}]'), map({sentinel}, (w) => parse(concat('{{\"label\":\"', w.name, '\",\"description\":\"', "
                 f"w.location, ', Microsoft Sentinel on\",\"value\":\"', w.name, '\"}}'))))]")
        els = [
            {"name": "wsApi", "type": "Microsoft.Solutions.ArmApiControl", "request": arg_post(ws_query(True))},
            {"name": "workspaceMode", "type": "Microsoft.Common.OptionsGroup", "label": cw.label, "toolTip": cw.tooltip(),
             "defaultValue": "Create new", "visible": True,
             "constraints": {"required": True, "allowedValues": [{"label": "Create new", "value": "new"},
                                                                 {"label": "Use existing", "value": "existing"}]}},
            {"name": "workspaceNameNew", "type": "Microsoft.Common.TextBox", "label": "New workspace name",
             "toolTip": wn.tooltip(), "placeholder": "Leave empty to generate abstract-sentinel-<suffix>", "visible": f"[{is_new}]",
             "constraints": {"required": False, "validations": [
                 {"regex": "^$|^[A-Za-z0-9][A-Za-z0-9-]{2,61}[A-Za-z0-9]$",
                  "message": "4 to 63 letters, digits and hyphens, starting and ending with a letter or digit."},
                 {"isValid": f"[or(empty({s}.workspaceNameNew), empty(filter({rows}, (w) => equals(toLower(w.name), "
                             f"toLower({s}.workspaceNameNew)))))]",
                  "message": "A workspace with this name is already in this resource group. Choose Use existing instead, "
                             "or pick another name."}]}},
            {"name": "workspaceExisting", "type": "Microsoft.Common.DropDown", "label": "Existing Microsoft Sentinel workspace",
             "toolTip": wn.tooltip() + " The list shows the workspaces in this resource group that run Microsoft Sentinel, "
                                       "read live from Azure Resource Graph.",
             "multiLine": True, "filter": True, "filterPlaceholder": "Filter by name", "visible": f"[not({is_new})]",
             "constraints": {"required": True, "allowedValues": items}},
            info("noSentinel", "No workspace in this resource group runs Microsoft Sentinel. Choose Create new, or start again "
                               "with the resource group that holds your Microsoft Sentinel workspace.", icon="Warning",
                 visible=f"[and(not({is_new}), empty({sentinel}))]"),
            blocker("noWorkspaceBlock", "Workspace required",
                    "No workspace in this resource group runs Microsoft Sentinel. Choose Create new, or start again with "
                    "the resource group that holds it.", f"[and(not({is_new}), empty({sentinel}))]"),
            info("existingRegion", f"[concat('Region of ', coalesce({s}.workspaceExisting, ''), ': ', "
                                   f"coalesce({row}.location, 'unknown'), '. The Data Collection Endpoint and Rule are "
                                   f"created in this region, whatever region is selected on Basics.')]",
                 visible=f"[and(not({is_new}), not(empty(coalesce({s}.workspaceExisting, ''))))]"),
        ]
        self.out["createWorkspace"] = is_new
        self.out["workspaceName"] = f"if({is_new}, coalesce({s}.workspaceNameNew, ''), coalesce({s}.workspaceExisting, ''))"
        self.out["existingWorkspaceLocation"] = f"if({is_new}, '', coalesce({row}.location, ''))"
        self.claimed |= {"createWorkspace", "workspaceName", "existingWorkspaceLocation"}
        return els

    def ws_pick(self, step: str, name_param: str, region_param: str, what: str) -> list:
        """A workspace in this resource group that runs Microsoft Sentinel, and its region from the row (content, push)."""
        s = f"steps('{step}')"
        rows = f"coalesce({s}.wsApi.data, parse('[]'))"
        sentinel = f"filter({rows}, (w) => equals(w.sentinel, 'yes'))"
        row = SAFE(f"first(filter({sentinel}, (w) => equals(toLower(w.name), toLower(coalesce({s}.{name_param}, '')))))")
        f = self.r.fields[name_param]
        items = (f"[if(empty({sentinel}), parse('[{{\"label\":\"No workspace in this resource group runs Microsoft Sentinel\","
                 f"\"value\":\"\"}}]'), map({sentinel}, (w) => parse(concat('{{\"label\":\"', w.name, '\",\"description\":\"', "
                 f"w.location, ', Microsoft Sentinel on\",\"value\":\"', w.name, '\"}}'))))]")
        msg = (f"No workspace in this resource group runs Microsoft Sentinel. {what} Start again with the resource group "
               "that holds your Microsoft Sentinel workspace.")
        els = [
            {"name": "wsApi", "type": "Microsoft.Solutions.ArmApiControl", "request": arg_post(ws_query(True))},
            {"name": name_param, "type": "Microsoft.Common.DropDown", "label": f.label,
             "toolTip": f.tooltip() + " The list is read live from Azure Resource Graph.", "multiLine": True,
             "filter": True, "filterPlaceholder": "Filter by name", "visible": True,
             "constraints": {"required": True, "allowedValues": items}},
            info("noSentinel", msg, icon="Warning", visible=f"[empty({sentinel})]"),
            blocker("noWorkspaceBlock", "Workspace required", msg, f"[empty({sentinel})]"),
            info("workspaceRegion", f"[concat('Region of ', coalesce({s}.{name_param}, ''), ': ', coalesce({row}.location, "
                                    f"'unknown'), '. Everything this deployment creates under the workspace uses this region.')]",
                 visible=f"[not(empty(coalesce({s}.{name_param}, '')))]"),
        ]
        self.out[name_param] = f"coalesce({s}.{name_param}, '')"
        self.out[region_param] = f"coalesce({row}.location, location())"
        self.claimed |= {name_param, region_param}
        return els

    def ws_any(self, step: str) -> list:
        """workspaceName + workspaceResourceGroup + workspaceSubscriptionId: any workspace that runs Microsoft Sentinel in
        the chosen subscription, in any resource group, or typed by hand for another subscription (discovery)."""
        s = f"steps('{step}')"
        rows = f"coalesce({s}.wsApi.data, parse('[]'))"
        sentinel = f"filter({rows}, (w) => equals(w.sentinel, 'yes'))"
        pick = f"equals({s}.workspaceMode, 'pick')"
        row = SAFE(f"first(filter({sentinel}, (w) => equals(w.id, coalesce({s}.workspacePicked, ''))))")
        wn, rg, sub = (self.r.fields[n] for n in ("workspaceName", "workspaceResourceGroup", "workspaceSubscriptionId"))
        items = (f"[if(empty({sentinel}), parse('[{{\"label\":\"No workspace in this subscription runs Microsoft Sentinel\","
                 f"\"value\":\"\"}}]'), map({sentinel}, (w) => parse(concat('{{\"label\":\"', w.name, '\",\"description\":\"', "
                 f"'resource group ', w.resourceGroup, ', ', w.location, '\",\"value\":\"', w.id, '\"}}'))))]")
        els = [
            {"name": "wsApi", "type": "Microsoft.Solutions.ArmApiControl", "request": arg_post(ws_query(False))},
            {"name": "workspaceMode", "type": "Microsoft.Common.OptionsGroup", "label": "How to choose the workspace",
             "toolTip": "Pick lists every workspace that runs Microsoft Sentinel in the subscription chosen on Basics, in "
                        "any resource group, read live from Azure Resource Graph. Type it in for a workspace in another "
                        "subscription. The discovery identity gets read-only roles on the workspace's resource group, so "
                        "you need the rights to assign roles there.",
             "defaultValue": "Pick from this subscription", "visible": True,
             "constraints": {"required": True, "allowedValues": [{"label": "Pick from this subscription", "value": "pick"},
                                                                 {"label": "Type it in", "value": "manual"}]}},
            {"name": "workspacePicked", "type": "Microsoft.Common.DropDown", "label": wn.label,
             "toolTip": wn.tooltip(), "multiLine": True, "filter": True, "filterPlaceholder": "Filter by name",
             "visible": f"[{pick}]", "constraints": {"required": True, "allowedValues": items}},
            info("noSentinel", "No workspace in this subscription runs Microsoft Sentinel. Choose another subscription on "
                               "Basics, or type the workspace in.", icon="Warning",
                 visible=f"[and({pick}, empty({sentinel}))]"),
            blocker("noWorkspaceBlock", "Workspace required",
                    "No workspace in this subscription runs Microsoft Sentinel. Type it in, or choose another subscription.",
                    f"[and({pick}, empty({sentinel}))]"),
            info("pickedWhere", f"[concat('Workspace ', {row}.name, ' in resource group ', {row}.resourceGroup, ', region ', "
                                f"{row}.location, '. It is only read.')]",
                 visible=f"[and({pick}, not(empty(coalesce({s}.workspacePicked, ''))))]"),
            {"name": "workspaceNameManual", "type": "Microsoft.Common.TextBox", "label": wn.label, "toolTip": wn.tooltip(),
             "visible": f"[not({pick})]",
             "constraints": {"required": True, "validations": [
                 {"regex": "^[A-Za-z0-9][A-Za-z0-9-]{2,61}[A-Za-z0-9]$", "message": "4 to 63 letters, digits and hyphens."}]}},
            {"name": "workspaceResourceGroupManual", "type": "Microsoft.Common.TextBox", "label": rg.label,
             "toolTip": rg.tooltip(), "visible": f"[not({pick})]",
             "constraints": {"required": True, "validations": [
                 {"regex": "^[-\\w\\._\\(\\)]{1,90}$", "message": "A resource group name, 1 to 90 characters."}]}},
            {"name": "workspaceSubscriptionManual", "type": "Microsoft.Common.TextBox", "label": sub.label,
             "toolTip": sub.tooltip(), "visible": f"[not({pick})]",
             "constraints": {"required": True, "validations": [{"regex": GUID, "message": "A subscription ID (a GUID)."}]}},
        ]
        self.out["workspaceName"] = f"if({pick}, {row}.name, coalesce({s}.workspaceNameManual, ''))"
        self.out["workspaceResourceGroup"] = f"if({pick}, {row}.resourceGroup, coalesce({s}.workspaceResourceGroupManual, ''))"
        self.out["workspaceSubscriptionId"] = f"if({pick}, {row}.subscriptionId, coalesce({s}.workspaceSubscriptionManual, ''))"
        self.claimed |= {"workspaceName", "workspaceResourceGroup", "workspaceSubscriptionId"}
        return els

    def widget(self, step: str) -> list:
        f = self.r.fields
        if self.t == F.DISCOVERY and "workspaceResourceGroup" in f:
            return self.ws_any(step)
        if "createWorkspace" in f:
            return self.ws_rg(step)
        if self.t == F.CONTENT_PACK and "workspace" in f:
            return self.ws_pick(step, "workspace", "workspaceLocation", "The content needs a workspace that already runs it.")
        if self.t == F.PUSH and "workspace" in f:
            return self.ws_pick(step, "workspace", "workspace-location", "The connector needs a workspace that already runs it.")
        return []

    # ------------------------------------------------------------------ assembly
    def build(self) -> dict:
        r = self.r
        steps, todo, paths = [], [], {}
        for st in r.steps:
            elements = self.widget(st.id) if st.id == "workspace" else []
            elements += [dict(e) for e in (STEP_INFO.get((self.t, st.id)) or [])]
            steps.append({"name": st.id, "label": st.label, "elements": elements})
            for name in st.fields:
                if name in self.claimed or name == "location" or str(self.raw_default(name)) in NO_LITERAL:
                    continue       # set by a widget, by Basics (region), or left to a default no literal reproduces
                f = r.fields[name]
                inside = f.advanced and self.has_advanced
                paths[name] = f"steps('{st.id}').{SECTION}.{name}" if inside else f"steps('{st.id}').{name}"
                todo.append(f)
        # An output can read another field's output (showIf), so controls are built in dependency order.
        built = {}
        for f in self._order(todo):
            el, value = self.control(f, paths[f.name])
            built[f.name] = el
            out = self.output_for(f, value)
            if out is not None:
                self.out[f.name] = out
        for st, rst in zip(steps, r.steps):
            names = [n for n in rst.fields if n in built]
            plain = [built[n] for n in names if not (r.fields[n].advanced and self.has_advanced)]
            adv = [built[n] for n in names if r.fields[n].advanced and self.has_advanced]
            st["elements"] += plain
            if adv:
                if not plain and not [e for e in st["elements"] if e["type"] != "Microsoft.Solutions.ArmApiControl"]:
                    st["elements"].append(textblock("defaultsNote", "Every setting on this tab keeps its default. Choose "
                                                    "Show every setting on Basics to change them.", visible=f"[not({ALL})]"))
                st["elements"].append({"name": SECTION, "type": "Microsoft.Common.Section", "label": "More settings",
                                       "elements": adv, "visible": f"[{ALL}]"})
        return self._document(steps)

    def _order(self, fs: list) -> list:
        done, out, todo = set(self.out), [], list(fs)
        while todo:
            progressed = False
            for f in list(todo):
                deps = set(f.show_if) | {k for k in self.r.fields if "{" + k + "}" in FORM_SHOW.get(self.t, {}).get(f.name, "")
                                         + FORM_FALLBACK.get(f.name, "")}
                if deps <= done:
                    out.append(f)
                    done.add(f.name)
                    todo.remove(f)
                    progressed = True
            if not progressed:
                raise model.RouteError(f"{self.r.id}: circular showIf among {[f.name for f in todo]}")
        return out

    def _document(self, steps: list) -> dict:
        r, t = self.r, self.t
        basics = [textblock("pitch", r.pitch)]
        if t == F.DISCOVERY:
            basics.append(DISCOVERY_INFO)
        if t == F.PUSH:
            basics += [push_info(), PUSH_NEXT]
        if self.has_advanced:
            basics.append({"name": "depth", "type": "Microsoft.Common.OptionsGroup", "label": "Setup depth",
                           "toolTip": "Recommended settings shows only what most deployments set and keeps every other "
                                      "setting at its default. Show every setting adds a More settings section to each "
                                      "tab. Hidden settings are sent with their defaults, so either choice deploys.",
                           "defaultValue": "Recommended settings", "visible": True,
                           "constraints": {"required": True, "allowedValues": [
                               {"label": "Recommended settings", "value": "recommended"},
                               {"label": "Show every setting", "value": "all"}]}})
        outputs = {}
        if "location" in self.params:
            outputs["location"] = "[location()]"
        for name in self.r.fields:
            if name in self.out:
                outputs[name] = f"[{self.out[name]}]"
        for name, value in FORM_CONSTANTS.get(t, {}).items():
            outputs[name] = value
        basics_cfg = {"description": r.pitch}
        if t in (F.CONTENT_PACK, F.PUSH):
            basics_cfg["location"] = {"visible": False}      # the workspace's region is read from the picked workspace
        else:
            basics_cfg["location"] = {"label": "Region", "toolTip": model.make_field(t, "location", self.params["location"]).tooltip()}
        return {
            "$schema": "https://schema.management.azure.com/schemas/0.1.2-preview/CreateUIDefinition.MultiVm.json#",
            "handler": "Microsoft.Azure.CreateUIDef",
            "version": "0.1.2-preview",
            "parameters": {
                "config": {"isWizard": t in (F.DATAPLANE, F.APP_BY_SCRIPT), "basics": basics_cfg},
                "basics": basics,
                "steps": steps,
                "outputs": outputs,
            },
        }


def brand_id(route: model.Route) -> str:
    return route.template


def render(route_id: str) -> str:
    r = model.route(route_id)
    doc = Form(r).build()
    return json.dumps(brand(doc, brand_id(r)), indent=2, ensure_ascii=False) + "\n"


def main(check: bool = False) -> int:
    stale = 0
    for rid in ROUTE_IDS:
        text = render(rid)
        for path in outputs_path(rid):
            if check:
                if not path.is_file() or path.read_text(encoding="utf-8") != text:
                    print(f"stale: {path.relative_to(REPO)}")
                    stale += 1
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            print(f"wrote {path.relative_to(REPO)} ({len(text)} bytes)")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv))
