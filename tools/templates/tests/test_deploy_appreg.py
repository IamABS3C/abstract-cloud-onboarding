"""deploy-appreg.sh Bootstrap, run against the stub Azure CLI (fixtures/stub-az) with canned Graph
JSON. Regression test: the script once piped Graph JSON into `python3 - <<'PY'`; the heredoc becomes
Python's stdin, so json.load(sys.stdin) read nothing and Bootstrap could never succeed."""
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parents[2] / "templates" / "azure" / "_modules" / "deploy-appreg.sh"
STUB = HERE / "fixtures" / "stub-az"
APP = "Application.ReadWrite.All"
ASSIGN = "AppRoleAssignment.ReadWrite.All"
ROLES = {"id": "graph-sp", "appRoles": [
    {"value": APP, "id": "role-app", "allowedMemberTypes": ["Application"]},
    {"value": ASSIGN, "id": "role-assign", "allowedMemberTypes": ["Application"]},
    {"value": "User.Read", "id": "role-user", "allowedMemberTypes": ["User"]}]}


def _run(tmp_path, args, **extra):
    state = tmp_path / "state"
    state.mkdir()
    azlog = tmp_path / "az.log"
    azlog.write_text("")
    env = {"PATH": f"{STUB}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": str(tmp_path),
           "AZLOG": str(azlog), "STATE": str(state), **extra}
    r = subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60)
    return r, azlog.read_text()


def test_bootstrap_resolves_graph_roles_and_verifies_consent(tmp_path):
    granted = {"value": [{"appRoleId": "role-app"}, {"appRoleId": "role-assign"}]}
    r, log = _run(tmp_path, ["-a", "Bootstrap", "-g", "rg-test", "-y"],
                  GRAPH_SP_JSON=json.dumps(ROLES), GRAPH_ASSIGNMENTS_JSON=json.dumps(granted))
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    assert "consent VERIFIED: 2/2" in out, out
    assert log.count("--method POST") == 2
    assert "role-app" in log and "role-assign" in log


def test_bootstrap_dies_when_a_permission_cannot_be_resolved(tmp_path):
    partial = {"id": "graph-sp", "appRoles": [ROLES["appRoles"][0]]}
    r, log = _run(tmp_path, ["-a", "Bootstrap", "-g", "rg-test", "-y"], GRAPH_SP_JSON=json.dumps(partial))
    assert r.returncode == 1, r.stdout + r.stderr
    assert "could not resolve the bootstrap permissions" in r.stderr
    assert log.count("--method POST") == 0


def test_bootstrap_dies_when_consent_read_back_is_incomplete(tmp_path):
    r, _ = _run(tmp_path, ["-a", "Bootstrap", "-g", "rg-test", "-y"], GRAPH_SP_JSON=json.dumps(ROLES),
                GRAPH_ASSIGNMENTS_JSON=json.dumps({"value": [{"appRoleId": "role-app"}]}))
    assert r.returncode == 1
    assert "CONSENT INCOMPLETE: 1/2" in r.stdout + r.stderr


KV_OFFICER = "b86a8fe4-44ce-4948-aee5-eccb2c155cd7"  # Key Vault Secrets Officer (see test_role_ids.py)


def test_grant_assigns_the_real_key_vault_secrets_officer_role(tmp_path):
    r, log = _run(tmp_path, ["-a", "Grant", "-g", "rg-test", "-k", "kv-test", "-s", "sub-1"])
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    assert f"--role {KV_OFFICER}" in log, log
    assert "--role 8e3af657-a8ff-443c-a75c-2fe8c4bcb635" in log, log
    assert out.count("granted") == 2, out


def test_grant_reports_an_existing_assignment_as_present(tmp_path):
    r, _ = _run(tmp_path, ["-a", "Grant", "-g", "rg-test", "-k", "kv-test"],
                ROLE_ASSIGN_ERR="ERROR: (RoleAssignmentExists) The role assignment already exists.")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "already present" in r.stdout


def test_grant_prints_a_real_role_assignment_error_and_fails(tmp_path):
    # the old code ran `... 2>/dev/null && ok granted || ok "already present"`, so a wrong role id
    # (RoleDefinitionDoesNotExist) was reported as success
    err = "ERROR: (RoleDefinitionDoesNotExist) The specified role definition with ID 'x' does not exist."
    r, _ = _run(tmp_path, ["-a", "Grant", "-g", "rg-test", "-k", "kv-test"], ROLE_ASSIGN_ERR=err)
    out = r.stdout + r.stderr
    assert r.returncode == 1, out
    assert "RoleDefinitionDoesNotExist" in out, out
    assert "already present" not in out


def test_authored_forms_and_scripts_name_no_retired_script():
    # Deploy-AbstractAppReg.sh became _modules/deploy-appreg.sh, wrapped by each app-registration
    # template's ./deploy.sh. Portal forms and shell are authored, not compiled into ARM, so they must
    # name the shipped commands. (Bicep @description and metadata copies are a 1E ARM-changing item.)
    root = SCRIPT.parents[1]
    files = [*root.rglob("createUiDefinition.json"), *root.rglob("uiFormDefinition.json"), *root.rglob("*.sh")]
    assert files
    stale = [str(f.relative_to(root)) for f in files
             if any(s in f.read_text(encoding="utf-8")
                    for s in ("Deploy-AbstractAppReg", "templates/policy/", "templates/automation/"))]
    assert stale == []
