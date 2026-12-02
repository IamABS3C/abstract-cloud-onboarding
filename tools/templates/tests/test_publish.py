import shutil
from pathlib import Path

import pytest

from tools.templates import publish
from tools.templates.tests.conftest import git, track

# the `repo` fixture (a tmp git repository shaped like the real one, with templates/ generated
# via a monkeypatched compile_arm and everything staged) lives in conftest.py so test_cli.py can
# reuse it too. Files planted by a test are staged with track(), because publish reads only
# git-tracked files.

# A synthetic restricted-name list. Never a real customer name: this file is in the repository.
SYNTHETIC_NAMES = "zqxsyntheticcorp|zqxothercorp"

GCP = Path("templates") / "gcp" / "gcp-source-fixture-topic"


def plant(repo: Path, rel: str, text: str = "x\n") -> Path:
    p = repo / GCP / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    track(repo, p)
    return p


def test_mirror_contains_templates_not_internal(repo, tmp_path):
    out = tmp_path / "mirror"
    files = publish.build_mirror(repo, out)
    assert "templates/aws/aws-source-fixture-bucket/template.yaml" in files
    assert "templates/azure/azure-source-fixture-hub/azuredeploy.json" in files
    assert not any(f.startswith("internal/") for f in files)
    assert not any(f.startswith("templates/gcp/terraform/") for f in files)
    assert (out / "README.md").read_text().startswith("# Abstract cloud templates")


def test_publish_refuses_denied_files(repo, tmp_path):
    plant(repo, "terraform.tfvars", 'project_id = "real"\n')
    plant(repo, "backend.tf", "terraform {}\n")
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
    assert publish.check_mirror(out, SYNTHETIC_NAMES) == []


def test_link_to_another_repo_is_caught(repo, tmp_path):
    out = tmp_path / "mirror"
    publish.build_mirror(repo, out)
    readme = out / "templates" / "gcp" / "gcp-source-fixture-topic" / "README.md"
    readme.write_text(readme.read_text().replace("abstract-cloud-templates", "abstract-gcp-templates"))
    assert any("abstract-gcp-templates" in p for p in publish.check_mirror(out, SYNTHETIC_NAMES))


def test_link_without_branch_is_caught(repo, tmp_path):
    out = tmp_path / "mirror"
    publish.build_mirror(repo, out)
    readme = out / "templates" / "gcp" / "gcp-source-fixture-topic" / "README.md"
    readme.write_text(readme.read_text().replace("&cloudshell_git_branch=main", ""))
    assert any("cloudshell_git_branch" in p for p in publish.check_mirror(out, SYNTHETIC_NAMES))


def test_internal_folder_nested_in_a_template_is_denied(repo, tmp_path):
    plant(repo, "internal/notes.md", "internal only\n")
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, tmp_path / "mirror")
    assert any("internal" in p for p in e.value.problems)


def test_tfstate_variant_without_a_trailing_dot_is_denied(repo, tmp_path):
    plant(repo, "terraform.tfstate-21700000000", "{}\n")
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, tmp_path / "mirror")
    assert any("tfstate" in p for p in e.value.problems)


def test_plain_tfstate_file_is_denied(repo, tmp_path):
    plant(repo, "terraform.tfstate", "{}\n")
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, tmp_path / "mirror")
    assert any("terraform.tfstate" in p for p in e.value.problems)


def test_symlinked_file_in_a_template_is_denied(repo, tmp_path):
    outside = tmp_path / "outside-secret.txt"
    outside.write_text("do-not-publish-this\n")
    link = repo / GCP / "leaked-file.md"
    link.symlink_to(outside)
    track(repo, link)
    out = tmp_path / "mirror"
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, out)
    assert any("leaked-file.md" in p for p in e.value.problems)
    for f in out.rglob("*"):
        if f.is_file():
            assert "do-not-publish-this" not in f.read_text(errors="ignore")


def test_symlinked_directory_in_a_template_is_denied(repo, tmp_path):
    outside = tmp_path / "outside-secret-dir"
    outside.mkdir()
    (outside / "secret.md").write_text("do-not-publish-this-either\n")
    link = repo / GCP / "linked-dir"
    link.symlink_to(outside, target_is_directory=True)
    track(repo, link)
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
    track(repo, repo / "LICENSE")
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
    plant(repo, name)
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
    assert any("gcp-source-fixture-topic" in p for p in publish.check_mirror(out, SYNTHETIC_NAMES))


# I1: the source set is git-tracked files on a per-template allowlist; DENIED stays as a second
# layer; check_mirror scans the result for keys, service-account JSON and restricted names.

