"""abstract-gcp-setup.sh in a REAL terminal: every question must be visible, answerable and checked.

Measured 2026-10-11: every prompt was written by `read -p` to stderr and thrown away with 2>/dev/null, so the
script showed a menu and then sat on an invisible question; Enter took the default, which looked like a skipped
step. The older tests never saw it because they ran without a terminal. These run the script in a
pseudo-terminal that is its controlling terminal (so /dev/tty works), type answers when the prompts appear,
and read what a person would see. gcloud, curl and git are stubbed; nothing touches Google Cloud.
"""
import fcntl
import os
import re
import select
import subprocess
import termios
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh"
ANSI = re.compile(r"\x1b\[[0-9;]*m")

GCLOUD = r"""#!/usr/bin/env bash
echo "${CLOUDSDK_CORE_DISABLE_PROMPTS:-unset} $*" >> "$STUB/calls"
signed() { [[ -f "$STUB/signed-in" ]]; }
case "$*" in
  "config get-value account") signed && echo admin@example.com ;;
  "config get-value project") echo app-prod ;;
  "config set account"*) touch "$STUB/signed-in" ;;
  "auth print-access-token") signed && echo token || exit 1 ;;
  "auth list --format=value(account)") echo admin@example.com ;;
  "auth login --update-adc") touch "$STUB/signed-in" ;;
  "organizations list"*) printf '123456789012\texample.com\n' ;;
  "organizations describe 123456789012"*) echo example.com ;;
  "organizations describe"*) exit 1 ;;
  "projects list"*) printf 'acme-security-logging\tSecurity logging\napp-prod\tApp\nbilling-tools\tBilling\n' ;;
  "projects describe acme-security-logging"*|"projects describe app-prod"*|"projects describe billing-tools"*) echo ACTIVE ;;
  "projects describe"*) exit 1 ;;
esac
exit 0
"""


def run(tmp_path, args, answers=(), signed_in=True, state="", timeout=30, gcloud=GCLOUD, git=None, curl=None, env=None, script=SCRIPT):
    """Run the script in a pseudo-terminal. answers: (regex, text) pairs, each typed once, in order, when its
    regex appears on screen after the previous answer. Returns the screen text (colour codes removed)."""
    stub = tmp_path / "stub"
    b = tmp_path / "bin"
    stub.mkdir(exist_ok=True)
    b.mkdir(exist_ok=True)
    if signed_in:
        (stub / "signed-in").touch()
    (b / "gcloud").write_text(gcloud)
    (b / "curl").write_text(curl or "#!/usr/bin/env bash\necho '{}'\n")
    (b / "git").write_text(git or "#!/usr/bin/env bash\necho \"$*\" >> \"$STUB/git\"\n")
    for f in ("gcloud", "curl", "git"):
        (b / f).chmod(0o755)
    st = tmp_path / "answers.env"
    st.write_text(state)
    extra_env = env
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path), "STUB": str(stub),
           "ABSTRACT_GCP_STATE": str(st), "TERM": "xterm-256color", "COLUMNS": "100"}
    env.pop("CLOUD_SHELL", None)
    env.update(extra_env or {})
    master, slave = os.openpty()

    def own_terminal():
        os.setsid()
        fcntl.ioctl(slave, termios.TIOCSCTTY, 0)

    p = subprocess.Popen(["bash", str(script), *args], stdin=slave, stdout=slave, stderr=slave, env=env,
                         preexec_fn=own_terminal, close_fds=True)
    os.close(slave)
    out, mark, todo, start = b"", 0, list(answers), time.time()
    while time.time() - start < timeout:
        r, _, _ = select.select([master], [], [], 0.1)
        if r:
            try:
                chunk = os.read(master, 4096)
            except OSError:
                break
            if not chunk:
                break
            out += chunk
            if todo and re.search(todo[0][0], ANSI.sub("", out[mark:].decode("utf-8", "replace"))):
                os.write(master, (todo.pop(0)[1] + "\r").encode())
                mark = len(out)
        elif p.poll() is not None:
            break
    else:
        p.kill()
        out += b"\n<<TIMEOUT>>"
    p.wait(timeout=5)
    os.close(master)
    return ANSI.sub("", out.decode("utf-8", "replace")), st


def test_every_question_is_on_screen_and_the_typed_answer_is_used(tmp_path):
    # 2026-10-18: projects are ticked from a checkbox list (one ticked = the one-project scope, as before).
    screen, st = run(tmp_path, ["--step", "1"], [(r"Choose \[continue\]: ", ""),
                                                  (r"Choose 1-3 \[organization\]: ", "3"),
                                                  (r"Enter = done: ", "1"), (r"Enter = done: ", "")])
    assert "Choose 1-3 [organization]: " in screen            # the prompt itself was invisible before
    assert "SCOPE=project" in st.read_text() and "SCOPE_ID=acme-security-logging" in st.read_text()
    assert "<<TIMEOUT>>" not in screen


def test_text_narrows_the_project_list_and_text_that_matches_nothing_says_so(tmp_path):
    pick = r"Enter = done: "
    screen, st = run(tmp_path, ["--step", "1"], [(r"Choose \[continue\]: ", ""),
                                                  (r"\[organization\]: ", "3"),
                                                  (pick, "no-such-project"),
                                                  (r'nothing matches "no-such-project"', ""),
                                                  (pick, "billing"), (pick, "1"), (pick, ""), (pick, "")])
    assert 'nothing matches "no-such-project"' in screen
    assert "SCOPE_ID=billing-tools" in st.read_text(), screen[-1500:]


