"""Structural checks on the Google Cloud Terraform, read with python-hcl2. Nothing touches Google Cloud."""
import re
from pathlib import Path

import hcl2
import pytest

REPO = Path(__file__).resolve().parents[3]
GCP = REPO / "templates" / "gcp"
MODULES = GCP / "_modules"
ROOTS = sorted(p.parent for p in GCP.glob("gcp-*/main.tf"))


def hcl(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return hcl2.load(fh)


def blocks(folder: Path, kind: str) -> dict:
    """Every block of one kind in a folder's .tf files, as {type: {name: body}} for resources/data, or
    {name: body} for modules, variables and outputs."""
    out: dict = {}
    for f in sorted(folder.glob("*.tf")):
        for block in hcl(f).get(kind, []):
            for k, v in block.items():
                if kind in ("resource", "data"):
                    for name, body in v.items():
                        out.setdefault(k, {})[name] = body
                else:
                    out[k] = v
    return out


# ── F13: the sinks say who manages them ──────────────────────────────────────

MARKER = "managed-by: abstract-cloud-templates (terraform)"


@pytest.mark.parametrize("kind", ["google_logging_organization_sink", "google_logging_folder_sink",
                                  "google_logging_project_sink", "google_logging_billing_account_sink"])
def test_every_pubsub_sink_carries_the_terraform_marker(kind):
    # The guided setup reads this marker and prints the tfvars change instead of an out-of-band
    # `sinks update` that the next apply would silently revert.
    sink = blocks(MODULES / "log-export", "resource")[kind]["abstract"]
    assert sink.get("description") == MARKER, kind


# ── F16: a fresh project gets every API before anything uses it ──────────────

NEEDS_IAM = ["gcp-source-audit-logs-organization", "gcp-source-audit-logs-folder", "gcp-source-audit-logs-project",
             "gcp-source-billing-account-logs", "gcp-source-network-threat-logs", "gcp-source-cloud-storage-bucket-logs"]
IAM_APIS = ['"iam.googleapis.com"', '"cloudresourcemanager.googleapis.com"']


@pytest.mark.parametrize("root", NEEDS_IAM)
def test_roots_that_create_a_service_account_enable_the_iam_api(root):
    # log-export and gcs-notifications create a google_service_account, which needs iam.googleapis.com.
    text = (GCP / root / "apis.tf").read_text(encoding="utf-8")
    for api in IAM_APIS:
        assert api in text, (root, api)


def test_bootstrap_enables_the_iam_api():
    text = (MODULES / "bootstrap" / "main.tf").read_text(encoding="utf-8")
    apis = re.search(r"required_apis = distinct\(concat\(\[(.*?)\]", text, re.S).group(1)
    for api in IAM_APIS:
        assert api in apis, api


@pytest.mark.parametrize("root", [r for r in ROOTS if (r / "apis.tf").is_file()], ids=lambda p: p.name)
def test_every_module_call_waits_for_the_apis(root):
    # Without it the module races API enablement and the first apply on a fresh project fails partway.
    for name, body in blocks(root, "module").items():
        assert "${google_project_service.required}" in body.get("depends_on", []), (root.name, name)


def test_the_gcs_service_agents_are_never_an_unknown_for_each():
    # A module-level depends_on defers the module's data sources to apply on a first run. for_each over the
    # data source would then be unknown at plan; keyed on the input projects it never is.
    body = blocks(MODULES / "gcs-notifications", "resource")["google_pubsub_topic_iam_member"]["gcs_publisher"]
    assert "data." not in body["for_each"], body["for_each"]


# ── F21: every cross-root read resolves ──────────────────────────────────────

def _prefix(root: Path) -> str:
    return re.search(r'prefix\s*=\s*"([^"]+)"', (root / "backend.tf.example").read_text(encoding="utf-8")).group(1)


READERS = sorted(p.parent for p in GCP.glob("gcp-*/remote-state.tf"))


@pytest.mark.parametrize("root", READERS, ids=lambda p: p.name)
def test_every_remote_state_path_exists_in_the_source_root(root):
    # try() hides a wrong path: it falls back to "" and the plan then fails on a "required" message.
    default_prefix = blocks(root, "variable")["remote_state_prefix"]["default"]
    sources = [r for r in ROOTS if (r / "backend.tf.example").is_file() and _prefix(r) == default_prefix]
    assert len(sources) == 1, (root.name, default_prefix)
    source = sources[0]
    outputs = blocks(source, "output")
    text = "\n".join(f.read_text(encoding="utf-8") for f in root.glob("*.tf"))
    paths = re.findall(r"terraform_remote_state\.\w+\[0\]\.outputs\.(\w+)(?:\.(\w+))?", text)
    assert paths, root.name
    for top, key in paths:
        assert top in outputs, (root.name, top)
        if not key:
            continue
        ref = re.fullmatch(r"\$\{module\.(\w+)\.(\w+)\}", outputs[top]["value"])
        assert ref, (source.name, top)
        module = blocks(source, "module")[ref.group(1)]["source"]
        value = blocks((source / module).resolve(), "output")[ref.group(2)]["value"]
        assert key in value, (root.name, f"{top}.{key}", sorted(value))


# ── The integration named in outputs is the one the guide names ──────────────

def _guide_integrations() -> set[str]:
    return set(re.findall(r"^\s+integration: (.+)$", (REPO / "tools" / "guides" / "gcp.yml").read_text(encoding="utf-8"), re.M))


@pytest.mark.parametrize("module", ["log-export", "workspace"])
def test_outputs_name_the_integration_as_the_guide_does(module):
    names = re.findall(r'\bintegration\s*=\s*"([^"]+)"', (MODULES / module / "outputs.tf").read_text(encoding="utf-8"))
    assert names, module
    for name in names:
        assert name in _guide_integrations(), (module, name)


# ── F9: the archive never creates an org-wide sink with an empty filter ──────

def test_an_empty_archive_filter_fails_at_plan():
    # A check block only warns, and an org sink with include_children and an empty filter archives every
    # log in the organization, possibly under a retention lock. So the module's input refuses it.
    import shutil
    import subprocess
    import tempfile
    if shutil.which("terraform") is None:
        pytest.skip("terraform is not installed")
    with tempfile.TemporaryDirectory() as d:
        shutil.copy(MODULES / "archive" / "variables.tf", Path(d) / "variables.tf")
        subprocess.run(["terraform", "init", "-backend=false", "-input=false"], cwd=d, check=True, capture_output=True)

        def console(value):
            return subprocess.run(["terraform", "console", "-no-color", "-var", "log_project=p", "-var", f"filter={value}"],
                                  cwd=d, input="var.filter\n", capture_output=True, text=True, timeout=120)
        bad = console("  ")
        assert "Invalid value for variable" in bad.stderr + bad.stdout
        for name in ("remote_state_bucket", "stream_filter", "filter"):
            assert name in bad.stderr + bad.stdout, name
        good = console('logName:"cloudaudit.googleapis.com%2Factivity"')
        assert "Invalid value for variable" not in good.stderr + good.stdout


# ── F5 / F29 / F27: the Data Access audit config ─────────────────────────────

DA = GCP / "gcp-foundation-data-access-audit-logs"
GUIDED_FIVE = ["bigquery.googleapis.com", "storage.googleapis.com", "cloudkms.googleapis.com", "iam.googleapis.com",
               "sts.googleapis.com"]


def _guards() -> list[dict]:
    body = blocks(MODULES / "audit-config", "resource")["terraform_data"]["guards"]
    return body["lifecycle"][0]["precondition"]


def test_the_overwrite_acknowledgement_covers_every_service():
    # google_*_iam_audit_config is authoritative PER SERVICE, so a named service that already logs DATA_READ
    # or exempts members loses that on apply too, not only allServices. The plan shows only a create.
    guard = [g for g in _guards() if "acknowledge_authoritative_overwrite" in g["condition"]]
    assert len(guard) == 1
    assert guard[0]["condition"] == "${var.acknowledge_authoritative_overwrite}"
    msg = guard[0]["error_message"]
    assert "join(" in msg and "local.services" in msg
    assert "replaces" in msg.lower() and "removes" in msg.lower() and "destroy" in msg
    assert "terraform state rm 'module.audit_config'" in msg
    assert "tools/gcp-guided-setup/preflight.sh" in msg


def test_the_data_access_template_explains_the_acknowledgement_and_offboarding():
    text = (DA / "TUTORIAL.md").read_text(encoding="utf-8")
    assert "acknowledge_authoritative_overwrite = true" in text
    assert "terraform state rm 'module.audit_config'" in text
    assert "safe, low volume" not in text            # allServices is authoritative, never "safe"
    assert 'scope = "organization"` and' not in text  # the Terraform step names every scope
    for s in GUIDED_FIVE:
        assert s in text, s


# Round 2 M2: the module applies one log_types list and one exempted_members list to every named service, so
# "keep what each service has" cannot be done per service: copying BigQuery's DATA_READ into log_types turns it
# on for every named service, and copying an exemption hides that principal's token minting too.
ONE_LIST = "ONE log_types list and ONE exempted_members list to every service it names"
COPY_ADVICE = ("add every log type already set on those services", "List every log type you intend to keep on each service",
               "adding any log type you want to keep on each service", "a narrower set removes log types you did not list",
               "list every log type already set on those services")   # round 3: TROUBLESHOOTING.md


def _flat(text):
    return " ".join(text.replace("\\n", " ").split())


def test_every_data_access_text_says_one_list_applies_to_every_named_service():
    guard = next(g for g in _guards() if "acknowledge_authoritative_overwrite" in g["condition"])["error_message"]
    texts = {"module guard": guard,
             "TUTORIAL.md": (DA / "TUTORIAL.md").read_text(encoding="utf-8"),
             "template.yml": (DA / "template.yml").read_text(encoding="utf-8"),
             "README.md": (DA / "README.md").read_text(encoding="utf-8"),
             "root variables.tf": (DA / "variables.tf").read_text(encoding="utf-8"),
             "module variables.tf": (MODULES / "audit-config" / "variables.tf").read_text(encoding="utf-8"),
             "IDENTITY.md": (REPO / "docs" / "public" / "gcp" / "IDENTITY.md").read_text(encoding="utf-8"),
             "TROUBLESHOOTING.md": (REPO / "docs" / "public" / "gcp" / "TROUBLESHOOTING.md").read_text(encoding="utf-8")}
    for where, text in texts.items():
        flat = _flat(text)
        assert ONE_LIST in flat, where
        assert "DATA_READ or exempted members" in flat, where
        for bad in COPY_ADVICE:
            assert bad not in flat, (where, bad)


def test_iamcredentials_in_services_fails_at_plan():
    # Round 2 n13: Google turns token-minting logs on only through iam.googleapis.com, so a config naming
    # iamcredentials.googleapis.com is accepted and records nothing.
    import shutil
    import subprocess
    import tempfile
    if shutil.which("terraform") is None:
        pytest.skip("terraform is not installed")
    with tempfile.TemporaryDirectory() as d:
        shutil.copy(MODULES / "audit-config" / "variables.tf", Path(d) / "variables.tf")
        subprocess.run(["terraform", "init", "-backend=false", "-input=false"], cwd=d, check=True, capture_output=True)

        def console(value):
            r = subprocess.run(["terraform", "console", "-no-color", "-var", f"services={value}"],
                               cwd=d, input="var.services\n", capture_output=True, text=True, timeout=120)
            return r.stderr + r.stdout
        bad = console('["iamcredentials.googleapis.com","sts.googleapis.com"]')
        assert "Invalid value for variable" in bad and "iam.googleapis.com" in bad, bad
        assert "Invalid value for variable" not in console('["iam.googleapis.com","sts.googleapis.com"]')


def test_next_steps_name_the_services_that_turn_identity_on():
    text = (MODULES / "log-export" / "outputs.tf").read_text(encoding="utf-8")
    step = next(l for l in text.splitlines() if '"3. ' in l)
    assert "iam.googleapis.com" in step and "sts.googleapis.com" in step, step
    assert "not iamcredentials" in step, step


def _identity_section():
    text = (DA / "TUTORIAL.md").read_text(encoding="utf-8")
    start = text.index("## Record identity")
    return " ".join(text[start:text.index("\n## ", start + 3)].split())


def _terraform_values():
    """What the tutorial says goes in terraform.tfvars. Since the 2026-10-12 page review (G4) it sits in the
    Terraform section, after the file exists, never in the guided main flow."""
    text = (DA / "TUTORIAL.md").read_text(encoding="utf-8")
    return " ".join(text[text.index("<!-- /abstract:terraform -->"):text.index("<!-- abstract:tfapply -->")].split())


def test_the_tutorial_does_not_say_admin_read_alone_records_signing():
    # Round 2 n3, corrected in round 3 NM9: Google's table lists only GenerateAccessToken and SignJwt under
    # ADMIN_READ, so DATA_READ is what makes SignBlob and GenerateIdToken certain (test_gcp_docs_signoff pins
    # the exact sentence on every page).
    sec = _identity_section()
    assert "No `DATA_READ` is needed" not in sec and "under both" not in sec
    for word in ("GenerateAccessToken", "ExchangeToken", "SignBlob", "SignJwt", "GenerateIdToken", "DATA_READ"):
        assert word in sec, word


def test_the_tutorial_routes_bigquery_storage_and_kms_too():
    # Round 2 m2: switch 1 turns these on; identity_access routes none of them.
    sec = _terraform_values()
    bullet = next(b for b in sec.split(" - ") if "data_access_all" in b and "bigquery" in b.lower())
    for name in ("BigQuery", "Cloud Storage", "KMS", "data_access_services"):
        assert name in bullet, (name, bullet)


def test_the_data_access_tfvars_example_lists_the_guided_five():
    text = (DA / "terraform.tfvars.example").read_text(encoding="utf-8")
    assert "# services = " + str(GUIDED_FIVE).replace("'", '"') in text


def test_the_data_access_permissions_follow_the_scope():
    import yaml
    doc = yaml.safe_load((DA / "template.yml").read_text(encoding="utf-8"))
    where = " ".join(p["where"] + " " + p["role"] for p in doc["permissions"]).lower()
    for scope in ("organization", "folder", "project"):
        assert scope in where, scope


# ── F23: no path printed to a customer points at a folder that no longer exists ──

STALE = [re.compile(r"scripts/preflight\.sh"), re.compile(r"deployments/"), re.compile(r"(?<![_\w])modules/log-export")]
NUMBERED = re.compile(r"\b\d\d-[a-z][a-z0-9-]*")


def _state_keys() -> set[str]:
    # Backend prefixes and remote_state_prefix defaults address existing state: they keep the old names.
    keys = {m for p in GCP.glob("*/backend.tf.example")
            for m in re.findall(r'prefix\s*=\s*"([^"]+)"', p.read_text(encoding="utf-8"))}
    keys |= {m for p in GCP.glob("*/*.tf")
             for m in re.findall(r'variable "remote_state_prefix" \{.*?default\s*=\s*"([^"]+)"',
                                 p.read_text(encoding="utf-8"), re.S)}
    return keys


def test_no_stale_paths_under_templates_gcp():
    keys = _state_keys()
    assert "01-organization" in keys
    hits = []
    for p in sorted(GCP.rglob("*")):
        if not p.is_file() or p.suffix == ".png" or p.name == "backend.tf.example" or ".terraform" in p.parts:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        for i, line in enumerate(text.splitlines(), 1):
            for rx in STALE:
                if rx.search(line):
                    hits.append(f"{p.relative_to(GCP)}:{i}: {rx.pattern}")
            for m in NUMBERED.findall(line):
                if m not in keys:
                    hits.append(f"{p.relative_to(GCP)}:{i}: {m}")
    assert not hits, "\n".join(hits)


def test_the_preflight_command_terraform_prints_exists():
    text = (MODULES / "bootstrap" / "main.tf").read_text(encoding="utf-8")
    cmd = next(line for line in text.splitlines() if "check_command" in line)
    path = re.search(r"(tools/[\w./-]+\.sh)", cmd).group(1)
    assert (REPO / path).is_file(), path


def test_tfvars_snippets_use_placeholders_deploy_sh_catches():
    # deploy.sh refuses a terraform.tfvars line matching <[A-Za-z_]+>; <org-id> (a hyphen) slips past it.
    text = (DA / "TUTORIAL.md").read_text(encoding="utf-8")
    hcl_blocks = re.findall(r"```hcl\n(.*?)```", text, re.S)
    assert hcl_blocks
    for block in hcl_blocks:
        for placeholder in re.findall(r"<[^>\s]+>", block):
            assert re.fullmatch(r"<[A-Za-z_]+>", placeholder), placeholder


# ── Round 2 n2: the preflight command Terraform prints runs, at the scope it was given ──

def _preflight_locals():
    text = (MODULES / "bootstrap" / "main.tf").read_text(encoding="utf-8")
    m = re.search(r"# BEGIN preflight scope\n(.*?)# END preflight scope", text, re.S)
    assert m, "bootstrap/main.tf: the preflight scope locals block is missing"
    return m.group(1)


@pytest.mark.parametrize("org, folder, want, where", [
    ("123456789012", "", "--org-id 123456789012", "ORGANIZATION"),
    ("123456789012", "4455", "--folder-id 4455", "FOLDER"),
    ("", "", "--scope project", "PROJECT"),
])
def test_the_printed_preflight_flags_follow_the_scope(org, folder, want, where):
    import shutil
    import subprocess
    import tempfile
    if shutil.which("terraform") is None:
        pytest.skip("terraform is not installed")
    with tempfile.TemporaryDirectory() as d:
        shutil.copy(MODULES / "bootstrap" / "variables.tf", Path(d) / "variables.tf")
        (Path(d) / "locals.tf").write_text(_preflight_locals())
        def console(expr):
            r = subprocess.run(["terraform", "console", "-no-color", "-var", f"org_id={org}", "-var", f"folder_id={folder}"],
                               cwd=d, input=expr + "\n", capture_output=True, text=True, timeout=120)
            return r.stdout + r.stderr
        out = console("local.preflight_scope_flags") + console("local.config_writer_where")
        assert want in out and where in out, out
        assert "--org-id  " not in out and "--org-id --" not in out


# Round 3 NM4: "manage it from a separate root" gave no state prefix and no step to drop the service from this
# root. A copy of this folder set up as its TUTORIAL says shares 05-audit-config's state (its plan destroys this
# root's other audit configs, which turns that logging OFF); with its own state but the service still named here,
# two authoritative roots revert each other on every apply. Every mention must carry both halves.
SEPARATE_ROOT = "a separate root with its own backend prefix, after removing it from this root's services"


def _separate_root_texts():
    yield "module guard", next(g for g in _guards() if "acknowledge_authoritative_overwrite" in g["condition"])["error_message"]
    for p in [DA / "TUTORIAL.md", DA / "template.yml", DA / "README.md", DA / "variables.tf",
              DA / "terraform.tfvars.example", MODULES / "audit-config" / "variables.tf", MODULES / "audit-config" / "README.md",
              REPO / "docs" / "public" / "gcp" / "IDENTITY.md", REPO / "docs" / "public" / "gcp" / "TROUBLESHOOTING.md",
              REPO / "tools" / "gcp-guided-setup" / "preflight.sh"]:
        yield p.name if p.parent.name != "audit-config" else f"module {p.name}", p.read_text(encoding="utf-8")


def test_every_separate_root_says_its_own_prefix_and_removing_the_service_here_first():
    seen = 0
    for where, text in _separate_root_texts():
        flat = " ".join(text.replace("\\n", " ").replace("<br/>", " ").replace("# ", " ").replace("`", "")
                        .replace("''", "'").split())
        n = flat.count("separate root")
        seen += n
        assert n == flat.count(SEPARATE_ROOT), (where, n, flat.count(SEPARATE_ROOT))
    assert seen >= 10, seen                                  # an empty scan proves nothing


def test_the_tutorial_names_a_prefix_for_the_second_root_and_drops_the_step_6_alternative():
    sec = _terraform_values()
    bullet = next(b for b in sec.split(" - ") if "separate root" in b and "copy this folder" in b)
    assert "its own prefix (for example `audit-config-iam-read`), never this root's `05-audit-config`" in bullet, bullet
    assert "script step 6" not in bullet, bullet
    # Removing a service from this root's for_each DESTROYS its audit config (no prevent_destroy), which turns
    # that logging off until the second root applies. Letting go of it must be a state rm, never an apply.
    assert "terraform state rm" in bullet and "apply that first" not in bullet, bullet
