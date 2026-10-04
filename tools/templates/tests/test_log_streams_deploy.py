"""The log-streams deploy.sh assigns report-only unless --enforce is given.

The old guided CLI path ran report-only first (effect=AuditIfNotExists, enforcementMode=DoNotEnforce)
under the heading "changes nothing". The Bicep defaults enforce (DeployIfNotExists, Default) and the
generated parameters.example.json is empty, so a deploy.sh that read only that file enforced across
the whole management group. Run against the stub Azure CLI (fixtures/stub-az)."""
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
FOLDER = HERE.parents[2] / "templates" / "azure" / "azure-source-all-logs-management-group-policy"
STUB = HERE / "fixtures" / "stub-az"


def _run(tmp_path, *args):
    azlog = tmp_path / "az.log"
    azlog.write_text("")
    env = {"PATH": f"{STUB}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": str(tmp_path),
           "AZLOG": str(azlog), "STATE": str(tmp_path)}
    r = subprocess.run(["bash", str(FOLDER / "deploy.sh"), *args], env=env, capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    return azlog.read_text()


def test_default_profile_is_report_only():
    doc = json.loads((FOLDER / "examples" / "default.parameters.json").read_text())["parameters"]
    assert doc["effect"]["value"] == "AuditIfNotExists"
    assert doc["enforcementMode"]["value"] == "DoNotEnforce"


def test_deploy_defaults_to_the_report_only_profile(tmp_path):
    log = _run(tmp_path, "mg-1", "eastus", "--yes")
    assert "deployment mg create" in log
    assert "--parameters @examples/default.parameters.json" in log, log
    assert "@parameters.example.json" not in log


def test_enforce_uses_the_template_defaults(tmp_path):
    log = _run(tmp_path, "mg-1", "eastus", "--enforce")
    assert "deployment mg what-if" in log
    assert "--parameters @parameters.example.json" in log, log
    assert "--enforce" not in log
    assert "default.parameters.json" not in log


def test_extra_arguments_pass_through(tmp_path):
    log = _run(tmp_path, "mg-1", "eastus", "--parameters", "namePrefix=xyz")
    assert "--management-group-id mg-1 --location eastus" in log
    assert log.rstrip().endswith("--parameters namePrefix=xyz"), log
