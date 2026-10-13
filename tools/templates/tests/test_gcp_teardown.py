"""abstract-gcp-setup.sh --teardown: a full reset to start from scratch. A dry run unless --teardown --confirm.

It finds, across the organization, what this setup and the templates make (sinks, topics and every subscription
on them, the reader service accounts, the "Abstract log pipeline" alerts), deletes it in the order that stops
routing first, and lists by hand what it never deletes (projects, Terraform state). Data Access audit settings and
the --grant bindings change only with their own flags. The script runs from a copy in a temporary tree, so the
Terraform state it reads is the test's own, never this checkout's. gcloud and curl are stubbed and share one call
log, so the order of deletes can be read; nothing touches Google Cloud.
"""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from tools.templates.tests.test_gcp_setup_prompts import run as tty_run

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "tools" / "gcp-guided-setup"
ORG = "123456789012"
FOLDER = "456789012345"

GCLOUD = r"""#!/usr/bin/env bash
echo "gcloud $*" >> "$STUB/calls"
printf '%s\0' "$@" > "$STUB/argv-$(wc -l < "$STUB/calls" | tr -d ' ')"     # the words as received, one call each
case "$*" in
  "config get-value account") echo admin@example.com ;;
  "auth print-access-token") echo ya29.LIVE-TOKEN ;;
  "organizations list"*) cat "$STUB/orgs" ;;
  "logging sinks list --organization=ORG"*) [[ -f "$STUB/evil-sink" ]] && printf '%s\tpubsub.googleapis.com/projects/acme-logging/topics/abstract-audit-logs\n' "$(cat "$STUB/evil-sink")"
                                          printf 'abstract-org-audit-sink\tpubsub.googleapis.com/projects/acme-logging/topics/abstract-audit-logs\nsiem-export\tstorage.googleapis.com/siem-bucket\n_Default\tlogging.googleapis.com/projects/x/locations/global/buckets/_Default\n' ;;
  "logging sinks list --folder=FOLDER"*) printf 'team-audit-export\tpubsub.googleapis.com/projects/acme-logging/topics/abstract-audit-logs\n' ;;
  "logging sinks list --project="*) : ;;
  "resource-manager folders list --organization=ORG"*) [[ -f "$STUB/folders-denied" ]] && { echo "ERROR: (gcloud.resource-manager.folders.list) PERMISSION_DENIED: denied" >&2; exit 1; }; echo FOLDER ;;
  "resource-manager folders list"*) : ;;
  "projects list --filter=parent.type=organization AND parent.id=ORG"*) echo acme-logging ;;
  "projects list --filter=parent.type=folder AND parent.id=FOLDER"*) printf 'acme-app\t333333333333\nacme-sec\t222222222222\n' ;;
  "pubsub topics list --project=acme-logging"*) [[ -f "$STUB/topics-denied" ]] && { echo "ERROR: (gcloud.pubsub.topics.list) PERMISSION_DENIED: User not authorized to perform this action." >&2; exit 1; }
                                               printf 'abstract-audit-logs\nabstract-asset-changes\nother-topic\n' ;;
  "pubsub topics list --project=acme-sec"*) printf 'abstract-audit-logs-scc\nabstract-gcs-notifications\nunrelated\n' ;;
  "pubsub topics list --project=acme-app"*) echo "ERROR: (gcloud.pubsub.topics.list) PERMISSION_DENIED: Cloud Pub/Sub API has not been used in project acme-app before or it is disabled. reason: SERVICE_DISABLED" >&2; exit 1 ;;
  "pubsub topics list-subscriptions abstract-audit-logs-scc"*) echo '["projects/acme-sec/subscriptions/abstract-audit-logs-sub-scc"]' ;;
  "pubsub topics list-subscriptions abstract-audit-logs"*) echo '["projects/acme-logging/subscriptions/abstract-audit-logs-sub", "projects/acme-logging/subscriptions/abstract-probe-sub-1700000000"]' ;;
  "pubsub topics list-subscriptions abstract-asset-changes"*) echo '["projects/acme-other/subscriptions/abstract-asset-changes-sub"]' ;;
  "pubsub topics list-subscriptions"*) echo '[]' ;;
  "iam service-accounts list --project=acme-logging"*) printf 'abstract-pubsub-reader@acme-logging.iam.gserviceaccount.com\n123456-compute@developer.gserviceaccount.com\n' ;;
  "iam service-accounts list --project=acme-sec"*) [[ -f "$STUB/sa-denied" ]] && { echo "ERROR: (gcloud.iam.service-accounts.list) PERMISSION_DENIED: Permission 'iam.serviceAccounts.list' denied" >&2; exit 1; }
                                                 printf 'abstract-gcs-reader@acme-sec.iam.gserviceaccount.com\nabstract-builder@acme-sec.iam.gserviceaccount.com\n' ;;
  "iam service-accounts list --project=acme-app"*) echo "ERROR: (gcloud.iam.service-accounts.list) PERMISSION_DENIED: Identity and Access Management (IAM) API has not been used in project 42 before or it is disabled. reason: SERVICE_DISABLED" >&2; exit 1 ;;
  "scc notifications list --organization=ORG --location=global"*) [[ -f "$STUB/scc-denied" ]] && { echo "ERROR: (gcloud.scc.notifications.list) PERMISSION_DENIED: The caller does not have permission" >&2; exit 1; }
    echo '[{"name": "organizations/ORG/locations/global/notificationConfigs/abstract-findings", "pubsubTopic": "projects/222222222222/topics/abstract-audit-logs-scc"}, {"name": "organizations/ORG/locations/global/notificationConfigs/team-config", "pubsubTopic": "projects/acme-other/topics/team"}]' ;;
  "asset feeds list --organization=ORG"*) [[ -f "$STUB/feeds-denied" ]] && { echo "ERROR: (gcloud.asset.feeds.list) PERMISSION_DENIED: The caller does not have permission" >&2; exit 1; }
    echo '{"feeds": [{"name": "organizations/ORG/feeds/abstract-asset-feed", "feedOutputConfig": {"pubsubDestination": {"topic": "projects/acme-logging/topics/abstract-asset-changes"}}}, {"name": "organizations/ORG/feeds/team-feed", "feedOutputConfig": {"pubsubDestination": {"topic": "projects/acme-other/topics/team"}}}]}' ;;
esac
exit 0
""".replace("ORG", ORG).replace("FOLDER", FOLDER)

