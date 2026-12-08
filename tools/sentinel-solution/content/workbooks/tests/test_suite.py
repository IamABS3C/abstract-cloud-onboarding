"""The four workbooks, the assessment catalog, the facts file and the API connector page (round 5)."""
import json
import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
REPO = HERE.parents[3]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "tools" / "sentinel-ccf"))
import suite  # noqa: E402
import api_connector  # noqa: E402
import hub  # noqa: E402

BUILT = suite.built()
CATALOG = json.loads(suite.CATALOG.read_text())
FACTS = json.loads((HERE / "facts" / "assessment-facts.json").read_text())
BRAND = json.loads((REPO / "tools" / "sentinel-solution" / "brand" / "brand.json").read_text())
# The header logo: the official lockup published in the solution's folder, at the solution's public home
# (tools/templates/homes.json: the destinations repository).
sys.path.insert(0, str(REPO))
from tools.templates import homes  # noqa: E402
LOGO_URL = homes.raw_file("templates/azure/azure-destination-sentinel-solution/" + BRAND["hosting"]["formLogoFile"])
CONTENT = json.loads((REPO / "templates/azure/azure-destination-sentinel-solution/content/content.json").read_text())
PULL = json.loads((REPO / "tools/sentinel-ccf/pull/mainTemplate.json").read_text())
PUSH = json.loads((REPO / "tools/sentinel-ccf/push/mainTemplate.json").read_text())

# Vendors named in INTEGRATION-INDEX.md (and the CCF assessment) that shipped text must not name. A closed list, extended
# whenever a new name appears; table names inside queries are data, not text, and are not scanned.
OTHER_VENDORS = ["Okta", "CrowdStrike", "Cisco", "Umbrella", "Zscaler", "Palo Alto", "Fortinet", "FortiGate", "Splunk", "ServiceNow",
                 "Jira", "Slack", "Datadog", "Elastic", "OpenSearch", "SentinelOne", "Google", "AWS", "Amazon", "Cribl", "DataBahn",
                 "Databahn", "Exabeam", "Rapid7", "Torq", "Anomali", "Flashpoint", "MISP", "Intel 471", "Abnormal", "Devo", "Sophos",
                 "Veeam", "Infoblox", "Cloudflare", "Salesforce", "JAMF", "Auth0", "OneLogin", "Snowflake", "Chronicle", "XSIAM", "Cortex"]
# Claim wording: superlatives, slogans, SLA promises, not every use of the words "only" or "first" ("not only Abstract's" is a fact).
BANNED = [r"\blanes?\b", r"catch-all", r"data plane", r"\bthe only\b", r"\bonly (?:platform|solution|vendor|product|tool)\b",
          r"\bfirst to\b", r"industry[- ]first", r"\bbest\b", r"\bbeats?\b", r"\bunique\b", r"lock-?in", r"Azure Sentinel(?! Destination)",
          r"Microsoft 365 Defender", r"by far", r"never locked", r"\bSLA\b", r"defined response"]
OLD_NAMES = [r"Azure Sentinel(?! Destination)", r"Microsoft 365 Defender", r"Abstract Security, Inc\.", r"AbstractSecurity\b"]


def visible_text(node, out):
    """Text a viewer reads: text items, titles, labels, no-data messages, link labels, parameter descriptions."""
    if isinstance(node, dict):
        if node.get("type") == 1 and isinstance(node.get("content"), dict) and "json" in node["content"]:
            out.append(node["content"]["json"])
        for k in ("title", "noDataMessage", "linkLabel", "label", "description"):
            if isinstance(node.get(k), str):
                out.append(node[k])
        for v in node.values():
            visible_text(v, out)
    elif isinstance(node, list):
        for v in node:
            visible_text(v, out)
    return out


def new_items(wb):
    """Items written in suite.py, not the tabs reused from hub.py (gated by hub_gate.py and its own tests)."""
    reused = {g["name"] for g in (hub.HEALTH, hub.SOURCES, hub.CASE, hub.WORKSPACES, hub.ACTIVITY, hub.DETECTIONS)}
    return [i for i in wb["items"] if i.get("name") not in reused and i.get("name") != "parameters" or i is wb["items"][0]]