def test_an_answer_that_does_not_fit_is_asked_again(tmp_path):
    screen, _ = run(tmp_path, [], [(r"Choose \[continue\]: ", "x"), (r"type s, l, r, u or q", "q")])
    assert "press Enter, or type s, l, r, u or q" in screen


def test_no_terminal_takes_the_defaults_and_never_waits(tmp_path):
    env = {**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "HOME": str(tmp_path),
           "STUB": str(tmp_path / "stub"), "ABSTRACT_GCP_STATE": str(tmp_path / "a.env")}
    run(tmp_path, ["--check"])                                  # writes the stubs
    r = subprocess.run(["bash", str(SCRIPT), "--step", "1"], env=env, capture_output=True, text=True, timeout=30,
                       stdin=subprocess.DEVNULL, start_new_session=True)
    assert "no scope chosen yet" in r.stdout
    assert "Abstract Security - Google Cloud setup" in r.stdout   # plain header without a terminal


def test_not_signed_in_offers_to_sign_in_and_gcloud_may_ask_only_there(tmp_path):
    screen, _ = run(tmp_path, [], [(r"Sign in to continue", "1"), (r"Choose \[continue\]: ", "q")], signed_in=False)
    assert "not signed in to gcloud" in screen
    calls = (tmp_path / "stub" / "calls").read_text().splitlines()
    assert "0 auth login --update-adc" in calls                  # questions allowed for the sign-in only
    assert all(c.startswith("1 ") for c in calls if "auth login" not in c), calls


def test_update_pulls_and_restarts_the_script(tmp_path):
    git = "#!/usr/bin/env bash\necho \"$*\" >> \"$STUB/git\"\nexit 0\n"
    screen, _ = run(tmp_path, [], [(r"Choose \[continue\]: ", "u"), (r"Run it\? \[y/N\] ", "y"),
                                   (r"Choose \[continue\]: ", "q")], git=git)
    assert "pull --ff-only" in (tmp_path / "stub" / "git").read_text()
    assert screen.count("G O O G L E   C L O U D   S E T U P") == 2      # the restarted script drew it again


def test_start_over_forgets_the_saved_answers(tmp_path):
    screen, st = run(tmp_path, [], [(r"Choose \[continue\]: ", "r"), (r"Choose \[continue\]: ", "q")],
                     state="ORG_ID=123456789012\nSCOPE=project\nSCOPE_ID=app-prod\n")
    assert "saved: organization 123456789012, scope project app-prod" in screen
    assert list(tmp_path.glob("answers.env.old-*")) and not st.exists()


def test_a_new_project_id_is_checked_before_anything_runs(tmp_path):
    screen, _ = run(tmp_path, ["--step", "3"], [(r"Choose \[continue\]: ", ""), (r"or n: ", "n"),
                                                 (r"security-logging\): ", "Bad_ID"),
                                                 (r"not ending with a hyphen", "acme-new-logging"),
                                                 (r"Run it\? \[y/N\] ", "n"), (r"choose again", "1"),
                                                 (r"billing account now\? \[y/N\] ", "n"), (r"Run it\? \[y/N\] ", "n")],
                    state="ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\n")
    assert "<<TIMEOUT>>" not in screen
    assert "A project ID is 6 to 30 characters" in screen
    assert "project acme-new-logging was not created; choose again" in screen


def test_spaces_in_a_comma_list_never_reach_google(tmp_path):
    # PR #54 review: "ADMIN_READ, DATA_WRITE" passed the check but kept " DATA_WRITE", which Google refuses.
    _, st = run(tmp_path, ["--step", "6"], [(r"Choose \[continue\]: ", ""), (r"identity logs .*\? \[Y/n\] ", "n"), (r"for other services instead\? \[y/N\] ", "y"),
                                            (r"comma-separated\) \[", " storage.googleapis.com , iam.googleapis.com "),
                                            (r"DATA_READ\) \[", "ADMIN_READ, DATA_WRITE"), (r"Run it\? \[y/N\] |on now\? \[y/N\] ", "n")],
                state="ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\n")
    saved = st.read_text()
    assert "DA_SERVICES=storage.googleapis.com\\,iam.googleapis.com" in saved, saved
    assert "DA_TYPES=ADMIN_READ\\,DATA_WRITE" in saved, saved


def test_a_failed_lookup_is_said_on_screen_and_never_becomes_a_choice(tmp_path):
    # PR #54 review: listing printed its warning on stdout, which the picker captured as an entry.
    failing = GCLOUD.replace('  "projects list"*) printf', '  "projects list"*) echo "ERROR: PERMISSION_DENIED on projects" >&2; exit 1 ;;\n  "projects list-unused"*) printf')
    screen, _ = run(tmp_path, ["--step", "1"], [(r"Choose \[continue\]: ", ""), (r"pilot\?", "app-prod")],
                    state="ORG_ID=123456789012\nSCOPE=project\n", gcloud=failing)
    assert "could not list: ERROR: PERMISSION_DENIED on projects" in screen
    assert not re.search(r"\d\)\s+!", screen) and " 1) " not in screen.split("pilot?")[1].split("scope:")[0]
