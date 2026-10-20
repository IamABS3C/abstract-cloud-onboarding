"""abstract-gcp-setup.sh --remove: a dry run unless --confirm, and it deletes only what it created.

gcloud and curl are stubbed: they log every call and answer the few reads the clean-up makes.
"""
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh"

GCLOUD = r"""#!/usr/bin/env bash
echo "$*" >> "$STUB_LOG/gcloud"
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo ya29.LIVE-TOKEN ;;
  *" delete "*) if [ -n "${STUB_GONE:-}" ]; then echo "ERROR: NOT_FOUND" >&2; exit 1; fi ;;
  *" describe "*) exit 0 ;;
  *"subscriptions list"*) echo abstract-probe-1700000000 ;;
esac
exit 0
"""
CURL = r"""#!/usr/bin/env bash
echo "$*" >> "$STUB_LOG/curl"
code=""; case "$*" in *"%{http_code}"*) code=$'\n200' ;; esac   # like curl -w '\n%{http_code}'
case "$*" in
  *"-X DELETE"*) printf '{}%s' "$code"; exit 0 ;;
  *alertPolicies*) printf '%s%s' '{"alertPolicies":[{"name":"projects/p/alertPolicies/1","displayName":"Abstract log pipeline: feed dark"},{"name":"projects/p/alertPolicies/2","displayName":"Someone else"},{"name":"projects/p/alertPolicies/3","displayName":"Abstract log pipeline: from Terraform"}]}' "$code" ;;
  *notificationChannels*) printf '%s%s' '{"notificationChannels":[{"name":"projects/p/notificationChannels/9","displayName":"Abstract log pipeline"}]}' "$code" ;;
esac
"""
STATE = """LOG_PROJECT=p
SCOPE=organization
SCOPE_ID=123
SINK=abstract-org-audit-sink
TOPIC=abstract-audit-logs
SUB=abstract-audit-logs-sub
SA=abstract-pubsub-reader
SINK_CREATED_AT=0
TOPIC_CREATED=1
SUB_CREATED=1
SA_CREATED=0
WS_SA_CREATED=0
DATA_ACCESS=yes
ALERT_POLICIES=projects/p/alertPolicies/1
ALERT_CHANNELS=projects/p/notificationChannels/9
"""


@pytest.fixture
def stubbed(tmp_path):
    bin_dir, logs = tmp_path / "bin", tmp_path / "logs"
    bin_dir.mkdir(); logs.mkdir()
    for name, body in (("gcloud", GCLOUD), ("curl", CURL)):
        (bin_dir / name).write_text(body); (bin_dir / name).chmod(0o755)
    state = tmp_path / "state.env"
    state.write_text(STATE)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "STUB_LOG": str(logs),
           "ABSTRACT_GCP_STATE": str(state), "HOME": str(tmp_path), "ABSTRACT_KEY_DIR": str(tmp_path / "keys")}

    def run(*args, **extra):
        r = subprocess.run(["bash", str(SCRIPT), *args], env={**env, **extra}, capture_output=True, text=True, timeout=60)
        r.stdout = re.sub(r"\x1b\[[0-9;]*m", "", r.stdout)   # the script colours its output
        read = lambda n: (logs / n).read_text() if (logs / n).exists() else ""
        return r, read("gcloud"), read("curl")
    return run, state


def test_dry_run_lists_and_deletes_nothing(stubbed):
    run, _ = stubbed
    r, gcloud, curl = run("--remove")
    out = r.stdout
    assert "delete" not in gcloud and "DELETE" not in curl
    assert "would remove subscription abstract-audit-logs-sub" in out
    assert "would remove topic abstract-audit-logs" in out
    assert "would remove probe subscription abstract-probe-1700000000" in out
    assert "would remove alert policy projects/p/alertPolicies/1" in out
    assert "alertPolicies/2" not in out                       # someone else's alert is never touched
    assert "log sink abstract-org-audit-sink: it existed before this setup" in out
    assert "service account abstract-pubsub-reader was not recorded as created here" in out
    assert "Data Access audit settings may have been changed in step 6" in out   # no DA_CHANGED: an older answers file
    assert "this script never deletes it" in out
    assert "Nothing was removed" in out


