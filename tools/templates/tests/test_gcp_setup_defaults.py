"""Steps 6 and 7 defaults (approved 2026-10-18): IAM and identity logs are on unless someone says no, the data
services stay a separate opt-in, and Google Workspace defaults to yes. gcloud and curl are stubbed."""
from tools.templates.tests.test_gcp_setup_audit_config import GCLOUD_TTY, STATE, curl_stub
from tools.templates.tests.test_gcp_setup_prompts import run as tty_run

FRESH = STATE.replace("DATA_ACCESS=yes\n", "").replace("DA_SERVICES=storage.googleapis.com\n", "").replace(
    "DA_TYPES=ADMIN_READ\n", "")
CURL = curl_stub('{"etag":"e1","auditConfigs":[]}', 200, '{"etag":"e2","auditConfigs":[]}', 200).replace(
    '"$STUB_LOG.curl"', '"$STUB/curl"')
IDENTITY = r"Record IAM and identity logs .*\? \[Y/n\] "
ALSO = r"Also record Data Access logs for BigQuery, Cloud Storage and Cloud KMS\? \[y/N\] "


def step6(tmp_path, answers, state=FRESH):
    screen, st = tty_run(tmp_path, ["--step", "6"], [(r"Choose \[continue\]: ", ""), *answers], state=state,
                         gcloud=GCLOUD_TTY, curl=CURL)
    return screen, st.read_text().replace("\\,", ",")   # save() writes with %q, which escapes commas


def test_step_6_is_titled_for_iam_first(tmp_path):
    screen, _ = step6(tmp_path, [(IDENTITY, ""), (ALSO, ""), (r"on now\? \[y/N\] ", "n")])
    assert "IAM and Data Access logs" in screen and "(optional)" not in screen.split("IAM and Data Access logs")[1][:12]


def test_enter_turns_on_iam_and_identity_logs_only(tmp_path):
    screen, saved = step6(tmp_path, [(IDENTITY, ""), (ALSO, ""), (r"on now\? \[y/N\] ", "n")])
    assert "<<TIMEOUT>>" not in screen, screen[-1500:]
    assert "DATA_ACCESS=yes" in saved
    assert "DA_SERVICES=iam.googleapis.com,sts.googleapis.com" in saved, saved
    assert "DA_TYPES=ADMIN_READ\n" in saved, saved


def test_yes_to_the_data_services_adds_the_default_five(tmp_path):
    screen, saved = step6(tmp_path, [(IDENTITY, ""), (ALSO, "y"), (r"Change the services or log types\? \[y/N\] ", ""),
                                     (r"on now\? \[y/N\] ", "n")])
    assert "<<TIMEOUT>>" not in screen, screen[-1500:]
    assert ("DA_SERVICES=bigquery.googleapis.com,storage.googleapis.com,cloudkms.googleapis.com,iam.googleapis.com,"
            "sts.googleapis.com") in saved, saved
    assert "DA_TYPES=ADMIN_READ,DATA_WRITE" in saved


def test_no_to_identity_still_offers_other_services_and_enter_skips(tmp_path):
    screen, saved = step6(tmp_path, [(IDENTITY, "n"), (r"for other services instead\? \[y/N\] ", "")])
    assert "<<TIMEOUT>>" not in screen and "skipped" in screen, screen[-1500:]
    assert "DATA_ACCESS=yes" not in saved


def test_step_7_workspace_defaults_to_yes(tmp_path):
    screen, st = tty_run(tmp_path, ["--step", "7"], [(r"Choose \[continue\]: ", ""),
                                                     (r"Set up Google Workspace logs\? \[Y/n\] ", ""),
                                                     (r"Workspace admin email", "admin@example.com")],
                         state=FRESH, gcloud=GCLOUD_TTY, curl=CURL, timeout=15)
    assert "Google Workspace logs" in screen and "Google Workspace logs (optional)" not in screen
    assert "WORKSPACE=yes" in st.read_text(), screen[-1200:]
