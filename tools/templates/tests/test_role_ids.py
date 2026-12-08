"""Every GUID literal in an Azure template's Bicep or shell is a known id.

A role-definition id is opaque: a one-character typo (Key Vault Secrets Officer ...cd6 instead of
...cd7) compiles, passes ARM-TTK, and fails only at deploy time with RoleDefinitionDoesNotExist.
So every GUID in templates/azure/**/main.bicep and **/*.sh must be either a built-in role id in
ROLE_IDS or a named non-role id in NON_ROLE_IDS; an unknown GUID fails, and the fix is to check it
against Microsoft's list and add it here with its name.

Built-in role ids: each one checked on 2026-10-04 against the Microsoft Learn table at
https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "templates" / "azure"
GUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")

ROLE_IDS = {
    "8e3af657-a8ff-443c-a75c-2fe8c4bcb635": "Owner",
    "b24988ac-6180-42a0-ab88-20f7382dd24c": "Contributor",
    "acdd72a7-3385-48ef-bd42-f606fba81ae7": "Reader",
    "3913510d-42f4-4e42-8a64-420c390055eb": "Monitoring Metrics Publisher",
    "749f88d5-cbae-40b8-bcfc-e573ddc772fa": "Monitoring Contributor",
    "92aaf0da-9dab-42b6-94a3-d43ce8d16293": "Log Analytics Contributor",
    "b86a8fe4-44ce-4948-aee5-eccb2c155cd7": "Key Vault Secrets Officer",
    "4633458b-17de-408a-b874-0445c86b69e6": "Key Vault Secrets User",
    "2b629674-e913-4c01-ae53-ef4638d8f975": "Azure Event Hubs Data Sender",
    "a638d3c7-ab3a-418d-83e6-5f17a39d4fde": "Azure Event Hubs Data Receiver",
    "f526a384-b230-433a-b45c-95f59c4a2dec": "Azure Event Hubs Data Owner",
    "ba92f5b4-2d11-453d-a403-e96b0029c9fe": "Storage Blob Data Contributor",
    "2a2b9908-6ea1-4ae2-8e65-a410df84e7d1": "Storage Blob Data Reader",
    "b7e6dc6d-f1e8-4753-8033-0f276bb0955b": "Storage Blob Data Owner",
    "056cd41c-7e88-42e1-933e-88ba6a50c9c3": "SQL Security Manager",
    "f4c81013-99ee-4d62-a7ee-b3f1f648599a": "Microsoft Sentinel Automation Contributor",
}

# GUIDs that are not role definitions. Named so a new one has to be classified, not waved through.
NON_ROLE_IDS = {
    "00000003-0000-0000-c000-000000000000": "Microsoft Graph application (appId)",
    "c5393580-f805-4401-95e8-94b7a6ef2fc2": "Office 365 Management APIs application (appId)",
    "98785600-1bb7-4fb9-b9fa-19afe2c8a360": "Azure Security Insights application (appId), the Sentinel automation service principal",
    "85175a36-2f12-419a-96b4-18d5b0096531": "policy set: resource logs, allLogs category group, to Event Hub",
    "1020d527-2764-4230-92cc-7035e4fcf8a7": "policy set: resource logs, audit category group, to Event Hub",
    "9a04cb4d-8b47-4533-8e8e-b7a3c7742a0c": "policy: SQL server auditing to Event Hub",
    "cdfcce10-4578-4ecd-9703-530938e4abcb": "policy: Defender for Cloud continuous export to Event Hub",
    "2465583e-4e78-4c15-b6be-a36cbc7c8b0f": "policy: Activity Log to Log Analytics (cited in a comment)",
}

PLACEHOLDER = re.compile(r"^0{8}-0{4}-0{4}-0{4}-0{12}$")


def _sources(root: Path) -> list[Path]:
    return sorted(set(root.rglob("main.bicep")) | set(root.rglob("*.sh")))


def unknown_guids(root: Path) -> list[str]:
    out = []
    for f in _sources(root):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            for g in GUID.findall(line):
                g = g.lower()
                if g in ROLE_IDS or g in NON_ROLE_IDS or PLACEHOLDER.match(g):
                    continue
                out.append(f"{f.relative_to(root)}:{n}: unknown GUID {g}")
    return out


def test_every_guid_in_azure_templates_is_a_known_id():
    assert _sources(ROOT), "no Bicep or shell sources found"
    assert unknown_guids(ROOT) == []


def test_tables_do_not_overlap():
    assert not set(ROLE_IDS) & set(NON_ROLE_IDS)


def test_a_typoed_role_id_is_caught(tmp_path):
    # negative control: the defect this test exists for, planted in both source kinds
    (tmp_path / "t").mkdir()
    (tmp_path / "t" / "main.bicep").write_text("var kv = 'b86a8fe4-44ce-4948-aee5-eccb2c155cd6'\n")
    (tmp_path / "t" / "x.sh").write_text('KV="b86a8fe4-44ce-4948-aee5-eccb2c155cd6"\nOK="8e3af657-a8ff-443c-a75c-2fe8c4bcb635"\n')
    problems = unknown_guids(tmp_path)
    assert len(problems) == 2, problems
    assert all("eccb2c155cd6" in p for p in problems)
