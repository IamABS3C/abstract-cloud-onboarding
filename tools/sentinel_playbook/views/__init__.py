"""The playbook's views. Each module exposes view(edition, ctx) -> View.

Ctx carries what the views read: proof.json, the solution's lane -> output stream map, the screenshots as data URIs,
the evidence paths behind each fact, the comparison rows, and `slots`, the HTML later tasks fill in (discover-steps,
automate-terraform, automate-connect). Build, Sources and Content stay placeholders until Task 5."""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from pathlib import Path

from ..shell import TABS, Edition, View

HERE = Path(__file__).resolve().parent.parent
REPO = HERE.parents[1]
CONTENT = REPO / "templates/azure/azure-destination-sentinel-solution/content"
SHOTS = REPO / "docs/public/sentinel-guide/shots"
SHOT_NAMES = ("ms-logs-abstract", "ms-logs-errors", "ms-dcr-json", "ms-deploy-outputs")


@dataclass
class Ctx:
    proof: dict
    lanes: dict[str, str]
    shots: dict[str, str]
    evidence: dict[str, str]
    compare: list[dict] = field(default_factory=list)
    slots: dict[str, str] = field(default_factory=dict)


def data_uri(path: Path, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def load_lanes() -> dict[str, str]:
    """Lane name -> the Data Collection Rule output stream it writes, from the solution's lane files."""
    lanes = {l["name"]: l["outputStream"] for l in json.loads((CONTENT / "native-lanes.generated.json").read_text())["lanes"]}
    lanes.update({v["name"]: v["outputStream"] for v in json.loads((CONTENT / "native-vendors.json").read_text())["vendors"]})
    return dict(sorted(lanes.items()))


def load_ctx(slots: dict[str, str] | None = None) -> Ctx:
    proof = json.loads((HERE / "proof.json").read_text(encoding="utf-8"))
    evidence = {k: f["evidence"] for k, f in proof["facts"].items()}
    shots = {n: data_uri(SHOTS / f"{n}.webp", "image/webp") for n in SHOT_NAMES if (SHOTS / f"{n}.webp").is_file()}
    compare = json.loads((HERE / "compare.json").read_text(encoding="utf-8"))
    return Ctx(proof, load_lanes(), shots, evidence, compare, dict(slots or {}))


def placeholder(tab_id: str, label: str, colour: str) -> View:
    title = f'{label} <span class="bar">placeholder</span>'
    body = '<section class="blk"><div class="wrap"><p class="lead">Content arrives in a later task.</p></div></section>'
    return View(tab_id, label, colour, label, title, "Placeholder view.", [], body)


def all_views(edition: Edition, ctx: Ctx) -> list[View]:
    from . import automate, compare, discover, plan, prove, resources, start

    real = {m.__name__.rsplit(".", 1)[1]: m for m in (start, discover, plan, prove, compare, automate, resources)}
    out = []
    for tab_id, label, colour in TABS:
        out.append(real[tab_id].view(edition, ctx) if tab_id in real else placeholder(tab_id, label, colour))
    return out
