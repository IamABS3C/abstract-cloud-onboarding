#!/usr/bin/env python3
"""Build the two portal forms of the Abstract Security for Microsoft Sentinel solution from one definition.

  createUiDefinition.json  the Deploy to Azure button form (/createUIDefinitionUri/), and the Create UI definition sandbox
  uiFormDefinition.json    the same form in Form view, for a Template Spec (az ts create --ui-form-definition)
  templateSpec.installer.json  one ARM template that creates that Template Spec, for a customer with no CLI and no URL

createUiDefinition.json is written to the solution folder, the other two to its content/template-spec/ folder (the
template contract refuses a uiFormDefinition.json beside a resource-group template's createUiDefinition.json).

Both forms carry the same steps, controls, descriptions and outputs. They differ only where the formats differ:
createUiDefinition has an implicit Basics step (subscription, resource group, region) read with basics() and
subscription()/resourceGroup()/location(); Form view has no implicit step, so its first step holds a
Microsoft.Common.ResourceScope and every reference is steps('basics').<name>.

The ASIM schema list and the vendor list are generated from the solution's own catalogs, so the form cannot offer a
value the template rejects. Standard library only. Run: python3 build_forms.py [--check]
"""
from __future__ import annotations

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
AZURE = REPO / "templates" / "azure"
SOLUTION = AZURE / "azure-destination-sentinel-solution"
ASIM_ROUTES = AZURE / "_modules" / "sentinel" / "sentinel-asim-routes.generated.json"
VENDORS = SOLUTION / "content" / "native-vendors.json"


def _brand(doc):
    import sys
    sys.path.insert(0, str(HERE.parent / "brand"))
    import apply_brand
    return apply_brand.brand_document(doc, template=SOLUTION.name)
TEMPLATE_SPEC = SOLUTION / "content" / "template-spec"
PRESETS = SOLUTION / "forms"  # one form per menu choice, the choice fixed and its unused tabs left out

# ---------------------------------------------------------------------------------------------------------------
# Placeholders, resolved per format by render():
#   @SUB@      subscription id               @RGNAME@  resource group name      @RGID@  resource group resource id
#   @LOC@      chosen region name            @B:x@     a control on the first (Basics) step
# ---------------------------------------------------------------------------------------------------------------
B = lambda name: f"@B:{name}@"  # noqa: E731
RGID = "concat('/subscriptions/', @SUB@, '/resourceGroups/', @RGNAME@)"
WS_ROWS = f"coalesce({B('wsApi')}.data, parse('[]'))"
SENTINEL_ROWS = f"filter({WS_ROWS}, (w) => equals(w.sentinel, 'yes'))"
# ---------------------------------------------------------------------------------------------------------------
# The setup menu on Basics. Each choice turns parts of the solution on; the tabs of a part that is off show one line
# and nothing else, because `visible` on a whole step is ignored by the portal (measured in the sandbox 2026-11-11).
# A preset form (forms/createUiDefinition.<choice>.json) fixes the choice and leaves out the tabs it does not use.
# ---------------------------------------------------------------------------------------------------------------
# With the fallback table off, what each vendor's tables leave out is stored nowhere. Written from each lane's selectKql
# (native-lanes.generated.json and native-vendors.json); "more than 2 days old" is added wherever the selection has ago(2d).
FALLBACK_GAPS = {
    "okta": "Okta records that are not System Log events (user objects, Access Gateway)",
    "csl-cef": "lines that are not CEF",
    "csl-acs": "products other than Cisco ASA, FortiGate and F5 ASM, and their CEF lines",
    "syslog": "vendors other than Linux, Nutanix and Infoblox, CEF lines and records with no original line",
    "aws-cloudtrail": "records that are not CloudTrail events (no eventVersion, eventSource or awsRegion)",
    "crowdstrike-hosts": "Falcon records that are not host records (no device_id or agent_version)",
    "asim-alert": "nothing beyond its age limit",
    "asim-dhcp": "events that are not DHCP actions",
    "asim-user-management": "IAM events other than the user and group changes it maps",
    "windows-securityevent": "events outside the Windows Security channel, and OpenTelemetry records with no Event XML",
    "crowdstrike-fdr": "Falcon Data Replicator event names outside the eight ASim tables",
    "aws-vpcflow": "lines other than default version 2 (Transit Gateway flow logs, custom formats)",
    "zscaler-nss-web": "records with no URL",
    "syslog-appliances": "products other than ISC BIND, Sophos XG Firewall and Veeam Backup & Replication, and CEF lines",
    "cisco-umbrella": "lines that are not web, DNS or cloud firewall CSV",
}


def fallback_gap(option: str) -> str:
    """What the vendor's tables leave out, which the fallback table off would drop."""
    gap = FALLBACK_GAPS[option]
    lanes = [v for v in _native_catalog() if v.get("option", v["name"]) == option]
    if any("ago(2d)" in lane["selectKql"] for lane in lanes):
        gap = ("events more than 2 days old" if gap == "nothing beyond its age limit" else gap + "; events more than 2 days old")
    return gap


def _native_catalog() -> list[dict]:
    sol = REPO / "templates" / "azure" / "azure-destination-sentinel-solution" / "content"
    return json.loads((sol / "native-vendors.json").read_text())["vendors"] + json.loads((sol / "native-lanes.generated.json").read_text())["lanes"]


# The fallback table, AbstractEventLogs_CL (main.bicep fallbackTable): (value, label, what it means). The default first.
FALLBACK_CHOICES = [
    ("whenNeeded", "When no other table takes the event (recommended)",
     "Each event is stored once: in its vendor, family, ASim or lake table, or else in AbstractEventLogs_CL."),
    ("always", "Always, as well as the event's own table",
     "Every event also lands in AbstractEventLogs_CL, as before this choice existed. A mapped event is billed twice."),
    ("off", "Off: store events in vendor, family, ASim and lake tables alone",
     "AbstractEventLogs_CL stays empty. An event no other table takes is dropped and stored nowhere."),
]
FALLBACK_OFF_TEXT = ("Fallback table off: data with no vendor table, family table, ASim table or lake table will not be stored. "
                     "That is every source you send that is not under Vendor tables, every event no ASim schema maps, Abstract "
                     "findings unless ASIM Alert is selected, and, of the vendors you select, the events their tables leave out "
                     "(listed on the Vendor tables tab). AbstractEventLogs_CL is still created, and stays empty.")
CHOICES = [  # (value, label, what it deploys)
    ("dataplane", "Azure resources only",
     "Creates the Azure resources Abstract sends to: the workspace (new or yours), the Data Collection Endpoint, the "
     "AbstractEventLogs_CL table, the Data Collection Rule, and Monitoring Metrics Publisher for the Abstract app on that "
     "rule only. Optional routes into the Microsoft ASIM tables, a data-lake table and vendor tables."),
    ("content", "Content only",
     "Installs the Abstract content into a workspace whose Azure resources (endpoint, rule, tables) an earlier deployment "
     "created: the data connector page, the ASim_AbstractEvent parser, analytics rules (installed disabled), hunting "
     "queries, workbooks, playbooks and automation rules."),
    ("dataplane-content", "Azure resources + content (recommended)",
     "The Azure resources (endpoint, rule, tables) and the content in one deployment. The usual first install."),
    ("everything", "Everything",
     "The Azure resources (endpoint, rule, tables) and the content, in one deployment."),
    ("custom", "Custom",
     "Tick the parts to deploy below."),
]
CHOICE_LABEL = {v: l for v, l, _ in CHOICES}
CHOICE_TEXT = {v: t for v, _, t in CHOICES}
DEFAULT_CHOICE = "dataplane-content"
CH = B("choice")


def _is(*values: str) -> str:
    return "or(" + ", ".join(f"equals({CH}, '{v}')" for v in values) + ")" if len(values) > 1 else f"equals({CH}, '{values[0]}')"


DP_ON = f"or({_is('dataplane', 'dataplane-content', 'everything')}, and({_is('custom')}, {B('partDataPlane')}))"
CT_ON = f"or({_is('content', 'dataplane-content', 'everything')}, and({_is('custom')}, {B('partContent')}))"
ADV_ON = f"equals({B('depth')}, 'all')"
# Which part each tab belongs to, and which choices switch that part on (for the preset forms).
PART_OF_STEP = {"app": "dp", "collection": "dp", "asim": "dp", "lake": "dp", "vendors": "dp",
                "content": "ct", "playbooks": "ct"}
PART_EXPR = {"dp": DP_ON, "ct": CT_ON}
PARTS_BY_CHOICE = {"dataplane": {"dp"}, "content": {"ct"}, "dataplane-content": {"dp", "ct"},
                   "everything": {"dp", "ct"}}
# Controls hidden until "Show every setting": tuning a first install does not need. Each output that reads one is sent as
# the template default while it is hidden, so a hidden control can never change what is deployed.
ADVANCED = {"workspaceRetentionDays", "tags", "customTablePlan", "customTableRetentionDays", "enableDcrErrorLogs",
            "lakeRetentionDays", "excludeNativeVendorsFromAsim", "deployDataConnectors", "deployParsers",
            "deployHuntingQueries", "deployWorkbooks", "deployAutomationRules", "baseUrlChoice",
            "lookbackHours", "apiKeySecretName", "destKeySecretName", "destBaseUrlChoice"}
# Output -> the advanced control it reads (outputs that read only advanced controls fall back to the template default).
ADVANCED_OUTPUTS = {"workspaceRetentionDays", "tags", "customTablePlan", "customTableRetentionDays", "enableDcrErrorLogs",
                    "lakeRetentionDays", "deployDataConnectors", "deployParsers",
                    "deployHuntingQueries", "deployWorkbooks", "deployAutomationRules",
                    "abstractBaseUrl", "lookbackHours", "keyVaultSecretName"}

IS_NEW_WS = f"and({DP_ON}, equals({B('workspaceMode')}, 'new'))"
WS_NAME = f"if({IS_NEW_WS}, {B('workspaceNameNew')}, {B('workspaceExisting')})"
# first() of an empty array is null, and a member of null stops the whole form ("Root object is null in path reference"),
# measured in the sandbox 2026-11-08. Every looked-up row is therefore coalesced to an empty object.
# The portal logs "Null value referenced" for a member of an empty fallback, so the fallback row carries the members the form reads (defensive).
FALLBACK_ROW = '{"location":"","name":"","isAbstract":"no","properties":{"version":""}}'
SAFE = lambda row: "coalesce(" + row + ", parse('" + FALLBACK_ROW + "'))"  # noqa: E731
WS_ROW = SAFE(f"first(filter({WS_ROWS}, (w) => equals(toLower(w.name), toLower(coalesce({B('workspaceExisting')}, '')))))")
WS_REGION = f"if({IS_NEW_WS}, @LOC@, coalesce({WS_ROW}.location, @LOC@))"
WS_ID = f"concat({RGID}, '/providers/Microsoft.OperationalInsights/workspaces/', coalesce({B('workspaceExisting')}, 'none'))"
# A path that always answers 200 with no matching rows, for lookups that only mean something on an existing workspace.
NOOP_GET = "'/providers/Microsoft.OperationalInsights/operations?api-version=2022-10-01'"


def ws_get(suffix: str) -> str:
    """An ARM GET under the chosen existing workspace, or the harmless no-op path when the workspace is new."""
    return f"[if({IS_NEW_WS}, {NOOP_GET}, concat({WS_ID}, '{suffix}'))]"


def arg_post(query_expr: str) -> dict:
    """One Azure Resource Graph query, scoped to the chosen subscription; rows come back as data[]."""
    return {
        "method": "POST",
        "path": "/providers/Microsoft.ResourceGraph/resources?api-version=2022-10-01",
        "body": {"subscriptions": ["[@SUB@]"], "query": f"[{query_expr}]", "options": {"resultFormat": "objectArray"}},
    }


def info(name, text, icon="Info", visible=True):
    return {"name": name, "type": "Microsoft.Common.InfoBox", "visible": visible, "options": {"icon": icon, "text": text}}


def textblock(name, text, visible=True, link=None):
    el = {"name": name, "type": "Microsoft.Common.TextBlock", "visible": visible, "options": {"text": text}}
    if link:
        el["options"]["link"] = link
    return el


def checkbox(name, label, tip, default=True, visible=True):
    return {"name": name, "type": "Microsoft.Common.CheckBox", "label": label, "defaultValue": default, "toolTip": tip,
            "visible": visible}


def options(name, label, tip, items, default, visible=True):
    return {"name": name, "type": "Microsoft.Common.OptionsGroup", "label": label, "defaultValue": default, "toolTip": tip,
            "constraints": {"allowedValues": [{"label": l, "value": v} for l, v in items], "required": True},
            "visible": visible}


def dropdown(name, label, tip, values, default=None, visible=True, multiselect=False, required=True, filter_=False,
             placeholder=None):
    el = {"name": name, "type": "Microsoft.Common.DropDown", "label": label, "toolTip": tip, "multiLine": True,
          "constraints": {"allowedValues": values, "required": required}, "visible": visible}
    if default is not None:
        el["defaultValue"] = default
    if multiselect:
        el.update({"multiselect": True, "selectAll": True})
    if filter_:
        el.update({"filter": True, "filterPlaceholder": "Filter by name"})
    if placeholder:
        el["placeholder"] = placeholder
    return el


def textbox(name, label, tip, default=None, placeholder=None, required=False, validations=(), visible=True):
    el = {"name": name, "type": "Microsoft.Common.TextBox", "label": label, "toolTip": tip,
          "constraints": {"required": required, "validations": list(validations)}, "visible": visible}
    if default is not None:
        el["defaultValue"] = default
    if placeholder:
        el["placeholder"] = placeholder
    return el


# The providers the deployment can use. Microsoft.ContainerInstance, Microsoft.Storage and Microsoft.ManagedIdentity run the
# deployment scripts (Content hub install, app by script, Abstract destination); the Basics subscription
# control refuses a subscription where one is not registered, so the deployment does not fail there later.
RESOURCE_PROVIDERS = ["Microsoft.OperationalInsights", "Microsoft.Insights", "Microsoft.SecurityInsights",
                      "Microsoft.OperationsManagement", "Microsoft.Logic", "Microsoft.Web", "Microsoft.KeyVault",
                      "Microsoft.ContainerInstance", "Microsoft.Storage", "Microsoft.ManagedIdentity"]
EMPTY_LIST_PLACEHOLDER = "Nothing to select in this resource group. Choose Create new, or start again with another resource group."


def blocker(name, label, message, visible, placeholder=None):
    """Stops the form when a 'Use existing' list came back empty. Its dropdown then holds only a placeholder whose value is
    empty, which a required dropdown accepts, so without this the form would pass and send an empty name to the template."""
    return {"name": name, "type": "Microsoft.Common.TextBox", "label": label, "toolTip": message,
            "placeholder": placeholder or message,
            "constraints": {"required": True, "validations": [{"isValid": "[equals(1, 2)]", "message": message}]}, "visible": visible}


def kv_items_for(vaults: str) -> str:
    """The dropdown items for the Key Vaults a list lookup returned, each marked with its permission model."""
    return (f"[if(empty({vaults}), parse('[{{\"label\":\"No Key Vault in this resource group\",\"value\":\"\"}}]'), "
            f"map({vaults}, (v) => parse(concat('{{\"label\":\"', v.name, '\",\"description\":\"', v.location, ', ', "
            f"if(coalesce(v.properties.enableRbacAuthorization, bool('false')), 'Azure RBAC permissions', "
            f"'access policies: the role grant does not apply'), '\",\"value\":\"', v.name, '\"}}'))))]")


def kv_name_rules(name: str, vaults: str, deleted_api: str, name_api: str) -> list:
    """The checks on a new Key Vault name: shape, not already in this resource group, not held deleted, free in Azure."""
    new = f"coalesce({name}, '')"
    deleted = f"coalesce({deleted_api}.value, parse('[]'))"
    return [
        {"regex": "^[A-Za-z](?!.*--)[A-Za-z0-9-]{1,22}[A-Za-z0-9]$",
         "message": "3 to 24 letters, digits and hyphens, starting with a letter, ending with a letter or digit, no two hyphens in a row."},
        {"isValid": f"[empty(filter({vaults}, (v) => equals(toLower(v.name), toLower({new}))))]",
         "message": "A Key Vault with this name is already in this resource group. Choose 'In an existing Key Vault' "
                    "and pick it: creating it again would reset its network settings to public access."},
        {"isValid": f"[empty(filter({deleted}, (v) => equals(toLower(v.name), toLower({new}))))]",
         "message": "A deleted Key Vault with this name is still held under purge protection (up to 7 days after "
                    "it was deleted), so Azure refuses the name. Pick another name, or recover that vault and "
                    "choose 'In an existing Key Vault'."},
        {"isValid": f"[or(empty({new}), coalesce({name_api}.nameAvailable, bool('true')))]",
         "message": "Azure says this Key Vault name is taken (a vault anywhere in Azure, possibly one an earlier run "
                    "created here). Pick another name, or choose 'In an existing Key Vault' to reuse a vault in this "
                    "resource group."},
    ]


def api(name, request):
    return {"name": name, "type": "Microsoft.Solutions.ArmApiControl", "request": request}


def days(values, zero_label=None):
    out = []
    for d in values:
        if d == 0 and zero_label:
            out.append({"label": zero_label, "description": "The table keeps the retention it has now.", "value": 0})
        else:
            years = f" ({d // 365} year{'s' if d // 365 > 1 else ''})" if d >= 365 and d % 365 == 0 else ""
            out.append({"label": f"{d} days{years}", "value": d})
    return out


# ---------------------------------------------------------------------------------------------------------------
# Catalogs from the solution: the ASIM routes and the vendor lanes
# ---------------------------------------------------------------------------------------------------------------
ASIM_TEXT = {  # what each schema holds and what reads it; table names come from the generated routes
    "AuditEvent": "Configuration changes, admin actions and audit trails from any product Abstract normalises.",
    "Authentication": "Sign-ins, logons, MFA prompts and their failures. Feeds the identity analytics most SOCs rely on.",
    "Dns": "DNS queries and responses from resolvers, firewalls and secure-web gateways.",
    "FileEvent": "File create, modify, rename, delete and read events from EDR and file-integrity sources.",
    "NetworkSession": "Firewall, flow and connection events. Usually the largest schema by volume.",
    "ProcessEvent": "Process creation and termination from EDR and OS audit sources.",
    "RegistryEvent": "Windows registry key and value changes from EDR sources.",
    "WebSession": "HTTP requests seen by proxies, WAFs and secure-web gateways.",
}
# The Microsoft Content hub solution that reads each vendor table. Measured on the lab workspace 2026-11-08:
# GET .../providers/Microsoft.SecurityInsights/contentPackages returned contentId azuresentinel.azure-sentinel-solution-okta,
# displayName "Okta Single Sign-On".
VENDOR_SOLUTIONS = {
    "okta": {"label": "Okta", "solution": "Okta Single Sign-On", "contentId": "azuresentinel.azure-sentinel-solution-okta"},
    # Measured on the lanes lab workspace 2026-11-08 (contentPackages list); the contentId is the solution id Content hub shows.
    "crowdstrike-hosts": {"label": "CrowdStrike Falcon hosts", "solution": "CrowdStrike Falcon Endpoint Protection",
                          "contentId": "azuresentinel.azure-sentinel-solution-crowdstrikefalconep"},
    "csl-cef": {"label": "CEF sources", "solution": "Common Event Format", "contentId": "azuresentinel.azure-sentinel-solution-commoneventformat"},
    "csl-acs": {"label": "Cisco ASA, FortiGate and F5 ASM", "solution": "Common Event Format", "contentId": "azuresentinel.azure-sentinel-solution-commoneventformat"},
    "syslog": {"label": "Syslog (Linux, Nutanix, Infoblox)", "solution": "Syslog", "contentId": "azuresentinel.azure-sentinel-solution-syslog"},
    "aws-cloudtrail": {"label": "AWS CloudTrail", "solution": "Amazon Web Services", "contentId": "azuresentinel.azure-sentinel-solution-amazonwebservices"},
    # Lanes added with lane families (2026-11-27). contentIds read from the lab workspace's contentProductPackages the same
    # day; Cisco Umbrella and AWS VPC Flow Logs have no Content hub package there, so the form shows no install status.
    "windows-securityevent": {"label": "Windows Security events", "solution": "Windows Security Events",
                              "contentId": "azuresentinel.azure-sentinel-solution-securityevents"},
    "crowdstrike-fdr": {"label": "CrowdStrike FDR (8 ASim tables)", "solution": "CrowdStrike Falcon Endpoint Protection",
                        "contentId": "azuresentinel.azure-sentinel-solution-crowdstrikefalconep",
                        "tables": "ASimAuthenticationEventLogs, ASimProcessEventLogs and 6 more ASim tables"},
    "aws-vpcflow": {"label": "AWS VPC Flow Logs", "solution": "AWS VPC Flow Logs", "contentId": ""},
    "zscaler-nss-web": {"label": "Zscaler NSS web logs", "solution": "Zscaler Internet Access", "contentId": "zscaler.zscaler_zia"},
    "syslog-appliances": {"label": "Syslog (ISC BIND, Sophos XG, Veeam)", "solution": "ISC Bind, Sophos XG Firewall, Veeam App",
                          "contentId": "azuresentinel.azure-sentinel-solution-iscbind"},
    # contentId read from the lab workspace's Content hub catalog (contentProductPackages) on 2026-12-01 and 2026-12-02;
    # install approved by the owner 2026-12-03, not yet lab-proven as an install.
    "cisco-umbrella": {"label": "Cisco Umbrella (web, DNS, firewall)", "solution": "CiscoUmbrella",
                       "contentId": "azuresentinel.azure-sentinel-solution-ciscoumbrella",
                       "tables": "CiscoUmbrellaWebTraffic_CL, CiscoUmbrellaDNS_CL, CiscoUmbrellaCloudFirewall_CL"},
    "asim-alert": {"label": "ASIM Alert (Abstract findings)", "solution": "", "contentId": ""},
    "asim-dhcp": {"label": "ASIM DHCP", "solution": "", "contentId": ""},
    "asim-user-management": {"label": "ASIM User Management", "solution": "", "contentId": ""},
}
ABSTRACT_PACKAGE_NAME = "Abstract Security for Microsoft Sentinel"
# The package version, build_content.py VERSION: the Template Spec version follows it (brand audit item 12).
PACKAGE_VERSION = re.search(r'^VERSION = "([^"]+)"', (Path(__file__).resolve().parents[1] / "build_content.py").read_text(), re.M).group(1)

