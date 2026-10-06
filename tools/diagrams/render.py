#!/usr/bin/env python3
"""Render every template's diagram in one house style.

  python tools/diagrams/render.py                    # every template
  python tools/diagrams/render.py <id> [<id> ...]    # some templates
  python tools/diagrams/render.py --check            # specs only: frame, icons, builds; no draw.io needed

Each template folder holds a diagram.spec.json. It describes only what is particular to the
template: its nodes and edges inside the customer's cloud, and how they reach Abstract. The
`frame` block expands into the parts every diagram shares, so all 42 look like one family:

  - a title banner in the brand display face, with the template id under it;
  - the customer's cloud as the left boundary, headed by that cloud's own logo;
  - the Abstract panel on the right, headed by the official Abstract lockup, holding the
    node `abstract` that every data path ends at;
  - a legend: data flow, access and trust, optional.

Accuracy is a rule, not a style: every node inside the customer's cloud either names the
resource types the template builds ("builds": ["google_pubsub_topic"]) and each one must
appear in the template's own code, or it says it is already there ("existing": true). A
diagram that draws something the code does not build fails --check. That is how the old GCP
diagrams went wrong, and why they were removed.

Writes diagram.drawio, diagram.svg and diagram.png next to the spec. Success is decided by
the output files, never by the exporter's exit code (it returns 0 on failure).
"""
from __future__ import annotations

import copy
import os
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import drawio_gen  # noqa: E402

REPO = HERE.parents[1]
TEMPLATES = REPO / "templates"
ASSETS = HERE / "assets"

CLOUD = {
    "aws": {"logo": "clouds/aws-logo-on-dark.svg", "logo_w": 54, "logo_h": 32, "color": "#FF9900",
            "label": "Your AWS account"},
    "azure": {"logo": "clouds/azure-logo.svg", "logo_w": 34, "logo_h": 34, "color": "#2e9bf0",
              "label": "Your Azure tenant"},
    "gcp": {"logo": "clouds/google-cloud-logo-on-dark.svg", "logo_w": 150, "logo_h": 24, "color": "#4285F4",
            "label": "Your Google Cloud organization"},
}
# Where each cloud's template code lives, so "builds" can be checked against it.
CODE = {
    "aws": ["template.yaml", "*.sh", "terraform/*.tf"],
    "azure": ["main.bicep", "azuredeploy.json", "*.sh", "../_modules/**/*.bicep", "../_modules/**/*.sh"],
    "gcp": ["*.tf", "*.sh", "../_modules/**/*.tf"],
}
LEGEND = [("Data flow", "brand"), ("Access and trust", "amber"), ("Optional", "muted")]

CANVAS_W = 1640
CLOUD_X, CLOUD_W = 40, 1110
ABS_X, ABS_W = 1190, 410
TOP = 120


class SpecError(Exception):
    pass


def _asset(rel: str, spec_dir: pathlib.Path) -> str:
    """An img: icon path relative to the spec, which is how drawio_gen resolves it."""
    p = ASSETS / rel
    if not p.is_file():
        raise SpecError(f"asset not found: {rel}")
    return "img:" + os.path.relpath(p, spec_dir)


def _icon(icon: str, spec_dir: pathlib.Path) -> str:
    """gcp:<file> and azure:<category>/<file> name the official SVGs in assets/; aws:<name> stays a
    draw.io AWS stencil (the current official AWS architecture icons), resolved by drawio_gen."""
    vendor, _, name = icon.partition(":")
    if vendor == "gcp":
        return _asset(f"gcp/{name}.svg", spec_dir)
    if vendor == "azure":
        return _asset(f"azure/{name}.svg", spec_dir)
    if vendor == "abstract":
        return _asset(f"abstract/{name}.svg", spec_dir)
    return icon