POLICY = {"etag": "BwXetag", "auditConfigs": [
    {"service": "storage.googleapis.com", "auditLogConfigs": [{"logType": "ADMIN_READ"}, {"logType": "DATA_WRITE"},
                                                             {"logType": "DATA_READ", "exemptedMembers": ["user:x@example.com"]}]},
    {"service": "bigquery.googleapis.com", "auditLogConfigs": [{"logType": "DATA_WRITE"}]},
    {"service": "secretmanager.googleapis.com", "auditLogConfigs": [{"logType": "ADMIN_READ"}]}]}

CURL = r"""#!/usr/bin/env bash
echo "curl $*" >> "$STUB/calls"
code=""; case "$*" in *"%{http_code}"*) code=$'\n200' ;; esac
case "$*" in
  *":getIamPolicy"*) printf '%s%s' "$(cat "$STUB/policy")" "$code" ;;
  *":setIamPolicy"*) for a in "$@"; do case "$a" in \{*) printf '%s' "$a" > "$STUB/set-body" ;; esac; done
                     printf '{"etag":"new"}%s' "$code" ;;
  *"-X DELETE"*) printf '{}%s' "$code" ;;
  *projects/acme-sec/alertPolicies*|*projects/acme-sec/notificationChannels*) printf '{}%s' "$code" ;;
  *alertPolicies*) printf '%s%s' '{"alertPolicies":[{"name":"projects/acme-logging/alertPolicies/7","displayName":"Abstract log pipeline: no messages"},{"name":"projects/acme-logging/alertPolicies/8","displayName":"Someone else"}]}' "$code" ;;
  *notificationChannels*) printf '%s%s' '{"notificationChannels":[{"name":"projects/acme-logging/notificationChannels/9","displayName":"Abstract log pipeline"}]}' "$code" ;;
esac
"""

