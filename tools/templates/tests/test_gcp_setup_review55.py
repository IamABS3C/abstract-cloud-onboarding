"""PR #55 review (Devin), three findings, each reproduced here before the fix.

1. The answers file was loaded with `source`, and the docs tell people to upload one and pass --state: a
   tampered or shared file ran its commands with the admin's cloud credentials.
2. Step 6 skipped switch 1 when the audit settings could not be read, but still went on to step 4 and could
   start routing Data Access logs it never checked.
3. A failed or unreadable probe pull counted as "nothing yet", so step 9 could report "no test event" when it
   simply could not read the subscription.
gcloud and curl are stubbed; nothing touches Google Cloud.
"""
import os
import re
import subprocess
from pathlib import Path

from tools.templates.tests.test_gcp_setup_prompts import GCLOUD as TTY_GCLOUD, run as tty_run

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh"
SIGNED_IN = r"""#!/usr/bin/env bash
case "$*" in
  "config get-value account") echo admin@example.com ;;
  *"print-access-token"*) echo token ;;
  *"organizations describe"*) echo example.com ;;
  *"sinks describe"*"value(filter)"*) echo 'logName:"cloudaudit.googleapis.com%2Factivity"' ;;
  *"sinks describe"*) echo '{}' ;;
esac
exit 0
"""


def plain(tmp_path, args, state_text, curl='#!/usr/bin/env bash\necho \'{}\'\n', gcloud=SIGNED_IN, use_state_flag=True):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "gcloud").write_text(gcloud)
    (b / "curl").write_text(curl)
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)
    st = tmp_path / "answers.env"
    st.write_text(state_text)
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path), "STUB": str(tmp_path)}
    if use_state_flag:
        args = ["--state", str(st), *args]
    else:
        env["ABSTRACT_GCP_STATE"] = str(st)
    r = subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60,
                       stdin=subprocess.DEVNULL, start_new_session=True)
    return r.returncode, re.sub(r"\x1b\[[0-9;]*m", "", r.stdout + r.stderr)


def test_an_answers_file_with_commands_in_it_is_refused_not_run(tmp_path):
    marker = tmp_path / "ran"
    for bad in (f"ORG_ID=1; touch {marker}\n", f"ORG_ID=$(touch {marker})\n", f"touch {marker}\n",
                f"ORG_ID=`touch {marker}`\n"):
        for flag in (True, False):
            rc, out = plain(tmp_path, ["--check"], "SCOPE=organization\n" + bad, use_state_flag=flag)
            assert not marker.exists(), (bad, flag, out)
            assert rc == 2 and "did not write" in out, (bad, flag, out)


def test_an_answers_file_the_script_wrote_still_loads(tmp_path):
    saved = ("# Abstract GCP guided setup — your answers. Safe to delete; nothing secret is kept here.\n"
             "ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\nLOG_PROJECT=''\n"
             "DA_SERVICES=storage.googleapis.com\\,iam.googleapis.com\nWS_ADMIN=admin@example.com\n"
             "DA_BACKUP=/home/a\\ b/abstract-audit-config-backup-1.json\n")
    rc, out = plain(tmp_path, ["--step", "1", "--check"], saved)
    assert "did not write" not in out and "scope: organization 123456789012" in out, out


def test_a_failed_audit_settings_read_changes_no_routing(tmp_path):
    err = '#!/usr/bin/env bash\necho \'{"error":{"code":503,"message":"backend unavailable"}}\'\n'
    rc, out = plain(tmp_path, ["--step", "6"],
                    "ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\nLOG_PROJECT=p-logging\n"
                    "DATA_ACCESS=yes\nDA_SERVICES=storage.googleapis.com\nDA_TYPES=ADMIN_READ\n", curl=err)
    assert "could not read the audit settings" in out, out
    assert "Step 4 updates the filter" not in out and "━━ 4" not in out, out
    assert "routing was not changed" in out, out


QUEUE_FAIL = r'''
  *"logging metrics create"*) echo "$4" > "$STUB/probe" ;;
  *"subscriptions pull"*) echo "ERROR: (gcloud.pubsub.subscriptions.pull) PERMISSION_DENIED: not allowed" >&2; exit 1 ;;'''
QUEUE_GARBAGE = r'''
  *"logging metrics create"*) echo "$4" > "$STUB/probe" ;;
  *"subscriptions pull"*) echo "this is not json" ;;'''
ORG = "ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\nLOG_PROJECT=acme-security-logging\nTOPIC=t\n"
UNDER_ORG = '\n  *"projects get-ancestors acme-security-logging"*) printf "acme-security-logging\\n123456789012\\n" ;;'


def step9(tmp_path, queue):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "sleep").write_text("#!/usr/bin/env bash\nexit 0\n")
    (b / "sleep").chmod(0o755)
    gcloud = TTY_GCLOUD.replace('case "$*" in', 'case "$*" in' + UNDER_ORG + queue, 1)
    screen, _ = tty_run(tmp_path, ["--step", "9"], [(r"Choose \[continue\]: ", ""), (r"now\? \[y/N\] ", "y")],
                        state=ORG, gcloud=gcloud, timeout=60)
    return screen


def test_a_failing_probe_pull_is_reported_not_read_as_no_event(tmp_path):
    screen = step9(tmp_path, QUEUE_FAIL)
    assert "no test event seen" not in screen, screen[-800:]
    assert "could not read the probe subscription" in screen and "PERMISSION_DENIED" in screen, screen[-800:]


def test_an_unreadable_probe_pull_is_reported_not_read_as_no_event(tmp_path):
    screen = step9(tmp_path, QUEUE_GARBAGE)
    assert "no test event seen" not in screen, screen[-800:]
    assert "could not read the probe subscription" in screen, screen[-800:]


QUEUE_FLAKY = r'''
  *"logging metrics create"*) echo "$4" > "$STUB/probe" ;;
  *"subscriptions pull"*) if [[ ! -f "$STUB/failed-once" ]]; then touch "$STUB/failed-once"; echo "ERROR: deadline exceeded" >&2; exit 1; fi
    python3 -c 'import base64,json,sys; print(json.dumps([{"message":{"data":base64.b64encode(open(sys.argv[1]).read().encode()).decode()}}]))' "$STUB/probe" ;;'''


def test_one_failed_pull_then_a_good_one_still_finds_the_event(tmp_path):
    screen = step9(tmp_path, QUEUE_FLAKY)
    assert "the test event arrived" in screen and "could not read the probe subscription" not in screen, screen[-800:]
