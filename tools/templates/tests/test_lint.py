from pathlib import Path

import yaml

from tools.templates import lint
from tools.templates.model import load_template
from tools.templates.tests.conftest import need


def names(t):
    return [c[0] for c in lint.commands(t)]


def test_commands_per_cloud(tree):
    assert names(load_template(tree / "azure" / "azure-source-fixture-hub")) == [
        "bicep-lint", "arm-ttk", "shellcheck"]
    assert names(load_template(tree / "aws" / "aws-source-fixture-bucket")) == [
        "cfn-lint", "cfn-guard", "shellcheck"]
    assert names(load_template(tree / "gcp" / "gcp-source-fixture-topic")) == [
        "terraform-fmt", "terraform-init", "terraform-validate", "tflint", "shellcheck"]


def test_lint_skip_removes_a_check(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["lint_skip"] = [{"check": "arm-ttk", "reason": "fixture has no resources to test"}]
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    assert "arm-ttk" not in [c[0] for c in lint.commands(load_template(folder), honour_skips=True)]


def test_clean_fixtures_lint_clean(tree):
    need("cfn-lint", "cfn-guard", "terraform", "tflint", "shellcheck", "az", "pwsh")
    findings = lint.run(tree)
    assert findings == [], "\n".join(f"{f.template} {f.check}: {f.output[:400]}" for f in findings)


def test_unencrypted_queue_is_caught(tree):
    need("cfn-guard")
    cfn = tree / "aws" / "aws-source-fixture-bucket" / "template.yaml"
    cfn.write_text(cfn.read_text().replace("      SqsManagedSseEnabled: true\n", ""))
    findings = [f for f in lint.run(tree) if f.check == "cfn-guard"]
    assert findings and findings[0].template == "aws/aws-source-fixture-bucket"


def test_shell_error_is_caught(tree):
    need("shellcheck")
    (tree / "gcp" / "gcp-source-fixture-topic" / "deploy.sh").write_text(
        "#!/usr/bin/env bash\nterraform apply -var-file=terraform.tfvars $UNQUOTED\nif [ x ]\n")
    findings = [f for f in lint.run(tree) if f.check == "shellcheck"]
    assert findings and findings[0].template == "gcp/gcp-source-fixture-topic"


def test_missing_tool_is_reported_not_crashed(tree, monkeypatch):
    monkeypatch.setattr(lint, "commands",
                         lambda t, honour_skips=True: [("fake-check", ["abstract-no-such-tool-xyz"], t.path)])
    findings = lint.run(tree)
    assert len(findings) == 3
    assert all("abstract-no-such-tool-xyz is not installed" in f.output for f in findings)
