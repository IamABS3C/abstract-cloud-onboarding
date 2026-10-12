"""Measured 2026-10-11: gcloud listed iammrherb@... as the active account while the token it minted belonged to
another Google account that could see nothing. Every script then reported "no organization", "you cannot
create a sink" and a dozen missing permissions - all false, and all for the wrong person. Each script must
compare the configured account with the account the token acts as, and say so instead of reporting.
gcloud and curl are stubbed; nothing touches Google."""
import os
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
TOOLS = REPO / "tools" / "gcp-guided-setup"
GCLOUD = r"""#!/usr/bin/env bash
case "$*" in
  "config get-value account"|*"config get-value account"*) echo admin@example.com ;;
  *"auth list"*) echo admin@example.com ;;
  *"print-access-token"*) echo token ;;
  *"organizations list"*) printf '123456789012\texample.com\n' ;;
  *"organizations describe"*) echo example.com ;;
esac
exit 0
"""


def run(tmp_path, script, args, token_email, gcloud_extra="", env=None, tokeninfo_match="*tokeninfo*"):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "gcloud").write_text(GCLOUD.replace('case "$*" in', 'case "$*" in' + gcloud_extra, 1))
    tokeninfo = "" if token_email is None else f'{{"email":"{token_email}","expires_in":"3000"}}'
    (b / "curl").write_text("#!/usr/bin/env bash\ncase \"$*\" in\n"
                            f"  {tokeninfo_match}) printf '%s' '{tokeninfo}' ;;\n"
                            "  *) echo '{}' ;;\nesac\n")
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)
    st = tmp_path / "a.env"
    st.write_text("ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\n")
    extra = env or {}
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path), "ABSTRACT_GCP_STATE": str(st)}
    for v in ("CLOUDSDK_AUTH_IMPERSONATE_SERVICE_ACCOUNT", "CLOUDSDK_AUTH_ACCESS_TOKEN_FILE"):
        env.pop(v, None)
    env.update(extra)
    r = subprocess.run(["bash", str(TOOLS / script), *args], env=env, capture_output=True, text=True, timeout=120,
                       stdin=subprocess.DEVNULL, start_new_session=True)
    return r.returncode, re.sub(r"\x1b\[[0-9;]*m", "", r.stdout + r.stderr)


def test_setup_refuses_to_check_as_someone_else(tmp_path):
    rc, out = run(tmp_path, "abstract-gcp-setup.sh", ["--check"], "someone@gmail.example")
    assert rc == 1 and "someone@gmail.example" in out and "Nothing was checked" in out, out
    assert "you cannot create a sink" not in out


def test_setup_proceeds_when_the_token_is_the_configured_account(tmp_path):
    rc, out = run(tmp_path, "abstract-gcp-setup.sh", ["--step", "1", "--check"], "admin@example.com")
    assert "signed in as admin@example.com" in out and "Nothing was checked" not in out, out


def test_setup_does_not_block_when_the_identity_cannot_be_read(tmp_path):
    rc, out = run(tmp_path, "abstract-gcp-setup.sh", ["--step", "1", "--check"], None)
    assert "signed in as admin@example.com" in out and "Nothing was checked" not in out, out


def test_audit_stops_instead_of_reporting_someone_elses_view(tmp_path):
    rc, out = run(tmp_path, "audit-gcp-estate.sh", [], "someone@gmail.example")
    assert rc == 2 and "someone@gmail.example" in out and "gcloud auth login admin@example.com" in out, out
    assert "No Google Cloud Organization" not in out


def test_preflight_stops_instead_of_reporting_someone_elses_view(tmp_path):
    rc, out = run(tmp_path, "preflight.sh", ["--project", "acme-security-logging", "--org-id", "123456789012"],
                  "someone@gmail.example")
    assert rc == 1 and "someone@gmail.example" in out and "gcloud auth login admin@example.com" in out, out


