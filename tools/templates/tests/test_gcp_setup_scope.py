"""Steps 2 and 3 at every scope: the grant to ask for, the parent of a new project, the key policy (F15, F18, F25).

Before: step 2 printed an organization-wide grant for a folder or project pilot (with an empty id when there
was no organization); step 3 created a project with `--organization=` and nothing after it; and the key check
read only the legacy iam.disableServiceAccountKeyCreation, so an org enforcing the managed constraint passed
as "keys are allowed" and step 5 failed after step 4 had built the sink. gcloud and curl are stubbed.
"""
import os
import re
import subprocess
from pathlib import Path

from tools.templates.tests.test_gcp_setup_prompts import GCLOUD as TTY_GCLOUD, run as tty_run

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh"
ALL_PERMS = ('{"permissions":["pubsub.topics.create","pubsub.subscriptions.create","pubsub.topics.setIamPolicy",'
             '"iam.serviceAccounts.create","iam.serviceAccountKeys.create","serviceusage.services.enable"]}')


def run(tmp_path, state, *args, extra="", curl='{}'):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "gcloud").write_text(f"""#!/usr/bin/env bash
echo "$*" >> {tmp_path / 'gcloud.log'}
case "$*" in{extra}
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo token ;;
  *"projects describe"*) echo ACTIVE ;;
  *"billing projects describe"*) echo True ;;
  *"services list"*) printf '%s\\n' pubsub.googleapis.com logging.googleapis.com iam.googleapis.com cloudresourcemanager.googleapis.com ;;
esac
exit 0
""")
    (b / "curl").write_text(f"#!/usr/bin/env bash\necho '{curl}'\n")
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)
    st = tmp_path / "answers.env"
    st.write_text(state)
    e = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path)}
    e.pop("CLOUD_SHELL", None)
    r = subprocess.run(["bash", str(SCRIPT), "--state", str(st), *args], env=e, capture_output=True, text=True,
                       timeout=60, stdin=subprocess.DEVNULL)
    return re.sub(r"\x1b\[[0-9;]*m", "", r.stdout + r.stderr), r


# ── F25: the grant step 2 asks for matches the scope ────────────────────────────────────────────
def test_a_folder_scope_asks_for_a_grant_on_the_folder(tmp_path):
    out, _ = run(tmp_path, "ORG_ID=123456789012\nSCOPE=folder\nSCOPE_ID=456\n", "--step", "2", "--check")
    assert "gcloud resource-manager folders add-iam-policy-binding 456 --member=user:admin@example.com --role=roles/logging.configWriter" in out
    assert "organizations add-iam-policy-binding" not in out


def test_a_project_pilot_with_no_organization_gets_a_working_grant(tmp_path):
    out, _ = run(tmp_path, "SCOPE=project\nSCOPE_ID=app-prod\n", "--step", "2", "--check")
    assert "gcloud projects add-iam-policy-binding app-prod --member=user:admin@example.com --role=roles/logging.configWriter" in out
    assert "organizations add-iam-policy-binding" not in out and "Organization Admin" not in out


def test_organization_scope_still_says_organization_admin_lacks_it(tmp_path):
    out, _ = run(tmp_path, "ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\n", "--step", "2", "--check")
    assert "gcloud organizations add-iam-policy-binding 123456789012" in out and "not included in Organization Admin" in out


# ── F18: both key-creation constraints ──────────────────────────────────────────────────────────
STATE3 = "ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\nLOG_PROJECT=p\n"
LEGACY_OFF = '\n  *"resource-manager org-policies describe iam.disableServiceAccountKeyCreation"*) echo False ;;'


def test_the_managed_key_constraint_blocks_too(tmp_path):
    extra = LEGACY_OFF + '\n  *"org-policies describe iam.managed.disableServiceAccountKeyCreation"*) echo \'{"spec":{"rules":[{"enforce":true}]}}\' ;;'
    out, r = run(tmp_path, STATE3, "--step", "3", "--check", extra=extra, curl=ALL_PERMS)
    assert "service-account keys are allowed" not in out
    assert "iam.managed.disableServiceAccountKeyCreation is enforced on p" in out and r.returncode != 0


def test_a_managed_constraint_it_could_not_read_is_unknown(tmp_path):
    extra = LEGACY_OFF + '\n  *"org-policies describe iam.managed.disableServiceAccountKeyCreation"*) echo "ERROR: PERMISSION_DENIED" >&2; exit 1 ;;'
    out, _ = run(tmp_path, STATE3, "--step", "3", "--check", extra=extra, curl=ALL_PERMS)
    assert "service-account keys are allowed" not in out
    assert "could not read the org policy iam.managed.disableServiceAccountKeyCreation" in out


def test_keys_are_allowed_only_when_both_constraints_are_read_and_off(tmp_path):
    extra = LEGACY_OFF + '\n  *"org-policies describe iam.managed.disableServiceAccountKeyCreation"*) echo \'{"name":"x","spec":{}}\' ;;'
    out, _ = run(tmp_path, STATE3, "--step", "3", "--check", extra=extra, curl=ALL_PERMS)
    assert "service-account keys are allowed on p" in out
    assert "iam.disableServiceAccountKeyCreation" in out and "iam.managed.disableServiceAccountKeyCreation" in out


# ── F15: a new project gets a real parent, or none ──────────────────────────────────────────────
REST = [(r"Link a billing account now\? \[y/N\] ", "n"), (r"Run it\? \[y/N\] ", "n")]   # the rest of step 3
def test_new_project_before_step_1_asks_for_step_1_and_lists_no_sinks(tmp_path):
    screen, st = tty_run(tmp_path, ["--step", "3"], [(r"Choose \[continue\]: ", ""), (r"or n: ", "n"),
                                                      (r"step 1 first", "1")] + REST, state="")
    assert "creating a project needs step 1 first" in screen
    calls = (tmp_path / "stub" / "calls").read_text()
    assert "projects create" not in calls and "sinks list" not in calls
    assert "LOG_PROJECT=acme-security-logging" in st.read_text()


def test_new_project_for_a_pilot_with_no_organization_has_no_empty_parent(tmp_path):
    screen, _ = tty_run(tmp_path, ["--step", "3"], [(r"Choose \[continue\]: ", ""), (r"or n: ", "n"),
                                                     (r"security-logging\): ", "acme-new-logging"),
                                                     (r"Run it\? \[y/N\] ", "n"), (r"choose again", "1")] + REST,
                        state="SCOPE=project\nSCOPE_ID=app-prod\n")
    line = next(l for l in screen.splitlines() if "projects create acme-new-logging" in l)
    assert "--organization" not in line and "--folder" not in line


def test_new_project_in_a_folder_scope_goes_in_the_folder(tmp_path):
    screen, _ = tty_run(tmp_path, ["--step", "3"], [(r"Choose \[continue\]: ", ""), (r"or n: ", "n"),
                                                     (r"security-logging\): ", "acme-new-logging"),
                                                     (r"Run it\? \[y/N\] ", "n"), (r"choose again", "1")] + REST,
                        state="ORG_ID=123456789012\nSCOPE=folder\nSCOPE_ID=456\n")
    line = next(l for l in screen.splitlines() if "projects create acme-new-logging" in l)
    assert "--folder=456" in line and "--organization" not in line
