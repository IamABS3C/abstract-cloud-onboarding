#!/usr/bin/env python3
"""Generate the Sentinel lane catalog from the sources in this folder, into the solution's content/ folder.

Each lane is one DCR dataflow on the Abstract stream, in the same {name, outputStream, transformKql, table?} shape
as ../native-vendors.json. A lane has `table` only when the table must be created (a vendor _CL table); Microsoft's
native and ASim tables already exist.

  scripts/gen_lanes.py                  write the catalog
  scripts/gen_lanes.py --check          exit 1 if the committed catalog is stale, or Microsoft's source has drifted
  scripts/gen_lanes.py --repo <clone>   read Azure-Sentinel from a local clone instead of GitHub at the pinned ref

Each lane carries selectKql: the one condition over the Abstract stream that says which events the lane takes (it is the
first `where` of the transform). main.bicep passes it to the data plane so the same event is not also written to the ASim
routes, the lake or, with store-once on, the Abstract table (excludeNativeVendorsFromAsim).

Sources: kql/*.kql (authored), src/cef-to-commonsecuritylog.json (Microsoft's published CEF map), src/tables/*.json
(the live column lists), and Microsoft's connector DCR at the pinned ref (MIT, see ../NOTICE).
"""
import argparse
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
TARGET = HERE.parents[2] / "templates" / "azure" / "azure-destination-sentinel-solution" / "content" / "native-lanes.generated.json"
LIMIT = 15360                                # Azure Monitor: characters per transformKql
RAW = "https://raw.githubusercontent.com/Azure/Azure-Sentinel/{ref}/{path}"
SOURCE_REF = re.compile(r"(^|[;\n]\s*)source\b")
CAST = {"string": "tostring", "datetime": "todatetime", "int": "toint", "long": "tolong", "real": "toreal",
        "boolean": "tobool", "guid": "toguid"}
# CEF keys Microsoft's map lists only under a capitalised or spaced name, and the two time keys it leaves out.
EXTRA_CEF = {"request": "RequestURL", "dvcpid": "ProcessID", "start": "StartTime", "end": "EndTime"}
# Header fields, the syslog host and the computed columns are written by the template below, not from the extension.
RESERVED = {"DeviceVendor", "DeviceProduct", "DeviceVersion", "DeviceEventClassID", "Activity", "LogSeverity",
            "Computer", "CollectorHostName", "SimplifiedDeviceAction", "AdditionalExtensions", "ExtID", "EventCount"}


def strip_comments(kql):
    return "\n".join(line for line in kql.splitlines() if not line.lstrip().startswith("//")).strip() + "\n"


def fetch(ref, path, repo):
    if repo:
        return (Path(repo) / path).read_text(encoding="utf-8")
    with urllib.request.urlopen(RAW.format(ref=ref, path=urllib.parse.quote(path)), timeout=60) as response:
        return response.read().decode("utf-8")


def find(obj, test):
    if isinstance(obj, dict):
        if test(obj):
            return obj
        obj = list(obj.values())
    if isinstance(obj, list):
        for value in obj:
            hit = find(value, test)
            if hit is not None:
                return hit
    return None


def columns(table):
    return {c["name"]: c["type"].lower() for c in json.loads((HERE / "src/tables" / f"{table}.json").read_text())["columns"]}


