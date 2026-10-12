"""abstract-gcp-setup.sh steps 4 and 6 (check mode, read-only): identity Data Access logs.

Google enables service-account token-minting logs (GenerateAccessToken, SignBlob, SignJwt) only through
the IAM API, iam.googleapis.com - "can't be enabled for this service independently" - but the events carry
protoPayload.serviceName "iamcredentials.googleapis.com". One list cannot serve both the audit config and
the sink filter. https://docs.cloud.google.com/iam/docs/audit-logging/audit-logging-iamcreds
gcloud and curl are stubbed; nothing touches Google Cloud.
"""
import json
import os
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh"
DEST = "pubsub.googleapis.com/projects/acme-security-logging/topics/abstract-audit-logs"
BASE = ('logName:"cloudaudit.googleapis.com%2Factivity" OR logName:"cloudaudit.googleapis.com%2Fsystem_event" '
        'OR logName:"cloudaudit.googleapis.com%2Fpolicy"')


def da(*services):
    return ' OR (logName:"cloudaudit.googleapis.com%2Fdata_access" AND protoPayload.serviceName=(' + \
        " OR ".join(f'"{s}"' for s in services) + "))"


def run(tmp_path, step, services, configs, sink_filter):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (tmp_path / "filter").write_text(sink_filter)
    (b / "gcloud").write_text(f"""#!/usr/bin/env bash
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo token ;;
  *"sinks describe"*"value(filter)"*) cat {tmp_path / "filter"} ;;
  *"sinks describe"*"value(destination)"*) echo {DEST} ;;
  *"sinks describe"*"value(includeChildren)"*) echo True ;;
esac
exit 0
""")
    policy = json.dumps({"etag": "e1", "auditConfigs": [
        {"service": s, "auditLogConfigs": [{"logType": t} for t in types]} for s, types in configs]})
    (b / "curl").write_text(f"#!/usr/bin/env bash\nprintf '%s\\n200' '{policy}'\n")
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)
    state = tmp_path / "answers.env"
    state.write_text(
        "ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\nLOG_PROJECT=acme-security-logging\n"
        "TOPIC=abstract-audit-logs\nSINK=abstract-org-audit-sink\nDATA_ACCESS=yes\n"
        f"DA_SERVICES={services}\nDA_TYPES=ADMIN_READ,DATA_WRITE\n")
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path)}
    r = subprocess.run(["bash", str(SCRIPT), "--state", str(state), "--step", str(step), "--check"],
                       env=env, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    return re.sub(r"\x1b\[[0-9;]*m", "", r.stdout + r.stderr)


IDENTITY_ON = [("iam.googleapis.com", ["ADMIN_READ", "DATA_WRITE"]), ("sts.googleapis.com", ["ADMIN_READ", "DATA_WRITE"])]


def test_switch_2_is_not_green_when_the_filter_drops_the_chosen_services(tmp_path):
    # Measured 2026-10-10: step 6 printed "switch 2: the sink routes Data Access logs" for a filter whose
    # only Data Access clause named bigquery, storage and kms - any data_access clause passed.
    out = run(tmp_path, 6, "iam.googleapis.com,sts.googleapis.com", IDENTITY_ON, BASE + da("bigquery.googleapis.com"))
    assert "switch 2: the sink routes" not in out
    assert "switch 2 is off for: iamcredentials.googleapis.com sts.googleapis.com" in out


def test_switch_2_is_green_when_the_filter_routes_what_the_events_carry(tmp_path):
    out = run(tmp_path, 6, "iam.googleapis.com,sts.googleapis.com", IDENTITY_ON,
              BASE + da("iamcredentials.googleapis.com", "sts.googleapis.com"))
    assert "switch 1: Data Access is generated" in out
    assert "switch 2: the sink routes Data Access logs for iamcredentials.googleapis.com, sts.googleapis.com" in out


def test_an_unrestricted_data_access_clause_routes_everything(tmp_path):
    out = run(tmp_path, 6, "iam.googleapis.com", IDENTITY_ON[:1],
              BASE + ' OR logName:"cloudaudit.googleapis.com%2Fdata_access"')
    assert "switch 2 is off" not in out


def test_iamcredentials_answered_by_the_customer_is_switched_on_through_the_iam_api(tmp_path):
    out = run(tmp_path, 6, "iamcredentials.googleapis.com", [], BASE)
    assert "switch 1 is off for: iam.googleapis.com:ADMIN_READ iam.googleapis.com:DATA_WRITE" in out
    assert "iamcredentials.googleapis.com:" not in out


def test_the_sink_filter_step_4_builds_routes_token_minting(tmp_path):
    out = run(tmp_path, 4, "iam.googleapis.com,sts.googleapis.com", IDENTITY_ON, BASE)
    line = next(l for l in out.splitlines() if "the sink does not yet route:" in l)
    assert '"iamcredentials.googleapis.com"' in line and '"sts.googleapis.com"' in line


def test_the_default_answer_includes_identity_services():
    # Since round 3 (n5) the default lives in DA_DEFAULT_SERVICES, which defaults() and a declined
    # allServices + DATA_READ answer both fall back to.
    text = SCRIPT.read_text()
    m = re.search(r'^\s*DA_DEFAULT_SERVICES="([^"]+)"', text, re.M)
    assert m and {"iam.googleapis.com", "sts.googleapis.com"} <= set(m.group(1).split(","))
    assert re.search(r'^\s*DA_SERVICES="\$DA_DEFAULT_SERVICES"', text, re.M)


ROUTES = REPO / "tools" / "gcp-guided-setup" / "sink_routes.py"


def dropped(sink_filter, *services):
    r = subprocess.run(["python3", str(ROUTES), sink_filter, *services], capture_output=True, text=True, check=True)
    return r.stdout.split()


def test_routes_reads_the_real_terraform_filter():
    real = ('(logName:"cloudaudit.googleapis.com%2Factivity")\n  OR (logName:"cloudaudit.googleapis.com%2Fsystem_event")\n'
            '  OR (logName:"cloudaudit.googleapis.com%2Fdata_access" AND protoPayload.serviceName=("bigquery.googleapis.com" '
            'OR "storage.googleapis.com" OR "cloudkms.googleapis.com"))')
    assert dropped(real, "storage.googleapis.com", "iamcredentials.googleapis.com", "sts.googleapis.com") == \
        ["iamcredentials.googleapis.com", "sts.googleapis.com"]


def test_a_name_in_another_alternative_routes_nothing():
    # PR #53 review: a whole-filter search passed when the service appeared in a non-Data-Access alternative.
    f = ('(logName:"cloudaudit.googleapis.com%2Factivity" AND protoPayload.serviceName="sts.googleapis.com") '
         'OR (logName:"cloudaudit.googleapis.com%2Fdata_access" AND protoPayload.serviceName=("storage.googleapis.com"))')
    assert dropped(f, "sts.googleapis.com") == ["sts.googleapis.com"]


def test_an_empty_filter_routes_everything():
    assert dropped("", "sts.googleapis.com") == []


def test_no_data_access_alternative_routes_nothing():
    assert dropped('logName:"cloudaudit.googleapis.com%2Factivity"', "sts.googleapis.com") == ["sts.googleapis.com"]


def test_the_setup_scripts_filter_shape_is_read_too():
    f = BASE + da("iamcredentials.googleapis.com", "sts.googleapis.com")
    assert dropped(f, "iamcredentials.googleapis.com", "sts.googleapis.com") == []
