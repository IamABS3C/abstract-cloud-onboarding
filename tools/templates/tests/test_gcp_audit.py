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
  *"logging sinks list --organization"*json*) echo '[{"name":"_Required","destination":"logging.googleapis.com/organizations/123456789012/locations/global/buckets/_Required"},{"name":"_Default","destination":"logging.googleapis.com/organizations/123456789012/locations/global/buckets/_Default"},{"name":"abstract-org-audit-sink","destination":"pubsub.googleapis.com/projects/acme-security-logging/topics/abstract-audit-logs","filter":"logName:\"cloudaudit.googleapis.com%2Factivity\"","includeChildren":true}]' ;;
  *"logging sinks list --organization"*) printf '_Required\tlogging.googleapis.com/organizations/123456789012/locations/global/buckets/_Required\n_Default\tlogging.googleapis.com/organizations/123456789012/locations/global/buckets/_Default\nabstract-org-audit-sink\tpubsub.googleapis.com/projects/acme-security-logging/topics/abstract-audit-logs\n' ;;
esac
exit 0
"""


def run_full(tmp_path, *args, state=None, gcloud=GCLOUD, curl="#!/usr/bin/env bash\necho '{}'\n"):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "gcloud").write_text(gcloud); (b / "gcloud").chmod(0o755)
    (b / "curl").write_text(curl); (b / "curl").chmod(0o755)
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path)}
    if state:
        (tmp_path / ".abstract-gcp-setup.env").write_text(state)
    r = subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=120,
                       stdin=subprocess.DEVNULL)
    r.stdout = re.sub(r"\x1b\[[0-9;]*m", "", r.stdout)
    return r


def run(tmp_path, *args, **kw):
    return run_full(tmp_path, *args, **kw).stdout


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
    # Round 2 M1: the identity services are routed by identity_access. data_access_services is read only
    # with data_access_all, which these defaults do not have, so advising it routed nothing (the F1 loop).
    r = recs(out)
    assert 'add "identity_access"' in r, r
    assert_data_access_services_only_with_data_access_all(r)


def assert_data_access_services_only_with_data_access_all(text):
    for line in text.splitlines():
        if "data_access_services" in line:
            assert "data_access_all" in line, line


def test_no_abstract_sink_recommends_identity_access(tmp_path):
    stub = with_identity(AUDITED).replace('case "$*" in', 'case "$*" in\n  *"logging sinks list --organization"*json*) echo \'[]\' ;;', 1)
    r = recs(run(tmp_path, gcloud=stub))
    assert "identity_access" in r, r
    assert_data_access_services_only_with_data_access_all(r)


def test_identity_audit_recommendations_name_both_switches(tmp_path):
    # Round 2 n15: switch 1 alone generates the events and routes none of them.
    r = recs(run(tmp_path, gcloud=with_identity([("bigquery.googleapis.com", ["DATA_WRITE"])])))
    lines = [l for l in r.splitlines() if "iam.googleapis.com" in l or "sts.googleapis.com" in l]
    assert len(lines) == 2, r
    assert all("identity_access" in l and "log_categories" in l for l in lines), lines


def test_the_audit_does_not_say_admin_read_alone_records_signing(tmp_path):
    # Round 3 NM9: Google's table lists only GenerateAccessToken and SignJwt under ADMIN_READ; SignBlob and
    # GenerateIdToken are certain only with DATA_READ. The pass says exactly what ADMIN_READ alone audits.
    out = run(tmp_path, gcloud=with_identity(AUDITED, FORWARDS_BOTH))
    sec = " ".join(section(out, "Data Access Audit Logging", "Network Threat").split())
    assert "token minting and impersonation is AUDITED for GenerateAccessToken and SignJwt only (iam.googleapis.com, ADMIN_READ)" in sec, sec
    assert "lists GenerateAccessToken and SignJwt under ADMIN_READ, and GenerateIdToken, SignBlob and SignJwt under DATA_READ" in sec
    assert "to be sure of SignBlob and GenerateIdToken" in sec
    text = SCRIPT.read_text(encoding="utf-8")
    assert "(GenerateAccessToken, SignBlob, SignJwt) and STS\n  # ExchangeToken as ADMIN_READ" not in text


def test_with_data_read_too_the_audit_passes_token_minting_whole(tmp_path):
    out = run(tmp_path, gcloud=with_identity([("iam.googleapis.com", ["ADMIN_READ", "DATA_READ"]),
                                              ("sts.googleapis.com", ["ADMIN_READ"])], FORWARDS_BOTH))
    sec = " ".join(section(out, "Data Access Audit Logging", "Network Threat").split())
    assert "token minting and impersonation is AUDITED (iam.googleapis.com, ADMIN_READ and DATA_READ)" in sec, sec
    assert "for GenerateAccessToken and SignJwt only" not in sec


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


# ---- signoff round 1: a failed read is "could not check", never an absence (F20) --------------------
DENIED = 'echo "ERROR: (gcloud) PERMISSION_DENIED: the caller does not have permission" >&2; exit 1 ;;'


def stub(*arms, base=GCLOUD):
    """The default gcloud stub with extra case arms tried first."""
    return base.replace('case "$*" in', 'case "$*" in\n' + "\n".join(f"  {a}" for a in arms), 1)


def logging_stub(*arms):
    """A stub that also records every gcloud call, one per line."""
    return lambda log: stub(*arms).replace('case "$*" in', f'echo "$*" >> {log}\ncase "$*" in', 1)


def section(out, title, nxt):
    return out.split(title, 1)[1].split(nxt, 1)[0]


def recs(out):
    return out.split("Recommended Actions", 1)[1] if "Recommended Actions" in out else ""


def test_an_unreadable_iam_policy_is_not_data_access_disabled(tmp_path):
    out = run(tmp_path, gcloud=stub(f'*"organizations get-iam-policy"*) {DENIED}'))
    sec = section(out, "Data Access Audit Logging", "Network Threat")
    assert "Could not check Data Access audit logging" in sec and "PERMISSION_DENIED" in sec
    assert "DISABLED" not in sec and "NOT audited" not in sec
    assert "gcp-foundation-data-access-audit-logs" not in recs(out)


def test_the_network_checks_name_and_scope_the_project_they_read(tmp_path):
    log = tmp_path / "gcloud.log"
    out = run(tmp_path, gcloud=logging_stub()(log))
    calls = [l for l in log.read_text().splitlines()
             if "backend-services list" in l or "dns policies list" in l or "firewall-rules list" in l]
    assert len(calls) == 3 and all("--project=acme-security-logging" in c for c in calls), calls
    sec = section(out, "Network Threat", "Billing Account")
    assert "acme-security-logging" in sec
    assert "other projects were not checked" in sec


def test_an_unreadable_firewall_list_is_unchecked_not_unlogged(tmp_path):
    out = run(tmp_path, gcloud=stub(f'*"compute firewall-rules list"*) {DENIED}',
                                    f'*"dns policies list"*) {DENIED}',
                                    f'*"compute backend-services list"*) {DENIED}'))
    sec = section(out, "Network Threat", "Billing Account")
    assert "Could not check firewall rule logging in acme-security-logging" in sec
    assert "Could not check Cloud DNS query logging in acme-security-logging" in sec
    assert "Could not check backend service logging in acme-security-logging" in sec
    assert "Zero firewall rules" not in sec and "No Cloud DNS" not in sec
    r = recs(out)
    assert "firewall" not in r and "DNS Query Logging" not in r and "logConfig" not in r


def test_no_firewall_rules_is_not_rules_without_logging(tmp_path):
    out = run(tmp_path)   # the default stub lists no firewall rules
    sec = section(out, "Network Threat", "Billing Account")
    assert "No firewall rules in acme-security-logging" in sec
    out = run(tmp_path, gcloud=stub('*"compute firewall-rules list"*) printf "allow-ssh\\t\\ndeny-all\\tFalse\\n" ;;'))
    sec = section(out, "Network Threat", "Billing Account")
    assert "2 firewall rule(s) in acme-security-logging, none logged" in sec


def test_an_unreadable_scc_list_does_not_contradict_itself(tmp_path):
    # Evidence 01: section 3 said SCC "cannot be checked in advance", section 8 then reported a confident absence.
    out = run(tmp_path, gcloud=stub(f'*"scc notifications list"*) {DENIED}'))
    sec = section(out, "SCC Findings", "Audit Summary")
    assert "Could not check Security Command Center notification configs" in sec
    assert "No Security Command Center Notification Configs" not in sec
    assert "gcp-source-security-command-center-findings" not in recs(out)
    perms = section(out, "Permissions & Policy Governance", "Existing Log Sinks")
    assert "cannot be checked in advance" not in perms
    assert "permission to create" in perms


def test_an_unreadable_asset_feed_list_is_unchecked(tmp_path):
    out = run(tmp_path, gcloud=stub(f'*"asset feeds list"*) {DENIED}'))
    sec = section(out, "SCC Findings", "Audit Summary")
    assert "Could not check Cloud Asset Inventory feeds" in sec
    assert "No Cloud Asset Inventory" not in sec
    assert "gcp-source-asset-and-iam-changes" not in recs(out)


def test_an_unreadable_organization_list_is_not_no_organization(tmp_path):
    out = run(tmp_path, gcloud=stub(f'*"organizations list"*) {DENIED}'))
    assert "Could not list organizations" in out
    assert "No Google Cloud Organization detected" not in out


def test_an_unreadable_project_list_is_not_zero_projects(tmp_path):
    out = run(tmp_path, gcloud=stub(f'*"projects list"*) {DENIED}'))
    assert "Could not list projects" in out
    assert "Discovered 0" not in out


def test_unreadable_topics_and_billing_are_unchecked(tmp_path):
    out = run(tmp_path, gcloud=stub(f'*"pubsub topics list"*) {DENIED}', f'*"pubsub subscriptions list"*) {DENIED}',
                                    f'*"billing accounts list"*) {DENIED}'))
    assert "Could not check Pub/Sub topics in acme-security-logging" in out
    assert "Could not check Pub/Sub subscriptions in acme-security-logging" in out
    assert "Could not check billing accounts" in out


def test_an_unreadable_billing_sink_list_is_not_no_sink(tmp_path):
    out = run(tmp_path, gcloud=stub('*"billing accounts list"*) printf "billingAccounts/0000AA-1111BB-2222CC\\tMain\\n" ;;',
                                    f'*"logging sinks list --billing-account"*) {DENIED}'))
    assert "Could not check sinks on billing account 0000AA-1111BB-2222CC" in out
    assert "has NO log sink" not in out
    assert "gcp-source-billing-account-logs" not in recs(out)


def test_json_mode_still_exits_cleanly(tmp_path):
    r = run_full(tmp_path, "--json")
    assert r.returncode == 0, r.stderr[-400:]


# ---- F18: both key-creation constraints ------------------------------------------------------------
LEGACY = '*"org-policies describe iam.disableServiceAccountKeyCreation"*)'
MANAGED = '*"org-policies describe iam.managed.disableServiceAccountKeyCreation"*)'
MANAGED_ON = """echo '{"name":"projects/1/policies/iam.managed.disableServiceAccountKeyCreation","spec":{"rules":[{"enforce":true}]}}' ;;"""
MANAGED_OFF = """echo '{"name":"projects/1/policies/iam.managed.disableServiceAccountKeyCreation","spec":{"rules":[{"enforce":false}]}}' ;;"""


def key_section(out):
    return section(out, "Permissions & Policy Governance", "Existing Log Sinks")


def test_the_managed_key_constraint_enforced_is_a_blocker(tmp_path):
    out = run(tmp_path, gcloud=stub(f"{LEGACY} echo ;;", f"{MANAGED} {MANAGED_ON}"))
    sec = key_section(out)
    assert "iam.managed.disableServiceAccountKeyCreation is ENFORCED" in sec
    assert "allows Service Account key creation" not in sec
    assert re.search(r"✗ .*iam.managed.disableServiceAccountKeyCreation is ENFORCED", sec)


def test_the_legacy_key_constraint_enforced_is_a_blocker_even_if_the_managed_lookup_fails(tmp_path):
    out = run(tmp_path, gcloud=stub(f"{LEGACY} echo True ;;", f"{MANAGED} {DENIED}"))
    sec = key_section(out)
    assert re.search(r"✗ .*iam.disableServiceAccountKeyCreation is ENFORCED", sec)
    assert "allows Service Account key creation" not in sec


def test_both_key_constraints_off_pass_and_name_both(tmp_path):
    out = run(tmp_path, gcloud=stub(f"{LEGACY} echo ;;", f"{MANAGED} {MANAGED_OFF}"))
    sec = key_section(out)
    m = re.search(r"✓ (.*allows Service Account key creation.*)", sec)
    assert m and "iam.disableServiceAccountKeyCreation" in m.group(1) \
        and "iam.managed.disableServiceAccountKeyCreation" in m.group(1)


def test_a_failed_key_constraint_lookup_is_unknown_not_allowed(tmp_path):
    for arms in ((f"{LEGACY} echo ;;", f"{MANAGED} {DENIED}"), (f"{LEGACY} {DENIED}", f"{MANAGED} {MANAGED_OFF}")):
        out = run(tmp_path, gcloud=stub(*arms))
        sec = key_section(out)
        assert "allows Service Account key creation" not in sec
        assert "Could not check whether an org policy blocks Service Account key creation" in sec
        assert "ENFORCED" not in sec


# ---- F34: list each organization sink, flag the audit exporters --------------------------------------
SINKS = ('[{"name":"_Default","destination":"logging.googleapis.com/organizations/1/locations/global/buckets/_Default"},'
         '{"name":"siem-audit","destination":"bigquery.googleapis.com/projects/p/datasets/d",'
         '"filter":"logName:\\"cloudaudit.googleapis.com%2Factivity\\"\\nOR logName:\\"cloudaudit.googleapis.com%2Fpolicy\\"","includeChildren":true},'
         '{"name":"vpc-flows","destination":"storage.googleapis.com/flow-archive",'
         '"filter":"logName:\\"compute.googleapis.com%2Fvpc_flows\\"","includeChildren":true},'
         '{"name":"everything","destination":"pubsub.googleapis.com/projects/p/topics/all","disabled":true}]')


def test_each_organization_sink_is_listed_and_audit_exporters_flagged(tmp_path):
    out = run(tmp_path, gcloud=stub(f"""*"logging sinks list --organization"*json*) echo '{SINKS}' ;;"""))
    sec = section(out, "Existing Log Sinks", "Data Access Audit Logging")
    assert "Found 3 Organization-level log sink(s)" in sec
    assert "_Default" not in sec
    lines = {n: l for l in sec.splitlines() for n in ("siem-audit", "vpc-flows", "everything") if n in l}
    assert "bigquery.googleapis.com/projects/p/datasets/d" in lines["siem-audit"]
    assert "exports audit logs" in lines["siem-audit"]
    assert "exports audit logs" not in lines["vpc-flows"] and "vpc_flows" in sec
    assert "disabled" in lines["everything"] and "no filter" in sec
    assert "\\n" not in sec    # a multi-line filter is summarised on one line


def test_an_unreadable_sink_list_is_not_no_sinks(tmp_path):
    out = run(tmp_path, gcloud=stub(f'*"logging sinks list --organization"*) {DENIED}'))
    sec = section(out, "Existing Log Sinks", "Data Access Audit Logging")
    assert "Could not check organization sinks" in sec
    assert "No Organization-level log sinks" not in sec
    assert "gcp-source-audit-logs-organization" not in recs(out)


# ---- F6: logs the managed GCP parser does not store yet --------------------------------------------
def test_network_recommendations_say_abstract_does_not_store_them_yet(tmp_path):
    out = run(tmp_path, gcloud=stub('*"compute firewall-rules list"*) printf "deny-all\\tFalse\\n" ;;',
                                    '*"compute backend-services list"*) printf "web\\tFalse\\n" ;;'))
    r = recs(out)
    for key in ("DNS Query Logging", "firewall rules", "logConfig", "gcp-source-security-command-center-findings",
                "gcp-source-asset-and-iam-changes"):
        line = next(l for l in r.splitlines() if key in l)
        assert "not stored" in line, line


def test_a_disabled_pubsub_sink_does_not_choose_the_project(tmp_path):
    out = run(tmp_path, gcloud=stub(f"""*"logging sinks list --organization"*json*) echo '{SINKS}' ;;"""))
    assert "inspection target project: p " not in out
    assert "inspection target project: absec-log-old" in out


def test_no_visible_billing_account_is_not_assessed_not_silence(tmp_path):
    # Round 2 n17: evidence-round2/01 showed section 7 as an empty heading, which reads as "nothing wrong".
    out = run(tmp_path)          # the default stub lists no billing account
    sec = section(out, "Billing Account Telemetry", "SCC Findings")
    assert "not assessed" in sec and "roles/billing.viewer" in sec, sec


def test_a_billing_account_without_a_sink_uses_the_sanctioned_sentence(tmp_path):
    out = run(tmp_path, gcloud=stub('*"billing accounts list"*) printf "billingAccounts/0X0X0X-0X0X0X-0X0X0X\\tMain\\n" ;;',
                                    '*"logging sinks list --billing-account"*) ;;'))
    sec = " ".join(section(out, "Billing Account Telemetry", "SCC Findings").split())
    assert "a billing account is a separate resource" in sec and "invisible" not in sec, sec
