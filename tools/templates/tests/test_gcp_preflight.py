"""preflight.sh, read-only: it must decide sink rights the way Google does, and never block on a guess.

Review round 1 (F11): preflight decided whether you hold roles/logging.configWriter by scanning the
DIRECT bindings of the policy for your address as a substring. A grant through a group, a custom role
or an inherited one gave "Do not deploy yet" and exit 1, which stops the TUTORIAL's CI gate, while
bob@example.com matched jimbob@example.com. F5: it recommended "target named services" as the safe
way round an authoritative audit config, which it is not. gcloud and curl are stubbed; nothing
touches Google Cloud.
"""
import json
import os
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "tools" / "gcp-guided-setup" / "preflight.sh"


def policy(bindings=(), audit=()):
    return json.dumps({"bindings": [{"role": r, "members": list(m)} for r, m in bindings],
                       "auditConfigs": [dict(service=s, auditLogConfigs=c) for s, c in audit]})


def gcloud_stub(account="bob@example.com", pol=None, token="tok", log=None):
    pol = pol if pol is not None else policy()
    rec = f'echo "$*" >> {log}\n' if log else ""
    tok = f"echo {token} ;;" if token else 'echo "ERROR: (gcloud.auth) Reauthentication required." >&2; exit 1 ;;'
    return ("#!/usr/bin/env bash\n" + rec + 'case "$*" in\n'
            f'  *"config get-value account"*) echo {account} ;;\n'
            f'  *"auth list"*) echo {account} ;;\n'
            f'  *"print-access-token"*) {tok}\n'
            '  *"services list"*) echo "${*##*config.name=}" | cut -d" " -f1 ;;\n'
            f"  *get-iam-policy*) echo '{pol}' ;;\n"
            '  *"projects list"*) echo log-project ;;\n'
            '  *"projects describe"*) echo log-project ;;\n'
            "esac\nexit 0\n")


def curl_stub(body, log=None):
    rec = f'echo "$*" >> {log}\n' if log else ""
    return "#!/usr/bin/env bash\n" + rec + f"cat <<'EOF'\n{body}\nEOF\n"


def run(tmp_path, *args, gcloud=None, curl='{"permissions":["logging.sinks.create"]}'):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "gcloud").write_text(gcloud or gcloud_stub()); (b / "gcloud").chmod(0o755)
    (b / "curl").write_text(curl if curl.startswith("#!") else curl_stub(curl)); (b / "curl").chmod(0o755)
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path)}
    args = args or ("--project", "log-project", "--org-id", "123456789012")
    r = subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=120,
                       stdin=subprocess.DEVNULL)
    r.stdout = re.sub(r"\x1b\[[0-9;]*m", "", r.stdout)
    return r


def perm(out):
    return out.split("Permission at", 1)[1].split("Data Access audit logging", 1)[0]


# ---- F11 ------------------------------------------------------------------------------------------
def test_a_grant_through_a_group_is_held(tmp_path):
    # No direct binding names the caller; Google says the permission is held. That is the answer.
    pol = policy([("roles/logging.configWriter", ["group:secops@example.com"])])
    r = run(tmp_path, gcloud=gcloud_stub(pol=pol))
    assert r.returncode == 0, r.stdout[-800:]
    assert "can create sinks at the organization" in perm(r.stdout)
    assert "do NOT hold" not in r.stdout and "Do not deploy yet" not in r.stdout


def test_another_address_containing_yours_is_not_your_grant(tmp_path):
    pol = policy([("roles/logging.configWriter", ["user:jimbob@example.com"])])
    r = run(tmp_path, gcloud=gcloud_stub(pol=pol), curl="{}")
    assert r.returncode == 1
    assert "cannot create sinks at the organization" in perm(r.stdout)


def test_editor_at_project_scope_is_not_assumed_to_create_sinks(tmp_path):
    pol = policy([("roles/editor", ["user:bob@example.com"])])
    r = run(tmp_path, "--project", "log-project", "--scope", "project", gcloud=gcloud_stub(pol=pol), curl="{}")
    assert r.returncode == 1
    assert "cannot create sinks at the project" in perm(r.stdout)