# Every one of these was proven to reach the mirror before the allowlist (review finding I1).
LEAKS = [".npmrc", ".terraformrc", ".env.local", "credentials.json", "key.json", "id_rsa",
         "cert.p12", "cert.pfx", "prod.tfvars.json", "x.auto.tfvars.json", "crash.log", "AGENTS.md",
         "terraform/.terraformrc", "sub/credentials.json"]


@pytest.mark.parametrize("name", LEAKS)
def test_tracked_file_off_the_allowlist_is_refused(repo, tmp_path, name):
    plant(repo, name, "secret-value-that-must-not-ship\n")
    out = tmp_path / "mirror"
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, out)
    assert any(Path(name).name in p for p in e.value.problems), e.value.problems
    # refused before anything was copied: no partial mirror carrying the file
    assert not any("secret-value-that-must-not-ship" in f.read_text(errors="ignore")
                   for f in out.rglob("*") if f.is_file())


def test_agents_md_is_caught_by_the_deny_layer_even_though_md_is_allowed():
    # *.md is on the allowlist, so AGENTS.md is refused only by DENIED: the second layer is load-bearing.
    assert publish._denied("AGENTS.md") and publish._denied("claude.md")


def test_untracked_file_never_reaches_the_mirror(repo, tmp_path):
    (repo / GCP / "credentials.json").write_text('{"secret": "untracked"}\n')
    (repo / GCP / "notes.md").write_text("untracked but allowlisted\n")
    files = publish.build_mirror(repo, tmp_path / "mirror")
    assert not any(f.endswith(("credentials.json", "notes.md")) for f in files)
    assert not (tmp_path / "mirror" / GCP / "credentials.json").exists()


def test_nested_git_repository_is_refused(repo, tmp_path):
    nested = repo / GCP / "vendored"
    nested.mkdir()
    (nested / "README.md").write_text("nested repo\n")
    git(nested, "init", "-q")
    git(nested, "add", "-A")
    git(nested, "commit", "-q", "-m", "nested")
    git(repo, "add", "-A")   # stages the nested repository as a gitlink, not as files
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, tmp_path / "mirror")
    assert any("vendored" in p for p in e.value.problems), e.value.problems


def test_repo_that_is_not_a_git_work_tree_is_refused(repo, tmp_path):
    shutil.rmtree(repo / ".git")
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, tmp_path / "mirror")
    assert any("git" in p for p in e.value.problems)


def test_declared_parser_path_is_allowed(repo, tmp_path):
    import yaml
    folder = repo / GCP
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["abstract"] = {"integration": "google_cloud_pub_sub", "parser": "parsers/topic.yml"}
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    plant(repo, "parsers/topic.yml", "processors: []\n")
    files = publish.build_mirror(repo, tmp_path / "mirror")
    assert "templates/gcp/gcp-source-fixture-topic/parsers/topic.yml" in files


def test_undeclared_yaml_is_refused(repo, tmp_path):
    plant(repo, "parsers/topic.yml", "processors: []\n")
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, tmp_path / "mirror")
    assert any("parsers/topic.yml" in p for p in e.value.problems)


def test_parser_path_outside_the_template_is_refused(repo, tmp_path):
    import yaml
    folder = repo / GCP
    data = yaml.safe_load((folder / "template.yml").read_text())
    data["abstract"] = {"integration": "google_cloud_pub_sub", "parser": "../../../internal/notes.md"}
    (folder / "template.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, tmp_path / "mirror")
    assert any("abstract.parser" in p for p in e.value.problems)


def test_docs_public_off_the_allowlist_is_refused(repo, tmp_path):
    p = repo / "docs" / "public" / "export.json"
    p.write_text("{}\n")
    track(repo, p)
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, tmp_path / "mirror")
    assert any("export.json" in p for p in e.value.problems)


# content gates: positive controls, each catching a file planted in an otherwise clean mirror

def _built(repo, tmp_path) -> Path:
    out = tmp_path / "mirror"
    publish.build_mirror(repo, out)
    return out


@pytest.mark.parametrize("text", [
    "-----BEGIN PRIVATE KEY-----\nMIIE\n-----END PRIVATE KEY-----\n",
    "-----BEGIN RSA PRIVATE KEY-----\nMIIE\n",
    "-----BEGIN OPENSSH PRIVATE KEY-----\nb3Bl\n",
])
def test_private_key_in_mirror_is_caught(repo, tmp_path, text):
    out = _built(repo, tmp_path)
    (out / "docs" / "key-notes.md").write_text(text)
    problems = publish.check_mirror(out, SYNTHETIC_NAMES)
    assert any("key-notes.md" in p and "private key" in p for p in problems), problems