def cef_transform(collector):
    table = columns("CommonSecurityLog")
    by_lower = {name.lower(): name for name in table}
    mapping = dict(json.loads((HERE / "src/cef-to-commonsecuritylog.json").read_text())["map"])
    mapping.update(EXTRA_CEF)
    assigns, keys = [], sorted(mapping)
    for key in keys:
        col = by_lower.get(mapping[key].lower())
        if col is None:
            raise ValueError(f"CEF key {key}: no CommonSecurityLog column {mapping[key]}")
        if col in RESERVED:
            continue
        assigns.append(f"{col} = {CAST[table[col]]}(d['{key}'])")
    known = "|".join(re.escape(k) for k in keys)
    return "\n".join([
        "source",
        "| where tolower(case(isnotempty(acs_type), acs_type, tostring(['type']))) != 'finding'",
        "| extend _raw = tostring(event.original)",
        r"| where _raw matches regex @'CEF:\s?\d+\|'",
        "| extend _time = case(isnotnull(['timestamp']), ['timestamp'], isnotnull(ingested_time), ingested_time, now())",
        "| where _time > ago(2d)",
        "| extend _cefAt = indexof(_raw, 'CEF:')",
        # Trend Micro writes "CEF: 0|"; the parser and the header regex expect no space.
        r"| extend _prefix = substring(_raw, 0, _cefAt), _cef = replace(@'^CEF:\s+', 'CEF:', replace(';', ' ', substring(_raw, _cefAt)))",
        # Check Point sample lines (captured, checkpoint_cef/sample_data): "CEF:0||Check Point|..." carries an empty field
        # before the vendor, and "CEF:0|SmartDefense|Check Point|IPS|..." has lost the vendor field; each shifts every header value.
        r"| extend _cef = replace(@'^CEF:(\d+)\|SmartDefense\|Check Point\|', @'CEF:\1|Check Point|SmartDefense|Check Point|', replace(@'^CEF:(\d+)\|\|', @'CEF:\1|', _cef))",
        r"| extend d = parse_cef_dictionary(_cef)['Extension'], _h = extract_all(@'((?:[^|\\]|\\.)*)\|', _cef)",
        r"| extend _ext = extract(@'^CEF:\d+(?:\|(?:[^|\\]|\\.)*){6}\|(.*)$', 1, _cef)",
        # Microsoft's AdditionalExtensions holds the keys with no column of their own, joined by semicolons.
        rf"| extend _addl = replace(@'^;', '', replace(@'(?:^|;)(?:{known})=[^;]*', '', strcat(';', replace(@' ([A-Za-z0-9_.-]+)=', @';\1=', _ext))))",
        # The syslog host in front of CEF: is what the agent writes to Computer (RFC 5424, then RFC 3164).
        r"| extend _h5424 = extract(@'^<\d{1,3}>\d\s+\S+\s+(\S+)', 1, _prefix), _h3164 = extract(@'^(?:<\d{1,3}>)?[A-Z][a-z]{2}\s+\d{1,2}(?:\s+\d{4})?\s+\d\d:\d\d:\d\d\s+(\S+)', 1, _prefix)",
        "| extend _act = tolower(tostring(d['act']))",
        "| project",
        "    TimeGenerated = _time,",
        r"    DeviceVendor = replace(@'\\(.)', @'\1', tostring(_h[1])),",
        r"    DeviceProduct = replace(@'\\(.)', @'\1', tostring(_h[2])),",
        r"    DeviceVersion = replace(@'\\(.)', @'\1', tostring(_h[3])),",
        r"    DeviceEventClassID = replace(@'\\(.)', @'\1', tostring(_h[4])),",
        r"    Activity = replace(@'\\(.)', @'\1', tostring(_h[5])),",
        r"    LogSeverity = replace(@'\\(.)', @'\1', tostring(_h[6])),",
        "    Computer = case(_h5424 != '', _h5424, _h3164 != '', _h3164, isnotempty(host_name), host_name, tostring(d['dvchost'])),",
        f"    CollectorHostName = '{collector}',",
        "    EventCount = iif(isnull(toint(d['cnt'])), toint(1), toint(d['cnt'])),",
        "    ExtID = tostring(d['externalId']),",
        "    AdditionalExtensions = _addl,",
        "    SimplifiedDeviceAction = case(_act in ('deny', 'denied', 'drop', 'dropped', 'block', 'blocked', 'reject', 'rejected') or _act startswith 'reset', 'Deny', _act in ('allow', 'allowed', 'accept', 'accepted', 'permit', 'permitted'), 'Allow', tostring(d['act'])),",
        "    " + ",\n    ".join(assigns),
    ]) + "\n"


