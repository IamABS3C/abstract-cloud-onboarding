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


def test_launch_stack_url_uses_the_fixed_public_bucket():
    aws = _by_id()["aws-source-fixture-bucket"]
    assert links.launch_stack_url(aws) is None
    aws.formats = ["cloudformation", "launch-stack", "script"]
    url = links.launch_stack_url(aws)
    base = "https://abstract-cloud-templates-launch.s3.us-east-1.amazonaws.com"
    assert links.LAUNCH_BASE == base
    assert url.startswith("https://us-east-1.console.aws.amazon.com/cloudformation/home?region=us-east-1#/stacks/create/review?templateURL=")
    assert "templateURL=https%3A%2F%2Fabstract-cloud-templates-launch.s3.us-east-1.amazonaws.com%2Ftemplates%2Faws%2Faws-source-fixture-bucket%2Ftemplate.yaml" in url
    assert url.endswith("&stackName=abstract-source-fixture-bucket")
    assert links.launch_stack_url(aws, "eu-west-1").startswith("https://eu-west-1.console.aws.amazon.com/cloudformation/home?region=eu-west-1#")


def test_readme_carries_the_launch_stack_button():
    from tools.templates import generate
    aws = _by_id()["aws-source-fixture-bucket"]
    assert "Launch Stack" not in generate._readme(aws)
    aws.formats = ["cloudformation", "launch-stack", "script"]
    readme = generate._readme(aws)
    assert f"[![Launch Stack]({links.LAUNCH_BADGE})]({links.launch_stack_url(aws)})" in readme
    assert "Or from a shell" in readme
