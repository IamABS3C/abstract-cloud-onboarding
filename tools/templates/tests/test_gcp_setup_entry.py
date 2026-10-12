"""How the script starts: which answers it reads, and whether anyone is signed in (review F8, F12, F26).

Before: `--state <missing file>` silently kept the default answers file, so `--remove --confirm` could delete
the live pipeline those answers describe; `--check` and `--remove` ran signed out, so every read failed and was
reported as absent or, in step 5, as least privilege. gcloud and curl are stubbed; nothing touches Google Cloud.
"""
import os
import re
import subprocess
from pathlib import Path

from tools.templates.tests.test_gcp_setup_prompts import run as tty_run

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh"
STATE = ("LOG_PROJECT=live-logging\nSCOPE=organization\nSCOPE_ID=123\nTOPIC_CREATED=1\nSUB_CREATED=1\n"
         "ALERT_POLICIES=projects/live-logging/alertPolicies/1\n")


def stub(tmp_path, signed_in=True, curl=None, extra="", account="admin@example.com"):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    tok = "echo token" if signed_in else "echo 'ERROR: Reauthentication required' >&2; exit 1"
    (b / "gcloud").write_text(f"""#!/usr/bin/env bash
echo "$*" >> {tmp_path / 'gcloud.log'}
case "$*" in{extra}
  *"config get-value account"*) echo {account} ;;
  *"auth print-access-token"*) {tok} ;;
esac
exit 0
""")
    (b / "curl").write_text(curl or "#!/usr/bin/env bash\nprintf '{}\\n200'\n")
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)


def run(tmp_path, *args, env=None):
    e = {**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "HOME": str(tmp_path)}
    e.pop("CLOUD_SHELL", None)
    e.pop("ABSTRACT_GCP_STATE", None)
    e.update(env or {})
    r = subprocess.run(["bash", str(SCRIPT), *args], env=e, capture_output=True, text=True, timeout=60,
                       stdin=subprocess.DEVNULL)
    log = tmp_path / "gcloud.log"
    return r, re.sub(r"\x1b\[[0-9;]*m", "", r.stdout + r.stderr), (log.read_text() if log.exists() else "")


# ── F8: --state names exactly one file ──────────────────────────────────────────────────────────
def test_a_missing_answers_file_stops_instead_of_using_the_default(tmp_path):
    stub(tmp_path)
    (tmp_path / ".abstract-gcp-setup.env").write_text(STATE)        # the default: a LIVE pipeline's answers
    r, out, gcloud = run(tmp_path, "--state", str(tmp_path / "typo.env"), "--remove", "--confirm")
    assert r.returncode == 2 and "no answers file at" in out
    assert "delete" not in gcloud and "live-logging" not in out


def test_the_clean_up_names_the_answers_file_it_read(tmp_path):
    stub(tmp_path)
    st = tmp_path / "pilot.env"
    st.write_text(STATE)
    r, out, _ = run(tmp_path, "--state", str(st), "--remove")
    assert f"answers: {st}" in out
    assert f"--state {st} --remove --confirm" in out                    # the hint repeats the file it read


# ── F12: nothing is checked or removed signed out ───────────────────────────────────────────────
# The stub keeps an account configured whose token cannot be minted (an expired sign-in), so these exercise the
# "must sign in again" branch of signed_in_problem(); the no-account branch is the last test of this block.
def test_check_signed_out_checks_nothing(tmp_path):
    stub(tmp_path, signed_in=False)
    (tmp_path / ".abstract-gcp-setup.env").write_text(STATE)
    r, out, gcloud = run(tmp_path, "--check")
    assert r.returncode == 1 and "Nothing was checked" in out
    assert "admin@example.com must sign in again: gcloud auth login admin@example.com --update-adc" in out
    assert "What you can change" not in out and "least privilege" not in out
    assert "organizations list" not in gcloud and "logging sinks" not in gcloud


def test_remove_signed_out_lists_nothing(tmp_path):
    stub(tmp_path, signed_in=False)
    (tmp_path / ".abstract-gcp-setup.env").write_text(STATE)
    r, out, gcloud = run(tmp_path, "--remove")
    assert r.returncode == 1 and "Nothing was listed or removed" in out
    assert "admin@example.com must sign in again: gcloud auth login admin@example.com --update-adc" in out
    assert "would remove" not in out and "subscriptions list" not in gcloud


def test_no_account_at_all_says_not_signed_in(tmp_path):
    stub(tmp_path, signed_in=False, account="")
    (tmp_path / ".abstract-gcp-setup.env").write_text(STATE)
    r, out, gcloud = run(tmp_path, "--check")
    assert r.returncode == 1 and "not signed in to gcloud. Sign in: gcloud auth login --update-adc" in out
    assert "Nothing was checked" in out and "organizations list" not in gcloud


def test_remove_says_when_it_cannot_list_probes_or_alerts(tmp_path):
    stub(tmp_path, extra='\n  *"subscriptions list"*) echo "ERROR: PERMISSION_DENIED on probes" >&2; exit 1 ;;',
         curl="#!/usr/bin/env bash\nprintf '{\"error\":{\"code\":403,\"message\":\"Monitoring API off\"}}\\n403'\n")
    (tmp_path / ".abstract-gcp-setup.env").write_text(STATE)
    r, out, _ = run(tmp_path, "--remove")
    assert "could not list probe subscriptions" in out and "PERMISSION_DENIED on probes" in out
    assert "could not list alert policies" in out
    assert r.returncode != 0


def test_a_failed_alert_delete_says_why(tmp_path):
    curl = r"""#!/usr/bin/env bash
case "$*" in
  *"-X DELETE"*) printf '{"error":{"code":403,"message":"caller lacks monitoring.alertPolicies.delete"}}\n403' ;;
  *) printf '{}\n200' ;;
esac
"""
    stub(tmp_path, curl=curl)
    (tmp_path / ".abstract-gcp-setup.env").write_text(STATE)
    r, out, _ = run(tmp_path, "--remove", "--confirm")
    assert "could not remove alert policy projects/live-logging/alertPolicies/1: HTTP 403" in out
    assert "lacks monitoring.alertPolicies.delete" in out


# ── F26: Cloud Shell, signed in or not ──────────────────────────────────────────────────────────
def test_cloud_shell_advice_shows_when_signed_in_too(tmp_path):
    stub(tmp_path)
    r, out, _ = run(tmp_path, "--step", "10", env={"CLOUD_SHELL": "true"})
    assert "temporary session" in out and "download the key as soon as step 5 makes it" in out


def test_the_answers_file_is_offered_for_download_once_written_in_cloud_shell(tmp_path):
    screen, st = tty_run(tmp_path, ["--step", "1"], [(r"Choose \[continue\]: ", ""), (r"\[organization\]: ", "1")],
                         env={"CLOUD_SHELL": "true"})
    assert f"cloudshell download {st}" in screen
    assert screen.count(f"cloudshell download {st}") == 1


def test_step_10_explains_the_answers_file_and_how_to_load_it(tmp_path):
    # Review customer minor (:1043): the answers file is a hidden dotfile and the docs' <answers-file> was never
    # explained. Step 10 names the file and the exact --state that reads it in another session.
    stub(tmp_path)
    st = tmp_path / "pilot.env"
    st.write_text(STATE)
    r, out, _ = run(tmp_path, "--state", str(st), "--step", "10")
    assert f"--state {st}" in out and "another session" in out
