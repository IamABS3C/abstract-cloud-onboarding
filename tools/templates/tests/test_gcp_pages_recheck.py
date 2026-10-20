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
NOT_GOOGLE = {"terraform_data", "time_sleep"}   # time_sleep: hashicorp/time, waits for a new service agent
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


# ── Workspace Verify (re-check major 2): a recorded key that still exists is never replaced unasked ───────────
# Measured in the re-check: Connect had the reader delete the key file, then Verify re-ran --step 7, which found
# no file and offered "Run it?" on a SECOND domain-wide-delegation key. Key files here are fakes; gcloud is stubbed.
WS_SA = "abstract-workspace-reader@acme-security-logging.iam.gserviceaccount.com"
WS_STATE = ("LOG_PROJECT=acme-security-logging\nORG_ID=1\nSCOPE=organization\nSCOPE_ID=1\nWORKSPACE=yes\n"
            "WS_ADMIN=admin@example.com\n")


def _ws_stub(keys="echo k-ws"):
    from tools.templates.tests.test_gcp_setup_prompts import GCLOUD as BASE
    return BASE.replace('case "$*" in', 'case "$*" in' + f"""
  *"services list"*) echo admin.googleapis.com ;;
  *"service-accounts describe"*) echo 101 ;;
  *"keys list"*) {keys} ;;
  *"keys create"*) printf '{{"client_email":"%s","private_key_id":"k-new"}}' "${{6#--iam-account=}}" > "$5" ;;""", 1)


def _ws_run(tmp_path, args, answers=(), state=WS_STATE, keys="echo k-ws"):
    from tools.templates.tests.test_gcp_setup_prompts import run as tty_run
    screen, st = tty_run(tmp_path, ["--step", "7", *args], [(r"Choose \[continue\]: ", ""), *answers], state=state,
                         gcloud=_ws_stub(keys))
    calls = (tmp_path / "stub" / "calls").read_text()
    return screen, st, calls


def test_ws_step_7_keeps_the_recorded_key_once_its_file_is_gone(tmp_path):
    screen, st, calls = _ws_run(tmp_path, [], state=WS_STATE + "WS_KEY_ID=k-ws\n")
    assert "<<TIMEOUT>>" not in screen, screen
    assert "keys create" not in calls and "Run it?" not in screen, screen
    flat = " ".join(screen.split())
    assert "k-ws" in flat and "abstract-workspace-key.json" in flat and "--step 7 --new-key" in flat, flat
    assert "WS_KEY_ID=k-ws" in st.read_text()


def test_ws_step_7_makes_a_new_key_only_when_asked_and_names_the_old_one_to_revoke(tmp_path):
    screen, st, calls = _ws_run(tmp_path, ["--new-key"], [(r"Run it\? \[y/N\] ", "y")], state=WS_STATE + "WS_KEY_ID=k-ws\n")
    assert "keys create" in calls, screen
    assert "WS_KEY_ID=k-new" in st.read_text()
    assert f"keys delete k-ws --iam-account={WS_SA}" in " ".join(screen.split()), screen


def test_ws_step_7_does_not_offer_a_key_when_unrecorded_keys_exist(tmp_path):
    screen, _, calls = _ws_run(tmp_path, [], keys="echo k-other")
    assert "<<TIMEOUT>>" not in screen and "keys create" not in calls and "Run it?" not in screen, screen
    assert "--step 7 --new-key" in " ".join(screen.split())


def test_ws_step_7_still_offers_the_first_key(tmp_path):
    screen, st, calls = _ws_run(tmp_path, [], [(r"Run it\? \[y/N\] ", "y")], keys=":")
    assert "keys create" in calls, screen
    assert "WS_KEY_ID=k-new" in st.read_text()


def test_ws_step_7_makes_no_key_when_it_cannot_list_them(tmp_path):
    screen, _, calls = _ws_run(tmp_path, [], keys="echo 'ERROR: PERMISSION_DENIED' >&2; exit 1")
    assert "keys create" not in calls and "could not list the keys" in screen, screen


