"""abstract-gcp-setup.sh --grant <principal>: the roles the setup needs, granted one binding at a time.

Every role named here was checked to exist with the read-only `gcloud iam roles describe roles/<name>` on
2026-10-12 (each answered with its title and stage GA). The script asks Google the same before it offers a role,
so a role that does not exist is never granted; here that call is stubbed. Bindings are added per role with
add-iam-policy-binding (never set-iam-policy), recorded in the answers file, and only the ones this run added
are recorded, so --teardown --include-grants never removes a grant that existed before.
gcloud and curl are stubbed; nothing touches Google Cloud.
"""
import os
import re
import subprocess
from pathlib import Path

from tools.templates.tests.test_gcp_setup_prompts import run as tty_run

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh"
ORG = "123456789012"
BILLING = "0123AB-4567CD-89EF01"
# Verified with `gcloud iam roles describe` (read-only), 2026-10-12: every one GA. roles/browser, not
# roles/resourcemanager.organizationViewer, at the organization: the latter holds only resourcemanager.organizations.get
# (its includedPermissions, same day), so it cannot list the folders and projects steps 1 and 3 show.
SCOPE_ROLES = ["roles/browser", "roles/logging.configWriter", "roles/orgpolicy.policyViewer",
               "roles/iam.securityReviewer", "roles/resourcemanager.projectCreator", "roles/iam.securityAdmin"]
PROJECT_ROLES = ["roles/pubsub.admin", "roles/iam.serviceAccountAdmin", "roles/iam.serviceAccountKeyAdmin",
                 "roles/serviceusage.serviceUsageAdmin", "roles/monitoring.editor"]
VERIFIED = set(SCOPE_ROLES + PROJECT_ROLES + ["roles/billing.user", "roles/resourcemanager.folderViewer"])
STATE = f"ORG_ID={ORG}\nSCOPE=organization\nSCOPE_ID={ORG}\nLOG_PROJECT=acme-security-logging\n"

GCLOUD = r"""#!/usr/bin/env bash
echo "$*" >> "$STUB/calls"
signed() { [[ -f "$STUB/signed-in" ]]; }
case "$*" in
  "config get-value account") echo admin@example.com ;;
  "auth print-access-token") echo token ;;
  "iam roles describe "*) if grep -qxF "$4" "$STUB/missing-roles" 2>/dev/null; then echo "ERROR: (gcloud.iam.roles.describe) NOT_FOUND: Role $4 not found." >&2; exit 1; fi; echo "$4" ;;
  "organizations get-iam-policy"*) cat "$STUB/org-policy" 2>/dev/null || echo '{"bindings":[]}' ;;
  "resource-manager folders get-iam-policy"*) echo '{"bindings":[]}' ;;
  "projects get-iam-policy"*) cat "$STUB/project-policy" 2>/dev/null || echo '{"bindings":[]}' ;;
  "billing accounts get-iam-policy"*) echo '{"bindings":[]}' ;;
  "billing accounts list"*) printf '0123AB-4567CD-89EF01\tMain billing\n' ;;
  *"add-iam-policy-binding"*) exit 0 ;;
esac
exit 0
"""
CAN_SET = ("#!/usr/bin/env bash\necho \"$*\" >> \"$STUB/curl\"\n"
           "echo '{\"permissions\":[\"resourcemanager.organizations.setIamPolicy\",\"resourcemanager.folders.setIamPolicy\","
           "\"resourcemanager.projects.setIamPolicy\",\"billing.accounts.setIamPolicy\"]}'\n")
CANNOT_SET = "#!/usr/bin/env bash\necho \"$*\" >> \"$STUB/curl\"\necho '{}'\n"
ANY_YN = r"\? \[[Yy]/[Nn]\] "


def _prep(tmp_path, org_policy=None, project_policy=None, missing=()):
    stub = tmp_path / "stub"
    stub.mkdir(exist_ok=True)
    if org_policy:
        (stub / "org-policy").write_text(org_policy)
    if project_policy:
        (stub / "project-policy").write_text(project_policy)
    (stub / "missing-roles").write_text("".join(f"{r}\n" for r in missing))
    return stub


def tty(tmp_path, args, answers, curl=CAN_SET, state=STATE, **kw):
    _prep(tmp_path, **kw)
    screen, st = tty_run(tmp_path, args, answers, state=state, gcloud=GCLOUD, curl=curl, timeout=60)
    calls = (tmp_path / "stub" / "calls").read_text()
    return screen, st, calls


def plain(tmp_path, args, curl=CAN_SET, state=STATE, **kw):
    stub = _prep(tmp_path, **kw)
    (stub / "signed-in").touch()
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "gcloud").write_text(GCLOUD)
    (b / "curl").write_text(curl)
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)
    st = tmp_path / "answers.env"
    st.write_text(state)
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path), "STUB": str(stub),
           "ABSTRACT_GCP_STATE": str(st)}
    env.pop("CLOUD_SHELL", None)
    r = subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60,
                       stdin=subprocess.DEVNULL, start_new_session=True)
    calls = (stub / "calls").read_text() if (stub / "calls").exists() else ""
    return r.returncode, re.sub(r"\x1b\[[0-9;]*m", "", r.stdout + r.stderr), calls, st


def granted(calls):
    return [l for l in calls.splitlines() if "add-iam-policy-binding" in l]


