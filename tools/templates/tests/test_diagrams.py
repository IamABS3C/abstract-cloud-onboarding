"""Every template ships a diagram in the house style, and every diagram draws only what its code builds.

render.py --check needs no draw.io: it reads each diagram.spec.json, and fails when a node inside
the customer's cloud claims to build something that is not in the template's code, names no
icon that exists, or leaves no path to Abstract unaccounted for. Rendering itself is checked by
the files being there; the PNGs are reviewed by eye when they change.
"""
import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("render", REPO / "tools" / "diagrams" / "render.py")
render = importlib.util.module_from_spec(spec)
spec.loader.exec_module(render)

FOLDERS = sorted(p.parent for p in (REPO / "templates").glob("*/*/template.yml"))


@pytest.mark.parametrize("folder", FOLDERS, ids=lambda f: f.name)
def test_every_template_has_a_checked_diagram(folder):
    spec_path = folder / "diagram.spec.json"
    assert spec_path.is_file(), f"{folder.name}: no diagram.spec.json"
    assert render.check(json.loads(spec_path.read_text()), folder, folder.parent.name) == []
    for out in ("diagram.drawio", "diagram.svg", "diagram.png"):
        assert (folder / out).is_file() and (folder / out).stat().st_size > 2000, f"{folder.name}: {out} missing or empty"


def test_check_refuses_a_node_the_code_does_not_build(tmp_path):
    folder = tmp_path / "gcp-source-x"
    folder.mkdir()
    (folder / "main.tf").write_text('resource "google_pubsub_topic" "abstract" {}\n')
    spec = {"frame": {"title": "T"}, "pages": [{"nodes": [
        {"id": "t", "icon": "gcp:pubsub", "builds": ["google_pubsub_topic"]},
        {"id": "s", "icon": "gcp:pubsub", "builds": ["google_logging_organization_sink"]},
        {"id": "p", "icon": "gcp:project"}],
        "edges": [{"from": "t", "to": "abstract"}]}]}
    problems = render.check(spec, folder, "gcp")
    assert any("'s' claims to build 'google_logging_organization_sink'" in p for p in problems)
    assert any("'p' must name what it builds" in p for p in problems)
    assert not any("'t'" in p for p in problems)
