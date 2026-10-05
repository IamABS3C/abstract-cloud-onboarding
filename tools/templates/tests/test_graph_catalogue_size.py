"""The Microsoft Graph service principal's app-role catalogue is several hundred KB. Linux caps a single
environment variable at 128 KiB (MAX_ARG_STRLEN), so a script that hands the catalogue to Python through
an environment variable dies with "Argument list too long" before Python starts — on the Linux container
an Azure deploymentScript runs in, and in CI. Both app-registration scripts must pass it on stdin.

On macOS the per-variable cap does not exist, so these tests prove the large payload is handled
end to end there, and in CI (Linux) they also fail if the catalogue ever goes back into the environment."""
import json
import subprocess
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
STUB = HERE / "fixtures" / "stub-az"
DRIVER = ROOT / "templates" / "azure" / "_modules" / "deploy-appreg.sh"
POLICY = (ROOT / "templates" / "azure" / "azure-access-app-registration-management-group-policy"
          / "scripts" / "appreg-deploymentscript.sh")


def _catalogue(path: Path, keep: dict[str, str]) -> Path:
    filler = "Allows the app to read and write things across the organization without a signed-in user. " * 2
    roles = [{"allowedMemberTypes": ["Application"], "description": filler, "displayName": f"Thing {i}",
              "id": str(uuid.UUID(int=i)), "isEnabled": True, "origin": "Application",
              "value": f"Thing{i}.ReadWrite.All"} for i in range(800)]
    roles += [{"allowedMemberTypes": ["Application"], "description": "x", "displayName": v, "id": i,
               "isEnabled": True, "origin": "Application", "value": v} for v, i in keep.items()]
    path.write_text(json.dumps({"id": "graph-sp", "appRoles": roles}))
    assert path.stat().st_size > 2 * 131072, "the fixture must exceed the Linux per-variable cap"
    return path


def _env(tmp_path, **extra):
    (tmp_path / "state").mkdir()
    (tmp_path / "az.log").write_text("")
    fakebin = tmp_path / "bin"
    fakebin.mkdir()
    (fakebin / "sleep").write_text("#!/bin/sh\nexit 0\n")
    (fakebin / "sleep").chmod(0o755)
    return {"PATH": f"{fakebin}:{STUB}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": str(tmp_path),
            "AZLOG": str(tmp_path / "az.log"), "STATE": str(tmp_path / "state"), **extra}


def test_driver_bootstrap_resolves_roles_from_a_catalogue_larger_than_an_env_var(tmp_path):
    cat = _catalogue(tmp_path / "sp.json", {"Application.ReadWrite.All": "role-app",
                                           "AppRoleAssignment.ReadWrite.All": "role-assign"})
    granted = {"value": [{"appRoleId": "role-app"}, {"appRoleId": "role-assign"}]}
    r = subprocess.run(["bash", str(DRIVER), "-a", "Bootstrap", "-g", "rg-test", "-y"],
                       env=_env(tmp_path, GRAPH_SP_FILE=str(cat), GRAPH_ASSIGNMENTS_JSON=json.dumps(granted)),
                       capture_output=True, text=True, timeout=60)
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    assert "consent VERIFIED: 2/2" in out, out


def test_policy_deployment_script_resolves_roles_from_a_catalogue_larger_than_an_env_var(tmp_path):
    cat = _catalogue(tmp_path / "sp.json", {"AuditLog.Read.All": "role-audit", "User.Read.All": "role-users"})
    granted = {"value": [{"appRoleId": "role-audit"}, {"appRoleId": "role-users"}]}
    outputs = tmp_path / "outputs.json"
    env = _env(tmp_path, GRAPH_SP_FILE=str(cat), GRAPH_ASSIGNMENTS_JSON=json.dumps(granted),
               AZ_SCRIPTS_OUTPUT_PATH=str(outputs), TARGET_SUB="sub-1", MI_CLIENT_ID="mi-1", KV_NAME="kv-test",
               APP_NAME="Abstract-sub-1", GRAPH_PERMS="AuditLog.Read.All User.Read.All", SECRET_MONTHS="12",
               RBAC_ROLES="role-reader")
    r = subprocess.run(["bash", str(POLICY)], env=env, capture_output=True, text=True, timeout=60)
    text = r.stdout + r.stderr
    assert r.returncode == 0, text
    assert json.loads(outputs.read_text())["permissionsVerified"] == "2/2"


def test_no_script_hands_the_role_catalogue_to_python_through_the_environment():
    for script in (DRIVER, POLICY):
        body = script.read_text()
        for name in ("GRAPH_SP", "SP_JSON", "MAP"):
            assert f"os.environ['{name}']" not in body, f"{script.name} reads the catalogue from ${name}"
