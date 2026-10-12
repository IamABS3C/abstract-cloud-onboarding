"""Step 4 and sink_routes.py: does an existing sink route what the answers need? (review F4, F7, F13)

A false "covered" loses audit logs for good (a sink has no backfill); a false "missing" only adds a redundant
OR alternative. So every ambiguous filter reads as NOT routed. The filters below are captured, not authored:
EVIDENCE is the live Terraform-built org sink's filter from the 2026-10-11 sign-off run (evidence 03,
verbatim), and IDENTITY_ACCESS is the clause log_catalog.tf builds for the identity_access category.
gcloud and curl are stubbed; nothing touches Google Cloud.
"""
import os
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh"
ROUTES = REPO / "tools" / "gcp-guided-setup" / "sink_routes.py"

EVIDENCE = ('(logName:"cloudaudit.googleapis.com%2Factivity")\n  OR (logName:"cloudaudit.googleapis.com%2Fsystem_event")\n'
            '  OR (logName:"cloudaudit.googleapis.com%2Fpolicy")\n'
            '  OR (logName:"cloudaudit.googleapis.com%2Factivity" AND protoPayload.serviceName=("k8s.io" OR "container.googleapis.com"))\n'
            '  OR (logName:"compute.googleapis.com%2Ffirewall")\n  OR (logName:"dns.googleapis.com%2Fdns_queries")\n'
            '  OR (logName:"cloudaudit.googleapis.com%2Fdata_access" AND protoPayload.serviceName=("bigquery.googleapis.com" '
            'OR "storage.googleapis.com" OR "cloudkms.googleapis.com"))')
IDENTITY_ACCESS = ('(logName:"cloudaudit.googleapis.com%2Fdata_access" AND protoPayload.serviceName=("iamcredentials.googleapis.com" '
                   'OR "sts.googleapis.com" OR "login.googleapis.com" OR "iap.googleapis.com"))')
BASE = ('logName:"cloudaudit.googleapis.com%2Factivity" OR logName:"cloudaudit.googleapis.com%2Fsystem_event" '
        'OR logName:"cloudaudit.googleapis.com%2Fpolicy"')
FIVE = ("bigquery.googleapis.com", "storage.googleapis.com", "cloudkms.googleapis.com",
        "iamcredentials.googleapis.com", "sts.googleapis.com")


def da(*services):
    return ' OR (logName:"cloudaudit.googleapis.com%2Fdata_access" AND protoPayload.serviceName=(' + \
        " OR ".join(f'"{s}"' for s in services) + "))"


WANT = BASE + da(*FIVE)        # what the script's filter() builds for the default answers


def sink_routes(*args):
    r = subprocess.run(["python3", str(ROUTES), *args], capture_output=True, text=True, check=True)
    return r.stdout.strip()


def missing(have, want=WANT):
    return sink_routes("--missing", have, want)


# ── sink_routes.py --missing: clause by clause, never by substring ──────────────────────────────────
def test_an_empty_filter_routes_everything_and_misses_nothing():
    assert missing("") == ""


def test_the_live_terraform_filter_misses_only_the_identity_services():
    out = missing(EVIDENCE)
    assert "iamcredentials.googleapis.com" in out and "sts.googleapis.com" in out
    assert "bigquery" not in out and "activity" not in out and "system_event" not in out


def test_a_restricted_activity_clause_does_not_cover_all_admin_activity():
    # activity AND serviceName="k8s.io" routes only GKE's admin events; the old substring test passed it.
    have = '(logName:"cloudaudit.googleapis.com%2Factivity" AND protoPayload.serviceName="k8s.io")'
    assert 'logName:"cloudaudit.googleapis.com%2Factivity"' in missing(have)


def test_a_negated_clause_covers_nothing():
    have = 'NOT logName:"cloudaudit.googleapis.com%2Factivity" OR logName:"cloudaudit.googleapis.com%2Fsystem_event"'
    out = missing(have)
    assert "%2Factivity" in out and "%2Fsystem_event" not in out


def test_a_data_access_clause_with_an_extra_condition_routes_nothing():
    f = '(logName:"cloudaudit.googleapis.com%2Fdata_access" AND resource.type="gcs_bucket")'
    assert sink_routes(f, "storage.googleapis.com") == "storage.googleapis.com"


def test_identity_access_from_terraform_covers_the_identity_services():
    out = missing(EVIDENCE + "\n  OR " + IDENTITY_ACCESS)
    assert out == ""


