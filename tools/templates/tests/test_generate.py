import json
from pathlib import Path
from urllib.parse import unquote

import yaml

from tools.templates import generate, links
from tools.templates.model import Parameter, load_template
from tools.templates.tests.conftest import need


def test_links_point_at_the_mirror_on_main(tree):
    t = load_template(tree / "gcp" / "gcp-source-fixture-topic")
    url = links.cloud_shell(t)
    assert "cloudshell_git_repo=https://github.com/IamABS3C/abstract-cloud-templates" in url
    assert "cloudshell_git_branch=main" in url
    assert "cloudshell_workspace=templates/gcp/gcp-source-fixture-topic" in url
    az = load_template(tree / "azure" / "azure-source-fixture-hub")
    d = unquote(links.deploy_to_azure(az))
    assert "raw.githubusercontent.com/IamABS3C/abstract-cloud-templates/main/templates/azure/azure-source-fixture-hub/azuredeploy.json" in d
    assert "createUiDefinition.json" in d


def test_aws_parameters_example_is_cli_format(tree):
    files = generate.expected_files(load_template(tree / "aws" / "aws-source-fixture-bucket"))
    assert json.loads(files["parameters.example.json"]) == [
        {"ParameterKey": "BucketName", "ParameterValue": "acme-security-logs"},
        {"ParameterKey": "NamePrefix", "ParameterValue": "abstract"}]


def test_azure_parameters_example_is_arm_format(tree):
    t = load_template(tree / "azure" / "azure-source-fixture-hub")
    files = generate.expected_files(t, arm=json.loads((t.path / "azuredeploy.json").read_text()))
    doc = json.loads(files["parameters.example.json"])
    assert doc["parameters"] == {"eventHubName": {"value": "abstract-logs"}}


def test_gcp_tfvars_example(tree):
    files = generate.expected_files(load_template(tree / "gcp" / "gcp-source-fixture-topic"))
    assert files["terraform.tfvars.example"] == ('# Project id\nproject_id = "acme-logging"\n\n'
                                                 '# Topic name\n# topic_name = "abstract-logs"\n')


def test_gcp_tfvars_example_wraps_descriptions_and_writes_null_defaults(tree):
    t = load_template(tree / "gcp" / "gcp-source-fixture-topic")
    t.parameters.append(Parameter(name="labels", type="object", required=False, description="word " * 40))
    text = generate.expected_files(t)["terraform.tfvars.example"]
    assert "# labels = null" in text and "None" not in text
    assert all(len(line) <= 100 for line in text.splitlines())


def test_gcp_tfvars_example_shows_an_optional_example_commented_out(tree):
    t = load_template(tree / "gcp" / "gcp-source-fixture-topic")
    t.parameters[1].example = "abstract-audit"
    text = generate.expected_files(t)["terraform.tfvars.example"]
    assert '# topic_name = "abstract-audit"' in text and "\ntopic_name" not in text


def test_readme_has_deploy_and_parameters(tree):
    t = load_template(tree / "gcp" / "gcp-source-fixture-topic")
    readme = generate.expected_files(t)["README.md"]
    assert readme.startswith("# Fixture topic source\n")
    assert "cloudshell_git_branch=main" in readme
    assert "| `project_id` | string | yes |" in readme


def test_readme_escapes_table_cells(tree):
    folder = tree / "aws" / "aws-source-fixture-bucket"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["parameters"][0]["description"] = "Bucket | name <with>\nnewline"
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    readme = generate.expected_files(load_template(folder))["README.md"]
    row = [line for line in readme.splitlines() if line.startswith("| `BucketName`")]
    assert len(row) == 1 and "\\|" in row[0] and "&lt;with&gt;" in row[0]


def test_readme_code_spans_keep_literal_angle_brackets(tree):
    # GitHub does not decode HTML entities inside a code span, so an escaped command shows
    # "&lt;name&gt;" to the customer who copies it. Commands keep their real characters; only
    # the table separator is escaped, and a backtick in the command widens the fence.
    folder = tree / "aws" / "aws-source-fixture-bucket"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["parameters"][0]["find_it"] = "aws s3 ls s3://<bucket> | head -1 `x`"
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    readme = generate.expected_files(load_template(folder))["README.md"]
    row = [line for line in readme.splitlines() if line.startswith("| `BucketName`")][0]
    assert "&lt;" not in row and "<bucket>" in row
    assert "`` aws s3 ls s3://<bucket> \\| head -1 `x` ``" in row