@pytest.mark.parametrize("text", ['{"type": "service_account"}', '{\n  "type"  :\t"service_account",\n}'])
def test_service_account_json_in_mirror_is_caught(repo, tmp_path, text):
    out = _built(repo, tmp_path)
    (out / "templates" / "gcp" / "gcp-source-fixture-topic" / "parameters.example.json").write_text(text)
    problems = publish.check_mirror(out, SYNTHETIC_NAMES)
    assert any("parameters.example.json" in p and "service account" in p for p in problems), problems


def test_secret_in_a_tracked_allowlisted_source_file_is_caught_end_to_end(repo, tmp_path):
    p = repo / "docs" / "public" / "guide.md"
    p.write_text("paste this:\n-----BEGIN EC PRIVATE KEY-----\nMHcC\n")
    track(repo, p)
    out = _built(repo, tmp_path)
    assert any("guide.md" in x and "private key" in x for x in publish.check_mirror(out, SYNTHETIC_NAMES))


def test_restricted_name_in_mirror_is_caught_without_echoing_it(repo, tmp_path):
    out = _built(repo, tmp_path)
    (out / "docs" / "case-study.md").write_text("Rolled out for ZQXSyntheticCorp last quarter.\n")
    (out / "docs" / "diagram.svg").write_text("<svg><text>zqxothercorp</text></svg>\n")
    problems = publish.check_mirror(out, SYNTHETIC_NAMES)
    hits = [p for p in problems if "restricted" in p]
    assert any("case-study.md" in p for p in hits) and any("diagram.svg" in p for p in hits), problems
    assert not any("zqx" in p.lower() for p in problems)


def test_restricted_name_at_line_start_and_end_is_caught(repo, tmp_path):
    out = _built(repo, tmp_path)
    (out / "docs" / "edge.md").write_text("zqxsyntheticcorp\n")
    assert any("edge.md" in p for p in publish.check_mirror(out, SYNTHETIC_NAMES))


def test_restricted_name_inside_a_word_or_base64_is_not_caught(repo, tmp_path):
    out = _built(repo, tmp_path)
    (out / "docs" / "noise.md").write_text(
        "azqxsyntheticcorpb\n![x](data:image/png;base64,AAAzqxsyntheticcorpAAA+/=)\n")
    assert publish.check_mirror(out, SYNTHETIC_NAMES) == []


def test_name_gate_fails_closed_without_a_list(repo, tmp_path):
    out = _built(repo, tmp_path)
    problems = publish.check_mirror(out, None)
    assert any("restricted-name" in p for p in problems)


def test_name_list_source_matches_build_public(repo, monkeypatch):
    """Same source of truth as export/build-public.sh: LEAK_NAME_PATTERNS wins, else the
    LEAK_NAMES_FILE / export/.public-deny-names file joined with |."""
    monkeypatch.delenv("LEAK_NAME_PATTERNS", raising=False)
    monkeypatch.delenv("LEAK_NAMES_FILE", raising=False)
    assert publish.leak_name_patterns(repo) is None
    (repo / "export").mkdir()
    (repo / "export" / ".public-deny-names").write_text("zqxsyntheticcorp\n\nzqxothercorp\n")
    assert publish.leak_name_patterns(repo) == "zqxsyntheticcorp|zqxothercorp"
    monkeypatch.setenv("LEAK_NAME_PATTERNS", "zqxenvcorp")
    assert publish.leak_name_patterns(repo) == "zqxenvcorp"


# I3: build_mirror replaces only a previous mirror (marked) or an empty folder

def test_existing_non_empty_folder_without_marker_is_refused(repo, tmp_path):
    out = tmp_path / "precious"
    out.mkdir()
    (out / "thesis.md").write_text("only copy\n")
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, out)
    assert any(publish.MARKER in p for p in e.value.problems)
    assert (out / "thesis.md").read_text() == "only copy\n"


def test_previous_mirror_output_is_rebuilt(repo, tmp_path):
    out = tmp_path / "mirror"
    publish.build_mirror(repo, out)
    assert (out / publish.MARKER).is_file()
    (out / "stale.md").write_text("from an older build\n")
    files = publish.build_mirror(repo, out)
    assert not (out / "stale.md").exists()
    assert publish.MARKER not in files
    assert (out / publish.MARKER).is_file()


def test_empty_existing_folder_is_used(repo, tmp_path):
    out = tmp_path / "empty"
    out.mkdir()
    assert "README.md" in publish.build_mirror(repo, out)


def test_out_that_is_a_file_is_refused(repo, tmp_path):
    out = tmp_path / "a-file"
    out.write_text("keep\n")
    with pytest.raises(publish.PublishError):
        publish.build_mirror(repo, out)
    assert out.read_text() == "keep\n"


