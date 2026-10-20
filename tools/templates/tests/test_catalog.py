import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from tools.templates import catalog, links
from tools.templates.tests.conftest import track

REPO = Path(__file__).resolve().parents[3]

NAMES = "zqxsyntheticcorp"


@pytest.fixture
def built(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("LEAK_NAME_PATTERNS", NAMES)

    def run():
        site, data, launch = tmp_path / "site", tmp_path / "data", tmp_path / "launch"
        pub = catalog.build(repo, site, data, launch, tmp_path / "mirror")
        return pub, site, data, launch
    return run


def test_every_template_is_public_without_staff_fields(built):
    pub, site, *_ = built()
    ids = {t["id"] for t in pub["templates"]}
    assert ids == {"aws-source-fixture-bucket", "azure-source-fixture-hub", "azure-source-fixture-sub", "gcp-source-fixture-topic"}
    on_disk = json.loads((site / "public.json").read_text())
    assert on_disk == pub
    for t in pub["templates"]:
        assert "live_test" not in t and "lint_skip" not in t
        assert t["links"]["repo"].startswith(f"https://github.com/{links.MIRROR}/tree/main/")
    hub = next(t for t in pub["templates"] if t["id"] == "azure-source-fixture-hub")
    assert "deploy_to_azure" in hub["links"] and hub["diagram"] is None and hub["launch_stack_key"] is None


def test_internal_text_never_reaches_public_json(repo, built):
    marker = "ZQX-INTERNAL-MARKER-41"
    note = repo / "internal" / "aws-note.md"
    note.write_text(f"# Field note\n\nOnly for staff: {marker} about aws-source-fixture-bucket.\n")
    track(repo, note)
    pub, site, data, _ = built()
    assert marker not in (site / "public.json").read_text()
    staff = json.loads((data / "staff.json").read_text())
    assert staff["templates"]["aws-source-fixture-bucket"]["notes"] == ["internal/aws-note.md"]
    assert staff["templates"]["aws-source-fixture-bucket"]["live_test"] == "static"
    assert any(n["path"] == "internal/aws-note.md" and marker in n["text"] and n["title"] == "Field note" for n in staff["notes"])



def test_a_note_is_listed_only_under_the_template_it_names_not_one_whose_id_prefixes_it(repo, built):
    """azure-destination-sentinel prefixes azure-destination-sentinel-app-by-graph: a substring test
    listed the longer template's notes under the shorter one."""
    note = repo / "internal" / "longer-id.md"
    note.write_text("# Longer id\n\nOnly about `aws-source-fixture-bucket-extra` and templates/aws/aws-source-fixture-bucket-v2/.\n")
    track(repo, note)
    _, _, data, _ = built()
    staff = json.loads((data / "staff.json").read_text())
    assert "internal/longer-id.md" not in staff["templates"]["aws-source-fixture-bucket"]["notes"]
    assert any(n["path"] == "internal/longer-id.md" for n in staff["notes"])


@pytest.mark.parametrize("text, hit", [
    ("about azure-destination-sentinel.", True),
    ("see templates/azure/azure-destination-sentinel/template.yml", True),
    ("`azure-destination-sentinel`", True),
    ("azure-destination-sentinel\nnext line", True),
    ("about azure-destination-sentinel-app-by-graph only", False),
    ("pre-azure-destination-sentinel", False),
    ("azure-destination-sentinel_v2", False),
])
def test_names_matches_the_whole_id_only(text, hit):
    assert catalog.names(text, "azure-destination-sentinel") is hit

def test_zip_is_deterministic_and_carries_shared_modules(repo, built):
    mod = repo / "templates" / "gcp" / "_modules" / "topic" / "main.tf"
    mod.parent.mkdir(parents=True)
    mod.write_text('resource "null_resource" "x" {}\n')
    track(repo, mod)
    _, site, *_ = built()
    first = (site / "zips" / "gcp-source-fixture-topic.zip").read_bytes()
    pub2, site, *_ = built()
    assert (site / "zips" / "gcp-source-fixture-topic.zip").read_bytes() == first
    gcp = next(t for t in pub2["templates"] if t["id"] == "gcp-source-fixture-topic")
    assert gcp["zip"] == {"path": "zips/gcp-source-fixture-topic.zip", "sha256": hashlib.sha256(first).hexdigest(), "size": len(first)}
    names = zipfile.ZipFile(site / "zips" / "gcp-source-fixture-topic.zip").namelist()
    assert "gcp-source-fixture-topic/main.tf" in names and "_modules/topic/main.tf" in names
    assert not any(n.endswith(".tfvars") for n in names)


def test_diagram_and_launch_stack_copies(repo, built):
    aws = repo / "templates" / "aws" / "aws-source-fixture-bucket"
    (aws / "diagram.png").write_bytes(b"\x89PNG\r\n\x1a\nfixture")
    yml = aws / "template.yml"
    yml.write_text(yml.read_text().replace("formats: [cloudformation, script]", "formats: [cloudformation, launch-stack, script]"))
    track(repo, aws / "diagram.png", yml)
    pub, site, _, launch = built()
    t = next(x for x in pub["templates"] if x["id"] == "aws-source-fixture-bucket")
    assert t["diagram"] == "diagrams/aws-source-fixture-bucket.png"
    assert (site / t["diagram"]).read_bytes() == b"\x89PNG\r\n\x1a\nfixture"
    assert t["launch_stack_key"] == "templates/aws/aws-source-fixture-bucket/template.yaml"
    assert (launch / t["launch_stack_key"]).read_bytes() == (aws / "template.yaml").read_bytes()
    assert sorted(p.relative_to(launch).as_posix() for p in launch.rglob("*") if p.is_file()) == [t["launch_stack_key"]]


def test_refuses_without_the_restricted_name_list(repo, tmp_path, monkeypatch):
    monkeypatch.delenv("LEAK_NAME_PATTERNS", raising=False)
    monkeypatch.delenv("LEAK_NAMES_FILE", raising=False)
    with pytest.raises(catalog.CatalogError) as e:
        catalog.build(repo, tmp_path / "s", tmp_path / "d", tmp_path / "l", tmp_path / "m")
    assert any("restricted-name" in p for p in e.value.problems)
    assert not (tmp_path / "s" / "public.json").exists()


def test_an_untracked_template_folder_stops_the_build(repo, tmp_path, monkeypatch):
    """template.yml is read from the working tree, so a folder git does not track must stop the build
    (its README is not in the mirror, so the mirror's index links a file that is not there)."""
    import shutil
    monkeypatch.setenv("LEAK_NAME_PATTERNS", NAMES)
    src = repo / "templates" / "gcp" / "gcp-source-fixture-topic"
    dst = repo / "templates" / "gcp" / "gcp-source-fixture-untracked"
    shutil.copytree(src, dst)
    (dst / "template.yml").write_text((dst / "template.yml").read_text().replace("gcp-source-fixture-topic", "gcp-source-fixture-untracked"))
    with pytest.raises(catalog.CatalogError):
        catalog.build(repo, tmp_path / "s", tmp_path / "d", tmp_path / "l", tmp_path / "m")
    assert not (tmp_path / "s" / "public.json").exists()


def _tree(mirror):
    files = [p for p in mirror.rglob("*") if p.is_file() and p.name != ".abstract-mirror"]
    return {"truncated": False, "tree": [{"type": "blob", "path": p.relative_to(mirror).as_posix(),
                                          "sha": catalog.git_blob_sha(p.read_bytes())} for p in files]}


def test_verify_tree_compares_every_published_file_with_the_mirror_repo(built, tmp_path):
    built()
    mirror = tmp_path / "mirror"
    assert catalog.verify_tree(mirror, fetch_json=lambda url: _tree(mirror), sleep=lambda s: None) == []
    stale = _tree(mirror)
    tf = next(e for e in stale["tree"] if e["path"] == "templates/gcp/gcp-source-fixture-topic/main.tf")
    tf["sha"] = "0" * 40
    stale["tree"] = [e for e in stale["tree"] if e["path"] != "templates/aws/aws-source-fixture-bucket/deploy.sh"]
    stale["tree"].append({"type": "blob", "path": "templates/gcp/removed-template/main.tf", "sha": "1" * 40})
    problems = catalog.verify_tree(mirror, fetch_json=lambda url: stale, sleep=lambda s: None, rounds=2)
    assert "templates/gcp/gcp-source-fixture-topic/main.tf: differs from the file built from this commit" in problems
    assert "templates/aws/aws-source-fixture-bucket/deploy.sh: missing from the public mirror" in problems
    assert "templates/gcp/removed-template/main.tf: in the public mirror but not built from this commit" in problems
    assert catalog.verify_tree(mirror, fetch_json=lambda url: {**_tree(mirror), "truncated": True}, sleep=lambda s: None, rounds=1) \
        == ["the public mirror's file listing came back truncated, so it cannot be compared"]


def test_verify_public_passes_when_raw_matches_and_retries_then_names_the_file(built, tmp_path):
    pub, *_ = built()
    mirror = tmp_path / "mirror"

    def good(url):
        return (mirror / url.split("/main/", 1)[1]).read_bytes()
    assert catalog.verify_public(mirror, pub, fetch=good, sleep=lambda s: None) == []
    calls = []

    def stale(url):
        calls.append(url)
        return b"old"
    problems = catalog.verify_public(mirror, pub, fetch=stale, sleep=lambda s: None, rounds=2)
    assert problems and all("differs from the file built from this commit" in p for p in problems)
    assert any(p.startswith("https://raw.githubusercontent.com/") and "azuredeploy.json" in p for p in problems)
    assert any("TUTORIAL.md" in p for p in problems)
    assert len(calls) == 2 * len(problems)


def test_a_nesting_master_gets_its_children_copied_where_it_looks(repo, built):
    aws = repo / "templates" / "aws" / "aws-source-fixture-bucket"
    yml = aws / "template.yml"
    yml.write_text(yml.read_text().replace("formats: [cloudformation, script]", "formats: [cloudformation, launch-stack, script]")
                   + "depends_on: [aws-source-fixture-bucket]\n")
    track(repo, yml)
    _, _, _, launch = built()
    nested = launch / "templates" / "aws" / "nested" / "aws-source-fixture-bucket.yaml"
    assert nested.read_bytes() == (aws / "template.yaml").read_bytes()


def test_guides_json_carries_each_cloud_guide(repo, built):
    import yaml

    from tools.templates.tests.test_guide_page import GUIDE
    (repo / "tools" / "guides").mkdir(parents=True, exist_ok=True)
    (repo / "tools" / "guides" / "aws.yml").write_text(yaml.safe_dump(GUIDE))
    _, site, _, _ = built()
    out = json.loads((site / "guides.json").read_text())
    assert out["version"] == 1 and out["guides"]["aws"]["plans"][0]["id"] == "bucket"


def test_guides_json_resolves_each_step_s_documentation_to_titles_and_links(repo, built):
    import copy

    import yaml

    from tools.templates import references
    from tools.templates.tests.test_guide_page import GUIDE
    g = copy.deepcopy(GUIDE)
    g["before"][0]["docs"] = ["pubsub-pull", "link-billing"]
    (repo / "tools" / "guides").mkdir(parents=True, exist_ok=True)
    (repo / "tools" / "guides" / "aws.yml").write_text(yaml.safe_dump(g))
    _, site, _, _ = built()
    out = json.loads((site / "guides.json").read_text())["guides"]["aws"]
    idx = references.index()
    assert out["before"][0]["docs"] == [{"title": idx[i]["title"], "url": idx[i]["url"]}
                                        for i in ("pubsub-pull", "link-billing")]
    assert "docs" not in out["after"][0]


def test_guides_json_resolves_a_step_shared_by_alias_once_per_place(repo, built):
    """The GCP guide repeats steps by YAML alias, so one dict sits in several plans. Resolving it in
    place twice would turn its ids into objects and then fail on them."""
    (repo / "tools" / "guides").mkdir(parents=True, exist_ok=True)
    real = (REPO / "tools" / "guides" / "gcp.yml").read_text()
    (repo / "tools" / "guides" / "gcp.yml").write_text(real)
    _, site, _, _ = built()
    g = json.loads((site / "guides.json").read_text())["guides"]["gcp"]
    steps = [*g["before"], *(s for p in g["plans"] for s in p["steps"]), *g.get("after", [])]
    assert steps and all(s["docs"] and all(set(d) == {"title", "url"} for d in s["docs"]) for s in steps)


def test_guides_json_is_empty_without_guides(built):
    _, site, _, _ = built()
    assert json.loads((site / "guides.json").read_text()) == {"version": 1, "guides": {}}