@pytest.mark.parametrize("key", list(suite.WORKBOOKS))
def test_each_workbook_fits_arm_and_links_the_other_three(key):
    wb = BUILT[key]
    assert len(hub.compact(wb)) < hub.WORKBOOK_LIMIT
    link_bar = next(i for i in wb["items"] if i["name"] == "suite-links")
    assert {l["workbookContext"]["templateId"] for l in link_bar["content"]["links"]} == {w["placeholder"] for w in suite.WORKBOOKS.values()}


@pytest.mark.parametrize("key", list(suite.WORKBOOKS))
def test_header_carries_the_hosted_logo_and_nothing_else(key):
    first = BUILT[key]["items"][0]["content"]["json"]
    srcs = re.findall(r'<img src="([^"]+)"', first)
    assert srcs == [LOGO_URL]
    assert "data:image" not in json.dumps(BUILT[key])


def test_built_twice_gives_the_same_workbooks_and_leaves_the_first_result_alone():
    """built() used to write the logo into the shared definitions, so every further call in a process added another one."""
    before = json.dumps(BUILT)
    assert json.dumps(suite.built()) == before
    assert json.dumps(BUILT) == before


@pytest.mark.parametrize("key", list(suite.WORKBOOKS))
def test_visible_text_uses_current_names_and_house_wording(key):
    text = "\n".join(visible_text(new_items(BUILT[key]), []))
    for pat in BANNED + OLD_NAMES:
        assert not re.search(pat, text), (key, pat, re.search(pat, text).group(0))
    for v in OTHER_VENDORS:
        assert not re.search(rf"\b{re.escape(v)}\b", text), (key, v)


def test_every_new_tile_is_in_the_catalog_with_a_next_step():
    ids = {e["id"] for e in CATALOG["entries"]}
    for key, wb in BUILT.items():
        for g in wb["items"]:
            for i in (g.get("content", {}).get("items") or []):
                if i.get("type") == 3 and i["name"] not in ids:
                    reused = json.dumps(i)[:0] == "" and any(i in grp["content"]["items"] for grp in
                                                             (hub.HEALTH, hub.SOURCES, hub.CASE, hub.WORKSPACES, hub.ACTIVITY, hub.DETECTIONS))
                    assert reused, (key, i["name"])
    for e in CATALOG["entries"]:
        assert e["next_step"] and e["role"] and e["cost"], e["id"]
        assert e["engine"] in ("la", "arg", "arm", "merge")


def test_empty_results_carry_a_control_or_a_reason():
    for e in CATALOG["entries"]:
        if e["engine"] == "la" and e["visualization"] not in (None,):
            assert e["control"] or e["expect_empty"] or "(data step" in e["next_step"] or e["id"].endswith("-kpi"), e["id"]


def test_numbers_are_labelled_measured_or_modelled():
    titled = [e for e in CATALOG["entries"] if e["title"] and e["engine"] == "la" and "USD" in json.dumps(e["query"])]
    for e in titled:
        assert "Modelled" in e["title"] or "Modelled" in json.dumps(e["query"]), e["id"]


def test_facts_file_cites_a_source_for_every_shipped_claim():
    for c in FACTS["abstract_claims"]:
        assert c["source"] and any(k in c["source"] for k in ("INTEGRATION-INDEX.md", "customer-hosted-co-managed.md",
                                                                "Abstract positioning, Matt Herbert, 2026-12-05")), c["id"]
        if c["status"].startswith("made"):
            for pat in BANNED:
                assert not re.search(pat, c["shipped_text"]), (c["id"], pat)
            for v in OTHER_VENDORS:
                assert not re.search(rf"\b{re.escape(v)}\b", c["shipped_text"]), (c["id"], v)
    for f in FACTS["microsoft_facts"]:
        assert f["url"].startswith("https://learn.microsoft.com/") and f["retrieved"] and f["page_date"], f["id"]
    assert FACTS["abstract_not_provable"]


