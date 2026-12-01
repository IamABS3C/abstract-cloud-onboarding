"""The solution's lane families, read from the files the template itself loads, for the Sources, Build and Prove views.

Families and lanes: templates/azure/azure-destination-sentinel-solution/content/native-lanes.generated.json (families text,
one entry per lane) and content/native-vendors.json (okta). The Content hub solution that reads each lane's table:
tools/sentinel-solution/form/build_forms.py VENDOR_SOLUTIONS, the contentIds the portal form checks, measured on the lab
workspace. Nothing here is typed by hand except the Abstract row markers, which are the ones the guide's acceptance query
(guide_content.VERIFY_KQL) already uses."""
from __future__ import annotations

import importlib.util
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CONTENT = REPO / "templates/azure/azure-destination-sentinel-solution/content"
FORMS = REPO / "tools/sentinel-solution/form/build_forms.py"
ORDER = ["main", "csl", "syslog", "windows", "cloud", "endpoint", "saas"]

# The Content hub packages the lab workspace had installed when the lane screenshots were taken (2026-12-01), by display name
# as Content hub shows them. Listed only as what was installed; which table each reads comes from VENDOR_SOLUTIONS.
LAB_HUB_PACKAGES = ["Windows Security Events", "Amazon Web Services", "Cisco Cloud Security", "Common Event Format", "Syslog",
                    "ISC Bind", "Cisco ISE", "CrowdStrike Falcon Endpoint Protection", "Network Session Essentials",
                    "Palo Alto PAN-OS", "Netskope Web Transaction Events"]


# Content hub's display name where VENDOR_SOLUTIONS carries no contentId: read from the lab workspace's Content hub catalog
# (contentProductPackages) on 2026-12-01, contentId azuresentinel.azure-sentinel-solution-ciscoumbrella.
DISPLAY_NAMES = {"cisco-umbrella": "Cisco Cloud Security"}


@dataclass(frozen=True)
class Lane:
    name: str
    option: str
    family: str
    table: str
    solution: str


def _forms():
    spec = importlib.util.spec_from_file_location("sentinel_build_forms", FORMS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@lru_cache(maxsize=1)
def load() -> tuple[dict[str, str], list[Lane]]:
    """(family -> its description, every lane) in the template's own order."""
    gen = json.loads((CONTENT / "native-lanes.generated.json").read_text(encoding="utf-8"))
    vendors = json.loads((CONTENT / "native-vendors.json").read_text(encoding="utf-8"))["vendors"]
    solutions = _forms().VENDOR_SOLUTIONS
    lanes = []
    for l in vendors + gen["lanes"]:
        option = l.get("option", l["name"])
        table = l["outputStream"].split("-", 1)[1]
        solution = DISPLAY_NAMES.get(option) or (solutions.get(option) or {}).get("solution", "")
        lanes.append(Lane(l["name"], option, l.get("family", "main"), table, solution))
    families = gen["families"]
    assert set(families) == set(ORDER), sorted(families)
    return {k: families[k] for k in ORDER}, lanes


def tables_by_family() -> dict[str, list[str]]:
    _, lanes = load()
    out: dict[str, list[str]] = {f: [] for f in ORDER}
    for l in lanes:
        if l.table not in out[l.family]:
            out[l.family].append(l.table)
    return out


def marker(table: str) -> str | None:
    """The filter that keeps only Abstract's rows in a table, where the guide's acceptance query already has one."""
    if table == "AbstractEventLogs_CL":
        return "isnotempty(acs_type)"
    if table.startswith("ASim"):
        return "isnotempty(tostring(AdditionalFields.AbstractEventId))"
    if table in ("CommonSecurityLog", "Syslog"):
        return 'CollectorHostName == "Abstract"'
    return None


def family_kql(family: str) -> str:
    """Rows per table in the last hour, for every table a family's lanes write."""
    tables = tables_by_family()[family]
    if family == "main":  # the main rule's catch-all writes the Abstract table; its ASIM routes are in the acceptance query
        tables = ["AbstractEventLogs_CL"] + tables
    parts = []
    for t in tables:
        m = marker(t)
        where = "ingestion_time() > since" + (f" and {m}" if m else "")
        parts.append(f' ({t} | where {where} | summarize Rows = count() by Table = "{t}")')
    return ("// Rows in the last hour, per table this family writes\nlet since = ago(1h);\nunion isfuzzy=true\n"
            + ",\n".join(parts) + "\n| order by Table asc")
