"""Every command block the Sentinel Discovery page prints, and the proof each one needs.

A block is printed only when tools/sentinel-discovery/proof.json holds a passing run of the exact printed text (keyed by
its SHA-256). `python -m tools.sentinel_discovery_page.lab` runs them in scratch resource groups and records the result.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from tools.templates import homes

REPO = Path(__file__).resolve().parents[2]
PROOF = REPO / "tools/sentinel-discovery/proof.json"
FOLDER = "sentinel-discovery"   # the one folder the zip unpacks to
DEPLOYMENT = "azure-destination-sentinel-discovery"   # the name template.yml's verify command reads
MENU_RAW = "".join(homes.raw_folder_parts("templates/azure/azure-destination-sentinel-discovery/scripts"))  # tools/templates/homes.json
CLI_RAW = "".join(homes.raw_folder_parts("templates/azure/_cli/abstract-sentinel"))   # the installer abstract-sentinel

BLOCKS: dict[str, dict] = {
    "cli-signin": {"method": "cli", "shell": "bash", "code": (
        "az login\n"
        "az account set --subscription <subscription-id>")},
    "cli-deploy": {"method": "cli", "shell": "bash", "code": (
        f"cd {FOLDER}\n"
        "az group create -n <discovery-resource-group> -l <region>\n"
        f"az deployment group create -g <discovery-resource-group> -n {DEPLOYMENT} \\\n"
        "  --template-file azuredeploy.json \\\n"
        "  --parameters workspaceName=<workspace-name> workspaceResourceGroup=<workspace-resource-group>")},
    "outputs": {"method": "cli", "shell": "bash", "code": (
        f"az deployment group show -g <discovery-resource-group> -n {DEPLOYMENT} --query properties.outputs")},
    "download": {"method": "cli", "shell": "bash", "code": (
        f"SA=$(az deployment group show -g <discovery-resource-group> -n {DEPLOYMENT} --query properties.outputs.storageAccountName.value -o tsv)\n"
        f"RUN=$(az deployment group show -g <discovery-resource-group> -n {DEPLOYMENT} --query properties.outputs.runPrefix.value -o tsv)\n"
        f'az storage blob download --auth-mode login --account-name "$SA" -c sentinel-discovery -n "$RUN/report.html" -f report.html\n'
        f'az storage blob download --auth-mode login --account-name "$SA" -c sentinel-discovery -n "$RUN/inventory.zip" -f inventory.zip')},
    "ps-run": {"method": "ps", "shell": "PowerShell", "code": (
        "./Get-SentinelInventory.ps1 -SubscriptionId <subscription-id> -ResourceGroup <workspace-resource-group> -WorkspaceName <workspace-name>")},
    # the installer abstract-sentinel, started at its Discovery section (one line, Bash or PowerShell, in Cloud Shell)
    "installer-bash": {"method": "installer", "shell": "bash", "code": (
        f"curl -fsSL {CLI_RAW}install.sh | bash -s -- --start discovery")},
    "installer-ps": {"method": "installer", "shell": "PowerShell", "code": (
        f"& ([scriptblock]::Create((irm {CLI_RAW}install.ps1))) -Start discovery")},
    "cleanup-preview": {"method": "*", "shell": "bash", "code": (
        "./teardown.sh <discovery-resource-group>")},
    "cleanup": {"method": "*", "shell": "bash", "code": (
        "./teardown.sh <discovery-resource-group> --yes")},
}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def load_proof() -> dict:
    return json.loads(PROOF.read_text()) if PROOF.is_file() else {"blocks": {}}


def proven(bid: str, proof: dict | None = None) -> bool:
    proof = load_proof() if proof is None else proof
    rec = proof.get("blocks", {}).get(sha(BLOCKS[bid]["code"]))
    return bool(rec) and rec.get("status") == "passed"