def microsoft_route(lane, ref, repo):
    dcr = find(json.loads(fetch(ref, lane["connector"]["dcr"], repo)), lambda o: "streamDeclarations" in o and "dataFlows" in o)
    flow = next(f for f in dcr["dataFlows"] if f.get("outputStream") == lane["outputStream"])
    stream = flow["streams"][0]
    cols = dcr["streamDeclarations"][stream]["columns"]
    published = flow.get("transformKql") or "source"
    defaults = lane.get("defaults", {})
    projected = []
    for col in cols:
        name, kind = col["name"], col["type"].lower()
        if name in defaults and defaults[name] is None:
            continue                                  # a column Microsoft's poller sets and the transform ignores
        projected.append(f"['{name}'] = r['{name}']" if kind == "dynamic" else f"['{name}'] = {CAST.get(kind, 'tostring')}(r['{name}'])")
    if len(SOURCE_REF.findall(published)) != 1:
        raise ValueError(f"{lane['name']}: expected one reference to `source` in Microsoft's transform")
    body = SOURCE_REF.sub(lambda m: m.group(1) + "abstractSource", published, count=1)
    transform = ("let abstractSource = source\n| where " + lane["match"] + "\n| extend r = parse_json(tostring(event.original))\n"
                 "| project " + ", ".join(projected) + ";\n" + body)
    schema = find(json.loads(fetch(ref, lane["connector"]["tables"], repo)),
                  lambda o: isinstance(o.get("schema"), dict) and "columns" in o["schema"])
    table_name = lane["outputStream"][len("Custom-"):]
    return transform, {"name": table_name, "columns": [{"name": c["name"], "type": c["type"]} for c in schema["schema"]["columns"]]}, \
        {"repository": "Azure/Azure-Sentinel", "ref": ref, "dcr": lane["connector"]["dcr"], "tables": lane["connector"]["tables"],
         "inputStream": stream, "rawColumns": [c["name"] for c in cols]}


def with_select(transform, select):
    """Make the lane's selection the transform's first `where`, so selectKql and what the lane takes can never drift."""
    if not transform.startswith("source\n"):
        raise ValueError("a lane's transform must start with `source`")
    return f"source\n| where {select}\n" + transform[len("source\n"):]


def build(config, repo):
    out = []
    collector = config["collectorHostName"]
    syslog = "tolower(vendor) in (" + ", ".join(f"'{v}'" for v in config["syslogVendors"]) + ")"
    for lane in config["lanes"]:
        entry = {"name": lane["name"], "group": lane["group"], "outputStream": lane["outputStream"]}
        if lane["kind"] == "cef":
            transform = cef_transform(collector)
            entry["provenance"] = {"kind": "generated", "map": "src/cef-to-commonsecuritylog.json", "columns": "src/tables/CommonSecurityLog.json"}
        elif lane["kind"] == "kql":
            transform = strip_comments((HERE / "kql" / lane["source"]).read_text()).replace("{{collectorHostName}}", collector).replace("{{syslogMatch}}", syslog)
            entry["provenance"] = {"kind": "authored", "source": f"kql/{lane['source']}", "columns": f"src/tables/{lane['table']}.json"}
        else:
            transform, entry["table"], entry["provenance"] = microsoft_route(lane, config["microsoftRef"], repo)
        select = (lane.get("match") or config["select"][lane["name"]]).replace("{{syslogMatch}}", syslog)
        if lane["kind"] != "microsoft":
            transform = with_select(transform, select)
        entry["selectKql"] = select
        if "{{" in transform:
            raise ValueError(f"{lane['name']}: unreplaced placeholder")
        if len(transform) > LIMIT:
            raise ValueError(f"{lane['name']}: transform is {len(transform)} characters, over the {LIMIT} Azure limit")
        entry["transformKql"] = transform
        entry["transformChars"] = len(transform)
        out.append(entry)
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--repo")
    args = parser.parse_args()
    config = json.loads((HERE / "src/lanes.config.json").read_text())
    lanes = build(config, args.repo)
    text = json.dumps({"description": "Generated by scripts/gen_lanes.py. One entry per DCR dataflow on the Abstract stream. Do not edit by hand.",
                       "ref": config["microsoftRef"], "lanes": lanes}, indent=2) + "\n"
    target = TARGET
    if args.check:
        if not target.is_file() or target.read_text() != text:
            print(f"stale or drifted: {target}", file=sys.stderr)
            sys.exit(1)
        print(f"lane catalog current: {len(lanes)} lanes")
        return
    target.write_text(text)
    for lane in lanes:
        print(f"{lane['name']}: -> {lane['outputStream']} ({lane['transformChars']} chars)")


if __name__ == "__main__":
    main()
