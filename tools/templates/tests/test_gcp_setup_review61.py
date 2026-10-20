"""PR #61 review findings (Devin, 2026-10-20), each pinned by a test that failed before its fix.

1. A saved scope could not be changed: step 1 skipped the question, so a new project was never added.
2. Option A (one filtered organization sink) accepted projects from another organization, whose logs it can never see.
3. A second step 6 run at the same scope replaced the record of what the first added, so teardown left it on.
4. Folder overlap was decided by display-name paths; two folders with the same name dropped an unrelated sink.
5. The policy review read only the first 12 places.
6. "Use an existing subscription or service account" could hand Abstract another consumer's stream or identity.
gcloud and curl are stubbed; nothing touches Google Cloud."""
import re

from tools.templates.tests.test_gcp_setup_audit_config import GCLOUD_TTY, curl_stub
from tools.templates.tests.test_gcp_setup_menu_scope import GCLOUD as MENU_GCLOUD, check_run
from tools.templates.tests.test_gcp_setup_prompts import run

CONT = (r"Choose \[continue\]: ", "")
PICK = r"Enter = done: "


def saved(st):
    return st.read_text().replace("\\ ", " ").replace("\\,", ",")


# 1 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_a_saved_scope_can_be_changed_and_the_old_sink_stays_recorded_for_clean_up(tmp_path):
    state = ("ORG_ID=123456789012\nSCOPE=project\nSCOPE_ID=app-prod\nSINK_CREATED_AT=1700000000\n"
             "LOG_PROJECT=acme-security-logging\n")
    screen, st = run(tmp_path, ["--step", "1"], [CONT, (r"Change what sends logs\? \[y/N\] ", "y"),
                                                 (r"Choose 1-3 \[organization\]: ", "3"), (PICK, "2 4"), (PICK, ""),
                                                 (r"\[filtered\]: ", "2")], state=state, gcloud=MENU_GCLOUD)
    s = saved(st)
    assert "<<TIMEOUT>>" not in screen, screen[-1500:]
    assert "TARGETS=project:app-prod project:billing-tools" in s, s
    assert "project:app-prod=1700000000" in s, s          # the sink made before the change is still cleaned up


def test_keeping_the_saved_scope_changes_nothing(tmp_path):
    state = "ORG_ID=123456789012\nSCOPE=project\nSCOPE_ID=app-prod\n"
    screen, st = run(tmp_path, ["--step", "1"], [CONT, (r"Change what sends logs\? \[y/N\] ", "")],
                     state=state, gcloud=MENU_GCLOUD)
    assert "SCOPE_ID=app-prod" in saved(st) and "Which part of Google Cloud" not in screen


# 2 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
CROSS_ORG = MENU_GCLOUD.replace('  "projects get-ancestors"*)',
                                '  "projects get-ancestors billing-tools"*) printf "billing-tools\\n999999999999\\n" ;;\n'
                                '  "projects get-ancestors"*)')
assert CROSS_ORG != MENU_GCLOUD


def test_projects_from_another_organization_get_a_sink_each(tmp_path):
    screen, st = run(tmp_path, ["--step", "1"], [CONT, (r"Choose 1-3 \[organization\]: ", "3"), (PICK, "2 4"),
                                                 (PICK, "")], state="ORG_ID=123456789012\n", gcloud=CROSS_ORG)
    s = saved(st)
    assert "not in organization 123456789012: billing-tools" in screen, screen[-1500:]
    assert "SINK_MODE=per-target" in s and "TARGETS=project:app-prod project:billing-tools" in s, s
    assert "[filtered]" not in screen                     # option A is not offered when it cannot see them all


# 3 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_a_second_step_6_run_keeps_what_the_first_added_at_that_scope(tmp_path):
    state = ("ORG_ID=123456789012\nSCOPE=project\nSCOPE_ID=app-prod\nLOG_PROJECT=acme-security-logging\n"
             "DATA_ACCESS=yes\nDA_SERVICES=iam.googleapis.com,sts.googleapis.com\nDA_TYPES=ADMIN_READ\n"
             "DA_SCOPES=project:app-prod=iam.googleapis.com:ADMIN_READ\n")
    curl = curl_stub('{"etag":"e1","auditConfigs":[{"service":"iam.googleapis.com","auditLogConfigs":[{"logType":"ADMIN_READ"}]}]}',
                     200, '{"etag":"e2","auditConfigs":[]}', 200).replace('"$STUB_LOG.curl"', '"$STUB/curl"')
    screen, st = run(tmp_path, ["--step", "6"], [CONT, (r"on now\? \[y/N\] ", "y")], state=state,
                     gcloud=GCLOUD_TTY, curl=curl)
    entry = re.search(r"DA_SCOPES=(\S+)", saved(st)).group(1)
    assert "iam.googleapis.com:ADMIN_READ" in entry and "sts.googleapis.com:ADMIN_READ" in entry, entry


