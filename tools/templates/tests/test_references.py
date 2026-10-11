"""The reviewed list of Google documentation pages, and the offline gate that keeps it honest."""
import copy

import pytest

from tools.templates import references

FIELDS = {"topic_id", "title", "url", "covers", "retrieved", "status"}


def test_the_catalogue_passes_the_gate():
    entries = references.load()
    assert entries, "the catalogue is empty"
    assert references.problems(entries) == []


def test_every_entry_keeps_every_field():
    assert all(set(e) == FIELDS for e in references.load())


def _one(**change):
    e = {"topic_id": "pubsub-pull", "title": "Pull subscriptions", "url": "https://docs.cloud.google.com/pubsub/docs/pull",
         "covers": "Pull workflow.", "retrieved": "2026-10-11", "status": 200}
    e.update(change)
    return e


@pytest.mark.parametrize("entry, expect", [
    (_one(url="http://docs.cloud.google.com/pubsub/docs/pull"), "not https"),
    (_one(url="https://cloud.google.com/pubsub/docs/pull"), "docs.cloud.google.com"),
    (_one(url="https://example.com/pubsub"), "not an allowed host"),
    (_one(url="https://docs.cloud.google.com.example.com/pubsub"), "not an allowed host"),
    (_one(url="https://registry.terraform.io/providers/hashicorp/google/6.0.0/docs/resources/pubsub_topic"), "/latest/"),
    (_one(title=" "), "no title"),
    (_one(covers=""), "no covers"),
    (_one(topic_id="Bad Id"), "topic_id"),
    # Round 2 m12: an entry nobody fetched, or that answered an error, is not a reviewed page.
    (_one(status=404), "status 404"),
    (_one(status="200"), "status"),
    (_one(retrieved=""), "retrieved"),
    (_one(retrieved="11/10/2026"), "retrieved"),
    (_one(retrieved="2026-13-40"), "retrieved"),
])
def test_the_gate_names_each_bad_entry(entry, expect):
    found = references.problems([entry])
    assert any(expect in p for p in found), found


def test_a_repeated_topic_id_is_named():
    found = references.problems([_one(), _one(url="https://docs.cloud.google.com/pubsub/docs/pull#x")])
    assert any("pubsub-pull appears 2 times" in p for p in found), found


def test_resolve_gives_titles_and_urls_in_order():
    index = references.index()
    out = references.resolve(["pubsub-pull", "audit-logs-overview"], index, "a step")
    assert [o["title"] for o in out] == [index["pubsub-pull"]["title"], index["audit-logs-overview"]["title"]]
    assert out[0]["url"] == index["pubsub-pull"]["url"]


def test_resolve_names_an_unknown_id():
    with pytest.raises(references.ReferenceError, match="a step: unknown documentation id nope"):
        references.resolve(["nope"], references.index(), "a step")


def test_id_problems_catch_unknown_repeated_and_same_title_ids():
    index = references.index()
    assert references.id_problems(["pubsub-pull"], index, "s") == []
    assert any("unknown" in p for p in references.id_problems(["nope"], index, "s"))
    assert any("twice" in p for p in references.id_problems(["pubsub-pull", "pubsub-pull"], index, "s"))
    # Two anchors of one page share its title, so they would show as two identical links.
    same = references.id_problems(["data-access-config", "data-access-config-scope"], index, "s")
    assert any("same title" in p for p in same), same


@pytest.mark.parametrize("url, policed", [
    ("https://docs.cloud.google.com/logging/docs/audit", True),
    ("https://cloud.google.com/logging/docs/audit", True),
    ("https://developers.google.com/workspace/guides/create-credentials", True),
    ("https://registry.terraform.io/providers/hashicorp/google/latest/docs", True),
    ("https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=x", False),
    ("https://console.cloud.google.com/logs", False),
    ("https://gstatic.com/cloudssh/images/open-btn.svg", False),
    ("https://github.com/IamABS3C/abstract-cloud-templates", False),
])
def test_only_documentation_hosts_are_policed(url, policed):
    assert references.is_policed(url) is policed


def test_urls_are_found_without_trailing_markdown():
    text = ("See [Pull](https://docs.cloud.google.com/pubsub/docs/pull). Or <https://cloud.google.com/x>, "
            "| `https://registry.terraform.io/providers/hashicorp/google/latest/docs` |")
    assert references.urls(text) == ["https://docs.cloud.google.com/pubsub/docs/pull", "https://cloud.google.com/x",
                                     "https://registry.terraform.io/providers/hashicorp/google/latest/docs"]


def test_the_gate_does_not_change_its_input():
    entries = references.load()
    before = copy.deepcopy(entries)
    references.problems(entries)
    assert entries == before


# Round 2 m12: the liveness check runs somewhere: weekly and on every change to the list, and before a release.
from pathlib import Path  # noqa: E402

REPO = Path(__file__).resolve().parents[3]


def test_a_workflow_checks_every_link_weekly_and_when_the_list_changes():
    import yaml
    wf = yaml.safe_load((REPO / ".github" / "workflows" / "check-references.yml").read_text())
    on = wf.get("on", wf.get(True))
    assert on["schedule"] and "workflow_dispatch" in on
    for event in ("push", "pull_request"):
        assert {"tools/guides/references/google.json", "tools/guides/check-references.py"} <= set(on[event]["paths"]), event
    runs = " ".join(step.get("run", "") for job in wf["jobs"].values() for step in job["steps"])
    assert "tools/guides/check-references.py" in runs


def test_the_release_checks_every_link_before_anything_is_published():
    text = (REPO / "scripts" / "release.sh").read_text()
    check = text.index("tools/guides/check-references.py")
    assert check < text.index('step "Public repo"') and check < text.index("publish-mirror.sh --push")
    assert "die" in text[check:check + 400], "a dead link must stop the release"