def test_new_key_is_refused_with_check_and_outside_step_7(tmp_path):
    import subprocess
    script = REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh"
    for args in (["--new-key", "--check"], ["--new-key", "--step", "4"], ["--new-key"]):
        r = subprocess.run(["bash", str(script), *args], capture_output=True, text=True, timeout=30,
                           env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)})
        assert r.returncode == 2 and "--new-key goes only with --step 7" in r.stdout + r.stderr, (args, r.stdout, r.stderr)


def test_step_5_names_the_recorded_key_when_it_still_exists(tmp_path):
    from tools.templates.tests.test_gcp_setup_keys import run as plain_run, STATE, gcloud
    out, _ = plain_run(tmp_path, "--step", "5", "--check", state=STATE + "KEY_ID=k-live\n",
                       stub=gcloud(keys="echo k-live"))
    assert re.search(r"✓ .*k-live", out), out


def test_ws_tutorial_verifies_before_the_key_is_deleted():
    t = (GCP / "gcp-source-google-workspace-logs" / "TUTORIAL.md").read_text(encoding="utf-8")
    flow = t[:t.index("<!-- abstract:terraform -->")]
    rm = flow.index("rm -f ~/abstract-keys/abstract-workspace-key.json")
    assert "abstract-gcp-setup.sh --step 7 --check" in flow[:rm]
    assert not re.search(r"abstract-gcp-setup\.sh --step 7(?! --check)", flow[rm:]), flow[rm:]


# ── G21 residue: the pages promised a deploy.sh guard their own flow never runs ────────────────────────────────
TUT = {p.parent.name: p for p in sorted(GCP.glob("gcp-*/TUTORIAL.md"))}
FENCE = re.compile(r"^```(\w*)[^\n]*\n(.*?)^```", re.M | re.S)
PLACEHOLDER = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b")
REAL_VALUES = {"ADMIN_READ", "DATA_WRITE", "DATA_READ"}       # log types the data-access page sets, not placeholders


def _placeholder_check(tid):
    """The read-only grep block step 3 runs before terraform init, and its position."""
    t = TUT[tid].read_text(encoding="utf-8")
    for m in FENCE.finditer(t):
        if m.group(2).startswith("grep ") and "terraform.tfvars" in m.group(2):
            return m.start(), m.group(2).strip(), t
    return None, None, t


@pytest.mark.parametrize("tid", sorted(TUT))
def test_g21_no_page_promises_a_deploy_sh_guard_it_never_runs(tid):
    assert "refuses to run while one is left" not in TUT[tid].read_text(encoding="utf-8"), tid


@pytest.mark.parametrize("tid", sorted(TUT))
def test_g21_step_3_checks_for_every_placeholder_before_the_plan(tid, tmp_path):
    import subprocess
    at, cmd, t = _placeholder_check(tid)
    assert cmd, f"{tid}: no placeholder check before terraform init"
    assert at < t.index("```bash\nterraform init"), tid
    example = (GCP / tid / "terraform.tfvars.example").read_text(encoding="utf-8")
    hcl = "\n".join(b for lang, b in FENCE.findall(t) if lang == "hcl")
    tokens = (set(PLACEHOLDER.findall("\n".join(l for l in example.splitlines() if not l.startswith("#"))))
              | set(PLACEHOLDER.findall(hcl))) - REAL_VALUES
    # Unedited: the example plus the page's HCL, as a reader who pasted it and changed nothing has it.
    (tmp_path / "terraform.tfvars").write_text(example + "\n" + hcl + "\n")
    r = subprocess.run(["bash", "-c", cmd], cwd=tmp_path, capture_output=True, text=True)
    for tok in tokens:
        assert tok in r.stdout, (tid, tok, r.stdout)
    # Filled in: every placeholder replaced by a real-looking value prints nothing.
    filled = PLACEHOLDER.sub(lambda m: m.group(0) if m.group(0) in REAL_VALUES else "value-1", example + "\n" + hcl)
    (tmp_path / "terraform.tfvars").write_text(filled + "\n")
    r = subprocess.run(["bash", "-c", cmd], cwd=tmp_path, capture_output=True, text=True)
    assert r.stdout == "", (tid, r.stdout)


