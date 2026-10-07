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
  *"auth print-access-token"*) echo token ;;
  *"subscriptions list"*) echo abstract-probe-1700000000 ;;
esac
exit 0
"""
CURL = r"""#!/usr/bin/env bash
echo "$*" >> "$STUB_LOG/curl"
case "$*" in
  *"-X DELETE"*) exit 0 ;;
  *alertPolicies*) echo '{"alertPolicies":[{"name":"projects/p/alertPolicies/1","displayName":"Abstract log pipeline: feed dark"},{"name":"projects/p/alertPolicies/2","displayName":"Someone else"}]}' ;;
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

    def run(*args):
        r = subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60)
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
    assert "nothing this script created to remove" in r2.stdout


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