def test_confirm_removes_only_what_it_created(stubbed):
    run, state = stubbed
    r, gcloud, curl = run("--remove", "--confirm")
    assert "pubsub subscriptions delete abstract-audit-logs-sub" in gcloud
    assert "pubsub topics delete abstract-audit-logs" in gcloud
    assert "pubsub subscriptions delete abstract-probe-1700000000" in gcloud
    assert "logging sinks delete" not in gcloud               # the sink existed before
    assert "service-accounts delete" not in gcloud            # not recorded as ours
    assert "projects delete" not in gcloud                    # never the logging project
    assert "-X DELETE" in curl and "alertPolicies/1" in curl and "alertPolicies/2" not in curl
    assert not state.exists()                                 # answers moved aside
    r2, *_ = run("--remove")
    assert "No saved answers" in r2.stdout and "--project" in r2.stdout


def test_confirm_alone_is_refused(stubbed):
    run, _ = stubbed
    r, gcloud, _ = run("--confirm")
    assert r.returncode == 2 and "--confirm only goes with --remove" in r.stdout
    assert "delete" not in gcloud


def test_a_sink_this_setup_created_is_removed(stubbed):
    run, state = stubbed
    state.write_text(STATE.replace("SINK_CREATED_AT=0", "SINK_CREATED_AT=1700000000"))
    _, gcloud, _ = run("--remove", "--confirm")
    assert "logging sinks delete abstract-org-audit-sink --organization=123 --quiet" in gcloud


def test_the_dry_run_never_prints_the_access_token(stubbed):
    run, _ = stubbed
    r, *_ = run("--remove")
    assert "ya29" not in r.stdout and "Bearer" not in r.stdout
    assert "would remove alert email channel projects/p/notificationChannels/9" in r.stdout


def test_only_recorded_alerts_are_removed(stubbed):
    run, _ = stubbed
    _, _, curl = run("--remove", "--confirm")
    assert "alertPolicies/1" in curl and "alertPolicies/3" not in curl   # 3 matches the name but was not made here


def test_without_saved_answers_it_never_reports_nothing_to_remove(stubbed):
    run, state = stubbed
    state.unlink()
    r, gcloud, _ = run("--remove")
    assert "nothing this script created" not in r.stdout
    assert "No saved answers" in r.stdout and "--project" in r.stdout and r.returncode != 0
    r, gcloud, _ = run("--remove", "--confirm", "--project", "p")
    assert "delete" not in gcloud                                     # found by name is not proof it is ours
    assert "found, not recorded" in r.stdout and "abstract-audit-logs-sub" in r.stdout


def test_a_retry_after_a_partial_clean_up_finishes(stubbed):
    run, state = stubbed
    r, *_ = run("--remove", "--confirm", STUB_GONE="1")
    assert not state.exists(), r.stdout                              # already gone counts as removed


def test_a_lookup_it_is_not_allowed_to_make_is_never_reported_as_absent(stubbed, tmp_path):
    # Measured 2026-10-07: without access to the project, every describe failed, and the listing
    # read as "nothing here" while the topic and subscription existed. A denied read is a stop.
    run, state = stubbed
    state.unlink()
    gcloud = tmp_path / "bin" / "gcloud"
    gcloud.write_text(r"""#!/usr/bin/env bash
echo "$*" >> "$STUB_LOG/gcloud"
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo ya29.LIVE-TOKEN ;;
  *describe*|*" list "*) echo "ERROR: (gcloud) does not have permission to access projects instance [p]: PERMISSION_DENIED" >&2; exit 1 ;;
esac
exit 0
""")
    r, *_ = run("--remove", "--project", "p")
    assert "could not check subscription abstract-audit-logs-sub" in r.stdout
    assert "could not check topic abstract-audit-logs" in r.stdout
    assert r.returncode != 0


def test_a_resource_that_is_not_there_is_simply_not_listed(stubbed, tmp_path):
    run, state = stubbed
    state.unlink()
    gcloud = tmp_path / "bin" / "gcloud"
    gcloud.write_text(r"""#!/usr/bin/env bash
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo ya29.LIVE-TOKEN ;;
  *describe*) echo "ERROR: (gcloud) NOT_FOUND: Resource not found" >&2; exit 1 ;;
esac
exit 0
""")
    r, *_ = run("--remove", "--project", "p")
    assert "could not check" not in r.stdout
    for what in ("subscription abstract-audit-logs-sub", "topic abstract-audit-logs", "service account"):
        assert f"found, not recorded: {what}" not in r.stdout, what


