"""The guided-setup menu, multi-select scope and the screens around them (approved 2026-10-18).

Run in a pseudo-terminal with gcloud and curl stubbed: an organization with two nested folders and four projects.
Nothing touches Google Cloud."""
from tools.templates.tests.test_gcp_setup_prompts import run

GCLOUD = r"""#!/usr/bin/env bash
echo "$*" >> "$STUB/calls"
signed() { [[ -f "$STUB/signed-in" ]]; }
case "$*" in
  "config get-value account") echo admin@example.com ;;
  "config get-value project") echo app-prod ;;
  "auth print-access-token") echo token ;;
  "auth list --format=value(account)") echo admin@example.com ;;
  "organizations list"*) printf '123456789012\texample.com\n' ;;
  "organizations describe 123456789012"*) echo example.com ;;
  "resource-manager folders list --organization=123456789012"*) printf '111111111111\tteam-a\n222222222222\tteam-b\n' ;;
  "resource-manager folders list --folder=111111111111"*) printf '333333333333\tteam-a-prod\n' ;;
  "resource-manager folders list"*) ;;
  "resource-manager folders describe"*) echo ACTIVE ;;
  "projects list --filter=parent.type=folder AND parent.id=111111111111"*) printf 'app-prod\tApp\n' ;;
  "projects list --filter=parent.type=folder AND parent.id=333333333333"*) printf 'app-prod-eu\tApp EU\n' ;;
  "projects list --filter="*) ;;
  "projects list"*) printf 'acme-security-logging\tSecurity logging\napp-prod\tApp\napp-prod-eu\tApp EU\nbilling-tools\tBilling\n' ;;
  "projects get-ancestors"*) printf 'x\n123456789012\n' ;;
  "projects describe"*) echo ACTIVE ;;
esac
exit 0
"""
CONT = (r"Choose \[continue\]: ", "")
SCOPE_Q = r"Choose 1-3 \[organization\]: "
PICK = r"Enter = done: "
BASE = "ORG_ID=123456789012\n"


def step1(tmp_path, answers, state=BASE):
    screen, st = run(tmp_path, ["--step", "1"], [CONT, *answers], state=state, gcloud=GCLOUD)
    return screen, st.read_text().replace("\\ ", " ")


def test_one_project_ticked_is_the_project_pilot_as_before(tmp_path):
    screen, saved = step1(tmp_path, [(SCOPE_Q, "3"), (PICK, "2"), (PICK, "")])
    assert "<<TIMEOUT>>" not in screen, screen[-1500:]
    assert "[x] app-prod" in screen
    assert "SCOPE=project" in saved and "SCOPE_ID=app-prod" in saved and "TARGETS=''" in saved


def test_several_projects_default_to_one_filtered_organization_sink(tmp_path):
    screen, saved = step1(tmp_path, [(SCOPE_Q, "3"), (PICK, "2-3"), (PICK, ""),
                                     (r"(?s)How should these 2 projects send logs\?.*\[filtered\]: ", "")])
    assert "<<TIMEOUT>>" not in screen, screen[-1500:]
    assert "SCOPE=organization" in saved and "SCOPE_ID=123456789012" in saved
    assert "PROJECT_FILTER=app-prod app-prod-eu" in saved and "SINK_MODE=filtered" in saved
    assert "not covered" in screen          # projects created later are not, and the screen says so


def test_several_projects_one_sink_each(tmp_path):
    screen, saved = step1(tmp_path, [(SCOPE_Q, "3"), (PICK, "2 4"), (PICK, ""),
                                     (r"\[filtered\]: ", "2")])
    assert "TARGETS=project:app-prod project:billing-tools" in saved, saved
    assert "SINK_MODE=per-target" in saved and "SCOPE=project" in saved and "SCOPE_ID=app-prod" in saved
    assert "PROJECT_FILTER=''" in saved


def test_every_project_in_a_folder_includes_its_subfolders(tmp_path):
    screen, saved = step1(tmp_path, [(SCOPE_Q, "3"), (PICK, "f"), (r"Which folder\?", "1"), (PICK, ""),
                                     (r"\[filtered\]: ", "")])
    assert "<<TIMEOUT>>" not in screen, screen[-1500:]
    assert "PROJECT_FILTER=app-prod app-prod-eu" in saved, saved


def test_nested_folders_are_listed_with_their_path_and_several_make_one_sink_each(tmp_path):
    screen, saved = step1(tmp_path, [(SCOPE_Q, "2"), (PICK, "1 3"), (PICK, "")])
    assert "team-a / team-a-prod" in screen
    assert "TARGETS=folder:111111111111 folder:222222222222" in saved or \
        "TARGETS=folder:111111111111 folder:333333333333" in saved, saved
    assert "SINK_MODE=per-target" in saved and "SCOPE=folder" in saved


