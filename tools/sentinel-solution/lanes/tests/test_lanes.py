"""Static checks on the lane catalog: run with pytest from this folder's parent, or directly."""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
GENERATED = HERE.parents[2] / "templates" / "azure" / "azure-destination-sentinel-solution" / "content" / "native-lanes.generated.json"
CATALOG = json.loads(GENERATED.read_text())["lanes"]
LIMIT = 15360
TABLE_OF = {"Microsoft-CommonSecurityLog": "CommonSecurityLog", "Microsoft-Syslog": "Syslog", "Microsoft-SecurityEvent": "SecurityEvent",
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
        if table is None or lane["provenance"]["kind"].startswith("microsoft"):
            continue                    # Microsoft's own transformation, unchanged: Azure drops a column the table lacks
        columns = {c["name"] for c in json.loads((HERE / "src/tables" / f"{table}.json").read_text())["columns"]}
        names = project_columns(lane["transformKql"])
        assert names, lane["name"]
        assert len(names) == len(set(names)), (lane["name"], [n for n in names if names.count(n) > 1])
        missing = [n for n in names if n not in columns]
        assert not missing, (lane["name"], missing)


def test_findings_routing():
    for lane in CATALOG:
        kql = lane["transformKql"]
        if lane["name"] == "asim-alert":
            assert "_kind == 'finding'" in kql
        elif not lane["name"].startswith("asim-"):
            # A vendor's own alert (a Palo Alto THREAT log has ACS type alert) must still reach its raw-record table.
            assert "!= 'finding'" in kql and "'alert'" not in kql.split("| project")[0], lane["name"]
        else:
            assert "!in ('finding', 'alert')" in kql, lane["name"]


def test_a_table_is_only_supplied_for_a_custom_table():
    for lane in CATALOG:
        if lane["outputStream"] == "Custom-AbstractEventLogs_CL":
            assert "table" not in lane and lane["provenance"]["kind"] == "abstract", lane["name"]   # the data plane makes it
            continue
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


# --- J0: the Okta lane takes only the System Log record, and every raw time a lane reads is retimed by the lab senders ---
import datetime as _dt
import sys as _sys

LAB = HERE.parent / "lab"
_sys.path.insert(0, str(LAB))
import retime  # noqa: E402

VENDORS = json.loads((HERE.parents[2] / "templates" / "azure" / "azure-destination-sentinel-solution" / "content"
                      / "native-vendors.json").read_text())["vendors"]
ALL_LANES = VENDORS + CATALOG
FIXTURES = HERE / "tests" / "fixtures"
RAW_REF = re.compile(r"parse_json\(tostring\(event\.original\)\)\.(\w+)|\br\.(\w+)|\br\['(\w+)'\]|\['@(\w+)'\]|\b_f\[(\d+)\]")


def _raw_name(m):
    """A raw reference's field: a JSON key, an XML attribute, or a line position (#n)."""
    if m.group(5) is not None:
        return f"#{m.group(5)}"
    return next(g for g in m.groups()[:4] if g)


def raw_keys_required(select):
    """The event.original keys a selection requires to be non-empty: isnotempty(tostring(parse_json(...).<key>))."""
    return set(re.findall(r"isnotempty\(tostring\(parse_json\(tostring\(event\.original\)\)\.(\w+)\)\)", select))


def test_okta_selects_the_system_log_shape_only():
    """okta_user (user objects) and okta_access_gateway (syslog lines) records also carry vendor okta; the lane keys on the
    System Log record's own keys. The shapes are captured (fixtures/okta-shapes.json, keys only)."""
    okta = next(v for v in VENDORS if v["name"] == "okta")
    required = raw_keys_required(okta["selectKql"])
    assert required == {"uuid", "eventType"}, required
    assert f"| where {okta['selectKql']}\n" in okta["transformKql"]
    shapes = json.loads((FIXTURES / "okta-shapes.json").read_text())["shapes"]
    by = {s: [x for x in shapes if x["shape"] == s] for s in ("system-log", "user", "access-gateway")}
    assert all(by.values()), {k: len(v) for k, v in by.items()}
    assert all(required <= set(x["keys"]) for x in by["system-log"])
    assert not any(required <= set(x["keys"]) for x in by["user"] + by["access-gateway"])
    # each shape really is vendor okta, so the vendor test alone would have taken it
    assert all(str(x["vendor"]).lower() == "okta" for x in shapes)


def _time_exprs(kql):
    """Expressions that set TimeGenerated, a time variable, or a two-day filter."""
    exprs = [m.group(1) for m in re.finditer(r"TimeGenerated\s*=\s*([^,\n]+)", kql)]
    # the clause of a where line that compares with ago(), not the line's other conditions
    exprs += [clause for line in kql.splitlines() if "ago(" in line for clause in re.split(r"\s+and\s+", line) if "ago(" in clause]
    return exprs


def raw_time_fields(kql):
    """The raw (event.original) fields a transform reads a time from: what TimeGenerated or a two-day filter depends on,
    followed through let/extend variables and through the input columns a Microsoft transform's prefix projects from
    the raw record (a JSON key, or a position of a split line)."""
    defs = {}
    for m in re.finditer(r"(?:extend|,|\|)\s*([A-Za-z_]\w*)\s*=\s*([^\n]+)", kql):
        defs.setdefault(m.group(1), m.group(2))
    # a prefix column: ['col'] = <value up to the next projected column>, kept when the value reads the raw record
    for m in re.finditer(r"\['([\w-]+)'\]\s*=\s*(.*?)(?=, \['|;?$)", kql, re.M):
        if re.search(r"r\['[\w-]+'\]|_f\[\d+\]", m.group(2)):
            defs.setdefault(m.group(1), m.group(2))
    for m in re.finditer(r"(\w+)\s*=\s*todatetime\(r\['(\w+)'\]\)", kql):
        defs.setdefault(m.group(1), f"r['{m.group(2)}']")
    fields, seen, todo = set(), set(), _time_exprs(kql)
    while todo:
        expr = todo.pop()
        for m in RAW_REF.finditer(expr):
            fields.add(_raw_name(m))
        for ident in re.findall(r"\b([A-Za-z_]\w*)\b", RAW_REF.sub(" ", expr)):
            if ident in defs and ident not in seen:
                seen.add(ident)
                todo.append(defs[ident])
    return fields


def test_raw_time_detector_is_not_vacuous():
    by = {lane["name"]: lane for lane in ALL_LANES}
    assert raw_time_fields(by["aws-cloudtrail"]["transformKql"]) == {"eventTime"}
    assert raw_time_fields(by["okta"]["transformKql"]) == {"published"}
    assert raw_time_fields(by["aws-vpcflow"]["transformKql"]) == {"#10"}
    assert raw_time_fields(by["crowdstrike-fdr-auth"]["transformKql"]) == {"timestamp"}
    assert raw_time_fields(by["windows-securityevent"]["transformKql"]) == {"SystemTime"}
    assert raw_time_fields(by["cisco-umbrella-dns"]["transformKql"]) == {"#0"}


def test_every_raw_time_a_lane_reads_is_retimed():
    """A replayed capture keeps its vendor time inside event.original; a lane that reads it drops the record after two
    days (AWSCloudTrail took nothing from the lab feed after 2026-11-08 for this reason). retime.py must cover it."""
    for lane in ALL_LANES:
        needed = raw_time_fields(lane["transformKql"])
        missing = needed - retime.RAW_TIME_FIELDS.get(lane["name"], set())
        assert not missing, (lane["name"], sorted(missing))


def test_retime_moves_only_the_time():
    now = _dt.datetime(2026, 11, 27, 10, 0, 0, 123000, tzinfo=_dt.timezone.utc)
    ct = json.loads((FIXTURES / "cloudtrail-record.json").read_text())["original"]
    new, fired = retime.retime_raw(ct, now)
    assert fired == ["cloudtrail-eventTime"]
    assert json.loads(new)["eventTime"] == "2026-11-27T10:00:00Z"
    assert re.sub(r'"eventTime": "[^"]*"', "", new) == re.sub(r'"eventTime": "[^"]*"', "", ct)
    okta = (LAB / "fixtures" / "okta-system-log-sample.json").read_text()
    new, fired = retime.retime_raw(okta, now)
    assert fired == ["okta-published"] and json.loads(new)["published"] == "2026-11-27T10:00:00.123Z"
    # a record of another shape is left alone, even when it has a key of the same name
    other = json.dumps({"published": "2021-01-01T00:00:00Z", "id": "x"})
    assert retime.retime_raw(other, now) == (other, [])


def test_prove_lanes_retimes_and_keeps_a_control():
    import prove_lanes
    sets = prove_lanes.SETS
    assert [p[3] for p in sets["cloudtrail"]] == [True] and [p[3] for p in sets["cloudtrail-raw-time-kept"]] == [False]
    assert "retime.retime_event(e, when)" in (LAB / "prove_lanes.py").read_text()


def test_parameterised_connector_table_names(tmp_path):
    """A CCF connector whose table name is a template parameter: the lane's tableNames gives the name its solution installs,
    substituted in the rule and the table file before either is read (gen_lanes.py connector_json)."""
    sys_path = str(HERE / "scripts")
    if sys_path not in _sys.path:
        _sys.path.insert(0, sys_path)
    import gen_lanes
    folder = tmp_path / "Solutions" / "Vendor X" / "Data Connectors"
    folder.mkdir(parents=True)
    (folder / "DCR.json").write_text(json.dumps({"resources": [{"properties": {
        "streamDeclarations": {"Custom-VendorXInput": {"columns": [{"name": "a", "type": "string"}, {"name": "b", "type": "dynamic"}]}},
        "dataFlows": [{"streams": ["Custom-VendorXInput"], "outputStream": "[concat('Custom-', parameters('tableName'))]",
                       "transformKql": "source | project TimeGenerated = now(), A = a, B = b"}]}}]}))
    (folder / "table.json").write_text(json.dumps({"properties": {"schema": {"name": "[parameters('tableName')]",
                                                                            "columns": [{"name": "TimeGenerated", "type": "datetime"}, {"name": "A", "type": "string"}]}}}))
    lane = {"name": "vendor-x", "kind": "microsoft", "outputStream": "Custom-VendorX_CL", "match": "tostring(vendor) =~ 'x'",
            "connector": {"dcr": "Solutions/Vendor X/Data Connectors/DCR.json", "tables": "Solutions/Vendor X/Data Connectors/table.json"},
            "tableNames": {"[concat('Custom-', parameters('tableName'))]": "Custom-VendorX_CL", "[parameters('tableName')]": "VendorX_CL"}}
    transform, table, provenance = gen_lanes.microsoft_route(lane, "ref", str(tmp_path))
    assert table == {"name": "VendorX_CL", "columns": [{"name": "TimeGenerated", "type": "datetime"}, {"name": "A", "type": "string"}]}
    assert transform.startswith("let abstractSource = source\n| where tostring(vendor) =~ 'x'\n")
    assert "['a'] = tostring(r['a']), ['b'] = r['b'];\nabstractSource | project" in transform
    assert provenance["inputStream"] == "Custom-VendorXInput"


# --- PR #76 review: RFC 4180 quoting in the Umbrella lanes, and every Security-channel event (1102) in the Windows lane ---

def _kql_verbatim_regex(kql_literal):
    """A KQL verbatim string literal @'...' as a Python regex (RE2 and Python agree on the constructs used here)."""
    assert kql_literal.startswith("@'") and kql_literal.endswith("'")
    return kql_literal[2:-1]


def test_quoted_tokenizer_reads_rfc4180_doubled_quotes():
    """RFC 4180 section 2.7's own example: a doubled quote inside a quoted field is one quote, and the field does not split."""
    if str(HERE / "scripts") not in _sys.path:
        _sys.path.insert(0, str(HERE / "scripts"))
    import gen_lanes
    rx = re.compile(_kql_verbatim_regex(gen_lanes.QUOTED_FIELD))
    tokens = [t.replace('""', '"') for t in rx.findall('"aaa","b""bb","ccc"')]
    assert tokens == ["aaa", 'b"bb', "ccc"]
    assert [t for t in rx.findall('"","x"')] == ["", "x"]
    for lane in (l for l in CATALOG if l["name"].startswith("cisco-umbrella-")):
        kql = lane["transformKql"]
        assert f"extract_all({gen_lanes.QUOTED_FIELD}, tostring(event.original))" in kql
        assert "replace(@'\"\"', @'\"', tostring(_f[0]))" in kql            # each field is unescaped before use
        sig = re.search(r"matches regex @'(.*?)'(?: and|$)", lane["selectKql"]).group(1)
        assert '"[^"]*"' not in sig and gen_lanes.QUOTED_SKIP in sig, lane["name"]   # the type signature skips "" too
        # the signature still tells the type of the captured lines apart when the leading fields hold a doubled quote
        assert re.match(sig, '"a""b",' * 7 + '"https://x/"') or lane["name"] != "cisco-umbrella-web"


def test_windows_lane_takes_every_security_channel_event():
    """1102 (audit log cleared) is written by Microsoft-Windows-Eventlog, not Microsoft-Windows-Security-Auditing: the lane
    selects on the Security channel. Microsoft's documented 1102 sample (lab/fixtures/windows-event-1102.learn.json)."""
    lane = next(l for l in CATALOG if l["name"] == "windows-securityevent")
    sel, kql = lane["selectKql"], lane["transformKql"]
    assert "Security-Auditing" not in sel and "'<Channel>Security</Channel>'" in sel and r"@'\u003cChannel\u003eSecurity\u003c/Channel\u003e'" in sel
    xml = json.loads((LAB / "fixtures" / "windows-event-1102.learn.json").read_text())["xml"]
    assert xml.startswith("<Event") and "<Channel>Security</Channel>" in xml and "Microsoft-Windows-Eventlog" in xml
    # the subject of a UserData event is read by the same extract the transform uses
    m = re.search(r"_su = extract\(@\"(.*?)\", 1, _xml\)", kql)
    rx = m.group(1).replace("''", "'").replace('""', '"')
    assert re.search(rx, xml).group(1) == "dadmin"
    assert "<UserData>.*</UserData>" in kql and "\"1102\": \"The audit log was cleared.\"" in kql