def test_an_error_that_could_mean_absent_or_denied_is_not_absent(stubbed, tmp_path):
    run, state = stubbed
    state.unlink()
    (tmp_path / "bin" / "gcloud").write_text(r"""#!/usr/bin/env bash
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo ya29.LIVE-TOKEN ;;
  *describe*) echo "ERROR: PERMISSION_DENIED: project p does not exist or you do not have access (NOT_FOUND)" >&2; exit 1 ;;
esac
exit 0
""")
    r, *_ = run("--remove", "--project", "p")
    assert "could not check subscription abstract-audit-logs-sub" in r.stdout and r.returncode != 0


def test_a_listing_it_cannot_make_is_not_an_empty_list(stubbed, tmp_path):
    run, state = stubbed
    state.unlink()
    (tmp_path / "bin" / "gcloud").write_text(r"""#!/usr/bin/env bash
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo ya29.LIVE-TOKEN ;;
  *describe*) echo "ERROR: NOT_FOUND: Resource not found" >&2; exit 1 ;;
  *"subscriptions list"*) echo "ERROR: PERMISSION_DENIED" >&2; exit 1 ;;
esac
exit 0
""")
    (tmp_path / "bin" / "curl").write_text(r"""#!/usr/bin/env bash
case "$*" in *"-w"*) printf '{"error":{"code":403}}\n403' ;; *) echo '{"error":{"code":403}}' ;; esac
""")
    r, *_ = run("--remove", "--project", "p")
    assert "could not list probe subscriptions" in r.stdout
    assert "could not list alert policies" in r.stdout
    assert r.returncode != 0


# ── Step 10: the keys leave the temporary Cloud Shell session, then are deleted ──────────────────
def _keys(tmp_path, *names):
    # Fakes: the account each key belongs to and its id, never a private key.
    keys = tmp_path / "keys"
    keys.mkdir(exist_ok=True)
    for n in names:
        sa = "abstract-workspace-reader" if "workspace" in n else "abstract-pubsub-reader"
        (keys / n).write_text(f'{{"client_email": "{sa}@p.iam.gserviceaccount.com", "private_key_id": "k1"}}')
    return keys


def test_connect_step_downloads_the_key_and_says_to_delete_it(stubbed, tmp_path):
    run, state = stubbed
    keys = _keys(tmp_path, "abstract-pubsub-key.json")
    r, gcloud, _ = run("--step", "10", CLOUD_SHELL="true")
    out = r.stdout
    assert "GCP Pub/Sub Source" in out                                   # the console's real tile name
    assert f"cloudshell download {keys}/abstract-pubsub-key.json" in out
    assert f"cloudshell download {state}" in out                         # the answers file, wherever it is
    assert f"rm -f {keys}/abstract-pubsub-key.json" in out
    assert "abstract-workspace-key.json" not in out                      # no Workspace, no Workspace key
    assert "Google Workspace Audit Log Integration" not in out
    assert "delete" not in gcloud                                        # it prints; it changes nothing


def test_connect_step_downloads_the_workspace_key_when_workspace_is_on(stubbed, tmp_path):
    run, state = stubbed
    state.write_text(STATE + "WORKSPACE=yes\nWS_ADMIN=admin@example.com\n")
    keys = _keys(tmp_path, "abstract-pubsub-key.json", "abstract-workspace-key.json")
    r, *_ = run("--step", "10", CLOUD_SHELL="true")
    out = r.stdout
    assert "Google Workspace Audit Log Integration" in out and "admin@example.com" in out
    assert f"cloudshell download {keys}/abstract-workspace-key.json" in out
    assert f"rm -f {keys}/abstract-pubsub-key.json {keys}/abstract-workspace-key.json" in out


def test_connect_step_says_when_a_key_is_missing(stubbed, tmp_path):
    run, _ = stubbed
    r, *_ = run("--step", "10", CLOUD_SHELL="true")
    assert "cloudshell download" in r.stdout                              # the answers file still is
    assert "no key for abstract-pubsub-reader@p.iam.gserviceaccount.com" in r.stdout and "Step 5 makes one" in r.stdout