# The further Content hub solutions installContentHubSolutions installs for each vendor option, after the option's own
# solution above: the solutions whose analytics rules read the table that option fills. Chosen from the vendor content
# inventory (tools/sentinel_walkthrough/data/vendor-content.json, built 2026-12-03 from the Azure-Sentinel repository and
# the lab workspace's Content hub catalog): every entry is in that catalog and has at least one analytics rule whose
# verdict for this option is yes or conditional (test_content_hub_solutions_read_our_data). Vendor solutions first, then
# Microsoft's Essentials solutions (their ASIM rules reach the table through Microsoft's per-vendor parsers), then one
# threat-intelligence solution, whose rules also need a threat-intelligence feed in the workspace.
TI_SOLUTION = ("Threat Intelligence (NEW)", "azuresentinel.azure-sentinel-solution-threatintelligence-updated")
ESSENTIALS = {
    "dns": ("DNS Essentials", "azuresentinel.azure-sentinel-solution-dns-domain"),
    "network": ("Network Session Essentials", "azuresentinel.azure-sentinel-solution-networksession"),
    "web": ("Web Session Essentials", "azuresentinel.azure-sentinel-solution-websession-domain"),
    "malware": ("Malware Protection Essentials", "azuresentinel.azure-sentinel-solution-malwareprotection"),
    "endpoint": ("Endpoint Threat Protection Essentials", "azuresentinel.azure-sentinel-solution-endpointthreat"),
    "cloud-identity": ("Cloud Identity Threat Protection Essentials", "azuresentinel.azure-sentinel-solution-cloudthreatdetection"),
    "multi-cloud": ("Multi Cloud Attack Coverage Essentials - Resource Abuse", "azuresentinel.azure-sentinel-solution-multicloudattackcoverage"),
}
PAN_OS = ("Palo Alto PAN-OS", "azuresentinel.azure-sentinel-solution-paloaltopanos")
CISCO_ASA = ("Cisco ASA", "azuresentinel.azure-sentinel-solution-ciscoasa")
HUB_EXTRAS = {
    "csl-cef": [PAN_OS, CISCO_ASA, ESSENTIALS["dns"], ESSENTIALS["network"], ESSENTIALS["web"], TI_SOLUTION],
    "csl-acs": [CISCO_ASA, ESSENTIALS["dns"], ESSENTIALS["network"], ESSENTIALS["web"], TI_SOLUTION],
    "zscaler-nss-web": [ESSENTIALS["web"], TI_SOLUTION],
    "syslog": [ESSENTIALS["network"], ESSENTIALS["malware"], ESSENTIALS["dns"]],
    "syslog-appliances": [("Sophos XG Firewall", "azuresentinel.azure-sentinel-solution-sophosxgfirewall"),
                          ("Veeam App", "veeamsoftware.azure-sentinel-solution-veeamapp")],
    "windows-securityevent": [("Microsoft Active Directory Tier Model", "azuresentinel.azure-sentinel-solution-microsoftadtiermodel"),
                              ESSENTIALS["endpoint"], ESSENTIALS["malware"], ESSENTIALS["network"], TI_SOLUTION],
    "aws-cloudtrail": [ESSENTIALS["multi-cloud"], ESSENTIALS["cloud-identity"], TI_SOLUTION],
    "aws-vpcflow": [ESSENTIALS["network"], TI_SOLUTION],
    "crowdstrike-fdr": [ESSENTIALS["network"], ESSENTIALS["dns"], ESSENTIALS["malware"], TI_SOLUTION],
}


def hub_solutions(option: str) -> list[tuple[str, str]]:
    """(display name, contentId) of every Content hub solution installContentHubSolutions installs for one vendor option:
    the option's own solution(s), then HUB_EXTRAS. A named solution with no recorded contentId keeps an empty id."""
    v = VENDOR_SOLUTIONS[option]
    own = [n.strip() for n in v.get("solution", "").split(",") if n.strip()]
    extras = HUB_EXTRAS.get(option, [])
    out = [(own[0], v.get("contentId", ""))] if own else []
    for name in own[1:]:
        out.append((name, next((i for n, i in extras if n == name), "")))
    out += [(n, i) for n, i in extras if n not in own]
    return out


LAKE_CATEGORIES = [  # common Abstract event.category values (the ASIM route selectors match on these); matched with has
    ("network", "Firewall, flow and connection events. The usual lake candidate: high volume, rarely alerted on."),
    ("web", "Proxy and web-gateway traffic."),
    ("file", "File activity."),
    ("process", "Process activity."),
    ("authentication", "Sign-ins and logons. Usually kept in Analytics for detections, not sent to the lake."),
    ("configuration", "Configuration and change events."),
    ("iam", "Identity and access management changes."),
    ("session", "Session start and end events."),
]
SENTINEL_AUTOMATION_CONTRIBUTOR = "f4c81013-99ee-4d62-a7ee-b3f1f648599a"  # az role definition list, measured 2026-11-08
# The playbooks' two roles (az role definition list --name "<role>" --query "[].name", read 2026-11-12, as playbook-grants.bicep).
SENTINEL_RESPONDER = "3e150937-b8fe-4cfb-8069-0eaf05ecd056"
KEY_VAULT_SECRETS_USER = "4633458b-17de-408a-b874-0445c86b69e6"
# The three Logic Apps the content installs (content/content.json, playbookPrincipalIds).
PLAYBOOKS = [("enrich", "Abstract-Enrich-Incident"), ("verdict", "Abstract-Verdict"), ("tune", "Abstract-Tune-At-Source")]
# The ASIM routes' and the vendor lanes' output streams, and how a lane's dataflow is told apart from another lane's that
# writes the same table: csl-acs is the CommonSecurityLog lane whose transformation names Cisco (its own selection);
# csl-cef's never does, because only lanes after it in lane-precedence.json repeat csl-acs's selection.
LANE_MARKER = {"csl-acs": "cisco"}


def family_markers(vendors: list[dict], order: list[str]) -> dict[str, tuple[str, list[str]]]:
    """For a lane family's rule, how each lane's dataflow is told apart from another lane of the same family that writes the
    same table (csl: three lanes into CommonSecurityLog; syslog: two into Syslog). On a family rule each lane's first `where`
    repeats every earlier lane's selection (main.bicep familyFlows), so a lane is found by a string literal of its own
    selection that no other lane of the group carries, and by the absence of every later lane's literal. The first lane of a
    group may have no literal of its own (csl-cef): it is the flow that carries no later lane's literal. Returns
    {lane: (its literal or '', the later lanes' literals)}; lanes alone on their table are left out."""
    groups: dict[tuple, list[dict]] = {}
    for v in sorted(vendors, key=lambda v: order.index(v["name"])):
        if v.get("family", "main") != "main":
            groups.setdefault((v["family"], v["outputStream"]), []).append(v)
    out = {}
    for lanes in groups.values():
        if len(lanes) < 2:
            continue
        own = {}
        for lane in lanes:
            others = [o["transformKql"].lower() for o in lanes if o is not lane]
            # Inner text of a literal, 5 characters or more and plain, so it sits inside a form string as it is.
            own[lane["name"]] = next((m for m in re.findall(r"'([a-z0-9 :|._&-]{5,})'", lane["selectKql"].lower())
                                      if not any(m in o for o in others)), "")
        for i, lane in enumerate(lanes):
            later = [own[l["name"]] for l in lanes[i + 1:]]
            assert own[lane["name"]] or i == 0, f"no literal tells {lane['name']} apart on its family rule"
            assert all(later), f"a lane after {lane['name']} has no literal of its own"
            out[lane["name"]] = (own[lane["name"]], later)
    return out


def dig(expr: str, path: list[str], leaf: str = "''") -> str:
    """expr.a.b.c with every level coalesced to a filled-in object, so a missing member never stops the form."""
    out = expr
    for i, key in enumerate(path):
        rest = path[i + 1:]
        fallback = leaf
        for k in reversed(rest):
            fallback = "{" + json.dumps(k) + ":" + (fallback if fallback.startswith("{") else '""') + "}"
        fb = f"parse('{fallback}')" if rest else leaf
        out = f"coalesce({out}.{key}, {fb})"
    return out


# Tooltips kept to about 450 characters (the 2026-12-03 audit: longer balloons are hard to read). Lists that do not fit
# live in the controls' option descriptions or a line beside the control.
TOOLTIP = {
    "choice": (
        "What: the parts this deployment sets up; tabs and fields the choice does not use are hidden and not "
        "deployed. When: 'Azure resources + content' for a first install; 'Azure resources only' for the endpoint, "
        "rule and tables alone; 'Content only' adds content where an earlier run made the endpoint, rule and tables; "
        "'Custom' to tick parts. Consequence: a later run can make another choice; parts already deployed stay. "
        "Portal: this resource group > Deployments."
    ),
    "depth": (
        "What: 'Recommended settings' shows what a first install needs and uses Abstract's defaults; 'Show every "
        "setting' adds retention, table plans, and the individual content switches. When: keep recommended unless "
        "you need to tune. Consequence: a hidden setting always sends its default, so switching back never deploys a "
        "value set by mistake. Portal: the template's README describes every setting."
    ),
    "workspaceMode": (
        "What: the Microsoft Sentinel workspace Abstract writes to. When: 'Create new' for a fresh workspace with "
        "Sentinel on; 'Use existing' for one in this resource group that runs Sentinel. Consequence: Abstract's "
        "tables and content are added, selected vendor tables (OktaV2_CL, CrowdStrikeHostsV2_CL, Cisco Umbrella) get "
        "the template's columns even if present; retention, tier and other tables stay. Portal: Microsoft Sentinel > "
        "the workspace > Overview > Resource group."
    ),
    "workspaceExisting": (
        "What: workspaces in this resource group that run Microsoft Sentinel, read live. When: pick the one your SOC "
        "uses. Consequence: the endpoint and rule are made in its region; Abstract's tables and content are added; "
        "selected vendor tables get the template's columns; nothing else changes. Not listed? It is in another "
        "resource group, or Sentinel is off (Microsoft Sentinel > Create > the workspace > Add). Portal: Microsoft "
        "Sentinel lists them."
    ),
    "tags": (
        "What: tags (name and value) for the resources this deployment creates. The picker lists one type, Data "
        "collection rules: tags entered there go on every resource it creates that supports tags (workspace, "
        "endpoint, rules, playbooks, connections and the rest). When: your cost or ownership policy needs tags. "
        "Consequence: an existing workspace keeps its own tags. Portal: each created resource > Tags."
    ),
    "appMode": (
        "What: how the form finds the app allowed to send data. When: 'Pick or register' searches app registrations "
        "or registers one; 'Enter the Object ID' for an app you cannot search, such as a multitenant Abstract app; "
        "'Skip' leaves the grant for later. Consequence: with 'Skip' everything deploys except the role, and no data "
        "arrives until someone grants Monitoring Metrics Publisher on the rule. Portal: Microsoft Entra ID > "
        "Enterprise applications."
    ),
    "principalIdManual": (
        "What: the Object ID of the app's service principal (enterprise application), not its client ID. When: the "
        "picker cannot find the app, or Abstract gave you an Object ID. Consequence: a wrong ID fails the deployment "
        "or grants the role to the wrong identity. Portal: Microsoft Entra ID > Enterprise applications > the app > "
        "Overview > Object ID, or az ad sp show --id <client-id> --query id -o tsv."
    ),
    "appKeyVaultMode": (
        "What: where the script writes the client secret: a new vault (abskv-<hash> or the name below), an existing "
        "Azure RBAC vault in this resource group, or none. When: keep a vault so the secret is never copied by hand. "
        "Consequence: only the secret's URI is in the outputs; without a vault, create the secret in Entra and give "
        "it to Abstract yourself, and the destinations cannot be created. Portal: Key vaults > the vault > Objects > "
        "Secrets."
    ),
    "dcrMode": (
        "What: the rule that receives Abstract's stream and routes each event to its table. When: 'Create new' for a "
        "first install; 'Use existing' only for a rule an earlier run of this solution made. Consequence: deploying "
        "REPLACES its streams, destinations and dataflows and keeps its immutable ID, so Abstract keeps sending "
        "unchanged. Portal: Monitor > Settings > Data Collection Rules."
    ),
    "fallbackTable": (
        "What: which events also go to AbstractEventLogs_CL. When needed: those no vendor, family, ASim or lake table "
        "takes, so each is stored once. Always: every event, as well as its own table. Off: none; an event no other table "
        "takes is dropped. When: keep When needed unless your queries read AbstractEventLogs_CL alone (Always). "
        "Consequence: Always bills mapped events twice; Off loses what no table maps. Portal: Logs, AbstractEventLogs_CL."
    ),
    "excludeAsimFromAbstractTable": (
        "What: an event a vendor table or ASim table stores is not also written to AbstractEventLogs_CL, so it is "
        "stored and billed once; works with vendor tables, ASIM, or both. When: on, unless your own report needs a "
        "second copy. Consequence: your queries that read only AbstractEventLogs_CL stop seeing those events; this "
        "solution's rules and parser read the other tables too. Portal: Log Analytics workspace > Logs, "
        "AbstractEventLogs_CL."
    ),
    "nativeVendors": (
        "What: vendors whose own Sentinel table Abstract also fills, so the vendor's Microsoft solution reads "
        "Abstract data unchanged. When: you use that solution and no Microsoft connector already collects the vendor, "
        "or events arrive twice. Consequence: one dataflow per table (CrowdStrike FDR: nine); an event goes to one "
        "vendor table, the first in the order shown below the list. Portal: Microsoft Sentinel > Content hub, the "
        "vendor's solution."
    ),
    "installContentHubSolutions": (
        "What: installs from Content hub each selected vendor's Microsoft solution and the solutions whose rules read "
        "its table (listed below). When: unless already installed. Consequence: connector pages, rule templates, "
        "hunting queries, workbooks and parsers; no rule, table or polling connector. Vendors with none are in output "
        "contentHubSkippedLanes. Runs a script with Microsoft Sentinel Contributor here. Portal: Microsoft Sentinel > "
        "Content hub > Installed."
    ),
    "laneFamilies": (
        "What: families of vendor tables that get a Data Collection Rule of their own on the same endpoint (each "
        "family's vendors are in its description). When: the main rule nears 20 dataflows, and always for a "
        "family-only vendor. Consequence: each family rule needs its own Abstract destination (output "
        "laneDataCollectionRules) and keeps only what its vendor tables select; empty keeps all on the main rule. "
        "Portal: Monitor > Data Collection Rules, <main rule>-<family>."
    ),
    "matchLaneKey": (
        "What: a record whose ext.abstract_lane names a vendor-table route on this rule (okta, crowdstrike-fdr-auth) "
        "goes to that table whatever its conditions say; a SET_FIELD function sets it. When: once your Abstract "
        "routes stamp the field. Consequence: longer transformations, the table's later checks still apply and a "
        "stamped record it refuses is stored nowhere; unstamped records route as before. Portal: Logs, "
        "AbstractEventLogs_CL | where isnotempty(ext.abstract_lane)."
    ),
    "dpRule": (
        "What: the Abstract Data Collection Rules in this resource group (they declare Custom-AbstractEventLogs_CL), "
        "read live. When: pick the one the earlier deployment made (abstract-dcr unless renamed), or the last entry "
        "to answer the questions yourself. Consequence: the form reads its dataflows and sends the matching ASIM, "
        "store-once and vendor settings, so the parser reads the same tables. Portal: Monitor > Settings > Data "
        "Collection Rules."
    ),
    "ctExcludeAsim": (
        "What: whether that deployment had Store each event once on (Data collection tab). It must describe what that deployment set: "
        "the parser reads the ASim tables and the main rule's vendor tables only with it on. When: the form could not read "
        "the rule. Consequence: a wrong answer makes the parser miss those events or count them twice. Portal: Log "
        "Analytics workspace > Logs, query AbstractEventLogs_CL."
    ),
    "ctLaneFamilies": (
        "What: the families that deployment gave a family rule (Vendor tables tab). A family rule keeps its vendors' "
        "events only in their tables, so the parser reads them whatever the store-once settings. When: the form could "
        "not read the rule; each family-only vendor above needs its family here. Consequence: a family left out makes "
        "the parser miss its tables. Portal: Monitor > Data Collection Rules, rules named <main rule>-<family>."
    ),
    "apiKeyMode": (
        "What: where the playbooks read the Abstract API key: stored now in a new or existing vault here, a secret "
        "you made, or 'Later'. When: the first two if you have the key. Consequence: a stored key is a secure "
        "parameter only, and each playbook gets Key Vault Secrets User on it; Responder is granted in every mode; "
        "with no key the playbooks only comment that it is missing; on a rerun Later keeps the current secret. "
        "Portal: Key vaults > the vault > Objects > Secrets."
    ),
    "kvNameNew": (
        "What: the vault this deployment creates, with Azure RBAC, soft delete and purge protection. When: a first "
        "install; follow your naming standard. Consequence: unique across Azure and fixed; a deleted vault keeps its "
        "name 7 days; a vault already here is refused (recreating resets its network settings). The form checks the "
        "name with Azure and the deleted vaults as you type. Portal: Key vaults, and Key vaults > Manage deleted "
        "vaults."
    ),
    "grantPlaybookRoles": (
        "What: gives each playbook Key Vault Secrets User on this secret only and Microsoft Sentinel Responder on the "
        "workspace. When: keep on unless another process grants roles. Consequence: needs Owner or User Access "
        "Administrator here; cleared, the playbooks fail until both are granted. A role already held from an outside "
        "assignment is skipped for all three (RoleAssignmentExists). Portal: the secret, and the workspace > Access "
        "control (IAM)."
    ),
}

TOOLTIP_SUFFIX = {
    "dceNameNew": "When: a first install. Portal: Monitor > Settings > Data Collection Endpoints.",
    "dceExisting": "When: re-running over an endpoint an earlier run created. Portal: Monitor > Settings > Data Collection Endpoints.",
    "dcrNameNew": "When: a first install. Portal: Monitor > Settings > Data Collection Rules.",
    "dcrExisting": "When: re-running over a rule an earlier run created. Portal: Monitor > Settings > Data Collection Rules.",
    "enableAsim": "Portal: Log Analytics workspace > Tables, the ASim tables.",
    "asimSchemas": "When: keep all eight unless a Microsoft connector already fills a schema. Portal: Log Analytics workspace > Tables.",
    "enableLake": "Portal: Log Analytics workspace > Tables.",
    "lakeTableName": "When: change the name only if your naming standard needs it.",
    "lakeCategories": "When: pick categories no analytics rule reads. Portal: Log Analytics workspace > Tables > the lake table.",
    "lakeCategoriesOther": "Consequence: a category nothing sets matches no events. Portal: your Abstract pipeline, field event.category.",
    "lakeRetentionDays": "When: set it to your retention policy.",
    "deployDataConnectors": "When: keep on unless you do not want the tile.",
    "deployParsers": "When: keep on if you use the hunting queries.",
    "deployAnalyticsRules": "When: keep on. Portal: Microsoft Sentinel > Analytics.",
    "enabledAnalyticsRules": "Portal: Microsoft Sentinel > Analytics.",
    "enableAutomationRules": "When: turn on once you have read what each rule does. Portal: Microsoft Sentinel > Automation.",
    "deployHuntingQueries": "When: keep on. Consequence: none on data; queries run only when someone opens them.",
    "deployWorkbooks": "When: keep on. Consequence: none on data; opened on demand.",
    "deployAutomationRules": "When: keep on. Portal: Microsoft Sentinel > Automation.",
    "deployPlaybooks": "When: keep on if you plan to use them; clear to install only the package and content.",
    "baseUrlChoice": "Consequence: a wrong URL makes every playbook call fail. Portal: the URL you sign in to Abstract with.",
    "baseUrlOther": "When: only if Abstract gave you another environment. Consequence: every playbook call goes to this URL. Portal: Logic app > Parameters.",
    "abstractVendorAccountId": "Consequence: the Abstract API refuses calls without it, so the playbooks fail until it is set.",
    "kvMode": "When: you chose 'I already have a secret' above. Portal: Key vaults > the vault > Objects > Secrets.",
    "kvSelector": "When: keep the API key in one vault you control. Portal: Key vaults.",
    "kvSecret": "When: pick the secret that holds the Abstract API key. Portal: Key vault > Objects > Secrets.",
    "kvUriManual": "When: the vault cannot be listed from this form. Consequence: a wrong URI fails at the first Abstract call of each playbook.",
    "lookbackHours": "When: 24 hours suits most SOCs. Portal: Logic app > Parameters.",
    "verdictConfidenceThreshold": "When: keep 80 until you have reviewed ASTRO's verdicts for a while. Portal: Logic app Abstract-Verdict > Parameters.",
    "verdictCloseBenign": "When: once you trust ASTRO's benign verdicts at this confidence. Portal: Logic app Abstract-Verdict > Parameters.",
    "deployPlaybookAutomationRules": "When: only after the role above has been granted. Portal: Microsoft Sentinel > Automation.",
}