# ── G3 residue: billing is optional, in every file that describes create_project ──────────────────────────────
@pytest.mark.parametrize("name", ["variables.tf", "template.yml", "README.md", "terraform.tfvars.example"])
def test_g3_no_file_says_creating_the_project_needs_billing(name):
    t = " ".join((GCP / "gcp-foundation-logging-project" / name).read_text(encoding="utf-8").replace("#", " ").split())
    assert "needs billing_account_id" not in t, name
    assert "billing_account_id is optional" in t or "billing_account_id (optional)" in t, name


# ── G2 residue: the archive bucket's objects have a delete command, with the warning before it ────────────────
def test_g2_archive_removal_says_how_to_empty_the_bucket_and_warns_first():
    t = TUT["gcp-archive-log-bucket"].read_text(encoding="utf-8")
    rm_ = t[t.index("<!-- abstract:tfremove -->"):t.index("<!-- /abstract:tfremove -->")]
    cmds = [(m.start(), m.group(2).strip()) for m in FENCE.finditer(rm_)]
    pos = {c: at for at, c in cmds}
    keep = 'export ARCHIVE_BUCKET="$(terraform output -raw archive_bucket)"'
    wipe = 'gcloud storage rm --recursive --all-versions "gs://$ARCHIVE_BUCKET/**"'
    assert keep in pos and wipe in pos, cmds
    destroys = [at for at, c in cmds if c == "terraform destroy"]
    assert len(destroys) == 2 and pos[keep] < destroys[0] < pos[wipe] < destroys[1], cmds
    before = " ".join(rm_[destroys[0]:pos[wipe]].split())
    assert "permanently" in before and "retention" in before, before


# ── Writer minor: the archive is evidence kept in Cloud Storage, not a backfill path into Abstract ────────────
@pytest.mark.parametrize("path", ["templates/gcp/gcp-archive-log-bucket/template.yml",
                                  "templates/gcp/gcp-archive-log-bucket/README.md",
                                  "templates/gcp/gcp-archive-log-bucket/main.tf",
                                  "templates/gcp/gcp-archive-log-bucket/diagram.spec.json",
                                  "tools/guides/gcp.yml", "docs/public/gcp/GUIDE.md"])
def test_archive_is_never_offered_for_backfill(path):
    t = " ".join((REPO / path).read_text(encoding="utf-8").split())
    assert not re.search(r"(evidence|archive),? (and|or) backfill", t, re.I), path


# ── G6 residue: no Terraform-only instruction in a guided page's own flow ─────────────────────────────────────
STEP = {"gcp-foundation-data-access-audit-logs", "gcp-foundation-logging-project", "gcp-monitoring-pipeline-health-alerts",
        "gcp-source-audit-logs-folder", "gcp-source-audit-logs-organization", "gcp-source-audit-logs-project",
        "gcp-source-google-workspace-logs"}


def _block(t, name):
    return t[t.index(f"<!-- abstract:{name} -->"):t.index(f"<!-- /abstract:{name} -->")]


@pytest.mark.parametrize("tid", sorted(STEP))
def test_g6_guided_clean_up_has_no_terraform_command(tid):
    clean = _block(TUT[tid].read_text(encoding="utf-8"), "cleanup")
    assert not re.search(r"terraform (state rm|destroy)", clean), tid


def test_g6_the_alert_threshold_variable_is_named_only_on_the_terraform_path():
    t = TUT["gcp-monitoring-pipeline-health-alerts"].read_text(encoding="utf-8")
    tf = t[t.index("<!-- abstract:terraform -->"):t.index("<!-- /abstract:tfremove -->")]
    assert "unacked_age_threshold_seconds" not in t.replace(tf, "")
    assert "unacked_age_threshold_seconds" in tf


