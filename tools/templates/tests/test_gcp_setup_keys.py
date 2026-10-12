"""Service-account keys: which one Abstract holds, whose it is, and what may be deleted (review F3, F14, F30).

Measured 2026-10-11 (evidence 03): with the key file gone, which is the normal state after the upload, step 10
printed `keys delete` for EVERY user-managed key, the one Abstract signs in with included, and step 5 passed
"2 key(s) already exist". Nothing recorded which key was made for Abstract. Key files here are fakes holding
only client_email and private_key_id; no private key is ever written. gcloud and curl are stubbed.
"""
import json
import os
import re
import subprocess
from pathlib import Path

from tools.templates.tests.test_gcp_setup_prompts import run as tty_run

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh"
SA = "abstract-pubsub-reader@p.iam.gserviceaccount.com"
STATE = "LOG_PROJECT=p\nSCOPE=organization\nSCOPE_ID=123\nSUB=abstract-audit-logs-sub\nTOPIC=abstract-audit-logs\n"
KEYS = "printf 'k-old\\t2026-09-01T00:00:00Z\\nk-live\\t2026-10-01T00:00:00Z\\n'"


def gcloud(keys=KEYS, sub_policy=None, topic_policy='{}', project_roles="", extra=""):
    sub_policy = sub_policy or json.dumps({"bindings": [{"role": "roles/pubsub.subscriber", "members": [f"serviceAccount:{SA}"]}]})
    return f"""#!/usr/bin/env bash
echo "$*" >> "$STUB_LOG"
case "$*" in{extra}
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo token ;;
  *"keys list"*) {keys} ;;
  *"subscriptions get-iam-policy"*) echo '{sub_policy}' ;;
  *"topics get-iam-policy"*) echo '{topic_policy}' ;;
  *"projects get-iam-policy"*) printf '%s' '{project_roles}' ;;
esac
exit 0
"""


def fake_key(path, email=SA, key_id="k-live"):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps({"type": "service_account", "client_email": email, "private_key_id": key_id}))


def run(tmp_path, *args, state=STATE, stub=None, env=None):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "gcloud").write_text(stub or gcloud())
    (b / "curl").write_text("#!/usr/bin/env bash\nprintf '{}\\n200'\n")
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)
    st = tmp_path / "answers.env"
    st.write_text(state)
    e = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path), "STUB_LOG": str(tmp_path / "log"),
         "ABSTRACT_KEY_DIR": str(tmp_path / "keys")}
    e.pop("CLOUD_SHELL", None)
    e.update(env or {})
    r = subprocess.run(["bash", str(SCRIPT), "--state", str(st), *args], env=e, capture_output=True, text=True,
                       timeout=60, stdin=subprocess.DEVNULL)
    log = tmp_path / "log"
    return re.sub(r"\x1b\[[0-9;]*m", "", r.stdout + r.stderr), (log.read_text() if log.exists() else "")


# ── step 10 ─────────────────────────────────────────────────────────────────────────────────────
def test_the_recorded_key_is_never_offered_for_deletion(tmp_path):
    out, _ = run(tmp_path, "--step", "10", state=STATE + "KEY_ID=k-live\n")
    assert "keys delete k-live" not in out
    assert f"keys delete k-old --iam-account={SA}" in out
    assert re.search(r"k-live.*keep it", out)


def test_with_no_recorded_key_nothing_is_offered_for_deletion(tmp_path):
    out, _ = run(tmp_path, "--step", "10")
    assert "keys delete" not in out
    assert "private_key_id" in out                                     # how to tell them apart by hand


def test_a_recorded_key_that_is_gone_offers_nothing_for_deletion(tmp_path):
    out, _ = run(tmp_path, "--step", "10", state=STATE + "KEY_ID=k-gone\n")
    assert "keys delete" not in out and "k-gone" in out


def test_a_key_list_it_could_not_read_is_not_no_key(tmp_path):
    out, _ = run(tmp_path, "--step", "10", stub=gcloud(keys="echo 'ERROR: PERMISSION_DENIED' >&2; exit 1"))
    assert "no key for" not in out and "could not list the keys" in out


def test_a_key_file_for_another_account_is_not_handed_to_abstract(tmp_path):
    fake_key(tmp_path / "keys" / "abstract-pubsub-key.json", email="abstract-pubsub-reader@old.iam.gserviceaccount.com")
    out, _ = run(tmp_path, "--step", "10", env={"CLOUD_SHELL": "true"})
    assert "cloudshell download" not in out.split("Download your answers")[0]
    assert "abstract-pubsub-reader@old.iam.gserviceaccount.com" in out and "not " + SA in out