# Outputs with one value when this run deploys the data plane and another when it does not: name -> (data plane tabs,
# existing data plane). Filled by build(); preset() keeps the branch its tabs have.
DUAL: dict[str, tuple[str, str]] = {}
# The API key outputs: name -> (the destinations' expression, the Playbooks tab's). See build() and preset().
KEY_DUAL: dict[str, tuple[str, str]] = {}
DEST_APP = "steps('app').createAbstractDestination"
DEST_SECRET_NAME = "coalesce(steps('app').destKeySecretName, 'abstract-api-key')"
# Sub-expressions that read the Abstract app tab from other tabs, with the value they take when that tab is not in a
# preset form (no destinations then). Filled by build().
DEST_SUBS: list[tuple[str, str]] = []


def build() -> tuple[list, list, dict, str]:
    routes = json.loads(ASIM_ROUTES.read_text())["routes"]
    vendors = json.loads(VENDORS.read_text())["vendors"] + json.loads((SOLUTION / "content" / "native-lanes.generated.json").read_text())["lanes"]
    missing = sorted(set(r["name"] for r in routes) ^ set(ASIM_TEXT))
    assert not missing, f"ASIM_TEXT is out of step with the generated routes: {missing}"
    unknown = sorted(set(v.get("option", v["name"]) for v in vendors) - set(VENDOR_SOLUTIONS))
    assert not unknown, f"VENDOR_SOLUTIONS lacks {unknown}"

    # -------------------------------------------------------------------------------------------- Basics
    ws_query = (
        "concat('resources | where subscriptionId =~ \"', @SUB@, '\" and type =~ \"microsoft.operationalinsights/workspaces\" and resourceGroup =~ \"', "
        "@RGNAME@, '\" | project name, location, id = tolower(id), retention = toint(properties.retentionInDays), "
        "sku = tostring(properties.sku.name) | join kind=leftouter (resources | where type =~ "
        "\"microsoft.operationsmanagement/solutions\" and name startswith \"SecurityInsights(\" | project id = "
        "tolower(tostring(properties.workspaceResourceId)), hasSentinel = 1) on id | extend sentinel = iff(isnotnull(hasSentinel), \"yes\", \"no\") | "
        "project name, location, retention, sku, sentinel | order by name asc')"
    )
    ws_items = (
        f"[if(empty({SENTINEL_ROWS}), parse('[{{\"label\":\"No workspace in this resource group runs Microsoft Sentinel\","
        f"\"value\":\"\"}}]'), map({SENTINEL_ROWS}, (w) => parse(concat('{{\"label\":\"', w.name, '\",\"description\":\"', "
        f"w.location, ', retention ', string(w.retention), ' days, ', w.sku, ' pricing, Microsoft Sentinel on\",\"value\":\"', "
        f"w.name, '\"}}'))))]"
    )
    basics = [
        textblock("intro",
                  "Pick what to set up below, and the form shows only the tabs and fields that choice needs. The full set "
                  "is the Log Analytics workspace (new or yours), the Data Collection Endpoint and Rule Abstract sends to, "
                  "the AbstractEventLogs_CL table, optional routes into the Microsoft ASIM tables, a data-lake table and "
                  "vendor tables, the Abstract content (data connector page, parser, analytics rules, hunting queries, "
                  "workbooks, playbooks and automation rules). Have ready: "
                  "Contributor and User Access Administrator (or Owner) on the resource group, and the Abstract app "
                  "registration if Abstract has already given you one."),
        api("wsApi", arg_post(ws_query)),
        options("workspaceMode", "Log Analytics workspace",
                TOOLTIP["workspaceMode"],
                [("Create new", "new"), ("Use existing", "existing")], "Create new", visible=f"[{DP_ON}]"),
        textbox("workspaceNameNew", "New workspace name",
                "What: the name of the new Log Analytics workspace. When: leave empty and the deployment names it "
                "abstract-sentinel-<unique suffix>. Consequence: the name cannot be changed later. 4 to 63 letters, "
                "digits and hyphens. The form checks it against the workspaces already in this resource group. Portal: "
                "Log Analytics workspaces lists the names in use.",
                placeholder="Leave empty to generate abstract-sentinel-<suffix>",
                visible=f"[{IS_NEW_WS}]",
                validations=[
                    {"regex": "^$|^[A-Za-z0-9][A-Za-z0-9-]{2,61}[A-Za-z0-9]$",
                     "message": "4 to 63 letters, digits and hyphens, starting and ending with a letter or digit."},
                    {"isValid": f"[or(empty({B('workspaceNameNew')}), empty(filter({WS_ROWS}, (w) => equals(toLower(w.name), "
                                f"toLower({B('workspaceNameNew')})))))]",
                     "message": "A workspace with this name is already in this resource group. Choose 'Use existing' "
                                "instead, or pick another name: creating it again would update that workspace."},
                ]),
        {"name": "workspaceRetentionDays", "type": "Microsoft.Common.Slider", "label": "Retention of the new workspace",
         "subLabel": "days", "min": 7, "max": 730, "step": 1, "defaultValue": 90, "showStepMarkers": False,
         "toolTip": "What: how long the new workspace keeps data in its interactive (Analytics) tier. When: 90 days "
                    "is included in the Microsoft Sentinel price; longer costs per GB per month. Consequence: applies to "
                    "the new workspace only. Portal: change it later in Log Analytics workspace > Usage and estimated costs > "
                    "Data retention.",
         "visible": f"[{IS_NEW_WS}]"},
        dropdown("workspaceExisting", "Existing Microsoft Sentinel workspace",
                 TOOLTIP["workspaceExisting"],
                 ws_items, visible=f"[not({IS_NEW_WS})]", filter_=True),
        info("noSentinel",
             f"[concat('No workspace in resource group ', @RGNAME@, ' runs Microsoft Sentinel. Choose Create new, or start "
             f"again with the resource group that holds your Sentinel workspace. ', string(length({WS_ROWS})), ' workspace(s) "
             f"without Microsoft Sentinel were found here and are not offered.')]",
             icon="Warning", visible=f"[and(not({IS_NEW_WS}), empty({SENTINEL_ROWS}))]"),
        blocker("noWorkspaceBlock", "Workspace required", "No workspace in this resource group runs Microsoft Sentinel. Choose Create new, or start again with the resource group that holds it.",
                f"[and(not({IS_NEW_WS}), empty({SENTINEL_ROWS}))]", placeholder=EMPTY_LIST_PLACEHOLDER),
        info("existingRegion",
             f"[concat('Region of ', coalesce({B('workspaceExisting')}, ''), ': ', coalesce({WS_ROW}.location, 'unknown'), "
             f"'. The Data Collection Endpoint and Rule are created in this region (Azure requires them to match the "
             f"workspace), whatever region is selected above.')]",
             visible=f"[and(not({IS_NEW_WS}), not(empty({B('workspaceExisting')})))]"),
        textblock("tagsInfo", "Tags: enter them under Data collection rules, the one type the tag picker lists. The deployment "
                  "puts the same tags on every resource it creates that supports tags, not only the rules.",
                  visible=f"[{ADV_ON}]"),
        {"name": "tags", "type": "Microsoft.Common.TagsByResource",
         "resources": ["Microsoft.Insights/dataCollectionRules"],
         "toolTip": TOOLTIP["tags"],
         "visible": True},
    ]

    # -------------------------------------------------------------------------------------------- Abstract app
    sp = "steps('app').sp"
    # Microsoft Learn (microsoft-common-serviceprincipalselector, read 2026-12-03): with no selection the control returns
    # newOrExisting 'new' and objectId ['<default guid>']; after "Create new" OR picking an app it returns 'existing'. The
    # form therefore reads the object ID itself, so a portal build that reports a registered app as 'new' still grants.
    sp_obj = f"coalesce(first(coalesce({sp}.objectId, parse('[]'))), '')"
    sp_has_app = f"and(equals(steps('app').appMode, 'picker'), not(empty({sp_obj})), not(equals({sp_obj}, '<default guid>')))"
    sp_app_id = f"coalesce({sp}.appId, '')"
    dest = DEST_APP
    script = "equals(steps('app').appMode, 'script')"
    d_vaults = "coalesce(steps('app').destKvListApi.value, parse('[]'))"
    d_kv_row = SAFE(f"first(filter({d_vaults}, (v) => equals(toLower(v.name), toLower(coalesce(steps('app').destKvExisting, '')))))")
    d_kv_policy = (f"and({dest}, equals(steps('app').destKeyMode, 'existing'), not(empty(coalesce(steps('app').destKvExisting, ''))), "
                   f"not(coalesce({d_kv_row}.properties.enableRbacAuthorization, bool('false'))))")
    client_vault = "first(split(replace(toLower(coalesce(steps('app').clientSecretUri, '')), 'https://', ''), '.'))"
    client_vault_ok = (f"filter({d_vaults}, (v) => and(equals(toLower(v.name), {client_vault}), "
                       f"coalesce(v.properties.enableRbacAuthorization, bool('false'))))")
    app = [
        info("appInfo",
             "Abstract sends data as a Microsoft Entra ID app registration through the Logs Ingestion API. The deployment "
             "gives that app's service principal one role, Monitoring Metrics Publisher, on the Data Collection Rule "
             "only: nothing on the workspace, the subscription or any other resource. Afterwards, enter the app's "
             "Application (client) ID, a client secret and your tenant ID in the Abstract Azure Sentinel Destination."),
        options("appMode", "How to identify the Abstract app",
                TOOLTIP["appMode"],
                [("Pick or register", "picker"), ("Enter the Object ID", "manual"),
                 ("Create it with a deployment script", "script"), ("Skip: grant the role later", "skip")],
                "Pick or register"),
        {"name": "sp", "type": "Microsoft.Common.ServicePrincipalSelector",
         "label": {"password": "Client secret (not used by this deployment)", "certificateThumbprint": "Certificate thumbprint (not used)",
                   "authenticationType": "Authentication type", "sectionHeader": "Abstract app registration"},
         "toolTip": {"password": "What: the selector picks the app registration Abstract signs in as, or registers a new one, "
                                 "and passes its service principal Object ID to the deployment. It always asks for this "
                                 "credential too; the deployment does not read or store it. When: you registered the app "
                                 "yourself: select Change selection and pick it by its name. Consequence: with no app picked, "
                                 "Monitoring Metrics Publisher is not granted and Abstract cannot send until someone grants it. Create the app's client "
                                 "secret in Microsoft Entra ID > App registrations > the app > Certificates & secrets, and "
                                 "enter it in Abstract, not here. Portal: Microsoft Entra ID > App registrations.",
                     "certificateThumbprint": "Not used by this template.",
                     "authenticationType": "Not used by this template; leave Password."},
         "defaultValue": {"principalId": "<default guid>", "name": "(no app selected)"},
         "constraints": {"required": False},
         "options": {"hideCertificate": True},
         "visible": "[equals(steps('app').appMode, 'picker')]"},
        info("spNone",
             "No app is selected yet. Select 'Change selection' to search your app registrations or register a new one. "
             "If you continue without one, the deployment skips the role grant.",
             icon="Warning", visible=f"[and(equals(steps('app').appMode, 'picker'), not({sp_has_app}))]"),
        info("spChosen",
             f"[concat('Selected app: Application (client) ID ', coalesce({sp}.appId, ''), ', service principal Object ID ', "
             f"{sp_obj}, '. The deployment grants Monitoring Metrics Publisher on the Data "
             f"Collection Rule to this Object ID. Enter the Application (client) ID in Abstract.')]",
             visible=f"[{sp_has_app}]"),
        textbox("principalIdManual", "Service principal Object ID",
                TOOLTIP["principalIdManual"],
                placeholder="00000000-0000-0000-0000-000000000000", required=True,
                visible="[equals(steps('app').appMode, 'manual')]",
                validations=[{"regex": "^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$",
                              "message": "A GUID such as 00000000-0000-0000-0000-000000000000."}]),
        info("appScriptInfo",
             "The deployment registers the app, its service principal and a client secret with a deployment script (the "
             "script of the azure-destination-sentinel-app-by-script template), and grants the new service principal "
             "Monitoring Metrics Publisher on every Data Collection Rule. Before you continue: (1) a user-assigned managed "
             "identity that a Global Administrator has granted the Microsoft Graph application permission "
             "Application.ReadWrite.All, with admin consent. It can add a credential to any app in the tenant, so treat it "
             "as tier-0 and remove the permission after onboarding. (2) Deployment scripts run in Azure Container Instances "
             "with a storage account Azure creates in this resource group: an Azure Policy that denies those blocks the "
             "deployment. The client secret goes into Key Vault and is never shown in the deployment.",
             icon="Warning", visible="[equals(steps('app').appMode, 'script')]"),
        textbox("appIdentityId", "Resource ID of the app-creation identity",
                "What: the user-assigned managed identity the script runs as. When: it must already hold Microsoft Graph "
                "Application.ReadWrite.All with admin consent. Consequence: without that permission the script stops with "
                "'cannot list app registrations' and nothing is created in Entra. Portal: Managed Identities > the identity "
                "> Properties > Resource ID.",
                placeholder="/subscriptions/.../providers/Microsoft.ManagedIdentity/userAssignedIdentities/abstract-app-creator",
                required=True, visible="[equals(steps('app').appMode, 'script')]",
                validations=[{"regex": "^/subscriptions/[^/]+/resource[Gg]roups/[^/]+/providers/Microsoft\\.ManagedIdentity/userAssignedIdentities/[^/]+$",
                              "message": "The full resource ID of a user-assigned managed identity."}]),
        textbox("appDisplayName", "Name of the new app registration",
                "What: the display name of the app the script registers. When: keep the default unless your naming standard "
                "says otherwise. Consequence: a rerun finds the app again by this name; an app of this name that this script "
                "did not create stops the deployment rather than being reused. Portal: Microsoft Entra ID > App registrations.",
                default="Abstract-Sentinel-App", required=True, visible="[equals(steps('app').appMode, 'script')]",
                validations=[{"regex": "^[^'\"]{1,120}$", "message": "1 to 120 characters, without quotes."}]),
        options("appKeyVaultMode", "Where to keep the app's client secret",
                TOOLTIP["appKeyVaultMode"],
                [("In a new Key Vault", "Create"), ("In an existing Key Vault in this resource group", "Existing"),
                 ("Do not create a secret", "None")], "In a new Key Vault", visible="[equals(steps('app').appMode, 'script')]"),
        textbox("appKeyVaultName", "Key Vault name for the client secret",
                "What: the vault for the client secret. When: a new vault: leave empty for abskv-<hash>; an existing vault: "
                "its exact name in this resource group. Consequence: a new vault has purge protection, so its name stays "
                "reserved for 7 days after a delete. Portal: Key vaults.",
                placeholder="Leave empty for abskv-<hash> (new vault only)",
                required="[equals(steps('app').appKeyVaultMode, 'Existing')]",
                visible="[and(equals(steps('app').appMode, 'script'), not(equals(steps('app').appKeyVaultMode, 'None')))]",
                validations=[{"regex": "^$|^[A-Za-z][A-Za-z0-9-]{1,22}[A-Za-z0-9]$", "message": "3 to 24 letters, digits and hyphens."},
                             {"isValid": "[or(not(equals(steps('app').appKeyVaultMode, 'Existing')), not(empty(steps('app').appKeyVaultName)))]",
                              "message": "Name the existing vault."}]),
        # ------------------------------------------------------------------ The Abstract destinations (data plane side)
        # On this tab, not Playbooks: the destinations need the rule this deployment makes, not the playbooks, so an
        # Azure-resources-only run can create them, and a content-only run is never offered them. Everything they need is
        # asked here, so the dataplane preset (no Playbooks tab) works too.
        info("destInfo",
             "Abstract destinations: tick the box below and the deployment also creates, through the Abstract API, the "
             "Abstract Azure Sentinel Destination for the Data Collection Rule (and one per family rule), filled in. It "
             "needs your Abstract vendor account ID, an Abstract API key (stored in Key Vault here), and the app's client "
             "ID and client secret."),
        checkbox("createAbstractDestination", "Also create the Abstract destinations",
                 "What: creates the Abstract Azure Sentinel Destination for the main Data Collection Rule and one for each "
                 "family rule, through the Abstract API, with every value filled in. When: you have an Abstract API key and "
                 "your vendor account ID to hand. Consequence: a destination with the same name is updated in place; a "
                 "name used twice in Abstract stops the deployment. No routes are created. Portal: in Abstract, Pipelines > "
                 "Integrations > Configured.",
                 default=False),
        blocker("destNoAppBlock", "App needed", "The destinations need the app: choose Pick or register, Enter the Object ID, "
                "or Create it with a deployment script above, or clear Also create the Abstract destinations.",
                f"[and({dest}, equals(steps('app').appMode, 'skip'))]"),
        blocker("destNoPickBlock", "Pick the app", "The destinations need the app: select Change selection above and pick or "
                "register it, or clear Also create the Abstract destinations.",
                f"[and({dest}, equals(steps('app').appMode, 'picker'), not({sp_has_app}))]"),
        blocker("destScriptNoVaultBlock", "Client secret vault needed", "With a deployment script, the destinations read the "
                "client secret from Key Vault: choose In a new or In an existing Key Vault above.",
                f"[and({dest}, {script}, equals(steps('app').appKeyVaultMode, 'None'))]"),
        textbox("destVendorAccountId", "Abstract vendor account ID",
                "What: your Abstract tenant's vendor account ID. When: always, for the destinations; the playbooks use it "
                "too. Consequence: the Abstract API refuses calls without it. Portal: in Abstract, your account settings.",
                required=True, visible=f"[{dest}]",
                validations=[{"regex": "^[A-Za-z0-9_-]{1,64}$", "message": "Letters, digits, underscores and hyphens."}]),
        info("destClientIdPicked", f"[concat('Application (client) ID for the destinations: ', {sp_app_id}, ', from the app "
             f"selected above.')]", visible=f"[and({dest}, {sp_has_app})]"),
        textbox("abstractClientId", "Application (client) ID of the Abstract app",
                "What: the client ID Abstract signs in with. When: the app is given by its Object ID above. Consequence: "
                "every destination uses it; it is not the Object ID. Portal: Microsoft Entra ID > App registrations > the "
                "app > Overview > Application (client) ID.",
                placeholder="00000000-0000-0000-0000-000000000000", required=True,
                visible=f"[and({dest}, equals(steps('app').appMode, 'manual'))]",
                validations=[{"regex": "^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$",
                              "message": "A GUID such as 00000000-0000-0000-0000-000000000000."}]),
        options("clientSecretMode", "Client secret of the Abstract app",
                "What: how the destinations get the app's client secret. When: 'Type it here' for a secret you have; 'It is "
                "in Key Vault' for one already stored in a vault in this resource group. Consequence: a typed secret travels "
                "as a secure parameter only; a stored one is read by the deployment's script identity. Portal: Microsoft "
                "Entra ID > App registrations > the app > Certificates & secrets.",
                [("Type it here", "typed"), ("It is in Key Vault", "kv")], "Type it here",
                visible=f"[and({dest}, not({script}))]"),
        {"name": "abstractClientSecret", "type": "Microsoft.Common.PasswordBox",
         "label": {"password": "Client secret of the Abstract app", "confirmPassword": "Confirm the client secret"},
         "toolTip": "What: the client secret Abstract signs in with. When: you have it to hand. Consequence: sent to the "
                    "template as a secure parameter only, never in the outputs or the deployment history. Portal: Microsoft "
                    "Entra ID > App registrations > the app > Certificates & secrets.",
         "constraints": {"required": True},
         "options": {"hideConfirmation": False},
         "visible": f"[and({dest}, not({script}), equals(steps('app').clientSecretMode, 'typed'))]"},
        textbox("clientSecretUri", "Key Vault secret holding the client secret",
                "What: the secret's identifier, without a version or ?api-version. When: the vault is in this resource group "
                "and uses Azure RBAC. Consequence: the deployment gives its script identity Key Vault Secrets User on this "
                "secret only. Portal: Key vaults > the vault > Objects > Secrets > the secret > Secret Identifier.",
                placeholder="https://<vault>.vault.azure.net/secrets/<name>", required=True,
                visible=f"[and({dest}, not({script}), equals(steps('app').clientSecretMode, 'kv'))]",
                validations=[{"regex": "^https://[A-Za-z][A-Za-z0-9-]{1,22}[A-Za-z0-9]\\.vault\\.azure\\.net/secrets/[A-Za-z0-9-]{1,127}$",
                              "message": "https://<vault>.vault.azure.net/secrets/<name>, with no version and no ?api-version."},
                             {"isValid": f"[not(empty({client_vault_ok}))]",
                              "message": "That vault is not in this resource group, or it uses access policies: the deployment "
                                         "grants Key Vault Secrets User, which only an Azure RBAC vault honours."}]),
        options("destKeyMode", "Where to store the Abstract API key",
                "What: the destinations, and the playbooks if installed, read the Abstract API key from a Key Vault secret. "
                "When: 'In a new Key Vault' for a first install. Consequence: the key travels only as a secure parameter; "
                "the deployment grants the readers their role on that secret. Portal: Key vaults > the vault > Objects > Secrets.",
                [("In a new Key Vault", "create"), ("In an existing Key Vault in this resource group", "existing")],
                "In a new Key Vault", visible=f"[{dest}]"),
        {"name": "destApiKey", "type": "Microsoft.Common.PasswordBox",
         "label": {"password": "Abstract API key", "confirmPassword": "Confirm the Abstract API key"},
         "toolTip": "What: the Abstract API key the destinations are created with, written as a Key Vault secret. When: "
                    "have the key Abstract issued for your tenant. Consequence: anyone who can read the secret can call the "
                    "Abstract API as your tenant. Portal: Key vaults > the vault > Objects > Secrets.",
         "constraints": {"required": True, "regex": "^\\S+$", "validationMessage": "The key as Abstract gave it, with no spaces."},
         "options": {"hideConfirmation": False}, "visible": f"[{dest}]"},
        api("destKvListApi", {"method": "GET", "path": f"[concat({RGID}, '/providers/Microsoft.KeyVault/vaults?api-version=2023-07-01')]"}),
        api("destKvDeletedApi", {"method": "GET",
                                 "path": "[concat('/subscriptions/', @SUB@, '/providers/Microsoft.KeyVault/deletedVaults?api-version=2023-07-01')]"}),
        api("destKvNameApi", {"method": "POST",
                              "path": "[concat('/subscriptions/', @SUB@, '/providers/Microsoft.KeyVault/checkNameAvailability?api-version=2023-07-01')]",
                              "body": {"name": "[coalesce(steps('app').destKvNameNew, 'abskvs-placeholder')]", "type": "Microsoft.KeyVault/vaults"}}),
        textbox("destKvNameNew", "New Key Vault name",
                "What: the vault this deployment creates for the key, with Azure RBAC, soft delete and purge protection. "
                "When: a first install. Consequence: the name is unique across Azure and stays reserved 7 days after a "
                "delete. Portal: Key vaults, and Key vaults > Manage deleted vaults.",
                placeholder="abstract-sentinel-kv", required=True, visible=f"[and({dest}, equals(steps('app').destKeyMode, 'create'))]",
                validations=kv_name_rules("steps('app').destKvNameNew", d_vaults, "steps('app').destKvDeletedApi",
                                          "steps('app').destKvNameApi")),
        dropdown("destKvExisting", "Existing Key Vault in this resource group",
                 "What: the Key Vaults in this resource group, read live, each marked with its permission model. When: pick "
                 "the vault your team keeps integration secrets in. Consequence: the key is written as a new secret (or a new "
                 "version). Portal: Key vaults, filtered to this resource group.",
                 kv_items_for(d_vaults), visible=f"[and({dest}, equals(steps('app').destKeyMode, 'existing'))]", filter_=True),
        blocker("destNoKvBlock", "Key Vault required", "There is no Key Vault in this resource group. Choose 'In a new Key Vault'.",
                f"[and({dest}, equals(steps('app').destKeyMode, 'existing'), empty({d_vaults}))]"),
        info("destKvPolicies", "This vault uses access policies, not Azure RBAC. The destinations' script identity is granted "
             "Key Vault Secrets User on the key, which such a vault ignores, so the script could not read the key and the "
             "deployment would fail. Pick a vault that uses Azure RBAC, or choose 'In a new Key Vault'.",
             icon="Error", visible=f"[{d_kv_policy}]"),
        blocker("destKvPolicyBlock", "RBAC vault needed", "Pick a vault that uses Azure RBAC, or choose 'In a new Key Vault'.",
                f"[{d_kv_policy}]"),
        textbox("destKeySecretName", "Secret name",
                "What: the name of the secret that holds the key. When: keep abstract-api-key unless your naming standard "
                "says otherwise. Consequence: a secret of that name gets a new version. Portal: Key vaults > the vault > "
                "Objects > Secrets.",
                default="abstract-api-key", required=True, visible=f"[{dest}]",
                validations=[{"regex": "^[0-9A-Za-z-]{1,127}$", "message": "1 to 127 letters, digits and hyphens."}]),
        dropdown("destBaseUrlChoice", "Abstract environment",
                 "What: which Abstract API the deployment creates the destinations through (and the playbooks call). When: "
                 "Abstract tells you if your tenant is elsewhere. Consequence: the wrong environment refuses the key. Portal: "
                 "the URL you sign in to Abstract with.",
                 [{"label": "Abstract production (api.abstractsecurity.app)", "value": "https://api.abstractsecurity.app"},
                  {"label": "Another Abstract environment", "value": "other"}],
                 default="Abstract production (api.abstractsecurity.app)", visible=f"[{dest}]"),
        textbox("destBaseUrlOther", "Abstract API base URL",
                "What: the HTTPS base URL of the Abstract API, as Abstract gave it to you, without a trailing slash. When: only "
                "for another Abstract environment. Consequence: the destinations are created there. Portal: none; Abstract "
                "gives it to you.",
                placeholder="https://api.example.abstractsecurity.app", required=True,
                visible=f"[and({dest}, equals(steps('app').destBaseUrlChoice, 'other'))]",
                validations=[{"regex": "^https://[A-Za-z0-9.-]+(:[0-9]+)?$", "message": "An https:// URL with no path or trailing slash."}]),
        textbox("abstractDestinationName", "Destination name in Abstract",
                "What: the name of the main rule's destination; each family rule's is this name plus -<family>. When: "
                "leave empty for sentinel-<workspace name>. Consequence: a rerun finds the destination by this name, so keep "
                "it. Portal: in Abstract, Pipelines > Integrations > Configured.",
                placeholder="Leave empty for sentinel-<workspace name>", visible=f"[{dest}]",
                validations=[{"regex": "^$|^[A-Za-z0-9][A-Za-z0-9 ._-]{0,100}$", "message": "Letters, digits, spaces, dots, underscores and hyphens."}]),
        checkbox("abstractDestinationActive", "Create the destinations switched on",
                 "What: whether a new destination starts active. When: clear it for a staged roll-out, or when the Abstract "
                 "instance is near its cap on active configurations. Consequence: an existing destination keeps its state. "
                 "Portal: in Abstract, the destination's Active switch.",
                 default=True, visible=f"[{dest}]"),
        textbox("abstractIntegrationId", "Abstract integration version",
                "What: the Azure Sentinel Destination version the destinations use. When: keep the pinned default so a rerun "
                "is repeatable; enter latest for the newest version. Consequence: an update never changes an existing "
                "destination's version. Portal: in Abstract, Pipelines > Integrations > Available.",
                default="default.azure_sentinel_destination.0_1_1", required=True, visible=f"[{dest}]",
                validations=[{"regex": "^(latest|default\\.azure_sentinel_destination\\.[0-9_]+)$",
                              "message": "latest, or default.azure_sentinel_destination.<version>."}]),
    ]

    # -------------------------------------------------------------------------------------------- Data collection
    dc_query = (
        "concat('resources | where subscriptionId =~ \"', @SUB@, '\" and resourceGroup =~ \"', @RGNAME@, '\" and type in~ (\"microsoft.insights/datacollectionendpoints\", "
        "\"microsoft.insights/datacollectionrules\") | project name, location, dcKind = iff(type =~ "
        "\"microsoft.insights/datacollectionendpoints\", \"dce\", \"dcr\"), isAbstract = iff(isnotnull(properties.streamDeclarations[\"Custom-AbstractEventLogs_CL\"]), \"yes\", \"no\"), "
        "flows = coalesce(array_length(properties.dataFlows), 0), laneFamily = tostring(tags[\"abstract-lane-family\"]), "
        "mainRule = tostring(tags[\"abstract-main-rule\"]) | order by name asc')"
    )
    dc_rows = "coalesce(steps('collection').dcApi.data, parse('[]'))"
    dces = f"filter({dc_rows}, (r) => equals(r.dcKind, 'dce'))"
    dcrs = f"filter({dc_rows}, (r) => equals(r.dcKind, 'dcr'))"
    dce_new = "equals(steps('collection').dceMode, 'new')"
    dcr_new = "equals(steps('collection').dcrMode, 'new')"
    dce_name = "if(equals(steps('collection').dceMode, 'new'), steps('collection').dceNameNew, steps('collection').dceExisting)"
    dcr_name = "if(equals(steps('collection').dcrMode, 'new'), steps('collection').dcrNameNew, steps('collection').dcrExisting)"
    dce_row = SAFE(f"first(filter({dces}, (r) => equals(toLower(r.name), toLower(coalesce(steps('collection').dceExisting, '')))))")
    dcr_row = SAFE(f"first(filter({dcrs}, (r) => equals(toLower(r.name), toLower(coalesce(steps('collection').dcrExisting, '')))))")
    dce_region_bad = (f"and(not({dce_new}), not(empty(steps('collection').dceExisting)), "
                      f"not(equals(coalesce({dce_row}.location, ''), {WS_REGION})))")
    dcr_region_bad = (f"and(not({dcr_new}), not(empty(steps('collection').dcrExisting)), "
                      f"not(equals(coalesce({dcr_row}.location, ''), {WS_REGION})))")
    region_note = f"if(equals(r.location, {WS_REGION}), 'same region as the workspace', 'DIFFERENT region from the workspace: cannot be used')"
    dce_items = (f"[if(empty({dces}), parse('[{{\"label\":\"No Data Collection Endpoint in this resource group\",\"value\":\"\"}}]'), "
                 f"map({dces}, (r) => parse(concat('{{\"label\":\"', r.name, '\",\"description\":\"', r.location, ', ', {region_note}, "
                 f"'\",\"value\":\"', r.name, '\"}}'))))]")
    dcr_items = (f"[if(empty({dcrs}), parse('[{{\"label\":\"No Data Collection Rule in this resource group\",\"value\":\"\"}}]'), "
                 f"map({dcrs}, (r) => parse(concat('{{\"label\":\"', r.name, '\",\"description\":\"', r.location, ', ', "
                 f"string(r.flows), ' dataflow(s), ', if(equals(r.isAbstract, 'yes'), 'an Abstract rule from an earlier run', "
                 f"'NOT an Abstract rule: its streams, destinations and dataflows would be replaced'), '\",\"value\":\"', "
                 f"r.name, '\"}}'))))]")
    table_get = ws_get("/tables/AbstractEventLogs_CL?api-version=2022-10-01")
    plan_values = [
        {"label": "Keep (a new table starts on Analytics)", "value": "Keep",
         "description": "Never changes an existing table's plan. Safe default for a re-run."},
        {"label": "Analytics", "value": "Analytics",
         "description": "Full KQL, analytics rules, workbooks and hunting. Highest ingestion price."},
        {"label": "Basic", "value": "Basic",
         "description": "Cheaper ingestion, limited KQL, no analytics rules. 30-day interactive retention."},
        {"label": "Auxiliary (data lake)", "value": "Auxiliary",
         "description": "Lowest price, searchable in the lake, no analytics rules or workbooks."},
    ]
    collection = [
        api("dcApi", arg_post(dc_query)),
        info("dcInfo",
             "Abstract sends every event to one Data Collection Rule (DCR) through one Data Collection Endpoint (DCE). "
             "The rule's transformation decides which table each event lands in. Both are created in the workspace's "
             "region. Their names are listed live from this resource group, so a clash is caught here and not at "
             "deployment time."),
        options("dceMode", "Data Collection Endpoint",
                "What: the HTTPS endpoint Abstract posts events to. When: 'Create new' for a first install; 'Use "
                "existing' to re-run over the endpoint an earlier run created. Consequence: choosing an existing "
                "endpoint re-applies this template's settings to it (public network access Enabled, these tags); "
                "other rules that use it keep working. Portal: Monitor > Settings > Data Collection Endpoints.",
                [("Create new", "new"), ("Use existing", "existing")], "Create new", visible=f"[{DP_ON}]"),
        textbox("dceNameNew", "New endpoint name",
                "What: the name of the new Data Collection Endpoint. Consequence: the endpoint's URL, which you enter in "
                "Abstract, is derived from it. 3 to 44 letters, digits and hyphens.",
                default="abstract-dce", required=True, visible=f"[{dce_new}]",
                validations=[
                    {"regex": "^[A-Za-z0-9][A-Za-z0-9-]{1,42}[A-Za-z0-9]$", "message": "3 to 44 letters, digits and hyphens."},
                    {"isValid": f"[empty(filter({dces}, (r) => equals(toLower(r.name), toLower(steps('collection').dceNameNew))))]",
                     "message": "An endpoint with this name is already in this resource group, so deploying would overwrite "
                                "its settings. Choose 'Use existing' to do that on purpose, or pick another name."},
                ]),
        dropdown("dceExisting", "Existing endpoint",
                 "What: the Data Collection Endpoints in this resource group, read live. Consequence: the deployment "
                 "re-applies its settings and keeps its URL. It must be in the workspace's region.",
                 dce_items, visible=f"[not({dce_new})]"),
        blocker("noDceBlock", "Endpoint required", "There is no Data Collection Endpoint in this resource group. Choose Create new.", f"[and(not({dce_new}), empty({dces}))]",
                placeholder=EMPTY_LIST_PLACEHOLDER),
        info("dceRegionBad",
             "This endpoint is not in the workspace's region. Azure refuses a Data Collection Rule whose endpoint is in "
             "another region. Pick another endpoint or create a new one.",
             icon="Error", visible=f"[{dce_region_bad}]"),
        blocker("dceRegionBlock", "Endpoint in another region", "Pick an endpoint in the workspace's region, or choose Create new.",
                f"[{dce_region_bad}]"),
        options("dcrMode", "Data Collection Rule",
                TOOLTIP["dcrMode"],
                [("Create new", "new"), ("Use existing", "existing")], "Create new", visible=f"[{DP_ON}]"),
        textbox("dcrNameNew", "New rule name",
                "What: the name of the new Data Collection Rule. Consequence: its immutable ID (an output of the "
                "deployment) is what you enter in Abstract as Data Collection Rule ID. 3 to 64 characters.",
                default="abstract-dcr", required=True, visible=f"[{dcr_new}]",
                validations=[
                    {"regex": "^[A-Za-z0-9][A-Za-z0-9._-]{1,62}[A-Za-z0-9_]$", "message": "3 to 64 letters, digits, periods, underscores and hyphens."},
                    {"isValid": f"[empty(filter({dcrs}, (r) => equals(toLower(r.name), toLower(steps('collection').dcrNameNew))))]",
                     "message": "A rule with this name is already in this resource group, and deploying would replace its "
                                "streams, destinations and dataflows. Choose 'Use existing' to do that on purpose, or pick "
                                "another name."},
                ]),
        dropdown("dcrExisting", "Existing rule",
                 "What: the Data Collection Rules in this resource group, read live, each marked as an Abstract rule (it "
                 "declares Custom-AbstractEventLogs_CL) or not. Consequence: the deployment replaces the rule's "
                 "definition and keeps its immutable ID.",
                 dcr_items, visible=f"[not({dcr_new})]"),
        blocker("noDcrBlock", "Rule required", "There is no Data Collection Rule in this resource group. Choose Create new.", f"[and(not({dcr_new}), empty({dcrs}))]",
                placeholder=EMPTY_LIST_PLACEHOLDER),
        info("dcrForeign",
             "This rule was not created by this solution. Deploying replaces ALL of its streams, destinations and "
             "dataflows, and whatever it collects today stops. Choose Create new unless you mean to take it over.",
             icon="Warning", visible=f"[and(not({dcr_new}), not(empty(steps('collection').dcrExisting)), not(equals(coalesce({dcr_row}.isAbstract, 'no'), 'yes')))]"),
        info("dcrRegionBad",
             "This rule is not in the workspace's region. A Data Collection Rule must be in its workspace's region; "
             "deploying would fail. Pick another rule or create a new one.",
             icon="Error", visible=f"[{dcr_region_bad}]"),
        blocker("dcrRegionBlock", "Rule in another region", "Pick a rule in the workspace's region, or choose Create new.",
                f"[{dcr_region_bad}]"),
        api("tableApi", {"method": "GET", "path": table_get}),
        info("tableNow",
             "[concat('AbstractEventLogs_CL already exists in this workspace: ', coalesce(steps('collection').tableApi.properties.plan, ''), "
             "' plan, ', string(coalesce(steps('collection').tableApi.properties.retentionInDays, 0)), ' days interactive, ', "
             "string(coalesce(steps('collection').tableApi.properties.totalRetentionInDays, 0)), ' days total retention.')]",
             visible="[not(empty(coalesce(steps('collection').tableApi.properties.plan, '')))]"),
        dropdown("customTablePlan", "Plan of AbstractEventLogs_CL",
                 "What: the Log Analytics table plan for the table that receives every Abstract event not routed "
                 "elsewhere. When: keep Analytics if analytics rules or workbooks read it; Basic or Auxiliary only for "
                 "search-only data. Consequence: Basic and Auxiliary stop this solution's analytics rules working on the "
                 "table. 'Keep' never changes an existing table. Portal: Log Analytics workspace > Tables > "
                 "AbstractEventLogs_CL > Manage table.",
                 plan_values, default="Keep (a new table starts on Analytics)"),
        dropdown("customTableRetentionDays", "Total retention of AbstractEventLogs_CL",
                 "What: how long AbstractEventLogs_CL keeps data, interactive and long-term together. When: leave "
                 "'Leave unchanged' to inherit the workspace default (or keep what an earlier run set). Consequence: "
                 "longer retention is billed per GB per month after the included period. Portal: Log Analytics "
                 "workspace > Tables > AbstractEventLogs_CL > Manage table.",
                 days([0, 30, 90, 180, 365, 730, 1095, 1825, 2555, 4383], zero_label="Leave unchanged"),
                 default="Leave unchanged"),
        dropdown("fallbackTable", "Fallback table (AbstractEventLogs_CL)", TOOLTIP["fallbackTable"],
                 [{"label": label, "description": text, "value": value} for value, label, text in FALLBACK_CHOICES],
                 default=FALLBACK_CHOICES[0][1]),
        info("fallbackOffWarn", FALLBACK_OFF_TEXT, icon="Warning", visible="[equals(steps('collection').fallbackTable, 'off')]"),
        checkbox("enableDcrErrorLogs", "Record ingestion errors in DCRLogErrors",
                 "What: a diagnostic setting on the rule that writes transformation and ingestion errors to the "
                 "DCRLogErrors table. When: keep it on; it is how you see an event the rule could not store. "
                 "Consequence: a few rows per error, billed like any other Analytics data. Portal: the rule > Monitoring "
                 "> Diagnostic settings."),
    ]

    # -------------------------------------------------------------------------------------------- ASIM and one copy
    asim_values = [{"label": f"{r['name']} ({r['table']})", "description": ASIM_TEXT[r["name"]], "value": r["name"]}
                   for r in sorted(routes, key=lambda r: r["name"])]
    asim = [
        info("asimInfo",
             "ASIM (the Advanced Security Information Model) is Microsoft's common schema. Writing Abstract events into "
             "Microsoft's ASim tables means the ASIM analytics rules, hunting queries and workbooks already in the "
             "workspace see Abstract data with no change. Each schema adds one dataflow to the rule."),
        checkbox("enableAsim", "Write mapped events into Microsoft's ASIM tables",
                 "What: an extra route per chosen schema that maps matching events into that schema's ASim table. When: "
                 "turn on if your SOC uses ASIM content or Microsoft solutions built on it. Consequence: expect new "
                 "alerts from ASIM rules, and duplicates where a Microsoft connector already collects the same vendor.",
                 default=False),
        dropdown("asimSchemas", "ASIM schemas", "What: the schemas to write, one ASim table each. Consequence: one "
                 "dataflow per schema (Azure allows 20 per rule).",
                 asim_values, default=[{"value": v["value"]} for v in asim_values], multiselect=True,
                 visible="[steps('asim').enableAsim]", required="[steps('asim').enableAsim]"),
        info("asimNewWs",
             "New workspace with ASIM: Microsoft Sentinel creates the ASim tables about two minutes after it is switched "
             "on. If the rule is created first, Azure refuses it with InvalidOutputTable. Open the failed deployment and "
             "select Redeploy with the same values; nothing that already succeeded changes.",
             icon="Warning", visible=f"[and(steps('asim').enableAsim, {IS_NEW_WS})]"),
    ]

    # -------------------------------------------------------------------------------------------- Data lake
    lake_on = "steps('lake').enableLake"
    # There is no union() in the form language ("Unknown function 'union'", measured): join the two JSON arrays as text.
    cats_sel = "coalesce(steps('lake').lakeCategories, parse('[]'))"
    cats_other = "filter(split(replace(coalesce(steps('lake').lakeCategoriesOther, ''), ' ', ''), ','), (c) => not(empty(c)))"
    lake_cats = (f"parse(if(empty({cats_other}), string({cats_sel}), if(empty({cats_sel}), string({cats_other}), "
                 f"replace(concat(string({cats_sel}), string({cats_other})), '][', ','))))")
    lake_wrong = (f"and({lake_on}, not(empty(coalesce(steps('lake').lakeApi.properties.plan, ''))), "
                  f"not(equals(coalesce(steps('lake').lakeApi.properties.plan, ''), 'Auxiliary')))")
    lake = [
        info("lakeInfo",
             "The lake route sends events of the categories you choose to a table on the Auxiliary (data lake) plan "
             "instead of AbstractEventLogs_CL. Auxiliary is the cheapest plan: searchable with KQL, but analytics rules "
             "and workbooks do not run on it. Events an ASIM route takes never go to the lake."),
        checkbox("enableLake", "Send chosen categories to a data-lake table",
                 "What: one extra route to an Auxiliary-plan table. When: turn on for high-volume, low-alert data such "
                 "as network flows. Consequence: those events leave AbstractEventLogs_CL, so analytics rules no longer "
                 "see them.", default=False),
        textbox("lakeTableName", "Lake table name",
                "What: the Auxiliary-plan table that receives the chosen categories. Consequence: created if missing; "
                "an existing table must already be on the Auxiliary plan, because a table's plan cannot be switched to "
                "Auxiliary. Must end in _CL. Portal: Log Analytics workspace > Tables.",
                default="AbstractLake_CL", required=f"[{lake_on}]", visible=f"[{lake_on}]",
                validations=[{"regex": "^[A-Za-z][A-Za-z0-9_]{0,40}_CL$", "message": "A table name ending in _CL, such as AbstractLake_CL."}]),
        api("lakeApi", {"method": "GET", "path": f"[if(or(not({lake_on}), {IS_NEW_WS}), {NOOP_GET}, concat({WS_ID}, '/tables/', coalesce(steps('lake').lakeTableName, 'none'), '?api-version=2022-10-01'))]"}),
        info("lakeExists",
             "[concat(steps('lake').lakeTableName, ' already exists in this workspace on the ', coalesce(steps('lake').lakeApi.properties.plan, ''), "
             "' plan, ', string(coalesce(steps('lake').lakeApi.properties.totalRetentionInDays, 0)), ' days total retention. The route will write to it.')]",
             visible=f"[and({lake_on}, equals(coalesce(steps('lake').lakeApi.properties.plan, ''), 'Auxiliary'))]"),
        info("lakeWrongPlan",
             "[concat(steps('lake').lakeTableName, ' already exists on the ', coalesce(steps('lake').lakeApi.properties.plan, ''), "
             "' plan. A lake table must be on the Auxiliary plan and an existing table cannot be moved to it. Choose another name.')]",
             icon="Error", visible=f"[{lake_wrong}]"),
        blocker("lakeWrongPlanBlock", "Lake table on another plan", "Choose another lake table name: this one is not on the Auxiliary plan.",
                f"[{lake_wrong}]"),
        dropdown("lakeCategories", "Event categories for the lake",
                 "What: the Abstract event categories (event.category) sent to the lake. Matching contains the word, so "
                 "'network' also takes 'network_traffic'. Consequence: an event of a chosen category that an ASIM route "
                 "also takes goes to the ASim table, not the lake.",
                 [{"label": c, "description": d, "value": c} for c, d in LAKE_CATEGORIES],
                 default=[{"value": "network"}], multiselect=True, visible=f"[{lake_on}]", required=False),
        textbox("lakeCategoriesOther", "Other categories",
                "What: further categories, comma-separated, for values not in the list. When: leave empty unless your "
                "Abstract pipelines set their own event.category values.",
                placeholder="dns, endpoint", visible=f"[{lake_on}]",
                validations=[{"regex": "^$|^[A-Za-z_]+( *, *[A-Za-z_]+)*$", "message": "Category names separated by commas."}]),
        blocker("lakeNoCategoryBlock", "Pick a category", "Pick at least one category, or type one under Other categories: "
                "with none, the lake route is not created and nothing goes to the lake.",
                f"[and({lake_on}, empty({lake_cats}))]", placeholder="Pick at least one category, or type one under Other categories."),
        dropdown("lakeRetentionDays", "Total retention of the lake table",
                 "What: how long the lake table keeps data. Consequence: lake storage is billed per GB per month; this "
                 "sets the table's total retention. Portal: Log Analytics workspace > Tables > the table > Manage table.",
                 days([30, 90, 180, 365, 730, 1095, 1825, 2555, 3650, 4383]), default="365 days (1 year)",
                 visible=f"[{lake_on}]"),
    ]

    # -------------------------------------------------------------------------------------------- Vendor tables
    pkg_get = ws_get("/providers/Microsoft.SecurityInsights/contentPackages?api-version=2024-09-01")
    pkgs = "coalesce(steps('vendors').pkgApi.value, parse('[]'))"
    def status_box(option, label, table, solution, content_id, tables_text=None):
        """A status line for one vendor option on an existing workspace. Control names carry no hyphen (tbl_csl_cef), and
        every member read off a lookup is coalesced, so a table the workspace lacks (a 404, no properties) never stops
        the box (resolve() guards each tbl_*.properties read)."""
        key = option.replace("-", "_")
        parts, els = [], []
        if table:
            els.append(api(f"tbl_{key}", {"method": "GET", "path": ws_get(f"/tables/{table}?api-version=2022-10-01")}))
            parts.append(f"'table {table} ', if(empty(coalesce(steps('vendors').tbl_{key}.properties.plan, '')), "
                         f"'is not in this workspace yet (the deployment creates it)', 'already exists')")
        elif tables_text:
            parts.append(f"'tables {tables_text}'")
        if content_id:
            pkg = SAFE(f"first(filter({pkgs}, (p) => equals(coalesce(p.properties, parse('{{\"contentId\":\"\"}}')).contentId, '{content_id}')))")
            parts.append(f"'. Microsoft solution {solution}: ', if(empty(coalesce({pkg}.properties, parse('{{\"version\":\"\"}}')).version), "
                         f"'not installed. Install it from Microsoft Sentinel > Content hub to get its parsers, rules and workbooks.', "
                         f"concat('installed, version ', coalesce({pkg}.properties, parse('{{\"version\":\"\"}}')).version, '.'))")
        elif not table:
            return []
        else:
            parts.append("'.'")
        els.append(info(f"status_{key}", f"[concat('{label}: ', " + ", ".join(parts) + ")]", visible=f"[not({IS_NEW_WS})]"))
        return els

    vendor_values = []
    vendor_status = []
    seen_options = set()
    families = json.loads((SOLUTION / "content" / "native-lanes.generated.json").read_text())["families"]
    for v in vendors:
        option = v.get("option", v["name"])
        if option in seen_options:     # one option, several dataflows (for example the CrowdStrike FDR ASim tables)
            continue
        seen_options.add(option)
        meta = VENDOR_SOLUTIONS[option]
        v = dict(v, name=option)
        if not meta["solution"]:       # An ASIM schema: Microsoft's table and parsers are built in, there is no solution to read.
            vendor_values.append({"label": f"{meta['label']}: {v['outputStream'].split('-', 1)[1]}", "value": v["name"],
                                  "description": f"Writes {v['outputStream'].split('-', 1)[1]}, read by Microsoft's built-in ASIM parser."})
            vendor_status += status_box(v["name"], meta["label"], v["outputStream"].split("-", 1)[1], None, None)
            continue
        table = meta.get("tables") or (v["table"]["name"] if "table" in v else v["outputStream"].split("-", 1)[1])
        note = ""
        if v.get("family", "main") != "main":
            note += (f" Runs only on the {v['family']} family rule: tick {v['family']} under Family rules too." if v.get("familyOnly")
                     else f" Family {v['family']}: moves to that family rule when {v['family']} is ticked under Family rules.")
        if v.get("optIn"):
            note += f" Opt-in: {v['optIn']}"
        if v.get("default") is False:
            note += " Not a default: pick it only if you use its table."
        vendor_values.append({"label": f"{meta['label']}: {table}", "value": v["name"],
                              "description": f"Fills {table}, the table Microsoft's {meta['solution']} solution reads"
                                             + (", with Microsoft's own connector transformation." if str(v.get("provenance", {}).get("kind", "")).startswith("microsoft")
                                                or v["name"] == "okta" else ".") + note})
        # One live status line per option: the table (when there is one table to read) and the Content hub solution
        # (when its contentId is recorded).
        vendor_status += status_box(v["name"], meta["label"], None if meta.get("tables") else table,
                                    meta["solution"] if meta["contentId"] else None, meta["contentId"] or None,
                                    tables_text=meta.get("tables"))
    # Plain text for the family rules: each family's vendor tables and the vendors that run only on a family rule, by the
    # labels the Vendor tables list shows (the generated family descriptions name internals).
    label_of = lambda v: VENDOR_SOLUTIONS[v.get("option", v["name"])]["label"]  # noqa: E731
    family_text = {f: "; ".join(dict.fromkeys(label_of(v) for v in vendors if v.get("family", "main") == f))
                   for f in families if f != "main"}
    assert all(family_text.values()), family_text
    family_only = list(dict.fromkeys(label_of(v) for v in vendors if v.get("familyOnly")))
    collision = {}
    for fam in [f for f in families if f != "main"]:
        opts = sorted({v.get("option", v["name"]) for v in vendors if v.get("family") == fam})
        if not opts:
            continue
        derived = f"toLower(concat({dcr_name}, '-{fam}'))"
        chosen = f"greater(length(filter(coalesce(steps('vendors').nativeVendors, parse('[]')), (v) => contains(parse('{json.dumps(opts)}'), v))), 0)"
        foreign = (f"not(empty(filter({dcrs}, (r) => and(equals(toLower(r.name), {derived}), "
                   f"not(and(equals(coalesce(r.laneFamily, ''), '{fam}'), equals(toLower(coalesce(r.mainRule, '')), toLower({dcr_name}))))))))")
        collision[fam] = f"and(contains(coalesce(steps('vendors').laneFamilies, parse('[]')), '{fam}'), {chosen}, {foreign})"
    collision_any = "or(" + ", ".join(collision.values()) + ")" if len(collision) > 1 else next(iter(collision.values()))
    collision_names = "concat(" + ", ".join(f"if({c}, concat({dcr_name}, '-{f} '), '')" for f, c in collision.items()) + ")"
    fam_only_pairs = list(dict.fromkeys((v.get("option", v["name"]), v["family"]) for v in vendors if v.get("familyOnly")))

    def fam_only_missing(vendors_ref: str, families_ref: str) -> str:
        """True when a selected vendor that runs only on its family rule lacks its family (the template refuses it)."""
        return "or(" + ", ".join(f"and(contains(coalesce({vendors_ref}, parse('[]')), '{o}'), "
                                 f"not(contains(coalesce({families_ref}, parse('[]')), '{f}')))" for o, f in fam_only_pairs) + ")"
    fam_only_tests = {o: (f"and(contains(coalesce(steps('vendors').nativeVendors, parse('[]')), '{o}'), "
                          f"not(contains(coalesce(steps('vendors').laneFamilies, parse('[]')), '{f}')))") for o, f in fam_only_pairs}
    fam_only_bad = fam_only_missing("steps('vendors').nativeVendors", "steps('vendors').laneFamilies")
    fam_only_names = ("concat(" + ", ".join(f"if({t}, ' {label_of({'name': o})} needs family {f}.', '')"
                                            for (o, f), t in zip(fam_only_pairs, fam_only_tests.values())) + ")")
    vendors_step = [
        info("vendorInfo",
             "For each entry selected, the rule also writes the matching Abstract events into a Microsoft table: the "
             "vendor's own table (Okta and CrowdStrike with the transformation Microsoft publishes for that connector), "
             "CommonSecurityLog, Syslog, AWSCloudTrail, or an ASIM table. Install the vendor's solution from Content hub "
             "and its parsers, analytics rules and workbooks read Abstract-delivered data. The status of each vendor in "
             "the chosen workspace is read live below."),
        api("pkgApi", {"method": "GET", "path": pkg_get}),
        *vendor_status,
        info("vendorsNewWs", "A new workspace has no vendor tables or solutions yet. The deployment creates each selected "
             "vendor's table; install the vendor's solution from Content hub afterwards.", visible=f"[{IS_NEW_WS}]"),
        dropdown("nativeVendors", "Vendor tables",
                 TOOLTIP["nativeVendors"],
                 vendor_values, default=[], multiselect=True, required=False),
        textblock("vendorOrder",
                  "When several selected vendors on one rule match an event, the first in this order takes it: "
                  f"{'; '.join(dict.fromkeys(VENDOR_SOLUTIONS[next((v.get('option', v['name']) for v in vendors if v['name'] == n), n)]['label'] for n in json.loads((SOLUTION / 'content' / 'lane-precedence.json').read_text())['order']))}. "
                  "With the fallback table (Data collection tab) set to When no other table takes the event, "
                  "AbstractEventLogs_CL keeps the events no vendor, ASIM or lake table takes; set to Always, it also keeps "
                  "every vendor event; set to Off, it keeps nothing."),
        info("fallbackOffVendors",
             "[concat('Fallback table off (Data collection tab): of the vendors selected here, these events are not stored: ', "
             + ", ".join(f"if(contains(coalesce(steps('vendors').nativeVendors, parse('[]')), '{o}'), '{VENDOR_SOLUTIONS[o]['label']}: {fallback_gap(o)}. ', '')"
                         for o in FALLBACK_GAPS)
             + ", 'Every source not selected here is not stored either.')]",
             icon="Warning", visible="[equals(steps('collection').fallbackTable, 'off')]"),
        checkbox("installContentHubSolutions", "Also install each selected vendor's Microsoft solutions from Content hub",
                 TOOLTIP["installContentHubSolutions"],
                 default=False),
        info("hubSets", "[concat('Content hub solutions this installs: ', " + ", ".join(
            f"if(contains(coalesce(steps('vendors').nativeVendors, parse('[]')), '{o}'), '{VENDOR_SOLUTIONS[o]['label']}: "
            f"{', '.join(n for n, i in hub_solutions(o) if i)}. ', '')"
            for o in VENDOR_SOLUTIONS if any(i for _, i in hub_solutions(o))) + ")]",
             visible="[and(steps('vendors').installContentHubSolutions, not(empty(coalesce(steps('vendors').nativeVendors, parse('[]')))))]"),
        dropdown("laneFamilies", "Family rules",
                 TOOLTIP["laneFamilies"],
                 [{"label": f, "value": f, "description": f"Vendor tables: {d}."} for f, d in family_text.items()],
                 default=[], multiselect=True, required=False),
        textblock("familyNote",
                  f"Vendors that run only on their family rule: {'; '.join(family_only)}. A family rule also frees room in "
                  "the main rule's transformations, which Azure caps at 15,360 characters each."),
        # A vendor that runs only on its family rule needs that family ticked, or the template refuses the deployment
        # (checkedNativeFlows). One test per option, no nested lambda.
        info("familyOnlyMissing", f"[concat('These vendor tables run only on their family rule: tick the family under Family rules, or clear the vendor.', {fam_only_names})]",
             icon="Error", visible=f"[{fam_only_bad}]"),
        blocker("familyOnlyBlock", "Family rule needed", "Tick the family of each vendor that runs only on its family rule, or clear that vendor.",
                f"[{fam_only_bad}]"),
        # A family rule is named <main rule>-<family>, and Azure replaces a rule that already has that name. Each family the
        # choices would create a rule for is checked against the rules in this resource group: a rule of that name is
        # accepted only when it carries this deployment's tags (made by an earlier run). Unrolled per family, so no lambda
        # sits inside another (nested lambdas are not measured in the portal).
        info("familyRuleCollision",
             f"[concat('A Data Collection Rule named like a family rule this deployment would create is already in this "
             f"resource group and was not made by this deployment: ', {collision_names}, '. Deploying would replace its streams, "
             f"destinations and dataflows. Rename or remove that rule, choose another rule name on the Data collection tab, or "
             f"leave the family out.')]", icon="Error", visible=f"[{collision_any}]"),
        blocker("familyRuleCollisionBlock", "Family rule name in use",
                "What: a family rule this deployment would create has the name of a Data Collection Rule it did not make. "
                "When: shown only then. Consequence: deploying would replace that rule's streams, destinations and dataflows, "
                "so the form stops here. Portal: Monitor > Settings > Data Collection Rules.",
                f"[{collision_any}]", placeholder="Rename or remove that rule, or leave the family out."),
        textbox("oktaDomain", "Okta domain",
                "What: your Okta org domain, written to the DomainName column of OktaV2_CL as Microsoft's own Okta connector does. "
                "When: set it when Okta is selected; empty leaves the column empty. Consequence: Microsoft's Okta content does not "
                "filter on it. Portal: the address you sign in to Okta with, without https://.",
                default="", placeholder="example.okta.com",
                validations=[{"regex": "^$|^[A-Za-z0-9.-]+$", "message": "A domain name such as example.okta.com: letters, digits, dots and hyphens."}],
                visible="[contains(string(coalesce(steps('vendors').nativeVendors, parse('[]'))), '\"okta\"')]"),
        checkbox("excludeNativeVendorsFromAsim", "Store each vendor event once",
                 "What: an event a vendor table takes is not also written to the ASim tables or the lake, and, with Store "
                 "each event once on (Data collection tab), not to AbstractEventLogs_CL. When: keep on, unless a report needs a second copy. Consequence: turned off, "
                 "the same event is stored and billed in both tables and every search that unions them counts it twice. "
                 "Portal: Log Analytics workspace > Tables.",
                 default=True),
        checkbox("matchLaneKey", "Route by the name Abstract stamps (ext.abstract_lane)",
                 TOOLTIP["matchLaneKey"],
                 default=False),
    ]

    # -------------------------------------------------------------------------------------------- Content
    # The Content tab reads the package list itself, so a preset form without the Vendor tables tab still works.
    pkgs_ct = "coalesce(steps('content').pkgApi.value, parse('[]'))"
    abstract_pkg = SAFE(f"first(filter({pkgs_ct}, (p) => equals(p.properties.displayName, '{ABSTRACT_PACKAGE_NAME}')))")
    content = [
        api("pkgApi", {"method": "GET", "path": pkg_get}),
        textblock("contentInfo",
                  "The deployment always registers the Abstract package and its content templates, so Content hub lists "
                  "them under 'Abstract Security for Microsoft Sentinel'. Choose which items to install now, and which analytics "
                  "and automation rules to turn on. Choose them here: every deployment, including the ones that add a route later, "
                  "sets each rule on or off from this form."),
        info("abstractPkgNow",
             f"[concat('This workspace already has the Abstract package, version ', coalesce({abstract_pkg}.properties.version, ''), "
             f"'. Deploying updates it in place; your own rules, workbooks and playbooks are not touched.')]",
             visible=f"[not(empty({abstract_pkg}.properties.version))]"),
        checkbox("deployDataConnectors", "Data connector tile",
                 "What: the 'Abstract Security' tile in Microsoft Sentinel > Data connectors. "
                 "Its status reads AbstractEventLogs_CL and Abstract rows in the ASim tables. Consequence: none on data; "
                 "it only shows whether data is arriving. Portal: Microsoft Sentinel > Data connectors."),
        checkbox("deployParsers", "ASim_AbstractEvent parser",
                 "What: a workspace function that presents AbstractEventLogs_CL in ASIM shape. The hunting queries use "
                 "it. Consequence: without it three of the four hunting queries and the Abstract workbook fail. Portal: Log Analytics workspace > Logs > "
                 "Functions."),
        checkbox("deployAnalyticsRules", "Analytics rules (6)",
                 "What: 'Abstract Security - High or Critical event', 'Abstract Security - Repeated auth failures followed by "
                 "success' and 'Abstract Security - Finding' (Abstract findings in ASimAlertEventLogs), and three health rules: "
                 "'Data stopped arriving', 'New source seen' and 'Ingestion errors'. They read AbstractEventLogs_CL and the "
                 "ASim tables directly. Consequence: none until you turn one on below."),
        dropdown("enabledAnalyticsRules", "Turn these rules on",
                 "What: the analytics rules that run. Each runs every hour and can create incidents. When: choose Abstract finding if "
                 "Abstract findings reach Sentinel (ASIM Alert on the Vendor tables tab), and the High or critical rule only if findings do not, or "
                 "the same event raises two incidents. Consequence: a rule left out is installed but off.",
                 [{"label": "Abstract finding: one incident per Abstract finding", "value": "finding"},
                  {"label": "High or critical Abstract event", "value": "high-or-critical"},
                  {"label": "Repeated sign-in failures followed by a success", "value": "repeated-auth-failures"},
                  {"label": "Health: a source stopped sending for 3 hours", "value": "data-stopped"},
                  {"label": "Health: a new source appeared", "value": "new-source"},
                  {"label": "Health: Azure refused Abstract events", "value": "ingestion-errors"}],
                 default=[], multiselect=True, required=False, visible="[steps('content').deployAnalyticsRules]"),
        checkbox("deployHuntingQueries", "Hunting queries (4)",
                 "What: 'Rare or newly-seen product', 'High cumulative-risk identities', 'Daily volume and aggregation "
                 "summary' and 'Sources stored only in the Abstract table'. Portal: Microsoft Sentinel > Hunting > Queries."),
        checkbox("deployWorkbooks", "Workbooks: Abstract Security for Microsoft Sentinel (four)",
                 "What: four workbooks, linked to each other: Operations, Detection & Response, Cost & Value, and Discovery & "
                 "Assessment. Portal: Microsoft Sentinel > Workbooks > My workbooks."),
        checkbox("deployAutomationRules", "Automation rule: label Abstract incidents",
                 "What: labels incidents raised by this solution's rules. Consequence: none until it is turned on below."),
        checkbox("enableAutomationRules", "Turn the automation rules on",
                 "What: turns on the labelling rule and, when the Playbooks tab installs them, the rules that run Verdict "
                 "and Tune at source. Consequence: they act on new incidents from this solution's rules.", default=False),
    ]

    # -------------------------------------------------------------------------------------------- Existing data plane
    # Content without the data plane: main.bicep builds the ASim_AbstractEvent parser from enableAsim,
    # excludeAsimFromAbstractTable, nativeVendors and excludeNativeVendorsFromAsim (parserReadsAsim, parserNativeVendors).
    # Sent as their defaults, a content-only rerun would install a parser that no longer reads the ASim and vendor tables
    # the data plane stores events in. So this Section reads them from the existing Data Collection Rule, with the four
    # questions as the fallback. A Section of its own on the Content tab, shown only with content on and the data plane off.
    X = "steps('content').on_existingDataPlane"
    dp_query = (
        "concat('resources | where subscriptionId =~ \"', @SUB@, '\" and resourceGroup =~ \"', @RGNAME@, '\" and type =~ "
        "\"microsoft.insights/datacollectionrules\" and isnotnull(properties.streamDeclarations[\"Custom-AbstractEventLogs_CL\"]) "
        "and isempty(tostring(tags[\"abstract-lane-family\"])) | project name, location | order by name asc')")
    # The lane family rules of the picked main rule (tags abstract-main-rule and abstract-lane-family, family-dcr.bicep), one
    # row per dataflow: a lane whose family is in laneFamilies runs there and is not in the main rule's dataflows.
    fam_query = (
        "concat('resources | where subscriptionId =~ \"', @SUB@, '\" and resourceGroup =~ \"', @RGNAME@, '\" and type =~ "
        "\"microsoft.insights/datacollectionrules\" and isnotempty(tostring(tags[\"abstract-lane-family\"])) and "
        f"tolower(tostring(tags[\"abstract-main-rule\"])) == \"', toLower(coalesce({X}.dpRule, '')), '\" | mv-expand df = properties.dataFlows "
        "| project family = tostring(tags[\"abstract-lane-family\"]), o = tostring(df.outputStream), t = tolower(tostring(df.transformKql))')")
    dp_rows = f"coalesce({X}.dpListApi.data, parse('[]'))"
    manual_item = '{"label":"None of these, or not readable: answer the questions below","value":"manual"}'
    dp_items = (f"[parse(if(empty({dp_rows}), '[{manual_item}]', replace(concat(string(map({dp_rows}, (r) => "
                f"parse(concat('{{\"label\":\"', r.name, '\",\"description\":\"', r.location, ', an Abstract rule in this "
                f"resource group\",\"value\":\"', r.name, '\"}}')))), '[{manual_item}]'), '][', ',')))]")
    picked = f"and(not(empty(coalesce({X}.dpRule, ''))), not(equals(coalesce({X}.dpRule, ''), 'manual')))"
    flows = f"if({picked}, coalesce(coalesce({X}.dpRuleApi.properties, parse('{{\"dataFlows\":[]}}')).dataFlows, parse('[]')), parse('[]'))"
    derived = f"and({picked}, not(empty({flows})))"
    asim_streams = [r["outputStream"] for r in sorted(routes, key=lambda r: r["name"])]
    is_asim = "or(" + ", ".join(f"equals(coalesce(f.outputStream, ''), '{st}')" for st in asim_streams) + ")"
    d_asim = f"not(empty(filter({flows}, (f) => {is_asim})))"
    # Store-once: the catch-all dataflow then drops what the ASIM routes take, `| where not((_sel_...`, and the lane events,
    # `_lane` as the last term of that clause: `| where not(_lane)` with nothing else to drop, else `... or _lane)` (data plane
    # main.bicep catchAllDrop). The lake flag's own ` and not(_lane)` is in the catch-all with store-once off too, so it is
    # never the marker.
    catch_all = "equals(coalesce(f.outputStream, ''), 'Custom-AbstractEventLogs_CL')"
    kql = "coalesce(f.transformKql, '')"
    # Fallback table off: the main rule has no dataflow into AbstractEventLogs_CL at all. whenNeeded with its own vendor
    # selection: the fallback dataflow drops `_fb` (data plane main.bicep, fallbackExcludeKql).
    d_off = f"empty(filter({flows}, (f) => {catch_all}))"
    d_fb = f"not(empty(filter({flows}, (f) => and({catch_all}, or(contains({kql}, '| where not(_fb)'), contains({kql}, ' or _fb)'))))))"
    d_once = (f"or(and({d_asim}, not(empty(filter({flows}, (f) => and({catch_all}, contains({kql}, 'where not((_sel_')))))), "
              f"not(empty(filter({flows}, (f) => and({catch_all}, or(contains({kql}, '| where not(_lane)'), "
              f"contains({kql}, ' or _lane)')))))))")
    # Only lanes that can run on the main rule: the existing rule read here is the main one, and a lane that runs only on
    # a family rule (familyOnly) is never in it.
    main_capable = {v["name"] for v in vendors if not v.get("familyOnly")}
    order = [n for n in json.loads((SOLUTION / "content" / "lane-precedence.json").read_text())["order"] if n in main_capable]
    stream_of = {v["name"]: v["outputStream"] for v in vendors}

    def lane_on(name: str) -> str:
        same = [n for n in order if stream_of[n] == stream_of[name] and n != name]
        cond = f"equals(coalesce(f.outputStream, ''), '{stream_of[name]}')"
        if same:   # two lanes write this table: tell them apart by the marker one of them carries
            marker = LANE_MARKER.get(name) or LANE_MARKER[same[0]]
            has = f"contains(toLower(coalesce(f.transformKql, '')), '{marker}')"
            cond = f"and({cond}, {has if name in LANE_MARKER else f'not({has})'})"
        return f"not(empty(filter({flows}, (f) => {cond})))"
    # The family rules' dataflows (fam_query): a lane that moved to its family's rule is found there, by its table and,
    # when its family has another lane on that table, by its marker (family_markers). Families and lanes are both read
    # from them, so the parser reads the lane tables a family rule writes.
    fflows = f"if({picked}, coalesce({X}.dpFamilyApi.data, parse('[]')), parse('[]'))"
    fmark = family_markers(vendors, json.loads((SOLUTION / "content" / "lane-precedence.json").read_text())["order"])
    fam_lanes = [v for v in vendors if v.get("family", "main") != "main"]

    def fam_lane_on(v: dict) -> str:
        cond = f"and(equals(coalesce(f.family, ''), '{v['family']}'), equals(coalesce(f.o, ''), '{v['outputStream']}'))"
        if v["name"] in fmark:
            mine, later = fmark[v["name"]]
            tests = ([f"contains(coalesce(f.t, ''), '{mine}')"] if mine else []) + \
                [f"not(contains(coalesce(f.t, ''), '{m}'))" for m in later]
            cond = f"and({cond}, {', '.join(tests)})"
        return f"not(empty(filter({fflows}, (f) => {cond})))"
    fam_options: dict[str, list[dict]] = {}
    for v in fam_lanes:
        fam_options.setdefault(v.get("option", v["name"]), []).append(v)
    fam_items = [f"if(or({', '.join(fam_lane_on(v) for v in lanes)}, bool('false')), '\"{opt}\",', '')"
                 for opt, lanes in fam_options.items()]
    # Built as JSON text, so no lambda sits inside another (nested lambdas are not measured in the portal).
    d_vendors = ("filter(parse(concat('[', " + ", ".join([f"if({lane_on(n)}, '\"{n}\",', '')" for n in order] + fam_items)
                 + ", '\"_end\"]')), (v) => not(equals(v, '_end')))")
    d_families = ("filter(parse(concat('[', " + ", ".join(
        f"if(not(empty(filter({fflows}, (f) => equals(coalesce(f.family, ''), '{fam}')))), '\"{fam}\",', '')"
        for fam in families if fam != "main") + ", '\"_end\"]')), (v) => not(equals(v, '_end')))")
    # Vendor events kept out of ASIM: the ASIM dataflows then start with `| where not(<the lanes' selection>)`. With no ASIM
    # dataflow the default is kept: the parser reads the main rule's lane tables only with store-once on too, and with no
    # ASIM route d_once is on only when the catch-all drops _lane, which it does only with this setting on.
    d_excl = (f"if({d_asim}, not(empty(filter({flows}, (f) => and({is_asim}, contains(coalesce(f.transformKql, ''), "
              f"'| where not('))))), bool('true'))")
    yes_no = lambda e: f"if({e}, 'on', 'off')"  # noqa: E731
    # Store-once matters to the parser when the data plane has ASIM routes or vendor tables; asked only then, and sent off
    # otherwise, so a hidden answer never changes what is deployed.
    ct_once_asked = f"or({X}.ctEnableAsim, not(empty(coalesce({X}.ctNativeVendors, parse('[]')))))"
    existing_dp = [
        info("dpInfo",
             "This deployment installs the content without the Azure resources (endpoint, rule, tables). The "
             "ASim_AbstractEvent parser it installs reads exactly the tables an earlier deployment stores events in, so it "
             "needs four settings of that deployment: Write mapped events into Microsoft's ASIM tables, Store each event "
             "once, Vendor tables and Store each vendor event once. Pick that deployment's Data Collection Rule and the "
             "form reads them from it. Nothing in those resources changes."),
        api("dpListApi", arg_post(dp_query)),
        dropdown("dpRule", "Data Collection Rule of the earlier deployment",
                 TOOLTIP["dpRule"],
                 dp_items, filter_=True),
        api("dpRuleApi", {"method": "GET", "path": f"[if({picked}, concat({RGID}, '/providers/Microsoft.Insights/dataCollectionRules/', "
                                                   f"{X}.dpRule, '?api-version=2023-03-11'), {NOOP_GET})]"}),
        api("dpFamilyApi", arg_post(fam_query)),
        info("dpDerived",
             f"[concat('Read from ', coalesce({X}.dpRule, ''), ': ASIM tables ', {yes_no(d_asim)}, ', Store each event once ', "
             f"{yes_no(d_once)}, ', vendor tables ', if(empty({d_vendors}), 'none', replace(replace(replace(string({d_vendors}), "
             f"'[', ''), ']', ''), '\"', '')), ', family rules ', if(empty({d_families}), 'none', "
             f"replace(replace(replace(string({d_families}), '[', ''), ']', ''), '\"', '')), ', Store each vendor event once ', "
             f"{yes_no(d_excl)}, '. The parser this deployment installs reads exactly these tables.')]",
             visible=f"[{derived}]"),
        info("dpUnreadable",
             "The rule's dataflows could not be read (no permission, or it has none). Answer the questions below with what "
             "the earlier deployment set.", icon="Warning", visible=f"[and({picked}, not({derived}))]"),
        checkbox("ctEnableAsim", "The earlier deployment writes Microsoft's ASIM tables",
                 "What: whether the deployment that created the Azure resources turned on Write mapped events into "
                 "Microsoft's ASIM tables (ASIM tab). It must describe what "
                 "that deployment set: the parser reads exactly the tables these answers name. When: answer it when the form "
                 "could not read the rule. Consequence: a wrong answer makes the parser miss, or count twice, the events in "
                 "the ASim tables. Portal: Log Analytics workspace > Tables, the ASim tables.",
                 default=False, visible=f"[not({derived})]"),
        dropdown("ctNativeVendors", "Vendor tables it writes",
                 "What: the vendor tables that deployment fills (Vendor tables tab). It must describe what that deployment set: "
                 "the parser reads exactly these tables. When: answer it when the form could not read the rule. Consequence: "
                 "a vendor left out makes the parser miss its events; one that is not there changes nothing. Portal: Log "
                 "Analytics workspace > Tables, the vendor tables.",
                 vendor_values, default=[], multiselect=True, required=False, visible=f"[not({derived})]"),
        checkbox("ctExcludeAsim", "It stores each event once (keeps events a vendor table or ASim table stores out of "
                 "AbstractEventLogs_CL)",
                 TOOLTIP["ctExcludeAsim"],
                 default=False, visible=f"[and(not({derived}), {ct_once_asked})]"),
        checkbox("ctExcludeNative", "It keeps vendor events out of the ASIM tables",
                 "What: whether that deployment had Store each vendor event once on (Vendor tables tab). It must "
                 "describe what that deployment set: the parser reads the vendor tables only when it is on. When: answer it "
                 "when the form could not read the rule; keep on unless that deployment turned it off. Consequence: a wrong "
                 "answer makes the parser miss vendor events or count them twice. Portal: Log Analytics workspace > Tables.",
                 default=True, visible=f"[not({derived})]"),
        dropdown("ctLaneFamilies", "Family rules it created",
                 TOOLTIP["ctLaneFamilies"],
                 [{"label": f, "value": f} for f in families if f != "main"], default=[], multiselect=True, required=False,
                 visible=f"[not({derived})]"),
        blocker("ctFamilyOnlyBlock", "Family rule needed",
                "A vendor table above runs only on its family rule, so the earlier deployment must have created that family: "
                "tick it under Family rules it created, or clear the vendor (the template refuses the deployment otherwise).",
                f"[and(not({derived}), {fam_only_missing(f'{X}.ctNativeVendors', f'{X}.ctLaneFamilies')})]",
                placeholder="Tick the family of each vendor that runs only on its family rule."),
    ]
    existing_dp_section = {"name": "on_existingDataPlane", "type": "Microsoft.Common.Section", "label": "Your existing Azure resources",
                           "elements": existing_dp, "visible": f"[and({CT_ON}, not({DP_ON}))]"}
    # The four outputs: the data plane's tabs when this run deploys it, else the existing data plane's (derived, or the
    # answers). The preset forms keep the branch their tabs have (DUAL, see preset()).
    ct = f"steps('content').on_existingDataPlane"
    DUAL.clear()
    DUAL.update({
        "enableAsim": ("steps('asim').enableAsim", f"if({derived}, {d_asim}, {ct}.ctEnableAsim)"),
        "excludeAsimFromAbstractTable": ("equals(steps('collection').fallbackTable, 'whenNeeded')",
                                         f"if({derived}, or({d_once}, {d_off}), and({ct_once_asked}, {ct}.ctExcludeAsim))"),
        # The earlier deployment's fallback table: off when its main rule writes nothing to AbstractEventLogs_CL, whenNeeded
        # when the fallback dataflow drops its own vendor selection (_fb), else empty, which keeps excludeAsimFromAbstractTable.
        "fallbackTable": ("steps('collection').fallbackTable",
                          f"if({derived}, if({d_off}, 'off', if({d_fb}, 'whenNeeded', '')), '')"),
        "nativeVendors": ("coalesce(steps('vendors').nativeVendors, parse('[]'))",
                          f"if({derived}, {d_vendors}, coalesce({ct}.ctNativeVendors, parse('[]')))"),
        "excludeNativeVendorsFromAsim": (f"if({ADV_ON}, steps('vendors').excludeNativeVendorsFromAsim, bool('true'))",
                                         f"if({derived}, {d_excl}, {ct}.ctExcludeNative)"),
        # With the data plane off, laneFamilies changes no rule (main.bicep deploys family rules only with the data plane);
        # it tells the parser and the rules which lane tables a family rule fills.
        "laneFamilies": ("coalesce(steps('vendors').laneFamilies, parse('[]'))",
                         f"if({derived}, {d_families}, coalesce({ct}.ctLaneFamilies, parse('[]')))"),
    })

    # -------------------------------------------------------------------------------------------- Playbooks
    pb_on = "steps('playbooks').deployPlaybooks"
    # The destinations (Abstract app tab) store the API key themselves; the playbooks then read that same key, so the
    # Playbooks tab's own key questions are hidden (pbk) and the grants and checks look at the destinations' vault.
    dest_pb = f"and({DP_ON}, {DEST_APP})"
    pbk = f"and({pb_on}, not({dest_pb}))"
    kv = "steps('playbooks').kvSelector"
    secrets = "coalesce(steps('playbooks').secretsApi.value, parse('[]'))"
    secret_items = (f"[if(empty({secrets}), parse('[{{\"label\":\"No secrets in this vault (or no permission to list them)\",\"value\":\"\"}}]'), "
                    f"map({secrets}, (s) => parse(concat('{{\"label\":\"', s.name, '\",\"description\":\"', s.properties.secretUri, "
                    f"'\",\"value\":\"', s.properties.secretUri, '\"}}'))))]")
    ra_rows = "coalesce(steps('playbooks').raApi.value, parse('[]'))"
    has_auto = f"not(empty(filter({ra_rows}, (a) => contains(toLower(a.properties.roleDefinitionId), '{SENTINEL_AUTOMATION_CONTRIBUTOR}'))))"
    # Storing the key: a vault in this resource group (new, or picked from a live list), the key as a secret, and the grants.
    key_stored = "or(equals(steps('playbooks').apiKeyMode, 'create'), equals(steps('playbooks').apiKeyMode, 'existing'))"
    vaults = "coalesce(steps('playbooks').kvListApi.value, parse('[]'))"
    kv_items = (f"[if(empty({vaults}), parse('[{{\"label\":\"No Key Vault in this resource group\",\"value\":\"\"}}]'), "
                f"map({vaults}, (v) => parse(concat('{{\"label\":\"', v.name, '\",\"description\":\"', v.location, ', ', "
                f"if(coalesce(v.properties.enableRbacAuthorization, bool('false')), 'Azure RBAC permissions', "
                f"'access policies: the role grant does not apply'), '\",\"value\":\"', v.name, '\"}}'))))]")
    kv_row = SAFE(f"first(filter({vaults}, (v) => equals(toLower(v.name), toLower(coalesce(steps('playbooks').kvExisting, '')))))")
    kv_rbac = f"coalesce({kv_row}.properties.enableRbacAuthorization, bool('false'))"
    # The playbooks' connections take the key by a Key Vault reference, which Azure refuses unless the vault allows
    # template deployment (playbook-connections.bicep).
    kv_tdep = f"coalesce({kv_row}.properties.enabledForTemplateDeployment, bool('false'))"
    kv_new = "coalesce(steps('playbooks').kvNameNew, '')"
    kv_here = f"filter({vaults}, (v) => equals(toLower(v.name), toLower({kv_new})))"
    # Deleted vaults of this subscription. Microsoft Learn does not say checkNameAvailability reports a soft-deleted name
    # (rest/api/keyvault/keyvault/vaults/check-name-availability, read 2026-11-12), so the form also lists them.
    deleted = "coalesce(steps('playbooks').kvDeletedApi.value, parse('[]'))"
    kv_deleted = f"filter({deleted}, (v) => equals(toLower(v.name), toLower({kv_new})))"
    # The playbooks a rerun installs again: their managed identities and the secret URI they read now.
    pb = {k: f"steps('playbooks').pb_{k}" for k, _ in PLAYBOOKS}
    pb_principals = [dig(pb[k], ["identity", "principalId"]) for k, _ in PLAYBOOKS]
    current_uri = dig(pb["enrich"], ["properties", "parameters", "keyVaultSecretUri", "value"])
    # Role assignments made outside this deployment, which would make its own grant fail with RoleAssignmentExists. The
    # deployment's own (an earlier run's) carry the description 'Abstract playbook ...' and are re-applied in place.
    pb_target_kv = ("if(equals(steps('playbooks').apiKeyMode, 'create'), " + kv_new + ", if(equals(steps('playbooks').apiKeyMode, "
                    "'existing'), coalesce(steps('playbooks').kvExisting, ''), ''))")
    dest_target_kv = ("if(equals(steps('app').destKeyMode, 'create'), coalesce(steps('app').destKvNameNew, ''), "
                      "coalesce(steps('app').destKvExisting, ''))")
    target_kv = f"if({dest_pb}, {dest_target_kv}, {pb_target_kv})"
    DEST_SUBS[:] = [(dest_target_kv, "''"), (DEST_SECRET_NAME, "'abstract-api-key'"), (DEST_APP, "bool('false')")]
    secret_name = (f"if({dest_pb}, {DEST_SECRET_NAME}, "
                   f"coalesce(steps('playbooks').apiKeySecretName, 'abstract-api-key'))")
    any_key = f"or({dest_pb}, {key_stored})"   # with pb_on: this deployment stores the key the playbooks read
    secret_id = f"concat({RGID}, '/providers/Microsoft.KeyVault/vaults/', {target_kv}, '/secrets/', {secret_name})"
    no_secret = f"or(not({any_key}), empty({target_kv}))"
    grant_eff = f"if(and({pb_on}, {any_key}), steps('playbooks').grantPlaybookRoles, bool('true'))"
    ws_ra = f"if({IS_NEW_WS}, parse('[]'), coalesce(steps('playbooks').raWsApi.value, parse('[]')))"
    sec_ra = f"if({no_secret}, parse('[]'), coalesce(steps('playbooks').raSecretApi.value, parse('[]')))"

    def held(rows: str, role: str, scope: str) -> str:
        mine = ", ".join(f"equals(coalesce(a.properties.principalId, ''), {p})" for p in pb_principals)
        return (f"filter({rows}, (a) => and(contains(toLower(coalesce(a.properties.roleDefinitionId, '')), '{role}'), "
                f"equals(toLower(coalesce(a.properties.scope, '')), toLower({scope})), "
                f"not(startsWith(coalesce(a.properties.description, ''), 'Abstract playbook ')), or({mine})))")
    responder_held = held(ws_ra, SENTINEL_RESPONDER, WS_ID)
    secrets_user_held = held(sec_ra, KEY_VAULT_SECRETS_USER, secret_id)
    playbooks = [
        checkbox("deployPlaybooks", "Install the playbooks (Enrich incident, Verdict, Tune at source)",
                 "What: three Logic Apps that call the Abstract API from an incident: add Abstract context, ask for a "
                 "verdict, and tune noisy sources at the pipeline. Each has a managed identity and a Microsoft Sentinel "
                 "API connection. Consequence: they do nothing until run from an incident or an automation rule. "
                 "Portal: Microsoft Sentinel > Automation > Active playbooks."),
        dropdown("baseUrlChoice", "Abstract environment",
                 "What: which Abstract API the playbooks call. When: Abstract tells you if your tenant is elsewhere.",
                 [{"label": "Abstract production (api.abstractsecurity.app)", "value": "https://api.abstractsecurity.app"},
                  {"label": "Another Abstract environment", "value": "other"}],
                 default="Abstract production (api.abstractsecurity.app)", visible=f"[{pbk}]"),
        textbox("baseUrlOther", "Abstract API base URL",
                "What: the HTTPS base URL of the Abstract API the playbooks call, as Abstract gave it to you, without a "
                "trailing slash.",
                placeholder="https://api.example.abstractsecurity.app", required=True,
                visible=f"[and({pbk}, equals(steps('playbooks').baseUrlChoice, 'other'))]",
                validations=[{"regex": "^https://[A-Za-z0-9.-]+(:[0-9]+)?$", "message": "An https:// URL with no path or trailing slash."}]),
        textbox("abstractVendorAccountId", "Abstract vendor account ID",
                "What: your Abstract tenant's vendor account ID, sent as x-as-vendor-account-id. When: leave empty to "
                "set it later on each playbook (Logic app > Parameters). Portal: in Abstract, your account settings.",
                placeholder="Leave empty to set it later", visible=f"[{pbk}]"),
        info("pbUseDest", "The playbooks use the vendor account ID, the Abstract API key and the Abstract environment you "
             "gave for the Abstract destinations on the Abstract app tab, so this tab does not ask for them.", visible=f"[and({pb_on}, {dest_pb})]"),
        options("apiKeyMode", "Store my Abstract API key now",
                TOOLTIP["apiKeyMode"],
                [("In a new Key Vault", "create"), ("In an existing Key Vault (pick it)", "existing"),
                 ("I already have a secret", "secret"), ("Later", "later")], "Later", visible=f"[{pbk}]"),
        {"name": "apiKey", "type": "Microsoft.Common.PasswordBox",
         "label": {"password": "Abstract API key", "confirmPassword": "Confirm the Abstract API key"},
         "toolTip": "What: the Abstract API key the playbooks send to Abstract. It is written as a Key Vault secret and sent "
                    "to the template as a secure parameter only. When: have the key Abstract issued for your tenant to hand; "
                    "choose 'Later' if you do not. Consequence: anyone who can read the secret can call the Abstract API as "
                    "your tenant; a later run that stores the key again writes a new version. Portal: Key vaults > the vault > "
                    "Objects > Secrets > the secret.",
         "constraints": {"required": True, "regex": "^\\S+$", "validationMessage": "The key as Abstract gave it, with no spaces."},
         "options": {"hideConfirmation": False}, "visible": f"[and({pbk}, {key_stored})]"},
        textbox("kvNameNew", "New Key Vault name",
                TOOLTIP["kvNameNew"],
                placeholder="abstract-sentinel-kv", required=True,
                visible=f"[and({pbk}, equals(steps('playbooks').apiKeyMode, 'create'))]",
                validations=[
                    {"regex": "^[A-Za-z](?!.*--)[A-Za-z0-9-]{1,22}[A-Za-z0-9]$",
                     "message": "3 to 24 letters, digits and hyphens, starting with a letter, ending with a letter or digit, no two hyphens in a row."},
                    {"isValid": f"[empty({kv_here})]",
                     "message": "A Key Vault with this name is already in this resource group. Choose 'In an existing Key Vault' "
                                "and pick it: creating it again would reset its network settings to public access."},
                    {"isValid": f"[empty({kv_deleted})]",
                     "message": "A deleted Key Vault with this name is still held under purge protection (up to 7 days after "
                                "it was deleted), so Azure refuses the name. Pick another name, or recover that vault and "
                                "choose 'In an existing Key Vault'."},
                    {"isValid": f"[or(empty({kv_new}), coalesce(steps('playbooks').kvNameApi.nameAvailable, bool('true')))]",
                     "message": "Azure says this Key Vault name is taken (a vault anywhere in Azure, possibly one an earlier run "
                                "created here). Pick another name, or choose 'In an existing Key Vault' to reuse a vault in this "
                                "resource group."},
                ]),
        info("kvExistsHere",
             f"[concat('Key Vault ', {kv_new}, ' is already in this resource group. Choose In an existing Key Vault and pick "
             f"it: Create new would apply the new-vault settings to it again and reopen a vault you locked down.')]",
             icon="Warning", visible=f"[and({pbk}, equals(steps('playbooks').apiKeyMode, 'create'), not(empty({kv_here})))]"),
        api("kvDeletedApi", {"method": "GET",
                             "path": "[concat('/subscriptions/', @SUB@, '/providers/Microsoft.KeyVault/deletedVaults?api-version=2023-07-01')]"}),
        api("kvNameApi", {"method": "POST",
                          "path": "[concat('/subscriptions/', @SUB@, '/providers/Microsoft.KeyVault/checkNameAvailability?api-version=2023-07-01')]",
                          "body": {"name": "[coalesce(steps('playbooks').kvNameNew, 'abskvs-placeholder')]", "type": "Microsoft.KeyVault/vaults"}}),
        api("kvListApi", {"method": "GET", "path": f"[concat({RGID}, '/providers/Microsoft.KeyVault/vaults?api-version=2023-07-01')]"}),
        dropdown("kvExisting", "Existing Key Vault in this resource group",
                 "What: the Key Vaults in this resource group, read live, each marked with its permission model. When: pick the "
                 "vault your team keeps integration secrets in. Consequence: the key is written into it as a new secret (or a "
                 "new version of it); nothing else in the vault changes. Portal: Key vaults, filtered to this resource group.",
                 kv_items, visible=f"[and({pbk}, equals(steps('playbooks').apiKeyMode, 'existing'))]", filter_=True),
        blocker("noKvBlock", "Key Vault required", "There is no Key Vault in this resource group. Choose 'In a new Key Vault'.",
                f"[and({pbk}, equals(steps('playbooks').apiKeyMode, 'existing'), empty({vaults}))]"),
        info("kvAccessPolicies",
             "This vault uses access policies, not Azure RBAC, so the Key Vault Secrets User grant has no effect there. After "
             "the deployment, add an access policy with the Get secret permission for each playbook (Key vaults > the vault > "
             "Access policies), or pick a vault that uses Azure role-based access control.",
             icon="Warning", visible=f"[and({pbk}, equals(steps('playbooks').apiKeyMode, 'existing'), "
                                    f"not(empty(coalesce(steps('playbooks').kvExisting, ''))), not({kv_rbac}))]"),
        textbox("apiKeySecretName", "Secret name",
                "What: the name of the secret that holds the key. When: keep abstract-api-key unless your naming standard says "
                "otherwise. Consequence: a secret of that name already in the vault gets a new version, and the playbooks read "
                "the latest version. Portal: Key vaults > the vault > Objects > Secrets.",
                default="abstract-api-key", required=True, visible=f"[and({pbk}, {key_stored})]",
                validations=[{"regex": "^[0-9A-Za-z-]{1,127}$", "message": "1 to 127 letters, digits and hyphens."}]),
        checkbox("grantPlaybookRoles", "Grant the playbooks their roles",
                 TOOLTIP["grantPlaybookRoles"],
                 default=True, visible=f"[and({pb_on}, {any_key})]"),
        *[api(f"pb_{k}", {"method": "GET", "path": f"[concat({RGID}, '/providers/Microsoft.Logic/workflows/{name}?api-version=2019-05-01')]"})
          for k, name in PLAYBOOKS],
        api("raWsApi", {"method": "GET", "path": ws_get("/providers/Microsoft.Authorization/roleAssignments?api-version=2022-04-01&$filter=atScope()")}),
        api("raSecretApi", {"method": "GET", "path": f"[if({no_secret}, {NOOP_GET}, concat({secret_id}, "
                                                     f"'/providers/Microsoft.Authorization/roleAssignments?api-version=2022-04-01&$filter=atScope()'))]"}),
        info("skipResponder",
             f"[concat('Microsoft Sentinel Responder on this workspace is already assigned to ', string(length({responder_held})), "
             f"' of the three Abstract playbooks by an assignment made outside this deployment, so the deployment does not grant "
             f"it: a second assignment fails with RoleAssignmentExists. Grant it yourself to any playbook that lacks it: the "
             f"workspace > Access control (IAM).')]",
             visible=f"[and({pb_on}, {grant_eff}, not(empty({responder_held})))]"),
        info("skipSecretsUser",
             f"[concat('Key Vault Secrets User on the secret is already assigned to ', string(length({secrets_user_held})), "
             f"' of the three Abstract playbooks by an assignment made outside this deployment, so the deployment does not grant "
             f"it: a second assignment fails with RoleAssignmentExists. Grant it yourself to any playbook that lacks it: the "
             f"secret > Access control (IAM).')]",
             visible=f"[and({pb_on}, {any_key}, {grant_eff}, not(empty({secrets_user_held})))]"),
        info("keepSecret",
             f"[concat('The installed playbooks read the Abstract API key from ', {current_uri}, '. Later keeps that secret: "
             f"this deployment gives the same URI to the playbooks it installs again.')]",
             visible=f"[and({pbk}, equals(steps('playbooks').apiKeyMode, 'later'), not(empty({current_uri})))]"),
        options("kvMode", "Your Abstract API key secret",
                "What: how to find the secret you made yourself. The key itself never enters this deployment. When: 'Pick a "
                "secret' lists vaults and their secrets; 'Enter the URI' for a vault you cannot list. Consequence: a wrong "
                "secret fails each playbook at its first Abstract call.",
                [("Pick a secret", "pick"), ("Enter the URI", "manual")], "Pick a secret",
                visible=f"[and({pbk}, equals(steps('playbooks').apiKeyMode, 'secret'))]"),
    {"name": "kvSelector", "type": "Microsoft.Solutions.ResourceSelector", "label": "Key Vault",
         "resourceType": "Microsoft.KeyVault/vaults",
         "toolTip": "What: the vaults in your subscriptions that you can see. Pick the one that holds (or will hold) the "
                    "Abstract API key. Consequence: none on the vault; the deployment does not change it.",
         "options": {"filter": {"subscription": "onBasics"}},
         "visible": f"[and({pbk}, equals(steps('playbooks').apiKeyMode, 'secret'), equals(steps('playbooks').kvMode, 'pick'))]"},
        api("secretsApi", {"method": "GET", "path": f"[if(empty(coalesce({kv}.id, '')), {NOOP_GET}, concat({kv}.id, '/secrets?api-version=2023-07-01'))]"}),
        dropdown("kvSecret", "Secret holding the Abstract API key",
                 "What: the vault's secrets, listed through Azure Resource Manager (names and URIs only; values are never "
                 "read). Consequence: the playbooks read the latest version of this secret on every run, so rotating the "
                 "key needs no redeploy.",
                 secret_items, visible=f"[and({pbk}, equals(steps('playbooks').apiKeyMode, 'secret'), equals(steps('playbooks').kvMode, 'pick'), not(empty(coalesce({kv}.id, ''))))]"),
        textbox("kvUriManual", "Secret URI",
                "What: the secret's URI with the Key Vault API version, as the playbooks call it. Find it: Key vault > "
                "Objects > Secrets > the secret > Secret Identifier, then add ?api-version=7.4.",
                placeholder="https://<vault>.vault.azure.net/secrets/abstract-api-key?api-version=7.4", required=True,
                visible=f"[and({pbk}, equals(steps('playbooks').apiKeyMode, 'secret'), equals(steps('playbooks').kvMode, 'manual'))]",
                validations=[{"regex": "^https://[A-Za-z0-9-]+\\.vault\\.azure\\.net/secrets/[A-Za-z0-9-]+(/[0-9a-f]{32})?\\?api-version=[0-9.]+(-preview)?$",
                              "message": "https://<vault>.vault.azure.net/secrets/<name>?api-version=7.4"}]),
        # Responder is granted in every key mode (main.bicep grantPlaybooks); Secrets User only when this deployment stores
        # the key. So the secret a customer made needs only Secrets User by hand.
        info("kvRbac",
             "After the deployment, give each playbook's managed identity 'Key Vault Secrets User' on your secret (Key "
             "vault > Objects > Secrets > the secret > Access control (IAM)). The deployment grants that role only on a key "
             "it stores; it grants 'Microsoft Sentinel Responder' on the workspace itself.",
             visible=f"[and({pbk}, equals(steps('playbooks').apiKeyMode, 'secret'))]"),
        info("kvRbacOff",
             "Grant the playbooks their roles is cleared: after the deployment, give each playbook's managed identity 'Key "
             "Vault Secrets User' on the secret and 'Microsoft Sentinel Responder' on the workspace yourself.",
             visible=f"[and({pb_on}, {any_key}, not(steps('playbooks').grantPlaybookRoles))]"),
        dropdown("lookbackHours", "Enrich-incident lookback",
                 "What: how far back the Enrich-incident playbook searches Abstract for related events. Consequence: a "
                 "longer window finds more context and takes longer to run.",
                 [{"label": f"{h} hour{'s' if h > 1 else ''}" if h < 48 else f"{h // 24} days", "value": h} for h in (1, 4, 12, 24, 48, 72, 168)],
                 default="24 hours", visible=f"[{pb_on}]"),
        dropdown("verdictConfidenceThreshold", "ASTRO Verdict: least confidence to act on",
                 "What: the ASTRO confidence at or above which the Verdict playbook records the verdict on the incident and "
                 "acts on it. Below it the playbook only comments; a confidence of 0 is never acted on. Consequence: a lower "
                 "value acts on weaker verdicts.",
                 [{"label": f"{v}%", "value": v} for v in (50, 60, 70, 80, 90, 95, 100)], default="80%", visible=f"[{pb_on}]"),
        checkbox("verdictCloseBenign", "ASTRO Verdict: close benign and false-positive incidents",
                 "What: lets the Verdict playbook close an incident whose verdict is benign or a false positive at or above "
                 "the confidence above, with the matching classification. Consequence: off, it only comments.",
                 default=False, visible=f"[{pb_on}]"),
        info("kvSecretConnectionKey",
             "With a secret you already have, the deployment cannot read the key: after it, set the key on each of the "
             "three API connections abstractsecurity-Abstract-Enrich-Incident, -Abstract-Verdict and -Abstract-Tune-At-Source "
             "(API connection > Edit API connection > API key: Bearer and the key), or each playbook run fails with HTTP 401 "
             "and comments that on the incident. Choose 'In a new Key Vault' or 'In an existing Key Vault' to have the "
             "deployment set it.",
             icon="Warning", visible=f"[and({pb_on}, equals(steps('playbooks').apiKeyMode, 'secret'))]"),
        blocker("kvTemplateDeploymentBlock", "Key Vault: template deployment is off",
                "The playbooks' Abstract connections read the key from this vault through a Key Vault reference, which Azure "
                "refuses while the vault's 'Azure Resource Manager for template deployment' is off. Turn it on (Key vault > "
                "Settings > Access configuration), then reopen this form, or choose 'In a new Key Vault'.",
                f"[and({pb_on}, equals(steps('playbooks').apiKeyMode, 'existing'), "
                f"not(empty(coalesce(steps('playbooks').kvExisting, ''))), not({kv_tdep}))]"),
        api("raApi", {"method": "GET", "path": f"[concat({RGID}, '/providers/Microsoft.Authorization/roleAssignments?api-version=2022-04-01&$filter=atScope()')]"}),
        checkbox("deployPlaybookAutomationRules", "Automation rules that run Verdict and Tune at source",
                 "What: two automation rules that run the Verdict and Tune-at-source playbooks on new incidents. "
                 "Consequence: the deployment FAILS unless Microsoft Sentinel's own app (Azure Security Insights) holds "
                 "'Microsoft Sentinel Automation Contributor' on this resource group, granted about 10 minutes earlier. "
                 "The form checks for that role below.",
                 default=False, visible=f"[{pb_on}]"),
        info("autoRoleOk", "A 'Microsoft Sentinel Automation Contributor' assignment exists on this resource group. Make "
             "sure it is held by Azure Security Insights (app ID 98785600-1bb7-4fb9-b9fa-19afe2c8a360).", icon="Info",
             visible=f"[and({pb_on}, steps('playbooks').deployPlaybookAutomationRules, {has_auto})]"),
        info("autoRoleMissing",
             "No 'Microsoft Sentinel Automation Contributor' assignment was found on this resource group, so this "
             "deployment would fail. Clear the box, or first run in Cloud Shell: az role assignment create --assignee "
             "98785600-1bb7-4fb9-b9fa-19afe2c8a360 --role \"Microsoft Sentinel Automation Contributor\" --scope "
             "<this resource group's ID>, then wait about 10 minutes.",
             icon="Error", visible=f"[and({pb_on}, steps('playbooks').deployPlaybookAutomationRules, not({has_auto}))]"),
        blocker("autoRoleBlock", "Automation role missing", "Clear the box above, or grant the role first and start again.",
                f"[and({pb_on}, steps('playbooks').deployPlaybookAutomationRules, not({has_auto}))]"),
    ]

    # -------------------------------------------------------------------------------------------- Review aid
    sel = "coalesce(steps('vendors').nativeVendors, parse('[]'))"
    fams_sel = "coalesce(steps('vendors').laneFamilies, parse('[]'))"
    on_main = "0"
    for fam in families:
        opts = sorted({v.get("option", v["name"]) for v in vendors if v.get("family", "main") == fam})
        if not opts:
            continue
        n = f"length(filter({sel}, (v) => contains(parse('{json.dumps(opts)}'), v)))"
        on_main = f"add({on_main}, {n if fam == 'main' else f"if(contains({fams_sel}, '{fam}'), 0, {n})"})"
    flows = (f"add(add(add(1, if(steps('asim').enableAsim, length(coalesce(steps('asim').asimSchemas, parse('[]'))), 0)), "
             f"if(and({lake_on}, not(empty({lake_cats}))), 1, 0)), {on_main})")
    vendors_step.append(info("budget", f"[concat('This configuration gives the main Data Collection Rule ', string({flows}), "
                                       f"' of the 20 dataflows Azure allows: 1 for the Abstract table (AbstractEventLogs_CL), one per ASIM "
                                       f"schema, one for the lake and one per vendor table that stays on the main rule. A vendor "
                                       f"table whose family is ticked under Family rules runs on that family rule instead.')]"))

    steps = [
        {"name": "app", "label": "Abstract app", "elements": app},
        {"name": "collection", "label": "Data collection", "elements": collection},
        {"name": "asim", "label": "ASIM", "elements": asim},
        {"name": "lake", "label": "Data lake", "elements": lake},
        {"name": "vendors", "label": "Vendor tables", "elements": vendors_step},
        {"name": "content", "label": "Content", "elements": content, "after": [existing_dp_section]},
        {"name": "playbooks", "label": "Playbooks", "elements": playbooks},
    ]

    # TagsByResource outputs {"<resource type>": {tags}}. Bracket indexing is not in the form language (it stops the form,
    # measured), and the type name has '/' and '.', so the one object the control holds is cut out of its JSON text.
    tags_type = "Microsoft.Insights/dataCollectionRules"
    tags_prefix = '{"' + tags_type + '":'
    # if() evaluates both branches, and parse('') stops the form ("Unexpected end of JSON input", measured), so parse() sits
    # outside the if() and always receives valid JSON.
    # A non-empty fallback, for the same reason as FALLBACK_ROW (defensive).
    tags_safe = f"coalesce({B('tags')}, parse('{{\"_\":\"\"}}'))"
    tags_text = f"string({tags_safe})"
    tags_output = (f"[parse(if(contains({tags_safe}, '{tags_type}'), substring({tags_text}, {len(tags_prefix)}, "
                   f"sub(length({tags_text}), {len(tags_prefix) + 1})), '{{}}'))]")

    outputs = {
        "location": "[@LOC@]",
        "createWorkspace": f"[{IS_NEW_WS}]",
        "workspaceName": f"[coalesce({WS_NAME}, '')]",
        "workspaceRetentionDays": f"[coalesce({B('workspaceRetentionDays')}, 90)]",
        "existingWorkspaceLocation": f"[if({IS_NEW_WS}, '', coalesce({WS_ROW}.location, ''))]",
        "tags": tags_output,
        "principalId": f"[if(equals(steps('app').appMode, 'manual'), steps('app').principalIdManual, if({sp_has_app}, {sp_obj}, ''))]",
        "appMode": "[if(equals(steps('app').appMode, 'script'), 'CreateWithScript', 'Existing')]",
        "appManagedIdentityResourceId": "[if(equals(steps('app').appMode, 'script'), steps('app').appIdentityId, '')]",
        "appDisplayName": "[if(equals(steps('app').appMode, 'script'), coalesce(steps('app').appDisplayName, 'Abstract-Sentinel-App'), 'Abstract-Sentinel-App')]",
        "appKeyVaultMode": "[if(equals(steps('app').appMode, 'script'), steps('app').appKeyVaultMode, 'Create')]",
        "appKeyVaultName": "[if(and(equals(steps('app').appMode, 'script'), not(equals(steps('app').appKeyVaultMode, 'None'))), coalesce(steps('app').appKeyVaultName, ''), '')]",
        "installContentHubSolutions": f"[if({DP_ON}, steps('vendors').installContentHubSolutions, bool('false'))]",
        "dataCollectionEndpointName": f"[{dce_name}]",
        "dataCollectionRuleName": f"[{dcr_name}]",
        "customTablePlan": "[steps('collection').customTablePlan]",
        "customTableRetentionDays": "[steps('collection').customTableRetentionDays]",
        "enableDcrErrorLogs": "[steps('collection').enableDcrErrorLogs]",
        **{n: f"[if({DP_ON}, {x}, {y})]" for n, (x, y) in DUAL.items()},
        "asimSchemas": "[if(steps('asim').enableAsim, steps('asim').asimSchemas, parse('[\"*\"]'))]",
        "lakeTableName": f"[if({lake_on}, steps('lake').lakeTableName, '')]",
        "lakeCategories": f"[if({lake_on}, {lake_cats}, parse('[]'))]",
        "lakeRetentionDays": "[coalesce(steps('lake').lakeRetentionDays, 365)]",
        "oktaDomain": "[coalesce(steps('vendors').oktaDomain, '')]",
        "matchLaneKey": f"[if({DP_ON}, steps('vendors').matchLaneKey, bool('false'))]",
        "deployDataConnectors": "[steps('content').deployDataConnectors]",
        "deployParsers": "[steps('content').deployParsers]",
        "deployAnalyticsRules": "[steps('content').deployAnalyticsRules]",
        "deployHuntingQueries": "[steps('content').deployHuntingQueries]",
        "deployWorkbooks": "[steps('content').deployWorkbooks]",
        "deployAutomationRules": "[steps('content').deployAutomationRules]",
        "enabledAnalyticsRules": "[if(steps('content').deployAnalyticsRules, coalesce(steps('content').enabledAnalyticsRules, parse('[]')), parse('[]'))]",
        "enableAutomationRules": "[steps('content').enableAutomationRules]",
        "deployPlaybooks": f"[{pb_on}]",
        "deployPlaybookAutomationRules": f"[and({pb_on}, steps('playbooks').deployPlaybookAutomationRules)]",
        "abstractBaseUrl": "[if(equals(steps('playbooks').baseUrlChoice, 'other'), steps('playbooks').baseUrlOther, "
                           "coalesce(steps('playbooks').baseUrlChoice, 'https://api.abstractsecurity.app'))]",
        "abstractVendorAccountId": "[coalesce(steps('playbooks').abstractVendorAccountId, '')]",
        # Later on a rerun keeps the URI the installed playbooks read now, or the rerun would clear it.
        "keyVaultSecretUri": f"[if(and({pb_on}, equals(steps('playbooks').apiKeyMode, 'later')), {current_uri}, "
                             f"if(not(and({pb_on}, equals(steps('playbooks').apiKeyMode, 'secret'))), '', if(equals(steps('playbooks').kvMode, 'pick'), if(empty(coalesce(steps('playbooks').kvSecret, '')), '', "
                             f"concat(steps('playbooks').kvSecret, '?api-version=7.4')), if(equals(steps('playbooks').kvMode, 'manual'), "
                             f"steps('playbooks').kvUriManual, ''))))]",
        "lookbackHours": "[coalesce(steps('playbooks').lookbackHours, 24)]",
        "verdictConfidenceThreshold": "[coalesce(steps('playbooks').verdictConfidenceThreshold, 80)]",
        "verdictCloseBenign": "[coalesce(steps('playbooks').verdictCloseBenign, false)]",
        # A hidden control's output is omitted, so each of these is written as if(shown, control, default).
        "keyVaultMode": f"[if(and({pb_on}, equals(steps('playbooks').apiKeyMode, 'create')), 'Create', "
                        f"if(and({pb_on}, equals(steps('playbooks').apiKeyMode, 'existing')), 'Existing', 'None'))]",
        "abstractApiKey": f"[if(and({pb_on}, {key_stored}), steps('playbooks').apiKey, '')]",
        "keyVaultName": f"[if(and({pb_on}, equals(steps('playbooks').apiKeyMode, 'create')), coalesce(steps('playbooks').kvNameNew, ''), "
                        f"if(and({pb_on}, equals(steps('playbooks').apiKeyMode, 'existing')), coalesce(steps('playbooks').kvExisting, ''), ''))]",
        "keyVaultSecretName": f"[if(and({pb_on}, {key_stored}), coalesce(steps('playbooks').apiKeySecretName, 'abstract-api-key'), 'abstract-api-key')]",
        "grantPlaybookRoles": f"[{grant_eff}]",
        # Off when a playbook already holds the role from an assignment made outside this deployment (RoleAssignmentExists).
        # Responder is granted in every key mode, so it is checked in every key mode; Secrets User only on a stored key.
        "grantPlaybookResponder": f"[if({pb_on}, empty({responder_held}), bool('true'))]",
        "grantPlaybookSecretsUser": f"[if(and({pb_on}, {any_key}), empty({secrets_user_held}), bool('true'))]",
        # The form asks for the new vault's name, so the generated name and its suffix are never used.
        # A plain "", because the portal does not evaluate a bare [''] and sends that text (sandbox, 2026-11-12).
        "keyVaultNameSuffix": "",
        "createAbstractDestination": f"[{dest_pb}]",
        "abstractDestinationName": f"[if({dest_pb}, coalesce(steps('app').abstractDestinationName, ''), '')]",
        "abstractDestinationActive": f"[if({dest_pb}, steps('app').abstractDestinationActive, bool('true'))]",
        "abstractIntegrationId": f"[if({dest_pb}, steps('app').abstractIntegrationId, 'default.azure_sentinel_destination.0_1_1')]",
        # Not asked by the form: the client secret is typed (abstractClientSecret) or comes from the app's own vault.
        "abstractClientSecretUri": f"[if(and({dest_pb}, not({script}), equals(steps('app').clientSecretMode, 'kv')), "
                                    f"coalesce(steps('app').clientSecretUri, ''), '')]",
        "appSecretName": "abstract-sentinel-client-secret",
        # The picked app's client ID is the selector's appId, so it is not asked again.
        "abstractClientId": f"[if(and({dest_pb}, not({script})), if({sp_has_app}, {sp_app_id}, coalesce(steps('app').abstractClientId, '')), '')]",
        "abstractClientSecret": f"[if(and({dest_pb}, not({script}), equals(steps('app').clientSecretMode, 'typed')), "
                                f"coalesce(steps('app').abstractClientSecret, ''), '')]",
    }
    # The API key outputs: the destinations' own key when they are on (Abstract app tab), else the Playbooks tab's.
    # KEY_DUAL keeps both branches for the preset forms, which have only one of the two tabs.
    key_dest = {"abstractVendorAccountId": "coalesce(steps('app').destVendorAccountId, '')",
                "keyVaultSecretUri": "''",
                "keyVaultMode": "if(equals(steps('app').destKeyMode, 'existing'), 'Existing', 'Create')",
                "abstractApiKey": "steps('app').destApiKey",
                "keyVaultName": dest_target_kv,
                "keyVaultSecretName": DEST_SECRET_NAME,
                "abstractBaseUrl": "if(equals(steps('app').destBaseUrlChoice, 'other'), steps('app').destBaseUrlOther, "
                                   "coalesce(steps('app').destBaseUrlChoice, 'https://api.abstractsecurity.app'))"}
    KEY_DUAL.clear()
    for name, dexpr in key_dest.items():
        KEY_DUAL[name] = (dexpr, outputs[name][1:-1])
        outputs[name] = f"[if({dest_pb}, {dexpr}, {outputs[name][1:-1]})]"
    # Second sentences so every control answers what, when, consequence and where, without repeating a phrase already there.
    for el in [e for group in [basics] + [st["elements"] for st in steps] for e in group]:
        extra = TOOLTIP_SUFFIX.get(el["name"])
        if extra and isinstance(el.get("toolTip"), str):
            el["toolTip"] = el["toolTip"].rstrip() + " " + extra

    description = ("Choose the resource group that holds your Sentinel workspace, or a new one. Every field below explains "
                   "what it sets, when to change it and what follows.")
    return basics, steps, outputs, description