def test_services_split_across_alternatives_count_as_a_set():
    have = BASE + da("bigquery.googleapis.com", "sts.googleapis.com") + da("storage.googleapis.com", "cloudkms.googleapis.com",
                                                                            "iamcredentials.googleapis.com", "extra.googleapis.com")
    assert missing(have) == ""


@pytest.mark.parametrize("have", ["", EVIDENCE, BASE, 'logName:"cloudaudit.googleapis.com%2Factivity"',
                                  '(logName:"cloudaudit.googleapis.com%2Factivity" AND protoPayload.serviceName="k8s.io")'])
def test_adding_what_is_missing_leaves_nothing_missing(have):
    out = missing(have)
    if have and out:
        assert missing(f"({have}) OR {out}") == ""


def test_the_legacy_call_is_unchanged():
    assert sink_routes(EVIDENCE, "storage.googleapis.com", "iamcredentials.googleapis.com", "sts.googleapis.com") == \
        "iamcredentials.googleapis.com sts.googleapis.com"


# ── sink_routes.py --tfvars: additive advice for a Terraform-managed sink (round 2: M1, n7) ───────
def tfvars(have, want=WANT):
    return sink_routes("--tfvars", have, want)


def test_identity_services_are_advised_as_identity_access_never_data_access_services():
    out = tfvars(EVIDENCE)
    assert 'add "identity_access"' in out
    assert "data_access_services" not in out


def test_the_advice_adds_to_data_access_services_and_keeps_what_the_sink_routes():
    # n7, measured: a sink routing secretmanager and bigquery through data_access_all was told to
    # "set data_access_services = [the five]", and the next apply would drop secretmanager for good.
    have = BASE + da("secretmanager.googleapis.com", "bigquery.googleapis.com")
    out = tfvars(have)
    assert " set " not in f" {out} " and "= [" not in out, out
    assert "secretmanager.googleapis.com" in out, out
    line = next(l for l in out.splitlines() if "data_access_services" in l)
    assert '"storage.googleapis.com"' in line and '"cloudkms.googleapis.com"' in line
    assert '"bigquery.googleapis.com"' not in line.split("keep")[0]      # already routed: not added again
    assert 'add "data_access_all"' not in out                               # already there


def test_data_access_all_is_advised_only_when_the_sink_has_none():
    out = tfvars(BASE, BASE + da("storage.googleapis.com"))
    assert 'log_categories: add "data_access_all"' in out
    # identity_access is not data_access_all: a sink with only that still needs it
    out = tfvars(BASE + " OR " + IDENTITY_ACCESS, BASE + da("storage.googleapis.com"))
    assert 'log_categories: add "data_access_all"' in out


@pytest.mark.parametrize("have", [EVIDENCE, BASE, BASE + " OR " + IDENTITY_ACCESS, BASE + da("secretmanager.googleapis.com"),
                                  BASE + da("bigquery.googleapis.com", "iamcredentials.googleapis.com")])
def test_data_access_services_is_never_advised_without_data_access_all(have):
    out = tfvars(have)
    for line in out.splitlines():
        if "data_access_services" in line:
            assert "data_access_all" in line, line


# ── allServices (F7) ───────────────────────────────────────────────────────────────────────────────
def test_all_services_is_routed_only_by_an_unrestricted_data_access_clause():
    assert sink_routes(BASE + da("allServices"), "allServices") == "allServices"
    assert sink_routes(BASE + ' OR logName:"cloudaudit.googleapis.com%2Fdata_access"', "allServices") == ""


# ── the script: step 4 in check mode ───────────────────────────────────────────────────────────────
DEST = "pubsub.googleapis.com/projects/acme-security-logging/topics/abstract-audit-logs"


