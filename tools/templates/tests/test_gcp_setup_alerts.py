"""Step 8 health alerts, and step 7's delegation scopes (review F33, writer minor WALKTHROUGH:74, Abstract minor :707).

Before: every retry of step 8 created another email channel and overwrote ALERT_CHANNELS, so clean-up called
the earlier ones "not made by this setup"; the channel was created before the Monitoring API was on; and an
alert listing that failed read as "no Abstract alert policies yet". Step 8 runs a COPY of the scripts in a
temporary tree, because it writes its tfvars into the alerts template folder. gcloud, curl and terraform are
stubbed; nothing touches Google Cloud.
"""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from tools.templates.tests.test_gcp_setup_prompts import GCLOUD as BASE, run as tty_run

REPO = Path(__file__).resolve().parents[3]
TOOLS = REPO / "tools" / "gcp-guided-setup"
STATE = ("ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\nLOG_PROJECT=acme-security-logging\n"
         "TOPIC=t\nSUB=s\nALERTS=yes\nALERT_EMAIL=ops@example.com\n")
CH = "projects/acme-security-logging/notificationChannels"


def tree(tmp_path):
    """A copy of the scripts with an empty alerts template folder beside it, as in the repository."""
    root = tmp_path / "repo"
    shutil.copytree(TOOLS, root / "tools" / "gcp-guided-setup")
    (root / "templates" / "gcp" / "gcp-monitoring-pipeline-health-alerts").mkdir(parents=True)
    return root


def curl(channels):
    return r"""#!/usr/bin/env bash
code=""; case "$*" in *"%{http_code}"*) code=$'\n200' ;; esac
case "$*" in
  *"-X POST"*notificationChannels*) echo "$*" >> "$STUB/posts"; printf '{"name":"CH/new1"}%s' "$code" ;;
  *notificationChannels*) printf '%s%s' 'CHANNELS' "$code" ;;
  *alertPolicies*) if [ -f "$STUB/applied" ]; then
      printf '{"alertPolicies":[{"name":"p/1","displayName":"Abstract log pipeline: a"},{"name":"p/2","displayName":"Abstract log pipeline: b"}]}%s' "$code"
    else printf '{"alertPolicies":[]}%s' "$code"; fi ;;
esac
""".replace("CHANNELS", json.dumps(channels)).replace("CH/", CH + "/")


def apply(tmp_path, channels, state=STATE, services="monitoring.googleapis.com"):
    root = tree(tmp_path)
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "terraform").write_text('#!/usr/bin/env bash\ncase "$*" in *" apply "*) touch "$STUB/applied" ;; esac\nexit 0\n')
    (b / "terraform").chmod(0o755)
    gcloud = BASE.replace('case "$*" in', f'case "$*" in\n  *"services list"*) echo {services} ;;', 1)
    screen, st = tty_run(tmp_path, ["--step", "8"], [(r"Choose \[continue\]: ", ""), (r"Run it\? \[y/N\] ", "y"),
                                                      (r"Run it\? \[y/N\] ", "y")],
                         state=state, gcloud=gcloud, curl=curl(channels), script=root / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh")
    tfvars = root / "templates" / "gcp" / "gcp-monitoring-pipeline-health-alerts" / "abstract.auto.tfvars.json"
    posts = tmp_path / "stub" / "posts"
    return screen, st.read_text(), (json.loads(tfvars.read_text()) if tfvars.exists() else None), \
        (posts.read_text() if posts.exists() else "")


def test_a_channel_for_the_same_address_is_reused(tmp_path):
    existing = {"notificationChannels": [{"name": f"{CH}/old7", "displayName": "Abstract log pipeline", "type": "email",
                                          "labels": {"email_address": "ops@example.com"}}]}
    screen, saved, tfvars, posts = apply(tmp_path, existing)
    assert posts == "", screen                                          # no second channel
    assert tfvars and tfvars["notification_channels"] == [f"{CH}/old7"]


def test_a_new_channel_is_added_to_the_recorded_ones(tmp_path):
    screen, saved, tfvars, posts = apply(tmp_path, {"notificationChannels": []},
                                         state=STATE + f"ALERT_CHANNELS={CH}/earlier\n")
    assert "notificationChannels" in posts, screen
    rec = re.search(r"^ALERT_CHANNELS=(.*)$", saved, re.M).group(1)
    assert f"{CH}/earlier" in rec and f"{CH}/new1" in rec
    assert "ALERT_POLICIES=p/1\\ p/2" in saved or ("p/1" in saved and "p/2" in saved)


def test_the_monitoring_api_is_turned_on_before_the_channel_is_made(tmp_path):
    screen, *_ = apply(tmp_path, {"notificationChannels": []}, services="pubsub.googleapis.com")
    enable = screen.find("services enable monitoring.googleapis.com")
    assert enable != -1, screen
    assert enable < screen.find("email channel for ops@example.com")


def check(tmp_path, curl_body, code, services="monitoring.googleapis.com"):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "gcloud").write_text(f"""#!/usr/bin/env bash
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo token ;;
  *"services list"*) echo {services} ;;
  *"service-accounts describe"*"uniqueId"*) echo 1234567890 ;;
esac
exit 0
""")
    (b / "curl").write_text(f"#!/usr/bin/env bash\nprintf '%s\\n%s' '{curl_body}' {code}\n")
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)
    st = tmp_path / "answers.env"
    st.write_text(STATE + "WORKSPACE=yes\nWS_ADMIN=admin@example.com\n")
    e = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path)}
    return lambda *a: re.sub(r"\x1b\[[0-9;]*m", "", subprocess.run(
        ["bash", str(TOOLS / "abstract-gcp-setup.sh"), "--state", str(st), *a], env=e, capture_output=True, text=True,
        timeout=60, stdin=subprocess.DEVNULL).stdout)


def test_an_alert_listing_that_failed_is_not_no_alerts(tmp_path):
    out = check(tmp_path, '{"error":{"code":403,"message":"denied"}}', 403)("--step", "8", "--check")
    assert "no Abstract alert policies yet" not in out and "could not list alert policies" in out


def test_check_mode_says_the_monitoring_api_is_off(tmp_path):
    out = check(tmp_path, '{}', 200, services="pubsub.googleapis.com")("--step", "8", "--check")
    assert "Monitoring API is off" in out


def test_delegation_asks_only_for_the_scope_abstract_requests(tmp_path):
    # Verified 2026-10-11 in the read-only abstract-integrations clone (bdc6b1f83): google_workspace/main.py
    # SCOPES holds only admin.reports.audit.readonly. Delegating more grants a scope nothing uses.
    out = check(tmp_path, '{}', 200)("--step", "7", "--check")
    assert "https://www.googleapis.com/auth/admin.reports.audit.readonly" in out
    assert "admin.reports.usage.readonly" not in out


def test_a_workspace_key_file_for_another_account_is_not_ready(tmp_path):
    # Review F14: after a start-over or a new logging project, the old Workspace key passed as "ready".
    run = check(tmp_path, '{}', 200)
    keys = tmp_path / "abstract-keys"
    keys.mkdir()
    (keys / "abstract-workspace-key.json").write_text(
        '{"client_email": "abstract-workspace-reader@old.iam.gserviceaccount.com", "private_key_id": "w1"}')
    out = run("--step", "7", "--check")
    assert "key file ready" not in out and "belongs to abstract-workspace-reader@old.iam.gserviceaccount.com" in out
