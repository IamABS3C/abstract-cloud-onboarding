"""Step 4 when the sink of this name already sends to another project: a way forward, not only a ✗.

Measured in a real Cloud Shell run (2026-10-12): the person chose a new logging project while the organization's
Terraform-built sink abstract-org-audit-sink sent to another one, and step 4 printed only
"✗ sink ... sends to <A>, not <B>". Now it names both ways on: keep the existing pipeline (start over and choose
that project), or move the sink. A sink Terraform manages gets the Terraform change, never a gcloud update the
next apply would revert. `gcloud logging sinks update` takes the destination as a POSITIONAL argument
(`gcloud logging sinks update SINK_NAME [DESTINATION]`, from its --help, SDK 588.0.0); there is no --destination.
gcloud and curl are stubbed; nothing touches Google Cloud.
"""
import os
import re
import subprocess
from pathlib import Path

from tools.templates.tests.test_gcp_setup_prompts import run as tty_run

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh"
OLD = "pubsub.googleapis.com/projects/acme-old-logging/topics/abstract-audit-logs"
NEW = "pubsub.googleapis.com/projects/acme-new-logging/topics/abstract-audit-logs"
WRITER = "serviceAccount:o123456789012-111@gcp-sa-logging.iam.gserviceaccount.com"
TF = "managed-by: abstract-cloud-templates (terraform)"
BASE = ('logName:"cloudaudit.googleapis.com%2Factivity" OR logName:"cloudaudit.googleapis.com%2Fsystem_event" '
        'OR logName:"cloudaudit.googleapis.com%2Fpolicy"')

GCLOUD = r"""#!/usr/bin/env bash
echo "$*" >> "$STUB/calls"
signed() { [[ -f "$STUB/signed-in" ]]; }
case "$*" in
  "config get-value account") echo admin@example.com ;;
  "auth print-access-token") echo token ;;
  "organizations describe"*) echo example.com ;;
  *"pubsub topics describe"*) [[ -f "$STUB/no-topic" ]] && { echo "ERROR: NOT_FOUND" >&2; exit 1; }; exit 0 ;;
  *"subscriptions describe"*"value(expirationPolicy.ttl)"*) echo "" ;;
  *"subscriptions describe"*"value(topic)"*) echo projects/acme-new-logging/topics/abstract-audit-logs ;;
  *"subscriptions describe"*) exit 0 ;;
  *"iam service-accounts describe"*) exit 0 ;;
  *"sinks describe"*"value(destination)"*) cat "$STUB/dest" ;;
  *"sinks describe"*"value(description)"*) cat "$STUB/desc" ;;
  *"sinks describe"*"value(writerIdentity)"*) echo "WRITER" ;;
  *"sinks describe"*"value(includeChildren)"*) echo True ;;
  *"sinks describe"*"value(filter)"*) cat "$STUB/filter" ;;
  *"sinks describe"*"exclusions"*) echo null ;;
  *"sinks describe"*) exit 0 ;;
  *"logging sinks update"*) printf '%s' "NEW" > "$STUB/dest" ;;
  *"topics get-iam-policy"*) if [[ -f "$STUB/granted" ]]; then echo '{"bindings":[{"role":"roles/pubsub.publisher","members":["WRITER"]}]}'; else echo '{}'; fi ;;
  *"topics add-iam-policy-binding"*) touch "$STUB/granted" ;;
esac
exit 0
""".replace("WRITER", WRITER).replace("NEW", NEW)


def _state(sink="abstract-org-audit-sink", created=0, scope="organization", extra=""):
    sid = "123456789012" if scope == "organization" else ("456789012345" if scope == "folder" else "acme-pilot")
    return (f"ORG_ID=123456789012\nSCOPE={scope}\nSCOPE_ID={sid}\nLOG_PROJECT=acme-new-logging\n"
            f"TOPIC=abstract-audit-logs\nSUB=abstract-audit-logs-sub\nSINK={sink}\nSINK_CREATED_AT={created}\n" + extra)


def _stub(tmp_path, desc="", dest=OLD, filt=BASE, topic=True):
    stub = tmp_path / "stub"
    stub.mkdir(exist_ok=True)
    (stub / "dest").write_text(dest)
    (stub / "desc").write_text(desc)
    (stub / "filter").write_text(filt)
    if not topic:
        (stub / "no-topic").touch()
    return stub


def check(tmp_path, state, **kw):
    """Step 4 in --check mode, without a terminal."""
    stub = _stub(tmp_path, **kw)
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "gcloud").write_text(GCLOUD)
    (b / "curl").write_text("#!/usr/bin/env bash\necho '{}'\n")
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)
    st = tmp_path / "answers.env"
    st.write_text(state)
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path), "STUB": str(stub)}
    env.pop("CLOUD_SHELL", None)
    r = subprocess.run(["bash", str(SCRIPT), "--state", str(st), "--step", "4", "--check"], env=env,
                       capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, start_new_session=True)
    calls = (stub / "calls").read_text() if (stub / "calls").exists() else ""
    return r.returncode, re.sub(r"\x1b\[[0-9;]*m", "", r.stdout + r.stderr), calls