# ── Step 3: the key policy is checked before step 4 builds anything ─────────────────────────────
def test_the_logging_project_step_checks_the_key_policy_before_the_pipeline(stubbed, tmp_path):
    run, _ = stubbed
    (tmp_path / "bin" / "gcloud").write_text(r"""#!/usr/bin/env bash
echo "$*" >> "$STUB_LOG/gcloud"
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo ya29.LIVE-TOKEN ;;
  *"projects describe"*) echo ACTIVE ;;
  *"billing projects describe"*) echo True ;;
  *"services list"*) printf '%s\n' pubsub.googleapis.com logging.googleapis.com iam.googleapis.com cloudresourcemanager.googleapis.com ;;
  *"org-policies describe iam.disableServiceAccountKeyCreation"*) echo True ;;
esac
exit 0
""")
    (tmp_path / "bin" / "curl").write_text(r"""#!/usr/bin/env bash
echo '{"permissions":["pubsub.topics.create","pubsub.subscriptions.create","pubsub.topics.setIamPolicy","iam.serviceAccounts.create","iam.serviceAccountKeys.create","serviceusage.services.enable"]}'
""")
    r, gcloud, _ = run("--step", "3")
    assert "iam.disableServiceAccountKeyCreation is enforced on p" in r.stdout
    assert "build the pipeline in p" in r.stdout
    assert r.returncode != 0                                               # a blocked key is a failure now, not at step 5
    assert "create" not in gcloud.replace("subscriptions.create", "")      # read-only: nothing was made


def test_connect_step_after_the_key_was_uploaded_and_deleted_asks_for_nothing(stubbed, tmp_path):
    # The guide says to delete the key once Abstract has it, then re-check with --check. That
    # re-check must not tell anyone to make a second live key.
    run, _ = stubbed
    (tmp_path / "bin" / "gcloud").write_text(r"""#!/usr/bin/env bash
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo ya29.LIVE-TOKEN ;;
  *"keys list"*) printf 'abc123\t2026-10-01T00:00:00Z\n' ;;
esac
exit 0
""")
    r, *_ = run("--step", "10")
    assert "no key for" not in r.stdout and "makes one" not in r.stdout
    assert "If Abstract already has it, nothing to do" in r.stdout


def test_a_key_policy_it_cannot_read_is_not_reported_as_allowed(stubbed, tmp_path):
    run, _ = stubbed
    (tmp_path / "bin" / "gcloud").write_text(r"""#!/usr/bin/env bash
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo ya29.LIVE-TOKEN ;;
  *"projects describe"*) echo ACTIVE ;;
  *"billing projects describe"*) echo True ;;
  *"services list"*) printf '%s\n' pubsub.googleapis.com logging.googleapis.com iam.googleapis.com cloudresourcemanager.googleapis.com ;;
  *"org-policies describe"*) echo "ERROR: PERMISSION_DENIED" >&2; exit 1 ;;
esac
exit 0
""")
    r, *_ = run("--step", "3")
    assert "service-account keys are allowed" not in r.stdout
    assert "could not read the org policy iam.disableServiceAccountKeyCreation" in r.stdout


def test_no_terminal_means_defaults_and_no_not_an_unbound_variable(stubbed):
    # CI has no /dev/tty: a failed read once aborted the script with "a: unbound variable".
    run, _ = stubbed
    r, *_ = run("--step", "3")
    assert "unbound variable" not in r.stderr


# ── PR #47 review ────────────────────────────────────────────────────────────────────────────────
def test_a_key_lost_before_the_upload_has_a_way_on(stubbed, tmp_path):
    # Google keeps only a key's public half, so a lost file cannot be downloaded again.
    run, _ = stubbed
    (tmp_path / "bin" / "gcloud").write_text(r"""#!/usr/bin/env bash
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo ya29.LIVE-TOKEN ;;
  *"keys list"*) printf 'abc123\t2026-10-01T00:00:00Z\n' ;;
esac
exit 0
""")
    r, *_ = run("--step", "10")
    assert "--step 5 (answer y to a new key)" in r.stdout


def test_with_no_recorded_key_step_10_offers_no_key_for_deletion(stubbed, tmp_path):
    # Review F3 (evidence 03): with the file gone, step 10 printed `keys delete` for every key, the one Abstract
    # signs in with included. Without a record of which key that is, nothing is offered for deletion.
    run, _ = stubbed
    (tmp_path / "bin" / "gcloud").write_text(r"""#!/usr/bin/env bash
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo ya29.LIVE-TOKEN ;;
  *"keys list"*) printf 'abc123\t2026-10-01T00:00:00Z\n' ;;
esac
exit 0
""")
    r, *_ = run("--step", "10")
    assert "keys delete" not in r.stdout and "private_key_id" in r.stdout