# ---------------------------------------------------------------------------------------------------------------
# The setup menu, the setup depth, and the preset forms
# ---------------------------------------------------------------------------------------------------------------
def _template_params() -> dict:
    return json.loads((SOLUTION / "azuredeploy.json").read_text())["parameters"]


def _literal(value) -> str:
    """A template default written as a form expression."""
    if isinstance(value, bool):
        return "bool('true')" if value else "bool('false')"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (dict, list)):
        return "parse('" + json.dumps(value, separators=(",", ":")) + "')"
    return "'" + str(value).replace("'", "''") + "'"


def _and_visible(el: dict, cond: str) -> None:
    v = el.get("visible", True)
    if v is True:
        el["visible"] = f"[{cond}]"
    elif v is False:
        return
    else:
        el["visible"] = f"[and({v[1:-1]}, {cond})]"


def apply_menu(basics: list, steps: list, outputs: dict) -> tuple[list, list, dict]:
    """Put the setup menu and depth on Basics, wrap each tab in a Section its part shows, hide advanced controls, and send
    template defaults for anything hidden."""
    params = _template_params()
    p_default = {k: v.get("defaultValue") for k, v in params.items()}

    # An escaped quote ('') inside a Basics expression stops the sandbox before the form opens
    # ("convertBasicsLocSubRGFunctions", measured 2026-11-12), so the menu texts must not contain an apostrophe.
    assert not [v for v, _, t in CHOICES if "'" in t], "CHOICES text must not contain an apostrophe"
    menu_text = "[" + "".join(f"if({_is(v)}, '{t.replace(chr(39), chr(39) * 2)}', " for v, _, t in CHOICES[:-1]) + \
        f"'{CHOICES[-1][2]}'" + ")" * (len(CHOICES) - 1) + "]"
    menu = [
        options("choice", "What do you want to set up?",
                TOOLTIP["choice"],
                [(l, v) for v, l, _ in CHOICES], CHOICE_LABEL[DEFAULT_CHOICE]),
        info("choiceInfo", menu_text),
        checkbox("partDataPlane", "Azure resources (workspace, endpoint, rule, tables, role for the Abstract app)",
                 "What: the Azure resources Abstract sends to. When: on for a first install. Consequence: off, the workspace "
                 "must already exist in this resource group. Portal: Monitor > Data Collection Rules.",
                 default=True, visible=f"[{_is('custom')}]"),
        checkbox("partContent", "Content (connector page, parser, rules, hunting queries, workbooks, playbooks)",
                 "What: the Microsoft Sentinel content for Abstract data. When: on unless you only want the Azure resources. "
                 "Consequence: its analytics rules read AbstractEventLogs_CL, so the Azure resources (endpoint, rule, tables) "
                 "must exist in the workspace, from this deployment or an earlier one. "
                 "Portal: Microsoft Sentinel > Content hub.", default=True, visible=f"[{_is('custom')}]"),
        blocker("noPartBlock", "Pick at least one part", "Tick at least one part, or choose another option above.",
                f"[and({_is('custom')}, not(or({B('partDataPlane')}, {B('partContent')})))]"),
        options("depth", "How much to show",
                TOOLTIP["depth"],
                [("Recommended settings", "recommended"), ("Show every setting", "all")], "Recommended settings"),
    ]
    basics = basics[:1] + menu + basics[1:]
    for el in basics:
        if el["name"] in ADVANCED:
            _and_visible(el, ADV_ON)

    wrapped = []
    for st in steps:
        for el in st["elements"]:
            if el["name"] in ADVANCED:
                _and_visible(el, ADV_ON)
        part = PART_EXPR[PART_OF_STEP[st["name"]]]
        section = {"name": f"on_{st['name']}", "type": "Microsoft.Common.Section", "label": st["label"],
                   "elements": st["elements"], "visible": f"[{part}]"}
        note = textblock(f"off_{st['name']}",
                         f"Not used by what you chose on Basics, so nothing on this tab is deployed. Go to Review + create, "
                         f"or go back to Basics and change the choice.", visible=f"[not({part})]")
        wrapped.append({"name": st["name"], "label": st["label"], "elements": [section, *st.get("after", []), note]})

    outputs = dict(outputs)
    outputs["deployDataPlane"] = f"[{DP_ON}]"
    outputs["deployContent"] = f"[{CT_ON}]"
    for name in ADVANCED_OUTPUTS:
        inner = outputs[name][1:-1]
        outputs[name] = f"[if({ADV_ON}, {inner}, {_literal(p_default[name])})]"

    return sectioned(basics), sectioned(wrapped), sectioned(outputs)


