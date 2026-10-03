"""appreg-deploymentscript.sh, run against the stub Azure CLI (fixtures/stub-az) with canned Graph JSON.
Regression test: the script piped Graph JSON into `python3 - <<'PY'` at three sites; the heredoc becomes
Python's stdin, so json.load(sys.stdin) / sys.stdin.read() read nothing and the deployment script failed
on its first Graph parse for every customer."""
import json
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = (HERE.parents[2] / "templates" / "azure" / "azure-access-app-registration-management-group-policy"
          / "scripts" / "appreg-deploymentscript.sh")
STUB = HERE / "fixtures" / "stub-az"
ROLES = {"id": "graph-sp", "appRoles": [
    {"value": "AuditLog.Read.All", "id": "role-audit", "allowedMemberTypes": ["Application"]},
    {"value": "User.Read.All", "id": "role-users", "allowedMemberTypes": ["Application"]},
    {"value": "User.Read", "id": "role-delegated", "allowedMemberTypes": ["User"]}]}


def _run(tmp_path, assignments, perms="AuditLog.Read.All User.Read.All"):
    state = tmp_path / "state"
    state.mkdir()
    azlog = tmp_path / "az.log"
    azlog.write_text("")
    fakebin = tmp_path / "bin"
    fakebin.mkdir()
    (fakebin / "sleep").write_text("#!/bin/sh\nexit 0\n")  # the script sleeps 15+20+10s for replication
    (fakebin / "sleep").chmod(0o755)
    out = tmp_path / "outputs.json"
    env = {"PATH": f"{fakebin}:{STUB}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": str(tmp_path),
           "AZLOG": str(azlog), "STATE": str(state), "AZ_SCRIPTS_OUTPUT_PATH": str(out),
           "TARGET_SUB": "sub-1", "MI_CLIENT_ID": "mi-1", "KV_NAME": "kv-test", "APP_NAME": "Abstract-sub-1",
           "GRAPH_PERMS": perms, "SECRET_MONTHS": "12", "RBAC_ROLES": "role-reader",
           "GRAPH_SP_JSON": json.dumps(ROLES), "GRAPH_ASSIGNMENTS_JSON": json.dumps(assignments)}
    r = subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60)
    outputs = json.loads(out.read_text()) if out.exists() else None
    return r, azlog.read_text(), outputs


def test_resolves_graph_roles_declares_them_and_verifies_consent(tmp_path):
    granted = {"value": [{"appRoleId": "role-audit"}, {"appRoleId": "role-users"}]}
    r, log, outputs = _run(tmp_path, granted)
    text = r.stdout + r.stderr
    assert r.returncode == 0, text
    assert "resolved 2 permission(s)" in text, text
    assert outputs["consentVerified"] is True and outputs["permissionsVerified"] == "2/2", outputs
    # the requiredResourceAccess PATCH carries both resolved role ids and never the delegated one
    rra = [ln for ln in log.splitlines() if "requiredResourceAccess" in ln]
    assert rra and "role-audit" in rra[0] and "role-users" in rra[0] and "role-delegated" not in rra[0], log
    assert "s3cr3t-value" not in r.stdout + r.stderr + json.dumps(outputs)


def test_dies_when_a_permission_cannot_be_resolved(tmp_path):
    r, log, outputs = _run(tmp_path, {"value": []}, perms="AuditLog.Read.All Security.Read.All")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "UNRESOLVED Graph application permission(s): Security.Read.All" in r.stderr
    assert "ad app create" not in log and outputs is None


def test_fails_loudly_when_consent_read_back_is_incomplete(tmp_path):
    r, _, outputs = _run(tmp_path, {"value": [{"appRoleId": "role-audit"}]})
    assert r.returncode == 1, r.stdout + r.stderr
    assert outputs["consentVerified"] is False and outputs["permissionsVerified"] == "1/2", outputs
    assert "CONSENT INCOMPLETE" in r.stdout + r.stderr
