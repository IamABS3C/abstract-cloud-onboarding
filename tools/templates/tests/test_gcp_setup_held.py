"""held() asks Google which permissions the caller holds (testIamPermissions). Only the "permissions" list is an
answer: an error reply, an empty body or a non-JSON body says nothing about what is held, and must read as
"could not check", never as "you cannot" (the same misreading fixed in the estate audit on 2026-10-09)."""
import os
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh"
GCLOUD = r"""#!/usr/bin/env bash
case "$*" in
  "config get-value account") echo admin@example.com ;;
  "auth print-access-token") echo token ;;
  *"org-policies describe"*) echo '{"spec":{"rules":[{"enforce":false}]}}' ;;
esac
exit 0
"""
STATE = "ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\nLOG_PROJECT=acme-security-logging\n"


def step2(tmp_path, curl_body):
    b = tmp_path / "bin"
    b.mkdir()
    (b / "gcloud").write_text(GCLOUD)
    (b / "curl").write_text(f"#!/usr/bin/env bash\nprintf '%s' '{curl_body}'\n")
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)
    st = tmp_path / "a.env"
    st.write_text(STATE)
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path)}
    r = subprocess.run(["bash", str(SCRIPT), "--state", str(st), "--step", "2", "--check"], env=env, capture_output=True,
                       text=True, timeout=60, stdin=subprocess.DEVNULL, start_new_session=True)
    return re.sub(r"\x1b\[[0-9;]*m", "", r.stdout + r.stderr)


def test_an_error_reply_is_could_not_check_never_you_cannot(tmp_path):
    out = step2(tmp_path, '{"error":{"code":403,"message":"Permission denied on resource"}}')
    assert "you cannot create a sink" not in out and "missing in acme-security-logging" not in out, out
    assert "could not check" in out and "Permission denied on resource" in out, out


def test_an_empty_reply_is_could_not_check(tmp_path):
    out = step2(tmp_path, "")
    assert "you cannot create a sink" not in out and "could not check" in out, out


def test_a_real_answer_without_the_permission_still_says_you_cannot(tmp_path):
    out = step2(tmp_path, "{}")      # Google's own answer when the caller holds none of them
    assert "you cannot create a sink at the organization" in out, out


def test_a_real_answer_with_the_permissions_passes(tmp_path):
    out = step2(tmp_path, '{"permissions":["logging.sinks.create","resourcemanager.organizations.setIamPolicy",'
                          '"resourcemanager.projects.create","pubsub.topics.create","pubsub.subscriptions.create",'
                          '"iam.serviceAccounts.create","iam.serviceAccountKeys.create","serviceusage.services.enable",'
                          '"pubsub.topics.setIamPolicy"]}')
    assert "create the log sink at the organization" in out and "build the pipeline in acme-security-logging" in out, out
