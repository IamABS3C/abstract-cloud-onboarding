"""Measured 2026-10-11: gcloud listed iammrherb@... as the active account while the token it minted belonged to
another Google account that could see nothing. Every script then reported "no organization", "you cannot
create a sink" and a dozen missing permissions - all false, and all for the wrong person. Each script must
compare the configured account with the account the token acts as, and say so instead of reporting.
gcloud and curl are stubbed; nothing touches Google."""
import os
import re
import subprocess
from pathlib import Path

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


def run(tmp_path, script, args, token_email):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "gcloud").write_text(GCLOUD)
    tokeninfo = "" if token_email is None else f'{{"email":"{token_email}","expires_in":"3000"}}'
    (b / "curl").write_text("#!/usr/bin/env bash\ncase \"$*\" in\n"
                            f"  *tokeninfo*) printf '%s' '{tokeninfo}' ;;\n"
                            "  *) echo '{}' ;;\nesac\n")
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)
    st = tmp_path / "a.env"
    st.write_text("ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\n")
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path), "ABSTRACT_GCP_STATE": str(st)}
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
