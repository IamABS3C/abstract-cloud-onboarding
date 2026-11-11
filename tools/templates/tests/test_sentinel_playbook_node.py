"""Runs the playbook's node tests (tools/sentinel_playbook/tests) so pytest and CI cover the client logic."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]


@pytest.mark.tools
def test_node_app_tests_pass():
    if not shutil.which("node"):
        if os.environ.get("REQUIRE_TOOLS") == "1":
            pytest.fail("node is required (REQUIRE_TOOLS=1)")
        pytest.skip("node not installed")
    files = sorted(str(p.relative_to(REPO)) for p in (REPO / "tools/sentinel_playbook/tests").glob("*.test.mjs"))
    assert files, "no node test files found"
    r = subprocess.run(["node", "--test", *files], cwd=REPO, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
