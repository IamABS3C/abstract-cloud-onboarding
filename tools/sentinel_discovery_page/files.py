"""The downloads beside the Sentinel Discovery page: docs/public/sentinel-discovery/files/.

Every file is a byte-for-byte copy of its source in the repository; the zip holds the same files under one top-level
folder, sentinel-discovery/, with a fixed timestamp so a rebuild gives the same bytes.
"""
from __future__ import annotations

import hashlib
import shutil
import zipfile
from pathlib import Path

from tools.sentinel_discovery_page.blocks import FOLDER

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "docs/public/sentinel-discovery"
TEMPLATE = REPO / "templates/azure/azure-destination-sentinel-discovery"
KIT = REPO / "tools/sentinel-discovery"
ZIP = "sentinel-discovery.zip"

# published name -> (source, what it is, which methods use it)
FILES: dict[str, tuple[Path, str, str]] = {
    "azuredeploy.json": (TEMPLATE / "azuredeploy.json",
                         "The ARM template. It creates the identity, the storage account, the two scripts and the workbook, and runs the inventory.",
                         "Deploy to Azure; the installer's run inside Azure"),
    "createUiDefinition.json": (TEMPLATE / "createUiDefinition.json",
                                "The portal form the Deploy to Azure button opens with the template.", "Deploy to Azure"),
    "parameters.example.json": (TEMPLATE / "parameters.example.json",
                                "A parameters file with the one required value. Copy it, add the parameters you want to change and pass it with --parameters @file.",
                                "Infrastructure as code (az deployment group create)"),
    "teardown.sh": (TEMPLATE / "scripts/teardown.sh",
                    "Removes what the template created: the identity's role assignments, then the discovery resource group with every report in it. It runs abstract-sentinel discovery remove, the same tool as the installer method.",
                    "Deploy to Azure; the installer"),
    "Get-SentinelInventory.ps1": (KIT / "Get-SentinelInventory.ps1",
                                  "The inventory script. The template runs this same file inside Azure, and the installer runs it here.", "The installer; by hand"),
    "abstract-discovery-menu.sh": (TEMPLATE / "scripts/abstract-discovery-menu.sh",
                                   "The earlier Bash menu's name, kept as a hand-off: it installs abstract-sentinel when it is missing and opens its menu, or passes the options it took over to it.",
                                   "Earlier links (hand-off)"),
    "abstract-discovery-menu.ps1": (TEMPLATE / "scripts/abstract-discovery-menu.ps1",
                                    "The same hand-off for PowerShell 7.", "Earlier links (hand-off)"),
    "queries.kql": (KIT / "queries.kql",
                    "The same reads as queries to paste into Logs and Resource Graph one at a time, for a team that runs no script.",
                    "Any, by hand"),
    "Sentinel-Inventory-Workbook.json": (KIT / "Sentinel-Inventory-Workbook.json",
                                         "The inventory workbook, as a gallery template to paste into the workbook editor.", "Any; also on its own"),
}


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write(out: Path = OUT) -> list[str]:
    d = out / "files"
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    for name, (src, _w, _m) in FILES.items():
        shutil.copyfile(src, d / name)
        if name.endswith(".sh"):
            (d / name).chmod(0o755)
    z = d / ZIP
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(FILES):
            zi = zipfile.ZipInfo(f"{FOLDER}/{name}", date_time=(2026, 12, 3, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = (0o755 if name.endswith(".sh") else 0o644) << 16
            zf.writestr(zi, (d / name).read_bytes())
    return sorted([*FILES, ZIP])
