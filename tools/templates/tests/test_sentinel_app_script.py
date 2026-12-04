"""Decision tests for templates/azure/_modules/sentinel-app-deploymentscript.sh, ported case for
case from the upstream ci/test-sentinel-app-script.sh. The script runs against a stubbed Azure CLI
(fixtures/stub-az) and the tests check the decisions that protect customers: which app it will
reuse, which secret it will overwrite, and that a secret never reaches a command line. Nothing
here talks to Azure."""
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parents[2] / "templates" / "azure" / "_modules" / "sentinel-app-deploymentscript.sh"
STUB = HERE / "fixtures" / "stub-az"
TAGGED = '[{"appId":"app-1","tags":["abstract:sentinel-destination"]}]'
FUTURE = "2099-01-01T00:00:00Z"

# (name, expected rc, assertion over the counts, env)
CASES = [
    ("new app: creates and stores a secret", 0, lambda c: c["sets"] == 1 and c["resets"] == 1,
     {"APPS_JSON": "[]", "KV_SHOW": "notfound"}),
    ("valid secret for this app: reused", 0, lambda c: c["sets"] == 0 and c["resets"] == 0,
     {"APPS_JSON": TAGGED, "KV_SHOW": f'{{"appId":"app-1","expires":"{FUTURE}"}}', "CREDS_JSON": f'["{FUTURE}"]'}),
    ("secret of another app: refused", 1, lambda c: c["sets"] == 0 and c["resets"] == 0,
     {"APPS_JSON": TAGGED, "KV_SHOW": f'{{"appId":"other","expires":"{FUTURE}"}}', "CREDS_JSON": f'["{FUTURE}"]'}),
    ("secret of another app, forced: refused", 1, lambda c: c["sets"] == 0 and c["resets"] == 0,
     {"APPS_JSON": TAGGED, "KV_SHOW": f'{{"appId":"other","expires":"{FUTURE}"}}', "FORCE_ROTATE": "true"}),
    ("untagged secret: refused", 1, lambda c: c["sets"] == 0 and c["resets"] == 0,
     {"APPS_JSON": TAGGED, "KV_SHOW": f'{{"expires":"{FUTURE}"}}'}),
    ("untagged secret, forced: replaced", 0, lambda c: c["sets"] == 1 and c["resets"] == 1,
     {"APPS_JSON": TAGGED, "KV_SHOW": f'{{"expires":"{FUTURE}"}}', "FORCE_ROTATE": "true"}),
    ("same-named app without the tag: refused", 1, lambda c: c["resets"] == 0,
     {"APPS_JSON": '[{"appId":"app-9","tags":[]}]'}),
    ("two apps with the name: refused", 1, lambda c: c["resets"] == 0,
     {"APPS_JSON": '[{"appId":"a","tags":["abstract:sentinel-destination"]},{"appId":"b","tags":[]}]'}),
    ("Key Vault write fails: new credential removed", 1, lambda c: c["deletes"] == 1,
     {"APPS_JSON": "[]", "KV_SHOW": "notfound", "KV_SET_FAIL": "1", "KEYS_BEFORE": "k1", "KEYS_AFTER": "k1 k2"}),
]


@pytest.mark.parametrize("name,want_rc,check,extra", CASES, ids=[c[0] for c in CASES])
def test_deployment_script_decision(tmp_path, name, want_rc, check, extra):
    state = tmp_path / "state"
    state.mkdir()
    azlog = tmp_path / "az.log"
    azlog.write_text("")
    env = {
        "PATH": f"{STUB}:/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": str(tmp_path),
        "AZLOG": str(azlog), "STATE": str(state), "AZ_SCRIPTS_OUTPUT_PATH": str(state / "out.json"),
        "APP_NAME": "Abstract-Sentinel-App", "KEY_VAULT_MODE": "Create", "KV_NAME": "kv1",
        "VAULT_URI": "https://kv1.vault.azure.net/", **extra,
    }
    r = subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True)  # env=… is `env -i`
    log = azlog.read_text()
    counts = {"sets": log.count("keyvault secret set"), "resets": log.count("credential reset"),
              "deletes": log.count("credential delete")}
    onargv = log.count("s3cr3t-value")
    ctx = f"{name}: rc={r.returncode} {counts} secret-on-argv={onargv}\n{(r.stdout + r.stderr)[-500:]}"
    assert r.returncode == want_rc, ctx
    assert onargv == 0, ctx  # the secret never appears on a command line
    assert check(counts), ctx


def test_logo_upload_is_optional_binary_and_never_fatal():
    """Brand audit item 21: the solution's app script sets the Abstract logo on the app it registers (Graph PUT
    /applications/{id}/logo), proven in the lab 2026-12-04 (tools/sentinel-solution/lab/evidence/212-entra-app-logo.json).
    The deployment script image has no curl, so python3 sends the PNG; the token reaches it on stdin; a failure warns."""
    text = SCRIPT.read_text()
    block = text[text.index("# --- App logo (optional)"):text.index("# --- Secret: rotate only when necessary")]
    assert 'if [ -n "${APP_LOGO_B64:-}" ]' in block and "curl" not in block.replace("no curl", "")
    assert "python3 -c" in block and "sys.stdin.read()" in block and "/logo" in block and "image/png" in block
    assert "die " not in block and "warn " in block
    repo = HERE.parents[2]
    bicep = (repo / "templates/azure/azure-destination-sentinel-solution/app-script.bicep").read_text()
    assert "loadFileAsBase64('../_modules/sentinel-app-logo.png')" in bicep
    assert (repo / "templates/azure/_modules/sentinel-app-logo.png").read_bytes() == \
        (repo / "tools/sentinel-solution/brand/assets/entra-app-215.png").read_bytes()
