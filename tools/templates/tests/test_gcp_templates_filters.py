"""What the org, folder and project audit sinks route, read from the Terraform itself.

The filter is evaluated by real Terraform (`terraform console`) on a copy of the log-export catalog files,
which use only the built-in provider, so nothing is downloaded and nothing touches Google Cloud. Each root's
defaults are parsed from its variables.tf, and the root is checked to pass them straight to the module, so
the rendered filter is the one the root would build. sink_routes.py, the reader the guided setup and the
estate audit use, then decides what the filter lets through.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import hcl2
import pytest
import yaml

REPO = Path(__file__).resolve().parents[3]
GCP = REPO / "templates" / "gcp"
LOG_EXPORT = GCP / "_modules" / "log-export"
ROUTES = REPO / "tools" / "gcp-guided-setup" / "sink_routes.py"
SETUP = REPO / "tools" / "gcp-guided-setup" / "abstract-gcp-setup.sh"
AUDIT_ROOTS = ["gcp-source-audit-logs-organization", "gcp-source-audit-logs-folder", "gcp-source-audit-logs-project"]
IDENTITY = ["iamcredentials.googleapis.com", "sts.googleapis.com"]
PASSED_THROUGH = ["log_categories", "data_access_services", "custom_filter", "platform_log_filters"]


def _hcl(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return hcl2.load(fh)


def defaults(root: str) -> dict:
    out = {}
    for block in _hcl(GCP / root / "variables.tf").get("variable", []):
        for name, body in block.items():
            if "default" in body:
                out[name] = body["default"]
    return out


def module_call(root: str) -> dict:
    return _hcl(GCP / root / "main.tf")["module"][0]["log_export"]


def dropped(sink_filter: str, *services: str) -> list[str]:
    r = subprocess.run(["python3", str(ROUTES), sink_filter, *services], capture_output=True, text=True, check=True)
    return r.stdout.split()


@pytest.fixture(scope="module")
def render(tmp_path_factory):
    """render(**vars) -> the module's effective_filter, evaluated by Terraform."""
    if shutil.which("terraform") is None:
        pytest.skip("terraform is not installed: the filter is rendered by Terraform itself, never re-implemented here")
    work = tmp_path_factory.mktemp("log-export")
    for name in ("log_catalog.tf", "locals.tf", "variables.tf"):
        shutil.copy(LOG_EXPORT / name, work / name)
    init = subprocess.run(["terraform", "init", "-backend=false", "-input=false", "-no-color"], cwd=work,
                          capture_output=True, text=True, timeout=120)
    assert init.returncode == 0, init.stderr

    def _render(**variables) -> str:
        (work / "test.auto.tfvars.json").write_text(json.dumps({"log_project": "acme-security-logging", **variables}))
        r = subprocess.run(["terraform", "console", "-no-color"], cwd=work, input="jsonencode(local.effective_filter)\n",
                           capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr
        return json.loads(json.loads(r.stdout.strip()))
    return _render


def root_filter(render, root: str, **override) -> str:
    v = {**defaults(root), **override}
    return render(**{k: v[k] for k in PASSED_THROUGH if k in v})


@pytest.mark.parametrize("root", AUDIT_ROOTS)
def test_the_root_passes_its_filter_inputs_straight_to_the_module(root):
    # Otherwise rendering the module with the root's defaults says nothing about the root.
    call = module_call(root)
    for name in PASSED_THROUGH:
        assert call.get(name) == f"${{var.{name}}}", (root, name)
    assert "audit_streams" not in call, root   # the module's audit_streams default is part of the rendering


@pytest.mark.parametrize("root", AUDIT_ROOTS)
def test_services_alone_route_no_identity_events(render, root):
    # The trap the Data Access tutorial used to send people into: data_access_services is read only when
    # data_access_all is in log_categories, so adding the identity services there changes nothing.
    # identity_access is a default since 2026-10-18, so it is taken out here to test the services list alone.
    cats = [c for c in defaults(root)["log_categories"] if c != "identity_access"]
    f = root_filter(render, root, log_categories=cats,
                    data_access_services=defaults(root)["data_access_services"] + IDENTITY)
    assert dropped(f, *IDENTITY) == IDENTITY, f


@pytest.mark.parametrize("root", AUDIT_ROOTS)
def test_identity_access_routes_token_minting_and_federation(render, root):
    cats = defaults(root)["log_categories"] + ["identity_access"]
    f = root_filter(render, root, log_categories=cats)
    assert dropped(f, *IDENTITY) == [], f


@pytest.mark.parametrize("root", AUDIT_ROOTS)
def test_data_access_all_with_the_default_services_routes_identity(render, root):
    cats = defaults(root)["log_categories"] + ["data_access_all"]
    f = root_filter(render, root, log_categories=cats)
    assert dropped(f, *IDENTITY) == [], f


@pytest.mark.parametrize("root", AUDIT_ROOTS)
def test_the_default_data_access_services_match_what_the_events_carry(root):
    # The guided setup's five, named the way the events carry them (iam -> iamcredentials).
    assert defaults(root)["data_access_services"] == [
        "bigquery.googleapis.com", "storage.googleapis.com", "cloudkms.googleapis.com", *IDENTITY]


def _log_names(f: str) -> set[str]:
    return set(re.findall(r'logName:"([^"]+)"', f))


@pytest.mark.parametrize("root", AUDIT_ROOTS)
def test_the_default_filter_holds_only_what_abstract_stores(render, root):
    # Abstract's managed GCP Pub/Sub parser drops every record that is not a Cloud Audit Log, so a default
    # that routes firewall or DNS logs pays to pull and ack records that are then discarded. The default
    # routes the same three audit logs the guided setup's filter() does, plus identity_access: Data Access audit
    # entries for token minting and federation, the IAM and identity logs step 6 turns on by default.
    f = root_filter(render, root)
    script = re.search(r"filter\(\) \{\n  local f='([^']+)'", SETUP.read_text(encoding="utf-8")).group(1)
    assert _log_names(f) == _log_names(script) | {"cloudaudit.googleapis.com%2Fdata_access"}, f
    assert dropped(f, *IDENTITY) == [], f
    assert "resource.type" not in f and all(n.startswith("cloudaudit.googleapis.com") for n in _log_names(f))


@pytest.mark.parametrize("root", AUDIT_ROOTS)
def test_template_yml_states_the_same_defaults_as_variables_tf(root):
    doc = yaml.safe_load((GCP / root / "template.yml").read_text(encoding="utf-8"))
    params = {p["name"]: p for p in doc["parameters"]}
    tf = defaults(root)
    for name in ("log_categories", "data_access_services"):
        assert params[name]["default"] == tf[name], (root, name)
    for name in ("log_categories", "data_access_services"):
        assert "nat_flows" not in json.dumps(params[name].get("example", [])), root


@pytest.mark.parametrize("root", AUDIT_ROOTS)
def test_the_readme_says_how_to_route_identity(root):
    text = (GCP / root / "README.md").read_text(encoding="utf-8")
    assert "identity_access" in text, root


def test_the_data_access_tutorial_routes_identity_with_the_category_that_works():
    text = (GCP / "gcp-foundation-data-access-audit-logs" / "TUTORIAL.md").read_text(encoding="utf-8")
    assert "add `identity_access` to `log_categories`" in text
    # Never the instruction that changes nothing: services in data_access_services without data_access_all.
    assert "to its `data_access_services`, then apply" not in text
    assert "`data_access_all`" in text
