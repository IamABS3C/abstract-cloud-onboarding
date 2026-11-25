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

Where a parameter names something that may already exist, the form offers it as a choice instead of a typed value
(PICKERS): the Data Collection Endpoint and Rule as new-or-existing with live lists and the solution's collision checks,
the Abstract app and the secret reader through Microsoft.Common.ServicePrincipalSelector, the provisioning identity and
an existing Key Vault through Microsoft.Solutions.ResourceSelector, the lake categories as a multi-select with an "other"
box, and the discovery storage account name checked with Microsoft.Storage checkNameAvailability (the template always
creates the account, so there is no "existing" choice). Every picker keeps a typed fallback, and every value a picker
sends goes to the same template parameter the builder shows as a plain input.

Run: python3 -m tools.sentinel_wizards.forms [--check]   (--check exits 1 when a generated file is stale)
"""
from __future__ import annotations

import json
import re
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
        return "bool('true')" if value else "bool('false')"     # as the solution form writes them (build_forms._literal)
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


def api_get(name: str, path_expr: str) -> dict:
    return {"name": name, "type": "Microsoft.Solutions.ArmApiControl", "request": {"method": "GET", "path": f"[{path_expr}]"}}


# A path that always answers 200 (build_forms.NOOP_GET). Its value[] is the operations list, not empty, so every list read
# through an api_get that can fall back to it gates its rows on the same condition.
NOOP_GET = "'/providers/Microsoft.OperationalInsights/operations?api-version=2022-10-01'"


FALLBACK_ROW = '{"location":"","name":"","id":"","resourceGroup":"","subscriptionId":""}'


def SAFE(row: str, fallback: str = FALLBACK_ROW) -> str:
    # first() of an empty array is null and a member of null stops the form (measured 2026-11-08), so every looked-up row
    # is coalesced to an object that carries the members the form reads.
    return "coalesce(" + row + ", parse('" + fallback + "'))"


DC_FALLBACK_ROW = '{"location":"","name":"","isAbstract":"no","flows":0}'


def info(name, text, icon="Info", visible=True):
    return {"name": name, "type": "Microsoft.Common.InfoBox", "visible": visible, "options": {"icon": icon, "text": text}}


def textblock(name, text, visible=True):
    return {"name": name, "type": "Microsoft.Common.TextBlock", "visible": visible, "options": {"text": text}}


def blocker(name, label, message, visible, placeholder="Nothing to select here. See the message above."):
    """Stops the form when a pick list came back empty: its dropdown then holds only a placeholder whose value is empty,
    which a required dropdown accepts, so without this the form would send an empty name to the template. Also used
    while a ResourceSelector holds no selection: the element documents no constraints, so it cannot be made required."""
    return {"name": name, "type": "Microsoft.Common.TextBox", "label": label, "toolTip": message,
            "placeholder": placeholder,
            "constraints": {"required": True, "validations": [{"isValid": "[equals(1, 2)]", "message": message}]},
            "visible": visible}


def ctip(name: str) -> str:
    """The tooltip of a form-only control (fields.CONTROLS), in the HELP format: help, Find it, Example, Default."""
    e = F.CONTROLS[name]
    parts = [e["help"].rstrip()]
    for key, value in (("Find it", e.get("find_it")), ("Example", e.get("example")), ("Default", e.get("default"))):
        if value not in (None, ""):
            text = str(value).rstrip()
            parts.append(f"{key}: {text}" + ("" if text.endswith(".") else "."))
    return " ".join(parts)


def clabel(name: str) -> str:
    return F.CONTROLS[name]["label"]


def options(name: str, items: list[tuple[str, str]], visible) -> dict:
    """An OptionsGroup whose label and tooltip come from fields.CONTROLS; the first item is the default."""
    return {"name": name, "type": "Microsoft.Common.OptionsGroup", "label": clabel(name), "toolTip": ctip(name),
            "defaultValue": items[0][0], "visible": visible,
            "constraints": {"required": True, "allowedValues": [{"label": l, "value": v} for l, v in items]}}


def and_(*parts) -> str:
    parts = [p for p in parts if p]
    return parts[0] if len(parts) == 1 else f"and({', '.join(parts)})"


def sp_selector(name: str, section_header: str, visible) -> dict:
    """Microsoft.Common.ServicePrincipalSelector as the solution form uses it: the credential it always asks for is not
    sent anywhere, so it is optional and the certificate option is hidden."""
    return {"name": name, "type": "Microsoft.Common.ServicePrincipalSelector",
            "label": {"password": "Client secret (not used by this deployment)",
                      "certificateThumbprint": "Certificate thumbprint (not used)",
                      "authenticationType": "Authentication type", "sectionHeader": section_header},
            "toolTip": {"password": ctip(name), "certificateThumbprint": "Not used by this template.",
                        "authenticationType": "Not used by this template; leave Password."},
            "defaultValue": {"principalId": "<default guid>", "name": "(no app selected)"},
            "constraints": {"required": False}, "options": {"hideCertificate": True}, "visible": visible}


def SP_SAFE(sp: str) -> str:
    # The selector's output read defensively, as every looked-up row is: objectId is an array of service principal IDs.
    return f"coalesce({sp}, parse('{{\"newOrExisting\":\"new\",\"appId\":\"\",\"objectId\":[]}}'))"


def SEL_SAFE(sel: str) -> str:
    # A ResourceSelector's output ({id, location, name}) while nothing is selected.
    return f"coalesce({sel}, parse('{{\"id\":\"\",\"name\":\"\",\"location\":\"\"}}'))"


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
    # The solution form's name rules (build_forms.py, dceNameNew and dcrNameNew).
    "dataCollectionEndpointName": ("^[A-Za-z0-9][A-Za-z0-9-]{1,42}[A-Za-z0-9]$", "3 to 44 letters, digits and hyphens."),
    "dataCollectionRuleName": ("^[A-Za-z0-9][A-Za-z0-9._-]{1,62}[A-Za-z0-9_]$",
                               "3 to 64 letters, digits, periods, underscores and hyphens."),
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
    # With ?api-version, as the playbooks GET it (the template's description of keyVaultSecretUri).
    "keyVaultSecretUri": ("^$|^https://[A-Za-z0-9.-]+/secrets/[A-Za-z0-9-]+(/[0-9a-fA-F]{32})?\\?api-version=[0-9.]+(-preview)?$",
                          "A Key Vault secret URI with the API version, such as "
                          "https://<vault>.vault.azure.net/secrets/<name>?api-version=7.4, or empty."),
    "keyVaultSecretName": ("^[0-9A-Za-z-]{1,127}$", "1 to 127 letters, digits and hyphens."),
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
               "keyVaultSecretUri": "https://<vault>.vault.azure.net/secrets/abstract-api-key?api-version=7.4"}
# Secure fields: the PasswordBox rule and the confirmation label (default: an https:// URL, the discovery SAS URL).
SECRET_RULES = {"abstractApiKey": ("^\\S+$", "The key as Abstract gave it, with no spaces.")}
CONFIRM_LABEL = {"abstractApiKey": "Confirm the Abstract API key"}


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

# The solution form's lake categories (build_forms.LAKE_CATEGORIES, owned by the solution), copied here so this package
# does not import a file other engineers edit; tests/test_wizards.py fails when the two lists differ.
LAKE_CATEGORIES = [
    ("network", "Firewall, flow and connection events. The usual lake candidate: high volume, rarely alerted on."),
    ("web", "Proxy and web-gateway traffic."),
    ("file", "File activity."),
    ("process", "Process activity."),
    ("authentication", "Sign-ins and logons. Usually kept in Analytics for detections, not sent to the lake."),
    ("configuration", "Configuration and change events."),
    ("iam", "Identity and access management changes."),
    ("session", "Session start and end events."),
]

# Parameters the form offers through a picker instead of one plain control: name -> (templates, method, extra outputs the
# picker reads). The method returns (elements, the value when shown); output_for then applies the setup depth, showIf and
# the template default exactly as for a plain control.
PICKERS = {
    "principalId": ({F.DATAPLANE}, "pk_principal", []),
    "dataCollectionEndpointName": ({F.DATAPLANE, F.APP_BY_SCRIPT}, "pk_dce", []),
    "dataCollectionRuleName": ({F.DATAPLANE, F.APP_BY_SCRIPT}, "pk_dcr", ["customTableName"]),
    "lakeCategories": ({F.DATAPLANE}, "pk_lake_categories", ["lakeTableName"]),
    "managedIdentityResourceId": ({F.APP_BY_SCRIPT}, "pk_identity", []),
    "existingKeyVaultResourceId": ({F.APP_BY_SCRIPT}, "pk_key_vault", []),
    "secretReaderObjectId": ({F.APP_BY_SCRIPT}, "pk_secret_reader", []),
    "storageAccountName": ({F.DISCOVERY}, "pk_storage", []),
    # The content pack's Abstract API key, as the solution form's Playbooks tab offers it: Later, a new or an existing Key
    # Vault in this resource group (the key in a PasswordBox), or a secret you already have (picked, or its URI typed).
    "keyVaultMode": ({F.CONTENT_PACK}, "pk_api_key_mode", []),
    "keyVaultName": ({F.CONTENT_PACK}, "pk_api_key_vault", []),
    "keyVaultSecretUri": ({F.CONTENT_PACK}, "pk_api_key_secret", ["grantPlaybookRoles"]),
    # Each grant is switched off when a playbook already holds the role from an assignment made outside this deployment,
    # read live (a second assignment fails with RoleAssignmentExists).
    "grantPlaybookResponder": ({F.CONTENT_PACK}, "pk_grant_responder", ["workspace", "keyVaultMode"]),
    "grantPlaybookSecretsUser": ({F.CONTENT_PACK}, "pk_grant_secrets_user",
                                 ["keyVaultMode", "keyVaultName", "keyVaultSecretName"]),
}
# Parameters the form sends as a fixed expression because another control makes them moot: the form asks for a new
# vault's name, so the generated name's suffix is never used.
FORM_SENDS = {F.CONTENT_PACK: {"keyVaultNameSuffix": "''"}}
# The playbooks' two roles (az role definition list, read 2026-11-12, as playbook-grants.bicep) and the Logic Apps the
# content installs (content/content.json playbookPrincipalIds; the content pack's mainTemplate.json).
SENTINEL_RESPONDER = "3e150937-b8fe-4cfb-8069-0eaf05ecd056"
KEY_VAULT_SECRETS_USER = "4633458b-17de-408a-b874-0445c86b69e6"
PLAYBOOKS = [("enrich", "Abstract-Enrich-Incident"), ("verdict", "Abstract-Verdict"), ("tune", "Abstract-Tune-At-Source")]


# This resource group's id from its name, as build_forms.RGID: resourceGroup().id has no value while Basics creates a new
# resource group (pk_api_key_vault), whereas a GET under a group that does not exist yet answers empty.
RGID = "concat('/subscriptions/', subscription().subscriptionId, '/resourceGroups/', resourceGroup().name)"


def dig(expr: str, path: list[str]) -> str:
    """expr.a.b with every level coalesced to a filled-in object, so a missing member never stops the form."""
    out = expr
    for i, key in enumerate(path):
        rest = path[i + 1:]
        fallback = '""'
        for k in reversed(rest):
            fallback = "{" + json.dumps(k) + ":" + fallback + "}"
        out = f"coalesce({out}.{key}, {f'parse({q(fallback)})' if rest else q('')})"
    return out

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
        "create the app and its client secret first. Pick the app below, or enter its service principal Object ID, and "
        "the deployment grants it Monitoring Metrics Publisher on the Data Collection Rule. The client ID, client secret "
        "and tenant ID go into the Abstract destination, not here.")],
    (F.APP_BY_SCRIPT, "appreg"): [info(
        "appRegInfo",
        "The user-assigned identity you supply runs the provisioning script; it is separate from Abstract's runtime app. "
        "Before the deployment, a Global Administrator must grant it Microsoft Graph Application.ReadWrite.All "
        "(AppRoleAssignment.ReadWrite.All is not needed) with admin consent, once per tenant. With no Key Vault, no "
        "secret is created; create one in Entra after the deployment and copy its value once.", icon="Warning")],
    (F.CONTENT_PACK, "workspace"): [
        textblock("contentText",
                  "Installs the Abstract Security data connector tiles, the ASim_AbstractEvent parser, two analytics rules "
                  "and three automation rules (all installed disabled), three hunting queries, the Abstract Security for "
                  "Microsoft Sentinel workbook, and three playbooks. Your own rules, workbooks and playbooks are not touched."),
        info("ingestionText",
             "This template installs content only. Deploy the Abstract data plane (Data Collection Endpoint, Data "
             "Collection Rule and AbstractEventLogs_CL) separately with the Sentinel destination template; the connector "
             "tile and workbooks read what it creates.")],
    (F.CONTENT_PACK, "automation"): [info(
        "autoInfo",
        "The playbooks read the Abstract API key from a Key Vault secret at run time. Later installs them without one: "
        "they fail at their first Abstract call until a secret is set. In a new or an existing Key Vault, the key you "
        "enter is sent only as a secure parameter, never in the outputs or the deployment history, and the deployment "
        "can grant each playbook its two roles. After the install, authorize each playbook's Microsoft Sentinel API "
        "connection.")],
}
STEP_INFO[(F.APP_BY_SCRIPT, "ingestion")] = STEP_INFO[(F.DATAPLANE, "ingestion")]
# Where the regions come from on the app-by-script form: main.bicep puts the Key Vault and the script in location, the
# endpoint and rule in the workspace's region (effectiveLocation), and reads an existing vault and the identity in place.
STEP_INFO[(F.APP_BY_SCRIPT, "appreg")].append(info(
    "regionInfo",
    "[concat('The Key Vault this deployment creates and the deployment script go in ', location(), ', the region "
    "chosen on Basics. The Data Collection Endpoint and Rule go in the workspace region. An existing Key Vault and the "
    "provisioning identity stay where they are, in any region or subscription.')]"))

# Discovery creates its identity, storage account, scripts and workbook in location; the workspace it reads can be in any
# region (main.bicep).
STEP_INFO[(F.DISCOVERY, "workspace")] = [info(
    "regionInfo",
    "[concat('The identity, storage account, deployment scripts and workbook this template creates go in ', location(), "
    "', the region chosen on Basics. The workspace is read wherever it is.')]")]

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
        self.owner: dict[str, str] = {}        # control name -> the parameter it sets (plain controls and pickers)
        self.shared: dict[str, list] = {}      # step id -> elements several pickers read (ArmApiControls), placed first
        for name, value in FORM_SENDS.get(self.t, {}).items():
            if name in route.fields:
                self.out[name] = value
                self.claimed.add(name)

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
            if isinstance(v, list):          # any of the values (model.build_route allows it on string enums only)
                parts.append(f"or({', '.join(f'equals({self.ref(k)}, {literal(x)})' for x in v)})" if len(v) > 1
                             else f"equals({self.ref(k)}, {literal(v[0])})")
                continue
            parts.append(self.ref(k) if v is True else f"not({self.ref(k)})" if v is False else f"equals({self.ref(k)}, {literal(v)})")
        extra = FORM_SHOW.get(self.t, {}).get(f.name)
        if extra:
            parts.append(extra.format(**{k: self.ref(k) for k in self.r.fields if "{" + k + "}" in extra}))
        return parts

    def visible(self, f: model.Field):
        parts = self.show_parts(f)
        return True if not parts else "[" + (parts[0] if len(parts) == 1 else f"and({', '.join(parts)})") + "]"

    def vis(self, f: model.Field, *extra: str):
        """The field's own visibility (showIf, form extras) and'ed with the picker's conditions. The setup depth is the
        Section's job."""
        parts = self.show_parts(f) + [e for e in extra if e]
        return True if not parts else f"[{and_(*parts)}]"

    def share(self, step: str, element: dict) -> None:
        els = self.shared.setdefault(step, [])
        if element["name"] not in [e["name"] for e in els]:
            els.append(element)

    def ws_region(self) -> str:
        """The region of the workspace the data plane writes to: main.bicep's effectiveLocation."""
        cw, ewl = self.out["createWorkspace"], self.out["existingWorkspaceLocation"]
        return f"if({cw}, location(), if(empty({ewl}), location(), {ewl}))"

    # ------------------------------------------------------------------ controls
    def picker(self, name: str):
        entry = PICKERS.get(name)
        return entry if entry and self.t in entry[0] else None

    def control(self, f: model.Field, path: str, plain: bool = False) -> tuple[dict | list, str]:
        """(element, or the elements of a picker, and the expression of its value when shown)."""
        pk = None if plain else self.picker(f.name)
        if pk:
            return getattr(self, pk[1])(f, path)
        n, tip, label = f.name, f.tooltip(), f.label
        default = self.raw_default(n)
        el = {"name": n, "label": label, "toolTip": tip, "visible": self.visible(f)}
        if f.type == "bool":
            el.update(type="Microsoft.Common.CheckBox", defaultValue=bool(default))
            return el, path
        if f.secret:
            regex, msg = SECRET_RULES.get(n, ("^$|^https://.+$", "An https:// URL."))
            confirm = CONFIRM_LABEL.get(n, f"Confirm {label[0].lower()}{label[1:]}")
            el.update(type="Microsoft.Common.PasswordBox", label={"password": label, "confirmPassword": confirm},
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
        if n == "lakeCategories" and not self.picker(n):      # the comma-separated text box (the picker sends an array)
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

    # ------------------------------------------------------------------ pickers (PICKERS)
    @staticmethod
    def _pre(path: str) -> str:
        return path.rsplit(".", 1)[0]

    @staticmethod
    def _step(path: str) -> str:
        return re.match(r"steps\('(\w+)'\)", path).group(1)

    def _own(self, f: model.Field, els: list) -> list:
        for e in els:
            self.owner[e["name"]] = f.name
        return els

    def _principal(self, f, path, mode_name, app_name, manual_name, modes, header, chosen_text, none_text, skip_text,
                   manual_label):
        """principalId / secretReaderObjectId: pick an app with ServicePrincipalSelector (its service principal Object
        ID, first(objectId), as the solution form sends it), type an Object ID, or send none."""
        pre = self._pre(path)
        mode, man = f"{pre}.{mode_name}", f"{pre}.{manual_name}"
        sp = SP_SAFE(f"{pre}.{app_name}")
        picker, manual, skip = (f"equals({mode}, {q(v)})" for v in ("picker", "manual", "none"))
        chosen = f"equals({sp}.newOrExisting, 'existing')"
        els = [options(mode_name, modes, self.vis(f)),
               sp_selector(app_name, header, self.vis(f, picker)),
               info(f"{app_name}None", none_text, icon="Warning", visible=self.vis(f, picker, f"not({chosen})")),
               info(f"{app_name}Chosen", f"[concat('Selected app: Application (client) ID ', coalesce({sp}.appId, ''), "
                                         f"', service principal Object ID ', coalesce(first({sp}.objectId), ''), "
                                         f"{q(chosen_text)})]", visible=self.vis(f, picker, chosen)),
               {"name": manual_name, "type": "Microsoft.Common.TextBox", "label": manual_label, "toolTip": f.tooltip(),
                "placeholder": "00000000-0000-0000-0000-000000000000", "visible": self.vis(f, manual),
                "constraints": {"required": True, "validations": [
                    {"regex": GUID, "message": "A GUID such as 00000000-0000-0000-0000-000000000000."}]}}]
        if skip_text:
            els.append(info(f"{mode_name}Skipped", skip_text, icon="Warning", visible=self.vis(f, skip)))
        value = (f"if({manual}, coalesce({man}, ''), if(and({picker}, {chosen}), coalesce(first({sp}.objectId), ''), ''))")
        return self._own(f, els), value

    def pk_principal(self, f, path):
        return self._principal(
            f, path, "principalIdMode", "principalIdApp", "principalIdManual",
            [("Pick the app", "picker"), ("Enter the Object ID", "manual"), ("Skip: grant the role later", "none")],
            "Abstract app registration",
            ". The deployment grants Monitoring Metrics Publisher on the Data Collection Rule to this Object ID. Enter "
            "the Application (client) ID in Abstract.",
            "No app is selected yet. Select Change selection to search your app registrations or register a new one. "
            "If you continue without one, the deployment skips the role grant.",
            "No role is granted. Abstract gets HTTP 403 until someone grants Monitoring Metrics Publisher on the Data "
            "Collection Rule to the app.",
            f.label)

    def pk_secret_reader(self, f, path):
        return self._principal(
            f, path, "secretReaderObjectIdMode", "secretReaderObjectIdApp", "secretReaderObjectIdManual",
            [("Nobody for now", "none"), ("Enter the Object ID of a user or group", "manual"), ("Pick an app", "picker")],
            "App that may read the secret",
            ". The deployment grants it Key Vault Secrets User on the vault.",
            "No app is selected yet. Select Change selection to search your app registrations. If you continue without "
            "one, no one is granted access to the secret.",
            None,
            "Object ID of the user or group")

    def _resource(self, f, path, rtype: str, what: str):
        """managedIdentityResourceId / existingKeyVaultResourceId: a ResourceSelector over every subscription (the template
        reads the resource where it is), or the full resource ID typed in. The selector documents no constraints, so a
        blocker stops the form while nothing is selected."""
        pre, n = self._pre(path), f.name
        mode_name, pick_name, manual_name = f"{n}Mode", f"{n}Pick", f"{n}Manual"
        mode = f"{pre}.{mode_name}"
        sel = SEL_SAFE(f"{pre}.{pick_name}")
        pick = f"equals({mode}, 'pick')"
        picked = f"coalesce({sel}.id, '')"
        regex, msg = TEXT_RULES[n]
        els = [options(mode_name, [("Pick from a list", "pick"), ("Enter the resource ID", "manual")], self.vis(f)),
               {"name": pick_name, "type": "Microsoft.Solutions.ResourceSelector", "label": clabel(pick_name),
                "toolTip": ctip(pick_name), "resourceType": rtype,
                "options": {"filter": {"subscription": "all", "location": "all"}}, "visible": self.vis(f, pick)},
               info(f"{pick_name}Chosen", f"[concat('Resource ID: ', {picked})]",
                    visible=self.vis(f, pick, f"not(empty({picked}))")),
               blocker(f"{n}Block", "Selection required",
                       f"Select the {what} in the list above, or choose Enter the resource ID instead.",
                       self.vis(f, pick, f"empty({picked})"), placeholder=f"Select the {what} above."),
               {"name": manual_name, "type": "Microsoft.Common.TextBox", "label": f.label, "toolTip": f.tooltip(),
                "placeholder": PLACEHOLDER[n], "visible": self.vis(f, f"not({pick})"),
                "constraints": {"required": True, "validations": [{"regex": regex, "message": msg}]}}]
        return self._own(f, els), f"if({pick}, {picked}, coalesce({pre}.{manual_name}, ''))"

    def pk_identity(self, f, path):
        return self._resource(f, path, "Microsoft.ManagedIdentity/userAssignedIdentities", "provisioning identity")

    def pk_key_vault(self, f, path):
        return self._resource(f, path, "Microsoft.KeyVault/vaults", "Key Vault")

    def _dc_rows(self, path: str) -> str:
        """The Data Collection Endpoints and Rules of this resource group, one Resource Graph query shared by both pickers
        (the solution form's query). A rule is an Abstract rule when it declares the Abstract table's stream."""
        st = self._step(path)
        table = self.out.get("customTableName", q("AbstractEventLogs_CL"))
        query = ("concat('resources | where subscriptionId =~ \"', subscription().subscriptionId, '\" and resourceGroup =~ "
                 "\"', resourceGroup().name, '\" and type in~ (\"microsoft.insights/datacollectionendpoints\", "
                 "\"microsoft.insights/datacollectionrules\") | project name, location, dcKind = iff(type =~ "
                 "\"microsoft.insights/datacollectionendpoints\", \"dce\", \"dcr\"), isAbstract = "
                 "iff(isnotnull(properties.streamDeclarations[\"Custom-', " + table + ", '\"]), \"yes\", \"no\"), "
                 "flows = coalesce(array_length(properties.dataFlows), 0) | order by name asc')")
        self.share(st, {"name": "dcApi", "type": "Microsoft.Solutions.ArmApiControl", "request": arg_post(query)})
        return f"coalesce(steps('{st}').dcApi.data, parse('[]'))"

    def _dc(self, f, path, kind: str):
        pre = self._pre(path)
        rows = self._dc_rows(path)
        listed = f"filter({rows}, (r) => equals(r.dcKind, {q(kind)}))"
        mode, new, ex = f"{pre}.{kind}Mode", f"{pre}.{kind}NameNew", f"{pre}.{kind}Existing"
        is_new = f"equals({mode}, 'new')"
        row = SAFE(f"first(filter({listed}, (r) => equals(toLower(r.name), toLower(coalesce({ex}, '')))))", DC_FALLBACK_ROW)
        region = self.ws_region()
        what = "Data Collection Endpoint" if kind == "dce" else "Data Collection Rule"
        same = f"if(equals(r.location, {region}), 'same region as the workspace', 'another region than the workspace: cannot be used')"
        if kind == "dce":
            desc = f"r.location, ', ', {same}"
        else:
            desc = (f"r.location, ', ', {same}, ', ', string(r.flows), ' dataflows, ', if(equals(r.isAbstract, 'yes'), "
                    f"'an Abstract rule from an earlier run', 'not an Abstract rule: its streams, destinations and "
                    f"dataflows would be replaced')")
        items = (f"[if(empty({listed}), parse('[{{\"label\":\"No {what} in this resource group\",\"value\":\"\"}}]'), "
                 f"map({listed}, (r) => parse(concat('{{\"label\":\"', r.name, '\",\"description\":\"', {desc}, "
                 f"'\",\"value\":\"', r.name, '\"}}'))))]")
        regex, msg = TEXT_RULES[f.name]
        default = self.raw_default(f.name)
        els = [options(f"{kind}Mode", [("Create new", "new"), ("Use existing", "existing")], self.vis(f)),
               {"name": f"{kind}NameNew", "type": "Microsoft.Common.TextBox", "label": clabel(f"{kind}NameNew"),
                "toolTip": ctip(f"{kind}NameNew"), "defaultValue": default, "visible": self.vis(f, is_new),
                "constraints": {"required": True, "validations": [
                    {"regex": regex, "message": msg},
                    {"isValid": f"[empty(filter({listed}, (r) => equals(toLower(r.name), toLower(coalesce({new}, '')))))]",
                     "message": f"A {what} with this name is already in this resource group, and deploying would "
                                + ("overwrite its settings." if kind == "dce" else
                                   "replace its streams, destinations and dataflows.")
                                + " Choose Use existing to do that on purpose, or pick another name."}]}},
               {"name": f"{kind}Existing", "type": "Microsoft.Common.DropDown", "label": clabel(f"{kind}Existing"),
                "toolTip": ctip(f"{kind}Existing"), "multiLine": True, "filter": True,
                "filterPlaceholder": "Filter by name", "visible": self.vis(f, f"not({is_new})"),
                "constraints": {"required": True, "allowedValues": items}},
               blocker(f"no{kind.capitalize()}Block", f"{'Endpoint' if kind == 'dce' else 'Rule'} required",
                       f"There is no {what} in this resource group. Choose Create new.",
                       self.vis(f, f"not({is_new})", f"empty({listed})")),
               info(f"{kind}RegionBad",
                    f"This {what.split()[-1].lower()} is not in the workspace region. "
                    + ("Azure refuses a Data Collection Rule whose endpoint is in another region. "
                       if kind == "dce" else "A Data Collection Rule must be in its workspace region; deploying would fail. ")
                    + f"Pick another {what.split()[-1].lower()} or create a new one.",
                    icon="Error", visible=self.vis(f, f"not({is_new})", f"not(empty(coalesce({ex}, '')))",
                                               f"not(equals(coalesce({row}.location, ''), {region}))"))]
        if kind == "dcr":
            els.append(info("dcrForeign",
                            "This rule was not created by this template or the solution. Deploying replaces all of its "
                            "streams, destinations and dataflows, and whatever it collects today stops. Choose Create new "
                            "unless you mean to take it over.",
                            icon="Error", visible=self.vis(f, f"not({is_new})", f"not(empty(coalesce({ex}, '')))",
                                                           f"not(equals(coalesce({row}.isAbstract, 'no'), 'yes'))")))
        return self._own(f, els), f"if({is_new}, coalesce({new}, ''), coalesce({ex}, ''))"

    def pk_dce(self, f, path):
        return self._dc(f, path, "dce")

    def pk_dcr(self, f, path):
        return self._dc(f, path, "dcr")

    def pk_lake_categories(self, f, path):
        """The solution form's lake categories: a multi-select of the common Abstract categories with descriptions, and an
        "other" box, joined as JSON text (there is no union() in the form language, measured in the solution form).
        Shown once a lake table name is set; the template turns the lake route on only with both. Nothing is preselected
        (the solution form preselects network), so a table name alone sends the template default [] here and in the
        builder alike."""
        pre = self._pre(path)
        sel, other = f"{pre}.lakeCategories", f"{pre}.lakeCategoriesOther"
        on = f"not(empty({self.ref('lakeTableName')}))"
        cats_sel = f"coalesce({sel}, parse('[]'))"
        cats_other = f"filter(split(replace(coalesce({other}, ''), ' ', ''), ','), (c) => not(empty(c)))"
        cats = (f"parse(if(empty({cats_other}), string({cats_sel}), if(empty({cats_sel}), string({cats_other}), "
                f"replace(concat(string({cats_sel}), string({cats_other})), '][', ','))))")
        regex, msg = TEXT_RULES["lakeCategories"]
        els = [{"name": "lakeCategories", "type": "Microsoft.Common.DropDown", "label": f.label, "toolTip": f.tooltip(),
                "multiselect": True, "selectAll": True, "multiLine": True, "defaultValue": [],
                "visible": self.vis(f, on),
                "constraints": {"required": False, "allowedValues": [{"label": c, "description": d, "value": c}
                                                                     for c, d in LAKE_CATEGORIES]}},
               {"name": "lakeCategoriesOther", "type": "Microsoft.Common.TextBox", "label": clabel("lakeCategoriesOther"),
                "toolTip": ctip("lakeCategoriesOther"), "placeholder": "dns, endpoint", "visible": self.vis(f, on),
                "constraints": {"required": False, "validations": [{"regex": regex, "message": msg}]}}]
        return self._own(f, els), f"if({on}, {cats}, parse('[]'))"

    def pk_storage(self, f, path):
        """The discovery report's storage account. main.bicep always creates it (no existing choice), so the name is
        checked with Microsoft.Storage checkNameAvailability (the Microsoft.Common.TextBox example on Microsoft Learn). A
        name already used in this resource group passes, with a warning, because the deployment then updates it."""
        st = self._step(path)
        el, value = self.control(f, path, plain=True)
        box = f"coalesce({path}, '')"
        check, mine = f"steps('{st}').storageNameCheck", f"steps('{st}').storageInGroup"
        self.share(st, {"name": "storageNameCheck", "type": "Microsoft.Solutions.ArmApiControl", "request": {
            "method": "POST",
            "path": "[concat(subscription().id, '/providers/Microsoft.Storage/checkNameAvailability?api-version=2023-05-01')]",
            "body": {"name": f"[{box}]", "type": "Microsoft.Storage/storageAccounts"}}})
        # Resource Graph, not an ARM GET under resourceGroup().id, which fails while Basics creates a new resource group.
        self.share(st, {"name": "storageInGroup", "type": "Microsoft.Solutions.ArmApiControl", "request": arg_post(
            "concat('resources | where subscriptionId =~ \"', subscription().subscriptionId, '\" and resourceGroup =~ \"', "
            "resourceGroup().name, '\" and type =~ \"microsoft.storage/storageaccounts\" | project name')")})
        in_rg = (f"not(empty(filter(coalesce({mine}.data, parse('[]')), (a) => equals(toLower(a.name), toLower({box})))))")
        el["constraints"]["validations"].append(
            {"isValid": f"[or(empty({box}), coalesce({check}.nameAvailable, bool('true')), {in_rg})]",
             "message": "This name is taken by a storage account outside this resource group. Storage account names are "
                        "unique across Azure: choose another, or leave it empty to generate one."})
        els = [el, info("storageAccountNameInGroup",
                        "A storage account with this name is already in this resource group. The deployment updates it in "
                        "place: public blob access and shared-key access are turned off, and the sentinel-discovery "
                        "container is added.", icon="Warning", visible=self.vis(f, f"not(empty({box}))", in_rg))]
        return self._own(f, els), value

    # ------------------------------------------------------------------ the content pack's Abstract API key
    def pk_api_key_mode(self, f, path):
        """keyVaultMode: the solution form's Store my Abstract API key now. Later (the default) and I already have a secret
        both send None; the secret URI picker reads this control to tell them apart."""
        mode = f"{self._pre(path)}.apiKeyMode"
        els = [options("apiKeyMode", [("Later", "later"), ("In a new Key Vault", "create"),
                                      ("In an existing Key Vault in this resource group", "existing"),
                                      ("I already have a secret", "secret")], self.vis(f))]
        return self._own(f, els), f"if(equals({mode}, 'create'), 'Create', if(equals({mode}, 'existing'), 'Existing', 'None'))"

    def pk_api_key_vault(self, f, path):
        """keyVaultName: a new vault's name, checked with Microsoft.KeyVault checkNameAvailability, or a vault of this
        resource group from a live Resource Graph list (the template reads Existing in this resource group only). Resource
        Graph rather than an ARM GET under resourceGroup().id, which fails while Basics creates a new resource group."""
        pre, st = self._pre(path), self._step(path)
        kvm = self.ref("keyVaultMode")
        create, existing = f"equals({kvm}, 'Create')", f"equals({kvm}, 'Existing')"
        new, ex = f"{pre}.keyVaultNameNew", f"{pre}.keyVaultNameExisting"
        self.share(st, {"name": "kvApi", "type": "Microsoft.Solutions.ArmApiControl", "request": arg_post(
            "concat('resources | where subscriptionId =~ \"', subscription().subscriptionId, '\" and resourceGroup =~ \"', "
            "resourceGroup().name, '\" and type =~ \"microsoft.keyvault/vaults\" | project name, location, rbac = "
            "iff(tobool(properties.enableRbacAuthorization), \"yes\", \"no\") | order by name asc')")})
        self.share(st, {"name": "kvNameCheck", "type": "Microsoft.Solutions.ArmApiControl", "request": {
            "method": "POST",
            "path": "[concat(subscription().id, '/providers/Microsoft.KeyVault/checkNameAvailability?api-version=2023-07-01')]",
            "body": {"name": f"[coalesce({new}, 'abskvs-placeholder')]", "type": "Microsoft.KeyVault/vaults"}}})
        # Deleted vaults of this subscription: Microsoft Learn does not say checkNameAvailability reports a soft-deleted
        # name (rest/api/keyvault/keyvault/vaults/check-name-availability, read 2026-11-12).
        self.share(st, api_get("kvDeletedApi", "concat(subscription().id, '/providers/Microsoft.KeyVault/deletedVaults?api-version=2023-07-01')"))
        rows = f"coalesce(steps('{st}').kvApi.data, parse('[]'))"
        row = SAFE(f"first(filter({rows}, (v) => equals(toLower(v.name), toLower(coalesce({ex}, '')))))",
                   '{"location":"","name":"","rbac":"yes"}')
        typed = f"coalesce({new}, '')"
        here = f"filter({rows}, (v) => equals(toLower(v.name), toLower({typed})))"
        deleted = f"filter(coalesce(steps('{st}').kvDeletedApi.value, parse('[]')), (v) => equals(toLower(v.name), toLower({typed})))"
        items = (f"[if(empty({rows}), parse('[{{\"label\":\"No Key Vault in this resource group\",\"value\":\"\"}}]'), "
                 f"map({rows}, (v) => parse(concat('{{\"label\":\"', v.name, '\",\"description\":\"', v.location, ', ', "
                 f"if(equals(v.rbac, 'yes'), 'Azure RBAC permissions', 'access policies: the role grant does not apply'), "
                 f"'\",\"value\":\"', v.name, '\"}}'))))]")
        els = [{"name": "keyVaultNameNew", "type": "Microsoft.Common.TextBox", "label": clabel("keyVaultNameNew"),
                "toolTip": ctip("keyVaultNameNew"), "placeholder": "abstract-sentinel-kv",
                "visible": self.vis(f, create),
                "constraints": {"required": True, "validations": [
                    {"regex": "^[A-Za-z](?!.*--)[A-Za-z0-9-]{1,22}[A-Za-z0-9]$",
                     "message": "3 to 24 letters, digits and hyphens, starting with a letter, ending with a letter or "
                                "digit, no two hyphens in a row."},
                    {"isValid": f"[empty({here})]",
                     "message": "A Key Vault with this name is already in this resource group. Choose In an existing Key "
                                "Vault and pick it: creating it again would reset its network settings to public access."},
                    {"isValid": f"[empty({deleted})]",
                     "message": "A deleted Key Vault with this name is still held under purge protection (up to 7 days "
                                "after it was deleted), so Azure refuses the name. Pick another name, or recover that vault "
                                "and choose In an existing Key Vault."},
                    {"isValid": f"[or(empty(coalesce({new}, '')), coalesce(steps('{st}').kvNameCheck.nameAvailable, "
                                f"bool('true')))]",
                     "message": "Azure says this Key Vault name is taken (a vault anywhere in Azure, possibly one an earlier "
                                "run created here). Pick another name, or choose In an existing Key Vault to reuse a vault "
                                "in this resource group."}]}},
               info("keyVaultExistsHere",
                    f"[concat('Key Vault ', {typed}, ' is already in this resource group. Choose In an existing Key Vault "
                    f"and pick it: Create new would apply the new-vault settings to it again and reopen a vault you locked "
                    f"down.')]", icon="Warning", visible=self.vis(f, create, f"not(empty({here}))")),
               {"name": "keyVaultNameExisting", "type": "Microsoft.Common.DropDown",
                "label": clabel("keyVaultNameExisting"), "toolTip": ctip("keyVaultNameExisting"), "multiLine": True,
                "filter": True, "filterPlaceholder": "Filter by name", "visible": self.vis(f, existing),
                "constraints": {"required": True, "allowedValues": items}},
               blocker("noKeyVaultBlock", "Key Vault required",
                       "There is no Key Vault in this resource group. Choose In a new Key Vault, or I already have a secret.",
                       self.vis(f, existing, f"empty({rows})")),
               info("keyVaultAccessPolicies",
                    "This vault uses access policies, not Azure RBAC permissions, so the Key Vault Secrets User grant has "
                    "no effect there. After the deployment, add an access policy with the Get secret permission for each "
                    "playbook (Key vaults > the vault > Access policies), or pick a vault that uses Azure role-based "
                    "access control.", icon="Warning",
                    visible=self.vis(f, existing, f"not(empty(coalesce({ex}, '')))", f"not(equals({row}.rbac, 'yes'))"))]
        return self._own(f, els), f"if({create}, coalesce({new}, ''), if({existing}, coalesce({ex}, ''), ''))"

    def pk_api_key_secret(self, f, path):
        """keyVaultSecretUri: shown for I already have a secret. Pick a vault (ResourceSelector, every subscription) and one
        of its secrets (names and URIs through Azure Resource Manager, values never read), or type the URI. Sent with
        ?api-version=7.4, as the playbooks GET it. Also says who grants the playbooks their roles when the deployment does
        not (the solution form's kvRbac)."""
        pre, st, n = self._pre(path), self._step(path), f.name
        mode = f"{pre}.apiKeyMode"
        secret = f"equals({mode}, 'secret')"
        how = f"{pre}.{n}Mode"
        pick = f"equals({how}, 'pick')"
        sel = SEL_SAFE(f"{pre}.{n}Pick")
        picked = f"coalesce({sel}.id, '')"
        self.share(st, api_get("secretsApi", f"if(empty({picked}), {NOOP_GET}, concat({picked}, "
                                             f"'/secrets?api-version=2023-07-01'))"))
        secrets = f"if(empty({picked}), parse('[]'), coalesce(steps('{st}').secretsApi.value, parse('[]')))"
        chosen = f"coalesce({pre}.{n}Secret, '')"
        items = (f"[if(empty({secrets}), parse('[{{\"label\":\"No secrets in this vault, or no permission to list "
                 f"them\",\"value\":\"\"}}]'), map({secrets}, (x) => parse(concat('{{\"label\":\"', x.name, "
                 f"'\",\"description\":\"', x.properties.secretUri, '\",\"value\":\"', x.properties.secretUri, '\"}}'))))]")
        regex, msg = TEXT_RULES[n]
        stored = f"or(equals({mode}, 'create'), equals({mode}, 'existing'))"
        later = f"equals({mode}, 'later')"
        current = self._current_uri(st)
        els = [options(f"{n}Mode", [("Pick a secret", "pick"), ("Enter the URI", "manual")], self.vis(f, secret)),
               {"name": f"{n}Pick", "type": "Microsoft.Solutions.ResourceSelector", "label": clabel(f"{n}Pick"),
                "toolTip": ctip(f"{n}Pick"), "resourceType": "Microsoft.KeyVault/vaults",
                "options": {"filter": {"subscription": "all", "location": "all"}}, "visible": self.vis(f, secret, pick)},
               blocker(f"{n}Block", "Selection required",
                       "Select the Key Vault that holds the secret in the list above, or choose Enter the URI instead.",
                       self.vis(f, secret, pick, f"empty({picked})"), placeholder="Select the Key Vault above."),
               {"name": f"{n}Secret", "type": "Microsoft.Common.DropDown", "label": clabel(f"{n}Secret"),
                "toolTip": ctip(f"{n}Secret"), "multiLine": True, "filter": True, "filterPlaceholder": "Filter by name",
                "visible": self.vis(f, secret, pick, f"not(empty({picked}))"),
                "constraints": {"required": True, "allowedValues": items}},
               blocker("noSecretBlock", "Secret required",
                       "No secret could be listed in this vault: it has none, or you may not list them. Choose Enter the "
                       "URI, or pick another vault.",
                       self.vis(f, secret, pick, f"not(empty({picked}))", f"empty({secrets})")),
               {"name": f"{n}Manual", "type": "Microsoft.Common.TextBox", "label": f.label, "toolTip": f.tooltip(),
                "placeholder": PLACEHOLDER[n], "visible": self.vis(f, secret, f"not({pick})"),
                "constraints": {"required": True, "validations": [{"regex": regex, "message": msg}]}},
               info("playbookRoles",
                    "The deployment grants the playbooks their roles only when it stores the key and Grant the playbooks "
                    "their roles is on. Otherwise, after the deployment, give each playbook's managed identity Key Vault "
                    "Secrets User on the secret (Key vaults > the vault > Objects > Secrets > the secret > Access control "
                    "(IAM)) and Microsoft Sentinel Responder on the workspace.",
                    visible=f"[or(not({stored}), not({self.ref('grantPlaybookRoles')}))]"),
               info("keepSecret",
                    f"[concat('The installed playbooks read the Abstract API key from ', {current}, '. Later keeps that "
                    f"secret: this deployment gives the same URI to the playbooks it installs again.')]",
                    visible=self.vis(f, later, f"not(empty({current}))"))]
        # Later on a rerun keeps the URI the installed playbooks read now: the playbooks are installed again with this
        # value, so an empty one would clear it.
        value = (f"if({later}, {current}, if(not({secret}), '', if({pick}, if(or(empty({picked}), empty({chosen})), '', "
                 f"concat({chosen}, '?api-version=7.4')), coalesce({pre}.{n}Manual, ''))))")
        return self._own(f, els), value

    # ------------------------------------------------------------------ the playbooks a rerun installs again
    def _playbook_apis(self, st: str) -> None:
        """The three Logic Apps, read live: their managed identities and the secret URI they read now. A first install has
        none, and each read then comes back empty."""
        for k, name in PLAYBOOKS:
            self.share(st, api_get(f"pb_{k}", f"concat({RGID}, '/providers/Microsoft.Logic/workflows/{name}"
                                              f"?api-version=2019-05-01')"))

    def _current_uri(self, st: str) -> str:
        self._playbook_apis(st)
        return dig(f"steps('{st}').pb_enrich", ["properties", "parameters", "keyVaultSecretUri", "value"])

    def _held(self, st: str, api: str, gate: str, role: str, scope: str) -> str:
        """Assignments of role on scope to one of the playbooks, made outside this deployment: the deployment's own carry
        the description 'Abstract playbook ...' and are re-applied in place. The rows are gated like every list that can
        fall back to the no-op path."""
        self._playbook_apis(st)
        mine = ", ".join(f"equals(coalesce(a.properties.principalId, ''), {dig(f'steps({q(st)}).pb_{k}', ['identity', 'principalId'])})"
                         for k, _ in PLAYBOOKS)
        rows = f"if({gate}, parse('[]'), coalesce(steps('{st}').{api}.value, parse('[]')))"
        return (f"filter({rows}, (a) => and(contains(toLower(coalesce(a.properties.roleDefinitionId, '')), '{role}'), "
                f"equals(toLower(coalesce(a.properties.scope, '')), toLower({scope})), "
                f"not(startsWith(coalesce(a.properties.description, ''), 'Abstract playbook ')), or({mine})))")

    def _grant(self, f, path, api: str, gate: str, scope: str, role: str, role_name: str, where: str):
        st = self._step(path)
        ra = "'/providers/Microsoft.Authorization/roleAssignments?api-version=2022-04-01&$filter=atScope()'"
        self.share(st, api_get(api, f"if({gate}, {NOOP_GET}, concat({scope}, {ra}))"))
        held = self._held(st, api, gate, role, scope)
        els = [info(f"{f.name}Skipped",
                    f"[concat('{role_name} on {where} is already assigned to ', string(length({held})), ' of the three "
                    f"Abstract playbooks by an assignment made outside this deployment, so the deployment does not grant it: "
                    f"a second assignment fails with RoleAssignmentExists. Grant it yourself to any playbook that lacks it: "
                    f"{where} > Access control (IAM).')]", visible=self.vis(f, f"not(empty({held}))"))]
        return self._own(f, els), f"empty({held})"

    def pk_grant_responder(self, f, path):
        ws = f"concat({RGID}, '/providers/Microsoft.OperationalInsights/workspaces/', {self.ref('workspace')})"
        return self._grant(f, path, "raWsApi", f"empty({self.ref('workspace')})", ws, SENTINEL_RESPONDER,
                           "Microsoft Sentinel Responder", "the workspace")

    def pk_grant_secrets_user(self, f, path):
        kv = self.ref("keyVaultName")
        secret = (f"concat({RGID}, '/providers/Microsoft.KeyVault/vaults/', {kv}, '/secrets/', "
                  f"{self.ref('keyVaultSecretName')})")
        return self._grant(f, path, "raSecretApi", f"or(equals({self.ref('keyVaultMode')}, 'None'), empty({kv}))", secret,
                           KEY_VAULT_SECRETS_USER, "Key Vault Secrets User", "the secret")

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
            info("newRegion", "[concat('The new workspace and the Data Collection Endpoint and Rule are created in ', "
                              "location(), ', the region chosen on Basics.')]", visible=f"[{is_new}]"),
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
        the chosen subscription, in any resource group (Azure Resource Graph), or, for another subscription, the
        subscription, resource group and workspace chosen from live Azure Resource Manager lists (discovery)."""
        s = f"steps('{step}')"
        rows = f"coalesce({s}.wsApi.data, parse('[]'))"
        sentinel = f"filter({rows}, (w) => equals(w.sentinel, 'yes'))"
        pick = f"equals({s}.workspaceMode, 'pick')"
        row = SAFE(f"first(filter({sentinel}, (w) => equals(w.id, coalesce({s}.workspacePicked, ''))))")
        wn = self.r.fields["workspaceName"]
        items = (f"[if(empty({sentinel}), parse('[{{\"label\":\"No workspace in this subscription runs Microsoft Sentinel\","
                 f"\"value\":\"\"}}]'), map({sentinel}, (w) => parse(concat('{{\"label\":\"', w.name, '\",\"description\":\"', "
                 f"'resource group ', w.resourceGroup, ', ', w.location, '\",\"value\":\"', w.id, '\"}}'))))]")
        # The other-subscription lists. Each api_get falls back to NOOP_GET until the choice above it is made, and its rows
        # are gated on the same condition, because the no-op path answers with a non-empty value[].
        sub_sel = f"coalesce({s}.workspaceSubscriptionManual, '')"
        rg_sel = f"coalesce({s}.workspaceResourceGroupManual, '')"
        subs = f"if({pick}, parse('[]'), coalesce({s}.subsApi.value, parse('[]')))"
        rgs = f"if(or({pick}, empty({sub_sel})), parse('[]'), coalesce({s}.rgApi.value, parse('[]')))"
        wss = f"if(or({pick}, empty({sub_sel}), empty({rg_sel})), parse('[]'), coalesce({s}.wsListApi.value, parse('[]')))"

        def listing(rows_expr, empty_label, label, desc, value):
            # Subscription display names are free text: a double quote would break the parsed JSON, so it is removed.
            return (f"[if(empty({rows_expr}), parse('[{{\"label\":\"{empty_label}\",\"value\":\"\"}}]'), "
                    f"map({rows_expr}, (x) => parse(concat('{{\"label\":\"', {label}, '\",\"description\":\"', {desc}, "
                    f"'\",\"value\":\"', {value}, '\"}}'))))]")

        def dropdown(name, items_expr):
            return {"name": name, "type": "Microsoft.Common.DropDown", "label": clabel(name), "toolTip": ctip(name),
                    "multiLine": True, "filter": True, "filterPlaceholder": "Filter by name", "visible": f"[not({pick})]",
                    "constraints": {"required": True, "allowedValues": items_expr}}

        els = [
            {"name": "wsApi", "type": "Microsoft.Solutions.ArmApiControl", "request": arg_post(ws_query(False))},
            api_get("subsApi", f"if({pick}, {NOOP_GET}, '/subscriptions?api-version=2022-12-01')"),
            api_get("rgApi", f"if(or({pick}, empty({sub_sel})), {NOOP_GET}, concat('/subscriptions/', {sub_sel}, "
                             f"'/resourcegroups?api-version=2021-04-01'))"),
            api_get("wsListApi", f"if(or({pick}, empty({sub_sel}), empty({rg_sel})), {NOOP_GET}, concat('/subscriptions/', "
                                 f"{sub_sel}, '/resourceGroups/', {rg_sel}, "
                                 f"'/providers/Microsoft.OperationalInsights/workspaces?api-version=2022-10-01'))"),
            {"name": "workspaceMode", "type": "Microsoft.Common.OptionsGroup", "label": "How to choose the workspace",
             "toolTip": "Pick from this subscription lists every workspace that runs Microsoft Sentinel in the subscription "
                        "chosen on Basics, in any resource group, read live from Azure Resource Graph. Another "
                        "subscription lists the subscriptions, resource groups and workspaces you can see, read live from "
                        "Azure Resource Manager. The discovery identity gets read-only roles on the workspace's resource "
                        "group, so you need the rights to assign roles there. Default: Pick from this subscription.",
             "defaultValue": "Pick from this subscription", "visible": True,
             "constraints": {"required": True, "allowedValues": [{"label": "Pick from this subscription", "value": "pick"},
                                                                 {"label": "Another subscription", "value": "manual"}]}},
            {"name": "workspacePicked", "type": "Microsoft.Common.DropDown", "label": wn.label,
             "toolTip": wn.tooltip(), "multiLine": True, "filter": True, "filterPlaceholder": "Filter by name",
             "visible": f"[{pick}]", "constraints": {"required": True, "allowedValues": items}},
            info("noSentinel", "No workspace in this subscription runs Microsoft Sentinel. Choose another subscription on "
                               "Basics, or choose Another subscription above.", icon="Warning",
                 visible=f"[and({pick}, empty({sentinel}))]"),
            blocker("noWorkspaceBlock", "Workspace required",
                    "No workspace in this subscription runs Microsoft Sentinel. Choose Another subscription, or choose "
                    "another subscription on Basics.",
                    f"[and({pick}, empty({sentinel}))]"),
            info("pickedWhere", f"[concat('Workspace ', {row}.name, ' in resource group ', {row}.resourceGroup, ', region ', "
                                f"{row}.location, '. It is only read.')]",
                 visible=f"[and({pick}, not(empty(coalesce({s}.workspacePicked, ''))))]"),
            dropdown("workspaceSubscriptionManual",
                     listing(subs, "No subscription could be listed", "replace(x.displayName, '\"', '')",
                             "x.subscriptionId", "x.subscriptionId")),
            blocker("noSubscriptionBlock", "Subscription required",
                    "No subscription could be listed with your sign-in. Choose Pick from this subscription, or ask for "
                    "Reader on the workspace subscription.", f"[and(not({pick}), empty({subs}))]"),
            dropdown("workspaceResourceGroupManual",
                     listing(rgs, "No resource group in this subscription", "x.name", "x.location", "x.name")),
            blocker("noResourceGroupBlock", "Resource group required",
                    "No resource group of the chosen subscription could be listed. Choose another subscription.",
                    f"[and(not({pick}), not(empty({sub_sel})), empty({rgs}))]"),
            dropdown("workspaceNameManual",
                     listing(wss, "No Log Analytics workspace in this resource group", "x.name", "x.location", "x.name")),
            blocker("noWorkspaceManualBlock", "Workspace required",
                    "No Log Analytics workspace is in the chosen resource group. Choose another resource group.",
                    f"[and(not({pick}), not(empty({rg_sel})), empty({wss}))]"),
        ]
        self.out["workspaceName"] = f"if({pick}, {row}.name, coalesce({s}.workspaceNameManual, ''))"
        self.out["workspaceResourceGroup"] = f"if({pick}, {row}.resourceGroup, {rg_sel})"
        self.out["workspaceSubscriptionId"] = f"if({pick}, {row}.subscriptionId, {sub_sel})"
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
            built[f.name] = el if isinstance(el, list) else [el]
            if not isinstance(el, list):
                self.owner[el["name"]] = f.name
            out = self.output_for(f, value)
            if out is not None:
                self.out[f.name] = out
        for st, rst in zip(steps, r.steps):
            names = [n for n in rst.fields if n in built]
            plain = [e for n in names if not (r.fields[n].advanced and self.has_advanced) for e in built[n]]
            adv = [e for n in names if r.fields[n].advanced and self.has_advanced for e in built[n]]
            st["elements"] = self.shared.get(st["name"], []) + st["elements"] + plain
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
                pk = self.picker(f.name)
                deps |= {k for k in (pk[2] if pk else []) if k in self.r.fields}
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
                # The portal does not evaluate a bare ['']: it sends that text (sandbox, 2026-11-12). Send "" itself.
                outputs[name] = "" if self.out[name] == "''" else f"[{self.out[name]}]"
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
