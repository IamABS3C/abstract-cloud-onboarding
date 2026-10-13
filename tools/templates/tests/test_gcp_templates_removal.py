"""How each Google Cloud tutorial tells a customer to remove what Terraform built.

The commands use the guided setup's answers ($ORG_ID, $SCOPE_ID, $LOG_PROJECT) or an uppercase placeholder: a shell
reads <org-id> as a redirection. The topic, the subscription and the sink carry a hard-coded prevent_destroy, so a bare `terraform destroy`
is refused (docs/public/gcp/VERIFIED.md records the refusal). The tutorials must give the procedure that
works. The expected addresses are written out here by hand, as an oracle independent of the generator.
"""
from pathlib import Path

import pytest

from tools.templates import generate
from tools.templates.model import load_template

GCP = Path(__file__).resolve().parents[3] / "templates" / "gcp"
LE = "module.log_export"

PROTECTED = {
    "gcp-source-audit-logs-organization": (
        [f"{LE}.google_pubsub_topic.abstract", f"{LE}.google_pubsub_subscription.abstract",
         f"{LE}.google_logging_organization_sink.abstract[0]"],
        ["gcloud logging sinks delete abstract-org-audit-sink --organization=\"$ORG_ID\"",
         "gcloud pubsub subscriptions delete abstract-audit-logs-sub --project=\"$LOG_PROJECT\"",
         "gcloud pubsub topics delete abstract-audit-logs --project=\"$LOG_PROJECT\""]),
    "gcp-source-audit-logs-folder": (
        [f"{LE}.google_pubsub_topic.abstract", f"{LE}.google_pubsub_subscription.abstract",
         f"{LE}.google_logging_folder_sink.abstract[0]"],
        ["gcloud logging sinks delete abstract-org-audit-sink --folder=\"$SCOPE_ID\"",
         "gcloud pubsub subscriptions delete abstract-audit-logs-sub --project=\"$LOG_PROJECT\"",
         "gcloud pubsub topics delete abstract-audit-logs --project=\"$LOG_PROJECT\""]),
    "gcp-source-audit-logs-project": (
        [f"{LE}.google_pubsub_topic.abstract", f"{LE}.google_pubsub_subscription.abstract",
         f"{LE}.google_logging_project_sink.abstract[0]"],
        ["gcloud logging sinks delete abstract-org-audit-sink --project=\"$SCOPE_ID\"",
         "gcloud pubsub subscriptions delete abstract-audit-logs-sub --project=\"$LOG_PROJECT\"",
         "gcloud pubsub topics delete abstract-audit-logs --project=\"$LOG_PROJECT\""]),
    "gcp-source-billing-account-logs": (
        [f"{LE}.google_pubsub_topic.abstract", f"{LE}.google_pubsub_subscription.abstract",
         f"{LE}.google_logging_billing_account_sink.abstract[0]"],
        ["gcloud logging sinks delete abstract-billing-audit-sink --billing-account=BILLING_ACCOUNT_ID",
         "gcloud pubsub subscriptions delete abstract-billing-audit-logs-sub --project=\"$LOG_PROJECT\"",
         "gcloud pubsub topics delete abstract-billing-audit-logs --project=\"$LOG_PROJECT\""]),
    "gcp-source-network-threat-logs": (
        [f"{LE}.google_pubsub_topic.abstract", f"{LE}.google_pubsub_subscription.abstract",
         f"{LE}.google_logging_organization_sink.abstract[0]"],
        ["gcloud logging sinks delete abstract-network-threats-sink --organization=\"$ORG_ID\"",
         "gcloud pubsub subscriptions delete abstract-network-threats-sub --project=\"$LOG_PROJECT\"",
         "gcloud pubsub topics delete abstract-network-threats --project=\"$LOG_PROJECT\""]),
    "gcp-source-asset-and-iam-changes": (
        ["module.asset_inventory.google_pubsub_topic.assets", "module.asset_inventory.google_pubsub_subscription.assets"],
        ["gcloud pubsub subscriptions delete abstract-asset-changes-sub --project=\"$LOG_PROJECT\"",
         "gcloud pubsub topics delete abstract-asset-changes --project=\"$LOG_PROJECT\""]),
}


def tutorial(tid: str) -> str:
    return generate.expected_files(load_template(GCP / tid))["TUTORIAL.md"]


@pytest.mark.parametrize("tid", sorted(PROTECTED))
def test_removal_takes_the_protected_resources_out_of_state_first(tid):
    text = tutorial(tid)
    addresses, deletes = PROTECTED[tid]
    rm = text.index("terraform state rm")
    line = text[rm:text.index("\n", rm)]
    for a in addresses:
        assert f"'{a}'" in line, (tid, a)
    destroy = text.index("terraform destroy", rm)
    at = destroy
    for cmd in deletes:   # sink first, then subscription, then topic
        nxt = text.index(cmd, at)
        assert nxt > at, (tid, cmd)
        at = nxt
    assert "prevent_destroy" in text


@pytest.mark.parametrize("tid", sorted(PROTECTED))
def test_no_section_offers_a_bare_destroy_that_will_be_refused(tid):
    text = tutorial(tid)
    assert "run `terraform destroy` in this folder" not in text, tid


def test_the_data_access_tutorial_offboards_with_state_rm():
    text = tutorial("gcp-foundation-data-access-audit-logs")
    assert "terraform state rm 'module.audit_config'" in text
    assert "run `terraform destroy` in this folder" not in text


def test_the_derived_addresses_are_the_oracle_addresses():
    for tid, (addresses, _) in PROTECTED.items():
        assert generate.protected_addresses(load_template(GCP / tid)) == addresses, tid


def test_a_variable_sink_scope_names_the_other_scopes_sinks():
    # network-threat takes sink_scope as a variable: the commands are for its default, organization, and a
    # folder or project sink needs its own address and flag, or the state rm matches nothing.
    text = tutorial("gcp-source-network-threat-logs")
    for address, flag in ((f"{LE}.google_logging_folder_sink.abstract[0]", "--folder=\"$SCOPE_ID\""),
                          (f"{LE}.google_logging_project_sink.abstract[0]", "--project=\"$SCOPE_ID\"")):
        assert f"`'{address}'` and `{flag}`" in text, address
    assert "default `sink_scope`" not in tutorial("gcp-source-audit-logs-organization")