# ── Round 3 NM1: impersonation and access-token files decide the identity; a re-login cannot change them ─────
# gcloud's auth/impersonate_service_account (or CLOUDSDK_AUTH_IMPERSONATE_SERVICE_ACCOUNT) makes every token the
# service account's, deliberately. CLOUDSDK_AUTH_ACCESS_TOKEN_FILE makes it whatever token that file holds.
# Before: all three scripts refused both and prescribed `gcloud auth login`, which changes neither, so the person
# looped. Now impersonation is accepted when the token is that service account, and a token file is named.
SA = "deployer@acme-security-logging.iam.gserviceaccount.com"
SCRIPTS = [("abstract-gcp-setup.sh", ["--step", "1", "--check"]),
           ("audit-gcp-estate.sh", []),
           ("preflight.sh", ["--project", "acme-security-logging", "--org-id", "123456789012"])]
IMPERSONATE_PROPERTY = f'\n  *"config get-value auth/impersonate_service_account"*) echo {SA} ;;'


@pytest.mark.parametrize("script,args", SCRIPTS)
def test_impersonation_by_property_is_accepted_and_named(tmp_path, script, args):
    rc, out = run(tmp_path, script, args, SA, gcloud_extra=IMPERSONATE_PROPERTY)
    assert f"acting as {SA} (impersonated by admin@example.com)" in out, out
    assert "Sign in again" not in out and "Nothing was checked" not in out


@pytest.mark.parametrize("script,args", SCRIPTS)
def test_impersonation_by_environment_is_accepted_and_names_the_last_link_of_a_chain(tmp_path, script, args):
    chain = f"hop@acme-security-logging.iam.gserviceaccount.com,{SA}"
    rc, out = run(tmp_path, script, args, SA, env={"CLOUDSDK_AUTH_IMPERSONATE_SERVICE_ACCOUNT": chain})
    assert f"acting as {SA} (impersonated by admin@example.com)" in out, out
    assert "Sign in again" not in out


@pytest.mark.parametrize("script,args", SCRIPTS)
def test_impersonation_that_acts_as_someone_else_names_the_setting_not_a_login(tmp_path, script, args):
    rc, out = run(tmp_path, script, args, "someone@gmail.example", gcloud_extra=IMPERSONATE_PROPERTY)
    assert rc != 0 and "someone@gmail.example" in out, out
    assert "auth/impersonate_service_account" in out and "gcloud config unset auth/impersonate_service_account" in out
    assert "gcloud auth login" not in out


@pytest.mark.parametrize("script,args", SCRIPTS)
def test_an_access_token_file_is_named_as_what_decides_the_identity(tmp_path, script, args):
    tok = tmp_path / "token.txt"
    tok.write_text("token\n")
    rc, out = run(tmp_path, script, args, "someone@gmail.example", env={"CLOUDSDK_AUTH_ACCESS_TOKEN_FILE": str(tok)})
    assert rc != 0 and "someone@gmail.example" in out, out
    assert "CLOUDSDK_AUTH_ACCESS_TOKEN_FILE" in out and "unset CLOUDSDK_AUTH_ACCESS_TOKEN_FILE" in out
    assert "gcloud auth login" not in out


def test_the_audit_reads_a_clean_token_when_gcloud_warns_on_stderr(tmp_path):
    # gcloud writes WARNING lines to stderr (impersonation prints one on every call). With 2>&1 the audit sent
    # that text as the token, tokeninfo answered nothing, and the identity check was skipped without a word.
    warn = '\n  *"print-access-token"*) echo "WARNING: This command is using service account impersonation." >&2; echo token ;;'
    rc, out = run(tmp_path, "audit-gcp-estate.sh", [], "someone@gmail.example", gcloud_extra=warn,
                  tokeninfo_match='*"access_token=token"')
    assert rc == 2 and "someone@gmail.example" in out, out


def test_troubleshooting_explains_the_identity_stop_and_each_cause():
    # Round 3 NM1: no page explained this stop, so a person who impersonates on purpose had nowhere to look.
    rows = [l for l in (REPO / "docs" / "public" / "gcp" / "TROUBLESHOOTING.md").read_text().splitlines()
            if l.startswith("|") and "acts as" in l]
    assert len(rows) == 1, rows
    row = rows[0]
    for need in ("gcloud auth login", "auth/impersonate_service_account", "impersonated by",
                 "gcloud config unset auth/impersonate_service_account", "CLOUDSDK_AUTH_ACCESS_TOKEN_FILE",
                 "unset CLOUDSDK_AUTH_ACCESS_TOKEN_FILE"):
        assert need in row, need
