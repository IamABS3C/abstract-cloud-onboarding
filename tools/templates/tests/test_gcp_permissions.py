"""permissions.json: the one list of roles the Google Cloud setup needs, and the checks that read it.

The script's --grant, its step 2, the app's step-by-step guide and docs/public/gcp/STEP-BY-STEP.md all render this
file, so a role is added or corrected once. Your own access is asked of Google (testIamPermissions), which counts
a role held through a group or inherited from a folder or the organization; someone else's can only be read from
the bindings each policy holds directly. gcloud and curl are stubbed; nothing touches Google Cloud.
"""
import json
import re
import subprocess
from pathlib import Path

from tools.templates.tests.test_gcp_setup_grant import GCLOUD, ORG, STATE, granted, plain

REPO = Path(__file__).resolve().parents[3]
MATRIX = json.loads((REPO / "tools" / "gcp-guided-setup" / "permissions.json").read_text())
HELPER = REPO / "tools" / "gcp-guided-setup" / "permissions.py"
IM_SA = "infra-manager-abstract@acme-security-logging.iam.gserviceaccount.com"


def curl_as(email, held):
    """A curl that says the token is EMAIL's and that it holds HELD (a list of permissions) everywhere."""
    return ("#!/usr/bin/env bash\necho \"$*\" >> \"$STUB/curl\"\n"
            f"case \"$*\" in *tokeninfo*) echo '{{\"email\":\"{email}\"}}' ;; "
            f"*) echo '{json.dumps({'permissions': held})}' ;; esac\n")


def listed(set_, scope):
    r = subprocess.run(["python3", str(HELPER), "roles", set_, scope], capture_output=True, text=True, check=True)
    return [l.split("\t") for l in r.stdout.splitlines()]


def test_every_row_is_complete_and_names_where_it_goes():
    assert set(MATRIX["sets"]) == {"setup", "infra-manager", "infra-manager-sa"}
    for r in MATRIX["roles"]:
        assert r["set"] in MATRIX["sets"] and r["kind"] in {"scope", "project", "billing", "service_account"}, r
        assert re.fullmatch(r"roles/[a-zA-Z.]+", r["role"]) and r["title"] and r["why"], r
        assert r["need"] in {"required", "optional"} and r["permissions"], r
        assert all(isinstance(n, int) and 1 <= n <= 10 for n in r["steps"]), r
        assert set(r.get("scopes", [])) <= {"organization", "folder", "project"}, r


def test_each_scope_has_one_viewer_role_and_the_sink_role():
    for scope in ("organization", "folder", "project"):
        roles = [r[1] for r in listed("setup", scope)]
        assert roles.count("roles/logging.configWriter") == 1
        assert ("roles/resourcemanager.folderViewer" in roles) == (scope == "folder")
        assert ("roles/resourcemanager.projectCreator" in roles) == (scope != "project")


def test_scope_words_are_filled_in():
    rows = listed("setup", "folder")
    assert any("resourcemanager.folders.setIamPolicy" in r[5] for r in rows)
    assert not any("{" in "\t".join(r) for r in rows)


def test_your_own_access_is_asked_of_google_and_every_route_counts(tmp_path):
    held = ["resourcemanager.organizations.get", "resourcemanager.folders.list", "resourcemanager.projects.list",
            "pubsub.topics.create", "pubsub.subscriptions.create", "pubsub.topics.setIamPolicy",
            "pubsub.subscriptions.setIamPolicy"]
    rc, out, calls, _ = plain(tmp_path, ["--grant", "admin@example.com", "--check"], curl=curl_as("admin@example.com", held))
    assert "testIamPermissions" in (tmp_path / "stub" / "curl").read_text()
    assert "you hold what roles/browser is needed for on the organization" in out
    assert "you hold what roles/pubsub.admin is needed for on the logging project" in out
    assert "you do not hold logging.sinks.create, logging.sinks.get, logging.sinks.update on the organization" in out
    assert (f"gcloud organizations add-iam-policy-binding {ORG} --member=user:admin@example.com "
            "--role=roles/logging.configWriter --condition=None") in out
    assert "optional: you do not hold resourcemanager.projects.create" in out
    assert granted(calls) == [] and "set-iam-policy" not in calls


def test_someone_elses_access_is_read_from_the_policies_and_says_what_that_misses(tmp_path):
    rc, out, _, _ = plain(tmp_path, ["--grant", "b@example.com", "--check"], curl=curl_as("admin@example.com", []))
    assert "does not hold roles/logging.configWriter directly" in out
    assert "gcloud policy-intelligence troubleshoot-policy iam //cloudresourcemanager.googleapis.com/organizations/" in out


