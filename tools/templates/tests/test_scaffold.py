from pathlib import Path

import yaml

from tools.templates import scaffold
from tools.templates.__main__ import main

FIX = Path(__file__).parent / "fixtures" / "catalog"
CATALOG = FIX / "azure.fixture.yml"
CORPUS = FIX / "azure.corpus.fixture.yml"

ARM = {"parameters": {
    "eventHubName": {"type": "string", "metadata": {"description": "Event Hub name"}},
    "location": {"type": "string", "defaultValue": "[resourceGroup().location]"},
    "sku": {"type": "string", "defaultValue": "Standard", "allowedValues": ["Basic", "Standard"]},
    "adminPassword": {"type": "securestring"},
    "tokenDefault": {"type": "securestring", "defaultValue": "oops"},
    "settings": {"type": "secureObject"},
    "retention": {"type": "int", "defaultValue": 7},
    "flag": {"type": "bool", "defaultValue": True},
},
    "outputs": {"hubName": {"type": "string", "value": "x"}, "where": {"type": "string", "value": "y"}}}


def entry(i=0):
    return yaml.safe_load(CATALOG.read_text())["entries"][i]


def draft(i=0, corpus=True, **kw):
    node = yaml.safe_load(CORPUS.read_text()) if corpus else None
    return yaml.safe_load(scaffold.draft("azure", "azure-source-fixture", ARM, entry(i), node, **kw))


def test_parameters_map_required_default_and_types():
    p = {x["name"]: x for x in draft()["parameters"]}
    assert list(p) == list(ARM["parameters"])               # ARM order
    assert p["eventHubName"]["required"] is True and "default" not in p["eventHubName"]
    assert p["eventHubName"]["description"] == "Event Hub name"
    assert p["location"] == {"name": "location", "type": "string", "required": False,
                             "description": "REVIEW: describe location", "default": "[resourceGroup().location]"}
    assert p["sku"]["allowed"] == ["Basic", "Standard"]
    assert p["retention"]["type"] == "int" and p["retention"]["default"] == 7
    assert p["flag"]["type"] == "bool"


def test_securestring_never_carries_a_default_and_secureobject_is_a_secret_object():
    p = {x["name"]: x for x in draft()["parameters"]}
    assert p["adminPassword"]["type"] == "securestring" and p["adminPassword"]["required"] is True
    assert "default" not in p["tokenDefault"] and p["tokenDefault"]["required"] is False
    assert p["settings"]["type"] == "object" and p["settings"]["secret"] is True and "default" not in p["settings"]


def test_permissions_creates_outputs_and_scope_map():
    d = draft()
    assert d["permissions"][0] == {"role": "Contributor", "where": "the resource group",
                                   "why": "Deployer: create the namespace"}
    assert d["creates"] == ["An Event Hub namespace", "Three Event Hubs"]
    assert d["outputs"] == ["hubName", "where"]
    assert d["scope"] == "resource-group" and d["role"] == "source" and d["live_test"] == "canary"
    assert d["depends_on"] == [] and d["id"] == "azure-source-fixture" and d["cloud"] == "azure"
    assert d["prerequisites"] == ["Register Microsoft.EventHub"] and d["cost"] == "Per throughput unit."
    assert d["when_to_use"] and d["when_not_to_use"]


def test_verify_drops_absent_keys():
    assert draft()["verify"] == [{"check": "Hubs exist", "command": "az eventhubs eventhub list", "healthy": "Three hubs"},
                                 {"check": "Namespace is active"}]


def test_abstract_integration_is_derived_from_the_corpus_node_or_omitted():
    assert draft()["abstract"] == {"integration": "azure_eventhub"}
    assert "abstract" not in draft(corpus=False)


def test_long_title_gets_a_review_placeholder_and_missing_lists_do_too():
    d = draft(1)
    assert d["title"].startswith("REVIEW: ") and d["live_test"] == "canary" and d["scope"] == "subscription"
    assert d["never_touches"] == ["REVIEW: what this template never changes"]
    assert yaml.safe_load(scaffold.draft("azure", "azure-access-x", ARM, entry(2), None))["live_test"] == "static"


def test_formats_and_depends_on_are_passed_through():
    d = draft(formats=["arm", "script"], depends_on=["azure-foundation-x"])
    assert d["formats"] == ["arm", "script"] and d["depends_on"] == ["azure-foundation-x"]


def test_cli_writes_template_yml_lists_placeholders_and_refuses_to_overwrite(tmp_path, capsys):
    import json
    arm = tmp_path / "compiled.json"
    arm.write_text(json.dumps(ARM))
    out = tmp_path / "azure-source-fixture"
    argv = ["scaffold", "azure", "azure-source-fixture", "--arm", str(arm), "--catalog", "azure.fixture.longtitle",
            "--catalog-file", str(CATALOG), "--formats", "bicep,arm", "--out", str(out)]
    assert main(argv) == 0
    written = yaml.safe_load((out / "template.yml").read_text())
    assert written["formats"] == ["bicep", "arm"] and written["title"].startswith("REVIEW: ")
    assert "REVIEW:" in capsys.readouterr().err
    before = (out / "template.yml").read_text()
    assert main(argv) == 1
    assert (out / "template.yml").read_text() == before


GCP_FIXTURE = Path(__file__).parent / "fixtures" / "templates" / "gcp" / "gcp-source-fixture-topic"


def test_tf_draft_reads_variables_and_outputs_and_maps_gcp_scope(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "variables.tf").write_text(
        (GCP_FIXTURE / "variables.tf").read_text()
        + 'variable "key" {\n  type      = string\n  sensitive = true\n  default   = "secret"\n}\n'
        + 'variable "days" {\n  type    = number\n  default = 7\n  validation {\n'
          '    condition     = var.days > 0\n    error_message = "Must be positive."\n  }\n}\n')
    (root / "outputs.tf").write_text('output "topic_id" {\n  value = "x"\n}\n')
    e = {"category": "source", "title": "Fixture", "scope": "Billing account", "summary": "A fixture template."}
    d = yaml.safe_load(scaffold.draft_tf("gcp", "gcp-source-fixture", root, e))
    assert d["scope"] == "billing-account"
    assert d["formats"] == ["terraform", "script", "cloud-shell"]
    assert d["outputs"] == ["topic_id"]
    by = {p["name"]: p for p in d["parameters"]}
    assert by["project_id"]["required"] is True and by["topic_name"]["default"] == "abstract-logs"
    assert by["key"]["type"] == "securestring" and "default" not in by["key"]
    assert by["days"]["type"] == "int" and "Must be positive." in by["days"]["description"]


def test_tf_draft_without_a_catalog_entry_leaves_review_placeholders(tmp_path):
    d = yaml.safe_load(scaffold.draft_tf("gcp", "gcp-source-new-thing", GCP_FIXTURE, None))
    assert d["title"].startswith("REVIEW:") and d["role"] == "source"