TFSTATE = {"version": 4, "resources": [
    {"module": "module.log_export", "mode": "managed", "type": "google_pubsub_topic", "name": "abstract", "instances": [{}]},
    {"module": "module.log_export", "mode": "managed", "type": "google_logging_organization_sink", "name": "abstract",
     "instances": [{"index_key": 0}]},
    {"module": "module.log_export", "mode": "data", "type": "google_project", "name": "log", "instances": [{}]}]}


def tree(tmp_path):
    """A copy of the scripts in a temporary repository, with Terraform state of the test's own."""
    root = tmp_path / "repo"
    dst = root / "tools" / "gcp-guided-setup"
    dst.mkdir(parents=True, exist_ok=True)
    for f in ("abstract-gcp-setup.sh", "gcloud-identity.sh", "brand.py", "sink_routes.py"):
        shutil.copy(SRC / f, dst / f)
    org = root / "templates" / "gcp" / "gcp-source-audit-logs-organization"
    org.mkdir(parents=True, exist_ok=True)
    (org / "terraform.tfstate").write_text(json.dumps(TFSTATE))
    remote = root / "templates" / "gcp" / "gcp-foundation-data-access-audit-logs"
    (remote / ".terraform").mkdir(parents=True, exist_ok=True)
    (remote / "backend.tf").write_text('terraform {\n  backend "gcs" {}\n}\n')
    (root / "templates" / "gcp" / "gcp-archive-log-bucket").mkdir(parents=True, exist_ok=True)   # never applied
    return dst / "abstract-gcp-setup.sh"


def _stub(tmp_path, orgs=f"{ORG}\n", folders_denied=False, policy=POLICY, deny=()):
    """deny: names of listings the stub refuses (each a file the stubs look for), e.g. "topics-denied"."""
    stub = tmp_path / "stub"
    stub.mkdir(exist_ok=True)
    (stub / "orgs").write_text(orgs)
    (stub / "policy").write_text(json.dumps(policy))
    for f in (*deny, *(("folders-denied",) if folders_denied else ())):
        (stub / f).touch()
    return stub


STATE = f"ORG_ID={ORG}\nSCOPE=organization\nSCOPE_ID={ORG}\nLOG_PROJECT=acme-logging\n"


def plain(tmp_path, *args, state=STATE, curl=CURL, **kw):
    script = tree(tmp_path)
    stub = _stub(tmp_path, **kw)
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "gcloud").write_text(GCLOUD)
    (b / "curl").write_text(curl)
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)
    st = tmp_path / "answers.env"
    if state is not None:
        st.write_text(state)
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path), "STUB": str(stub),
           "ABSTRACT_GCP_STATE": str(st), "ABSTRACT_KEY_DIR": str(tmp_path / "keys")}
    env.pop("CLOUD_SHELL", None)
    r = subprocess.run(["bash", str(script), *args], env=env, capture_output=True, text=True, timeout=120,
                       stdin=subprocess.DEVNULL, start_new_session=True)
    calls = (stub / "calls").read_text() if (stub / "calls").exists() else ""
    return r.returncode, re.sub(r"\x1b\[[0-9;]*m", "", r.stdout + r.stderr), calls, st, stub


def deletes(calls):
    return [l for l in calls.splitlines() if " delete " in l or "-X DELETE" in l or ":setIamPolicy" in l
            or "remove-iam-policy-binding" in l]


def test_the_dry_run_lists_everything_grouped_and_deletes_nothing(tmp_path):
    rc, out, calls, st, _ = plain(tmp_path, "--teardown")
    assert deletes(calls) == [], deletes(calls)
    for line in ("would remove sink abstract-org-audit-sink at the organization",
                 "would remove sink team-audit-export at the folder",
                 "would remove subscription projects/acme-logging/subscriptions/abstract-audit-logs-sub",
                 "would remove subscription projects/acme-logging/subscriptions/abstract-probe-sub-1700000000",
                 "would remove subscription projects/acme-other/subscriptions/abstract-asset-changes-sub",
                 "would remove topic abstract-audit-logs in acme-logging",
                 "would remove topic abstract-asset-changes in acme-logging",
                 "would remove service account abstract-pubsub-reader@acme-logging.iam.gserviceaccount.com",
                 "would remove alert policy projects/acme-logging/alertPolicies/7",
                 "would remove alert channel projects/acme-logging/notificationChannels/9"):
        assert line in out, (line, out)
    assert "siem-export" not in out and "_Default" not in out and "other-topic" not in out
    assert "alertPolicies/8" not in out                                # someone else's alert
    assert "deletes its keys" in out
    for heading in ("Log sinks", "Subscriptions", "Topics", "Service accounts", "Alerts", "Data Access audit settings",
                    "Terraform state", "Projects"):
        assert heading in out, heading
    assert "Nothing was deleted" in out and "--teardown --confirm" in out
    assert st.exists()


