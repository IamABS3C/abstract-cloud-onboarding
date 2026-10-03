import shutil
from pathlib import Path

import pytest

from tools.templates import generate, publish


@pytest.fixture
def repo(tree, tmp_path, monkeypatch):
    root = tmp_path / "repo"
    (root / "docs" / "public").mkdir(parents=True)
    (root / "docs" / "public" / "README.md").write_text("# Public docs\n")
    (root / "LICENSE").write_text("Apache-2.0\n")
    (root / "SECURITY.md").write_text("# Security\n")
    shutil.move(str(tree), root / "templates")
    (root / "internal").mkdir()
    (root / "internal" / "notes.md").write_text("internal only\n")
    monkeypatch.setattr(generate, "compile_arm", lambda t: (t.path / "azuredeploy.json").read_text())
    generate.run(root / "templates", check=False)
    return root


def test_mirror_contains_templates_not_internal(repo, tmp_path):
    out = tmp_path / "mirror"
    files = publish.build_mirror(repo, out)
    assert "templates/aws/aws-source-fixture-bucket/template.yaml" in files
    assert "templates/azure/azure-source-fixture-hub/azuredeploy.json" in files
    assert not any(f.startswith("internal/") for f in files)
    assert not any("old-layout-folder" in f for f in files)
    assert (out / "README.md").read_text().startswith("# Abstract cloud templates")


def test_publish_refuses_denied_files(repo, tmp_path):
    (repo / "templates" / "gcp" / "gcp-source-fixture-topic" / "terraform.tfvars").write_text('project_id = "real"\n')
    (repo / "templates" / "gcp" / "gcp-source-fixture-topic" / "backend.tf").write_text("terraform {}\n")
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, tmp_path / "mirror")
    joined = "\n".join(e.value.problems)
    assert "terraform.tfvars" in joined and "backend.tf" in joined


def test_tfvars_example_is_allowed(repo, tmp_path):
    files = publish.build_mirror(repo, tmp_path / "mirror")
    assert "templates/gcp/gcp-source-fixture-topic/terraform.tfvars.example" in files


def test_clean_mirror_checks_clean(repo, tmp_path):
    out = tmp_path / "mirror"
    publish.build_mirror(repo, out)
    assert publish.check_mirror(out) == []


def test_link_to_another_repo_is_caught(repo, tmp_path):
    out = tmp_path / "mirror"
    publish.build_mirror(repo, out)
    readme = out / "templates" / "gcp" / "gcp-source-fixture-topic" / "README.md"
    readme.write_text(readme.read_text().replace("abstract-cloud-templates", "abstract-gcp-templates"))
    assert any("abstract-gcp-templates" in p for p in publish.check_mirror(out))


def test_link_without_branch_is_caught(repo, tmp_path):
    out = tmp_path / "mirror"
    publish.build_mirror(repo, out)
    readme = out / "templates" / "gcp" / "gcp-source-fixture-topic" / "README.md"
    readme.write_text(readme.read_text().replace("&cloudshell_git_branch=main", ""))
    assert any("cloudshell_git_branch" in p for p in publish.check_mirror(out))


def test_internal_folder_nested_in_a_template_is_denied(repo, tmp_path):
    leaked = repo / "templates" / "gcp" / "gcp-source-fixture-topic" / "internal"
    leaked.mkdir()
    (leaked / "notes.md").write_text("internal only\n")
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, tmp_path / "mirror")
    assert any("internal" in p for p in e.value.problems)


def test_tfstate_variant_without_a_trailing_dot_is_denied(repo, tmp_path):
    (repo / "templates" / "gcp" / "gcp-source-fixture-topic" / "terraform.tfstate-21700000000").write_text("{}\n")
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, tmp_path / "mirror")
    assert any("tfstate" in p for p in e.value.problems)


