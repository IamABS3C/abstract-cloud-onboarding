"""Every Azure deploy.sh names its deployment after the template, and a --name the caller passes wins.

The live test of the Sentinel templates (2026-10-25) deployed the content pack into the destination's resource
group: both deploy.sh files used Azure's default deployment name (the template file's name), so the second deploy
overwrote the first one's record and the destination README's verify step read back null outputs. Run against the
stub Azure CLI (fixtures/stub-az), which logs each call."""
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
STUB = HERE / "fixtures" / "stub-az"
SCRIPTS = sorted((REPO / "templates" / "azure").glob("*/deploy.sh"))
# The positional scope arguments each deployment scope takes before any flag.
SCOPE_ARGS = {"group": ["rg-1"], "sub": ["eastus"], "mg": ["mg-1", "eastus"], "tenant": ["eastus"]}


def _scope(script: Path) -> str:
    text = script.read_text()
    return next(s for s in SCOPE_ARGS if f"az deployment {s} " in text)


def _run(tmp_path, script, *extra):
    azlog = tmp_path / "az.log"
    azlog.write_text("")
    env = {"PATH": f"{STUB}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": str(tmp_path),
           "AZLOG": str(azlog), "STATE": str(tmp_path)}
    r = subprocess.run(["bash", str(script), *SCOPE_ARGS[_scope(script)], *extra], env=env, capture_output=True,
                       text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    return [line for line in azlog.read_text().splitlines() if line.startswith("az deployment ")]


def test_every_azure_template_has_a_deploy_script():
    assert len(SCRIPTS) >= 13


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.parent.name)
def test_deployment_is_named_after_the_template(tmp_path, script):
    calls = _run(tmp_path, script)
    assert calls, "no az deployment call"
    for call in calls:
        assert f"--name {script.parent.name} " in call, call


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.parent.name)
def test_a_later_name_wins(tmp_path, script):
    # az takes the last --name it is given, so the caller's comes after the default.
    for call in _run(tmp_path, script, "--name", "custom-name"):
        assert call.index(f"--name {script.parent.name}") < call.index("--name custom-name"), call
