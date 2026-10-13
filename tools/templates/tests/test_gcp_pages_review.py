"""The Google Cloud template pages, against the customer-admin, security and technical-writer review of 2026-10-12
(report-output/template-pages-review-2026-10-12/LEDGER.md, section GCP, items G1 to G21 and the minors).

The rules the pages meet: no command changes customer infrastructure outside the Abstract pipeline; a command that
changes something is preceded by what it changes, where, and how to undo it; nothing vague; no hard-coded locations;
copy-safe blocks; no surprise switch from the guided script to Terraform; and claims match what Abstract keeps.
Each test names the ledger item it holds in place.
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from tools.templates.model import load_all

REPO = Path(__file__).resolve().parents[3]
GCP = REPO / "templates" / "gcp"
TUT = {p.parent.name: p for p in sorted(GCP.glob("gcp-*/TUTORIAL.md"))}
STEP = {"gcp-foundation-data-access-audit-logs", "gcp-foundation-logging-project", "gcp-monitoring-pipeline-health-alerts",
        "gcp-source-audit-logs-folder", "gcp-source-audit-logs-organization", "gcp-source-audit-logs-project",
        "gcp-source-google-workspace-logs"}
TF_ONLY = set(TUT) - STEP
FENCE = re.compile(r"^```(\w*)[^\n]*\n(.*?)^```", re.M | re.S)
TEMPLATES = {t.id: t for t in load_all(REPO / "templates") if t.cloud == "gcp"}


def text(tid):
    return TUT[tid].read_text(encoding="utf-8")


def blocks(t):
    return [(m.start(), m.group(1), m.group(2)) for m in FENCE.finditer(t)]


def tf_section(t):
    """The Terraform path: from the generated Terraform heading to the end of the removal procedure."""
    start = t.index("<!-- abstract:terraform -->")
    end_marker = "<!-- /abstract:tfremove -->" if "<!-- /abstract:tfremove -->" in t else "<!-- /abstract:terraform -->"
    return t[start:t.index(end_marker)]


def main_flow(t):
    """Everything a reader of the default path sees: the page without its Terraform section and its link list."""
    t = t.replace(tf_section(t), "")
    return re.sub(r"<!-- abstract:references -->.*?<!-- /abstract:references -->", "", t, flags=re.S)


def section(t, heading):
    i = t.index(f"\n## {heading}")
    j = t.find("\n## ", i + 1)
    return t[i:j if j > 0 else len(t)]


# ── G1: Cloud Storage ────────────────────────────────────────────────────────
def test_g1_bucket_page_warns_under_the_title_that_a_format_parser_is_needed():
    t = text("gcp-source-cloud-storage-bucket-logs")
    head = t[:t.index("<!-- abstract:signin -->")]
    assert "keeps only Cloud Audit Log" in " ".join(head.split())
    assert "parser" in head


def test_g1_bucket_page_sample_commands_run_as_written():
    t = text("gcp-source-cloud-storage-bucket-logs")
    cmds = [b for _, _, b in blocks(t)]
    assert not any("/tmp/object.gz" in c for c in cmds)
    assert any("/tmp/abstract-sample" in c and " cp " in f" {c}" for c in cmds)
    assert any(re.search(r"\bfile /tmp/abstract-sample\b", c) for c in cmds)
    assert not any("logs/" in c for c in cmds), "the prefix is OBJECT_PREFIX, explained in prose"
    assert "OBJECT_PREFIX" in t


def test_g1_bucket_page_never_writes_into_the_customer_bucket():
    t = text("gcp-source-cloud-storage-bucket-logs")
    assert not [b for _, _, b in blocks(t) if re.search(r"\bcp\s+(\"[^\"]*\"|\S+)\s+\"?gs://", b)]


def test_g1_bucket_page_verifies_the_notification_and_connects_abstract():
    t = text("gcp-source-cloud-storage-bucket-logs")
    verify = section(t, "Verify")
    assert "notifications list" in verify and "You should see" in verify and "abstract-gcs-notifications" in verify
    assert "## Connect Abstract" in t
    assert "terraform output abstract_onboarding" in tf_section(t)


# ── G2: archive ──────────────────────────────────────────────────────────────
def test_g2_archive_removal_tells_the_truth_about_a_bucket_under_retention():
    t = text("gcp-archive-log-bucket")
    assert "undoes it" not in t
    tf = " ".join(tf_section(t).split())
    assert "force_destroy" in tf and "retention" in tf and "archive_retention_locked" in tf


def test_g2_archive_names_lock_location_and_cost_and_what_abstract_reads():
    t = " ".join(text("gcp-archive-log-bucket").split())
    for word in ("archive_retention_locked", "archive_bucket_location", "Abstract does not read"):
        assert word in t, word
    assert "cost" in t.lower()


def test_g2_archive_reads_the_filter_from_the_sink_and_verifies_with_commands():
    t = text("gcp-archive-log-bucket")
    flow = main_flow(t)
    assert "terraform -chdir" not in flow and "terraform output" not in flow
    assert any("sinks describe abstract-org-audit-sink" in b and "value(filter)" in b for _, _, b in blocks(flow))
    verify = section(t, "Verify")
    assert "sinks describe abstract-org-audit-sink-archive" in verify and "gcloud storage ls" in verify
    assert "and replay" not in flow and "Abstract does not read the archive today" in flow


# ── G3: logging project and billing ──────────────────────────────────────────
def test_g3_logging_project_page_matches_what_was_measured_about_billing():
    t = text("gcp-foundation-logging-project")
    assert "cannot publish to Pub/Sub" not in t
    hcl = [b for _, lang, b in blocks(t) if lang == "hcl"]
    assert not any(re.search(r"^\s*billing_account_id\s*=", b, re.M) for b in hcl), "billing_account_id is optional"


# ── G4/G5: guided pages keep Terraform in "Terraform instead" ────────────────
@pytest.mark.parametrize("tid", sorted(STEP))
def test_g4_guided_pages_never_send_the_reader_to_terraform_in_the_main_flow(tid):
    flow = main_flow(text(tid))
    for word in ("terraform.tfvars", "terraform output", "terraform -chdir", "```hcl"):
        assert word not in flow, (tid, word)


def test_g5_workspace_guided_path_makes_no_second_key():
    t = text("gcp-source-google-workspace-logs")
    assert "keys create" not in main_flow(t)
    tf = tf_section(t)
    assert all("--project=" in line for line in tf.splitlines() if "keys create" in line)
    assert "keys create" in tf


# ── G6: Terraform-only pages say so first, with the reason ───────────────────
@pytest.mark.parametrize("tid", sorted(TF_ONLY))
def test_g6_terraform_only_pages_say_so_first_and_why(tid):
    t = text(tid)
    body = t.split("</walkthrough-tutorial-duration>", 1)[1]
    body = re.sub(r"^<!-- /?abstract:\w+ -->\n", "", body, flags=re.M)
    paras = [p for p in body.strip().split("\n\n") if not p.startswith("> ")]
    first = " ".join(paras[0].split())
    assert re.search(r"uses Terraform, because \S", first), (tid, first[:120])
    assert "Needs: Terraform" in t[:t.index("<!-- abstract:signin -->")], tid


@pytest.mark.parametrize("tid", sorted(TUT))
def test_g6_no_tfvars_value_before_the_file_exists(tid):
    t = text(tid)
    cp = t.index("cp terraform.tfvars.example terraform.tfvars")
    assert "terraform.tfvars" not in t[:cp].replace("terraform.tfvars.example", ""), tid


# ── G7: LOG_PROJECT is loaded and checked before it is used ──────────────────
@pytest.mark.parametrize("tid", sorted(TUT))
def test_g7_log_project_is_checked_before_any_command_uses_it(tid):
    guarded = False
    for _, _, b in blocks(text(tid)):
        if "${LOG_PROJECT:?" in b:
            guarded = True
            continue
        assert not ("$LOG_PROJECT" in b or "${LOG_PROJECT}" in b) or guarded, (tid, b.strip()[:100])


@pytest.mark.parametrize("tid", sorted(STEP))
def test_g7_guided_pages_load_the_answers_only_after_the_deploy(tid):
    t = text(tid)
    assert "source ~/.abstract-gcp-setup.env" not in t[:t.index("<!-- abstract:deploy -->")], tid


# ── G8: read-only checks that could enable an API ────────────────────────────
def test_g8_network_checks_say_to_refuse_enabling_an_api():
    t = text("gcp-source-network-threat-logs")
    first = next(p for p, _, b in blocks(t) if re.match(r"\s*gcloud (compute|ids|dns)\b", b))
    assert re.search(r"answer \*{0,2}N\b", t[:first]), "say to answer N before the first check"
    for heading in ("Check Cloud IDS", "Check Cloud DNS query logging"):
        assert re.search(r"answer \*{0,2}N\b", section(t, heading)), heading


# ── G9/G10/G11: billing page ─────────────────────────────────────────────────
def test_g9_no_grant_goes_to_whoever_runs_the_command():
    found = [(tid, b.strip()) for tid in TUT for _, _, b in blocks(text(tid))
             if "--member" in b and "gcloud config get-value account" in b]
    assert found == []


def test_g9_billing_grant_has_a_principal_placeholder_and_a_full_undo():
    t = text("gcp-source-billing-account-logs")
    cmds = [b for _, _, b in blocks(t)]
    add = [c for c in cmds if "billing accounts add-iam-policy-binding" in c]
    assert add and all('--member="PRINCIPAL"' in c for c in add)
    assert any("billing accounts remove-iam-policy-binding" in c and '--member="PRINCIPAL"' in c for c in cmds)
    assert "serviceAccount:" in t and "group:" in t


@pytest.mark.parametrize("tid", ["gcp-source-billing-account-logs", "gcp-source-audit-logs-organization",
                                 "gcp-source-audit-logs-folder", "gcp-source-audit-logs-project",
                                 "gcp-source-cloud-storage-bucket-logs"])
def test_g10_g18_a_key_made_on_the_terraform_path_is_downloaded_deleted_and_revocable(tid):
    tf = tf_section(text(tid))
    cmds = [b.strip() for _, _, b in blocks(tf)]
    make = [c for c in cmds if "keys create" in c]
    assert len(make) == 1 and "umask 077" in make[0] and '--project="$LOG_PROJECT"' in make[0], (tid, make)
    path = re.search(r"(~/abstract-keys/\S+\.json)", make[0]).group(1)
    assert f"cloudshell download {path}" in cmds, tid
    assert f"rm -f {path}" in cmds, tid
    assert any(c.startswith("gcloud iam service-accounts keys delete KEY_ID") and '--project="$LOG_PROJECT"' in c
               for c in cmds), tid
    assert "terraform output abstract_onboarding" in cmds, tid


def test_g11_the_billing_test_never_renames_the_account_from_a_block():
    t = text("gcp-source-billing-account-logs")
    assert not [b for _, _, b in blocks(t) if "rename" in b.lower()]
    flat = " ".join(t.split())
    assert "rename it back" in flat and "Billing Account Administrator" in flat


# ── G12: state bucket location ───────────────────────────────────────────────
@pytest.mark.parametrize("tid", sorted(TUT))
def test_g12_the_state_bucket_location_is_the_readers_choice(tid):
    t = text(tid)
    cmds = [b.strip() for _, _, b in blocks(t)]
    assert not [c for c in cmds if re.search(r"--location=(US|EU|ASIA)\b", c)], tid
    create = [c for c in cmds if "storage buckets create" in c]
    assert create and all('--location="$STATE_LOCATION"' in c for c in create), tid
    assert any(c.startswith("export STATE_LOCATION=") for c in cmds), tid
    assert t.index("export STATE_LOCATION=") < t.index("storage buckets create")


# ── G13: README verify commands are copy-safe ────────────────────────────────
README_CODE = re.compile(r"`([^`]+)`")
SCOPED = re.compile(r"^\s*gcloud\s+(?:alpha\s+|beta\s+)?(compute|dns|ids|pubsub|logging|iam|services|scc|asset)\b")
SCOPE_FLAG = re.compile(r"--(project|organization|folder|billing-account)\b|--iam-account=")


@pytest.mark.parametrize("tid", sorted(TEMPLATES))
def test_g13_readme_commands_are_copy_safe(tid):
    readme = (GCP / tid / "README.md").read_text(encoding="utf-8")
    assert not re.search(r"&lt;[a-z]", readme), tid
    for _, lang, b in blocks(readme):
        lines = [l for l in b.splitlines() if l.strip()]
        assert len(lines) == 1, (tid, b[:80])
    for row in [l for l in readme.splitlines() if l.startswith("|")]:
        for code in README_CODE.findall(row):
            assert not re.search(r"<[A-Za-z]", code), (tid, code)
            assert not re.search(r"\b(for|while)\b.*;", code), (tid, code)
            if SCOPED.match(code):
                assert SCOPE_FLAG.search(code), (tid, code)
    if "$LOG_PROJECT" in readme or "$ORG_ID" in readme:
        assert "source ~/.abstract-gcp-setup.env" in readme, tid


def test_g13_the_walkthrough_uses_uppercase_placeholders_and_whole_code_spans():
    w = (REPO / "tools" / "gcp-guided-setup" / "WALKTHROUGH.md").read_text(encoding="utf-8")
    assert not re.search(r"<(?!walkthrough-)[a-z][\w-]*>", w)
    assert "gcp-source-audit-logs-organization, gcp-source-audit-logs-folder or" not in w


def test_g13_the_setup_script_prints_no_angle_bracket_placeholder():
    s = (REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh").read_text(encoding="utf-8")
    printed = [l for l in s.splitlines() if re.search(r"\b(byhand|say|why|warn|bad|found)\b.*--[a-z-]+=<[a-z-]+>", l)]
    assert printed == []


# ── G14: GUIDE paste blocks ──────────────────────────────────────────────────
# Each card's block is copied whole (the app has one copy button per card). A command that asks something reads the
# next pasted line as its answer, and an edit must finish before what follows runs, so either one ends its block.
WAITS = re.compile(r"gcloud auth login|abstract-gcp-setup\.sh(?! --(?:state \S+ )?--remove\b)(?!.*--grant \S+ --check)"
                   r"|cloudshell edit|deploy\.sh")


def _guide_cards():
    g = yaml.safe_load((REPO / "tools" / "guides" / "gcp.yml").read_text(encoding="utf-8"))
    for s in [*g.get("before", []), *g.get("after", []), *(s for p in g.get("plans", []) for s in p["steps"])]:
        if s.get("commands"):
            yield s


def test_g14_a_command_that_waits_ends_its_guide_block():
    found = []
    for s in _guide_cards():
        lines = [l for l in s["commands"].splitlines() if l.strip()]
        found += [(s["do"][:50], l) for l in lines[:-1] if WAITS.search(l)]
    assert found == [], found


def test_g14_the_guide_page_has_no_block_that_edits_then_applies():
    page = (REPO / "docs" / "public" / "gcp" / "GUIDE.md").read_text(encoding="utf-8")
    for _, _, b in blocks(re.sub(r"^   ", "", page, flags=re.M)):
        assert not ("cloudshell edit" in b and "--yes" in b), b


# ── G15: health alerts ───────────────────────────────────────────────────────
def test_g15_the_guided_alert_page_makes_no_channel_by_hand():
    t = text("gcp-monitoring-pipeline-health-alerts")
    flow = main_flow(t)
    assert "channels create" not in flow and "notificationChannels\" -H" not in flow and "-X POST" not in flow
    assert re.search(r"script step 8 asks for (the|an) email", flow, re.I)
    row = next(l for l in flow.splitlines() if l.startswith("| **Dead-letter receiving**"))
    assert "Terraform" in row
    tf = tf_section(t)
    assert "Abstract log pipeline" in tf and "DELETE" in tf


# ── G16: org Done ────────────────────────────────────────────────────────────
def test_g16_org_done_points_to_both_data_access_switches():
    done = section(text("gcp-source-audit-logs-organization"), "Done")
    assert "--step 6" in done and "gcp-foundation-data-access-audit-logs" in done
    assert "IAM & Admin → Audit Logs" not in done and "cost" in done.lower()


# ── G17: authoritative audit config ──────────────────────────────────────────
def test_g17_data_access_terraform_path_saves_a_copy_and_never_promises_an_undo():
    t = text("gcp-foundation-data-access-audit-logs")
    assert "undoes it" not in t
    tf = tf_section(t)
    backup = tf.index("get-iam-policy")
    assert backup < tf.index("terraform plan -out")
    assert "~/abstract-audit-config-before.json" in tf
    assert "No command restores" in tf


# ── G18: Terraform path for the pipeline pages ───────────────────────────────
@pytest.mark.parametrize("tid", ["gcp-source-audit-logs-organization", "gcp-source-audit-logs-folder",
                                 "gcp-source-audit-logs-project"])
def test_g18_terraform_path_reads_the_filter_with_a_command(tid):
    tf = tf_section(text(tid))
    assert "terraform output -raw effective_filter" in tf
    i = tf.index("terraform output -raw effective_filter")
    assert "You should see" in tf[i - 400:i + 400]


# ── G19: --grant roles do not outlive the setup ──────────────────────────────
def _teardown_harness():
    from tools.templates.tests import test_gcp_teardown as td
    return td


def test_g19_remove_lists_each_recorded_grant_with_its_remove_command(tmp_path):
    td = _teardown_harness()
    rc, out, calls, _, _ = td.plain(tmp_path, "--remove", state=td.STATE + td.GRANTS)
    assert "remove-iam-policy-binding" not in calls             # listed, never run
    assert (f"gcloud organizations remove-iam-policy-binding {td.ORG} --member=user:a@example.com "
            "--role=roles/logging.configWriter --condition=None") in out
    assert "gcloud billing accounts remove-iam-policy-binding 0123AB-4567CD-89EF01 --member=user:a@example.com" in out


def test_g19_plain_teardown_prints_the_remove_command_for_each_grant(tmp_path):
    td = _teardown_harness()
    rc, out, calls, _, _ = td.plain(tmp_path, "--teardown", state=td.STATE + td.GRANTS)
    assert "remove-iam-policy-binding" not in calls
    assert ("gcloud projects remove-iam-policy-binding acme-logging --member=user:a@example.com "
            "--role=roles/pubsub.admin --condition=None") in out


def test_g19_step_10_and_the_walkthrough_say_to_take_the_grants_back():
    s = (REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh").read_text(encoding="utf-8")
    body = s[s.index("step10() {"):s.index("\n}\n", s.index("step10() {"))]
    assert "GRANTS" in body
    w = (REPO / "tools" / "gcp-guided-setup" / "WALKTHROUGH.md").read_text(encoding="utf-8")
    done = w[w.index("## Done"):]
    assert "--grant" in done and ("remove-iam-policy-binding" in " ".join(done.split()) or "--remove" in done)


# ── G20: --grant only where it helps ─────────────────────────────────────────
@pytest.mark.parametrize("tid", sorted(TUT))
def test_g20_check_first_offers_grant_and_step_2_only_on_guided_pages(tid):
    t = text(tid)
    check = re.search(r"<!-- abstract:check -->(.*?)<!-- /abstract:check -->", t, re.S).group(1)
    if tid in STEP:
        assert "--step 2" in check and "--grant" in check
    else:
        assert "--step 2" not in check and "--grant" not in check, tid
        deployer = [p["role"] for p in TEMPLATES[tid].raw["permissions"] if p["why"].startswith("Deployer")]
        for role in deployer:
            assert role in check, (tid, role)


# ── G21: values and placeholders ─────────────────────────────────────────────
@pytest.mark.parametrize("tid", sorted(TEMPLATES))
def test_g21_tfvars_examples_hold_uppercase_placeholders(tid):
    ex = (GCP / tid / "terraform.tfvars.example").read_text(encoding="utf-8")
    live = [l for l in ex.splitlines() if l.strip() and not l.startswith("#")]
    assert not [l for l in live if "acme" in l or "<" in l], (tid, live)


@pytest.mark.parametrize("tid", sorted(TUT))
def test_g21_fill_in_your_values_names_every_required_variable(tid):
    tf = tf_section(text(tid))
    fill = tf[tf.index("cp terraform.tfvars.example"):tf.index("terraform init")]
    for p in TEMPLATES[tid].parameters:
        if p.required:
            assert f"`{p.name}`" in fill, (tid, p.name)


def test_g21_every_deploy_script_is_the_same():
    assert len({(GCP / tid / "deploy.sh").read_bytes() for tid in TEMPLATES}) == 1


@pytest.mark.parametrize("value, refused", [('"LOGGING_PROJECT_ID"', True), ('"<org_id>"', True), ('"ORG_ID"', True),
                                            ('"my-logging-project"', False), ('"0123AB-4567CD-89EF01"', False),
                                            ('"123456789012"', False), ('"PREVENT"', False)])
def test_g21_deploy_refuses_a_placeholder_and_accepts_real_values(tmp_path, value, refused):
    folder = tmp_path / "t"
    folder.mkdir()
    shutil.copy(GCP / "gcp-source-audit-logs-organization" / "deploy.sh", folder / "deploy.sh")
    (folder / "terraform.tfvars").write_text(f"# log_project = \"LOGGING_PROJECT_ID\"\nvalue = {value}\n")
    b = tmp_path / "bin"
    b.mkdir()
    (b / "terraform").write_text('#!/usr/bin/env bash\necho "$*" >> "$CALLS"\n')
    (b / "terraform").chmod(0o755)
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "CALLS": str(tmp_path / "calls")}
    env.pop("CLOUD_SHELL", None)
    r = subprocess.run(["bash", str(folder / "deploy.sh")], env=env, capture_output=True, text=True, timeout=60)
    ran = (tmp_path / "calls").exists()
    assert (r.returncode != 0 and not ran) == refused, (value, r.stderr)


def test_g21_network_values_name_the_organization():
    tf = tf_section(text("gcp-source-network-threat-logs"))
    assert re.search(r"^org_id\s*=", tf, re.M)


# ── Minors ───────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("tid", sorted(TUT))
def test_minor_hcl_examples_have_no_comments_and_no_example_company(tid):
    for _, lang, b in blocks(text(tid)):
        if lang == "hcl":
            assert "#" not in b and not re.search(r"<[A-Za-z_-]+>", b) and "acme" not in b, (tid, b)


@pytest.mark.parametrize("tid", ["gcp-source-security-command-center-findings", "gcp-source-asset-and-iam-changes"])
def test_minor_remote_state_bucket_matches_the_bucket_the_page_creates(tid):
    t = text(tid)
    assert 'remote_state_bucket = "LOGGING_PROJECT_ID-abstract-tfstate"' in t
    assert "YOUR_LOG_PROJECT" not in t
    assert "abstract-pubsub-reader@LOGGING_PROJECT_ID.iam.gserviceaccount.com" in t


def test_minor_checks_that_judge_have_a_command():
    org = text("gcp-source-audit-logs-organization")
    assert "Script step 4" in section(org, "Decide the filter") and "value(filter)" in section(org, "Verify")
    folder = section(text("gcp-source-audit-logs-folder"), "Verify")
    assert "```bash" in folder
    asset = section(text("gcp-source-asset-and-iam-changes"), "Verify")
    assert "```bash" in asset and "You should see" in asset
    net = text("gcp-source-network-threat-logs")
    assert "gcloud logging read" in section(net, "Choose the log categories")
    assert "--folder" in section(net, "Verify")
