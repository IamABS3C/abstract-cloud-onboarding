#!/usr/bin/env python3
"""Generate the Sentinel lane catalog from the sources in this folder, into the solution's content/ folder.

Each lane is one DCR dataflow on the Abstract stream, in the same {name, outputStream, transformKql, table?} shape
as ../native-vendors.json. A lane has `table` only when the table must be created (a vendor _CL table); Microsoft's
native and ASim tables already exist.

  scripts/gen_lanes.py                  write the catalog
  scripts/gen_lanes.py --check          exit 1 if the committed catalog is stale, or Microsoft's source has drifted
  scripts/gen_lanes.py --repo <clone>   read Azure-Sentinel from a local clone instead of GitHub at the pinned ref

Both exit 1, and write nothing, when a rule's worst case breaks an Azure limit (dcr_model.py): more than 20 dataflows on a
rule, or a transformation over 15,360 characters once main.bicep has spliced in the earlier lanes' selections. The worst
case of a family rule is every lane of that family on; of the main rule, every ASIM schema, store-once, the lake and
every lane that may run on the main rule.

Lane kinds: cef (generated from Microsoft's CEF map), kql (authored, kql/*.kql), microsoft (Microsoft's connector
transformation unchanged, behind a prefix that unpacks the JSON record in event.original into its input columns) and
microsoft+split (the same, for a CSV or space-separated line: the prefix splits the line into the input columns by
position). A Microsoft connector whose table name is a template parameter takes it from the lane's tableNames.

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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dcr_model  # noqa: E402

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


def connector_json(lane, ref, path, repo):
    """A connector file at the pinned ref, with the lane's tableNames substituted first: a CCF connector whose table name
    is a template parameter or variable (for example [parameters('tableName')]) gets the name its solution installs."""
    text = fetch(ref, path, repo)
    for placeholder, name in lane.get("tableNames", {}).items():
        text = text.replace(placeholder, name)
    return json.loads(text)


# One RFC 4180 quoted field: an opening quote, any run of non-quotes or doubled quotes, a closing quote (KQL verbatim string).
QUOTED_FIELD = "@'\"((?:[^\"]|\"\")*)\"'"
# The same field inside a selection signature, for a field that is not captured.
QUOTED_SKIP = '"(?:[^"]|"")*",'


def split_prefix(lane, cols):
    """For a line record: event.original cut into Microsoft's input columns by position (microsoft+split).

    tokenizer "split" splits on a delimiter; "quoted" reads a CSV line whose every field is quoted, as RFC 4180 writes it:
    extract_all takes each quoted field in order, a doubled quote ("") inside a field is part of the field and becomes one
    quote, and a comma inside a field stays in it. Transformations have no parse_csv (Microsoft Learn, "Supported KQL
    features in Azure Monitor transformations", read 2026-11-28), hence the regex. A column with no position is projected empty,
    so Microsoft's transform still resolves it."""
    spec = lane["split"]
    kinds = {c["name"]: c["type"].lower() for c in cols}
    raw = "tostring(event.original)"
    if spec.get("tokenizer", "split") == "quoted":
        tokens = f"extract_all({QUOTED_FIELD}, {raw})"
    else:
        tokens = f"split({raw}, '{spec['delimiter']}')"
    projected, placed = [], set()
    for i, name in enumerate(spec["columns"]):
        if name is None:
            continue
        if name not in kinds:
            raise ValueError(f"{lane['name']}: split column {name} is not an input column of Microsoft's stream")
        placed.add(name)
        value = f"tostring(_f[{i}])"
        if spec.get("tokenizer") == "quoted":       # RFC 4180: "" inside a quoted field is one quote
            value = f"replace(@'\"\"', @'\"', tostring(_f[{i}]))"
        if spec.get("dash_is_null"):                  # VPC Flow writes - for a field it has no value for
            value = f"iif(tostring(_f[{i}]) == '-', '', tostring(_f[{i}]))"
        projected.append(f"['{name}'] = {value}" if kinds[name] in ("string", "dynamic") else f"['{name}'] = {CAST[kinds[name]]}({value})")
    for c in cols:
        if c["name"] in placed:
            continue
        default = lane.get("defaults", {}).get(c["name"], "")
        if default is None:
            continue
        projected.append(f"['{c['name']}'] = " + (default if default else ("parse_json('null')" if c["type"].lower() == "dynamic" else f"{CAST.get(c['type'].lower(), 'tostring')}('')")))
    return f"| extend _f = {tokens}\n| project " + ", ".join(projected)


def event_names(lane, ref, repo):
    """The event names Microsoft's connector routes to this lane's stream (for example the CrowdStrike FDR Replicator's
    EventsToTableMapping.json), as a KQL list for the lane's match."""
    spec = lane["eventMap"]
    mapping = json.loads(fetch(lane.get("ref", ref), spec["path"], repo))
    names = sorted(k for k, v in mapping.items() if v == spec["schema"])
    if not names:
        raise ValueError(f"{lane['name']}: no event routed to {spec['schema']} in {spec['path']}")
    return "(" + ", ".join(f"'{n}'" for n in names) + ")"


def microsoft_route(lane, ref, repo):
    ref = lane.get("ref", ref)
    dcr = find(connector_json(lane, ref, lane["connector"]["dcr"], repo), lambda o: "streamDeclarations" in o and "dataFlows" in o
               and any(f.get("outputStream") == lane["outputStream"] for f in o["dataFlows"]))
    flows = [f for f in dcr["dataFlows"] if f.get("outputStream") == lane["outputStream"]
             and (not lane.get("inputStream") or f["streams"][0] == lane["inputStream"])]
    if len(flows) != 1:
        raise ValueError(f"{lane['name']}: {len(flows)} dataflows of Microsoft's rule write {lane['outputStream']}; set inputStream")
    flow = flows[0]
    stream = flow["streams"][0]
    cols = dcr["streamDeclarations"][stream]["columns"]
    published = flow.get("transformKql") or "source"
    defaults = lane.get("defaults", {})
    if lane["kind"] == "microsoft+split":
        prefix = split_prefix(lane, cols)
    else:
        projected = []
        for col in cols:
            name, kind = col["name"], col["type"].lower()
            if name in defaults and defaults[name] is None:
                continue                                  # a column Microsoft's poller sets and the transform ignores
            if name in defaults:
                projected.append(f"['{name}'] = {defaults[name]}")
                continue
            projected.append(f"['{name}'] = r['{name}']" if kind == "dynamic" else f"['{name}'] = {CAST.get(kind, 'tostring')}(r['{name}'])")
        prefix = "| extend r = parse_json(tostring(event.original))\n| project " + ", ".join(projected)
    if len(SOURCE_REF.findall(published)) != 1:
        raise ValueError(f"{lane['name']}: expected one reference to `source` in Microsoft's transform")
    body = SOURCE_REF.sub(lambda m: m.group(1) + "abstractSource", published, count=1)
    transform = "let abstractSource = source\n| where " + lane["match"] + "\n" + prefix + ";\n" + body.replace("\r\n", "\n")
    table = None
    if lane["outputStream"].startswith("Custom-"):
        schema = find(connector_json(lane, ref, lane["connector"]["tables"], repo),
                      lambda o: isinstance(o.get("schema"), dict) and "columns" in o["schema"]
                      and o["schema"].get("name", lane["outputStream"][len("Custom-"):]) == lane["outputStream"][len("Custom-"):])
        table = {"name": lane["outputStream"][len("Custom-"):], "columns": [{"name": c["name"], "type": c["type"]} for c in schema["schema"]["columns"]]}
    provenance = {"repository": "Azure/Azure-Sentinel", "ref": ref, "dcr": lane["connector"]["dcr"], "inputStream": stream,
                  "rawColumns": [c["name"] for c in cols]}
    if lane["connector"].get("tables"):
        provenance["tables"] = lane["connector"]["tables"]
    return transform, table, provenance


def with_select(transform, select):
    """Make the lane's selection the transform's first `where`, so selectKql and what the lane takes can never drift."""
    if not transform.startswith("source\n"):
        raise ValueError("a lane's transform must start with `source`")
    return f"source\n| where {select}\n" + transform[len("source\n"):]


LANE_FIELDS = ("family", "option", "familyOnly", "optIn", "default")


def build(config, repo):
    out = []
    collector = config["collectorHostName"]
    syslog = "tolower(vendor) in (" + ", ".join(f"'{v}'" for v in config["syslogVendors"]) + ")"
    families = config["families"]
    for lane in config["lanes"]:
        if "eventMap" in lane:
            lane = dict(lane, match=lane["match"].replace("{{eventNames}}", event_names(lane, config["microsoftRef"], repo)))
        if lane.get("family") not in families:
            raise ValueError(f"{lane['name']}: family {lane.get('family')!r} is not one of {sorted(families)}")
        entry = {"name": lane["name"], "group": lane["group"], "outputStream": lane["outputStream"]}
        entry.update({k: lane[k] for k in LANE_FIELDS if k in lane})
        entry.setdefault("option", lane["name"])
        if lane["kind"] == "cef":
            transform = cef_transform(collector)
            entry["provenance"] = {"kind": "generated", "map": "src/cef-to-commonsecuritylog.json", "columns": "src/tables/CommonSecurityLog.json"}
        elif lane["kind"] == "kql":
            transform = strip_comments((HERE / "kql" / lane["source"]).read_text()).replace("{{collectorHostName}}", collector).replace("{{syslogMatch}}", lane.get("syslogMatch", syslog))
            entry["provenance"] = {"kind": "authored", "source": f"kql/{lane['source']}", "columns": f"src/tables/{lane['table']}.json"}
        elif lane["kind"] == "abstract":
            # The Abstract table's own transformation (the generated ACS schema): a family rule's remainder, so an event of
            # the family that no table of its own takes still lands once, in AbstractEventLogs_CL.
            schema = json.loads((dcr_model.MODULES / "sentinel-destination.schema.json").read_text())
            transform = schema["transformKql"]
            entry["provenance"] = {"kind": "abstract", "source": "templates/azure/_modules/sentinel/sentinel-destination.schema.json"}
        elif lane["kind"] in ("microsoft", "microsoft+split"):
            transform, table, entry["provenance"] = microsoft_route(lane, config["microsoftRef"], repo)
            entry["provenance"]["kind"] = lane["kind"]
            if table:
                entry["table"] = table
        else:
            raise ValueError(f"{lane['name']}: unknown kind {lane['kind']}")
        select = (lane.get("match") or config["select"][lane["name"]]).replace("{{syslogMatch}}", lane.get("syslogMatch", syslog))
        if not lane["kind"].startswith("microsoft"):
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


def limit_problems(lanes):
    """The worst case of every rule (dcr_model.py) with this catalog in place of the committed one."""
    _, order, routes, schema = dcr_model.load()
    vendors = json.loads((dcr_model.SOLUTION / "content" / "native-vendors.json").read_text())["vendors"]
    catalog = vendors + lanes
    missing = [l["name"] for l in catalog if l["name"] not in order]
    if missing:
        return [f"lanes missing from content/lane-precedence.json: {missing}"]
    return dcr_model.problems(catalog, order, routes, schema)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--repo")
    args = parser.parse_args()
    config = json.loads((HERE / "src/lanes.config.json").read_text())
    lanes = build(config, args.repo)
    problems = limit_problems(lanes)
    if problems:
        print("the lane catalog breaks an Azure limit; nothing written:", file=sys.stderr)
        for p in problems:
            print(f"  {p}", file=sys.stderr)
        sys.exit(1)
    text = json.dumps({"description": "Generated by scripts/gen_lanes.py. One entry per DCR dataflow on the Abstract stream. Do not edit by hand.",
                       "ref": config["microsoftRef"], "families": config["families"], "lanes": lanes}, indent=2) + "\n"
    target = TARGET
    if args.check:
        if not target.is_file() or target.read_text() != text:
            print(f"stale or drifted: {target}", file=sys.stderr)
            sys.exit(1)
        print(f"lane catalog current: {len(lanes)} lanes")
        report()
        return
    target.write_text(text)
    for lane in lanes:
        print(f"{lane['name']}: -> {lane['outputStream']} ({lane['transformChars']} chars, family {lane['family']})")
    report()


def report():
    """Each rule's worst case, as the counts to quote (never type them)."""
    catalog, order, routes, schema = dcr_model.load()
    for rule, (count, lengths) in dcr_model.worst_cases(catalog, order, routes, schema).items():
        longest = max(lengths) if lengths else (0, "")
        print(f"worst case {rule}: {count} dataflows, longest transformation {longest[0]} characters ({longest[1]})")


if __name__ == "__main__":
    main()