def test_marker_that_is_a_symlink_does_not_count(repo, tmp_path):
    out = tmp_path / "precious"
    out.mkdir()
    (out / "thesis.md").write_text("only copy\n")
    (tmp_path / "real-marker").write_text("")
    (out / publish.MARKER).symlink_to(tmp_path / "real-marker")
    with pytest.raises(publish.PublishError):
        publish.build_mirror(repo, out)
    assert (out / "thesis.md").is_file()


def test_repo_git_cannot_read_names_gits_reason(tmp_path):
    # A directory git refuses to read (here: no repository at all) must surface git's own
    # reason — in CI the real cause was "dubious ownership", which the old message hid.
    root = tmp_path / "plain"
    (root / "templates").mkdir(parents=True)
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(root, tmp_path / "out")
    assert e.value.problems[0].startswith(f"refusing to publish: git cannot read {root} (")
    assert "not a git repository" in e.value.problems[0]


AZ = Path("templates") / "azure" / "azure-source-fixture-hub"


def plant_az(repo: Path, rel: str, text: str = "x\n", base: Path = AZ) -> Path:
    p = repo / base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    track(repo, p)
    return p


@pytest.mark.parametrize("rel", ["examples/hybrid.parameters.json", "content/rule.yaml", "content/parser.kql",
                                 "scripts/x.sh", "scripts/x.ps1", "bicepconfig.json", "diagram.spec.json"])
def test_subfolder_and_new_top_level_files_are_published(repo, tmp_path, rel):
    plant_az(repo, rel)
    files = publish.build_mirror(repo, tmp_path / "mirror")
    assert f"{AZ.as_posix()}/{rel}" in files


@pytest.mark.parametrize("rel", ["examples/hybrid.json", "content/tool.py", "scripts/x.py", "scripts/x.bicep", "payload/x.py", "payload/x.bicep"])
def test_subfolder_files_off_that_folders_globs_are_refused(repo, tmp_path, rel):
    plant_az(repo, rel)
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, tmp_path / "mirror")
    assert rel in "\n".join(e.value.problems)


def test_shared_modules_json_is_published(repo, tmp_path):
    plant_az(repo, "sentinel/acs-fields.json", base=Path("templates") / "azure" / "_modules")
    files = publish.build_mirror(repo, tmp_path / "mirror")
    assert "templates/azure/_modules/sentinel/acs-fields.json" in files


@pytest.mark.parametrize("text,label", [
    ("Endpoint=sb://x.servicebus.windows.net/;SharedAccessKeyName=k;SharedAccessKey=" + "Ab1+/" * 5 + "\n",
     "SharedAccessKey"),
    ("DefaultEndpointsProtocol=https;AccountName=a;AccountKey=" + "Zz9+/" * 9 + "==\n", "AccountKey"),
])
def test_real_shaped_key_literal_in_mirror_is_caught_with_its_path(repo, tmp_path, text, label):
    out = _built(repo, tmp_path)
    (out / "docs" / "x.json").write_text(text)
    problems = publish.check_mirror(out, SYNTHETIC_NAMES)
    assert any("x.json" in p and label in p for p in problems), problems
    assert not any("Ab1+/" in p or "Zz9+/" in p for p in problems), "the literal must not be echoed"


def test_key_literal_gate_runs_without_a_name_list(repo, tmp_path):
    out = _built(repo, tmp_path)
    (out / "docs" / "x.json").write_text("SharedAccessKey=" + "A" * 24)
    assert any("x.json" in p and "SharedAccessKey" in p for p in publish._content_problems(out, None))


@pytest.mark.parametrize("text", [
    "SharedAccessKey=<your-key>",
    '"connectionString": "[concat(\'Endpoint=sb://x/;SharedAccessKey=\', listKeys(variables(\'rule\'), \'2017-04-01\').primaryKey)]"',
    '"[listKeys(resourceId(\'Microsoft.EventHub/namespaces/authorizationRules\', \'ns\', \'r\'), \'2017-04-01\').primaryConnectionString]"',
    "AccountKey=<key>",
])
def test_placeholders_and_arm_expressions_are_not_key_literals(repo, tmp_path, text):
    out = _built(repo, tmp_path)
    (out / "docs" / "x.json").write_text(text)
    assert publish.check_mirror(out, SYNTHETIC_NAMES) == []


def test_content_folder_allows_release_notes_by_exact_name_only():
    from pathlib import PurePosixPath as P
    def ok(rel):
        return publish._allowed(P(rel), publish.TEMPLATE_FILES["azure"], publish.TEMPLATE_GLOBS,
                                publish.TEMPLATE_GLOBS, set(), publish.SUBDIR_GLOBS)
    assert ok("content/ReleaseNotes.md")
    assert not ok("content/NOTES.md") and not ok("content/readme.md") and not ok("content/evil.py")
    assert not ok("content/AGENTS.md") or publish._denied("AGENTS.md")


