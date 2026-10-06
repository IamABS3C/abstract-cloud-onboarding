from pathlib import Path

from tools.templates import links
from tools.templates.model import load_all

FIXTURES = Path(__file__).parent / "fixtures" / "templates"


def _by_id():
    return {t.id: t for t in load_all(FIXTURES)}


def test_azure_button_follows_the_readme_rule():
    ts = _by_id()
    hub = ts["azure-source-fixture-hub"]
    assert links.azure_button(hub) == links.deploy_to_azure(hub)
    assert links.azure_button(ts["gcp-source-fixture-topic"]) is None


def test_azure_button_absent_at_tenant_scope_without_a_portal_form():
    t = _by_id()["azure-source-fixture-sub"]
    t.raw["scope"], t.formats = "tenant", ["bicep", "arm", "script"]
    assert links.azure_button(t) is None


def test_public_links_and_launch_stack_key():
    ts = _by_id()
    gcp = links.public_links(ts["gcp-source-fixture-topic"])
    assert gcp["repo"] == f"https://github.com/{links.MIRROR}/tree/main/templates/gcp/gcp-source-fixture-topic"
    assert gcp["cloud_shell"] == links.cloud_shell(ts["gcp-source-fixture-topic"])
    assert "deploy_to_azure" not in gcp
    aws = ts["aws-source-fixture-bucket"]
    assert links.launch_stack_key(aws) is None
    aws.formats = ["cloudformation", "launch-stack", "script"]
    assert links.launch_stack_key(aws) == "templates/aws/aws-source-fixture-bucket/template.yaml"