def test_no_workbook_carries_a_claims_list():
    # Matt Herbert, 2026-12-05: no battle card or matrix of Abstract claims ships. The facts file keeps each claim's source,
    # but no workbook reads it as a list; the Abstract value story is a later, data-driven Source coverage view.
    made = [c for c in FACTS["abstract_claims"] if c["status"].startswith("made")]
    assert made
    for k, wb in BUILT.items():
        text = json.dumps(wb)
        assert "What Abstract adds" not in text and "__ABSTRACT_BREADTH__" not in text and "c-breadth" not in text, k
        for c in made:
            if c.get("where") == "breadth":
                assert json.dumps(c["shipped_text"])[1:-1] not in text, (k, c["id"])
    assert not hasattr(suite, "breadth_text") and not hasattr(suite, "breadth_claims")


def test_claim_rulings_are_recorded_in_the_facts_file():
    # The rulings of 2026-12-05 (tools/sentinel-ccf/API-RESEARCH-2.md) stay on record with their sources, for the later view.
    c = {x["id"]: x for x in FACTS["abstract_claims"]}
    assert c["pos-federated-search"]["shipped_text"] == "Federated search is available as an add-on." and "AE-18944" in c["pos-federated-search"]["source"]
    src = c["pos-any-source"]
    for pat in (r"turnaround", r"\bincluded\b", r"no[- ]cost", r"\bfree\b", r"\$"):
        assert not re.search(pat, src["shipped_text"], re.I), pat
    assert "Service Catalog" in src["source"] and "on request" in src["shipped_text"]
    mon = c["pos-co-managed-monitoring"]
    for gone in ("unworked", "worked", "expired", "credential", "false positive", "missing", "response time"):
        assert gone not in mon["shipped_text"].lower(), gone
    assert "break-fix" in mon["shipped_text"] and "Premier" in mon["shipped_text"] and "Service Catalog" in mon["source"]
    mcp = c["pos-copilot-mcp"]
    assert "Security Copilot" not in mcp["shipped_text"] and "learn.microsoft.com" in mcp["source"] and "Abstract MCP Server" in mcp["source"]
    assert any("Security Copilot" in x["asked"] for x in FACTS["abstract_not_provable"])

def test_api_connector_page_and_package():
    ui = api_connector.UI
    assert ui["publisher"] == "Abstract Security" and ui["title"] == "Abstract Security (API connector)"
    text = json.dumps(PULL)
    for pat in OLD_NAMES + [r"\blanes?\b", r"catch-all"]:
        assert not re.search(pat, text), pat
    dc = [r for r in PULL["resources"] if r["type"].endswith("dataConnectorDefinitions")]
    push_dc = next(r for r in PUSH["resources"] if r["type"].endswith("dataConnectorDefinitions"))
    assert dc and dc[0]["properties"]["connectorUiConfig"]["logo"] == push_dc["properties"]["connectorUiConfig"]["logo"]
    assert len(api_connector.POLLERS) == 4
    for p in api_connector.POLLERS:
        a = p["properties"]["auth"]
        assert a == {"type": "APIKey", "ApiKey": "[[parameters('apiKey')]", "ApiKeyName": "Authorization", "ApiKeyIdentifier": "Bearer"}
        req = p["properties"]["request"]
        if p["properties"]["dataType"] == api_connector.RULES:
            # the paging proven on ACME (evidence 403): from page 1, by created_at, never by name, no total or has-next path
            assert p["properties"]["paging"] == {"pagingType": "CountBasedPaging", "pageNumberParaName": "page_number", "pageSize": 500,
                                                 "pageSizeParameterName": "page_size", "zeroBasedIndexing": False}
            assert req["queryParameters"] == {"page_number": "1", "page_size": "500", "sort_by": "created_at", "sort_order": "ASC"}
        else:
            assert "paging" not in p["properties"]   # insights: one call per poll (no time filter); volume and mttx are not paged
        if p["properties"]["dataType"] == api_connector.INSIGHTS:
            assert req["queryParameters"] == {"sort": "-created_at", "page_size": "1000"}   # never -updated_at: nulls sort first
        assert p["properties"]["request"]["headers"]["X-AS-Vendor-Account-ID"] == "[[parameters('vendorAccountId')]"
    flows = api_connector.DCR["properties"]["dataFlows"]
    assert len(flows) <= 20 and all(len(f["transformKql"]) < 15360 for f in flows)
    streams = set(api_connector.DCR["properties"]["streamDeclarations"])
    assert {p["properties"]["dcrConfig"]["streamName"] for p in api_connector.POLLERS} <= streams