# --- links are checked in every published text file, not only *.md (B6) ---

M = "IamABS3C/abstract-cloud-templates"


@pytest.mark.parametrize("name", ["createUiDefinition.json", "x.yml", "x.yaml", "main.bicep", "deploy.sh",
                                  "q.kql", "main.tf", "notes.md"])
@pytest.mark.parametrize("url,why", [
    ("https://raw.githubusercontent.com/IamABS3C/Abstract-MS-Azure-/main/solutions/brand/portal-badge.png",
     "raw link into another repository"),
    ("https://github.com/IamABS3C/Abstract-MS-Azure-/blob/main/docs/azure-app-registrations.md",
     "link into another repository"),
    ("https://github.com/iamabs3c/abstract-gcp-templates/blob/main/README.md", "link into another repository"),
    (f"https://github.com/{M}-archive/blob/main/README.md", "link into another repository"),
    (f"https://raw.githubusercontent.com/{M}/main/docs/brand/no-such-badge.png", "is not in the mirror"),
    (f"https://github.com/{M}/blob/main/docs/azure/no-such-doc.md", "is not in the mirror"),
    (f"https://raw.githubusercontent.com/{M}/some-branch/LICENSE", f"not on {'main'}"),
])
def test_a_bad_github_link_in_any_published_text_file_is_caught(repo, tmp_path, name, url, why):
    out = _built(repo, tmp_path)
    planted = out / "templates" / "azure" / "azure-source-fixture-hub" / name
    planted.write_text('{"badge": "' + url + '"}\n')
    problems = publish.check_mirror(out, SYNTHETIC_NAMES)
    assert any(name in p and why in p for p in problems), problems


def test_mirror_links_that_resolve_in_the_mirror_pass_in_json(repo, tmp_path):
    out = _built(repo, tmp_path)
    form = out / "templates" / "azure" / "azure-source-fixture-hub" / "createUiDefinition.json"
    form.write_text('{"a": "https://raw.githubusercontent.com/' + M + '/main/LICENSE",'
                    ' "b": "https://github.com/' + M + '/blob/main/SECURITY.md.",'
                    ' "c": "https://github.com/' + M + '/tree/main/templates/azure",'
                    ' "d": "https://github.com/Microsoft/Application-Insights-Workbooks/blob/master/schema/workbook.json"}\n')
    assert publish.check_mirror(out, SYNTHETIC_NAMES) == []


def test_a_validation_regex_that_looks_like_a_url_is_not_a_crash(repo, tmp_path):
    out = _built(repo, tmp_path)
    form = out / "templates" / "azure" / "azure-source-fixture-hub" / "createUiDefinition.json"
    form.write_text('{"regex": "^https://[A-Za-z0-9.-]+/secrets/[A-Za-z0-9-]+$"}\n')
    assert publish.check_mirror(out, SYNTHETIC_NAMES) == []


# --- content gate parity with export/build-public.sh (B7). Canaries are assembled at run time so
# no literal token, path or id sits in this file; tests/ never publishes either way. ---

_U = "/" + "Users/"


def _plant_text(out: Path, name: str, text: str) -> None:
    (out / "docs" / name).write_text(text)


@pytest.mark.parametrize("name", ["notes.md", "form.json", "deploy.sh"])
@pytest.mark.parametrize("text,why", [
    (f"see {_U}someone/private/notes.txt", "absolute local path"),
    ("AK" + "IA" + "Q" * 16, "AWS access key id"),
    ("token: xo" + "xb-" + "0" * 10 + "-aaaaaaaaaaaa", "Slack token"),
    ("Authorization: " + "Bearer " + "a" * 24, "bearer token"),
    ("authorization:bearer " + "A1._-" * 5, "bearer token"),
    ("page " + "0123abcd" + "-e2a2-" + "1234-5678-" + "0123456789ab", "Notion object id"),
    ("Paste the Enrollment " + "Token here", "enrollment token"),
])
def test_each_build_public_leak_class_is_caught(repo, tmp_path, name, text, why):
    out = _built(repo, tmp_path)
    _plant_text(out, name, f"before\n{text}\nafter\n")
    problems = publish.check_mirror(out, SYNTHETIC_NAMES)
    assert any(name in p and why in p for p in problems), problems
    assert not any(text in p for p in problems)          # the matched value is never echoed


@pytest.mark.parametrize("i", range(5))
def test_each_abstract_account_id_is_caught(repo, tmp_path, i):
    acct = publish.ABSTRACT_ACCOUNT_IDS[i]
    out = _built(repo, tmp_path)
    _plant_text(out, "roles.json", '{"principal": "arn:aws:iam::' + acct + ':root"}\n')
    problems = publish.check_mirror(out, SYNTHETIC_NAMES)
    assert any("roles.json" in p and "Abstract AWS account id" in p for p in problems), problems
    assert not any(acct in p for p in problems)