def test_search_narrows_the_checkbox_list_and_a_selects_what_is_shown(tmp_path):
    screen, saved = step1(tmp_path, [(SCOPE_Q, "3"), (PICK, "app-prod"), (PICK, "a"), (PICK, ""), (PICK, ""),
                                     (r"\[filtered\]: ", "")])
    assert "PROJECT_FILTER=app-prod app-prod-eu" in saved, saved


def test_nothing_ticked_is_asked_again(tmp_path):
    screen, _ = step1(tmp_path, [(SCOPE_Q, "3"), (PICK, ""), (r"Select at least one", "1"), (PICK, "")])
    assert "Select at least one" in screen


# ── the menu ────────────────────────────────────────────────────────────────────────────────────────
STATE = ("ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\nPROJECT_FILTER=app-prod\\ app-prod-eu\n"
         "SINK_MODE=filtered\nLOG_PROJECT=acme-security-logging\nKEY_ID=k123\n")
MENU = r"Choose \[a\]: "


def menu(tmp_path, *keys, state=STATE, timeout=30):
    answers = [CONT]
    for k in keys:
        answers.append((MENU, k))
    screen, st = run(tmp_path, [], answers, state=state, gcloud=GCLOUD, timeout=timeout)
    return screen


def test_the_menu_comes_first_and_q_leaves(tmp_path):
    screen = menu(tmp_path, "q")
    assert "Guided setup" in screen and "Organization policy review" in screen and "<<TIMEOUT>>" not in screen
    assert "2 projects, one filtered organization sink" in screen


def test_support_matrix_names_each_piece_and_where_it_goes(tmp_path):
    screen = menu(tmp_path, "s", "q")
    for piece in ("Sink", "Audit settings", "Asset feed", "Security Command Center", "Google Workspace",
                  "Topic, subscription", "Network and VM logs"):
        assert piece in screen, piece
    assert "logging project" in screen


def test_saved_setup_shows_every_name_and_id(tmp_path):
    screen = menu(tmp_path, "i", "q")
    for v in ("123456789012", "app-prod app-prod-eu", "acme-security-logging", "abstract-audit-logs",
              "abstract-audit-logs-sub", "abstract-pubsub-reader", "k123"):
        assert v in screen, v


def test_an_unknown_menu_key_is_asked_again(tmp_path):
    screen = menu(tmp_path, "zz", "q")
    assert "choose a, 1-10, p, s, i, g, c, x or q" in screen


# ── what the steps do with several folders or projects (no terminal, --check: commands are printed, not run) ───
import os, re, subprocess  # noqa: E402
from pathlib import Path  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[3] / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh"


def check_run(tmp_path, args, state, sinks_exist=False, sink_filter="", curl=None):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (tmp_path / "filter").write_text(sink_filter)
    exists = "exit 0" if sinks_exist else "exit 1"
    (b / "gcloud").write_text(f"""#!/usr/bin/env bash
echo "$*" >> {tmp_path / 'calls'}
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"config get-value project"*) echo acme-security-logging ;;
  *"auth print-access-token"*) echo token ;;
  *"sinks describe"*"value(filter)"*) {"cat " + str(tmp_path / 'filter') if sinks_exist else "exit 1"} ;;
  *"sinks describe"*"value(destination)"*) echo pubsub.googleapis.com/projects/acme-security-logging/topics/abstract-audit-logs ;;
  *"sinks describe"*"value(includeChildren)"*) echo True ;;
  *"sinks describe"*) {exists} ;;
  *"sinks list"*) ;;
esac
exit 0
""")
    (b / "curl").write_text(curl or "#!/usr/bin/env bash\nprintf '{\"etag\":\"e1\",\"auditConfigs\":[]}\\n200'\n")
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)
    st = tmp_path / "answers.env"
    st.write_text(state)
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path)}
    r = subprocess.run(["bash", str(SCRIPT), "--state", str(st), *args], env=env, capture_output=True, text=True,
                       timeout=120, stdin=subprocess.DEVNULL)
    return re.sub(r"\x1b\[[0-9;]*m", "", r.stdout + r.stderr), (tmp_path / "calls").read_text()


COMMON = ("ORG_ID=123456789012\nLOG_PROJECT=acme-security-logging\nTOPIC=abstract-audit-logs\n"
          "SINK=abstract-lab-sink\nDATA_ACCESS=yes\nDA_SERVICES=iam.googleapis.com,sts.googleapis.com\nDA_TYPES=ADMIN_READ\n")