def test_projects_and_terraform_state_are_listed_by_hand_and_never_deleted(tmp_path):
    rc, out, calls, _, _ = plain(tmp_path, "--teardown", "--confirm", "--yes-i-mean-it")
    assert "gcloud projects delete acme-logging" in out and "30 days" in out
    assert "projects delete" not in calls
    assert "terraform state rm 'module.log_export.google_pubsub_topic.abstract' " \
           "'module.log_export.google_logging_organization_sink.abstract[0]'" in out
    assert "google_project" not in out.split("Terraform state", 1)[1].split("Projects", 1)[0]   # data sources are not state rm'd
    assert "prevent_destroy" in out
    assert "gcp-foundation-data-access-audit-logs" in out and "terraform state list" in out      # remote state
    assert "gcp-archive-log-bucket" not in out
    assert (tmp_path / "repo" / "templates" / "gcp" / "gcp-source-audit-logs-organization" / "terraform.tfstate").exists()


def test_confirm_deletes_in_the_order_that_stops_routing_first(tmp_path):
    rc, out, calls, st, _ = plain(tmp_path, "--teardown", "--confirm", "--yes-i-mean-it")
    d = deletes(calls)
    first = lambda s: next(i for i, l in enumerate(d) if s in l)
    assert first("logging sinks delete abstract-org-audit-sink --organization=" + ORG) < \
        first("pubsub subscriptions delete projects/acme-logging/subscriptions/abstract-audit-logs-sub") < \
        first("pubsub topics delete abstract-audit-logs --project=acme-logging") < \
        first("iam service-accounts delete abstract-pubsub-reader@acme-logging.iam.gserviceaccount.com") < \
        first("alertPolicies/7"), d
    assert "pubsub subscriptions delete projects/acme-other/subscriptions/abstract-asset-changes-sub --quiet" in calls
    assert not any("alertPolicies/8" in l for l in d)
    assert ":setIamPolicy" not in calls and "remove-iam-policy-binding" not in calls   # not without their flags
    assert "subscriptions pull" not in calls and "seek" not in calls                    # Abstract's feed is never read
    assert rc == 0 and not st.exists() and list(tmp_path.glob("answers.env.teardown-*")), out


def test_confirm_without_a_terminal_needs_the_explicit_flag(tmp_path):
    rc, out, calls, st, _ = plain(tmp_path, "--teardown", "--confirm")
    assert rc == 2 and "--yes-i-mean-it" in out
    assert deletes(calls) == [] and "sinks list" not in calls
    assert st.exists()


def test_more_than_one_organization_is_a_stop_not_a_guess(tmp_path):
    rc, out, calls, _, _ = plain(tmp_path, "--teardown", state="", orgs=f"{ORG}\n999999999999\n")
    assert rc != 0 and "--org" in out and "2 organizations" in out
    assert "sinks list" not in calls
    rc, out, calls, _, _ = plain(tmp_path, "--teardown", "--org", ORG, state="", orgs=f"{ORG}\n999999999999\n")
    assert "would remove sink abstract-org-audit-sink" in out


def test_a_listing_that_fails_is_reported_not_read_as_none(tmp_path):
    rc, out, calls, _, _ = plain(tmp_path, "--teardown", folders_denied=True)
    assert "could not list the folders under organization" in out and rc != 0
    assert "could not" not in out.split("acme-app", 1)[-1].split("\n", 1)[0]          # SERVICE_DISABLED: no topics, not an error
    assert not re.search(r"could not .*acme-app", out), out