def test_a_file_over_90_mb_is_caught_without_reading_it(repo, tmp_path):
    out = _built(repo, tmp_path)
    big = out / "docs" / "huge.png"
    with big.open("wb") as fh:
        fh.truncate(90 * 1024 * 1024 + 1)                 # sparse: costs no disk
    problems = publish.check_mirror(out, SYNTHETIC_NAMES)
    assert any("huge.png" in p and "over 90 MB" in p for p in problems), problems


def test_a_file_of_exactly_90_mb_passes_the_size_gate(repo, tmp_path):
    out = _built(repo, tmp_path)
    with (out / "docs" / "edge.png").open("wb") as fh:
        fh.truncate(90 * 1024 * 1024)
    assert not any("over 90 MB" in p for p in publish.check_mirror(out, SYNTHETIC_NAMES))


def test_leak_patterns_skip_binary_files_and_base64_payloads_like_build_public(repo, tmp_path):
    out = _built(repo, tmp_path)
    (out / "docs" / "pic.png").write_bytes(b"\x89PNG\0" + (_U + "x/y").encode())
    payload = "iVBORw0KGgo" + "AK" + "IA" + "Q" * 16 + "AAAA"      # the run sits INSIDE the base64 text
    _plant_text(out, "inline.md", f"![x](data:image/png;base64,{payload})\n")
    assert publish.check_mirror(out, SYNTHETIC_NAMES) == []


def test_gcp_root_lockfile_publishes_only_at_the_top_level(repo, tmp_path):
    plant(repo, ".terraform.lock.hcl", "# lock\n")
    files = publish.build_mirror(repo, tmp_path / "mirror")
    assert "templates/gcp/gcp-source-fixture-topic/.terraform.lock.hcl" in files
    plant(repo, "sub/.terraform.lock.hcl", "# lock\n")
    plant(repo, ".envrc", "export X=1\n")
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, tmp_path / "mirror2")
    joined = "\n".join(e.value.problems)
    assert "sub/.terraform.lock.hcl" in joined and ".envrc" in joined


def test_gcp_guided_setup_publishes_at_the_same_path(repo, tmp_path):
    d = repo / "tools" / "gcp-guided-setup"
    d.mkdir(parents=True)
    (d / "preflight.sh").write_text("#!/usr/bin/env bash\n")
    (d / "WALKTHROUGH.md").write_text("# Guided setup\n")
    (d / "sink_routes.py").write_text("print(1)\n")
    (d / "notes.txt").write_text("scratch\n")
    track(repo, d / "preflight.sh", d / "WALKTHROUGH.md", d / "sink_routes.py")
    files = publish.build_mirror(repo, tmp_path / "mirror")
    assert {"tools/gcp-guided-setup/preflight.sh", "tools/gcp-guided-setup/WALKTHROUGH.md",
            "tools/gcp-guided-setup/sink_routes.py"} <= set(files)   # both scripts call the helper
    track(repo, d / "notes.txt")
    with pytest.raises(publish.PublishError) as e:
        publish.build_mirror(repo, tmp_path / "mirror2")
    assert any("notes.txt" in p for p in e.value.problems)


# --- AWS: terraform test files publish; a nested stack never loads from GitHub raw ---------------

AWS = Path("templates") / "aws" / "aws-source-fixture-bucket"


@pytest.mark.parametrize("rel", ["terraform/tests/guards.tftest.hcl", "terraform/examples/multi-source/main.tf"])
def test_terraform_tests_and_examples_are_published(repo, tmp_path, rel):
    plant_az(repo, rel, base=AWS)
    assert f"{AWS.as_posix()}/{rel}" in publish.build_mirror(repo, tmp_path / "mirror")


RAW = "https://raw.githubusercontent.com/IamABS3C/abstract-cloud-templates/main/templates/aws/x/template.yaml"


@pytest.mark.parametrize("name,text", [
    ("template.yaml", f"Resources:\n  S:\n    Type: AWS::CloudFormation::Stack\n    Properties:\n      TemplateURL: !Sub \"{RAW}\"\n"),
    ("template.yaml", f"Resources:\n  S:\n    Type: AWS::CloudFormation::Stack\n    Properties:\n      TemplateURL:\n        Fn::Sub: \"{RAW}\"\n"),
    ("x.json", '{"Resources": {"S": {"Properties": {"TemplateURL": "' + RAW + '"}}}}\n'),
    ("x.yml", f"stack:\n  templateURL: {RAW}\n"),
])
def test_a_template_url_on_github_raw_is_caught(repo, tmp_path, name, text):
    out = _built(repo, tmp_path)
    (out / AWS / name).write_text(text)
    problems = publish.check_mirror(out, SYNTHETIC_NAMES)
    assert any(name in p and "raw.githubusercontent.com" in p and "S3" in p for p in problems), problems