def sectioned(node):
    """Every reference to a tab's control, rewritten to go through the tab's Section (on_<tab>). A reference that already
    names a Section of the tab (on_...) is left alone."""
    rx = re.compile(r"steps\('(" + "|".join(PART_OF_STEP) + r")'\)\.(?!on_)")
    if isinstance(node, dict):
        return {k: sectioned(v) for k, v in node.items()}
    if isinstance(node, list):
        return [sectioned(v) for v in node]
    return rx.sub(lambda m: f"steps('{m.group(1)}').on_{m.group(1)}.", node) if isinstance(node, str) else node


def preset(cuid: dict, choice: str) -> dict:
    """The form with the menu fixed to one choice and the tabs that choice does not use left out."""
    doc = json.loads(json.dumps(cuid))
    parts = PARTS_BY_CHOICE[choice]
    p = doc["parameters"]
    drop_steps = {name for name, part in PART_OF_STEP.items() if part not in parts}
    menu_names = {"choice", "choiceInfo", "partDataPlane", "partContent", "noPartBlock"}
    at = next(i for i, e in enumerate(p["basics"]) if e["name"] == "choice")
    p["basics"] = [e for e in p["basics"] if e["name"] not in menu_names]
    p["basics"].insert(at, info("choiceInfo", f"This wizard sets up: {CHOICE_LABEL[choice]}. {CHOICE_TEXT[choice]}"))
    p["steps"] = [st for st in p["steps"] if st["name"] not in drop_steps]
    # An output that depends on whether the data plane is deployed takes the branch this preset's tabs have.
    for name, (x, y) in DUAL.items():
        if ("dp" in parts) != ("ct" in parts):
            p["outputs"][name] = "[" + resolve(sectioned(x if "dp" in parts else y), "cuid") + "]"
    # The API key outputs take the branch of the tab this preset has; with only the data plane, the destinations' key
    # or the template default.
    p_default = {k: v.get("defaultValue") for k, v in _template_params().items()}
    for name, (dexpr, pbexpr) in KEY_DUAL.items():
        if ("dp" in parts) == ("ct" in parts):
            continue
        expr = f"if({DEST_APP}, {dexpr}, {_literal(p_default[name])})" if "dp" in parts else pbexpr
        if name in ADVANCED_OUTPUTS:
            expr = f"if({ADV_ON}, {expr}, {_literal(p_default[name])})"
        p["outputs"][name] = "[" + resolve(sectioned(expr), "cuid") + "]"
    if "dp" not in parts:      # no Abstract app tab: no destinations, and nothing reads that tab
        text = json.dumps(doc, ensure_ascii=False)
        for sub, lit in DEST_SUBS:
            text = text.replace(json.dumps(resolve(sectioned(sub), "cuid"))[1:-1], lit)
        doc = json.loads(text)
        p = doc["parameters"]
    p["outputs"] = {k: v for k, v in p["outputs"].items()
                    if not any(f"steps('{n}')" in v for n in drop_steps)}
    text = json.dumps(doc, ensure_ascii=False)
    text = text.replace("basics('choice')", f"'{choice}'")
    for part in ("partDataPlane", "partContent"):
        text = text.replace(f"basics('{part}')", "bool('false')")
    return json.loads(text)