def test_with_two_keys_the_recorded_one_is_never_offered_for_deletion(stubbed, tmp_path):
    run, state = stubbed
    state.write_text(STATE + "KEY_ID=live1\n")
    (tmp_path / "bin" / "gcloud").write_text(r"""#!/usr/bin/env bash
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo ya29.LIVE-TOKEN ;;
  *"keys list"*) printf 'lost0\t2026-09-01T00:00:00Z\nlive1\t2026-10-01T00:00:00Z\n' ;;
esac
exit 0
""")
    r, *_ = run("--step", "10")
    assert "keys delete live1" not in r.stdout
    assert "gcloud iam service-accounts keys delete lost0 --iam-account=abstract-pubsub-reader@p.iam.gserviceaccount.com" in r.stdout


SINK_GCLOUD = r"""#!/usr/bin/env bash
echo "$*" >> "$STUB_LOG/gcloud"
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo ya29.LIVE-TOKEN ;;
  *"pubsub topics describe"*|*"pubsub subscriptions describe"*) exit 0 ;;
  *"logging sinks describe"*) exit 1 ;;
  *"logging sinks list"*) %s ;;
esac
exit 0
"""


def _scoped(stubbed, tmp_path, listing):
    run, state = stubbed
    state.write_text(STATE.replace("SCOPE=organization\nSCOPE_ID=123", "SCOPE=folder\nSCOPE_ID=456"))
    (tmp_path / "bin" / "gcloud").write_text(SINK_GCLOUD % listing)
    return run("--step", "4")


def test_a_folder_sink_that_already_exports_audit_logs_is_named_before_another_is_added(stubbed, tmp_path):
    # JSON since 2026-10-18: a value() listing split multi-line filters into fake sinks (test_gcp_setup_live_fixes).
    sinks = [{"name": "siem-feed", "destination": "pubsub.googleapis.com/projects/x/topics/siem",
              "filter": 'logName:"cloudaudit.googleapis.com%2Factivity"'},
             {"name": "dns-only", "destination": "storage.googleapis.com/b", "filter": 'logName:"dns_queries"'},
             {"name": "_Default", "destination": "logging.googleapis.com/x", "filter": ""}]
    (tmp_path / "sinks.json").write_text(json.dumps(sinks))
    listing = f"cat {tmp_path / 'sinks.json'}"
    r, gcloud, _ = _scoped(stubbed, tmp_path, listing)
    assert "logging sinks list --folder=456" in gcloud
    assert "sink siem-feed at the folder already exports audit logs" in r.stdout
    assert "dns-only" not in r.stdout and "_Default" not in r.stdout
    assert "sinks create" not in gcloud                          # no terminal: nothing was approved


def test_a_sink_listing_it_cannot_make_is_not_none(stubbed, tmp_path):
    r, *_ = _scoped(stubbed, tmp_path, 'echo "ERROR: PERMISSION_DENIED" >&2; exit 1')
    assert "could not list the sinks already at the folder" in r.stdout
    assert "no other sink" not in r.stdout


# Round 2 m3 ── the clean-up hint is offered only for something it would remove, and by-hand items are not forgotten


def test_with_nothing_marked_would_remove_no_confirm_hint_is_printed(stubbed, tmp_path):
    run, state = stubbed
    (tmp_path / "bin" / "gcloud").write_text(GCLOUD.replace("echo abstract-probe-1700000000", ":"))
    state.write_text(STATE.replace("TOPIC_CREATED=1", "TOPIC_CREATED=0").replace("SUB_CREATED=1", "SUB_CREATED=0")
                     .replace("ALERT_POLICIES=projects/p/alertPolicies/1", "ALERT_POLICIES=")
                     .replace("ALERT_CHANNELS=projects/p/notificationChannels/9", "ALERT_CHANNELS="))
    r, *_ = run("--remove")
    assert not [l for l in r.stdout.splitlines() if l.strip().startswith("would remove")], r.stdout
    assert "--remove --confirm" not in r.stdout
    assert "Nothing is marked 'would remove'" in r.stdout and "by hand" in r.stdout


