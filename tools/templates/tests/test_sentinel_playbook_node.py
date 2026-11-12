"""Runs the playbook's node tests (tools/sentinel_playbook/tests) so pytest and CI cover the client logic.

The catalog and lane data the node tests need are dumped here, by this Python process, and passed in PB_CATALOG and PB_DATA,
so node never starts the repo's venv (which would create it and pip install over the network in CI)."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]


@pytest.mark.tools
def test_node_app_tests_pass(tmp_path):
    if not shutil.which("node"):
        if os.environ.get("REQUIRE_TOOLS") == "1":
            pytest.fail("node is required (REQUIRE_TOOLS=1)")
        pytest.skip("node not installed")
    from tools.sentinel_playbook.catalog import catalog_json
    from tools.sentinel_playbook.views import load_lanes

    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps(catalog_json()), encoding="utf-8")
    data = tmp_path / "data.json"
    data.write_text(json.dumps({"catalog": catalog_json(), "lanes": load_lanes()}), encoding="utf-8")
    files = sorted(str(p.relative_to(REPO)) for p in (REPO / "tools/sentinel_playbook/tests").glob("*.test.mjs"))
    assert files, "no node test files found"
    env = {**os.environ, "PB_CATALOG": str(catalog), "PB_DATA": str(data)}
    from tools.sentinel_playbook import wizard_data

    if wizard_data.source() == "export":  # the Builder's generators run on the real routes; without the package, on the fixture
        wizard = tmp_path / "wizard.json"
        wizard.write_text(json.dumps(wizard_data.load()), encoding="utf-8")
        env["PB_WIZARD"] = str(wizard)
    r = subprocess.run(["node", "--test", *files], cwd=REPO, capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stdout + r.stderr


def test_node_tests_take_their_data_from_the_environment():
    for f in (REPO / "tools/sentinel_playbook/tests").glob("*.test.mjs"):
        src = f.read_text(encoding="utf-8")
        if "venv-python.sh" in src:
            assert "process.env.PB_" in src.split("venv-python.sh")[0], f"{f.name} runs Python without an env override"