def test_the_question_goes_to_the_scope_itself(tmp_path):
    for args, url, setiam in (
            (("--project", "log-project", "--org-id", "123456789012"), "v3/organizations/123456789012:testIamPermissions",
             "resourcemanager.organizations.setIamPolicy"),
            (("--project", "log-project", "--folder-id", "445566"), "v3/folders/445566:testIamPermissions",
             "resourcemanager.folders.setIamPolicy"),
            (("--project", "log-project", "--scope", "project"), "v3/projects/log-project:testIamPermissions",
             "resourcemanager.projects.setIamPolicy")):
        log = tmp_path / f"curl-{url.split('/')[1]}.log"
        r = run(tmp_path, *args, curl=curl_stub('{"permissions":["logging.sinks.create"]}', log))
        calls = log.read_text()
        assert url in calls and "logging.sinks.create" in calls and setiam in calls, calls
        assert r.returncode == 0, r.stdout[-600:]


def test_a_failed_check_is_could_not_check_never_a_blocker(tmp_path):
    for body in ('{"error":{"code":403,"message":"The caller does not have permission"}}', "", "<html>proxy</html>",
                 '{"error":{"code":400}}'):
        r = run(tmp_path, curl=body)
        assert r.returncode == 0, (body, r.stdout[-600:])
        p = perm(r.stdout)
        assert "could not check whether you can create sinks" in p, (body, p)
        assert "cannot create sinks" not in p and "✗" not in p


def test_no_token_is_could_not_check(tmp_path):
    r = run(tmp_path, gcloud=gcloud_stub(token=None))
    p = perm(r.stdout)
    assert "could not check whether you can create sinks" in p and "✗" not in p


def test_the_permission_named_in_an_error_is_not_read_as_held(tmp_path):
    body = '{"error":{"code":400,"message":"Permission logging.sinks.create is not valid for this resource."}}'
    r = run(tmp_path, curl=body)
    assert "✓ you can create sinks" not in perm(r.stdout)
    assert "could not check whether you can create sinks" in perm(r.stdout) and r.returncode == 0


def test_a_missing_org_id_at_organization_scope_is_a_blocker(tmp_path):
    r = run(tmp_path, "--project", "log-project")
    assert r.returncode == 1
    assert "✗" in perm(r.stdout) and "--org-id" in perm(r.stdout)
    assert "Ready to deploy" not in r.stdout


def test_a_missing_folder_id_at_folder_scope_is_a_blocker(tmp_path):
    r = run(tmp_path, "--project", "log-project", "--scope", "folder")
    assert r.returncode == 1
    assert "--folder-id" in perm(r.stdout)


def test_someone_who_can_set_the_policy_gets_the_self_grant_command(tmp_path):
    r = run(tmp_path, curl='{"permissions":["resourcemanager.organizations.setIamPolicy"]}')
    assert r.returncode == 1
    assert "gcloud organizations add-iam-policy-binding 123456789012 --member='user:bob@example.com' " \
           "--role='roles/logging.configWriter'" in r.stdout
    r = run(tmp_path, "--project", "log-project", "--folder-id", "445566",
            gcloud=gcloud_stub(account="deployer@log-project.iam.gserviceaccount.com"),
            curl='{"permissions":["resourcemanager.folders.setIamPolicy"]}')
    assert "gcloud resource-manager folders add-iam-policy-binding 445566 " \
           "--member='serviceAccount:deployer@log-project.iam.gserviceaccount.com'" in r.stdout


def test_someone_who_cannot_set_the_policy_is_told_to_ask(tmp_path):
    r = run(tmp_path, curl="{}")
    assert "add-iam-policy-binding" not in r.stdout
    assert "BLOCKER: obtain roles/logging.configWriter" in r.stdout


# ---- F5 -------------------------------------------------------------------------------------------
EXISTING = [("bigquery.googleapis.com", [{"logType": "DATA_WRITE"}, {"logType": "ADMIN_READ",
                                          "exemptedMembers": ["serviceAccount:etl@example.iam.gserviceaccount.com"]}]),
            ("storage.googleapis.com", [{"logType": "DATA_READ"}])]


