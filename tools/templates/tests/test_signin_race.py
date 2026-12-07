"""Deployment scripts signed in before their role assignment was visible (group abs-r7-deploy-12071637, 2026-12-07).

The container signs in as a new managed identity; while its role assignment propagates, az caches an account list without
the subscription. `az rest` on a /subscriptions/ URL, `az deployment` and `--subscription` then fail locally with
"Subscription '...' not found", before any request is sent, and no retry recovers: abstract-table-wait failed 23 times in
20 minutes although the tables were ready. The stub below answers as that az does until a new sign-in."""
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
MODULES = REPO / "templates" / "azure" / "_modules"
APPREG = REPO / "templates/azure/azure-access-app-registration-management-group-policy/scripts/appreg-deploymentscript.sh"
SUB = "507fb9e4-0000-0000-0000-000000000000"
NOT_FOUND = f"ERROR: Subscription '{SUB}' not found. Check the spelling and casing and try again."

STUB = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
a, st = sys.argv[1:], Path(os.environ["STATE"])
opt = lambda n, d="": a[a.index(n) + 1] if n in a else d
def out(x): print(x if isinstance(x, str) else json.dumps(x)); sys.exit(0)
def err(x): print(x, file=sys.stderr); sys.exit(1)
with open(st / "az.log", "a") as f: f.write(" ".join(a) + "\n")
signed_in = (st / "signed-in").exists()
if a[0] == "login": (st / "signed-in").touch(); sys.exit(0)
if a[:2] == ["account", "get-access-token"]:
    if "--subscription" in a and not signed_in: err(os.environ["NOT_FOUND"])
    out("stub-token")
if a[0] == "deployment" and not signed_in: err(os.environ["NOT_FOUND"])
if a[0] == "deployment": out("Succeeded")
assert a[0] == "rest", a
url, method = opt("--url"), opt("--method").lower()
own = "--skip-authorization-header" in a and "Authorization=Bearer stub-token" in a
if "/subscriptions/" in url and not own and not signed_in: err(os.environ["NOT_FOUND"])
denials = st / "denials"
left = int(denials.read_text()) if denials.exists() else 0
if left: denials.write_text(str(left - 1)); err("ERROR: Forbidden({\"error\":{\"code\":\"AuthorizationFailed\"}})")
if "/deployments/" in url:
    body = opt("--body")
    if method == "put": (st / "deployment.json").write_text(Path(body[1:]).read_text()); out({})
    states = (st / "states").read_text().split()
    (st / "states").write_text(" ".join(states[1:] or states))
    if "properties.error" in a: out({"code": "DeploymentFailed", "message": "stub reason"})
    out(states[0])
if "/contentPackages?" in url: out({"value": []})
if "/contentProductPackages?" in url: out({"value": [{"name": "pkg.one", "properties": {"version": "1.0.0", "contentKind": "Solution"}}]})
if "/contentProductPackages/" in url:
    out({"properties": {"packagedContent": {"parameters": {"workspace": {"type": "string"}}, "resources": []}}})