def test_a_template_url_on_s3_passes(repo, tmp_path):
    out = _built(repo, tmp_path)
    (out / AWS / "template.yaml").write_text(
        "Resources:\n  S:\n    Type: AWS::CloudFormation::Stack\n    Properties:\n"
        "      TemplateURL: !Sub \"${TemplateBaseUrl}/aws-source-cloudtrail-s3-sqs.yaml\"\n")
    assert publish.check_mirror(out, SYNTHETIC_NAMES) == []


def test_the_retired_gcp_deploy_script_is_not_published():
    # One GCP path (guided setup spec 2b): the guided script replaced deploy-abstract-gcp.sh.
    assert not (Path(__file__).resolve().parents[3] / "tools" / "gcp-guided-setup" / "deploy-abstract-gcp.sh").exists()


# --- payload files are decoded and unpacked before the content gates run (gate review 2026-11-08) ---

def _tgz_b64(files: dict[str, bytes]) -> bytes:
    import base64
    import gzip
    import io
    import tarfile
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as t:
        for name, body in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(body)
            t.addfile(info, io.BytesIO(body))
    return base64.b64encode(gzip.compress(raw.getvalue(), mtime=0))


def _zip_b64(files: dict[str, bytes]) -> bytes:
    import base64
    import io
    import zipfile
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as z:
        for name, body in files.items():
            z.writestr(name, body)
    return base64.b64encode(raw.getvalue())


def _payload_dir(out: Path) -> Path:
    d = out / "templates" / "azure" / "azure-source-fixture-hub" / "payload"
    d.mkdir(parents=True, exist_ok=True)
    return d


def test_a_restricted_name_inside_a_payload_is_caught(repo, tmp_path):
    out = _built(repo, tmp_path)
    _payload_dir(out).joinpath("kit.tgz.b64").write_bytes(_tgz_b64({"report.ps1": b"# prepared for Zqxsyntheticcorp\n"}))
    problems = publish.check_mirror(out, SYNTHETIC_NAMES)
    assert any("kit.tgz.b64" in p and "report.ps1" in p and "restricted customer name" in p for p in problems), problems
    assert not any("zqxsyntheticcorp" in p.lower() for p in problems)       # the name itself is never echoed


def test_a_restricted_name_as_a_payload_member_name_is_caught(repo, tmp_path):
    out = _built(repo, tmp_path)
    _payload_dir(out).joinpath("kit.tgz.b64").write_bytes(_tgz_b64({"zqxothercorp-notes.txt": b"clean\n"}))
    assert any("member name" in p and "restricted customer name" in p for p in publish.check_mirror(out, SYNTHETIC_NAMES))


def test_identity_leaks_inside_a_nested_zip_payload_are_caught(repo, tmp_path):
    out = _built(repo, tmp_path)
    inner = _zip_b64({"cfg.txt": b"path " + b"/" + b"Users/someone/x\n" + b"key AKIA" + b"ABCDEFGHIJKLMNOP\n"})
    import base64
    nested = _zip_b64({"inner.zip": base64.b64decode(inner)})
    _payload_dir(out).joinpath("bundle.b64").write_bytes(nested)
    problems = publish.check_mirror(out, SYNTHETIC_NAMES)
    assert any("inner.zip!cfg.txt" in p and "absolute local path" in p for p in problems), problems
    assert any("inner.zip!cfg.txt" in p and "AWS access key id" in p for p in problems), problems


def test_a_payload_that_does_not_decode_fails_closed(repo, tmp_path):
    out = _built(repo, tmp_path)
    _payload_dir(out).joinpath("kit.tgz.b64").write_bytes(b"not*base64!\n")
    assert any("kit.tgz.b64" in p and "not valid base64" in p for p in publish.check_mirror(out, SYNTHETIC_NAMES))


def test_a_clean_payload_passes(repo, tmp_path):
    out = _built(repo, tmp_path)
    _payload_dir(out).joinpath("kit.tgz.b64").write_bytes(_tgz_b64({"run.ps1": b"Write-Output 'inventory'\n"}))
    assert publish.check_mirror(out, SYNTHETIC_NAMES) == []


MINI_PDF = (b"%PDF-1.4\n%\x00\x00binary\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
            b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 100]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj\n"
            b"4 0 obj<</Length 44>>stream\nBT /F1 12 Tf 10 50 Td (%s) Tj ET\nendstream endobj\n"
            b"5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\ntrailer<</Root 1 0 R>>\nstartxref\n0\n%%EOF\n")