def test_push_connector_wording():
    ui = next(r for r in PUSH["resources"] if r["type"].endswith("dataConnectorDefinitions"))["properties"]["connectorUiConfig"]
    text = json.dumps(visible_text(ui, []))
    assert not re.search(r"\blanes?\b|catch-all", text)


def test_solution_ships_the_four_workbooks_and_the_connector():
    wbs = [r for r in CONTENT["resources"] if r["type"] == "Microsoft.Insights/workbooks"]
    assert sorted(r["properties"]["displayName"] for r in wbs) == sorted(w["title"] for w in suite.WORKBOOKS.values())
    ops = next(r for r in wbs if r["properties"]["displayName"].endswith("Operations"))
    assert suite.WORKBOOKS["operations"]["id"] in ops["name"]          # the tabbed workbook's id: updated in place
    for k in ("wbOperations", "wbDetection", "wbCost", "wbAssessment"):
        assert len(CONTENT["variables"][k]) < hub.ARM_STRING_LIMIT - 2000
    for r in wbs:
        for w in suite.WORKBOOKS.values():
            assert w["placeholder"] in r["properties"]["serializedData"]
    api = next(r for r in CONTENT["resources"] if r.get("name") == "abstract-api-connector")
    assert api["condition"] == "[parameters('deployApiConnector')]" and api["properties"]["expressionEvaluationOptions"]["scope"] == "inner"
    pkg = next(r for r in CONTENT["resources"] if r["type"].endswith("contentPackages"))
    desc = pkg["properties"]["descriptionHtml"]
    assert "four workbooks" in desc and not re.search(r"\blanes?\b|catch-all|Azure Sentinel(?! Destination)", desc)


def test_generated_files_are_current():
    import subprocess
    r = subprocess.run([sys.executable, str(HERE / "suite.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_public_urls_come_from_the_one_base_address():
    """The one repository URL in what ships is the header logo, built from tools/templates/homes.json; nothing new names a
    repository."""
    for key, wb in BUILT.items():
        text = json.dumps(wb).replace(LOGO_URL, "")
        assert "githubusercontent" not in text and "github.com/IamABS3C" not in text, key
    for f in [HERE / "suite.py", HERE / "suite_gate.py", REPO / "tools/sentinel-discovery/compare.py", REPO / "tools/sentinel-ccf/api_connector.py"]:
        assert "abstract-cloud-templates" not in f.read_text() and "github.com/IamABS3C" not in f.read_text(), f.name


@pytest.mark.parametrize("key", list(suite.WORKBOOKS))
def test_no_old_product_name_anywhere_in_a_workbook(key):
    """Reused tabs included: every visible string of the whole workbook."""
    text = "\n".join(visible_text(BUILT[key], []))
    for pat in OLD_NAMES:
        assert not re.search(pat, text), (key, pat)
    imgs = set(re.findall(r'<img src="([^"]+)"', json.dumps(BUILT[key]).replace('\\"', '"')))
    assert imgs <= {LOGO_URL}, imgs


def _strings(o):
    if isinstance(o, dict):
        for v in o.values():
            yield from _strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from _strings(v)
    elif isinstance(o, str):
        yield o


@pytest.mark.parametrize("key", list(suite.WORKBOOKS))
def test_every_string_balances_its_brackets_and_braces(key):
    # ARM-TTK finds the solution's inner templates by counting [ ] and { } in the raw text, strings included; one unbalanced
    # bracket in a workbook query (a regex \[) made it fail with "Could not extract inner templates" and skip its tests.
    # Write a lone bracket in KQL as \x5b or \x5d instead.
    for s in _strings(BUILT[key]):
        assert s.count("[") == s.count("]") and s.count("{") == s.count("}"), s[:200]
