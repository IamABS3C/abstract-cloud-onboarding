"""Contracts between the pieces of content.json that only meet at run time in Sentinel, so no deployment fails when they drift.

1. Playbooks read analytics-rule custom details from the incident's alerts, never from the incident.
   Microsoft's Incident resource has no custom details (IncidentAdditionalData: alertProductNames, alertsCount,
   bookmarksCount, commentsCount, providerIncidentUrl, tactics; learn.microsoft.com/rest/api/securityinsights/incidents/get).
   Custom details are alert properties: the incident trigger carries them as a JSON string under
   Alerts[n].properties.additionalData['Custom Details'], each value an array (Microsoft's own incident-trigger playbooks,
   Azure/Azure-Sentinel @045d23ee, Solutions/Vectra XDR/Playbooks/VectraAddTagToEntity/azuredeploy.json).
2. Every custom detail a playbook reads is defined by an analytics rule whose incidents run that playbook (or, for a
   playbook no automation rule runs, by some analytics rule).
3. Every table a hunting query, analytics rule or the parser reads is created by the solution, written by a lane, or a
   Microsoft table on the explicit allow list below.
4. Every playbook action that reads the Key Vault secret or calls the Abstract API sits in the true branch of an If on
   the playbook's keyVaultSecretUri, whose else branch adds an incident comment saying the key is not configured. A
   solution deployed with keyVaultMode None and no keyVaultSecretUri gives the playbooks an empty URI, and every run of
   the 4.1.1 playbooks failed at Get_Abstract_key ("Required property 'uri' expects a value but got null", lab 2026-12-01).
"""
import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
HERE = REPO / "templates" / "azure" / "azure-destination-sentinel-solution"
CONTENT = HERE / "content" / "content.json"

INCIDENT_LEVEL = re.compile(r"\['additionalData'\]\?\['customDetails'\]")
ALERT_DETAIL = re.compile(r"\['Custom Details'\],\s*'\{\}'\)\)\)\?\['(\w+)'\]")
ANY_DETAIL = re.compile(ALERT_DETAIL.pattern + r"|\['customDetails'\]\?\['(\w+)'\]")
RULE_GUID = re.compile(r"'([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})'\)\]$")

# Tables Microsoft defines that the content reads although neither the solution nor a lane writes them.
MICROSOFT_TABLES = {
    "SecurityIncident",   # Sentinel incidents
    "DCRLogErrors",       # data collection rule error logs; the data plane turns them on for the Abstract rule
}


def content():
    return json.loads(CONTENT.read_text())


def playbooks(c):
    """{playbook name: workflow definition text} for each nested playbook deployment."""
    out = {}
    for r in c["resources"]:
        if r["type"] == "Microsoft.Resources/deployments":
            t = r["properties"]["template"]
            if "PlaybookName" not in t["parameters"]:
                continue          # the Abstract Security API connector the playbooks call
            name = t["parameters"]["PlaybookName"]["defaultValue"]
            wf = next(x for x in t["resources"] if x["type"] == "Microsoft.Logic/workflows")
            out[name] = json.dumps(wf["properties"]["definition"])
    return out


def rules(c):
    """{rule guid: set of custom detail keys} for each live analytics rule."""
    return {r["name"].split("/")[-1].rstrip("')]"): set(r["properties"].get("customDetails", {}))
            for r in c["resources"] if r["type"].endswith("/alertRules")}


def playbook_triggers(c):
    """{playbook name: set of rule guids whose incidents run it}, from the RunPlaybook automation rules."""
    out = {}
    for r in c["resources"]:
        if not r["type"].endswith("/automationRules"):
            continue
        p = r["properties"]
        ids = set()
        for cond in p["triggeringLogic"].get("conditions", []):
            cp = cond.get("conditionProperties", {})
            if cp.get("propertyName") == "IncidentRelatedAnalyticRuleIds":
                ids |= {m.group(1) for v in cp["propertyValues"] if (m := RULE_GUID.search(v))}
        for a in p["actions"]:
            if a["actionType"] == "RunPlaybook":
                name = re.search(r"'Microsoft.Logic/workflows',\s*'([^']+)'", a["actionConfiguration"]["logicAppResourceId"]).group(1)
                out.setdefault(name, set()).update(ids)
    return out


