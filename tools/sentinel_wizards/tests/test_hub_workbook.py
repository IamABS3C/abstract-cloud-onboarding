"""The tabbed workbook "Abstract Security for Microsoft Sentinel" (tools/sentinel-solution/content/workbooks/hub.py).

Static checks only. The live gate (hub_gate.py) runs every query against a real workspace; these keep the rules that make
that gate pass true in the JSON itself, so a regression fails in CI before it reaches a tenant.
"""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
HERE = REPO / "tools" / "sentinel-solution" / "content" / "workbooks"
WB = json.loads((HERE / "abstract-sentinel.json").read_text())
PACK = json.loads((REPO / "templates/azure/azure-destination-sentinel-content-pack/mainTemplate.json").read_text())


def _hub():
    spec = importlib.util.spec_from_file_location("hub", HERE / "hub.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def walk(items):
    for it in items:
        yield it
        c = it.get("content", {})
        if isinstance(c, dict) and "items" in c:
            yield from walk(c["items"])


TILES = [it for it in walk(WB["items"]) if it.get("type") == 3]
# Tiles that read a table directly, by design: the ASIM tables for fields the function does not carry (DNS query, URL,
# alert name), Sentinel's own incident and alert tables, the Usage table, and DCRLogErrors.
DIRECT = {"src-asim", "d-upstream", "d-incidents", "d-tune", "c-per-day", "c-share", "h-refused",
          "v-rules", "v-rules-top"}   # round 3: The case's alert tiles read SecurityAlert


def test_every_tile_says_what_an_empty_result_means():
    missing = [t["name"] for t in TILES if not t["content"].get("noDataMessage")]
    assert not missing, missing
    assert {t["content"]["noDataMessageStyle"] for t in TILES} == {3}, "neutral style: an empty result is not an error"


ARG_TILES = {t["name"] for t in TILES if t["content"].get("queryType") == 1}
COMPARE = {t["name"] for t in TILES if t["content"]["crossComponentResources"] == ["{CompareWorkspaces}"]}


def test_event_tiles_read_the_shared_function_and_follow_the_workspace_filter():
    assert ARG_TILES == {"h-routes", "cw-list"} and COMPARE == {"cw-summary", "cw-tables", "cw-billable", "cw-errors"}
    for t in TILES:
        c = t["content"]
        if t["name"] in ARG_TILES:        # Resource Graph: resources in the picked subscriptions, no time range
            assert c["crossComponentResources"] == ["{Subscription}"] and "timeContextFromParameter" not in c, t["name"]
            continue
        assert c["timeContextFromParameter"] == "TimeRange", t["name"]
        if t["name"] in COMPARE:
            continue
        assert c["crossComponentResources"] == ["{Workspace}"], t["name"]
        if t["name"] not in DIRECT:
            assert "ASim_AbstractEvent" in c["query"] or "Usage" in c["query"] or "SecurityIncident" in c["query"], t["name"]


def test_workspace_is_single_select_because_the_function_cannot_span_workspaces():
    # Measured 2026-11-26: a query over two workspaces that both have ASim_AbstractEvent fails with FunctionNameError.
    params = next(it for it in WB["items"] if it.get("type") == 9)["content"]["parameters"]
    ws = next(p for p in params if p["name"] == "Workspace")
    assert ws["multiSelect"] is False and ws["value"] == "__WORKSPACE_ID__"
    assert "One workspace at a time" in ws["description"]


def test_compare_tab_reads_tables_directly_across_the_picked_workspaces():
    # Measured 2026-11-26: a query over several workspaces that each define ASim_AbstractEvent fails (FunctionNameError).
    tab = next(it for it in WB["items"] if it.get("name") == "tab-workspaces")
    tiles = [it for it in walk(tab["content"]["items"]) if it.get("type") == 3]
    assert {t["name"] for t in tiles} == COMPARE | {"cw-list"}
    for t in tiles:
        assert "ASim_AbstractEvent" not in t["content"]["query"], t["name"]
    param = next(p for it in tab["content"]["items"] if it.get("type") == 9 for p in it["content"]["parameters"])
    assert param["name"] == "CompareWorkspaces" and param["multiSelect"] is True and param["value"] == ["__WORKSPACE_ID__"]
    assert "id in~ ({CompareWorkspaces})" in next(t for t in tiles if t["name"] == "cw-list")["content"]["query"]


def test_routing_check_reads_the_rules_that_write_to_this_workspace():
    q = next(t for t in TILES if t["name"] == "h-routes")["content"]["query"]
    assert "tolower('{Workspace}')" in q and "WorkspaceTransforms" in q and "_SPLT" in q
    for table in ("AbstractEventLogs_CL", "ASimAuthenticationEventLogs", "CommonSecurityLog", "OktaV2_CL"):
        assert f"'{table}'" in q, table


def test_filters_apply_to_every_function_tile():
    for t in TILES:
        q = t["content"]["query"]
        if "ASim_AbstractEvent" in q or t["name"] == "src-asim":
            assert all(f"{{{p}}}" in q for p in ("Vendor", "Table", "Dataset")), t["name"]


def test_drill_downs_open_only_after_a_click_and_never_put_a_clicked_value_in_kql():
    exports = {e["parameterName"] for it in TILES for e in it["content"].get("exportedParameters", [])}
    assert exports == {"SelectedSource", "SelectedUser", "SelectedIp", "SelectedSourceKey", "SelectedUserKey", "SelectedIpKey"}
    for t in TILES:
        q = t["content"]["query"]
        # a clicked value reaches a query only as a base64 key, which has no quote to break out of
        assert not re.search(r"\{Selected(Source|User|Ip)\}", q), t["name"]
        used = set(re.findall(r"\{(Selected\w+Key)\}", q))
        if used:
            cond = t.get("conditionalVisibility", {})
            assert cond.get("comparison") == "isNotEqualTo" and cond.get("value") == "All" and cond["parameterName"] in used, t["name"]
        if t["content"].get("exportedParameters"):
            assert "base64_encode_tostring" in q and "_key" in q, t["name"]


def test_activity_tiles_work_where_events_stay_in_the_abstract_table():
    # By ASIM table and by ACS event.category, so sign-ins, admin and network show on the default route too.
    hub = _hub()
    assert "Category has 'authentication'" in hub.AUTH and "Category has_any ('iam', 'configuration')" in hub.ADMIN
    assert "Category has 'network'" in hub.NET and "Outcome =~ 'failure'" in hub.BASE_ALL and hub.FAILED == "Result == 'Failure'"
    for name in ("a-dns", "a-web"):
        q = next(t for t in TILES if t["name"] == name)["content"]["query"]
        assert q.startswith("ASim_AbstractEvent") and "AbstractEvent." in q, name


def test_tabs_and_groups_match():
    links = next(it for it in WB["items"] if it.get("type") == 11)["content"]["links"]
    keys = [l["subTarget"] for l in links]
    groups = [it for it in WB["items"] if it.get("type") == 12]
    assert [g["conditionalVisibility"]["value"] for g in groups] == keys
    assert [l["linkLabel"] for l in links] == ["The case", "Sources & coverage", "Data health", "Security activity",
                                               "Detections & response", "Cost & volume", "Compare workspaces", "How to use"]


def test_no_python_placeholder_or_retired_wording_reaches_the_workbook():
    text = json.dumps(WB)
    assert not re.search(r"\{(BASE|FAILED|AUTH|ADMIN|NET|REAL_USER|LOCATABLE|USAGE|PRICES|TABLES_IN|DIRECT_ROWS|DCR_ERRORS)\}", text)
    lowered = text.lower()
    for banned in ("astro", "reduction", "savings", "better together", "dedupe at work", "pipeline reduction"):
        assert banned not in lowered, banned
    assert not re.search(r"[\U0001F300-\U0001FAFF]", text), "no emoji headings"
    # documentation ranges are never put on the map (RFC 5737)
    geo = next(t for t in TILES if t["name"] == "a-auth-geo")["content"]["query"]
    assert all(r in geo for r in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24"))


def test_generated_file_and_content_pack_are_current():
    rc = subprocess.run([sys.executable, str(HERE / "hub.py"), "--pack", "--check"], capture_output=True, text=True)
    assert rc.returncode == 0, rc.stdout + rc.stderr


def test_content_pack_ships_the_same_workbook_in_place_of_the_old_two():
    hub = _hub()
    books = [r for r in PACK["resources"] if r["type"] == "Microsoft.Insights/workbooks"]
    assert [b["properties"]["displayName"] for b in books] == ["Abstract Security for Microsoft Sentinel"]
    assert books[0]["properties"]["serializedData"] == hub.HUB_DATA
    links = json.loads(hub.workbook_text(PACK["variables"]))["items"][2]["content"]["links"]
    assert [l["linkLabel"] for l in links][:2] == ["The case", "Sources & coverage"]
    crit = next(r for r in PACK["resources"] if r["type"].endswith("contentPackages"))["properties"]["dependencies"]["criteria"]
    assert [c["contentId"] for c in crit if c["kind"] == "Workbook"] == [hub.HUB_ID]
    for old in hub.OLD_PACK_WORKBOOKS:
        assert old not in json.dumps(PACK), old


@pytest.mark.parametrize("module", ["build_content"])
def test_solution_and_pack_use_the_same_content_id(module):
    text = (REPO / "tools" / "sentinel-solution" / f"{module}.py").read_text()
    assert 'uuid.uuid5(NS, "workbook/abstract-sentinel")' in text
    assert _hub().NS == __import__("uuid").UUID(re.search(r'NS = uuid\.UUID\("([0-9a-f-]+)"\)', text).group(1))
