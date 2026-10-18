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


def apply_all_read(tmp_path, ack, then=(), state=ALL_READ, timeout=30):
    curl = curl_stub('{"etag":"e1","auditConfigs":[]}', 200, '{"etag":"e2","auditConfigs":[]}', 200).replace(
        '"$STUB_LOG.curl"', '"$STUB/curl"')
    # Round 3 n5: the question comes first in step 6, before anything uses those answers.
    answers = [(r"Choose \[continue\]: ", ""), (r"cost\? \[y/N\] ", ack), *then]
    screen, st = tty_run(tmp_path, ["--step", "6"], answers, state=state, gcloud=GCLOUD_TTY, curl=curl, timeout=timeout)
    c = tmp_path / "stub" / "curl"
    return screen, (c.read_text() if c.exists() else ""), st.read_text()


NAME_STORAGE = [(r"Services \(comma-separated\) \[[^]]*\]: ", "storage.googleapis.com"),
                (r"Log types \(ADMIN_READ, DATA_WRITE, DATA_READ\) \[[^]]*\]: ", "ADMIN_READ"),
                (r"on now\? \[y/N\] ", "n")]


def test_all_services_with_data_read_is_refused_without_its_own_yes(tmp_path):
    screen, curl, saved = apply_all_read(tmp_path, "", NAME_STORAGE)
    assert "every service" in screen and "cost" in screen
    assert ":setIamPolicy" not in curl, curl
    assert "✓ switch 1 on" not in screen and "switch 1 not changed" in screen
    # A no keeps neither answer: an unrestricted Data Access route would carry BigQuery's default-on logs anyway.
    assert "sinks update" not in screen and "<<TIMEOUT>>" not in screen, screen[-1200:]
    assert "switch 2 not changed either" in screen


def test_all_services_with_data_read_goes_ahead_on_an_explicit_yes(tmp_path):
    screen, curl, saved = apply_all_read(tmp_path, "y", [(r"on now\? \[y/N\] ", "y")])
    assert ":setIamPolicy" in curl and "✓ switch 1 on" in screen
    assert "DA_ALL_READ_ACK=1" in saved


# Round 3 n5: the answers were saved before the question, so a no left them in place. The next full run's step 4
# routed every service's Data Access logs behind a generic "Run it?", and the decline's advice ("answer the
# services prompt") could not be followed: that prompt never showed again once DATA_ACCESS=yes.
def test_a_no_asks_for_the_services_at_once_and_never_keeps_the_declined_answers(tmp_path):
    screen, curl, saved = apply_all_read(tmp_path, "n", NAME_STORAGE)
    assert screen.index("cost? [y/N]") < screen.index("Services (comma-separated)"), screen[-1500:]
    assert "DA_SERVICES=storage.googleapis.com" in saved and "DA_TYPES=ADMIN_READ" in saved
    assert "allServices" not in saved and "DA_ALL_READ_ACK=1" not in saved
    assert ":setIamPolicy" not in curl


def test_declining_then_running_step_6_again_shows_the_services_prompt_not_the_same_loop(tmp_path):
    # Run 1: a no, then the person leaves at the services prompt: the declined answers are still on disk.
    screen1, _, saved1 = apply_all_read(tmp_path, "n", timeout=8)
    assert "Services (comma-separated)" in screen1
    # Run 2, on the same answers file: the question again, and a no leads to the services prompt again.
    screen2, curl, saved2 = apply_all_read(tmp_path, "n", NAME_STORAGE, state=saved1)
    assert "Services (comma-separated)" in screen2 and "<<TIMEOUT>>" not in screen2, screen2[-1500:]
    assert "DA_SERVICES=storage.googleapis.com" in saved2 and ":setIamPolicy" not in curl


def test_choosing_all_services_with_data_read_fresh_asks_before_saving_and_a_no_asks_again(tmp_path):
    fresh = STATE.replace("DATA_ACCESS=yes\n", "")
    # 2026-10-18: the custom list is now reached through the identity default, the data-services yes and "change".
    answers = [(r"Record IAM and identity logs .*\? \[Y/n\] ", ""),
               (r"Cloud Storage and Cloud KMS\? \[y/N\] ", "y"),
               (r"Change the services or log types\? \[y/N\] ", "y"),
               (r"Services \(comma-separated\) \[[^]]*\]: ", "allServices"),
               (r"Log types \(ADMIN_READ, DATA_WRITE, DATA_READ\) \[[^]]*\]: ", "ADMIN_READ,DATA_READ"),
               (r"cost\? \[y/N\] ", "n"), *NAME_STORAGE]
    curl = curl_stub('{"etag":"e1","auditConfigs":[]}', 200, '{"etag":"e2","auditConfigs":[]}', 200).replace(
        '"$STUB_LOG.curl"', '"$STUB/curl"')
    screen, st = tty_run(tmp_path, ["--step", "6"], [(r"Choose \[continue\]: ", ""), *answers], state=fresh,
                         gcloud=GCLOUD_TTY, curl=curl)
    saved = st.read_text()
    assert screen.count("Services (comma-separated)") == 2 and "<<TIMEOUT>>" not in screen, screen[-1500:]
    assert "DA_SERVICES=storage.googleapis.com" in saved and "allServices" not in saved


def test_step_4_check_leaves_the_unrestricted_route_out_until_it_is_confirmed(tmp_path):
    from tools.templates.tests.test_gcp_setup_sink_coverage import BASE, step
    out, calls = step(tmp_path, 4, BASE, services="allServices", extra="DA_TYPES=ADMIN_READ,DATA_READ\n")
    assert 'OR (logName:"cloudaudit.googleapis.com%2Fdata_access")' not in out, out
    assert "acknowledge_high_volume" not in out and "sinks update" not in out
    line = next(l for l in out.splitlines() if "never confirmed" in l)
    assert line.lstrip().startswith("!") and "step 6" in line, line


def test_step_4_check_routes_it_once_confirmed(tmp_path):
    from tools.templates.tests.test_gcp_setup_sink_coverage import BASE, step
    out, _ = step(tmp_path, 4, BASE, services="allServices", extra="DA_TYPES=ADMIN_READ,DATA_READ\nDA_ALL_READ_ACK=1\n")
    assert '(logName:"cloudaudit.googleapis.com%2Fdata_access")' in out and "never confirmed" not in out


def test_step_6_check_says_the_answer_was_never_confirmed_and_changes_nothing(tmp_path):
    out, curl, r = check(tmp_path, '{"etag":"e1","auditConfigs":[]}', state=ALL_READ)
    assert "never confirmed" in out and ":setIamPolicy" not in curl