# ---------------------------------------------------------------------------------------------------------------
# Rendering per format
# ---------------------------------------------------------------------------------------------------------------
SCOPE = {
    "cuid": {"@SUB@": "subscription().subscriptionId", "@RGNAME@": "resourceGroup().name", "@LOC@": "location()"},
    "form": {"@SUB@": "steps('basics').resourceScope.subscription.subscriptionId",
             "@RGNAME@": "steps('basics').resourceScope.resourceGroup.name",
             "@LOC@": "steps('basics').resourceScope.location.name"},
}


def resolve(obj, fmt: str):
    if isinstance(obj, dict):
        return {k: resolve(v, fmt) for k, v in obj.items()}
    if isinstance(obj, list):
        return [resolve(v, fmt) for v in obj]
    if isinstance(obj, str):
        for k, v in SCOPE[fmt].items():
            obj = obj.replace(k, v)
        obj = re.sub(r"@B:(\w+)@", (lambda m: f"basics('{m.group(1)}')") if fmt == "cuid" else (lambda m: f"steps('basics').{m.group(1)}"), obj)
        # A lookup answered by the no-op path has no properties, so every properties read gets a filled-in fallback (defensive).
        obj = re.sub(r"(steps\('\w+'\)\.(?:on_\w+\.)?(?:tableApi|lakeApi|tbl_\w+))\.properties\.",
                     lambda m: f"coalesce({m.group(1)}.properties, parse('{{\"plan\":\"\",\"retentionInDays\":0,\"totalRetentionInDays\":0}}')).", obj)
        return obj
    return obj