def test_restricted_name_inside_a_pdf_is_caught(repo, tmp_path):
    # a PDF holds NUL bytes, which switch the byte scan's name check off: the PDF's own text must be read
    out = _built(repo, tmp_path)
    (out / "docs" / "guide.pdf").write_bytes(MINI_PDF.replace(b"%s", b"zqxsyntheticcorp   "))
    (out / "docs" / "clean.pdf").write_bytes(MINI_PDF.replace(b"%s", b"nothing here      "))
    problems = publish.check_mirror(out, SYNTHETIC_NAMES)
    assert any("guide.pdf" in p and "restricted" in p for p in problems), problems
    assert not any("clean.pdf" in p for p in problems), problems


def _pdf_with_link(uri: bytes, compressed: bool = False) -> bytes:
    """MINI_PDF plus a link annotation to `uri`, as a plain object or inside a FlateDecode object stream."""
    import zlib

    annot = b"<</Type/Annot/Subtype/Link/Rect[0 0 10 10]/A<</S/URI/URI(" + uri + b")>>>>"
    if compressed:
        body = zlib.compress(b"6 0 " + annot)
        extra = b"7 0 obj<</Type/ObjStm/N 1/First 4/Filter/FlateDecode/Length %d>>stream\n" % len(body) + body + b"\nendstream endobj\n"
    else:
        extra = b"6 0 obj" + annot + b"endobj\n"
    return MINI_PDF.replace(b"%s", b"nothing here      ").replace(b"trailer", extra + b"trailer")


def test_pdf_link_to_a_local_server_is_refused(repo, tmp_path):
    out = _built(repo, tmp_path)
    (out / "docs" / "plain.pdf").write_bytes(_pdf_with_link(b"http://localhost:8791/files/a.json"))
    (out / "docs" / "packed.pdf").write_bytes(_pdf_with_link(b"http://127.0.0.1:8000/files/b.json", compressed=True))
    (out / "docs" / "nested.pdf").write_bytes(_pdf_with_link(b"https://x.test/go?to=http://127.0.0.1/a"))
    (out / "docs" / "public.pdf").write_bytes(
        _pdf_with_link(b"https://iamabs3c.github.io/abstract-cloud-templates/sentinel-guide/files/a.json", compressed=True))
    links = [p for p in publish.check_mirror(out, SYNTHETIC_NAMES) if "local address" in p]
    assert any("plain.pdf" in p and "(localhost)" in p for p in links), links
    assert any("packed.pdf" in p and "(127.0.0.1)" in p for p in links), links  # found inside the compressed stream
    assert any("nested.pdf" in p and "(127.0.0.1)" in p for p in links), links  # "never contains", not only the host
    assert not any("public.pdf" in p for p in links), links
    assert publish.pdf_link_targets(_pdf_with_link(b"https://x.test/a\\)b", compressed=True)) == ["https://x.test/a)b"]


def test_pdf_is_refused_when_its_text_cannot_be_read(repo, tmp_path, monkeypatch):
    out = _built(repo, tmp_path)
    (out / "docs" / "guide.pdf").write_bytes(MINI_PDF.replace(b"%s", b"nothing here      "))
    monkeypatch.setattr(publish, "_pdf_text", lambda path: ("", "pypdf could not read this PDF (PdfReadError)"))
    assert any("guide.pdf" in p and "pypdf" in p for p in publish.check_mirror(out, SYNTHETIC_NAMES))


def test_html_escaped_quote_ends_a_mirror_link(repo, tmp_path):
    """A guide page HTML-escapes the quote after a URL in a code block (-TemplateUri &quot;https://…/x.json&quot;). The scanner
    stops the URL at the entity, so a link to a file that is in the mirror resolves and one that is not is still flagged."""
    out = tmp_path / "mirror"
    publish.build_mirror(repo, out)
    base = "https://raw.githubusercontent.com/IamABS3C/abstract-cloud-templates/main/"
    present = next(p for p in out.rglob("*") if p.is_file() and p.suffix in (".tf", ".md")).relative_to(out).as_posix()
    (out / "page.html").write_text(f"<pre>-TemplateUri &quot;{base}{present}&quot; `</pre>\n")
    assert publish.check_mirror(out, SYNTHETIC_NAMES) == []
    (out / "page.html").write_text(f"<pre>-TemplateUri &quot;{base}templates/missing/azuredeploy.json&quot; `</pre>\n")
    problems = publish.check_mirror(out, SYNTHETIC_NAMES)
    assert any("templates/missing/azuredeploy.json," in p and "&quot" not in p for p in problems), problems
