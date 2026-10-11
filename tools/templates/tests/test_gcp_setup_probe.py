"""Step 9: the test event, on a busy topic and in nested scopes (review F19, F31, architect minor e).

Before: the probe pulled at most 50 messages every 15 s, about 1,000 in five minutes, from a subscription that
sees the whole org stream, so a busy org read as "no test event"; at organization scope a logging project
outside the org got the probe, which the sink never sees; and a folder holding only subfolders had "no
project". The stub topic below holds 1,500 other messages before the probe and returns only as many per pull
as --limit asks for. sleep is a no-op; gcloud is stubbed; nothing touches Google Cloud.
"""
from tools.templates.tests.test_gcp_setup_prompts import GCLOUD as BASE, run as tty_run

QUEUE = r'''
  *"logging metrics create"*) echo "$4" > "$STUB/probe" ;;
  *"subscriptions pull"*) python3 - "$STUB" "$*" <<'PY'
import base64, json, os, re, sys
stub, args = sys.argv[1], sys.argv[2]
limit = int(re.search(r"--limit=(\d+)", args).group(1))
off_file = os.path.join(stub, "offset")
off = int(open(off_file).read()) if os.path.exists(off_file) else 0
probe = open(os.path.join(stub, "probe")).read().strip() if os.path.exists(os.path.join(stub, "probe")) else ""
total = %d
out = []
for i in range(off, min(off + limit, total)):
    text = probe if i == total - 1 else f"other-event-{i}"
    out.append({"message": {"data": base64.b64encode(json.dumps({"x": text}).encode()).decode()}})
open(off_file, "w").write(str(off + len(out)))
print(json.dumps(out))
PY
  ;;'''


def probe(tmp_path, state, extra="", total=1501):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "sleep").write_text("#!/usr/bin/env bash\nexit 0\n")
    (b / "sleep").chmod(0o755)
    gcloud = BASE.replace('case "$*" in', 'case "$*" in' + extra + (QUEUE % total), 1)
    screen, _ = tty_run(tmp_path, ["--step", "9"], [(r"Choose \[continue\]: ", ""), (r"now\? \[y/N\] ", "y")],
                        state=state, gcloud=gcloud, timeout=60)
    return screen


ORG = "ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\nLOG_PROJECT=acme-security-logging\nTOPIC=t\n"
UNDER_ORG = '\n  *"projects get-ancestors acme-security-logging"*) printf "acme-security-logging\\n123456789012\\n" ;;'


def test_a_busy_topic_is_drained_until_the_probe_is_found(tmp_path):
    screen = probe(tmp_path, ORG, UNDER_ORG)
    assert "the test event arrived on t" in screen, screen
    assert "<<TIMEOUT>>" not in screen


def test_the_pass_does_not_claim_more_than_the_sink_and_topic(tmp_path):
    screen = probe(tmp_path, ORG, UNDER_ORG, total=1)          # a quiet topic: the probe is the only message
    assert "the test event arrived" in screen and "end to end" not in screen


def test_no_probe_points_at_the_backlog_and_the_sink(tmp_path):
    screen = probe(tmp_path, ORG, UNDER_ORG, total=0)
    assert "no test event" in screen and "oldest_unacked_message_age" in screen and "sink_error" in screen


def test_at_organization_scope_the_probe_is_written_inside_the_org(tmp_path):
    extra = ('\n  *"projects get-ancestors"*) printf "acme-security-logging\\n999\\n" ;;'
             '\n  *"projects list --filter=parent.type=organization AND parent.id=123456789012"*) echo app-in-org ;;')
    screen = probe(tmp_path, ORG, extra)
    assert "Send a test event from app-in-org now?" in screen


def test_a_folder_of_subfolders_still_finds_a_project(tmp_path):
    state = "ORG_ID=1\nSCOPE=folder\nSCOPE_ID=456\nLOG_PROJECT=acme-security-logging\nTOPIC=t\n"
    extra = ('\n  *"projects get-ancestors"*) printf "acme-security-logging\\n1\\n" ;;'
             '\n  *"projects list --filter=parent.type=folder AND parent.id=789"*) echo deep-project ;;'
             '\n  *"projects list --filter="*) ;;'
             '\n  *"folders list --folder=456"*) echo 789 ;;')
    screen = probe(tmp_path, state, extra)
    assert "Send a test event from deep-project now?" in screen


def test_a_short_pull_on_a_busy_topic_is_not_the_end_of_the_backlog(tmp_path):
    # Round 2 m6: --limit is only an upper bound; Pub/Sub may return fewer messages while a backlog remains.
    # Here every pull returns at most 50, so stopping a round at the first short batch reads 1,000 messages in
    # 20 rounds and never reaches the probe at 1,501. The round drains until a pull returns nothing.
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "sleep").write_text("#!/usr/bin/env bash\nexit 0\n")
    (b / "sleep").chmod(0o755)
    queue = (QUEUE % 1501).replace("min(off + limit, total)", "min(off + min(limit, 50), total)")
    gcloud = BASE.replace('case "$*" in', 'case "$*" in' + UNDER_ORG + queue, 1)
    screen, _ = tty_run(tmp_path, ["--step", "9"], [(r"Choose \[continue\]: ", ""), (r"now\? \[y/N\] ", "y")],
                        state=ORG, gcloud=gcloud, timeout=120)
    assert "the test event arrived on t" in screen, screen[-800:]
