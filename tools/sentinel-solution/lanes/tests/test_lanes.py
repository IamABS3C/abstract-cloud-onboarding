"""Static checks on the lane catalog: run with pytest from this folder's parent, or directly."""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
GENERATED = HERE.parents[2] / "templates" / "azure" / "azure-destination-sentinel-solution" / "content" / "native-lanes.generated.json"
CATALOG = json.loads(GENERATED.read_text())["lanes"]
LIMIT = 15360
TABLE_OF = {"Microsoft-CommonSecurityLog": "CommonSecurityLog", "Microsoft-Syslog": "Syslog",
            "Microsoft-AWSCloudTrail": "AWSCloudTrail", "Microsoft-ASimAlertEventLogs": "ASimAlertEventLogs",
            "Microsoft-ASimDhcpEventLogs": "ASimDhcpEventLogs",
            "Microsoft-ASimUserManagementActivityLogs": "ASimUserManagementActivityLogs"}
# DCR transforms accept only the documented subset of KQL; these are the ones a lane could reach for by habit.
FORBIDDEN = [r"\bcoalesce\(", r"\bpack_all\(", r"\bmv-expand\b", r"\bunion\b", r"\bjoin\b", r"\bsummarize\b", r"\bcolumn_ifexists\(",
             r"\bbag_", r"\breplace_string\(", r"\breplace_regex\("]


def project_columns(kql):
    """Names assigned by the last project in the transform."""
    body = kql[kql.rindex("| project"):]
    names, depth, start, in_str, i = [], 0, len("| project"), None, 0
    parts, cur = [], ""
    i = start
    while i < len(body):
        c = body[i]
        if in_str:
            cur += c
            if c == in_str:
                in_str = None
        elif c in "'\"":
            in_str = c; cur += c
        elif c in "([":
            depth += 1; cur += c
        elif c in ")]":
            depth -= 1; cur += c
        elif c == "," and depth == 0:
            parts.append(cur); cur = ""
        else:
            cur += c
        i += 1
    parts.append(cur)
    for part in parts:
        m = re.match(r"\s*\[?'?([A-Za-z_][A-Za-z0-9_]*)'?\]?\s*=", part)
        if m:
            names.append(m.group(1))
    return names


def test_limit():
    for lane in CATALOG:
        assert len(lane["transformKql"]) <= LIMIT, lane["name"]
        assert lane["transformChars"] == len(lane["transformKql"]), lane["name"]


def test_only_supported_kql():
    for lane in CATALOG:
        for pattern in FORBIDDEN:
            assert not re.search(pattern, lane["transformKql"]), (lane["name"], pattern)


def test_columns_exist_with_no_duplicates():
    for lane in CATALOG:
        table = TABLE_OF.get(lane["outputStream"])
        if table is None:
            continue
        columns = {c["name"] for c in json.loads((HERE / "src/tables" / f"{table}.json").read_text())["columns"]}
        names = project_columns(lane["transformKql"])
        assert names, lane["name"]
        assert len(names) == len(set(names)), (lane["name"], [n for n in names if names.count(n) > 1])
        missing = [n for n in names if n not in columns]
        assert not missing, (lane["name"], missing)


def test_findings_routing():
    raw = {"csl-cef", "csl-acs", "syslog", "aws-cloudtrail", "crowdstrike-hosts"}
    for lane in CATALOG:
        kql = lane["transformKql"]
        if lane["name"] == "asim-alert":
            assert "_kind == 'finding'" in kql
        elif lane["name"] in raw:
            # A vendor's own alert (a Palo Alto THREAT log has ACS type alert) must still reach its raw-record table.
            assert "!= 'finding'" in kql and "'alert'" not in kql.split("| project")[0], lane["name"]
        else:
            assert "!in ('finding', 'alert')" in kql, lane["name"]


def test_a_table_is_only_supplied_for_a_custom_table():
    for lane in CATALOG:
        assert ("table" in lane) == lane["outputStream"].startswith("Custom-"), lane["name"]
        if "table" in lane:
            assert lane["table"]["name"] == lane["outputStream"][len("Custom-"):]
            assert lane["table"]["columns"]


def test_no_customer_names_in_catalog():
    text = GENERATED.read_text()
    assert not re.search(r"caesars|sequoia|oceanfirst|onemain|yum brands", text, re.I)


def test_each_lane_has_a_selection_that_is_its_first_where():
    for lane in CATALOG:
        assert lane.get("selectKql"), lane["name"]
        assert f"| where {lane['selectKql']}\n" in lane["transformKql"], lane["name"]


def test_check_point_header_is_repaired_before_parsing():
    cef = next(l for l in CATALOG if l["name"] == "csl-cef")["transformKql"]
    assert "replace(@'^CEF:(\\d+)\\|\\|', @'CEF:\\1|', _cef)" in cef
    assert "SmartDefense" in cef
