"""What the solution's Data Collection Rules hold for a set of parameters, computed the way main.bicep and the data plane
module (../../templates/azure/azure-destination-sentinel/main.bicep) assemble them: the main rule's catch-all, ASIM,
lake and lane dataflows, and one rule per lane family.

gen_lanes.py uses it to refuse a catalog whose worst case breaks an Azure limit (20 dataflows a rule, 15,360 characters a
transformation). It is checked against the compiled template by tools/templates/armeval.py (tests/test_families.py),
which is itself checked against the lab's stored rule, so a change to the bicep that the model does not follow fails a
test instead of letting the generator pass a catalog Azure would refuse.
"""
import json
from pathlib import Path

LIMIT = 15360               # Azure Monitor: characters per transformKql
FLOWS = 20                  # Azure Monitor: dataflows per Data Collection Rule
MAIN = "main"
# Okta's transform takes the org domain as a string literal (oktaDomain); a DNS name is at most 253 characters.
OKTA_DOMAIN_MAX = 253

REPO = Path(__file__).resolve().parents[4]
SOLUTION = REPO / "templates" / "azure" / "azure-destination-sentinel-solution"
MODULES = REPO / "templates" / "azure" / "_modules" / "sentinel"


def load():
    """The catalog (in precedence order), the ASIM routes and the generated schema, as main.bicep loads them."""
    catalog = json.loads((SOLUTION / "content" / "native-vendors.json").read_text())["vendors"] + \
        json.loads((SOLUTION / "content" / "native-lanes.generated.json").read_text())["lanes"]
    order = json.loads((SOLUTION / "content" / "lane-precedence.json").read_text())["order"]
    routes = json.loads((MODULES / "sentinel-asim-routes.generated.json").read_text())["routes"]
    schema = json.loads((MODULES / "sentinel-destination.schema.json").read_text())
    return catalog, order, routes, schema


def ordered(catalog, order):
    by = {}
    for lane in catalog:
        by.setdefault(lane["name"], []).append(lane)
    return [lane for name in order for lane in by.get(name, [])]


LANE_KEY = "tostring(ext.abstract_lane)"


def key_in(lanes):
    """matchLaneKey: the stamped key names a lane of this rule (main.bicep laneKeyIn)."""
    return f"{LANE_KEY} in ({', '.join(repr(l['name']) for l in lanes)})"


def lane_flows(lanes, okta_domain="", lane_key=False):
    """Each lane minus every earlier lane of the same rule, then oktaDomain spliced in (main.bicep nativeFlows). With
    lane_key (matchLaneKey), a lane also takes a record stamped with its name, and the conditions apply only to a record
    whose key names no lane of the rule."""
    out = []
    for i, lane in enumerate(lanes):
        t = lane["transformKql"]
        cond = f"({lane['selectKql']})"
        if i:
            earlier = " or ".join(f"({e['selectKql']})" for e in lanes[:i])
            cond = f"({lane['selectKql']}) and not({earlier})"
        if lane_key:
            t = t.replace(f"| where {lane['selectKql']}\n",
                          f"| where {LANE_KEY} == '{lane['name']}' or (not({key_in(lanes)}) and {cond})\n")
        elif i:
            t = t.replace(f"| where {lane['selectKql']}\n", f"| where {cond}\n")
        out.append({"transformKql": t.replace('DomainName = ""', f'DomainName = "{okta_domain}"'), "outputStream": lane["outputStream"]})
    return out


def split_by_family(enabled, lane_families):
    """Enabled lanes (precedence order) into the main rule's and each family rule's, as main.bicep splits them."""
    main = [l for l in enabled if l.get("family", MAIN) not in lane_families]
    families = {}
    for lane in enabled:
        if lane.get("family", MAIN) in lane_families:
            families.setdefault(lane["family"], []).append(lane)
    return main, families