def test_plain_tfstate_file_is_denied(repo, tmp_path):
    (repo / "templates" / "gcp" / "gcp-source-fixture-topic" / "terraform.tfstate").write_text("{}\n")
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, tmp_path / "mirror")
    assert any("terraform.tfstate" in p for p in e.value.problems)


def test_symlinked_file_in_a_template_is_denied(repo, tmp_path):
    outside = tmp_path / "outside-secret.txt"
    outside.write_text("do-not-publish-this\n")
    link = repo / "templates" / "gcp" / "gcp-source-fixture-topic" / "leaked-file.txt"
    link.symlink_to(outside)
    out = tmp_path / "mirror"
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, out)
    assert any("leaked-file.txt" in p for p in e.value.problems)
    for f in out.rglob("*"):
        if f.is_file():
            assert "do-not-publish-this" not in f.read_text(errors="ignore")


def test_symlinked_directory_in_a_template_is_denied(repo, tmp_path):
    outside = tmp_path / "outside-secret-dir"
    outside.mkdir()
    (outside / "secret.txt").write_text("do-not-publish-this-either\n")
    link = repo / "templates" / "gcp" / "gcp-source-fixture-topic" / "linked-dir"
    link.symlink_to(outside, target_is_directory=True)
    out = tmp_path / "mirror"
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, out)
    assert any("linked-dir" in p for p in e.value.problems)
    for f in out.rglob("*"):
        if f.is_file():
            assert "do-not-publish-this-either" not in f.read_text(errors="ignore")


def test_symlinked_root_file_is_denied(repo, tmp_path):
    outside = tmp_path / "outside-license.txt"
    outside.write_text("not the real license\n")
    (repo / "LICENSE").unlink()
    (repo / "LICENSE").symlink_to(outside)
    out = tmp_path / "mirror"
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, out)
    assert any("LICENSE" in p for p in e.value.problems)
    assert not (out / "LICENSE").exists() or (out / "LICENSE").read_text() != "not the real license\n"


def test_out_equal_to_repo_root_is_refused(repo):
    with pytest.raises(publish.PublishError):
        publish.build_mirror(repo, repo)
    assert (repo / "LICENSE").is_file()


def test_out_is_an_ancestor_of_repo_root_is_refused(repo):
    with pytest.raises(publish.PublishError):
        publish.build_mirror(repo, repo.parent)
    assert (repo / "LICENSE").is_file()


def test_out_inside_templates_is_refused(repo):
    with pytest.raises(publish.PublishError):
        publish.build_mirror(repo, repo / "templates" / "x")
    assert (repo / "LICENSE").is_file()


def test_out_inside_docs_public_is_refused(repo):
    with pytest.raises(publish.PublishError):
        publish.build_mirror(repo, repo / "docs" / "public" / "x")
    assert (repo / "LICENSE").is_file()


def test_out_elsewhere_inside_repo_root_is_allowed(repo):
    out = repo / "dist" / "mirror"
    files = publish.build_mirror(repo, out)
    assert "README.md" in files


@pytest.mark.parametrize("name", [".ENV", "Backend.tf", "KEY.PEM", "prod.TFVARS"])
def test_denied_patterns_are_case_insensitive(repo, tmp_path, name):
    (repo / "templates" / "gcp" / "gcp-source-fixture-topic" / name).write_text("x\n")
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, tmp_path / "mirror")
    assert any(name in p for p in e.value.problems)


def test_link_to_missing_path_is_caught(repo, tmp_path):
    out = tmp_path / "mirror"
    publish.build_mirror(repo, out)
    shutil.rmtree(out / "templates" / "gcp" / "gcp-source-fixture-topic")
    (out / "notes.md").write_text(
        "[x](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/IamABS3C/abstract-cloud-templates"
        "&cloudshell_git_branch=main&cloudshell_workspace=templates/gcp/gcp-source-fixture-topic&cloudshell_tutorial=TUTORIAL.md)\n")
    assert any("gcp-source-fixture-topic" in p for p in publish.check_mirror(out))