def test_readme_inline_code_in_prose_keeps_literal_characters(tree):
    # A description may carry its own `code`; the text around it is escaped, the code is not.
    folder = tree / "aws" / "aws-source-fixture-bucket"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["parameters"][0]["description"] = "Use <yours>, e.g. `az login --username <clientId>` | done"
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    readme = generate.expected_files(load_template(folder))["README.md"]
    row = [line for line in readme.splitlines() if line.startswith("| `BucketName`")][0]
    assert "Use &lt;yours&gt;, e.g. `az login --username <clientId>` \\| done" in row


def test_readme_shell_line_says_or_only_after_a_button(tree):
    folder = tree / "aws" / "aws-source-fixture-bucket"           # script format, no button
    readme = generate.expected_files(load_template(folder))["README.md"]
    assert "From a shell, in this folder:" in readme and "Or from a shell" not in readme


def test_check_reports_missing_then_clean_then_hand_edit(tree):
    need("az")
    assert generate.run(tree, check=True)                     # nothing generated yet
    generate.run(tree, check=False)
    assert generate.run(tree, check=True) == []
    readme = tree / "aws" / "aws-source-fixture-bucket" / "README.md"
    readme.write_text(readme.read_text() + "hand edit\n")
    stale = generate.run(tree, check=True)
    assert stale == ["aws/aws-source-fixture-bucket/README.md"]


# model._problems (review I4) now refuses a secret/securestring parameter that carries an
# example or default in template.yml, so that scenario can no longer reach generate.py through
# load_template. generate._example()'s own redaction is kept as an independent, second gate (in
# case a Parameter object with a real value ever reaches generate.py some other way), and these
# tests exercise it directly by constructing the Parameter rather than going through template.yml.

def test_aws_secret_parameter_is_never_written(tree):
    folder = tree / "aws" / "aws-source-fixture-bucket"
    t = load_template(folder)
    t.parameters.append(Parameter(name="ApiToken", type="securestring", required=False,
                                  description="Token", default="real-default-value"))
    files = generate.expected_files(t)
    assert '"<ApiToken>"' in files["parameters.example.json"]
    assert "real-default-value" not in files["parameters.example.json"]


def test_gcp_secret_parameter_is_never_written(tree):
    folder = tree / "gcp" / "gcp-source-fixture-topic"
    t = load_template(folder)
    t.parameters.append(Parameter(name="api_key", type="string", secret=True, required=True,
                                  description="Key", example="sk-live-123"))
    files = generate.expected_files(t)
    # An UPPERCASE placeholder since the 2026-10-12 page review (G21): deploy.sh refuses it, and a shell never reads
    # it as a redirection the way it reads <api_key>.
    assert 'api_key = "API_KEY"' in files["terraform.tfvars.example"]
    assert "sk-live-123" not in files["terraform.tfvars.example"]


