"""The Google Cloud template pages, against the re-check of 2026-10-12
(report-output/template-pages-review-2026-10-12/LEDGER-gcp-recheck.md and minors-gcp-recheck.json).

Each test names the ledger item it holds in place. The role test reads the Terraform itself: a page that lists
fewer roles than its code needs sends a deployer who took the --grant roles back into PERMISSION_DENIED partway
through an apply (G20).
"""
import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[3]
GCP = REPO / "templates" / "gcp"
TEMPLATES = sorted(p.parent for p in GCP.glob("gcp-*/template.yml"))
RESOURCE = re.compile(r'^resource "(\w+)" "\w+" \{\n(.*?)^\}', re.M | re.S)

# ── G20: every resource type a template's code creates maps to a deployer role its template.yml lists ─────────
# (role, the `where` it must be listed on): the role string is matched as a substring, so an entry reading
# "roles/A or roles/B (some.permission)" satisfies a requirement on the permission it names.
_ORG, _FOLDER, _PROJ, _LOG = "the organization", "the folder", "the project", "the logging project"
NEEDS = {
    "google_logging_organization_sink": [("roles/logging.configWriter", _ORG)],
    "google_logging_folder_sink": [("roles/logging.configWriter", _FOLDER)],
    "google_logging_project_sink": [("roles/logging.configWriter", _PROJ)],
    "google_logging_billing_account_sink": [("roles/logging.configWriter", "the billing account")],
    "google_pubsub_topic": [("roles/pubsub.admin", _LOG)],
    "google_pubsub_subscription": [("roles/pubsub.admin", _LOG)],
    "google_pubsub_topic_iam_member": [("roles/pubsub.admin", _LOG)],
    "google_pubsub_subscription_iam_member": [("roles/pubsub.admin", _LOG)],
    "google_storage_bucket": [("roles/storage.admin", _LOG)],
    "google_storage_bucket_iam_member": [("roles/storage.admin", _LOG), ("roles/storage.admin", "each bucket")],
    "google_storage_notification": [("roles/storage.admin", "each bucket")],
    "google_service_account": [("roles/iam.serviceAccountAdmin", _LOG)],
    # Create reads which APIs are on and enables only the ones still off (provider source,
    # resource_google_project_service.go), but reading and enabling both need Service Usage rights.
    "google_project_service": [("roles/serviceusage.serviceUsageAdmin", _LOG)],
    "google_project_service_identity": [("roles/serviceusage.serviceUsageAdmin", _LOG)],
    "google_project": [("roles/resourcemanager.projectCreator", "the organization or folder")],
    "google_organization_iam_audit_config": [("resourcemanager.organizations.setIamPolicy", _ORG)],
    "google_folder_iam_audit_config": [("resourcemanager.folders.setIamPolicy", _FOLDER)],
    "google_project_iam_audit_config": [("resourcemanager.projects.setIamPolicy", _PROJ)],
    "google_scc_v2_organization_notification_config": [("roles/securitycenter.notificationConfigEditor", _ORG)],
    "google_cloud_asset_organization_feed": [("roles/cloudasset.owner", _ORG)],
    "google_monitoring_alert_policy": [("roles/monitoring.editor", _LOG)],
    "google_kms_crypto_key_iam_member": [("roles/cloudkms.admin", "the kms key")],
}
NOT_GOOGLE = {"terraform_data"}
# Resources a template never creates, whatever the page says, with the reason.
NEVER = {"create_service_account_key": "no template exposes it, and its default is false: the key is made with gcloud"}


def _resources(tdir):
    """(type, count expression) for every resource in the template's own .tf files and the modules it calls."""
    files = list(tdir.glob("*.tf"))
    for tf in list(files):
        for mod in re.findall(r'source\s*=\s*"\.\./_modules/([\w-]+)"', tf.read_text(encoding="utf-8")):
            files += sorted((GCP / "_modules" / mod).glob("*.tf"))
    for f in files:
        for typ, body in RESOURCE.findall(f.read_text(encoding="utf-8")):
            m = re.search(r"^\s*count\s*=\s*(.+)$", body, re.M)
            yield typ, (m.group(1) if m else "")


def _required(tdir, raw):
    scope = raw["scope"].replace("-", "_")
    for typ, count in _resources(tdir):
        if typ in NOT_GOOGLE or any(v in count for v in NEVER):
            continue
        m = re.search(r'var\.sink_scope == "(\w+)"', count)
        if m and m.group(1) != scope:
            continue                       # the log-export module makes the sink for the template's scope only
        yield typ


@pytest.mark.parametrize("tdir", TEMPLATES, ids=lambda p: p.name)
def test_g20_every_resource_the_code_creates_has_its_deployer_role_listed(tdir):
    raw = yaml.safe_load((tdir / "template.yml").read_text(encoding="utf-8"))
    deployer = [p for p in raw.get("permissions", []) if str(p["why"]).startswith("Deployer")]
    missing = []
    for typ in sorted(set(_required(tdir, raw))):
        assert typ in NEEDS, f"{tdir.name}: no role is mapped for {typ}; add it to NEEDS"
        if not any(role in p["role"] and p["where"].lower().startswith(where)
                   for role, where in NEEDS[typ] for p in deployer):
            missing.append((typ, NEEDS[typ][0]))
    assert missing == [], f"{tdir.name}: {missing}"


def test_g20_the_role_test_reads_the_resources_the_ledger_named():
    # The control: the archive's organization sink and the SCC and asset Pub/Sub resources are what the
    # ledger found missing, so the scan must see them.
    raw = lambda n: yaml.safe_load((GCP / n / "template.yml").read_text(encoding="utf-8"))
    assert "google_logging_organization_sink" in set(_required(GCP / "gcp-archive-log-bucket", raw("gcp-archive-log-bucket")))
    for n in ("gcp-source-security-command-center-findings", "gcp-source-asset-and-iam-changes"):
        assert {"google_pubsub_topic", "google_pubsub_subscription"} <= set(_required(GCP / n, raw(n)))
    # And the scope filter keeps one sink per log-export template.
    sinks = [t for t in _required(GCP / "gcp-source-audit-logs-folder", raw("gcp-source-audit-logs-folder")) if "_sink" in t]
    assert sinks == ["google_logging_folder_sink"]
