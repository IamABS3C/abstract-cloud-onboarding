"""Step 6 switch 1: a failed read of the audit settings is never an answer, and never a write (review F2, F17).

Before: an error body became {"etag": null, "auditConfigs": []}, so step 6 could print a green "switch 1" or,
on a "y", send setIamPolicy with no etag and an empty backup; an empty setIamPolicy reply passed as "switch 1
on"; and clean-up said the settings "were changed" as soon as the answer was yes. gcloud and curl are stubbed.
"""
import os
import re
import subprocess
from pathlib import Path

from tools.templates.tests.test_gcp_setup_prompts import run as tty_run

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh"
FILTER_OK = ('logName:"cloudaudit.googleapis.com%2Factivity" OR (logName:"cloudaudit.googleapis.com%2Fdata_access" AND '
             'protoPayload.serviceName=("storage.googleapis.com"))')
STATE = ("ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\nLOG_PROJECT=acme-security-logging\n"
         "DATA_ACCESS=yes\nDA_SERVICES=storage.googleapis.com\nDA_TYPES=ADMIN_READ\n")
GCLOUD = r"""#!/usr/bin/env bash
echo "$*" >> "$STUB_LOG"
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo token ;;
  *"sinks describe"*"value(filter)"*) echo '%s' ;;
esac
exit 0
""" % FILTER_OK


def curl_stub(get_reply, get_code=200, set_reply="", set_code=200):
    return f"""#!/usr/bin/env bash
echo "$*" >> "$STUB_LOG.curl"
case "$*" in
  *getIamPolicy*) printf '%s\\n%s' '{get_reply}' {get_code} ;;
  *setIamPolicy*) printf '%s\\n%s' '{set_reply}' {set_code} ;;
esac
"""


def check(tmp_path, get_reply, get_code=200, state=STATE):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "gcloud").write_text(GCLOUD)
    (b / "curl").write_text(curl_stub(get_reply, get_code))
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)
    st = tmp_path / "answers.env"
    st.write_text(state)
    log = tmp_path / "log"
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path), "STUB_LOG": str(log)}
    r = subprocess.run(["bash", str(SCRIPT), "--state", str(st), "--step", "6", "--check"], env=env,
                       capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    curl = Path(f"{log}.curl")
    return re.sub(r"\x1b\[[0-9;]*m", "", r.stdout + r.stderr), (curl.read_text() if curl.exists() else ""), r


def test_an_error_reply_is_not_an_empty_audit_config(tmp_path):
    out, _, r = check(tmp_path, '{"error":{"code":503,"message":"backend unavailable"}}', 503)
    assert "switch 1: Data Access is generated" not in out
    assert "could not read the audit settings" in out and "backend unavailable" in out
    assert r.returncode != 0


def test_an_empty_reply_is_not_switch_1_on(tmp_path):
    out, _, r = check(tmp_path, "", 200)
    assert "switch 1: Data Access is generated" not in out
    assert "could not read the audit settings" in out and r.returncode != 0


def test_a_reply_without_an_etag_is_not_trusted(tmp_path):
    out, *_ = check(tmp_path, '{"auditConfigs":[]}')
    assert "could not read the audit settings" in out


def test_step_6_without_a_scope_reads_nothing(tmp_path):
    out, curl, _ = check(tmp_path, '{"etag":"e1"}', state="DATA_ACCESS=yes\n")
    assert "choose a scope first" in out
    assert ":getIamPolicy" not in curl


def test_a_good_reply_still_reads_as_on(tmp_path):
    out, *_ = check(tmp_path, '{"etag":"e1","auditConfigs":[{"service":"storage.googleapis.com",'
                              '"auditLogConfigs":[{"logType":"ADMIN_READ"}]}]}')
    assert "switch 1: Data Access is generated for storage.googleapis.com" in out


# ── switching it on, in a terminal ──────────────────────────────────────────────────────────────
GCLOUD_TTY = GCLOUD.replace('"$STUB_LOG"', '"$STUB/calls"')


def apply(tmp_path, set_reply, set_code=200, env=None):
    curl = curl_stub('{"etag":"e1","auditConfigs":[]}', 200, set_reply, set_code).replace('"$STUB_LOG.curl"', '"$STUB/curl"')
    screen, st = tty_run(tmp_path, ["--step", "6"], [(r"Choose \[continue\]: ", ""), (r"on now\? \[y/N\] ", "y")],
                         state=STATE, gcloud=GCLOUD_TTY, curl=curl, env=env)
    return screen, st.read_text(), (tmp_path / "stub" / "curl").read_text()


def test_an_empty_set_reply_is_not_switch_1_on(tmp_path):
    screen, saved, _ = apply(tmp_path, "")
    assert "✓ switch 1 on" not in screen and "Google did not confirm" in screen
    assert "DA_CHANGED=1" not in saved and "DA_BACKUP=/" not in saved


def test_a_confirmed_change_is_recorded_with_its_backup(tmp_path):
    screen, saved, curl = apply(tmp_path, '{"etag":"e2","auditConfigs":[{"service":"storage.googleapis.com"}]}')
    assert "✓ switch 1 on" in screen
    assert '"etag": "e1"' in curl                                      # the write carries the etag it read
    assert "DA_CHANGED=1" in saved
    backup = re.search(r"^DA_BACKUP=(\S+)$", saved, re.M).group(1)
    assert Path(backup).parent == tmp_path and Path(backup).exists()   # next to the answers file, not $PWD
    assert "DA_ADDED=storage.googleapis.com:ADMIN_READ" in saved


def test_the_backup_is_offered_for_download_in_cloud_shell(tmp_path):
    screen, saved, _ = apply(tmp_path, '{"etag":"e2","auditConfigs":[]}', env={"CLOUD_SHELL": "true"})
    backup = re.search(r"^DA_BACKUP=(\S+)$", saved, re.M).group(1)
    assert f"cloudshell download {backup}" in screen


# ── clean-up and step 10 name the real backup ───────────────────────────────────────────────────
def remove(tmp_path, state, *args, env=None):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "gcloud").write_text(GCLOUD)
    (b / "curl").write_text("#!/usr/bin/env bash\nprintf '{}\\n200'\n")
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)
    st = tmp_path / "answers.env"
    st.write_text(state)
    e = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path), "STUB_LOG": str(tmp_path / "log"),
         **(env or {})}
    e.pop("CLOUD_SHELL", None) if not env else None
    r = subprocess.run(["bash", str(SCRIPT), "--state", str(st), *args], env=e, capture_output=True, text=True,
                       timeout=60, stdin=subprocess.DEVNULL)
    return re.sub(r"\x1b\[[0-9;]*m", "", r.stdout)


