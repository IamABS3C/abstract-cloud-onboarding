"""The destinations publish gates fail on each class they exist for (a gate with no failing control is a mute list).

Each case writes one violation into an otherwise clean tree and asserts extra_problems / check_mirror names it. The
tenant and name lists are made up here, so no real value is needed or written."""
import pytest

from tools.templates import homes, publish, publish_destinations as pd

FAKE_TENANT = "zz-FakeTenant9"
FAKE_NAME = "Zzyzxcorp"


def _problems(tree):
    return (pd.extra_problems(tree, FAKE_TENANT)
            + publish.check_mirror(tree, FAKE_NAME, repo=homes.DESTINATIONS))


def _clean(tmp_path):
    (tmp_path / "destinations").mkdir()
    (tmp_path / "destinations" / "ok.md").write_text("A clean page.\n")
    return tmp_path


def test_a_clean_tree_passes(tmp_path):
    assert _problems(_clean(tmp_path)) == []


@pytest.mark.parametrize("name,path,text", [
    ("qa host", "destinations/x.md", "see https://api.qa1.example.abstractsecurity.dev/v1\n"),
    ("tenant guid", "destinations/x.json", '{"tenantId": "3f2a9c41-7d55-4e0b-9a1c-2b8e6f0d4a77"}\n'),
    ("abstract tenant id", "destinations/x.md", f"tenant {FAKE_TENANT}\n"),
    ("capture folder", "destinations/capture-1203/work/a.md", "lab notes\n"),
    ("restricted name", "destinations/x.md", f"built for {FAKE_NAME}\n"),
    ("deploy button to a missing file", "destinations/x.md",
     "[x](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2F"
     + homes.DESTINATIONS.replace("/", "%2F") + "%2Fmain%2Fnope.json)\n"),
])
def test_each_gate_refuses_its_class(tmp_path, name, path, text):
    tree = _clean(tmp_path)
    target = tree / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    assert _problems(tree), name


def test_no_tenant_list_fails_closed(tmp_path):
    assert any("cannot run" in p for p in pd.extra_problems(_clean(tmp_path), None))


def test_a_placeholder_guid_is_not_a_tenant(tmp_path):
    tree = _clean(tmp_path)
    (tree / "destinations" / "x.json").write_text('{"tenantId": "00000000-0000-0000-0000-000000000000"}\n')
    assert pd.extra_problems(tree, FAKE_TENANT) == []
