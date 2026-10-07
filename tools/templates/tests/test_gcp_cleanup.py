"""abstract-gcp-setup.sh --remove: a dry run unless --confirm, and it deletes only what it created.

gcloud and curl are stubbed: they log every call and answer the few reads the clean-up makes.
"""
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
  *"auth print-access-token"*) echo ya29.LIVE-TOKEN ;;
  *" delete "*) if [ -n "${STUB_GONE:-}" ]; then echo "ERROR: NOT_FOUND" >&2; exit 1; fi ;;
  *" describe "*) exit 0 ;;
  *"subscriptions list"*) echo abstract-probe-1700000000 ;;
esac
exit 0
"""
CURL = r"""#!/usr/bin/env bash
echo "$*" >> "$STUB_LOG/curl"
case "$*" in
  *"-X DELETE"*) echo 200; exit 0 ;;
  *alertPolicies*) echo '{"alertPolicies":[{"name":"projects/p/alertPolicies/1","displayName":"Abstract log pipeline: feed dark"},{"name":"projects/p/alertPolicies/2","displayName":"Someone else"},{"name":"projects/p/alertPolicies/3","displayName":"Abstract log pipeline: from Terraform"}]}' ;;
  *notificationChannels*) echo '{"notificationChannels":[{"name":"projects/p/notificationChannels/9","displayName":"Abstract log pipeline"}]}' ;;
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
    assert "Data Access audit settings were changed" in out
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