def render() -> tuple[dict, dict]:
    basics, steps, outputs, description = build()
    basics, steps, outputs = apply_menu(basics, steps, outputs)
    cuid = {
        "$schema": "https://schema.management.azure.com/schemas/0.1.2-preview/CreateUIDefinition.MultiVm.json#",
        "handler": "Microsoft.Azure.CreateUIDef",
        "version": "0.1.2-preview",
        "parameters": resolve({
            "config": {"isWizard": False, "basics": {
                "description": description,
                "subscription": {"resourceProviders": RESOURCE_PROVIDERS},
                "resourceGroup": {"allowExisting": True},
                "location": {"label": "Region",
                             "toolTip": "What: the region of a new workspace and of the Data Collection Endpoint and Rule. "
                                        "With an existing workspace, the endpoint and rule follow the workspace's region "
                                        "whatever is chosen here.",
                             "resourceTypes": ["Microsoft.OperationalInsights/workspaces"]}}},
            "basics": basics,
            "steps": steps,
            "outputs": outputs,
        }, "cuid"),
    }
    scope_el = {"name": "resourceScope", "type": "Microsoft.Common.ResourceScope",
                "subscription": {"resourceProviders": RESOURCE_PROVIDERS},
                "resourceGroup": {"allowExisting": True},
                "location": {"label": "Region",
                             "toolTip": "What: the region of a new workspace and of the Data Collection Endpoint and Rule. "
                                        "With an existing workspace, the endpoint and rule follow the workspace's region "
                                        "whatever is chosen here.",
                             "resourceTypes": ["Microsoft.OperationalInsights/workspaces"]}}
    form_steps = [{"name": "basics", "label": "Basics", "description": description,
                   "elements": [scope_el] + basics}] + steps
    form = {
        "$schema": "https://schema.management.azure.com/schemas/2021-09-09/uiFormDefinition.schema.json#",
        "view": {"kind": "Form", "properties": {"title": "Abstract Security for Microsoft Sentinel", "steps": resolve(form_steps, "form")},
                 "outputs": {"kind": "ResourceGroup",
                             "resourceGroupId": "[steps('basics').resourceScope.resourceGroup.id]",
                             "location": "[steps('basics').resourceScope.location.name]",
                             "parameters": resolve(outputs, "form")}},
    }
    return cuid, form