def test_existing_audit_configs_are_printed_with_their_exempted_members(tmp_path):
    r = run(tmp_path, gcloud=gcloud_stub(pol=policy(audit=EXISTING)))
    da = r.stdout.split("Data Access audit logging", 1)[1].split("Project coverage", 1)[0]
    assert "bigquery.googleapis.com: DATA_WRITE, ADMIN_READ" in da
    assert "serviceAccount:etl@example.iam.gserviceaccount.com" in da


def test_named_services_are_not_offered_as_the_safe_option(tmp_path):
    for audit in (EXISTING, EXISTING[:1]):      # with and without DATA_READ already on
        r = run(tmp_path, gcloud=gcloud_stub(pol=policy(audit=audit)))
        out = r.stdout
        assert "target named services" not in out
        steps = out.split("Recommended next steps", 1)[1]
        assert "authoritative per named service" in steps
        assert "log_types" in steps and "exempted_members" in steps
        assert "bigquery.googleapis.com" in steps


def test_an_unreadable_audit_config_is_not_data_access_off(tmp_path):
    stub = re.sub(r"  \*get-iam-policy\*\) .*\n", '  *get-iam-policy*) echo "ERROR: denied" >&2; exit 1 ;;\n', gcloud_stub())
    assert "ERROR: denied" in stub
    r = run(tmp_path, gcloud=stub)
    assert "could not read the audit config" in r.stdout
    assert "Data Access audit logging is not enabled" not in r.stdout


# ---- Round 2 M2: one log_types list and one exempted_members list for every named service ----------
ONE_LIST = "ONE log_types list and ONE exempted_members list to every service it names"


def _da(out):
    return out.split("Data Access audit logging", 1)[1].split("Project coverage", 1)[0]


def test_each_existing_service_says_whether_the_template_would_change_it(tmp_path):
    audit = EXISTING + [("iam.googleapis.com", [{"logType": "ADMIN_READ"}, {"logType": "DATA_WRITE"}])]
    da = _da(run(tmp_path, gcloud=gcloud_stub(pol=policy(audit=audit))).stdout)
    lines = da.splitlines()

    def after(service):
        i = next(n for n, l in enumerate(lines) if f"{service}:" in l)
        return " ".join(lines[i:i + 3])
    assert "differs from what the template sets" in after("bigquery.googleapis.com"), da
    assert "exempted" in after("bigquery.googleapis.com")
    assert "differs from what the template sets" in after("storage.googleapis.com")
    assert "DATA_READ" in after("storage.googleapis.com")
    assert "same as what the template sets" in after("iam.googleapis.com"), da
    assert "ADMIN_READ, DATA_WRITE" in da and "no exempted members" in da     # what it compared against


def test_the_recommendation_never_says_to_copy_one_services_settings_into_the_lists(tmp_path):
    for audit in (EXISTING, EXISTING[:1]):
        steps = run(tmp_path, gcloud=gcloud_stub(pol=policy(audit=audit))).stdout.split("Recommended next steps", 1)[1]
        flat = " ".join(steps.split())
        assert ONE_LIST in flat, flat
        assert "leave it out of services" in flat and "separate root" in flat
        assert "include every log type already set on each service you name" not in flat
        assert "bigquery.googleapis.com" in flat        # the services that differ are named


# ---- Round 2 n9: a sink listing that failed is not "no custom organization sinks" -----------------------
def test_an_unreadable_sink_list_is_not_no_sinks(tmp_path):
    stub = gcloud_stub().replace('case "$*" in', 'case "$*" in\n  *"logging sinks list"*) echo "ERROR: (gcloud.logging.sinks.list) PERMISSION_DENIED: denied" >&2; exit 1 ;;', 1)
    out = run(tmp_path, gcloud=stub).stdout
    sec = out.split("Existing sinks", 1)[1].split("Recommended next steps", 1)[0]
    assert "no custom organization sinks" not in sec
    assert "could not list the organization's sinks" in sec and "PERMISSION_DENIED" in sec
    assert "gcloud logging sinks list --organization=123456789012" in out.split("Recommended next steps", 1)[1]


def test_a_readable_empty_sink_list_is_still_no_sinks(tmp_path):
    out = run(tmp_path).stdout
    assert "no custom organization sinks" in out.split("Existing sinks", 1)[1]
