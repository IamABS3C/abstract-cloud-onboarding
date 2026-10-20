"""Option A for a set of projects (approved 2026-10-18): one organization or folder sink whose filter is the usual
audit filter AND a clause naming the chosen projects. The parser reads what the filter routes through that clause,
so switch 2, --missing and --tfvars keep working, and it reports which projects the clause names."""
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
TOOL = REPO / "tools" / "gcp-guided-setup" / "sink_routes.py"
sys.path.insert(0, str(TOOL.parent))
import sink_routes as sr  # noqa: E402

BASE = ('logName:"cloudaudit.googleapis.com%2Factivity" OR logName:"cloudaudit.googleapis.com%2Fsystem_event" OR '
        'logName:"cloudaudit.googleapis.com%2Fpolicy" OR (logName:"cloudaudit.googleapis.com%2Fdata_access" AND '
        'protoPayload.serviceName=("iamcredentials.googleapis.com" OR "sts.googleapis.com"))')


def cli(*args):
    return subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True, check=True).stdout.strip()


def test_the_clause_names_each_project_by_its_log_path():
    assert sr.project_clause(["app-prod-1", "app-prod-2"]) == 'logName:"projects/app-prod-1/logs/" OR logName:"projects/app-prod-2/logs/"'
    assert cli("--scope-clause", "app-prod-1", "app-prod-2") == sr.project_clause(["app-prod-1", "app-prod-2"])


def test_a_scoped_filter_still_routes_what_its_inner_filter_routes():
    scoped = sr.with_projects(BASE, ["app-prod-1", "app-prod-2"])
    assert scoped.startswith("(") and " AND (" in scoped
    assert sr.routes(scoped, "sts.googleapis.com") and sr.routes(scoped, "iamcredentials.googleapis.com")
    assert not sr.routes(scoped, "storage.googleapis.com")
    assert sr.missing(scoped, BASE) == ""


def test_the_project_set_is_read_back_and_an_unscoped_filter_has_none():
    scoped = sr.with_projects(BASE, ["app-prod-2", "app-prod-1"])
    assert sr.scoped_projects(scoped) == ["app-prod-1", "app-prod-2"]
    assert sr.scoped_projects(BASE) is None
    assert cli("--projects", scoped) == "app-prod-1 app-prod-2" and cli("--projects", BASE) == ""
    assert sr.inner(scoped) == sr.unwrap(BASE) and cli("--inner", scoped) == sr.unwrap(BASE)


def test_a_clause_that_also_tests_something_else_is_not_a_project_scope():
    odd = f'({BASE}) AND (logName:"projects/app-prod-1/logs/" OR severity>=ERROR)'
    assert sr.scoped_projects(odd) is None
    assert not sr.routes(odd, "sts.googleapis.com")      # read as narrowing, as before: routes nothing


def test_missing_parts_are_found_inside_the_scope():
    have = sr.with_projects('logName:"cloudaudit.googleapis.com%2Factivity"', ["app-prod-1"])
    gap = sr.missing(have, BASE)
    assert "system_event" in gap and "sts.googleapis.com" in gap


def test_rescope_adds_the_missing_part_inside_the_scope_and_takes_the_new_project_list():
    have = sr.with_projects('logName:"cloudaudit.googleapis.com%2Factivity"', ["app-prod-1"])
    gap = sr.missing(have, BASE)
    new = cli("--rescope", have, gap, "app-prod-1", "app-prod-2")
    assert sr.scoped_projects(new) == ["app-prod-1", "app-prod-2"]
    assert sr.missing(new, BASE) == "" and sr.routes(new, "sts.googleapis.com")
    assert cli("--rescope", BASE, "", "app-prod-1") == sr.with_projects(BASE, ["app-prod-1"])