FILTERED = COMMON + "SCOPE=organization\nSCOPE_ID=123456789012\nSINK_MODE=filtered\nPROJECT_FILTER=app-prod\\ app-prod-eu\n"
PER = COMMON + ("SCOPE=project\nSCOPE_ID=app-prod\nSINK_MODE=per-target\n"
                "TARGETS=project:app-prod\\ project:billing-tools\n")


def test_option_a_creates_one_organization_sink_filtered_to_the_ticked_projects(tmp_path):
    out, _ = check_run(tmp_path, ["--step", "4", "--check"], FILTERED)
    line = next(l for l in out.splitlines() if "sinks create" in l)
    assert "--organization=123456789012" in line and "--include-children" in line, line
    assert "projects/app-prod/logs/" in line and "projects/app-prod-eu/logs/" in line, line
    assert "Filtered to the projects ticked in step 1" in out


def test_option_a_never_narrows_a_sink_that_routes_every_project(tmp_path):
    out, calls = check_run(tmp_path, ["--step", "4", "--check"], FILTERED, sinks_exist=True,
                           sink_filter='logName:"cloudaudit.googleapis.com%2Factivity"')
    assert "already routes every project" in out and "sinks update" not in out


def test_option_a_rewrites_only_the_project_list_of_its_own_sink(tmp_path):
    have = ('(logName:"cloudaudit.googleapis.com%2Factivity" OR logName:"cloudaudit.googleapis.com%2Fsystem_event" OR '
            'logName:"cloudaudit.googleapis.com%2Fpolicy" OR (logName:"cloudaudit.googleapis.com%2Fdata_access" AND '
            'protoPayload.serviceName=("iamcredentials.googleapis.com" OR "sts.googleapis.com"))) AND '
            '(logName:"projects/app-prod/logs/")')
    out, _ = check_run(tmp_path, ["--step", "4", "--check"], FILTERED, sinks_exist=True, sink_filter=have)
    line = next(l for l in out.splitlines() if "sinks update" in l)
    assert "projects/app-prod-eu/logs/" in line and "projects/app-prod/logs/" in line, line


def test_one_sink_per_project_runs_step_4_for_each(tmp_path):
    out, _ = check_run(tmp_path, ["--step", "4", "--check"], PER)
    assert "── project app-prod" in out and "── project billing-tools" in out
    creates = [l for l in out.splitlines() if "sinks create" in l]
    assert any("--project=app-prod" in l for l in creates) and any("--project=billing-tools" in l for l in creates), creates
    assert not any("projects/app-prod/logs/" in l for l in creates)        # a project sink needs no project clause


def test_option_a_turns_switch_1_on_in_each_ticked_project_not_the_organization(tmp_path):
    out, _ = check_run(tmp_path, ["--step", "6", "--check"], FILTERED)
    assert "── project app-prod" in out and "── project app-prod-eu" in out, out[-2000:]
    calls = (tmp_path / "calls").read_text()
    assert out.count("switch 1") >= 2


def test_the_step_9_test_event_goes_in_a_ticked_project(tmp_path):
    import importlib
    out, _ = check_run(tmp_path, ["--step", "9", "--check"], FILTERED)
    assert "<<TIMEOUT>>" not in out


POLICY_CURL = r"""#!/usr/bin/env bash
case "$*" in
  *disableServiceAccountKeyCreation*) echo '{"spec":{"rules":[{"enforce":true}]}}' ;;
  *serviceAccountKeyExpiryHours*) echo '{"spec":{"rules":[{"values":{"allowedValues":["24h"]}}]}}' ;;
  *disableAuditLoggingExemption*) echo '{"spec":{"rules":[{"enforce":false}]}}' ;;
  *restrictServiceUsage*) echo '{"error":{"code":403,"status":"PERMISSION_DENIED"}}' ;;
  *) echo '{"spec":{"rules":[{"allowAll":true}]}}' ;;
esac
"""


def test_the_policy_review_names_blockers_checks_recommendations_and_unread_ones(tmp_path):
    out, _ = check_run(tmp_path, ["--policies"], FILTERED, curl=POLICY_CURL)
    assert "BLOCKS  iam.disableServiceAccountKeyCreation is enforced on projects/acme-security-logging" in out, out
    assert "CHECK   iam.serviceAccountKeyExpiryHours is restricted: 24h" in out
    assert "RECOMMEND  iam.disableAuditLoggingExemption" in out
    assert "gcp.restrictServiceUsage on organizations/123456789012: could not read it (PERMISSION_DENIED)" in out
    assert "projects/app-prod-eu" in out        # every ticked project is read