def test_no_playbook_reads_custom_details_from_the_incident():
    bad = {n: len(INCIDENT_LEVEL.findall(d)) for n, d in playbooks(content()).items() if INCIDENT_LEVEL.search(d)}
    assert not bad, f"playbooks read additionalData.customDetails on the incident, which never carries them: {bad}"


def test_every_custom_detail_a_playbook_reads_is_defined_by_a_rule_that_runs_it():
    c = content()
    defined, triggers = rules(c), playbook_triggers(c)
    pbs = playbooks(c)
    assert {"Abstract-Verdict", "Abstract-Tune-At-Source"} <= set(triggers), triggers
    problems, read_any = [], False
    for name, definition in pbs.items():
        keys = {a or b for a, b in ANY_DETAIL.findall(definition)}
        read_any |= bool(keys)
        source = triggers.get(name) or set(defined)
        assert source <= set(defined), f"{name}: automation rule names rules that are not in content.json: {source - set(defined)}"
        for k in sorted(keys):
            if not any(k in defined[g] for g in source):
                problems.append(f"{name} reads custom detail {k}, which no rule that runs it defines")
    assert read_any, "no playbook reads a custom detail: the patterns in this test no longer match the playbooks"
    assert not problems, problems


def test_tune_at_source_gets_a_source_ip_from_the_rules_that_carry_one():
    c = content()
    defined, triggers = rules(c), playbook_triggers(c)
    with_ip = {g for g in triggers["Abstract-Tune-At-Source"] if "SrcIpAddr" in defined[g]}
    assert len(with_ip) >= 2, f"only {with_ip} define SrcIpAddr"


# ---- the Abstract API key ---------------------------------------------------------------------------------------

PLAYBOOK_NAMES = {"Abstract-Enrich-Incident", "Abstract-Verdict", "Abstract-Tune-At-Source"}
KEY_PARAM = "parameters('keyVaultSecretUri')"


def workflow_definitions(c):
    """{playbook name: workflow definition} for each nested playbook deployment."""
    out = {}
    for r in c["resources"]:
        if r["type"] == "Microsoft.Resources/deployments":
            t = r["properties"]["template"]
            if "PlaybookName" not in t["parameters"]:
                continue          # the Abstract Security API connector
            wf = next(x for x in t["resources"] if x["type"] == "Microsoft.Logic/workflows")
            out[t["parameters"]["PlaybookName"]["defaultValue"]] = wf["properties"]["definition"]
    return out


def each_action(actions, ancestors=()):
    """(name, action, ancestors) for every action at any depth; ancestors are (If action, 'actions' or 'else') pairs."""
    for name, a in actions.items():
        yield name, a, ancestors
        if a.get("type") == "If":
            yield from each_action(a.get("actions", {}), ancestors + ((a, "actions"),))
            yield from each_action(a.get("else", {}).get("actions", {}), ancestors + ((a, "else"),))
        elif "actions" in a:          # Until, Scope, Foreach
            yield from each_action(a["actions"], ancestors)


def uses_the_key(a):
    """True for an action that reads the Key Vault secret or calls the Abstract API (round 3: through the Abstract
    Security API connector's connection)."""
    inputs = json.dumps(a.get("inputs", {}))
    return (a.get("type") == "Http" and (KEY_PARAM in inputs or "parameters('abstractBaseUrl')" in inputs)) \
        or "body('Get_Abstract_key')" in inputs \
        or (a.get("type") == "ApiConnection" and "['abstractsecurity']" in inputs)