out({})
'''


def run(tmp_path, script, denials=0, states="Running Succeeded", **env):
    state, fake = tmp_path / "state", tmp_path / "bin"
    state.mkdir(); fake.mkdir()
    (state / "denials").write_text(str(denials)); (state / "states").write_text(states)
    for name, text in (("az", STUB), ("sleep", "#!/bin/sh\nexit 0\n")):
        (fake / name).write_text(text); (fake / name).chmod(0o755)
    out = tmp_path / "out.json"
    r = subprocess.run(["bash", str(script)], capture_output=True, text=True, timeout=60, env={
        "PATH": f"{fake}:{os.environ['PATH']}", "HOME": str(tmp_path), "STATE": str(state), "NOT_FOUND": NOT_FOUND,
        "AZ_SCRIPTS_OUTPUT_PATH": str(out), "SUBSCRIPTION_ID": SUB, "RESOURCE_GROUP": "rg", **env})
    return r, json.loads(out.read_text()) if out.exists() else None, (state / "az.log").read_text(), state


TABLE = {"LOCATION": "eastus", "WORKSPACE_ID": "/w", "STREAMS": "Microsoft-CommonSecurityLog Microsoft-AWSCloudTrail",
         "PROBE_NAME": "probe", "ARM_ENDPOINT": "https://management.azure.com/"}
HUB = {"WORKSPACE": "ws", "WORKSPACE_REGION": "eastus", "CONTENT_IDS": "one"}


@pytest.mark.parametrize("denials", [0, 2])
def test_table_wait_recovers_and_deletes_its_probe(tmp_path, denials):
    r, out, log, _ = run(tmp_path, MODULES / "sentinel-table-wait.sh", denials, MAX_MINUTES="1" if denials else "0", **TABLE)
    assert r.returncode == 0, r.stdout + r.stderr
    assert out["ready"] is True and out["attempts"] == denials + 1 and out["probeDeleted"] is True
    assert sum("--method delete" in line for line in log.splitlines()) == 1
    assert "stub-token" not in r.stdout + r.stderr


@pytest.mark.parametrize("denials", [0, 2])
def test_content_hub_install_reads_and_deploys(tmp_path, denials):
    r, out, _, state = run(tmp_path, MODULES / "sentinel-content-hub-install.sh", denials, **HUB)
    assert r.returncode == 0, r.stdout + r.stderr
    assert out["installed"] == ["one"]
    assert "stub-token" not in r.stdout + r.stderr
    p = json.loads((state / "deployment.json").read_text())["properties"]
    assert p["mode"] == "Incremental" and p["parameters"] == {"workspace": {"value": "ws"}} and p["template"]["resources"] == []


def test_content_hub_install_fails_with_the_deployments_reason(tmp_path):
    r, out, _, _ = run(tmp_path, MODULES / "sentinel-content-hub-install.sh", states="Failed", **HUB)
    assert r.returncode == 1 and out is None and "stub reason" in r.stderr, r.stdout + r.stderr


def test_app_registration_script_signs_in_again_until_it_sees_the_subscription(tmp_path):
    """A new subscription is not in the first sign-in's list; only a later `az login` brings it in."""
    from tools.templates.tests import test_appreg_deploymentscript as t
    wrap = tmp_path / "wrap"; wrap.mkdir()
    (wrap / "az").write_text(f"""#!/bin/bash
n=$(cat {wrap}/logins 2>/dev/null || echo 0)
case "$*" in
  login*) echo $((n + 1)) > {wrap}/logins ;;
  "account set"*|"role assignment create"*|"group update"*) [ "$n" -ge 3 ] || {{ echo "{NOT_FOUND}" >&2; exit 1; }} ;;
esac
exec "{t.STUB}/az" "$@"
""")
    (wrap / "az").chmod(0o755)
    stub, t.STUB = t.STUB, f"{wrap}:{t.STUB}"
    try:
        r, log, out = t._run(tmp_path, {"value": [{"appRoleId": "role-audit"}, {"appRoleId": "role-users"}]})
    finally:
        t.STUB = stub
    assert r.returncode == 0, r.stdout + r.stderr
    assert "granted role role-reader" in r.stdout and log.count("az login --identity") == 3 and out["consentVerified"] is True


def test_every_script_that_runs_in_azure_avoids_the_cached_subscription_list():
    """The class: every shell script a template loads into a deployment script. A call to a /subscriptions/ URL goes through
    arm(); a management command needs the subscription and is allowed in no script but the app registration one, after its
    sign-in loop. Key Vault, storage (--auth-mode login) and Graph calls use the tenant-level account."""
    ok = ("account show", "account get-access-token", "ad ", "keyvault secret", "storage blob",
          'rest --method PATCH --url "https://graph.microsoft.com', "rest --skip-authorization-header", "with the script identity")
    azure = REPO / "templates" / "azure"
    scripts = {(b.parent / m).resolve() for b in azure.glob("**/*.bicep")
               for m in re.findall(r"loadTextContent\('([^']+\.sh)'\)", b.read_text())} - {APPREG.resolve()}
    assert {p.name for p in scripts} >= {"sentinel-table-wait.sh", "sentinel-content-hub-install.sh", "build-report.sh",
                                         "sentinel-app-deploymentscript.sh", "sentinel-abstract-destination.sh"}
    for p in sorted(scripts):
        for i, line in enumerate(p.read_text().splitlines(), 1):
            if not line.lstrip().startswith("#"):
                for m in re.finditer(r"(?<![\w`/-])az (?=[a-z])(.*)", line.replace('\\"', '"')):
                    assert m.group(1).startswith(ok), f"{p.name}:{i}: {line.strip()}"
    text = APPREG.read_text()
    loop = text.index('until az account set --subscription "$TARGET_SUB"')
    assert loop < text.index("az role assignment create") and loop < text.index("az group update")