def test_on_a_laptop_step_10_says_nothing_about_a_temporary_cloud_shell(tmp_path):
    fake_key(tmp_path / "keys" / "abstract-pubsub-key.json")
    out, _ = run(tmp_path, "--step", "10")
    assert "cloudshell download" not in out and "temporary" not in out
    assert f"rm -f {tmp_path}/keys/abstract-pubsub-key.json" in out and "until you delete it" in out


# ── step 5 ──────────────────────────────────────────────────────────────────────────────────────
def test_step_5_warns_when_more_than_one_key_exists(tmp_path):
    out, _ = run(tmp_path, "--step", "5", "--check")
    assert "2 key(s) already exist" not in out
    assert re.search(r"! 2 keys exist for " + re.escape(SA), out)


def test_step_5_reports_a_key_list_it_could_not_read(tmp_path):
    out, _ = run(tmp_path, "--step", "5", "--check", stub=gcloud(keys="echo 'ERROR: PERMISSION_DENIED' >&2; exit 1"))
    assert "could not list the keys" in out and "no key yet" not in out


def test_step_5_rejects_a_key_file_for_another_account(tmp_path):
    fake_key(tmp_path / "keys" / "abstract-pubsub-key.json", email="abstract-pubsub-reader@old.iam.gserviceaccount.com")
    out, _ = run(tmp_path, "--step", "5", "--check")
    assert "key file ready to upload" not in out
    assert "belongs to abstract-pubsub-reader@old.iam.gserviceaccount.com" in out


def test_step_5_does_not_pass_a_policy_it_could_not_read(tmp_path):
    stub = gcloud(extra='\n  *"projects get-iam-policy"*) echo "ERROR: PERMISSION_DENIED" >&2; exit 1 ;;')
    out, _ = run(tmp_path, "--step", "5", "--check", stub=stub)
    assert "no project-wide roles" not in out and "no roles granted directly" not in out
    assert "could not read the IAM policy of project p" in out


def test_a_broader_role_on_the_subscription_is_not_least_privilege(tmp_path):
    pol = json.dumps({"bindings": [{"role": "roles/pubsub.editor", "members": [f"serviceAccount:{SA}"]}]})
    out, _ = run(tmp_path, "--step", "5", "--check", stub=gcloud(sub_policy=pol))
    assert "it can read abstract-audit-logs-sub" not in out
    assert "roles/pubsub.editor" in out


def test_a_grant_on_the_topic_is_named(tmp_path):
    pol = json.dumps({"bindings": [{"role": "roles/pubsub.publisher", "members": [f"serviceAccount:{SA}"]}]})
    out, _ = run(tmp_path, "--step", "5", "--check", stub=gcloud(topic_policy=pol))
    assert "roles/pubsub.publisher on the topic" in out


def test_the_least_privilege_pass_says_what_it_checked(tmp_path):
    out, _ = run(tmp_path, "--step", "5", "--check")
    assert "no roles granted directly on project p" in out


# ── making a key records its id, and a wrong file is moved aside (in a terminal) ─────────────────
KEYS_CREATE = r"""
  *"keys create"*) printf '{"client_email":"%s","private_key_id":"k-new"}' "${6#--iam-account=}" > "$5" ;;"""


def test_a_new_key_is_recorded_and_offered_for_download(tmp_path):
    from tools.templates.tests.test_gcp_setup_prompts import GCLOUD as BASE
    stub = BASE.replace('case "$*" in', 'case "$*" in' + KEYS_CREATE + '\n  *"keys list"*) ;;')
    screen, st = tty_run(tmp_path, ["--step", "5"], [(r"Choose \[continue\]: ", ""), (r"Run it\? \[y/N\] ", "y")],
                         state="LOG_PROJECT=acme-security-logging\nSUB=s\nTOPIC=t\n", gcloud=stub, env={"CLOUD_SHELL": "true"})
    assert "KEY_ID=k-new" in st.read_text(), screen
    assert "cloudshell download" in screen and "abstract-pubsub-key.json" in screen


def test_a_key_file_for_another_account_is_moved_aside_and_replaced(tmp_path):
    from tools.templates.tests.test_gcp_setup_prompts import GCLOUD as BASE
    stub = BASE.replace('case "$*" in', 'case "$*" in' + KEYS_CREATE)
    key = tmp_path / "abstract-keys" / "abstract-pubsub-key.json"
    fake_key(key, email="abstract-pubsub-reader@old.iam.gserviceaccount.com", key_id="k-old")
    screen, st = tty_run(tmp_path, ["--step", "5"], [(r"Choose \[continue\]: ", ""), (r"Run it\? \[y/N\] ", "y")],
                         state="LOG_PROJECT=acme-security-logging\nSUB=s\nTOPIC=t\n", gcloud=stub)
    assert json.loads(key.read_text())["client_email"] == "abstract-pubsub-reader@acme-security-logging.iam.gserviceaccount.com"
    assert list(key.parent.glob("abstract-pubsub-key.json.other-*")), screen