@pytest.mark.parametrize("tid", ["gcp-foundation-data-access-audit-logs", "gcp-foundation-logging-project"])
def test_g6_the_terraform_removal_still_says_what_destroy_leaves(tid):
    rm_ = _block(TUT[tid].read_text(encoding="utf-8"), "tfremove")
    assert "terraform state rm 'module.audit_config'" in rm_ if "data-access" in tid else "deletion_policy" in rm_


# ── G13 residue: the customer reference docs in docs/public/gcp ───────────────────────────────────────────────
DOCS = REPO / "docs" / "public" / "gcp"


def _bash(name):
    t = (DOCS / name).read_text(encoding="utf-8")
    return t, [(m.start(), m.group(2)) for m in FENCE.finditer(t) if m.group(1) == "bash"]


@pytest.mark.parametrize("name", ["ABSTRACT-INTEGRATION.md", "SCRIPTS.md"])
def test_g13_the_probe_loop_is_script_step_9(name):
    t, bl = _bash(name)
    assert "abstract-probe-topic" not in t and "for i in $(seq" not in t, name
    assert any(b.strip() == "./tools/gcp-guided-setup/abstract-gcp-setup.sh --step 9" for _, b in bl), name


@pytest.mark.parametrize("name", ["ABSTRACT-INTEGRATION.md", "WORKSPACE.md"])
def test_g13_one_command_per_block_and_terraform_blocks_say_so(name):
    t, bl = _bash(name)
    for at, b in bl:
        lines = [l for l in b.splitlines() if l.strip()]
        assert len(lines) == 1 and not lines[0].endswith("\\"), (name, b)
        assert "&&" not in lines[0].replace("(umask 077 && ", "("), (name, b)
        if "terraform" in b:
            since = t[max(t.rfind("\n#", 0, at), 0):at]
            assert "Terraform path only" in since, (name, b)
    assert "acme" not in t.lower(), name


@pytest.mark.parametrize("name", ["ABSTRACT-INTEGRATION.md", "WORKSPACE.md"])
def test_g13_every_key_made_here_has_its_revoke_step(name):
    t, bl = _bash(name)
    made = [at for at, b in bl if "keys create" in b]
    assert made, name
    for at, b in bl:
        if "keys create" in b:
            assert '--project="$LOG_PROJECT"' in b, (name, b)
    assert any("keys delete KEY_ID" in b and at > made[-1] for at, b in bl), name


