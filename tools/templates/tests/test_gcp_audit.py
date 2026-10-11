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


def run(tmp_path, *args, state=None, gcloud=GCLOUD, curl="#!/usr/bin/env bash\necho '{}'\n"):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "gcloud").write_text(gcloud); (b / "gcloud").chmod(0o755)
    (b / "curl").write_text(curl); (b / "curl").chmod(0o755)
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


# Google's real answer, measured 2026-10-09, when one permission in the list cannot be tested on an
# organization: the whole call fails, and the error text names that permission.
ORG_400 = '{"error":{"code":400,"message":"Permission securitycenter.notificationconfigs.create is not valid for this resource.","status":"INVALID_ARGUMENT"}}'


def curl_answering(org_body, log=None, project_body="{}"):
    record = f'echo "$*" >> {log}\n' if log else ""
    return ("#!/usr/bin/env bash\n" + record +
            'case "$*" in\n'
            f"  *organizations/*) echo '{org_body}' ;;\n"
            f"  *projects/*) echo '{project_body}' ;;\n"
            "  *) echo '{}' ;;\n"
            "esac\n")


def test_an_error_from_google_is_never_read_as_a_permission_held_or_missing(tmp_path):
    # Measured 2026-10-09: the 400 above made the audit report the SCC permission as HELD (its name
    # is in the error text) and the sink role as a critical MISSING blocker, for an account that
    # holds logging.configWriter, cloudasset.owner and organizationAdmin.
    out = run(tmp_path, curl=curl_answering(ORG_400))
    assert "is HELD" not in out.split("Permissions & Policy Governance")[1].split("Pub/Sub")[0]
    assert "Sink Creator (roles/logging.configWriter) is MISSING" not in out
    assert "Could not check organization permissions" in out
    assert "Permission securitycenter.notificationconfigs.create is not valid" in out


def test_permissions_google_grants_are_reported_held(tmp_path):
    body = '{"permissions":["cloudasset.feeds.create","resourcemanager.organizations.setIamPolicy","logging.sinks.create"]}'
    out = run(tmp_path, curl=curl_answering(body))
    assert "Organization Sink Creator (roles/logging.configWriter) is HELD" in out
    assert "Organization IAM Admin (resourcemanager.organizations.setIamPolicy) is HELD" in out
    assert "Cloud Asset Owner (cloudasset.feeds.create) is HELD" in out
    assert "Request 'roles/logging.configWriter'" not in out


def test_permissions_google_does_not_grant_are_reported_missing(tmp_path):
    out = run(tmp_path, curl=curl_answering('{"permissions":[]}'))
    assert "Organization Sink Creator (roles/logging.configWriter) is MISSING" in out
    assert "Cloud Asset Owner is MISSING" in out


def test_the_organization_check_only_asks_about_permissions_an_organization_can_answer(tmp_path):
    log = tmp_path / "curl.log"
    run(tmp_path, curl=curl_answering('{"permissions":[]}', log))
    org_calls = [l for l in log.read_text().splitlines() if "organizations/" in l]
    assert org_calls and not any("securitycenter." in l for l in org_calls)


def test_no_answer_at_all_is_unchecked_not_missing(tmp_path):
    # A dropped connection gives curl an empty body; that says nothing about what the caller holds.
    out = run(tmp_path, curl=curl_answering("", project_body=""))
    assert "is MISSING" not in out.split("Permissions & Policy Governance")[1].split("Existing Log Sinks")[0]
    assert "Could not check organization permissions" in out
    assert "Could not check permissions on 'acme-security-logging'" in out


def test_an_error_without_a_message_is_unchecked(tmp_path):
    out = run(tmp_path, curl=curl_answering('{"error":{"code":403}}'))
    assert "Sink Creator (roles/logging.configWriter) is MISSING" not in out
    assert "Could not check organization permissions" in out


def test_googles_empty_object_still_means_none_are_held(tmp_path):
    # testIamPermissions leaves the list out entirely when the caller holds none of the permissions.
    out = run(tmp_path, curl=curl_answering("{}"))
    assert "Organization Sink Creator (roles/logging.configWriter) is MISSING" in out


# Google: token-minting audit logs (GenerateAccessToken, SignBlob, SignJwt) "can't be enabled for this
# service independently" - only through the IAM API (iam.googleapis.com) or allServices - and they are
# ADMIN_READ, as is STS ExchangeToken. https://docs.cloud.google.com/iam/docs/audit-logging/audit-logging-iamcreds
def with_identity(configs, sink_filter=None):
    import json as _j
    policy = _j.dumps({"bindings": [], "auditConfigs": [
        {"service": s, "auditLogConfigs": [{"logType": t} for t in types]} for s, types in configs]})
    stub = GCLOUD.replace('case "$*" in', 'case "$*" in\n'
                          f"  *\"organizations get-iam-policy\"*) echo '{policy}' ;;", 1)
    if sink_filter is not None:
        sinks = _j.dumps([{"name": "abstract-org-audit-sink",
                           "destination": "pubsub.googleapis.com/projects/acme-security-logging/topics/abstract-audit-logs",
                           "filter": sink_filter}])
        stub = stub.replace('case "$*" in', 'case "$*" in\n'
                            f"  *\"logging sinks list --organization\"*json*) echo '{sinks}' ;;", 1)
    return stub


