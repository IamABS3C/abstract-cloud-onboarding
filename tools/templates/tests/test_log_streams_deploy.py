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


GRANT_SCRIPT = FOLDER / "scripts" / "deploy-log-streams.sh"
ASSIGNMENTS = '[{"name":"abs-activity","pid":"p-1"}]'


def _grant(tmp_path, **extra):
    azlog = tmp_path / "az.log"
    azlog.write_text("")
    env = {"PATH": f"{STUB}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": str(tmp_path),
           "AZLOG": str(azlog), "STATE": str(tmp_path), "POLICY_ASSIGNMENTS_JSON": ASSIGNMENTS, **extra}
    r = subprocess.run(["bash", str(GRANT_SCRIPT), "-a", "Grant", "-m", "mg-1", "-n", "/sub/ns"], env=env,
                       capture_output=True, text=True, timeout=60)
    return r, r.stdout + r.stderr, azlog.read_text()


def test_grant_names_an_existing_assignment_as_present(tmp_path):
    r, out, log = _grant(tmp_path, ROLE_ASSIGN_ERR="ERROR: (RoleAssignmentExists) The role assignment already exists.")
    assert r.returncode == 0, out
    assert "--role f526a384-b230-433a-b45c-95f59c4a2dec" in log
    assert "already present" in out and "FAILED" not in out and "insufficient rights" not in out


def test_grant_prints_the_real_role_assignment_error(tmp_path):
    # the old code sent stderr to /dev/null and printed "already present or insufficient rights"
    r, out, _ = _grant(tmp_path, ROLE_ASSIGN_ERR="ERROR: (AuthorizationFailed) The client does not have authorization.")
    assert "AuthorizationFailed" in out, out
    assert "FAILED" in out