def test_audit_settings_are_listed_and_kept_without_their_flag(tmp_path):
    rc, out, calls, _, _ = plain(tmp_path, "--teardown", "--confirm", "--yes-i-mean-it")
    assert "storage.googleapis.com (ADMIN_READ, DATA_WRITE, DATA_READ)" in out
    assert "--include-audit-settings" in out
    assert ":setIamPolicy" not in calls


# What step 6 recorded adding: only the pairs Google confirmed, as "service:logType" words.
ADDED = "DA_CHANGED=1\nDA_BACKUP=/home/a/abstract-audit-config-backup-20260101000000.json\n" \
        "DA_ADDED=storage.googleapis.com:ADMIN_READ\\ storage.googleapis.com:DATA_WRITE\n"


def test_audit_settings_remove_only_what_step_6_recorded_adding_with_etag_and_mask(tmp_path):
    rc, out, calls, st, stub = plain(tmp_path, "--teardown", "--include-audit-settings", state=STATE + ADDED)
    assert "would remove Data Access settings at the organization " + ORG in out and ":setIamPolicy" not in calls
    rc, out, calls, st, stub = plain(tmp_path, "--teardown", "--include-audit-settings", "--confirm", "--yes-i-mean-it",
                                     state=STATE + ADDED)
    body = json.loads((stub / "set-body").read_text())
    assert body["updateMask"] == "auditConfigs" and body["policy"]["etag"] == "BwXetag"
    cfgs = {c["service"]: c for c in body["policy"]["auditConfigs"]}
    # Recorded: taken off. DATA_READ and its exemption were never recorded: they stay.
    assert cfgs["storage.googleapis.com"]["auditLogConfigs"] == [{"logType": "DATA_READ", "exemptedMembers": ["user:x@example.com"]}]
    # bigquery DATA_WRITE is one of the setup's default log types on one of its default services, but step 6 did
    # not record adding it (it was on before): it stays.
    assert cfgs["bigquery.googleapis.com"] == POLICY["auditConfigs"][1]
    assert cfgs["secretmanager.googleapis.com"] == POLICY["auditConfigs"][2]
    assert len(body["policy"]["auditConfigs"]) == 3
    backups = list(tmp_path.glob("abstract-audit-config-backup-teardown-*.json"))
    assert backups and json.loads(backups[0].read_text())["etag"] == "BwXetag"
    assert "set-iam-policy" not in calls and calls.count(":setIamPolicy") == 1


def test_with_no_record_of_what_step_6_added_the_audit_settings_are_never_written(tmp_path):
    for n, state in enumerate((STATE, None, STATE + "DA_CHANGED=1\nDA_BACKUP=/home/a/abstract-audit-config-backup-x.json\n")):
        rc, out, calls, st, stub = plain(tmp_path / f"s{n}", "--teardown", "--include-audit-settings", "--confirm",
                                         "--yes-i-mean-it", state=state)
        assert ":setIamPolicy" not in calls, out[-1500:]
        assert "storage.googleapis.com (ADMIN_READ, DATA_WRITE, DATA_READ)" in out          # what is on now, listed
        assert "no record of the log types script step 6 added" in out and "get-iam-policy" in out, out[-2000:]
        assert "would remove Data Access" not in out and "will remove Data Access" not in out
    assert "/home/a/abstract-audit-config-backup-x.json" in out                        # the copy step 6 took, named


def test_a_record_for_another_organization_or_scope_changes_nothing_there(tmp_path):
    rc, out, calls, *_ = plain(tmp_path / "a", "--teardown", "--org", "999999999999", "--include-audit-settings",
                               "--confirm", "--yes-i-mean-it", state=STATE + ADDED, orgs=f"{ORG}\n999999999999\n")
    assert ":setIamPolicy" not in calls and "not 999999999999" in out, out[-1500:]
    folder = f"ORG_ID={ORG}\nSCOPE=folder\nSCOPE_ID={FOLDER}\nLOG_PROJECT=acme-logging\n" + ADDED
    rc, out, calls, *_ = plain(tmp_path / "b", "--teardown", "--include-audit-settings", "--confirm", "--yes-i-mean-it",
                               state=folder)
    sets = [l for l in calls.splitlines() if ":setIamPolicy" in l]
    assert len(sets) == 1 and f"/folders/{FOLDER}:setIamPolicy" in sets[0], sets       # where step 6 changed it, only


