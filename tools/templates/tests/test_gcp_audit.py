"""audit-gcp-estate.sh, read-only: it must inspect the project Abstract actually reads.

Measured 2026-10-08: with two log-like projects it inspected the alphabetically first one (a leftover
duplicate), so it reported a topic and subscription that nothing used, and said nothing about the
project the organization sink really sends to. gcloud is stubbed; nothing touches Google Cloud.
"""
import os
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "tools" / "gcp-guided-setup" / "audit-gcp-estate.sh"

GCLOUD = r"""#!/usr/bin/env bash
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"auth list"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo token ;;
  *"organizations list"*) printf '123456789012\texample.com\n' ;;
  *"projects list"*) printf 'absec-log-old\tOld logging\nacme-security-logging\tSecurity logging\napp-prod\tApp\n' ;;
  *"logging sinks list --organization"*) printf '_Required\tlogging.googleapis.com/organizations/123456789012/locations/global/buckets/_Required\n_Default\tlogging.googleapis.com/organizations/123456789012/locations/global/buckets/_Default\nabstract-org-audit-sink\tpubsub.googleapis.com/projects/acme-security-logging/topics/abstract-audit-logs\n' ;;
esac
exit 0
"""


def run(tmp_path, *args, state=None, gcloud=GCLOUD):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "gcloud").write_text(gcloud); (b / "gcloud").chmod(0o755)
    (b / "curl").write_text("#!/usr/bin/env bash\necho '{}'\n"); (b / "curl").chmod(0o755)
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path)}
    if state:
        (tmp_path / ".abstract-gcp-setup.env").write_text(state)
    r = subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=120,
                       stdin=subprocess.DEVNULL)
    return re.sub(r"\x1b\[[0-9;]*m", "", r.stdout)


def test_it_inspects_the_project_the_organization_sink_sends_to(tmp_path):
    out = run(tmp_path)
    assert "inspection target project: acme-security-logging" in out
    assert "the organization sink abstract-org-audit-sink sends there" in out


def test_saved_answers_win(tmp_path):
    out = run(tmp_path, state="LOG_PROJECT=app-prod\n")          # not a log-like name, not the sink's
    assert "inspection target project: app-prod" in out


def test_googles_own_sinks_are_not_counted_as_exports(tmp_path):
    out = run(tmp_path)
    assert "Found 1 Organization-level log sink(s)" in out


def test_the_walkthrough_hint_is_a_path_that_exists(tmp_path):
    out = run(tmp_path)
    m = re.search(r"cloudshell launch-tutorial (\S+)", out)
    assert m and (REPO / m.group(1)).is_file(), out[-600:]


def test_gcloud_never_prompts_during_the_read_only_audit(tmp_path):
    # Measured 2026-10-08: on a project without the Compute API, `gcloud compute backend-services list`
    # asked "enable and retry? (y/N)" and the audit waited for an answer for hours.
    log = tmp_path / "prompts"
    run(tmp_path, gcloud=GCLOUD.replace('case "$*" in', f'echo "${{CLOUDSDK_CORE_DISABLE_PROMPTS:-unset}}" >> {log}\ncase "$*" in', 1))
    assert set(log.read_text().split()) == {"1"}


def test_a_sign_in_that_needs_renewing_stops_the_audit_instead_of_reporting_an_empty_estate(tmp_path):
    # Measured 2026-10-09: with gcloud needing to sign in again, the audit printed "No Google Cloud
    # Organization detected" and "0 projects" - a false empty estate.
    stub = GCLOUD.replace('  *"auth print-access-token"*) echo token ;;',
                          '  *"auth print-access-token"*) echo "ERROR: Reauthentication failed." >&2; exit 1 ;;')
    out = run(tmp_path, gcloud=stub)
    assert "cannot get a token" in out and "gcloud auth login" in out
    assert "No Google Cloud Organization detected" not in out


def test_the_audit_sink_wins_over_another_pubsub_sink_listed_first(tmp_path):
    # PR #49 review: the network-threat sink, also Pub/Sub, can sort before the audit sink.
    stub = GCLOUD.replace(
        "abstract-org-audit-sink\\tpubsub.googleapis.com/projects/acme-security-logging/topics/abstract-audit-logs\\n",
        "abstract-network-threats-sink\\tpubsub.googleapis.com/projects/network-logs/topics/abstract-network-threats\\n"
        "abstract-org-audit-sink\\tpubsub.googleapis.com/projects/acme-security-logging/topics/abstract-audit-logs\\n")
    assert "network-logs" in stub
    out = run(tmp_path, gcloud=stub)
    assert "inspection target project: acme-security-logging" in out


def test_saved_answers_from_another_organization_are_not_used(tmp_path):
    out = run(tmp_path, "--org-id", "123456789012", state="ORG_ID=999999999999\nLOG_PROJECT=app-prod\n")
    assert "inspection target project: acme-security-logging" in out


def test_saved_answers_for_this_organization_are_used(tmp_path):
    out = run(tmp_path, "--org-id", "123456789012", state="ORG_ID=123456789012\nLOG_PROJECT=app-prod\n")
    assert "inspection target project: app-prod" in out
