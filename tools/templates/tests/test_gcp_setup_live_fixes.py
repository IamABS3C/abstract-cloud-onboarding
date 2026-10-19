"""Two defects the first live run of the menu build found in the lab organization (2026-10-18).

1. A sink whose filter spans several lines (the Terraform module joins clauses with "\\n  OR ") was split into one
   "sink" per line by the tab-separated listing, so step 4 warned about phantom sinks named "OR (logName:...)".
2. A service account is not usable for a few seconds after it is created: the subscriber grant right after the
   create failed with "does not exist", and step 5 said nothing. The grant is now retried, and a failure is a ✗.
gcloud is stubbed.
"""
import json
import os
import re
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh"
STATE = ("ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\nLOG_PROJECT=acme-security-logging\n"
         "TOPIC=abstract-audit-logs\nSUB=abstract-audit-logs-sub\nSINK=abstract-new-sink\nSA=abstract-pubsub-reader\n")


def run(tmp_path, args, case, env=None):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "gcloud").write_text(f"""#!/usr/bin/env bash
echo "$*" >> {tmp_path / 'calls'}
case "$*" in
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo token ;;
{case}
esac
exit 0
""")
    (b / "curl").write_text("#!/usr/bin/env bash\necho '{}'\n")
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)
    st = tmp_path / "answers.env"
    st.write_text(STATE)
    e = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path), **(env or {})}
    r = subprocess.run(["bash", str(SCRIPT), "--state", str(st), *args], env=e, capture_output=True, text=True,
                       timeout=120, stdin=subprocess.DEVNULL)
    return re.sub(r"\x1b\[[0-9;]*m", "", r.stdout + r.stderr)


def test_a_multi_line_sink_filter_is_one_sink(tmp_path):
    sinks = json.dumps([{"name": "abstract-org-audit-sink", "destination": "pubsub.googleapis.com/projects/p/topics/t",
                         "filter": '(logName:"cloudaudit.googleapis.com%2Factivity")\n  OR (logName:"cloudaudit.googleapis.com%2Fpolicy")'},
                        {"name": "_Default", "destination": "logging.googleapis.com/x", "filter": ""}])
    (tmp_path / "sinks.json").write_text(sinks)
    out = run(tmp_path, ["--step", "4", "--check"], f'''  *"sinks list"*"json"*) cat {tmp_path / 'sinks.json'} ;;
  *"sinks describe"*) exit 1 ;;''')
    lines = [l for l in out.splitlines() if "already exports audit logs" in l]
    assert len(lines) == 1 and "sink abstract-org-audit-sink at the organization" in lines[0], out


def test_the_subscriber_grant_is_retried_while_a_new_account_propagates(tmp_path):
    (tmp_path / "fails").write_text("2")
    case = f'''  *"subscriptions add-iam-policy-binding"*)
     n=$(cat {tmp_path / 'fails'}); if (( n > 0 )); then echo $((n - 1)) > {tmp_path / 'fails'}
       echo "ERROR: INVALID_ARGUMENT: Service account abstract-pubsub-reader@acme-security-logging.iam.gserviceaccount.com does not exist." >&2; exit 1; fi ;;
  *"subscriptions get-iam-policy"*) echo '{{"bindings":[]}}' ;;'''
    from tools.templates.tests.test_gcp_setup_prompts import run as tty_run
    stub = "#!/usr/bin/env bash\n" + f'echo "$*" >> {tmp_path / "calls"}\ncase "$*" in\n' + \
        '  "config get-value account") echo admin@example.com ;;\n  "auth print-access-token") echo token ;;\n' + \
        case + "\nesac\nexit 0\n"
    screen, _ = tty_run(tmp_path, ["--step", "5"], [(r"Choose \[continue\]: ", ""), (r"Run it\? \[y/N\] ", "y")],
                        state=STATE, gcloud=stub, env={"ABSTRACT_RETRY_SLEEP": "0"}, timeout=40)
    calls = (tmp_path / "calls").read_text()
    assert calls.count("subscriptions add-iam-policy-binding") == 3, calls
    assert "subscriber granted" in screen, screen[-1500:]


def test_a_grant_that_keeps_failing_is_reported(tmp_path):
    case = '''  *"subscriptions add-iam-policy-binding"*) echo "ERROR: PERMISSION_DENIED: no" >&2; exit 1 ;;
  *"subscriptions get-iam-policy"*) echo '{"bindings":[]}' ;;'''
    from tools.templates.tests.test_gcp_setup_prompts import run as tty_run
    stub = "#!/usr/bin/env bash\n" + f'echo "$*" >> {tmp_path / "calls"}\ncase "$*" in\n' + \
        '  "config get-value account") echo admin@example.com ;;\n  "auth print-access-token") echo token ;;\n' + \
        case + "\nesac\nexit 0\n"
    screen, _ = tty_run(tmp_path, ["--step", "5"], [(r"Choose \[continue\]: ", ""), (r"Run it\? \[y/N\] ", "y")],
                        state=STATE, gcloud=stub, env={"ABSTRACT_RETRY_SLEEP": "0"}, timeout=40)
    calls = (tmp_path / "calls").read_text()
    assert calls.count("subscriptions add-iam-policy-binding") == 1, calls     # not a propagation error: no retry
    assert "✗ the subscriber grant on abstract-audit-logs-sub failed" in screen, screen[-1500:]


def test_enter_at_the_existing_topic_question_creates_the_new_one(tmp_path):
    # Measured live 2026-10-18: the question had no default, so Enter only said "Choose one to continue."
    from tools.templates.tests.test_gcp_setup_prompts import run as tty_run
    stub = "#!/usr/bin/env bash\n" + f'echo "$*" >> {tmp_path / "calls"}\ncase "$*" in\n' + \
        '  "config get-value account") echo admin@example.com ;;\n  "auth print-access-token") echo token ;;\n' + \
        '  *"topics describe"*) exit 1 ;;\n  *"topics list"*) echo other-topic ;;\n  *"subscriptions describe"*) exit 1 ;;\n' + \
        '  *"sinks describe"*) exit 1 ;;\nesac\nexit 0\n'
    screen, st = tty_run(tmp_path, ["--step", "4"], [(r"Choose \[continue\]: ", ""), (r"or n \[n\]: ", ""),
                                                     (r"Run it\? \[y/N\] ", "n")],
                         state=STATE, gcloud=stub, timeout=30)
    assert "Choose one to continue" not in screen, screen[-1500:]
    assert "TOPIC=abstract-audit-logs" in st.read_text()
    assert "topics create abstract-audit-logs" in screen