def main_rule(schema, routes, lanes, enable_asim=False, asim_schemas=("*",), store_once=False, lake_table="",
              lake_categories=(), exclude_native=True, okta_domain="", lane_key=False):
    """The main rule's dataflows: catch-all, ASIM routes, lake, then the lanes (data plane main.bicep)."""
    native = " or ".join(f"({l['selectKql']})" for l in lanes) if exclude_native and lanes else ""
    if native and lane_key:
        native = f"{key_in(lanes)} or {native}"
    enabled = [r for r in routes if "*" in asim_schemas or r["name"] in asim_schemas] if enable_asim else []
    asim = [{"transformKql": r["transformKql"] if not native else f"source\n| where not({native})\n{r['transformKql'][len('source' + chr(10)):]}",
             "outputStream": r["outputStream"]} for r in enabled]
    lake = bool(lake_table) and bool(lake_categories)
    asim_any = "false" if not enabled else "(" + " or ".join(r["selectedFlag"] for r in enabled) + ")"
    exclude_asim = store_once and bool(enabled)
    # Store-once keeps the lane events out of the Abstract table with or without an ASIM route (main.bicep excludeLane).
    exclude_lane = store_once and bool(native)
    lane_not = " and not(_lane)" if native else ""
    parts = ([f"| extend _lane = ({native})"] if native else []) + [r["selectionKql"] for r in enabled]
    if lake:
        cats = " or ".join(f"_lake_category has '{c.lower()}'" for c in lake_categories)
        parts += ["| extend _lake_category = tolower(tostring(event.category))", f"| extend _lake = ({cats}) and not({asim_any}){lane_not}"]
    columns = (["_lane"] if native else []) + [c for r in enabled for c in [r["selectedFlag"]] + r["tempColumns"]] + (["_lake", "_lake_category"] if lake else [])
    body = schema["transformKql"][len("source\n"):]
    drop = " or ".join(([asim_any] if exclude_asim else []) + (["_lake"] if lake else []) + (["_lane"] if exclude_lane else []))
    joined, cols = "\n".join(parts), ", ".join(columns)
    catch_all = f"source\n{joined}\n| where not({drop})\n| project-away {cols}\n{body}" if (exclude_asim or lake or exclude_lane) else schema["transformKql"]
    flows = [{"transformKql": catch_all, "outputStream": "Custom-AbstractEventLogs_CL"}] + asim
    if lake:
        flows.append({"transformKql": f"source\n{joined}\n| where _lake\n| project-away {cols}\n{body}", "outputStream": f"Custom-{lake_table}"})
    return flows + lane_flows(lanes, okta_domain, lane_key)


def rules(params, catalog=None, order=None, routes=None, schema=None):
    """{rule name: dataflows} for a parameter set, as the solution would deploy it."""
    if catalog is None:
        catalog, order, routes, schema = load()
    chosen = params.get("nativeVendors", [])
    enabled = [l for l in ordered(catalog, order) if l.get("option", l["name"]) in chosen]
    fams = params.get("laneFamilies", [])
    main, families = split_by_family(enabled, fams)
    name = params.get("dataCollectionRuleName", "abstract-dcr")
    out = {name: main_rule(schema, routes, main, params.get("enableAsim", False), params.get("asimSchemas", ["*"]),
                           params.get("excludeAsimFromAbstractTable", False), params.get("lakeTableName", ""),
                           params.get("lakeCategories", []), params.get("excludeNativeVendorsFromAsim", True),
                           params.get("oktaDomain", ""), params.get("matchLaneKey", False))}
    for family in [f for f in family_order(catalog) if f in families]:
        out[f"{name}-{family}"] = lane_flows(families[family], params.get("oktaDomain", ""), params.get("matchLaneKey", False))
    return out


def family_order(catalog):
    seen = []
    for lane in catalog:
        f = lane.get("family", MAIN)
        if f != MAIN and f not in seen:
            seen.append(f)
    return seen


def worst_cases(catalog, order, routes, schema, lane_key=True):
    """The largest rule each family can produce: every lane of the family on (and, for the main rule, every ASIM schema,
    store-once, the lake and every lane that may run on the main rule), with the longest oktaDomain and, by default,
    matchLaneKey on (the key test only adds text). Returns {rule: (dataflows, [(characters, outputStream)])}."""
    lanes = ordered(catalog, order)
    domain = "d" * OKTA_DOMAIN_MAX
    out = {}
    main_lanes = [l for l in lanes if not l.get("familyOnly")]
    flows = main_rule(schema, routes, main_lanes, True, ["*"], True, "AbstractLake_CL", ["network", "dns", "process"], True, domain,
                      lane_key)
    out[MAIN] = (len(flows), [(len(f["transformKql"]), f["outputStream"]) for f in flows])
    for family in family_order(catalog):
        flows = lane_flows([l for l in lanes if l.get("family") == family], domain, lane_key)
        out[family] = (len(flows), [(len(f["transformKql"]), f["outputStream"]) for f in flows])
    return out


def problems(catalog, order, routes, schema):
    """Every way the catalog's worst case breaks an Azure limit, as text. Empty means it fits."""
    found = []
    for rule, (count, lengths) in worst_cases(catalog, order, routes, schema).items():
        if count > FLOWS:
            found.append(f"{rule} rule: {count} dataflows with every lane on, Azure allows {FLOWS}")
        for chars, stream in lengths:
            if chars > LIMIT:
                found.append(f"{rule} rule: {stream} transformation is {chars} characters after precedence splicing, Azure allows {LIMIT}")
    return found
