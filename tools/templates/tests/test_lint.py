import re
import subprocess
from pathlib import Path

import pytest
import yaml

from tools.templates import lint, model, publish
from tools.templates.model import ContractError, load_all, load_template
from tools.templates.tests.conftest import need, need_arm_ttk

GUARD_FIXTURES = Path(__file__).parent / "fixtures" / "guard"


def names(t):
    return [c[0] for c in lint.commands(t)]


def _guard_validate(data_file: str) -> int:
    """Run the real abstract.guard rules (not load_all - these are plain CFN
    fixtures living outside the */*/template.yml tree so load_all never sees them)."""
    r = subprocess.run(
        ["cfn-guard", "validate", "--rules", str(lint.GUARD_RULES),
         "--data", str(GUARD_FIXTURES / data_file), "--show-summary", "fail"],
        capture_output=True, text=True)
    return r.returncode


def _guard_validate_output(data_file: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["cfn-guard", "validate", "--rules", str(lint.GUARD_RULES),
         "--data", str(GUARD_FIXTURES / data_file), "--show-summary", "fail"],
        capture_output=True, text=True)


def test_commands_per_cloud(tree):
    assert names(load_template(tree / "azure" / "azure-source-fixture-hub")) == [
        "bicep-lint", "arm-ttk", "shellcheck:deploy.sh"]
    assert names(load_template(tree / "aws" / "aws-source-fixture-bucket")) == [
        "cfn-lint", "cfn-guard", "shellcheck:deploy.sh"]
    assert names(load_template(tree / "gcp" / "gcp-source-fixture-topic")) == [
        "terraform-fmt", "terraform-init", "terraform-validate", "tflint", "shellcheck:deploy.sh"]