def step(tmp_path, n, sink_filter, services=",".join(FIVE[:3]) + ",iam.googleapis.com,sts.googleapis.com",
         description="", exclusions="{}", filter_fails=False, extra="", stub=""):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (tmp_path / "filter").write_text(sink_filter)
    (tmp_path / "excl").write_text(exclusions)
    filt = "echo 'ERROR: UNAVAILABLE' >&2; exit 1" if filter_fails else f"cat {tmp_path / 'filter'}"
    (b / "gcloud").write_text(f"""#!/usr/bin/env bash
echo "$*" >> {tmp_path / 'calls'}
case "$*" in{stub}
  *"config get-value account"*) echo admin@example.com ;;
  *"auth print-access-token"*) echo token ;;
  *"sinks describe"*"value(filter)"*) {filt} ;;
  *"sinks describe"*"value(destination)"*) echo {DEST} ;;
  *"sinks describe"*"value(includeChildren)"*) echo True ;;
  *"sinks describe"*"value(description)"*) echo '{description}' ;;
  *"sinks describe"*"exclusions"*) cat {tmp_path / 'excl'} ;;
esac
exit 0
""")
    (b / "curl").write_text("#!/usr/bin/env bash\nprintf '{\"etag\":\"e1\",\"auditConfigs\":[]}\\n200'\n")
    for f in ("gcloud", "curl"):
        (b / f).chmod(0o755)
    state = tmp_path / "answers.env"
    state.write_text("ORG_ID=123456789012\nSCOPE=organization\nSCOPE_ID=123456789012\nLOG_PROJECT=acme-security-logging\n"
                     f"TOPIC=abstract-audit-logs\nSINK=abstract-org-audit-sink\nDATA_ACCESS=yes\nDA_SERVICES={services}\n"
                     "DA_TYPES=ADMIN_READ,DATA_WRITE\n" + extra)
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "HOME": str(tmp_path)}
    r = subprocess.run(["bash", str(SCRIPT), "--state", str(state), "--step", str(n), "--check"],
                       env=env, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    return re.sub(r"\x1b\[[0-9;]*m", "", r.stdout + r.stderr), (tmp_path / "calls").read_text()


def test_step_4_never_offers_to_rewrite_an_empty_filter(tmp_path):
    out, _ = step(tmp_path, 4, "")
    assert "does not yet route" not in out and "sinks update" not in out
    assert "routes every log" in out


def test_step_4_flags_a_restricted_filter(tmp_path):
    out, _ = step(tmp_path, 4, '(logName:"cloudaudit.googleapis.com%2Factivity" AND protoPayload.serviceName="k8s.io")')
    assert "routes everything these answers need" not in out
    assert "the sink does not yet route" in out


def test_step_4_adds_only_the_missing_services_to_the_live_filter(tmp_path):
    out, _ = step(tmp_path, 4, EVIDENCE)
    line = next(l for l in out.splitlines() if "the sink does not yet route:" in l)
    assert '"iamcredentials.googleapis.com"' in line and '"sts.googleapis.com"' in line
    assert "bigquery" not in line


def test_a_sink_terraform_manages_gets_a_tfvars_change_not_an_update(tmp_path):
    out, _ = step(tmp_path, 4, EVIDENCE, description="managed-by: abstract-cloud-templates (terraform)")
    assert "sinks update" not in out
    assert "managed by Terraform" in out and "identity_access" in out


def test_step_4_names_exclusions_on_the_sink(tmp_path):
    out, _ = step(tmp_path, 4, WANT, exclusions='{"exclusions":[{"name":"drop-gke","filter":"resource.type=k8s_container"}]}')
    assert "exclusion" in out and "drop-gke" in out


def test_a_filter_it_could_not_read_is_not_an_empty_filter(tmp_path):
    out, _ = step(tmp_path, 4, "", filter_fails=True)
    assert "routes every log" not in out and "could not read the filter" in out


def test_all_services_builds_an_unrestricted_data_access_clause(tmp_path):
    out, _ = step(tmp_path, 4, BASE, services="allServices")
    line = next(l for l in out.splitlines() if "the sink does not yet route:" in l)
    assert 'logName:"cloudaudit.googleapis.com%2Fdata_access"' in line and "allServices" not in line


def test_switch_2_for_all_services_needs_an_unrestricted_clause(tmp_path):
    out, _ = step(tmp_path, 6, BASE + da("allServices"), services="allServices")
    assert "switch 2 is off for: allServices" in out


def test_the_subscription_retries_like_the_terraform_template(tmp_path):
    # Review minor (architect a): _modules/log-export/main.tf sets retry_policy 10s-600s; the script set none.
    out, _ = step(tmp_path, 4, WANT, stub='\n  *"subscriptions describe"*) exit 1 ;;')
    line = next(l for l in out.splitlines() if "subscriptions create" in l)
    assert "--min-retry-delay=10s" in line and "--max-retry-delay=600s" in line


def test_a_sink_with_no_exclusions_is_not_flagged(tmp_path):
    # Measured 2026-10-11 against a real org: `gcloud logging sinks describe --format='json(exclusions)'` prints the
    # literal `null` when a sink has no exclusions. Read as an error, it flagged every sink as "(unreadable)".
    out, _ = step(tmp_path, 4, WANT, exclusions="null")
    assert "has exclusions" not in out and "(unreadable)" not in out, out


# ── Round 2 m1, n4: an adopted sink's other clauses, and a sink Terraform may manage ────────────────
def test_non_audit_clauses_are_listed():
    out = sink_routes("--non-audit", EVIDENCE)
    assert "compute.googleapis.com%2Ffirewall" in out and "dns.googleapis.com%2Fdns_queries" in out
    assert "cloudaudit" not in out
    assert sink_routes("--non-audit", WANT) == ""


# Round 3 NM6: "names cloudaudit" is not "selects only audit logs". A negated audit clause routes every OTHER log
# (a common "everything except Data Access" filter), and a substring test passed it as audit.
NEGATED = ['NOT logName:"cloudaudit.googleapis.com%2Fdata_access"',
           BASE + ' OR -logName:"cloudaudit.googleapis.com"',
           BASE + ' OR (NOT logName:"cloudaudit.googleapis.com%2Fdata_access" AND severity>=ERROR)',
           BASE + ' OR (logName:"cloudaudit.googleapis.com%2Factivity" OR NOT logName:"cloudaudit.googleapis.com%2Fpolicy")']
NARROWED_AUDIT = [BASE + ' OR (logName:"cloudaudit.googleapis.com%2Factivity" AND resource.type="gce_instance")',
                  'logName="organizations/123/logs/cloudaudit.googleapis.com%2Factivity"',
                  'log_id("cloudaudit.googleapis.com/data_access") AND severity>=WARNING',
                  '(logName:"cloudaudit.googleapis.com%2Factivity" OR logName:"cloudaudit.googleapis.com%2Fpolicy") AND NOT resource.type="k8s_container"']


def test_a_negated_audit_clause_is_listed_as_not_audit():
    for f in NEGATED:
        out = sink_routes("--non-audit", f)
        assert out and ("NOT logName" in out or "-logName" in out), (f, out)


def test_an_audit_clause_that_is_only_narrowed_is_not_listed():
    for f in NARROWED_AUDIT:
        assert sink_routes("--non-audit", f) == "", f


def test_an_adopted_sink_with_no_filter_is_a_warning_not_a_pass(tmp_path):
    # Round 3 NM7: no filter routes the whole scope's logs to Abstract's subscription, where the managed parser
    # discards everything that is not an audit log. That was a green tick; the non-audit warning never ran.
    out, calls = step(tmp_path, 4, "")
    assert "✓ sink abstract-org-audit-sink has no filter" not in out
    line = next(l for l in out.splitlines() if "has no filter" in l)
    assert line.lstrip().startswith("!"), line
    assert "Abstract's managed GCP parser keeps only Cloud Audit Log records" in out
    assert 'replace its filter with: logName:"cloudaudit.googleapis.com%2Factivity"' in out   # what to replace it with
    assert not any("sinks update" in c for c in calls.splitlines())        # check mode: nothing changed


def test_step_4_warns_about_clauses_that_are_not_audit_logs(tmp_path):
    out, calls = step(tmp_path, 4, EVIDENCE)
    line = next(l for l in out.splitlines() if "not Cloud Audit Logs" in l)
    assert "compute.googleapis.com%2Ffirewall" in line and "gcp-source-network-threat-logs" in line
    assert not any("sinks update" in c for c in calls.splitlines())        # check mode: nothing changed


def test_step_4_says_nothing_about_an_audit_only_filter(tmp_path):
    out, _ = step(tmp_path, 4, WANT)
    assert "not Cloud Audit Logs" not in out


def test_a_sink_with_the_terraform_layout_gets_the_tfvars_advice_too(tmp_path):
    # n4, evidence-round2 03: a sink Terraform built before the managed-by marker existed. Its filter carries the
    # module's "\n  OR " join; step 4 offered only `sinks update`, which the next apply reverts.
    out, _ = step(tmp_path, 4, EVIDENCE)
    assert "may be managed by Terraform" in out and 'add "identity_access"' in out
    assert "managed-by marker" in out


def test_a_sink_this_setup_created_is_not_called_terraform(tmp_path):
    out, _ = step(tmp_path, 4, BASE, extra="SINK_CREATED_AT=1700000000\n")
    assert "the sink does not yet route" in out and "may be managed by Terraform" not in out


def test_a_sink_with_the_template_default_name_that_this_setup_did_not_create_may_be_terraform(tmp_path):
    out, _ = step(tmp_path, 4, BASE)
    assert "may be managed by Terraform" in out