def installer(form: dict) -> dict:
    """One ARM template that creates the Template Spec (template + form) in the resource group it is deployed to.
    It needs no CLI and no URL: Deploy a custom template > Build your own template in the editor > Load file.

    The template and form travel as JSON text in variables and are rebuilt with json(). Embedding them as objects fails:
    ARM evaluates every '[...]' string and treats any 'copy' key under properties as its own property loop, so the
    solution's nested copy blocks were rejected (InvalidTemplate, measured 2026-11-08)."""
    main = json.loads((SOLUTION / "azuredeploy.json").read_text())
    return {
        "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
        "contentVersion": "1.0.0.0",
        "metadata": {"description": "Creates the Template Spec 'Abstract Security for Microsoft Sentinel' with its guided portal form. "
                                    "Open it afterwards at Template specs > the spec > Deploy."},
        "variables": {"mainTemplateText": json.dumps(main, separators=(",", ":"), ensure_ascii=False),
                      "uiFormText": json.dumps(form, separators=(",", ":"), ensure_ascii=False)},
        "parameters": {
            "templateSpecName": {"type": "string", "defaultValue": "abstract-sentinel-solution",
                                 "metadata": {"description": "Name of the Template Spec."}},
            "templateSpecVersion": {"type": "string", "defaultValue": PACKAGE_VERSION,
                                    "metadata": {"description": "Version of the Template Spec. The default is the version of "
                                                                "the Abstract Security for Microsoft Sentinel package it holds."}},
            "location": {"type": "string", "defaultValue": "[resourceGroup().location]",
                         "metadata": {"description": "Region of the Template Spec resource. Where the solution itself deploys is chosen in the form."}},
        },
        "resources": [
            {"type": "Microsoft.Resources/templateSpecs", "apiVersion": "2022-02-01", "name": "[parameters('templateSpecName')]",
             "location": "[parameters('location')]",
             "properties": {"displayName": "Abstract Security for Microsoft Sentinel",
                            "description": "One deployment for the Abstract data plane and content in Microsoft Sentinel, with a guided form."}},
            {"type": "Microsoft.Resources/templateSpecs/versions", "apiVersion": "2022-02-01",
             "name": "[format('{0}/{1}', parameters('templateSpecName'), parameters('templateSpecVersion'))]",
             "location": "[parameters('location')]",
             "dependsOn": ["[resourceId('Microsoft.Resources/templateSpecs', parameters('templateSpecName'))]"],
             "properties": {"mainTemplate": "[json(variables('mainTemplateText'))]", "uiFormDefinition": "[json(variables('uiFormText'))]"}},
        ],
        "outputs": {"templateSpecVersionId": {"type": "string",
                                              "value": "[resourceId('Microsoft.Resources/templateSpecs/versions', parameters('templateSpecName'), parameters('templateSpecVersion'))]"}},
    }


HUB_SOLUTIONS = SOLUTION / "content" / "content-hub-solutions.json"


def content_hub_solutions() -> dict:
    """content/content-hub-solutions.json, which main.bicep loads for installContentHubSolutions: per vendor option, the
    Content hub solutions hub_solutions() names (the option's own, then HUB_EXTRAS) and their contentIds. A named solution
    with no recorded id is a gap: it is skipped and named in the deployment's contentHubSkippedLanes, never guessed; the
    option's other ids still install. Written from VENDOR_SOLUTIONS and HUB_EXTRAS so they cannot drift (--check)."""
    lanes = {}
    for option in VENDOR_SOLUTIONS:
        sols = hub_solutions(option)
        names = [n for n, _ in sols]
        ids = list(dict.fromkeys(i for _, i in sols if i))
        missing = [n for n, i in sols if not i]
        if not names:
            gap = "no vendor Content hub solution: the lane writes a Microsoft ASim table"
        elif missing:
            gap = f"no Content hub contentId recorded for {'; '.join(missing)}"
        else:
            gap = ""
        lanes[option] = {"solutions": names, "contentIds": ids, "gap": gap}
    return {"_comment": "Generated by tools/sentinel-solution/form/build_forms.py from VENDOR_SOLUTIONS. Do not edit.",
            "lanes": lanes}


def main(check: bool = False) -> int:
    cuid, form = render()
    hub_text = json.dumps(content_hub_solutions(), indent=2) + "\n"
    if check:
        if not HUB_SOLUTIONS.is_file() or HUB_SOLUTIONS.read_text() != hub_text:
            print(f"stale: {HUB_SOLUTIONS.relative_to(REPO)}")
            return 1
    else:
        HUB_SOLUTIONS.write_text(hub_text)
    docs = [(SOLUTION / "createUiDefinition.json", cuid), (TEMPLATE_SPEC / "uiFormDefinition.json", form),
            (TEMPLATE_SPEC / "templateSpec.installer.json", installer(form))]
    docs += [(PRESETS / f"createUiDefinition.{c}.json", preset(cuid, c)) for c in PARTS_BY_CHOICE]
    stale = 0
    for path, doc in docs:
        text = json.dumps(_brand(doc), indent=2, ensure_ascii=False) + "\n"
        if check:
            if not path.is_file() or path.read_text() != text:
                print(f"stale: {path.relative_to(REPO)}")
                stale += 1
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        print(f"wrote {path.name} ({len(text)} bytes)")
    return 1 if stale else 0


if __name__ == "__main__":
    import sys
    sys.exit(main("--check" in sys.argv))