def comments_key_missing(actions):
    return any(a.get("type") == "ApiConnection" and a["inputs"].get("path") == "/Incidents/Comment"
               and "not configured" in a["inputs"]["body"].get("message", "")
               for _, a, _ in each_action(actions))


def test_every_abstract_call_is_gated_on_the_key_being_configured():
    defs = workflow_definitions(content())
    assert PLAYBOOK_NAMES <= set(defs), set(defs)
    ungated, counted = [], {}
    for name, d in defs.items():
        for action, a, ancestors in each_action(d["actions"]):
            if not uses_the_key(a):
                continue
            counted[name] = counted.get(name, 0) + 1
            gate = [g for g, branch in ancestors if branch == "actions" and KEY_PARAM in json.dumps(g.get("expression"))]
            if not gate:
                ungated.append(f"{name}: {action} is not inside an If on keyVaultSecretUri")
            elif not comments_key_missing(gate[-1].get("else", {}).get("actions", {})):
                ungated.append(f"{name}: the else branch around {action} adds no 'not configured' incident comment")
    # Positive control: every playbook calls Abstract, so a drift in uses_the_key cannot pass with nothing checked.
    assert set(counted) >= PLAYBOOK_NAMES, f"no Key Vault read or Abstract call found in {PLAYBOOK_NAMES - set(counted)}"
    assert not ungated, ungated


def test_the_key_gate_tests_the_secret_uri_for_null_and_empty():
    """The gate is true only for a non-empty URI, and an absent (null) parameter counts as empty."""
    for name, d in workflow_definitions(content()).items():
        gates = [a for _, a, _ in each_action(d["actions"]) if a.get("type") == "If" and KEY_PARAM in json.dumps(a.get("expression"))]
        assert gates, f"{name} has no If on keyVaultSecretUri"
        for g in gates:
            assert g["expression"] == {"not": {"equals": [f"@coalesce({KEY_PARAM}, '')", ""]}}, (name, g["expression"])


# ---- tables ------------------------------------------------------------------------------------------------------

def strip(kql):
    kql = re.sub(r"//[^\n]*", "", kql)
    kql = re.sub(r'"(?:[^"\\]|\\.)*"', '""', kql)
    return re.sub(r"'(?:[^'\\]|\\.)*'", "''", kql)


def tables_read(kql):
    """Table names a query reads: *_CL names, plain union lists, and a pipeline's first name (not a let or function)."""
    k = strip(kql)
    lets = set(re.findall(r"\blet\s+(\w+)\s*=", k))
    names = set(re.findall(r"\b(\w+_CL)\b", k))
    for lst in re.findall(r"\bunion\s+(?:isfuzzy\s*=\s*true\s+)?((?:\w+\s*,\s*)*\w+)", k):
        names |= {x.strip() for x in lst.split(",")}
    names |= set(re.findall(r"(?:^|[;({]|\blet\s+\w+\s*=)\s*([A-Za-z_]\w*)\s*\n?\s*\|", k, re.M))
    names |= set(re.findall(r"\bjoin\s+(?:kind\s*=\s*\w+\s+)?([A-Za-z_]\w*)\b", k))
    return {n for n in names if n not in lets and n not in {"datatable", "isfuzzy", "true", "kind"}}


def queries(c):
    """[(label, KQL)] for every analytics rule, hunting query and the parser, with ARM variables resolved."""
    v = c["variables"]

    def kql(q):
        m = re.match(r"\[replace\(.*?variables\('(\w+)'\)", q)
        return v[m.group(1)] if m else q
    out = []
    for r in c["resources"]:
        p = r.get("properties", {})
        if r["type"].endswith("/alertRules"):
            out.append((f"rule {p['displayName']}", kql(p["query"])))
        elif r["type"].endswith("/savedSearches"):
            out.append((f"{p['category']} {p['displayName']}", kql(p["query"])))
    return out