def test_clean_up_says_nothing_changed_when_nothing_did(tmp_path):
    out = remove(tmp_path, STATE + "DA_CHANGED=0\n", "--remove")
    assert "Data Access audit settings were changed" not in out and "may have been changed in step 6" not in out
    assert "turned on Data Access logs" not in out


def test_clean_up_names_the_real_backup(tmp_path):
    out = remove(tmp_path, STATE + "DA_CHANGED=1\nDA_BACKUP=/x/abstract-audit-config-backup-1.json\n"
                 "DA_ADDED=storage.googleapis.com:ADMIN_READ\n", "--remove")
    assert "/x/abstract-audit-config-backup-1.json" in out and "storage.googleapis.com:ADMIN_READ" in out


def test_an_answers_file_from_before_the_record_still_warns(tmp_path):
    out = remove(tmp_path, STATE, "--remove")
    assert "may have been changed in step 6" in out


def test_step_10_offers_the_backup_for_download(tmp_path):
    out = remove(tmp_path, STATE + "DA_CHANGED=1\nDA_BACKUP=/x/b.json\n", "--step", "10", env={"CLOUD_SHELL": "true"})
    assert "cloudshell download /x/b.json" in out


# ── Round 2 n5: allServices with DATA_READ is the most expensive choice; it needs its own yes ───────────────
ALL_READ = STATE.replace("DA_SERVICES=storage.googleapis.com", "DA_SERVICES=allServices").replace(
    "DA_TYPES=ADMIN_READ", "DA_TYPES=ADMIN_READ,DATA_READ")


def apply_all_read(tmp_path, ack):
    curl = curl_stub('{"etag":"e1","auditConfigs":[]}', 200, '{"etag":"e2","auditConfigs":[]}', 200).replace(
        '"$STUB_LOG.curl"', '"$STUB/curl"')
    screen, st = tty_run(tmp_path, ["--step", "6"], [(r"Choose \[continue\]: ", ""), (r"on now\? \[y/N\] ", "y"),
                                                      (r"cost\? \[y/N\] ", ack)],
                         state=ALL_READ, gcloud=GCLOUD_TTY, curl=curl)
    c = tmp_path / "stub" / "curl"
    return screen, (c.read_text() if c.exists() else "")


def test_all_services_with_data_read_is_refused_without_its_own_yes(tmp_path):
    screen, curl = apply_all_read(tmp_path, "")
    assert "every service" in screen and "cost" in screen
    assert ":setIamPolicy" not in curl, curl
    assert "✓ switch 1 on" not in screen and "switch 1 not changed" in screen
    # A no stops step 6: an unrestricted Data Access route would carry BigQuery's default-on logs anyway.
    assert "sinks update" not in screen and "<<TIMEOUT>>" not in screen, screen[-1200:]
    assert "switch 2 not changed either" in screen


def test_all_services_with_data_read_goes_ahead_on_an_explicit_yes(tmp_path):
    screen, curl = apply_all_read(tmp_path, "y")
    assert ":setIamPolicy" in curl and "✓ switch 1 on" in screen