def test_infra_manager_deployer_roles_include_acting_as_the_service_account(tmp_path):
    rc, out, _, _ = plain(tmp_path, ["--grant", "b@example.com", "--for", "infra-manager"], curl=curl_as("admin@example.com", []))
    roles = set(re.findall(r"^\s+\d+\)\s+(roles/[A-Za-z.]+)", out, re.M))
    assert roles == {"roles/serviceusage.serviceUsageAdmin", "roles/iam.serviceAccountAdmin", "roles/config.admin",
                     "roles/iam.serviceAccountUser"}, out
    assert (f"gcloud iam service-accounts add-iam-policy-binding {IM_SA} --project=acme-security-logging "
            "--member=user:b@example.com --role=roles/iam.serviceAccountUser --condition=None") in out
    assert "--grant b@example.com --for infra-manager" in out or "cannot set" in out


def test_infra_manager_service_account_needs_the_sink_role_at_the_scope(tmp_path):
    rc, out, _, _ = plain(tmp_path, ["--grant", f"serviceAccount:{IM_SA}", "--for", "infra-manager-sa", "--check"],
                          curl=curl_as("admin@example.com", []))
    roles = set(re.findall(r"^\s+\d+\)\s+(roles/[A-Za-z.]+)", out, re.M))
    assert {"roles/config.agent", "roles/logging.configWriter", "roles/pubsub.admin", "roles/iam.serviceAccountAdmin",
            "roles/serviceusage.serviceUsageAdmin"} <= roles, out
    assert "roles/iam.serviceAccountKeyAdmin" not in roles      # the template makes no key unless asked to


def test_for_without_grant_is_refused(tmp_path):
    rc, out, _, _ = plain(tmp_path, ["--for", "infra-manager"])
    assert rc == 2 and "go with --grant" in out


def test_step_2_checks_every_role_with_google(tmp_path):
    rc, out, _, _ = plain(tmp_path, ["--step", "2", "--check"], curl=curl_as("admin@example.com", ["logging.sinks.create"]))
    assert "Every role the setup needs, checked" in out
    assert "roles/iam.securityReviewer gives it" in out


def test_the_infra_manager_page_names_every_role_the_service_account_needs():
    doc = (REPO / "docs" / "public" / "gcp" / "DEPLOY-INFRA-MANAGER.md").read_text()
    for r in MATRIX["roles"]:
        if r["set"].startswith("infra-manager") and r["need"] == "required":
            assert r["role"] in doc, r["role"]
    assert "--for infra-manager-sa" in doc and "--for infra-manager" in doc


def test_the_grant_commands_the_app_shows_are_the_ones_the_script_prints(tmp_path):
    # The app builds each grant from permissions.json "bind"; the script from binding_cmd. They must agree.
    bind = MATRIX["bind"]
    rc, out, _, _ = plain(tmp_path, ["--grant", "b@example.com"], curl=curl_as("admin@example.com", []))
    fill = {"ORG_ID": ORG, "LOGGING_PROJECT_ID": "acme-security-logging", "MEMBER": "user:b@example.com"}
    for kind, role in [("organization", "roles/logging.configWriter"), ("project", "roles/pubsub.admin")]:
        cmd = bind[kind]
        for k, v in {**fill, "ROLE": role}.items():
            cmd = cmd.replace(k, v)
        assert cmd in out, (cmd, out)
    rc, out, _, _ = plain(tmp_path, ["--grant", "b@example.com", "--for", "infra-manager"], curl=curl_as("admin@example.com", []))
    cmd = bind["service_account"]
    for k, v in {**fill, "ROLE": "roles/iam.serviceAccountUser"}.items():
        cmd = cmd.replace(k, v)
    assert cmd in out, (cmd, out)


def test_every_page_that_lists_the_roles_agrees_with_the_matrix():
    # Four pages tell someone which roles they need; each must name every role the matrix has for its audience.
    docs = REPO / "docs" / "public" / "gcp"
    perms = (docs / "PERMISSIONS.md").read_text()
    table = perms[perms.index("## Grant exactly these roles"):perms.index("### What `--teardown` needs")]
    setup = {r["role"] for r in MATRIX["roles"] if r["set"] == "setup"}
    named = set(re.findall(r"`(roles/[A-Za-z.]+)`", table)) - {"roles/resourcemanager.organizationViewer"}   # named as NOT enough
    assert setup == named, setup ^ named
    im_page = (docs / "SETUP.md").read_text()
    im = im_page[im_page.index("### Infrastructure Manager, additionally"):]
    for r in MATRIX["roles"]:
        if r["set"].startswith("infra-manager") and r["need"] == "required":
            assert r["role"] in im, r["role"]
    walk = (REPO / "tools" / "gcp-guided-setup" / "WALKTHROUGH.md").read_text()
    assert "roles/logging.configWriter" in walk and "Security Admin" in walk