# ── Customer minor: the script printed `<answers file>` and `<that file>`, which a shell reads as a redirect ──
def test_the_setup_script_prints_no_angle_bracket_placeholder_even_with_spaces():
    s = (REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh").read_text(encoding="utf-8")
    printed = [l for l in s.splitlines() if not l.lstrip().startswith("#")
               and re.search(r"\b(say|why|warn|bad|pass|byhand|found|echo|printf)\b", l)
               and re.search(r"<[A-Za-z][A-Za-z _-]*>", l.split("#  ")[0])]
    assert printed == [], printed


# ── Security/writer minor: the "you should see" filter text matches what each template routes ─────────────────
@pytest.mark.parametrize("tid", sorted(t for t in TUT if "terraform output -raw effective_filter" in TUT[t].read_text(encoding="utf-8")))
def test_the_expected_filter_names_audit_logs_only_where_the_template_routes_them(tid):
    raw = yaml.safe_load((GCP / tid / "template.yml").read_text(encoding="utf-8"))
    no_audit = any(p["name"] == "audit_streams" and p.get("default") == [] for p in raw["parameters"])
    t = " ".join(TUT[tid].read_text(encoding="utf-8").split())
    says_audit = "naming the audit logs (`cloudaudit.googleapis.com`)" in t
    assert says_audit != no_audit, tid
    if no_audit:
        assert "no audit logs" in t and "audit_streams" in t, tid


# ── Security minor: taking the roles back must say that removing the setup later needs them again ─────────────
def test_taking_roles_back_says_removal_needs_them_again(tmp_path):
    w = " ".join((REPO / "tools" / "gcp-guided-setup" / "WALKTHROUGH.md").read_text(encoding="utf-8").split())
    assert re.search(r"take them back once the pipeline works.*?--remove.*?needs? them again", w), w[:0]
    for tid in TUT:
        t = " ".join(TUT[tid].read_text(encoding="utf-8").split())
        if "To take it back once the deploy is done" in t:
            assert "needs these roles again" in t, tid
    from tools.templates.tests.test_gcp_setup_keys import run as plain_run, STATE
    out, _ = plain_run(tmp_path, "--step", "10", state=STATE + "GRANTS=project:p:roles/pubsub.admin:user:a@example.com\n")
    flat = " ".join(out.split())
    assert "Take back the roles --grant added" in flat and "needs them again" in flat, flat[-1500:]


# ── Writer minor: SCC and asset pages say how Abstract reads the subscription, and no more ─────────────────────
# Re-pinned 2026-10-20: Abstract reads these subscriptions through a configuration of their own running the extended
# GCP Pub/Sub parser (measured on an Abstract test tenant), so "Today Abstract does not read it" is no longer true.
@pytest.mark.parametrize("tid", ["gcp-source-security-command-center-findings", "gcp-source-asset-and-iam-changes"])
def test_reuse_identity_says_abstract_reads_it_through_a_configuration_of_its_own(tid):
    t = " ".join(TUT[tid].read_text(encoding="utf-8").split())
    assert "Abstract reads this subscription with that account, through a GCP Pub/Sub Source configuration of its own" in t, tid
    assert "Today Abstract does not read it" not in t, tid
    assert "extended GCP Pub/Sub parser" in t, tid


# ── Writer minor: the bucket sample is saved by its own block before the block that deletes it ────────────────
def test_the_bucket_sample_is_downloaded_before_it_is_deleted():
    t = TUT["gcp-source-cloud-storage-bucket-logs"].read_text(encoding="utf-8")
    bl = [(m.start(), m.group(2).strip()) for m in FENCE.finditer(t) if m.group(1) == "bash"]
    dl = [at for at, b in bl if b == "cloudshell download /tmp/abstract-sample"]
    rm_ = [at for at, b in bl if b == "rm -f /tmp/abstract-sample"]
    assert dl and rm_ and dl[0] < rm_[0], (dl, rm_)


# ── Security minor: the CMEK option says what it grants on the customer's key, who decides, and the undo ──────
def test_the_cmek_option_discloses_the_decrypter_grant_and_its_undo():
    t = " ".join(TUT["gcp-source-cloud-storage-bucket-logs"].read_text(encoding="utf-8").split())
    i = t.index("CMEK-encrypted, set `cmek_crypto_key_id`")
    near = t[i:i + 900]
    for words in ("roles/cloudkms.cryptoKeyDecrypter", "the key's owner decides", "terraform destroy", "roles/cloudkms.admin"):
        assert words.lower() in near.lower(), (words, near)


# ── Writer minor (pre-existing): the reference docs hand out no example company, organization or region ──────
REGION = re.compile(r"\b(?:us|europe|asia|northamerica|southamerica|australia|me|africa)-[a-z]+\d+(?:-[a-z])?\b")


@pytest.mark.parametrize("name", sorted(p.name for p in DOCS.glob("*.md") if p.name != "FILTERS.md"))
def test_reference_doc_commands_name_no_example_project_org_or_region(name):
    t = (DOCS / name).read_text(encoding="utf-8")
    for m in FENCE.finditer(t):
        if m.group(1) not in ("", "bash", "sh", "shell"):
            continue
        b = m.group(2)
        if not re.search(r"^\s*(gcloud|export|terraform|cd|curl|\(umask)\b", b, re.M):
            continue                                   # printed output and diagrams, not commands
        assert "acme" not in b.lower() and "123456789012" not in b and not REGION.search(b), (name, b[:200])
