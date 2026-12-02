"""Resources: Microsoft Learn pages per tab. The URLs come from the research files under abstract-customer-os
report-output/sentinel-destination-2026-11-07/research (onboarding-ux-2026-11-11.md, sentinel-capabilities-2026-11-08.md) and
tools/sentinel-ccf/ASSESSMENT.md. The guide's build.py links no Learn pages. Labels describe each page; they are not its title."""
from __future__ import annotations

from html import escape as e

from ..shell import TABS, Edition, View
from . import Ctx
from ._html import TAB_COLOUR, TAB_LABEL, section

C = "var(--teal)"
L = "https://learn.microsoft.com/en-us/"

LINKS: dict[str, list[tuple[str, str]]] = {
    "start": [
        ("Microsoft Sentinel in the Defender portal", "azure/sentinel/microsoft-sentinel-defender-portal"),
        ("Microsoft Sentinel data lake overview", "azure/sentinel/datalake/sentinel-lake-overview"),
        ("What's new in Microsoft Sentinel", "azure/sentinel/whats-new"),
    ],
    "discover": [
        ("Manage data and connectors", "azure/sentinel/manage-data-overview"),
        ("Plan costs and understand billing", "azure/sentinel/billing"),
        ("Reduce costs", "azure/sentinel/billing-reduce-costs"),
    ],
    "builder": [
        ("Deploy with Azure CLI and ARM templates", "azure/azure-resource-manager/templates/deploy-cli"),
        ("Deploy with Azure PowerShell and ARM templates", "azure/azure-resource-manager/templates/deploy-powershell"),
        ("Create a parameters file", "azure/azure-resource-manager/templates/parameter-files"),
        ("The Deploy to Azure button", "azure/azure-resource-manager/templates/deploy-to-azure-button"),
    ],
    "plan": [
        ("Ingest-time normalization (ASIM tables)", "azure/sentinel/normalization-ingest-time"),
        ("Which logs to send to the data lake", "azure/sentinel/datalake/sentinel-lake-log-ingestion-guidance"),
        ("Data lake connectors and tiers", "azure/sentinel/datalake/sentinel-lake-connectors"),
        ("Tables that support the Logs Ingestion API", "azure/azure-monitor/reference/tables-features"),
        ("Azure Monitor service limits", "azure/azure-monitor/fundamentals/service-limits"),
    ],
    "setup": [
        ("ARM template parameter files", "azure/azure-resource-manager/templates/parameter-files"),
        ("Create a data collection rule with the Azure CLI or PowerShell", "azure/azure-monitor/data-collection/data-collection-rule-create-edit"),
        ("Tutorial: send data with the Logs Ingestion API (portal)", "azure/azure-monitor/logs/tutorial-logs-ingestion-portal"),
        ("Add or delete tables and columns in Azure Monitor Logs", "azure/azure-monitor/logs/create-custom-table"),
        ("Register an application in Microsoft Entra ID", "entra/identity-platform/quickstart-register-app"),
    ],
    "build": [
        ("Data collection rule structure", "azure/azure-monitor/data-collection/data-collection-rule-structure"),
        ("Transformations in a data collection rule", "azure/azure-monitor/data-collection/data-collection-transformations"),
        ("Data transformation in Microsoft Sentinel", "azure/sentinel/data-transformation"),
        ("Filter and split transformations", "azure/sentinel/transformation-filter-split"),
    ],
    "sources": [
        ("Data collection pipeline overview", "azure/azure-monitor/data-collection/pipeline-overview"),
        ("Integration guide for partners", "azure/sentinel/isv/sentinel-integration-guide"),
    ],
    "content": [
        ("ASIM alert schema", "azure/sentinel/normalization-schema-alert"),
        ("UEBA reference", "azure/sentinel/ueba-reference"),
        ("Entity behaviors layer", "azure/sentinel/entity-behaviors-layer"),
        ("Summary rules", "azure/sentinel/summary-rules"),
        ("Analytics rules and custom detections", "azure/sentinel/compare-analytics-rules-custom-detections"),
    ],
    "prove": [
        ("Logs Ingestion API overview", "azure/azure-monitor/logs/logs-ingestion-api-overview"),
        ("KQL jobs on the data lake", "azure/sentinel/datalake/kql-jobs"),
    ],
    "compare": [
        ("SIEM migration", "azure/sentinel/siem-migration"),
        ("Data federation", "azure/sentinel/datalake/data-federation-overview"),
    ],
    "automate": [
        ("Create a push codeless connector", "azure/sentinel/create-push-codeless-connector"),
        ("Package a platform solution", "azure/sentinel/package-platform-solution"),
        ("Logs Ingestion API overview", "azure/azure-monitor/logs/logs-ingestion-api-overview"),
    ],
}


def view(edition: Edition, ctx: Ctx) -> View:
    cards = []
    for tid, label, _ in TABS:
        if tid not in LINKS:
            continue
        items = "".join(f'<li><a href="{e(L + path)}" target="_blank" rel="noopener">{e(text)}</a></li>' for text, path in LINKS[tid])
        cards.append(f'<div class="rescard" data-tab-links="{tid}" style="--c:{TAB_COLOUR[tid]}"><p class="cl">'
                     f'<a href="#{tid}">{e(TAB_LABEL[tid])}</a></p><ul>{items}</ul></div>')
    body = section("resources-learn", "Microsoft Learn", 'Read the source, <span class="bar">tab by tab.</span>',
                   "Microsoft's own pages behind each tab of this playbook. Read on 2026-11-08 and 2026-11-11.",
                   f'<div class="resgrid">{"".join(cards)}</div>', C)
    return View("resources", "Resources", C, "Resources", 'Microsoft\'s pages, <span class="bar">in one place.</span>',
                "The Microsoft Learn pages each tab draws on.", [("resources-learn", "Microsoft Learn")], body)