def test_the_plan_names_every_role_with_what_it_is_for(tmp_path):
    rc, out, calls, _ = plain(tmp_path, ["--grant", "a@example.com", "--check"])
    roles = set(re.findall(r"^\s+\d+\)\s+(roles/[A-Za-z.]+)", out, re.M))
    assert roles == set(SCOPE_ROLES + PROJECT_ROLES + ["roles/billing.user"]), out
    assert roles <= VERIFIED                                          # nothing invented
    line = next(l for l in out.splitlines() if "roles/iam.securityAdmin" in l and ")" in l)
    assert "optional" in line and "change IAM anywhere" in line, line
    line = next(l for l in out.splitlines() if "roles/logging.configWriter" in l and ")" in l)
    assert "required" in line and "step 4" in line, line
    assert "user:a@example.com" in out                                # a bare email is a user


def test_check_reports_direct_grants_and_changes_nothing(tmp_path):
    pol = '{"bindings":[{"role":"roles/logging.configWriter","members":["user:a@example.com"]}]}'
    rc, out, calls, _ = plain(tmp_path, ["--grant", "a@example.com", "--check"], org_policy=pol)
    assert "user:a@example.com holds roles/logging.configWriter directly" in out
    assert "does not hold roles/pubsub.admin directly" in out
    assert "group" in out and "inherited" in out                     # what get-iam-policy cannot show
    assert granted(calls) == [] and "set-iam-policy" not in calls


def test_each_role_is_asked_and_granted_one_binding_at_a_time(tmp_path):
    screen, st, calls = tty(tmp_path, ["--grant", "a@example.com"], [(ANY_YN, "")] * 12)
    assert "<<TIMEOUT>>" not in screen
    g = granted(calls)
    assert (f"organizations add-iam-policy-binding {ORG} --member=user:a@example.com "
            "--role=roles/logging.configWriter --condition=None --format=none") in g, g
    assert ("projects add-iam-policy-binding acme-security-logging --member=user:a@example.com "
            "--role=roles/pubsub.admin --condition=None --format=none") in g, g
    assert not any("securityAdmin" in l or "projectCreator" in l or "monitoring.editor" in l or "billing" in l for l in g), g
    assert len(g) == 8                                                # the required ones: 4 at the scope, 4 in the project
    assert "set-iam-policy" not in calls
    saved = st.read_text()
    assert f"organization:{ORG}:roles/logging.configWriter:user:a@example.com" in saved
    assert "project:acme-security-logging:roles/pubsub.admin:user:a@example.com" in saved


def test_the_recorded_grants_load_again(tmp_path):
    screen, st, _ = tty(tmp_path, ["--grant", "a@example.com"], [(ANY_YN, "")] * 12)
    text = st.read_text()
    assert "GRANTS=" in text and "\\;" in text                       # %q escapes the separator; load_answers accepts it
    again = tmp_path / "again"
    again.mkdir()
    rc, out, _, _ = plain(again, ["--step", "1", "--check"], state=text)
    assert "did not write" not in out, out


def test_a_role_already_held_directly_is_neither_asked_nor_recorded(tmp_path):
    pol = '{"bindings":[{"role":"roles/logging.configWriter","members":["user:a@example.com"]}]}'
    screen, st, calls = tty(tmp_path, ["--grant", "a@example.com"], [(ANY_YN, "")] * 11, org_policy=pol)
    assert "already holds roles/logging.configWriter" in screen
    assert not any("logging.configWriter" in l for l in granted(calls))
    assert "roles/logging.configWriter" not in st.read_text()


def test_billing_user_is_granted_on_the_chosen_billing_account_without_a_condition(tmp_path):
    answers = [(ANY_YN, "")] * 6 + [(r"Billing Account User.*\? \[y/N\] |billing.user.*\? \[y/N\] ", "y"),
                                    (r"Which billing account", "1")] + [(ANY_YN, "")] * 5
    screen, st, calls = tty(tmp_path, ["--grant", "a@example.com"], answers)
    line = next(l for l in granted(calls) if "billing" in l)
    assert line == f"billing accounts add-iam-policy-binding {BILLING} --member=user:a@example.com --role=roles/billing.user --format=none", line
    assert f"billing:{BILLING}:roles/billing.user:user:a@example.com" in st.read_text()


def test_without_the_right_to_set_iam_it_prints_the_commands_for_an_admin(tmp_path):
    rc, out, calls, _ = plain(tmp_path, ["--grant", "group:sec@example.com"], curl=CANNOT_SET)
    assert granted(calls) == []
    assert "cannot set the IAM policy" in out
    assert (f"gcloud organizations add-iam-policy-binding {ORG} --member=group:sec@example.com "
            "--role=roles/logging.configWriter --condition=None") in out
    assert ("gcloud projects add-iam-policy-binding acme-security-logging --member=group:sec@example.com "
            "--role=roles/pubsub.admin --condition=None") in out
    for block in re.findall(r"(?m)^ {6}gcloud .*$", out):
        assert "#" not in block                                       # copy-paste safe in zsh


def test_a_role_google_does_not_know_is_never_offered(tmp_path):
    rc, out, calls, _ = plain(tmp_path, ["--grant", "a@example.com", "--check"], missing=["roles/orgpolicy.policyViewer"])
    assert "roles/orgpolicy.policyViewer was not found" in out
    assert rc != 0


def test_a_principal_that_is_not_one_is_refused(tmp_path):
    for bad in ("domain:example.com", "user:not-an-email", "a b@example.com"):
        rc, out, calls, _ = plain(tmp_path, ["--grant", bad, "--check"])
        assert rc == 2 and "is not a principal" in out, (bad, out)
    rc, out, _, _ = plain(tmp_path, ["--grant"])
    assert rc == 2 and "unbound variable" not in out and "--grant needs" in out


def test_step_2_says_who_needs_what_and_points_to_grant(tmp_path):
    rc, out, _, _ = plain(tmp_path, ["--step", "2", "--check"])
    assert "--grant" in out and "Who needs what" in out