# 4 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
TWINS = r"""#!/usr/bin/env bash
echo "$*" >> "$STUB/calls"
case "$*" in
  "config get-value account") echo admin@example.com ;;
  "auth print-access-token") echo token ;;
  "organizations list"*) printf '123456789012\texample.com\n' ;;
  "organizations describe"*) echo example.com ;;
  "resource-manager folders list --organization=123456789012"*) printf '111111111111\tteam\n222222222222\tteam\n' ;;
  "resource-manager folders list --folder=222222222222"*) printf '333333333333\tprod\n' ;;
  "resource-manager folders list"*) ;;
  "resource-manager folders describe 333333333333 --format=value(parent)"*) echo folders/222222222222 ;;
  "resource-manager folders describe 222222222222 --format=value(parent)"*) echo organizations/123456789012 ;;
  "resource-manager folders describe 111111111111 --format=value(parent)"*) echo organizations/123456789012 ;;
  "resource-manager folders describe"*) echo ACTIVE ;;
esac
exit 0
"""


def test_a_folder_under_a_same_named_sibling_keeps_its_own_sink(tmp_path):
    screen, st = run(tmp_path, ["--step", "1"], [CONT, (r"Choose 1-3 \[organization\]: ", "2"), (PICK, "x"),
                                                 (PICK, "")], state="ORG_ID=123456789012\n", gcloud=TWINS)
    # Rows sort by path: team (111), team (222), team / prod (333). Tick 111 and 333: they are unrelated.
    rows = re.findall(r"\d+\) \[.\] (\d{12})", screen)
    pick = " ".join(str(rows.index(i) + 1) for i in ("111111111111", "333333333333"))
    screen, st = run(tmp_path, ["--step", "1"], [CONT, (r"Choose 1-3 \[organization\]: ", "2"), (PICK, pick),
                                                 (PICK, "")], state="ORG_ID=123456789012\n", gcloud=TWINS)
    assert "TARGETS=folder:111111111111 folder:333333333333" in saved(st), screen[-1500:]
    assert "left out" not in screen


def test_a_folder_inside_a_ticked_folder_is_still_left_out(tmp_path):
    screen, _ = run(tmp_path, ["--step", "1"], [CONT, (r"Choose 1-3 \[organization\]: ", "2"), (PICK, "x"),
                                                (PICK, "")], state="ORG_ID=123456789012\n", gcloud=TWINS)
    rows = re.findall(r"\d+\) \[.\] (\d{12})", screen)
    pick = " ".join(str(rows.index(i) + 1) for i in ("222222222222", "333333333333"))
    screen, st = run(tmp_path, ["--step", "1"], [CONT, (r"Choose 1-3 \[organization\]: ", "2"), (PICK, pick),
                                                 (PICK, "")], state="ORG_ID=123456789012\n", gcloud=TWINS)
    assert "333333333333" in screen and "left out" in screen and "SCOPE_ID=222222222222" in saved(st)


# 5 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_the_policy_review_reads_every_chosen_project(tmp_path):
    projects = " ".join(f"app-number-{i:02d}" for i in range(1, 16))
    state = ("ORG_ID=123456789012\nLOG_PROJECT=acme-security-logging\nSCOPE=organization\nSCOPE_ID=123456789012\n"
             f"SINK_MODE=filtered\nPROJECT_FILTER={projects.replace(' ', chr(92) + ' ')}\n")
    curl = "#!/usr/bin/env bash\necho \"$*\" >> \"$HOME/curl-calls\"\necho '{\"spec\":{\"rules\":[{\"allowAll\":true}]}}'\n"
    out, _ = check_run(tmp_path, ["--policies"], state, curl=curl)
    calls = (tmp_path / "curl-calls").read_text()
    assert "projects/app-number-15/policies" in calls, out[-1200:]
    assert "only the first 12" not in out


# 6 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_existing_subscriptions_and_service_accounts_are_never_offered(tmp_path):
    stub = GCLOUD_TTY.replace('case "$*" in', 'case "$*" in\n'
                              '  *"topics describe"*) exit 0 ;;\n'
                              '  *"subscriptions describe"*) exit 1 ;;\n'
                              '  *"subscriptions list"*) echo someone-elses-sub ;;\n'
                              '  *"service-accounts describe"*) exit 1 ;;\n'
                              '  *"service-accounts list"*) echo other@acme-security-logging.iam.gserviceaccount.com ;;', 1)
    state = "ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\nLOG_PROJECT=acme-security-logging\n"
    screen, _ = run(tmp_path, ["--step", "4"], [CONT, (r"Run it\? \[y/N\] ", "n"), (r"Run it\? \[y/N\] ", "n")],
                    state=state, gcloud=stub, timeout=20)
    assert "someone-elses-sub" not in screen and "Use an existing subscription" not in screen, screen[-1200:]
    screen, _ = run(tmp_path, ["--step", "5"], [CONT, (r"Run it\? \[y/N\] ", "n")], state=state, gcloud=stub, timeout=20)
    assert "other@" not in screen and "Use an existing service account" not in screen, screen[-1200:]