def test_azure_secret_parameter_is_never_written(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    t = load_template(folder)
    t.parameters.append(Parameter(name="adminPassword", type="securestring", secret=True,
                                  required=True, description="Password", example="hunter2"))
    files = generate.expected_files(t, arm=json.loads((folder / "azuredeploy.json").read_text()))
    assert '"<adminPassword>"' in files["parameters.example.json"]
    assert "hunter2" not in files["parameters.example.json"]


def test_secret_parameter_with_example_is_refused_at_the_model_layer(tree):
    """The primary gate (review I4): template.yml itself cannot declare this."""
    from tools.templates.model import ContractError

    folder = tree / "gcp" / "gcp-source-fixture-topic"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["parameters"].append({"name": "api_key", "type": "string", "secret": True, "required": True,
                               "description": "Key", "example": "sk-live-123"})
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    try:
        load_template(folder)
        assert False, "expected ContractError"
    except ContractError as e:
        assert any("api_key" in p and "secret" in p for p in e.problems)


def test_check_reports_hand_edit_without_az(tree, monkeypatch):
    fixture_arm = json.loads((tree / "azure" / "azure-source-fixture-hub" / "azuredeploy.json").read_text())
    monkeypatch.setattr(generate, "compile_arm", lambda t: json.dumps(fixture_arm, indent=2) + "\n")
    generate.run(tree, check=False)
    assert generate.run(tree, check=True) == []
    p = tree / "gcp" / "gcp-source-fixture-topic" / "terraform.tfvars.example"
    p.write_text("project_id = \"edited\"\n")
    assert generate.run(tree, check=True) == ["gcp/gcp-source-fixture-topic/terraform.tfvars.example"]


def test_aws_parameters_example_renders_array_as_comma_joined_string(tree):
    folder = tree / "aws" / "aws-source-fixture-bucket"
    t = load_template(folder)
    t.parameters.append(Parameter(name="AllowedPrefixes", type="array", required=False,
                                  description="Prefixes", example=["a", "b", "c"]))
    files = generate.expected_files(t)
    doc = json.loads(files["parameters.example.json"])
    row = next(p for p in doc if p["ParameterKey"] == "AllowedPrefixes")
    assert row["ParameterValue"] == "a,b,c"


def test_aws_parameters_example_renders_bool_as_lowercase_true_false(tree):
    folder = tree / "aws" / "aws-source-fixture-bucket"
    t = load_template(folder)
    t.parameters.append(Parameter(name="EnableVersioning", type="bool", required=False,
                                  description="Versioning", example=True))
    files = generate.expected_files(t)
    doc = json.loads(files["parameters.example.json"])
    row = next(p for p in doc if p["ParameterKey"] == "EnableVersioning")
    assert row["ParameterValue"] == "true"


def _rich_hub(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    data = yaml.safe_load((folder / "template.yml").read_text())
    data.update(when_to_use="You stream Azure logs.", when_not_to_use="You already have a hub.",
                prerequisites=["Register Microsoft.EventHub"], cost="Per throughput unit.",
                verify=[{"check": "Hubs exist", "command": "az eventhubs eventhub list", "healthy": "Three hubs"},
                        "az group show"])
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    (folder / "examples").mkdir()
    (folder / "examples" / "hybrid.parameters.json").write_text("{}\n")
    return folder


def test_readme_renders_guidance_prerequisites_cost_verify_table_and_examples(tree):
    folder = _rich_hub(tree)
    readme = generate.expected_files(load_template(folder), arm=json.loads((folder / "azuredeploy.json").read_text()))["README.md"]
    assert "## When to use\n\nYou stream Azure logs.\n\n**Not for:** You already have a hub." in readme
    assert readme.index("## When to use") < readme.index("## Deploy") < readme.index("## Prerequisites")
    assert "- Register Microsoft.EventHub" in readme
    assert "## Cost\n\nPer throughput unit." in readme
    assert "| Check | Command | Healthy when |" in readme
    assert "| Hubs exist | `az eventhubs eventhub list` | Three hubs |" in readme
    assert "```bash\naz group show\n```" in readme
    assert "## Example parameter profiles" in readme and "- `hybrid.parameters.json`" in readme


def test_plain_string_verify_still_renders_as_a_code_block(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    t = load_template(folder)
    t.raw["verify"] = ["az group show"]
    readme = generate.expected_files(t, arm=json.loads((folder / "azuredeploy.json").read_text()))["README.md"]
    assert "## Verify\n\n```bash\naz group show\n```" in readme
    assert "## When to use" not in readme and "## Cost" not in readme and "| Check |" not in readme


def test_tenant_scope_readme_has_no_button_without_a_portal_form(tree):
    # A plain template-URI portal button is unproven at tenant scope (spec footnote †), so a tenant
    # template gets a Deploy-to-Azure button only once it declares a portal form (portal-ui).
    import dataclasses
    t = load_template(tree / "azure" / "azure-source-fixture-sub")
    tenant = dataclasses.replace(t, raw={**t.raw, "scope": "tenant"}, formats=["bicep", "arm", "script"])
    assert "deploytoazurebutton" not in generate.expected_files(tenant, arm={})["README.md"]
    assert "./deploy.sh" in generate.expected_files(tenant, arm={})["README.md"]
    with_form = dataclasses.replace(tenant, formats=["bicep", "arm", "portal-ui", "script"])
    assert "deploytoazurebutton" in generate.expected_files(with_form, arm={})["README.md"]
    sub_arm_only = dataclasses.replace(t, formats=["bicep", "arm", "script"])
    assert "deploytoazurebutton" in generate.expected_files(sub_arm_only, arm={})["README.md"]


def test_readme_lists_only_the_example_profiles_that_validate_and_publish(tree):
    """validate (params.check) and publish (SUBDIR_GLOBS) cover examples/*.parameters.json only, so
    the README must list exactly those: a notes.txt would be listed but never published."""
    folder = tree / "gcp" / "gcp-source-fixture-topic"
    (folder / "examples").mkdir()
    (folder / "examples" / "team.parameters.json").write_text('{"parameters": {}}\n')
    (folder / "examples" / "notes.txt").write_text("scratch\n")
    readme = generate.expected_files(load_template(folder))["README.md"]
    assert "- `team.parameters.json`" in readme
    assert "notes.txt" not in readme


# --- GCP tutorials: the shared sections are generated, so no tutorial can dead-end again ---

MARKED = """# Fixture topic source

Intro written by hand.

<!-- abstract:signin --><!-- /abstract:signin -->

<!-- abstract:check --><!-- /abstract:check -->

<!-- abstract:deploy --><!-- /abstract:deploy -->

## Verify

Hand-written checks.

<!-- abstract:cleanup --><!-- /abstract:cleanup -->

<!-- abstract:terraform --><!-- /abstract:terraform -->

<!-- abstract:tfapply --><!-- /abstract:tfapply -->

<!-- abstract:tfremove --><!-- /abstract:tfremove -->
"""


def _tutorial(tree, guided_step, monkeypatch):
    folder = tree / "gcp" / "gcp-source-fixture-topic"
    (folder / "TUTORIAL.md").write_text(MARKED)
    (folder / "backend.tf.example").write_text('terraform {\n  backend "gcs" {\n    bucket = "acme-abstract-tfstate"\n    prefix = "x"\n  }\n}\n')
    monkeypatch.setattr(generate, "guided_step", lambda t: guided_step)
    return generate.expected_files(load_template(folder))["TUTORIAL.md"]


def test_a_script_backed_tutorial_runs_the_guided_step_and_offers_complete_terraform(tree, monkeypatch):
    text = _tutorial(tree, 4, monkeypatch)
    assert "Intro written by hand." in text and "Hand-written checks." in text
    assert "gcloud auth login --update-adc" in text
    assert "./tools/gcp-guided-setup/audit-gcp-estate.sh" in text
    # Step 4 alone stops without a logging project and never makes the key Abstract needs, so the
    # pipeline tutorial runs the steps around it: project, pipeline, access, test, connect.
    for n in (3, 4, 5, 9, 10):
        assert f"./tools/gcp-guided-setup/abstract-gcp-setup.sh --step {n}" in text, n
    assert text.index("--step 3") < text.index("--step 4") < text.index("--step 5")
    assert "./tools/gcp-guided-setup/abstract-gcp-setup.sh --state ~/.abstract-gcp-setup.env --remove" in text
    assert "## Terraform instead" in text
    for cmd in ("--versioning", "backend.tf.example > backend.tf", "cp terraform.tfvars.example terraform.tfvars",
                "terraform plan -out=abstract.tfplan", "terraform apply abstract.tfplan", "terraform destroy"):
        assert cmd in text, cmd
    assert "<<EOF" not in text and "<< EOF" not in text


def test_a_later_step_tutorial_says_what_must_run_first(tree, monkeypatch):
    text = _tutorial(tree, 6, monkeypatch)
    assert "./tools/gcp-guided-setup/abstract-gcp-setup.sh --step 6" in text
    assert "steps 3 to 5" in text


def test_a_terraform_only_tutorial_deploys_with_terraform(tree, monkeypatch):
    text = _tutorial(tree, None, monkeypatch)
    assert "## Deploy with Terraform" in text and "## Terraform instead" not in text
    assert "Run step" not in text and "--remove" not in text   # only the read-only steps 1 and 2, in Check first
    assert "terraform apply abstract.tfplan" in text and "terraform destroy" in text


def test_a_tutorial_without_markers_is_left_alone(tree):
    folder = tree / "gcp" / "gcp-source-fixture-topic"
    assert "TUTORIAL.md" not in generate.expected_files(load_template(folder))


def test_a_tutorial_that_can_create_the_logging_project_keeps_state_elsewhere():
    # Terraform cannot keep its state in a project it has not created yet.
    repo = Path(__file__).resolve().parents[3]
    text = generate.expected_files(load_template(repo / "templates" / "gcp" / "gcp-foundation-logging-project"))["TUTORIAL.md"]
    assert '--project="$STATE_PROJECT"' in text and "export STATE_PROJECT=EXISTING_PROJECT_ID" in text
    other = generate.expected_files(load_template(repo / "templates" / "gcp" / "gcp-source-audit-logs-project"))["TUTORIAL.md"]
    assert "STATE_PROJECT=EXISTING_PROJECT_ID" not in other


# F28: a multi-line verify command collapsed into one table line turned `PROBE=… gcloud …` into one
# command (the assignment became a prefix and every later command an argument to the first).
def test_multi_line_verify_command_renders_as_its_own_block(tree):
    folder = tree / "azure" / "azure-source-fixture-hub"
    t = load_template(folder)
    t.raw["verify"] = [{"check": "A fresh event flows", "command": "PROBE=p-1\n  gcloud a \"$PROBE\"\nsleep 75\n",
                        "healthy": "It arrives."},
                       {"check": "Hubs exist", "command": "az eventhubs eventhub list", "healthy": "Three hubs"}]
    readme = generate.expected_files(t, arm=json.loads((folder / "azuredeploy.json").read_text()))["README.md"]
    assert "| A fresh event flows | see below | It arrives. |" in readme
    assert "| Hubs exist | `az eventhubs eventhub list` | Three hubs |" in readme
    assert "**A fresh event flows:**\n\n```bash\nPROBE=p-1\ngcloud a \"$PROBE\"\nsleep 75\n```" in readme
    assert readme.index("| Hubs exist |") < readme.index("**A fresh event flows:**")


def test_no_real_readme_folds_a_multi_line_command_into_a_cell():
    root = Path(__file__).resolve().parents[3] / "templates"
    from tools.templates.model import load_all
    multi = [(t, v) for t in load_all(root) for v in t.raw.get("verify") or []
             if isinstance(v, dict) and "\n" in str(v.get("command", "")).strip()]
    # 5 GCP and 2 Azure when F28 was found. The GCP ones are one command each since the 2026-10-12 page review (G13:
    # the probe loop is script step 9 now), so the Azure two remain; a new one is checked the same way.
    assert len(multi) >= 2
    for t, v in multi:
        readme = (t.path / "README.md").read_text(encoding="utf-8")
        first = str(v["command"]).strip().splitlines()[0].strip()
        assert f"\n{first}\n" in readme, (t.id, v["check"])
        assert f"| {generate._cell(v['check'])} | see below |" in readme, (t.id, v["check"])


def test_site_guide_anchor_must_exist_on_the_page(tmp_path):
    """A README's guide link with a #part that the page lacks opens the page at its start. The anchor must be an element id
    or a view (data-view) on the built page; an old id the page's router aliases does not count."""
    import shutil

    import pytest

    real = Path(__file__).resolve().parents[3]
    src = real / "templates" / "azure" / "azure-destination-sentinel-discovery"
    folder = tmp_path / "templates" / "azure" / src.name
    shutil.copytree(src, folder)
    # No committed template links a guide #part since the guide dropped its Discover tab: give the copy one.
    with open(folder / "template.yml", "a", encoding="utf-8") as fh:
        fh.write("site_guide: sentinel-guide#discover\n")
    page = tmp_path / "docs" / "public" / "sentinel-guide" / "index.html"
    page.parent.mkdir(parents=True)
    t = load_template(folder)
    assert t.raw["site_guide"] == "sentinel-guide#discover"
    page.write_text('<section class="view" data-view="discover"></section>')
    assert "sentinel-guide/#discover)" in generate._readme(t)
    page.write_text('<section class="view" data-view="discovery-old"></section><script>var ALIASES={"discover":"x"}</script>')
    with pytest.raises(ValueError, match="no id or view named 'discover'"):
        generate._readme(t)
    assert generate._page_has_anchor('<p id="discover">', "discover")
    assert not generate._page_has_anchor('<p id="discover-steps">', "discover")
    assert not generate._page_has_anchor('<p data-id="discover">', "discover")


def test_every_site_guide_link_resolves_on_the_committed_page():
    real = Path(__file__).resolve().parents[3]
    from tools.templates.model import load_all

    seen = 0
    for t in load_all(real / "templates"):
        sg = t.raw.get("site_guide")
        if sg:
            folder, _, anchor = sg.partition("#")
            page = (real / "docs" / "public" / folder / "index.html").read_text(encoding="utf-8")
            assert not anchor or generate._page_has_anchor(page, anchor), f"{t.id}: {sg}"
            seen += 1
    assert seen