def test_lint_skip_removes_exactly_the_named_check(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    (folder / "scripts").mkdir()
    (folder / "scripts" / "other.sh").write_text("#!/usr/bin/env bash\necho ok\n")
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["lint_skip"] = [{"check": "shellcheck:deploy.sh", "reason": "fixture skip of one script"}]
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    got = [c[0] for c in lint.commands(load_template(folder), honour_skips=True)]
    assert "shellcheck:deploy.sh" not in got
    assert "shellcheck:scripts/other.sh" in got and "arm-ttk" in got


def _arm_ttk_script(t):
    return dict((c[0], c[1]) for c in lint.commands(t))["arm-ttk"][-1]


def _set_skips(folder, skips):
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["lint_skip"] = skips
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    return load_template(folder)


def test_arm_ttk_always_skips_the_time_relative_api_version_rule(tree):
    script = _arm_ttk_script(load_template(tree / "azure" / "azure-source-fixture-hub"))
    assert lint.ALWAYS_SKIPPED_ARM_TTK == ["apiVersions Should Be Recent"]
    assert "-Skip 'apiVersions Should Be Recent'" in script


def test_per_test_arm_ttk_skip_is_passed_as_skip_and_keeps_the_check(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    t = _set_skips(folder, [{"check": "arm-ttk:Template Should Not Contain Blanks",
                             "reason": "empty defaults compile to []"}])
    assert "arm-ttk" in [c[0] for c in lint.commands(t)]
    script = _arm_ttk_script(t)
    assert "'Template Should Not Contain Blanks'" in script
    assert "'apiVersions Should Be Recent'" in script


def test_arm_ttk_skip_names_are_quoted_for_powershell(tree):
    script = lint._arm_ttk(tree / "azure" / "azure-source-fixture-hub", ["It's Odd"])[-1]
    assert "'It''s Odd'" in script


@pytest.mark.parametrize("check", ["arm-ttk", "shellcheck", "arm-ttk:", "shellcheck:", "lint", "bicep"])
def test_a_wholesale_or_unknown_lint_skip_fails_validate(tree, check):
    with pytest.raises(ContractError) as e:
        _set_skips(tree / "azure" / "azure-source-fixture-hub",
                   [{"check": check, "reason": "would silence a whole check"}])
    assert any("lint_skip/0/check" in p for p in e.value.problems), e.value.problems


@pytest.mark.parametrize("name", ["Not A Real Test", "password params must be secure",
                                  "Password-params-must-be-secure", "Password params must be secure "])
def test_an_arm_ttk_skip_that_names_no_arm_ttk_test_fails_validate(tree, name):
    with pytest.raises(ContractError) as e:
        _set_skips(tree / "azure" / "azure-source-fixture-hub",
                   [{"check": f"arm-ttk:{name}", "reason": "misspelled or stale test name"}])
    assert any("is not an ARM-TTK test" in p and repr(name) in p for p in e.value.problems), e.value.problems


def test_a_shellcheck_skip_for_a_script_that_does_not_exist_fails_validate(tree):
    with pytest.raises(ContractError) as e:
        _set_skips(tree / "azure" / "azure-source-fixture-hub",
                   [{"check": "shellcheck:gone.sh", "reason": "script was renamed since"}])
    assert any("shellcheck:gone.sh" in p and "no such script" in p for p in e.value.problems), e.value.problems


def test_a_bare_prefix_in_raw_lint_skip_no_longer_silences_every_check_it_prefixes(tree):
    """Schema validation refuses a bare `shellcheck` now; commands() must not honour one either
    (a Template built without load_template, or a schema regression, would otherwise skip every
    shellcheck:<script> check through the old prefix match)."""
    t = load_template(tree / "azure" / "azure-source-fixture-hub")
    t.raw["lint_skip"] = [{"check": "shellcheck", "reason": "x" * 10}, {"check": "arm-ttk", "reason": "x" * 10}]
    got = [c[0] for c in lint.commands(t)]
    assert "shellcheck:deploy.sh" in got
    assert "arm-ttk" in got


def test_every_real_lint_skip_check_name_is_valid():
    templates = load_all(Path(__file__).resolve().parents[3] / "templates")         # raises ContractError on any bad entry
    entries = [s["check"] for t in templates for s in t.raw.get("lint_skip", [])]
    assert entries and all(e.startswith("arm-ttk:") for e in entries)


def test_arm_ttk_test_names_list_the_always_skipped_rule():
    assert set(lint.ALWAYS_SKIPPED_ARM_TTK) <= set(model.ARM_TTK_TESTS)


def test_arm_ttk_test_names_match_the_pinned_module():
    """The checked-in list is what validate accepts; it must be exactly the deploymentTemplate and
    AllFiles test names of the pinned module (file name minus .test.ps1, `_` and `-` as spaces,
    which is how Test-AzTemplate names them). Re-run on every ARM-TTK pin change."""
    cases = Path(need_arm_ttk()).parent / "testcases"
    found = sorted(re.sub(r"[_-]", " ", p.name[:-len(".test.ps1")])
                   for group in ("deploymentTemplate", "AllFiles") for p in (cases / group).glob("*.test.ps1"))
    assert found == sorted(model.ARM_TTK_TESTS)


def test_arm_ttk_module_path_comes_from_env(tree, monkeypatch):
    t = load_template(tree / "azure" / "azure-source-fixture-hub")
    monkeypatch.setenv("ARM_TTK_PSD1", "/somewhere/arm-ttk.psd1")
    assert "Import-Module '/somewhere/arm-ttk.psd1'" in _arm_ttk_script(t)
    monkeypatch.delenv("ARM_TTK_PSD1")
    assert "Import-Module '/opt/arm-ttk/arm-ttk/arm-ttk.psd1'" in _arm_ttk_script(t)


ARM_TTK_FAIL = Path(__file__).parent / "fixtures" / "arm-ttk-fail"


def _run_arm_ttk(folder, skip=()):
    return subprocess.run(lint._arm_ttk(folder, list(skip)), capture_output=True, text=True)


def test_arm_ttk_with_a_missing_module_fails_closed(tree, monkeypatch):
    need("pwsh")
    monkeypatch.setenv("ARM_TTK_PSD1", "/nonexistent/arm-ttk.psd1")
    r = _run_arm_ttk(tree / "azure" / "azure-source-fixture-hub")
    assert r.returncode == 2, r.stdout + r.stderr
    assert "ARM-TTK module not found at /nonexistent/arm-ttk.psd1" in r.stdout


def test_arm_ttk_that_returns_no_results_fails_closed(tmp_path):
    need_arm_ttk()
    r = _run_arm_ttk(tmp_path)          # no azuredeploy.json: Test-AzTemplate returns nothing
    assert r.returncode == 2, r.stdout + r.stderr
    assert "ARM-TTK produced no results" in r.stdout


def test_arm_ttk_fails_a_template_that_breaks_a_rule():
    need_arm_ttk()
    r = _run_arm_ttk(ARM_TTK_FAIL)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "Variables Must Be Referenced" in r.stdout
    assert re.search(r"^arm-ttk-fail: arm-ttk [1-9]\d* tests, [1-9]\d* failed$", r.stdout, re.M), r.stdout


def test_arm_ttk_skip_of_the_failing_rule_makes_the_same_template_pass():
    need_arm_ttk()
    r = _run_arm_ttk(ARM_TTK_FAIL, skip=["Variables Must Be Referenced"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert re.search(r"^arm-ttk-fail: arm-ttk [1-9]\d* tests, 0 failed$", r.stdout, re.M), r.stdout


def test_lint_reports_one_arm_ttk_count_per_arm_template(tree):
    need_arm_ttk()
    need("az", "shellcheck")
    lines: list[str] = []
    findings = [f for f in lint.run(tree, report=lines.append) if f.check == "arm-ttk"]
    assert findings == []
    arm = sorted(f"azure/{t.id}" for t in load_all(tree) if t.cloud == "azure" and "arm" in t.formats)
    counted = sorted(m.group(1) for line in lines
                     if (m := re.match(r"^(\S+): arm-ttk [1-9]\d* tests, 0 failed$", line)))
    assert arm and counted == arm, lines


def test_real_arm_ttk_passes_the_rg_fixture(tree):
    """Runs wherever the module is: ARM_TTK_PSD1, else lint.ARM_TTK (the dev container's path).
    Under REQUIRE_TOOLS=1 a missing module FAILS this test; it used to skip whenever ARM_TTK_PSD1
    was unset, which is every CI run. A bare rc 0 is what the old wrapper returned when ARM-TTK
    never ran, so the count line must show tests actually ran."""
    need_arm_ttk()
    t = load_template(tree / "azure" / "azure-source-fixture-hub")
    name, argv, cwd = next(c for c in lint.commands(t) if c[0] == "arm-ttk")
    r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert re.search(r"^azure/azure-source-fixture-hub: arm-ttk [1-9]\d* tests, 0 failed$", r.stdout, re.M), r.stdout


def test_the_default_arm_ttk_path_is_where_the_dev_container_installs_it():
    """CI never sets ARM_TTK_PSD1, so lint.ARM_TTK must be exactly the module the dev container's
    install-tools.sh checks out: the repository root at /opt/arm-ttk holds arm-ttk/arm-ttk.psd1."""
    script = (Path(__file__).resolve().parents[3] / ".devcontainer" / "install-tools.sh").read_text()
    checkout = re.search(r'git -C (\S+) checkout -q FETCH_HEAD', script).group(1)
    assert re.search(rf'git -C {re.escape(checkout)} remote add origin https://github.com/Azure/arm-ttk', script)
    assert lint.ARM_TTK == f"{checkout}/arm-ttk/arm-ttk.psd1"


def test_clean_fixtures_lint_clean(tree):
    need("cfn-lint", "cfn-guard", "terraform", "tflint", "shellcheck", "az", "pwsh")
    need_arm_ttk()          # without the module, ARM-TTK now fails closed instead of passing
    findings = lint.run(tree)
    assert findings == [], "\n".join(f"{f.template} {f.check}: {f.output[:400]}" for f in findings)


def test_lint_then_publish_leaves_no_terraform_state_in_source(repo, tmp_path):
    """terraform init writes .terraform/ and .terraform.lock.hcl; lint must run the terraform
    checks in a throwaway copy so the source tree is untouched and publish still succeeds."""
    need("terraform", "tflint")
    findings = [f for f in lint.run(repo / "templates") if f.check.startswith(("terraform", "tflint"))]
    assert findings == [], "\n".join(f"{f.template} {f.check}: {f.output[:400]}" for f in findings)
    leftovers = sorted(str(p.relative_to(repo)) for p in (repo / "templates").rglob(".terraform*"))
    assert leftovers == []
    files = publish.build_mirror(repo, tmp_path / "mirror")
    assert "templates/gcp/gcp-source-fixture-topic/main.tf" in files


def test_terraform_checks_still_catch_a_format_error_in_the_copy(tree):
    need("terraform")
    tf = tree / "gcp" / "gcp-source-fixture-topic" / "main.tf"
    tf.write_text(tf.read_text().replace('  project = var.project_id', 'project=var.project_id'))
    findings = [f for f in lint.run(tree) if f.check == "terraform-fmt"]
    assert findings and findings[0].template == "gcp/gcp-source-fixture-topic"
    assert not (tree / "gcp" / "gcp-source-fixture-topic" / ".terraform").exists()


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
    findings = [f for f in lint.run(tree) if f.check == "shellcheck:deploy.sh"]
    assert findings and findings[0].template == "gcp/gcp-source-fixture-topic"


def test_missing_tool_is_reported_not_crashed(tree, monkeypatch):
    monkeypatch.setattr(lint, "commands",
                         lambda t, honour_skips=True: [("fake-check", ["abstract-no-such-tool-xyz"], t.path)])
    findings = lint.run(tree)
    assert len(findings) == 4
    assert all("abstract-no-such-tool-xyz is not installed" in f.output for f in findings)


# no_admin_wildcards positive controls: IAM Action is a string-or-list union in
# CloudFormation, and cfn-guard does not coerce one shape into the other, so each
# shape needs its own proof against the REAL rules file in guard/abstract.guard.

def test_admin_wildcard_scalar_action_fails():
    need("cfn-guard")
    assert _guard_validate("iam-action-scalar-wildcard.yaml") == 19  # 19 is a FAIL; 5 (bad rules file) or 101 (panic) is not


def test_admin_wildcard_list_action_with_wildcard_fails():
    need("cfn-guard")
    assert _guard_validate("iam-action-list-wildcard.yaml") == 19


def test_admin_wildcard_list_action_clean_passes():
    need("cfn-guard")
    assert _guard_validate("iam-action-list-clean.yaml") == 0


def test_admin_wildcard_notaction_only_is_out_of_scope():
    need("cfn-guard")
    assert _guard_validate("iam-notaction-only.yaml") == 0


def test_admin_wildcard_statement_as_single_object_fails():
    need("cfn-guard")
    assert _guard_validate("iam-statement-single-object-wildcard.yaml") == 19


# no_admin_wildcards_role_inline (review I7): AWS::IAM::Role's inline Properties.Policies
# is the same union shape and was previously unchecked. A role with no Policies key at all
# (the common case: ManagedPolicyArns only) must pass rather than fail on a missing property.

def test_role_with_no_inline_policies_passes():
    need("cfn-guard")
    assert _guard_validate("iam-role-no-policies-clean.yaml") == 0


def test_role_inline_scalar_wildcard_fails():
    need("cfn-guard")
    r = _guard_validate_output("iam-role-inline-scalar-wildcard.yaml")
    assert r.returncode == 19
    assert "no_admin_wildcards_role_inline" in r.stdout


def test_role_inline_list_wildcard_fails():
    need("cfn-guard")
    r = _guard_validate_output("iam-role-inline-list-wildcard.yaml")
    assert r.returncode == 19
    assert "no_admin_wildcards_role_inline" in r.stdout


def test_role_inline_statement_as_single_object_fails():
    need("cfn-guard")
    r = _guard_validate_output("iam-role-inline-single-object-wildcard.yaml")
    assert r.returncode == 19
    assert "no_admin_wildcards_role_inline" in r.stdout


def test_role_inline_scoped_policy_with_no_wildcard_passes():
    need("cfn-guard")
    assert _guard_validate("iam-role-inline-list-clean.yaml") == 0


# _arm_ttk interpolates the folder path (and the fixed module path) into a PowerShell
# single-quoted string. A folder containing a literal "'" (Windows/macOS both allow it)
# must have that quote escaped as '' or it breaks out of the string. Pure unit test,
# no pwsh required.

def test_arm_ttk_escapes_single_quote_in_folder_path(monkeypatch):
    monkeypatch.delenv("ARM_TTK_PSD1", raising=False)  # assert the default module path
    cmd = lint._arm_ttk(Path("/templates/It's here"))
    script = cmd[-1]
    assert "-TemplatePath '/templates/It''s here'" in script
    # and the fixed module path is escaped the same way (defensively, in case it
    # ever moves to a path containing a quote)
    assert "Import-Module '/opt/arm-ttk/arm-ttk/arm-ttk.psd1'" in script


def test_arm_ttk_escaped_path_round_trips_through_pwsh():
    need("pwsh")
    quoted = lint._pwsh_quote("/tmp/It's here")
    r = subprocess.run(["pwsh", "-NoProfile", "-Command", f"Write-Output '{quoted}'"],
                        capture_output=True, text=True)
    assert r.returncode == 0
    assert r.stdout.strip() == "/tmp/It's here"


def test_every_script_under_the_template_gets_its_own_shellcheck(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    (folder / "scripts").mkdir()
    (folder / "scripts" / "b.sh").write_text("#!/usr/bin/env bash\n")
    (folder / "scripts" / "a.sh").write_text("#!/usr/bin/env bash\n")
    got = [c for c in lint.commands(load_template(folder)) if c[0].startswith("shellcheck")]
    assert [c[0] for c in got] == ["shellcheck:deploy.sh", "shellcheck:scripts/a.sh", "shellcheck:scripts/b.sh"]
    assert got[1][1] == ["shellcheck", "-S", "warning", "scripts/a.sh"]


def test_shared_module_scripts_are_shellchecked_once_under_the_cloud_modules_label(tree):
    need("shellcheck")
    mod = tree / "azure" / "_modules" / "sentinel"
    mod.mkdir(parents=True)
    (mod / "setup.sh").write_text("#!/usr/bin/env bash\necho $UNQUOTED\nif [ x ]\n")
    findings = [f for f in lint.run(tree) if f.template == "azure/_modules"]
    assert [f.check for f in findings] == ["shellcheck:sentinel/setup.sh"]