GRANTS = (f"GRANTS=organization:{ORG}:roles/logging.configWriter:user:a@example.com\\;"
          "project:acme-logging:roles/pubsub.admin:user:a@example.com\\;"
          "billing:0123AB-4567CD-89EF01:roles/billing.user:user:a@example.com\n")


def test_grants_are_kept_unless_asked_and_then_removed_one_binding_each(tmp_path):
    rc, out, calls, _, _ = plain(tmp_path, "--teardown", "--confirm", "--yes-i-mean-it", state=STATE + GRANTS)
    assert "remove-iam-policy-binding" not in calls and "--include-grants" in out
    rc, out, calls, _, _ = plain(tmp_path, "--teardown", "--include-grants", "--confirm", "--yes-i-mean-it", state=STATE + GRANTS)
    assert (f"gcloud organizations remove-iam-policy-binding {ORG} --member=user:a@example.com "
            "--role=roles/logging.configWriter --condition=None") in calls
    assert ("gcloud projects remove-iam-policy-binding acme-logging --member=user:a@example.com "
            "--role=roles/pubsub.admin --condition=None") in calls
    line = next(l for l in calls.splitlines() if "billing accounts remove-iam-policy-binding" in l)
    assert "--condition" not in line
    assert "set-iam-policy" not in calls


def test_a_grant_on_the_infrastructure_manager_service_account_loads_and_is_taken_back(tmp_path):
    # --grant --for infra-manager records a binding on one service account (kind service_account).
    sa = "infra-manager-abstract@acme-logging.iam.gserviceaccount.com"
    g = f"GRANTS=service_account:{sa}:roles/iam.serviceAccountUser:user:a@example.com\n"
    rc, out, calls, _, _ = plain(tmp_path, "--teardown", state=STATE + g)
    assert "did not write" not in out and f"on the service account {sa}" in out, out
    rc, out, calls, _, _ = plain(tmp_path, "--teardown", "--include-grants", "--confirm", "--yes-i-mean-it", state=STATE + g)
    assert (f"gcloud iam service-accounts remove-iam-policy-binding {sa} --project=acme-logging "
            "--member=user:a@example.com --role=roles/iam.serviceAccountUser --condition=None") in calls, calls


def test_the_dry_run_never_prints_the_access_token(tmp_path):
    rc, out, *_ = plain(tmp_path, "--teardown")
    assert "ya29" not in out and "Bearer" not in out


def test_teardown_and_remove_do_not_mix(tmp_path):
    rc, out, calls, *_ = plain(tmp_path, "--teardown", "--remove")
    assert rc == 2 and deletes(calls) == []
    rc, out, calls, *_ = plain(tmp_path, "--confirm")
    assert rc == 2 and "--confirm only goes with --remove" in out


def test_signed_out_nothing_is_listed(tmp_path):
    script = tree(tmp_path)
    _stub(tmp_path)
    b = tmp_path / "bin"
    b.mkdir()
    (b / "gcloud").write_text(GCLOUD.replace("echo ya29.LIVE-TOKEN", "exit 1"))
    (b / "curl").write_text(CURL)
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path), "STUB": str(tmp_path / "stub"),
           "ABSTRACT_GCP_STATE": str(tmp_path / "none.env")}
    r = subprocess.run(["bash", str(script), "--teardown"], env=env, capture_output=True, text=True, timeout=60,
                       stdin=subprocess.DEVNULL, start_new_session=True)
    assert r.returncode == 1 and "Nothing was listed or removed" in r.stdout
    assert "sinks list" not in (tmp_path / "stub" / "calls").read_text()


def _tty(tmp_path, typed):
    script = tree(tmp_path)
    _stub(tmp_path)
    screen, st = tty_run(tmp_path, ["--teardown", "--confirm"], [(r"Type the organization ID", typed)],
                         state=STATE, gcloud=GCLOUD, curl=CURL, script=script, timeout=120)
    return screen, st, (tmp_path / "stub" / "calls").read_text()


def test_a_wrong_organization_id_deletes_nothing(tmp_path):
    screen, st, calls = _tty(tmp_path, "999")
    assert "Nothing was deleted" in screen and deletes(calls) == [], screen[-1500:]
    assert st.exists()