FORWARDS_BOTH = ('(logName:"cloudaudit.googleapis.com%2Factivity") OR (logName:"cloudaudit.googleapis.com%2Fdata_access" '
                 'AND protoPayload.serviceName=("storage.googleapis.com" OR "iamcredentials.googleapis.com" OR "sts.googleapis.com"))')


def test_listing_iamcredentials_alone_is_not_token_minting_audit(tmp_path):
    out = run(tmp_path, gcloud=with_identity([("iamcredentials.googleapis.com", ["ADMIN_READ"])]))
    assert "token minting and impersonation is NOT audited" in out
    assert "Add 'iam.googleapis.com' with ADMIN_READ" in out
    assert "Add 'iamcredentials.googleapis.com' to Data Access" not in out


def test_the_iam_api_with_admin_read_audits_token_minting(tmp_path):
    out = run(tmp_path, gcloud=with_identity([("iam.googleapis.com", ["ADMIN_READ"]), ("sts.googleapis.com", ["ADMIN_READ"])],
                                             FORWARDS_BOTH))
    assert "token minting and impersonation is AUDITED" in out
    assert "token exchange is AUDITED" in out
    assert "does not forward" not in out


def test_the_iam_api_without_admin_read_does_not_count(tmp_path):
    out = run(tmp_path, gcloud=with_identity([("iam.googleapis.com", ["DATA_WRITE"]), ("sts.googleapis.com", ["DATA_WRITE"])]))
    assert "token minting and impersonation is NOT audited" in out
    assert "token exchange is NOT audited" in out


def test_audited_events_the_abstract_sink_drops_are_flagged(tmp_path):
    only_storage = 'logName:"cloudaudit.googleapis.com%2Fdata_access" AND protoPayload.serviceName=("storage.googleapis.com")'
    out = run(tmp_path, gcloud=with_identity([("iam.googleapis.com", ["ADMIN_READ"]), ("sts.googleapis.com", ["ADMIN_READ"])],
                                             only_storage))
    assert "abstract-org-audit-sink does not forward iamcredentials.googleapis.com" in out
    assert "abstract-org-audit-sink does not forward sts.googleapis.com" in out
    assert "data_access_services" in out


def test_an_unrestricted_data_access_clause_forwards_everything(tmp_path):
    out = run(tmp_path, gcloud=with_identity([("iam.googleapis.com", ["ADMIN_READ"]), ("sts.googleapis.com", ["ADMIN_READ"])],
                                             '(logName:"cloudaudit.googleapis.com%2Fdata_access")'))
    assert "does not forward" not in out


AUDITED = [("iam.googleapis.com", ["ADMIN_READ"]), ("sts.googleapis.com", ["ADMIN_READ"])]


def test_no_abstract_sink_is_reported_not_assumed_forwarded(tmp_path):
    # PR #53 review: an empty sink name made check_forwarded pass silently.
    stub = with_identity(AUDITED).replace('case "$*" in', 'case "$*" in\n  *"logging sinks list --organization"*json*) echo \'[]\' ;;', 1)
    out = run(tmp_path, gcloud=stub)
    assert "No Abstract audit sink was found" in out


def test_an_unreadable_sink_list_is_unchecked(tmp_path):
    stub = with_identity(AUDITED).replace('case "$*" in', 'case "$*" in\n  *"logging sinks list --organization"*json*) exit 1 ;;', 1)
    out = run(tmp_path, gcloud=stub)
    assert "Could not read the organization's sinks" in out
    assert "does not forward" not in out


def test_an_empty_sink_filter_forwards_everything(tmp_path):
    # PR #53 review: an empty filter exports every entry, so nothing is dropped.
    out = run(tmp_path, gcloud=with_identity(AUDITED, ""))
    assert "does not forward" not in out


def test_a_service_named_in_another_alternative_is_still_dropped(tmp_path):
    # PR #53 review: the old check searched the whole filter, not the Data Access alternative.
    f = ('(logName:"cloudaudit.googleapis.com%2Factivity" AND protoPayload.serviceName=("sts.googleapis.com" OR "iamcredentials.googleapis.com")) '
         'OR (logName:"cloudaudit.googleapis.com%2Fdata_access" AND protoPayload.serviceName=("storage.googleapis.com"))')
    out = run(tmp_path, gcloud=with_identity(AUDITED, f))
    assert "does not forward iamcredentials.googleapis.com" in out
    assert "does not forward sts.googleapis.com" in out