# ── clean-up of a reader account that existed before (F30) ──────────────────────────────────────
def test_clean_up_lists_the_keys_on_a_reader_account_it_did_not_create(tmp_path):
    out, gcloud_log = run(tmp_path, "--remove", state=STATE + "SA_CREATED=0\nKEY_ID=k-live\n")
    assert f"would remove key k-live on {SA}" in out
    assert f"by hand key k-old on {SA}" in out and f"keys delete k-old --iam-account={SA}" in out
    assert "keys delete" not in gcloud_log


def test_clean_up_says_when_it_could_not_list_those_keys(tmp_path):
    out, _ = run(tmp_path, "--remove", state=STATE + "SA_CREATED=0\n",
                 stub=gcloud(keys="echo 'ERROR: PERMISSION_DENIED' >&2; exit 1"))
    assert f"could not list the keys of {SA}" in out


def test_a_key_file_moved_aside_is_named_for_deletion(tmp_path):
    # A file moved aside by step 5 or 7 is still a live private key: step 10's rm line and clean-up name it.
    keys = tmp_path / "keys"
    fake_key(keys / "abstract-pubsub-key.json")
    fake_key(keys / "abstract-pubsub-key.json.other-20261011000000", email="abstract-pubsub-reader@old.iam.gserviceaccount.com")
    out, _ = run(tmp_path, "--step", "10")
    rm = next(l for l in out.splitlines() if l.strip().startswith("rm -f"))
    assert "abstract-pubsub-key.json.other-20261011000000" in rm
    out, _ = run(tmp_path, "--remove")
    assert "would remove key file " + str(keys / "abstract-pubsub-key.json.other-20261011000000") in out


def test_a_key_moved_aside_is_named_for_revocation_in_google(tmp_path):
    # Round 2 n6: deleting the file leaves the key valid in Google, and the file was the only record of which
    # key it was. Step 10 and clean-up print the revocation command before the rm.
    keys = tmp_path / "keys"
    fake_key(keys / "abstract-pubsub-key.json")
    old = "abstract-pubsub-reader@old.iam.gserviceaccount.com"
    fake_key(keys / "abstract-pubsub-key.json.other-20261011000000", email=old, key_id="k-old-aside")
    want = f"gcloud iam service-accounts keys delete k-old-aside --iam-account={old}"
    for args in (("--step", "10"), ("--remove",)):
        out, gcloud_log = run(tmp_path, *args)
        assert want in out, (args, out[-1500:])
        assert "keys delete" not in gcloud_log


def test_moving_a_key_aside_names_its_key_for_revocation(tmp_path):
    from tools.templates.tests.test_gcp_setup_prompts import GCLOUD as BASE
    stub = BASE.replace('case "$*" in', 'case "$*" in' + KEYS_CREATE)
    key = tmp_path / "abstract-keys" / "abstract-pubsub-key.json"
    fake_key(key, email="abstract-pubsub-reader@old.iam.gserviceaccount.com", key_id="k-old")
    screen, _ = tty_run(tmp_path, ["--step", "5"], [(r"Choose \[continue\]: ", ""), (r"Run it\? \[y/N\] ", "y")],
                        state="LOG_PROJECT=acme-security-logging\nSUB=s\nTOPIC=t\n", gcloud=stub)
    flat = " ".join(screen.split())
    assert "keys delete k-old --iam-account=abstract-pubsub-reader@old.iam.gserviceaccount.com" in flat, screen


# ── Round 2 n12: in Cloud Shell, the answers file is offered again whenever a save records something new ──
def test_the_answers_file_is_offered_again_after_each_recorded_change(tmp_path):
    from tools.templates.tests.test_gcp_setup_prompts import GCLOUD as BASE
    stub = BASE.replace('case "$*" in', 'case "$*" in\n  *"topics describe"*) exit 1 ;;\n  *"subscriptions describe"*) exit 1 ;;', 1)
    screen, st = tty_run(tmp_path, ["--step", "4"], [(r"Choose \[continue\]: ", ""), (r"Run it\? \[y/N\] ", "y"),
                                                      (r"Run it\? \[y/N\] ", "y")],
                         state="ORG_ID=1\nSCOPE=organization\nSCOPE_ID=1\nLOG_PROJECT=acme-security-logging\n",
                         gcloud=stub, env={"CLOUD_SHELL": "true"})
    saved = st.read_text()
    assert "TOPIC_CREATED=1" in saved and "SUB_CREATED=1" in saved, screen
    offers = " ".join(screen.split()).count(f"cloudshell download {st}")
    assert offers == 2, screen