def test_both_ways_on_are_named_with_the_sinks_project(tmp_path):
    rc, out, calls = check(tmp_path, _state(sink="siem-audit-export", created=1700000000))
    assert f"sink siem-audit-export sends to {OLD}, not {NEW}" in out
    assert "Keep the existing pipeline" in out and "acme-old-logging" in out and "--reset" in out
    assert "Move the sink to this project" in out
    # check mode: the command is shown, never run
    line = next(l for l in out.splitlines() if "logging sinks update" in l)
    assert f"siem-audit-export {NEW} --organization=123456789012" in line, line
    assert "--destination" not in out
    assert "sinks update" not in calls
    assert rc != 0


def test_a_sink_terraform_manages_gets_the_tfvars_change_and_never_an_update(tmp_path):
    rc, out, calls = check(tmp_path, _state(created=0), desc=TF)
    assert "sinks update" not in out and "sinks update" not in calls
    assert "templates/gcp/gcp-source-audit-logs-organization/terraform.tfvars" in out
    assert 'log_project = "acme-new-logging"' in out
    assert "terraform plan" in out and "terraform apply" in out
    assert "reverted" in out                                          # why no gcloud update is offered
    # prevent_destroy on the module's topic and subscription would refuse the plan without this first
    assert "terraform state rm 'module.log_export.google_pubsub_topic.abstract' " \
           "'module.log_export.google_pubsub_subscription.abstract'" in out
    assert "prevent_destroy" in out


def test_a_sink_with_the_template_default_name_is_treated_as_terraform(tmp_path):
    rc, out, calls = check(tmp_path, _state(created=0))
    assert "may be managed by Terraform" in out
    assert "sinks update" not in out and "sinks update" not in calls
    assert 'log_project = "acme-new-logging"' in out


def test_the_folder_scope_names_the_folder_template(tmp_path):
    rc, out, _ = check(tmp_path, _state(created=0, scope="folder"), desc=TF)
    assert "templates/gcp/gcp-source-audit-logs-folder/terraform.tfvars" in out
    assert "google_logging_folder_sink" not in out or "state rm" in out


def test_terraform_advice_imports_what_this_setup_already_made_in_the_new_project(tmp_path):
    rc, out, _ = check(tmp_path, _state(created=0), desc=TF)
    assert ("terraform import 'module.log_export.google_pubsub_topic.abstract' "
            "projects/acme-new-logging/topics/abstract-audit-logs") in out
    assert ("terraform import 'module.log_export.google_pubsub_subscription.abstract' "
            "projects/acme-new-logging/subscriptions/abstract-audit-logs-sub") in out


def test_a_mismatched_sink_changes_nothing_else_in_step_4(tmp_path):
    # The sink feeds another pipeline until it is moved: no filter edit, no publisher grant offered for it.
    rc, out, calls = check(tmp_path, _state(sink="siem-audit-export", created=1700000000))
    assert "does not yet route" not in out
    assert "the sink's identity cannot publish" not in out
    assert "add-iam-policy-binding" not in calls


def test_no_move_is_offered_while_the_topic_is_missing_here(tmp_path):
    rc, out, calls = check(tmp_path, _state(sink="siem-audit-export", created=1700000000), topic=False)
    assert "sinks update" not in out
    assert "topic abstract-audit-logs does not exist in acme-new-logging" in out


def test_a_sink_that_is_not_a_pubsub_export_is_never_moved(tmp_path):
    rc, out, calls = check(tmp_path, _state(sink="siem-audit-export", created=1700000000),
                           dest="storage.googleapis.com/acme-audit-archive")
    assert "sinks update" not in out
    assert "not a Pub/Sub topic" in out and "SINK=" in out


def _tty(tmp_path, answers, **kw):
    stub = _stub(tmp_path, **kw)
    (stub / "signed-in").touch()
    return tty_run(tmp_path, ["--step", "4"], answers, state=_state(sink="siem-audit-export", created=1700000000),
                   gcloud=GCLOUD, timeout=60)


def test_yes_moves_the_sink_then_grants_and_rechecks_the_publisher_role(tmp_path):
    screen, _ = _tty(tmp_path, [(r"Choose \[continue\]: ", ""), (r"Run it\? \[y/N\] ", "y"),
                                (r"Run it\? \[y/N\] ", "y")])
    calls = (tmp_path / "stub" / "calls").read_text()
    assert f"logging sinks update siem-audit-export {NEW} --organization=123456789012" in calls, screen[-1500:]
    assert "topics add-iam-policy-binding abstract-audit-logs --project=acme-new-logging" in calls
    assert f"sink siem-audit-export now sends to abstract-audit-logs in acme-new-logging" in screen
    assert "publisher granted to the sink identity" in screen
    # re-read after the grant, not assumed
    after = calls.split("topics add-iam-policy-binding", 1)[1]
    assert "topics get-iam-policy" in after
    assert "stops receiving" in screen                               # the old topic's readers are told
    assert "<<TIMEOUT>>" not in screen


def test_no_to_the_move_leaves_the_sink_and_stops_step_4(tmp_path):
    screen, _ = _tty(tmp_path, [(r"Choose \[continue\]: ", ""), (r"Run it\? \[y/N\] ", "n")])
    calls = (tmp_path / "stub" / "calls").read_text()
    assert "sinks update" not in calls and "add-iam-policy-binding" not in calls
    assert "<<TIMEOUT>>" not in screen
