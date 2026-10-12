"""Every Google Cloud template lists Google's documentation for what it builds, and its README and Cloud
Shell tutorial show those pages by title. Ids come from the reviewed list, tools/guides/references/google.json."""
import re
from pathlib import Path

import pytest
import yaml

from tools.templates import generate, references
from tools.templates.model import ContractError, load_all, load_template

REPO = Path(__file__).resolve().parents[3]
GCP = [t for t in load_all(REPO / "templates") if t.cloud == "gcp"]


def test_every_real_template_passes_the_reference_gate():
    assert references.template_problems(load_all(REPO / "templates"), references.index()) == []


def test_every_gcp_template_lists_at_least_one_page():
    assert GCP and all(t.raw.get("references") for t in GCP)


def _set(tree, cloud, tid, refs):
    folder = tree / cloud / tid
    data = yaml.safe_load((folder / "template.yml").read_text())
    if refs is None:
        data.pop("references", None)
    else:
        data["references"] = refs
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    return folder


def test_a_gcp_template_without_references_is_named_and_an_aws_one_is_not(tree):
    _set(tree, "gcp", "gcp-source-fixture-topic", None)
    found = references.template_problems(load_all(tree), references.index())
    assert found == ["gcp/gcp-source-fixture-topic: no references (Google documentation topic ids)"]


def test_an_unknown_or_same_title_reference_is_named(tree):
    _set(tree, "gcp", "gcp-source-fixture-topic", ["no-such-page", "route-to-pubsub", "sink-writer-identity"])
    found = references.template_problems(load_all(tree), references.index())
    assert any("unknown documentation id no-such-page" in p for p in found), found
    assert any("same title" in p for p in found), found


@pytest.mark.parametrize("refs", [[], ["Not An Id"]])
def test_the_schema_rejects_an_empty_or_malformed_list(tree, refs):
    folder = _set(tree, "gcp", "gcp-source-fixture-topic", refs)
    with pytest.raises(ContractError):
        load_template(folder)


def test_the_readme_lists_the_pages_by_title(tree):
    folder = _set(tree, "gcp", "gcp-source-fixture-topic", ["pubsub-create-topic", "link-billing"])
    readme = generate.expected_files(load_template(folder))["README.md"]
    section = readme.split("\n## Google documentation\n", 1)[1]
    idx = references.index()
    for i in ("pubsub-create-topic", "link-billing"):
        assert f"- [{idx[i]['title']}]({idx[i]['url']})" in section


def test_a_template_without_references_has_no_section(tree):
    t = load_template(tree / "aws" / "aws-source-fixture-bucket")
    assert "## Google documentation" not in generate.expected_files(t)["README.md"]


@pytest.mark.parametrize("t", GCP, ids=lambda t: t.id)
def test_each_gcp_readme_and_tutorial_shows_every_reference(t):
    idx = references.index()
    want = [f"[{idx[i]['title']}]({idx[i]['url']})" for i in t.raw["references"]]
    readme = (t.path / "README.md").read_text(encoding="utf-8").split("\n## Google documentation\n", 1)
    assert len(readme) == 2 and all(w in readme[1] for w in want), "README.md: run generate"
    block = re.search(r"<!-- abstract:references -->(.*?)<!-- /abstract:references -->",
                      (t.path / "TUTORIAL.md").read_text(encoding="utf-8"), re.S)
    assert block and "## Google documentation" in block.group(1) and all(w in block.group(1) for w in want)