def expand(spec: dict, spec_dir: pathlib.Path, cloud: str, template_id: str, integration: str | None = None) -> dict:
    """The house frame around the template's own nodes and edges."""
    s = copy.deepcopy(spec)
    f = s.pop("frame")
    page = s["pages"][0]
    h = int(f.get("height", 560))
    c = CLOUD[cloud]
    page["banner"] = {"title": f["title"], "subtitle": f"{f.get('subtitle', '')}   ·   {template_id}".strip(" ·"),
                      "x": 40, "y": 24, "w": 1200, "h": 70}
    page.setdefault("groups", [])
    page["groups"][:0] = [
        {"id": "cloud", "label": f.get("cloud_label", c["label"]), "kind": "plain", "color": c["color"],
         "x": CLOUD_X, "y": TOP, "w": CLOUD_W, "h": h},
        {"id": "abs", "label": "Abstract", "kind": "plain", "color": "#FF216B",
         "x": ABS_X, "y": TOP, "w": ABS_W, "h": h},
    ]
    nodes = page.setdefault("nodes", [])
    for n in nodes:
        if "icon" in n:
            n["icon"] = _icon(n["icon"], spec_dir)
        n.setdefault("parent", "cloud")
    lx = CLOUD_W - c["logo_w"] - 24
    nodes[:0] = [
        {"id": "cloud-logo", "label": "", "icon": _asset(c["logo"], spec_dir), "parent": "cloud",
         "x": lx, "y": 14, "w": c["logo_w"], "h": c["logo_h"]},
        {"id": "abs-logo", "label": "", "icon": _asset("abstract/abstract-logo-white.svg", spec_dir), "parent": "abs",
         "x": ABS_W - 150, "y": 12, "w": 126, "h": 30},
        {"id": "abstract", "label": f.get("abstract_label", "Abstract platform"),
         "sublabel": f.get("abstract_sublabel", "parses to ACS, detects, retains"),
         "icon": _asset("abstract/abstract-logo-mark.svg", spec_dir), "parent": "abs",
         "x": (ABS_W - 96) // 2, "y": int(f.get("abstract_y", h // 2 - 70)), "w": 96, "h": 96},
    ]
    y = TOP + h + 26
    page["badges"] = [{"id": f"legend-{i}", "text": t, "tone": tone, "x": 40 + i * 170, "y": y, "w": 150, "h": 26}
                      for i, (t, tone) in enumerate(LEGEND)] + page.get("badges", [])
    s["animate"] = False   # flowAnimation exports as a dashed line; data flow must read as solid
    if integration:
        nodes.append({"id": "abs-integration", "label": "Abstract integration", "sublabel": integration,
                      "icon": "plain", "parent": "abs", "x": 40, "y": int(f.get("integration_y", h - 96)),
                      "w": ABS_W - 80, "h": 64})
    page.setdefault("width", CANVAS_W)
    page.setdefault("height", y + 60)
    for n in nodes:
        if n.pop("existing", False):
            n["sublabel"] = "already in place" + (f"\n{n['sublabel']}" if n.get("sublabel") else "")
        n.pop("builds", None)
    return s


def check(spec: dict, folder: pathlib.Path, cloud: str) -> list[str]:
    where = f"{cloud}/{folder.name}"
    out = []
    if "frame" not in spec or not spec["frame"].get("title"):
        out.append(f"{where}: diagram.spec.json needs frame.title")
    code = ""
    for pat in CODE[cloud]:
        for p in folder.glob(pat):
            if p.is_file():
                code += p.read_text(encoding="utf-8", errors="replace")
    page = (spec.get("pages") or [{}])[0]
    ids = {"abstract", "cloud", "abs", "abs-integration"}
    for n in page.get("nodes", []):
        ids.add(n["id"])
        if n.get("parent", "cloud") == "abs":
            continue
        builds = n.get("builds")
        if not builds and not n.get("existing"):
            out.append(f"{where}: node {n['id']!r} must name what it builds (\"builds\") or say it is \"existing\"")
        for b in builds or []:
            if b not in code:
                out.append(f"{where}: node {n['id']!r} claims to build {b!r}, which is not in the template's code")
        if "icon" in n:
            try:
                _icon(n["icon"], folder)
            except SpecError as e:
                out.append(f"{where}: node {n['id']!r}: {e}")
    for g in page.get("groups", []):
        ids.add(g["id"])
    for e in page.get("edges", []):
        for end in (e["from"], e["to"]):
            if end not in ids:
                out.append(f"{where}: edge {e['from']}->{e['to']} names no node {end!r}")
    # Data reaches Abstract (sources) or leaves it (destinations); either way an edge touches it.
    touches = any("abstract" in (e["from"], e["to"]) for e in page.get("edges", []))
    if not touches and not spec.get("frame", {}).get("no_data_path"):
        out.append(f"{where}: no edge reaches or leaves Abstract (set frame.no_data_path for an access-only template)")
    if touches and spec.get("frame", {}).get("no_data_path"):
        out.append(f"{where}: frame.no_data_path is set but an edge touches Abstract; drop the flag")
    return out


def folders(ids: list[str]) -> list[pathlib.Path]:
    all_ = sorted(p.parent for p in TEMPLATES.glob("*/*/template.yml"))
    return [f for f in all_ if not ids or f.name in ids]


def main(argv: list[str]) -> int:
    only_check = "--check" in argv
    ids = [a for a in argv if not a.startswith("--")]
    problems, rendered = [], 0
    for folder in folders(ids):
        cloud = folder.parent.name
        spec_path = folder / "diagram.spec.json"
        if not spec_path.is_file():
            problems.append(f"{cloud}/{folder.name}: no diagram.spec.json")
            continue
        spec = json.loads(spec_path.read_text())
        found = check(spec, folder, cloud)
        problems += found
        if only_check or found:
            continue
        drawio = folder / "diagram.drawio"
        import yaml
        abstract = (yaml.safe_load((folder / "template.yml").read_text()) or {}).get("abstract") or {}
        drawio.write_text(drawio_gen.build(expand(spec, folder, cloud, folder.name, abstract.get("integration")),
                                           spec_dir=folder))
        outs = drawio_gen.render(drawio, ("svg", "png"), scale=2)
        if len(outs) != 2:
            problems.append(f"{cloud}/{folder.name}: render produced {[o.name for o in outs]}, wanted svg and png")
            continue
        rendered += 1
        print(f"rendered {cloud}/{folder.name}")
    for p in problems:
        print(p)
    print(f"{rendered} rendered, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