def solution_tables():
    """Tables the deployment creates or a lane or ASIM route writes, read from the template's own sources."""
    created = {"AbstractEventLogs_CL"}
    assert "'AbstractEventLogs_CL'" in (HERE / "main.bicep").read_text() or "AbstractEventLogs_CL" in (HERE / "main.bicep").read_text()
    vendors = json.loads((HERE / "content" / "native-vendors.json").read_text())["vendors"]
    lanes = json.loads((HERE / "content" / "native-lanes.generated.json").read_text())["lanes"]
    routes = json.loads((HERE.parent / "_modules" / "sentinel" / "sentinel-asim-routes.generated.json").read_text())["routes"]
    routes = routes if isinstance(routes, list) else list(routes.values())
    streams = [x["outputStream"] for x in vendors + lanes + routes if x.get("outputStream")]
    written = {re.sub(r"^(Custom|Microsoft)-", "", s) for s in streams}
    return created, written


def test_every_table_a_query_reads_exists():
    c = content()
    created, written = solution_tables()
    functions = {r["properties"].get("functionAlias") or r["name"].split("/")[-1].rstrip("')]")
                 for r in c["resources"] if r["type"].endswith("/savedSearches") and r["properties"].get("category") == "ASIM"}
    known = created | written | MICROSOFT_TABLES | functions
    unknown = {}
    for label, q in queries(c):
        for t in sorted(tables_read(q) - known):
            unknown.setdefault(t, []).append(label)
    assert not unknown, f"tables no template creates, no lane writes and not on the Microsoft allow list: {unknown}"


def test_table_extraction_sees_the_tables():
    """Positive control: the extractor finds tables in each form the content uses."""
    q = ("let x = Foo_CL | take 1;\nlet y = union isfuzzy=true A1, B2 | count;\nSecurityIncident\n| where a == 'Bad_CL'\n"
         "| join kind=leftouter (C3 | project z) on z\n| join kind=leftouter x on z")
    assert tables_read(q) == {"Foo_CL", "A1", "B2", "SecurityIncident", "C3"}
    names = set().union(*(tables_read(q) for _, q in queries(content())))
    assert {"AbstractEventLogs_CL", "ASimAlertEventLogs", "SecurityIncident", "DCRLogErrors", "OktaV2_CL"} <= names, names


# ---- Tune at Source writes a KEEP filter in the engine's shape, once ---------------------------------------------

def _walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def test_tune_at_source_filter_keeps_every_other_address_and_is_never_duplicated():
    """A tuning filter KEEPS the events it matches (QA1 proof, lab evidence 242; measured on another tenant, 2026-10-11): a filter written as
    'source IP equals X' makes the rule fire ONLY on X. The playbook must write 'empty, or not equal to X' in the engine's
    own shape, and list the filters first so a retry or a second incident never creates a duplicate."""
    wf = workflow_definitions(content())["Abstract-Tune-At-Source"]
    nodes = list(_walk(wf))
    creates = [n for n in nodes if n.get("type") == "ApiConnection" and n["inputs"].get("path") == "/v2/rule-tuning-filters/"
               and n["inputs"]["method"] == "post"]
    lists = [n for n in nodes if n.get("type") == "ApiConnection" and n["inputs"].get("path") == "/v2/rule-tuning-filters/"
             and n["inputs"]["method"] == "get"]
    assert len(creates) == 1 and len(lists) == 1, (len(creates), len(lists))
    text = json.dumps(wf)
    ops = re.findall(r'"operator": "([A-Z_]+)"', text)
    assert "DOES_NOT_EQUAL" in ops and "EQUALS" not in ops, ops
    for branch in ("Compare_IPv4_IPv4", "Compare_IPv6_IPv6", "Compare_IPv4\"", "Compare_IPv6\""):
        assert "security.abs.rules.avro.state." + branch in text, branch
    assert '"sentinel-disposition"' not in text and "abstract_insight_id" not in text, "keys the engine shape does not have"
    assert "Same_filter" in json.dumps(creates[0]) or "Already_exists" in text, "create is not gated on the duplicate check"