def test_typing_the_organization_id_deletes(tmp_path):
    screen, st, calls = _tty(tmp_path, ORG)
    assert "logging sinks delete abstract-org-audit-sink" in calls, screen[-2000:]
    assert "removed topic abstract-audit-logs in acme-logging" in screen
    assert "<<TIMEOUT>>" not in screen


MONITORING_OFF = CURL.replace('  *alertPolicies*)', """  *alertPolicies*|*notificationChannels*) printf '%s%s' '{"error":{"code":403,"message":"Cloud Monitoring API has not been used in project acme-logging before or it is disabled.","status":"PERMISSION_DENIED","details":[{"reason":"SERVICE_DISABLED"}]}' "${code/200/403}" ;;
  *alertPoliciesX*)""")


def test_a_logging_project_without_the_monitoring_api_has_no_alerts_and_is_not_a_failure(tmp_path):
    # Script step 8 is optional and the only step that turns the Monitoring API on. Without it, listing alerts
    # answers 403 SERVICE_DISABLED (the body Google gives for an API that is off; stubbed here, not measured).
    rc, out, calls, st, stub = plain(tmp_path, "--teardown", "--confirm", "--yes-i-mean-it", curl=MONITORING_OFF)
    assert "could not list alert policies" not in out and "the Monitoring API is off there" in out, out[-1500:]
    assert rc == 0 and not st.exists(), out[-800:]


def argvs(stub):
    """Every gcloud call's words, exactly as the stub received them."""
    return [f.read_bytes().split(b"\0")[:-1] for f in sorted(stub.glob("argv-*"), key=lambda f: int(f.name[5:]))]


def test_a_resource_name_is_never_run_as_shell_and_reaches_the_delete_as_one_word(tmp_path):
    # A name holding shell syntax, as a listing could return it. Markers are absolute, under tmp_path.
    m = tmp_path / "markers"
    m.mkdir()
    name = f"abstract-x $(touch {m}/M1); touch {m}/M2 `touch {m}/M3` \"$HOME\" '*' | touch {m}/M4"
    stub = _stub(tmp_path)
    (stub / "evil-sink").write_text(name)
    rc, out, calls, st, stub = plain(tmp_path, "--teardown", "--confirm", "--yes-i-mean-it")
    assert list(m.iterdir()) == [], out[-1500:]
    sink_deletes = [a for a in argvs(stub) if a[:3] == [b"logging", b"sinks", b"delete"]]
    assert [name.encode(), f"--organization={ORG}".encode(), b"--quiet"] in [a[3:] for a in sink_deletes], sink_deletes


def test_the_script_never_reads_text_back_as_shell():
    # td_run once ran each queued delete through eval. %q quoting made that safe in every case measured, but the
    # safety rested on quoting and parsing staying in step; an argv array has nothing to keep in step.
    code = [l for l in (SRC / "abstract-gcp-setup.sh").read_text().splitlines() if not l.lstrip().startswith("#")]
    assert not [l for l in code if re.search(r"(^|[^A-Za-z_])eval\b", l.split(" #", 1)[0])], "eval is back"


def test_a_topic_listing_that_fails_is_a_failure_and_the_answers_file_stays(tmp_path):
    # td_topics ran inside $(...): its failure was counted in a subshell, and its message was captured into the
    # list instead of being shown. The teardown then reported success and moved the answers file aside.
    rc, out, calls, st, _ = plain(tmp_path, "--teardown", "--confirm", "--yes-i-mean-it", deny=("topics-denied",))
    assert "could not list the topics in acme-logging" in out, out[-2000:]
    assert rc != 0 and st.exists() and not list(tmp_path.glob("answers.env.teardown-*")), out[-1500:]
    assert "Some items could not be removed" in out
    rc, out, calls, st, _ = plain(tmp_path, "--teardown", deny=("topics-denied",))
    assert "could not list the topics in acme-logging" in out and rc != 0