def test_a_confirmed_clean_up_with_by_hand_items_never_says_nothing_is_left(stubbed):
    run, state = stubbed
    r, *_ = run("--remove", "--confirm")
    assert "running --remove again lists nothing" not in r.stdout
    assert "still in place" in r.stdout and "--state" in r.stdout


# Round 2 n1 ── the Workspace tutorial runs steps 1, 3, 7 and 10 only: step 10 must not invent a Pub/Sub pipeline

def test_a_workspace_only_step_10_names_only_the_workspace_integration(stubbed, tmp_path):
    run, state = stubbed
    (tmp_path / "bin" / "gcloud").write_text(GCLOUD.replace(
        'case "$*" in', 'case "$*" in\n  *"subscriptions describe"*) echo "ERROR: NOT_FOUND: Resource not found" >&2; exit 1 ;;', 1))
    state.write_text("LOG_PROJECT=p\nSCOPE=organization\nSCOPE_ID=123\nWORKSPACE=yes\nWS_ADMIN=admin@example.com\n"
                     "WS_SA_CREATED=1\nWS_KEY_ID=k1\nSUB_CREATED=0\nTOPIC_CREATED=0\nSA_CREATED=0\n")
    keys = _keys(tmp_path, "abstract-workspace-key.json")
    r, *_ = run("--step", "10", CLOUD_SHELL="true")
    out = r.stdout
    assert "Google Workspace Audit Log Integration" in out
    assert "add the GCP Pub/Sub Source" not in out and "abstract-pubsub-key.json" not in out, out
    assert "could not list the keys of abstract-pubsub-reader" not in out
    assert "no Pub/Sub pipeline in this setup" in out
    assert f"rm -f {keys}/abstract-workspace-key.json" in out
    assert "Workspace audit reports" in out and "read the subscription" not in out


def test_the_hand_off_line_says_what_each_key_exposes(stubbed, tmp_path):
    run, state = stubbed
    state.write_text(STATE + "WORKSPACE=yes\nWS_ADMIN=admin@example.com\n")
    _keys(tmp_path, "abstract-pubsub-key.json", "abstract-workspace-key.json")
    out = run("--step", "10")[0].stdout
    assert "read the subscription" in out and "Workspace audit reports" in out


# Round 3 NM3 ── a subscription step 10 could not read is not a subscription that does not exist
NO_RECORD = ("LOG_PROJECT=p\nSCOPE=organization\nSCOPE_ID=123\nSUB=abstract-audit-logs-sub\nSA=abstract-pubsub-reader\n"
             "SUB_CREATED=0\nTOPIC_CREATED=0\nSA_CREATED=0\nWS_SA_CREATED=0\n")   # a Terraform-built pipeline, key uploaded


def _describe(tmp_path, error):
    (tmp_path / "bin" / "gcloud").write_text(GCLOUD.replace(
        'case "$*" in', f'case "$*" in\n  *"subscriptions describe"*) echo "{error}" >&2; exit 1 ;;', 1))


def test_step_10_says_when_it_could_not_check_the_subscription_and_still_names_the_source(stubbed, tmp_path):
    run, state = stubbed
    _describe(tmp_path, "ERROR: (gcloud.pubsub.subscriptions.describe) PERMISSION_DENIED: User not authorized")
    state.write_text(NO_RECORD)
    out = run("--step", "10")[0].stdout
    assert "no Pub/Sub pipeline in this setup" not in out, out
    line = next(l for l in out.splitlines() if "could not check whether subscription abstract-audit-logs-sub" in l)
    assert line.lstrip().startswith("!") and "PERMISSION_DENIED" in line, line
    assert "add the GCP Pub/Sub Source" in out


def test_step_10_with_no_pipeline_and_no_workspace_prints_no_empty_key_lines(stubbed, tmp_path):
    run, state = stubbed
    _describe(tmp_path, "ERROR: NOT_FOUND: Resource not found (resource=abstract-audit-logs-sub).")
    state.write_text(NO_RECORD)
    out = run("--step", "10")[0].stdout
    assert "no Pub/Sub pipeline in this setup" in out
    assert "The key files" not in out and "Download the key files" not in out
    assert not re.search(r"rm -f\s*(''|$)", out, re.M), out
    assert "could not check whether" not in out
