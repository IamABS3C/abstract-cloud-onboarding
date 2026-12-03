"""The playbook's views. Each module exposes view(edition, ctx) -> View.

Ctx carries what the views read: proof.json, the solution's lane -> output stream map, the screenshots as data URIs,
the evidence paths behind each fact, the comparison rows, and `slots`, the HTML later tasks fill in (discover-steps,
automate-terraform, automate-connect, content-workbooks). discover-steps is filled from the guide snapshot."""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from pathlib import Path

from ..shell import TABS, Edition, View

HERE = Path(__file__).resolve().parent.parent
REPO = HERE.parents[1]
CONTENT = REPO / "templates/azure/azure-destination-sentinel-solution/content"
SHOTS = HERE / "shots"  # the playbook source; docs/public/sentinel-guide is the build output
SHOT_NAMES = ("ms-logs-abstract", "ms-logs-errors", "ms-dcr-json", "ms-deploy-outputs", "wb-overview", "wb-sources", "discover-report",
              "ccf-gallery", "ccf-connector", "ccf-confirm", "ccf-values")
# Lab screenshots (2026-12-01, redacted, OCR leak-checked) the views reference relatively as shots/<name>.webp, not as data URIs.
PAGE_SHOTS = ("ms-rg-resources", "ms-rg-deployments", "ms-dce-overview", "ms-dcr-main", "ms-dcr-family", "ms-hub-abstract",
              "ms-connector-abstract", "ms-analytics-active", "ms-hunting", "ms-workbooks", "ms-tables")


@dataclass
class Ctx:
    proof: dict
    lanes: dict[str, str]
    shots: dict[str, str]
    evidence: dict[str, str]
    compare: list[dict] = field(default_factory=list)
    slots: dict[str, str] = field(default_factory=dict)
    wizard: dict = field(default_factory=dict)  # tools.sentinel_wizards.export.dashboard_data(), rendered by the Builder tab


def data_uri(path: Path, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def load_lanes() -> dict[str, dict]:
    """Lane name -> {outputStream, family, familyOnly, option} from the solution's lane files: the stream the lane writes,
    its lane family (a family in laneFamilies gets its own Data Collection Rule), whether it runs only on that family's
    rule, and the nativeVendors name that turns it on. app.js computes the main rule and each family rule from it, as
    main.bicep does."""
    rows = json.loads((CONTENT / "native-vendors.json").read_text())["vendors"] + \
        json.loads((CONTENT / "native-lanes.generated.json").read_text())["lanes"]
    lanes = {l["name"]: {"outputStream": l["outputStream"], "family": l.get("family", "main"),
                         "familyOnly": bool(l.get("familyOnly")), "option": l.get("option", l["name"])} for l in rows}
    return dict(sorted(lanes.items()))


def load_ctx(slots: dict[str, str] | None = None) -> Ctx:
    proof = json.loads((HERE / "proof.json").read_text(encoding="utf-8"))
    evidence = {k: f["evidence"] for k, f in proof["facts"].items()}
    shots = {n: data_uri(SHOTS / f"{n}.webp", "image/webp") for n in SHOT_NAMES if (SHOTS / f"{n}.webp").is_file()}
    compare = json.loads((HERE / "compare.json").read_text(encoding="utf-8"))
    from ..guide_bridge import discovery_steps
    from ..wizard_data import load as load_wizard

    return Ctx(proof, load_lanes(), shots, evidence, compare, {"discover-steps": discovery_steps(), **(slots or {})}, load_wizard())


def all_views(edition: Edition, ctx: Ctx) -> list[View]:
    from . import automate, build, compare, content, discover, plan, prove, resources, setup, sources, start, wizard

    real = {m.__name__.rsplit(".", 1)[1]: m for m in (start, discover, plan, build, setup, sources, content, prove, compare, automate, resources)}
    real["builder"] = wizard  # the Builder tab; the module keeps the name tools/sentinel_wizards/CONTRACT.md gives it
    return [real[tab_id].view(edition, ctx) for tab_id, _, _ in TABS]