def test_standalone_pipelines_are_found_without_answers_and_their_senders_go_first(tmp_path):
    # SCC findings, asset changes and bucket notifications each have their own abstract-* topic, subscription and
    # reader, and no Logging sink: with no answers file, only a topic named abstract-audit-logs was looked for.
    rc, out, calls, st, stub = plain(tmp_path, "--teardown", state=None)
    assert deletes(calls) == []
    for line in ("would remove Security Command Center notification config abstract-findings at the organization",
                 "would remove Cloud Asset feed abstract-asset-feed at the organization",
                 "would remove topic abstract-audit-logs-scc in acme-sec",
                 "would remove topic abstract-gcs-notifications in acme-sec",
                 "would remove subscription projects/acme-sec/subscriptions/abstract-audit-logs-sub-scc",
                 "would remove service account abstract-gcs-reader@acme-sec.iam.gserviceaccount.com",
                 "would remove service account abstract-pubsub-reader@acme-logging.iam.gserviceaccount.com"):
        assert line in out, (line, out[-3000:])
    for absent in ("team-config", "team-feed", "abstract-builder", "compute@", "unrelated"):
        assert absent not in out, absent
    # Bucket notifications cannot be listed across buckets cheaply: one by-hand line per topic, in the dry run too.
    gcs = [l for l in out.splitlines() if "gcloud storage buckets notifications list gs://" in l]
    assert any("projects/acme-sec/topics/abstract-gcs-notifications" in l for l in gcs), out[-3000:]
    assert len(gcs) == len(re.findall(r"would remove topic ", out)), gcs
    assert rc == 0, out[-1500:]

    rc, out, calls, st, stub = plain(tmp_path, "--teardown", "--confirm", "--yes-i-mean-it", state=None)
    words = [[w.decode() for w in a] for a in argvs(stub)]
    at = lambda pre: next(i for i, a in enumerate(words) if a[:len(pre)] == pre)
    assert words[at(["scc", "notifications", "delete"])] == ["scc", "notifications", "delete", "abstract-findings",
                                                           f"--organization={ORG}", "--location=global", "--quiet"]
    assert words[at(["asset", "feeds", "delete"])] == ["asset", "feeds", "delete", "abstract-asset-feed",
                                                     f"--organization={ORG}", "--quiet"]
    assert at(["scc", "notifications", "delete"]) < at(["pubsub", "topics", "delete", "abstract-audit-logs-scc"])
    assert at(["asset", "feeds", "delete"]) < at(["pubsub", "topics", "delete", "abstract-asset-changes"])
    assert at(["iam", "service-accounts", "delete", "abstract-gcs-reader@acme-sec.iam.gserviceaccount.com"])
    assert not any(x in " ".join(a) for a in words if "delete" in a for x in ("team-config", "team-feed", "abstract-builder"))
    assert rc == 0, out[-1500:]


def test_a_failed_discovery_listing_is_a_failure_and_keeps_the_answers_file(tmp_path):
    # A project whose service accounts cannot be listed may still hold Abstract's reader: a real failure.
    rc, out, calls, st, _ = plain(tmp_path / "sa", "--teardown", "--confirm", "--yes-i-mean-it", deny=("sa-denied",))
    assert "could not list the service accounts in acme-sec" in out and rc != 0, out[-1500:]
    assert st.exists()
    assert "could not list the service accounts in acme-app" not in out        # IAM API off there: none, not a failure


def test_a_refused_scc_or_feed_listing_is_by_hand_and_does_not_block_the_teardown(tmp_path):
    # Measured 2026-10-13 on a real org: `gcloud scc notifications list --organization` answered SERVICE_DISABLED,
    # because the Security Command Center API was off in the project gcloud bills the call to. That says nothing
    # about whether a config exists, and a config left behind only points at a topic that is gone, so it must not
    # stop the pipeline teardown from finishing: it becomes a by-hand line saying how to check.
    for n, (deny, api, cmd) in enumerate((("scc-denied", "Security Command Center", "gcloud scc notifications list --organization="),
                                          ("feeds-denied", "Cloud Asset", "gcloud asset feeds list --organization="))):
        rc, out, calls, st, _ = plain(tmp_path / f"d{n}", "--teardown", "--confirm", "--yes-i-mean-it", deny=(deny,))
        assert rc == 0, (deny, out[-1500:])
        assert "by hand" in out and api in out and cmd in out and "billing/quota_project" in out, (deny, out[-1500:])
        assert not st.exists(), deny                                            # finished: answers moved aside
