"""Install-AbstractSentinel.ps1, the guided installer for the Sentinel solution.

Two kinds of test:
- static ones that run anywhere: the script's data tables (read from the script text, the same JSON it runs on) agree
  with azuredeploy.json and content/content.json, the captured lab fixtures are scrubbed, and the script never hands a
  secret to a command line or the screen;
- pwsh ones that dot-source the script with -NoRun and drive its functions, plus whole non-interactive runs, with the
  Azure CLI replaced by a fake that replays JSON captured read-only from the lab (fixtures/sentinel-installer/). They
  need a working pwsh: they skip when it cannot start, and fail instead when REQUIRE_TOOLS=1 (CI's dev container).
"""
import json
import os
import re
import shutil
import stat
import subprocess
from functools import lru_cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
TEMPLATE = ROOT / "templates" / "azure" / "azure-destination-sentinel-solution"
SCRIPT = TEMPLATE / "scripts" / "Install-AbstractSentinel.ps1"
FIXTURES = Path(__file__).parent / "fixtures" / "sentinel-installer"
TEXT = SCRIPT.read_text(encoding="utf-8")
ARM = json.loads((TEMPLATE / "azuredeploy.json").read_text())
CONTENT = json.loads((TEMPLATE / "content" / "content.json").read_text())
API_KEY = "ABSTRACT-KEY-not-a-real-key-7c41"
GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)


def data(name: str):
    """A data table of the script: the JSON here-string after its '# data:<name>' comment."""
    m = re.search(r"# data:" + re.escape(name) + r"\b[^\n]*\n(?:#[^\n]*\n)*\$script:\w+ = @'\n(.*?)\n'@ \| ConvertFrom-Json", TEXT, re.S)
    assert m, f"data table {name} not found in the script"
    return json.loads(m.group(1))


def content_resources(kind: str):
    return [r for r in CONTENT["resources"] if r["type"] == "Microsoft.OperationalInsights/workspaces/providers/" + kind]


# --- static: data tables against the template and its content --------------------------------------------------------

def test_analytics_rule_map_matches_the_content():
    rules = {r["name"].split("/")[-1].rstrip("')]"): r for r in content_resources("alertRules")}
    table = data("analytics-rules")
    assert len(table) == len(rules) == 6
    for row in table:
        live = rules[row["name"]]
        assert live["properties"]["enabled"] == f"[contains(parameters('enabledAnalyticsRules'), '{row['id']}')]"
        assert live["properties"]["displayName"] == row["displayName"]


def test_analytics_rule_ids_are_the_parameters_supported_values():
    desc = ARM["parameters"]["enabledAnalyticsRules"]["metadata"]["description"]
    ids = [r["id"] for r in data("analytics-rules")]
    assert ids == ["finding", "high-or-critical", "repeated-auth-failures", "data-stopped", "new-source", "ingestion-errors"]
    assert all(i in desc for i in ids)


def test_automation_rule_map_matches_the_content():
    names = {r["name"].split("/")[-1].rstrip("')]"): r["properties"]["displayName"] for r in content_resources("automationRules")}
    table = data("automation-rules")
    assert {r["name"]: r["displayName"] for r in table} == names
    for r in content_resources("automationRules"):
        assert r["properties"]["triggeringLogic"]["isEnabled"] == "[parameters('enableAutomationRules')]"


def test_every_template_parameter_is_in_exactly_one_group():
    listed = [p for g in data("parameter-groups") for p in g["parameters"]]
    assert len(listed) == len(set(listed))
    assert set(listed) == set(ARM["parameters"])


def test_standard_questions_name_real_parameters():
    params = ARM["parameters"]
    for row in data("standard-parameters"):
        assert row["name"] in params
        assert params[row["name"]]["type"].lower() not in ("securestring", "secureobject")
        if "when" in row:
            assert row["when"]["parameter"] in params


def test_each_recommendation_condition_is_implemented_and_suggests_valid_values():
    py_type = {"bool": bool, "int": int, "string": str, "array": list, "object": dict}
    for row in data("recommendations"):
        assert f"$Condition -eq '{row['condition']}'" in TEXT, row["condition"]
        for name, value in row.get("set", {}).items():
            assert isinstance(value, py_type[ARM["parameters"][name]["type"].lower()]), name
        for word in re.findall(r"\b(only|unique|first)\b", row["reason"], re.I):
            # plain wording: these words appear only where they state a fact about a rule, never as a claim
            assert word.lower() == "only", row["id"]


def test_lab_dataflow_counts_follow_the_bicep_formula():
    """The estimator's formula (main: catch-all + ASIM routes + lake + lanes off-family; each family: its lanes),
    checked against the lab deployment's own dataFlowCount outputs. The pwsh test runs the script's code on it."""
    dep = json.loads((FIXTURES / "deployment.json").read_text())["properties"]
    p = {k: v.get("value") for k, v in dep["parameters"].items()}
    lanes = (json.loads((TEMPLATE / "content" / "native-vendors.json").read_text())["vendors"]
             + json.loads((TEMPLATE / "content" / "native-lanes.generated.json").read_text())["lanes"])
    chosen = [l for l in lanes if l["option"] in p["nativeVendors"]]
    main = 1 + (8 if p["enableAsim"] else 0) + (1 if p["lakeTableName"] and p["lakeCategories"] else 0)
    main += sum(1 for l in chosen if l["family"] not in p["laneFamilies"])
    fam = {}
    for l in chosen:
        if l["family"] in p["laneFamilies"]:
            fam[l["family"]] = fam.get(l["family"], 0) + 1
    assert main == dep["outputs"]["dataFlowCount"]["value"] == 13
    assert fam == {r["family"]: r["dataFlowCount"] for r in dep["outputs"]["laneDataCollectionRules"]["value"]}


def test_files_the_script_reads_parse_in_powershell():
    """ConvertFrom-Json refuses an object whose keys differ only by case; none of the files the script reads has one."""
    def hook(pairs):
        keys = [k.lower() for k, _ in pairs]
        assert len(keys) == len(set(keys)), [k for k, _ in pairs][:5]
        return dict(pairs)
    for f in [TEMPLATE / "azuredeploy.json", TEMPLATE / "content" / "content.json", TEMPLATE / "content" / "native-vendors.json",
              TEMPLATE / "content" / "native-lanes.generated.json", *sorted(FIXTURES.glob("*.json"))]:
        json.loads(f.read_text(), object_pairs_hook=hook)


# --- static: secrets and portability ----------------------------------------------------------------------------------

def test_no_secret_reaches_a_command_line_or_the_screen():
    assert "--value" not in TEXT                   # az keyvault secret set --value would put it on argv
    assert "--password" not in TEXT
    for line in TEXT.splitlines():
        if re.search(r"Write-(Host|Info|Status|Output)", line):
            assert not re.search(r"\$(secret|token|ClientSecret|State\.ClientSecret|Secure)\b", line, re.I), line


def test_script_stays_within_powershell_7_2():
    assert TEXT.startswith("#Requires -Version 7.2")
    assert "\t" not in TEXT
    for newer in ("$PSStyle", "PSNativeCommandUseErrorActionPreference", "-AsUTC", "Join-String", "ConvertTo-CliXml",
                  "SetUnixFileMode", "-NoEnumerate"):
        assert newer not in TEXT, newer


def test_publish_ships_the_script():
    from tools.templates import publish
    assert "*.ps1" in publish.SUBDIR_GLOBS["scripts"]


def test_fixtures_are_scrubbed():
    public = {g.lower() for g in GUID.findall(json.dumps(CONTENT))}
    for f in sorted(FIXTURES.glob("*.json")):
        text = f.read_text()
        for g in GUID.findall(text):
            assert g.lower() in public or g.startswith("00000000-0000-0000-0000-"), (f.name, g)
        for dcr in re.findall(r"dcr-[0-9a-f]{32}", text):
            assert re.fullmatch(r"dcr-0{20,31}[0-9]+", dcr), (f.name, dcr)
        for word in ("507fb9e4", "35939e4f", "bf987b07", "rdkarswaom2d2", "v1cz", "solution-lab", "aspl", "DefaultWorkspace", "@"):
            assert word not in text, (f.name, word)


# --- pwsh ---------------------------------------------------------------------------------------------------------------

@lru_cache(maxsize=1)
def pwsh_problem() -> str:
    if shutil.which("pwsh") is None:
        return "pwsh is not on PATH"
    try:
        r = subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", "1"], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"pwsh did not start: {e}"
    if r.returncode != 0 or r.stdout.strip() != "1":
        return f"pwsh cannot start here (exit {r.returncode}): {(r.stderr or r.stdout).strip().splitlines()[:2]}"
    return ""


def need_pwsh():
    why = pwsh_problem()
    if why:
        if os.environ.get("REQUIRE_TOOLS") == "1":
            pytest.fail(why)
        pytest.skip(why)


FAKE_AZ = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
a = [x for x in sys.argv[1:] if x != "--only-show-errors"]
line = " ".join(a)
fx = Path(os.environ["FAKE_AZ_FIXTURES"]); state = Path(os.environ["FAKE_AZ_STATE"])
with open(state / "az.log", "a") as f: f.write(line + "\n")
def arg(name):
    return a[a.index(name) + 1] if name in a else ""
def out(obj): print(json.dumps(obj)); sys.exit(0)
def load(n): return json.loads((fx / n).read_text())
SUB = "00000000-0000-0000-0000-000000000001"; TEN = "00000000-0000-0000-0000-000000000004"
if a[:1] == ["version"]: out({"azure-cli": "2.67.0"})
if a[:2] == ["account", "show"]: out({"id": SUB, "tenantId": TEN, "user": {"name": "tester", "type": "user"}})
if a[:2] == ["account", "list"]: out([{"id": SUB, "name": "lab", "tenantId": TEN, "isDefault": True, "state": "Enabled"}])
if a[:2] == ["provider", "show"]: out({"namespace": arg("--namespace"), "registrationState": "Registered"})
if a[:2] == ["ad", "signed-in-user"]: print("00000000-0000-0000-0000-0000000000aa"); sys.exit(0)
if a[:3] == ["ad", "sp", "show"]: print("00000000-0000-0000-0000-0000000000bb"); sys.exit(0)
if a[:3] == ["role", "assignment", "list"]: out([{"roleDefinitionName": "Owner"}])
if a[:2] == ["group", "show"]: out({"name": arg("--name"), "location": "eastus"})
if a[:1] == ["rest"]:
    url = arg("--url")
    if "graph.microsoft.com" in url: out({"value": []})
    if "api.loganalytics.io" in url:
        body = json.loads(Path(arg("--body")[1:]).read_text())
        if body["query"].startswith("Usage"): out(load("usage.json"))
        out({"tables": [{"name": "PrimaryResult", "columns": [{"name": "Count", "type": "long"}], "rows": [[0]]}]})
    if "/onboardingStates" in url:
        out(load("onboardingStates.json") if "abstract-sentinel-lab-ws/" in url else {"value": []})
    for key, name in (("/alertRules", "alertRules.json"), ("/automationRules", "automationRules.json"),
                      ("/dataCollectionRules", "dataCollectionRules.json"), ("/dataCollectionEndpoints", "dataCollectionEndpoints.json"),
                      ("/contentPackages", "contentPackages.json")):
        if key in url: out(load(name))
    if "/workspaces?" in url: out(load("workspaces.json"))
    if "/workspaces/" in url: out([w for w in load("workspaces.json")["value"] if url.split("?")[0].endswith(w["name"])][0])
if a[:3] == ["deployment", "group", "show"]:
    if os.environ.get("FAKE_AZ_NO_PREVIOUS"): sys.stderr.write("ERROR: (DeploymentNotFound)\n"); sys.exit(3)
    out(load("deployment.json"))
if a[:3] in (["deployment", "group", "what-if"], ["deployment", "group", "create"]):
    seen = {}
    for i, x in enumerate(a):
        if x == "--parameters":
            doc = json.loads(Path(a[i + 1][1:]).read_text())["parameters"]
            for k, v in doc.items():
                seen[k] = "(secure, present)" if k in ("abstractApiKey",) else v["value"]
    with open(state / (a[2] + ".json"), "a") as f: f.write(json.dumps(seen) + "\n")
    if a[2] == "what-if": out({"status": "Succeeded", "changes": [{"changeType": "Modify", "resourceId": "/x"}, {"changeType": "NoChange", "resourceId": "/y"}]})
    n = len((state / "create.json").read_text().splitlines())
    if os.environ.get("FAKE_AZ_FAIL_FIRST_CREATE") and n == 1:
        sys.stderr.write("ERROR: InvalidOutputTable: Table for output stream 'Microsoft-ASimDnsActivityLogs' is not available\n"); sys.exit(1)
    out(load("deployment.json"))
sys.stderr.write("fake az: unhandled " + line + "\n"); sys.exit(2)
'''


@pytest.fixture
def fake(tmp_path):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    az = bin_ / "az"
    az.write_text(FAKE_AZ)
    az.chmod(az.stat().st_mode | stat.S_IEXEC)
    state = tmp_path / "state"
    state.mkdir()
    env = dict(os.environ, PATH=f"{bin_}{os.pathsep}{os.environ.get('PATH', '')}", FAKE_AZ_FIXTURES=str(FIXTURES),
               FAKE_AZ_STATE=str(state), RESULT=str(tmp_path / "result.json"))
    env.pop("ABSTRACT_API_KEY", None)
    return {"env": env, "state": state, "tmp": tmp_path}


def q(path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def ps(fake, body: str, timeout: int = 300):
    """Dot-source the script without running it, run body, and return what body wrote to $env:RESULT."""
    need_pwsh()
    code = f"$ErrorActionPreference = 'Stop'\n. {q(SCRIPT)} -NoRun\n{body}\n"
    r = subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", code], capture_output=True, text=True,
                       env=fake["env"], timeout=timeout)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.loads(Path(fake["env"]["RESULT"]).read_text())


def save(expr: str) -> str:
    return f"[IO.File]::WriteAllText($env:RESULT, (ConvertTo-Json -InputObject ({expr}) -Depth 20))"


def test_script_parses_with_no_errors(fake):
    need_pwsh()
    code = ("$t = $null; $e = $null; [void][System.Management.Automation.Language.Parser]::ParseFile("
            f"{q(SCRIPT)}, [ref]$t, [ref]$e); $e | ForEach-Object {{ Write-Output $_.ToString() }}; exit $e.Count")
    r = subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_parameters_are_read_from_the_template(fake):
    got = ps(fake, save(f"@(Get-TemplateParameter -TemplatePath {q(TEMPLATE / 'azuredeploy.json')} | "
                        "ForEach-Object { @{ n = $_.Name; t = $_.Type; g = $_.Group; s = $_.Secure; e = $_.DefaultIsExpression; d = $_.Description.Length } })"))
    assert [p["n"] for p in got] == list(ARM["parameters"])
    assert all(p["g"] != "Other" and p["d"] > 0 for p in got)
    assert {p["n"] for p in got if p["s"]} == {"abstractApiKey", "abstractClientSecret"}
    assert {p["n"] for p in got if p["e"]} == {"location"}


def test_enabled_rules_are_carried_over_from_the_workspace(fake):
    got = ps(fake, f"""
$alert = (Get-Content -Raw {q(FIXTURES / 'alertRules.json')} | ConvertFrom-Json -AsHashtable)['value']
$auto = (Get-Content -Raw {q(FIXTURES / 'automationRules.json')} | ConvertFrom-Json -AsHashtable)['value']
$all = Get-RuleCarryOver -AlertRules $alert -AutomationRules $auto
$alert[1]['properties']['enabled'] = $false
$auto[0]['properties']['triggeringLogic']['isEnabled'] = $true
$some = Get-RuleCarryOver -AlertRules $alert -AutomationRules $auto
$none = Get-RuleCarryOver -AlertRules @() -AutomationRules @()
{save("@{ all = $all; some = $some; none = $none }")}""")
    assert got["all"]["AnalyticsFound"] and got["all"]["AutomationFound"]
    assert sorted(got["all"]["EnabledAnalyticsRules"]) == sorted(r["id"] for r in data("analytics-rules"))
    assert got["all"]["EnableAutomationRules"] is False
    assert "high-or-critical" not in got["some"]["EnabledAnalyticsRules"] and len(got["some"]["EnabledAnalyticsRules"]) == 5
    assert got["some"]["EnableAutomationRules"] is True and "1 of 3" in got["some"]["Note"]
    assert got["none"]["AnalyticsFound"] is False and got["none"]["EnabledAnalyticsRules"] in ([], None)


LAB_CONTEXT = f"""
$dep = Get-Content -Raw {q(FIXTURES / 'deployment.json')} | ConvertFrom-Json -AsHashtable
$lanes = @(Get-LaneCatalog -Folder {q(TEMPLATE)})
$params = @(Get-TemplateParameter -TemplatePath {q(TEMPLATE / 'azuredeploy.json')})
$values = Get-PreviousValues -Deployment $dep
$usage = Get-UsageByTable -Rows @(ConvertTo-QueryRows (Get-Content -Raw {q(FIXTURES / 'usage.json')} | ConvertFrom-Json -AsHashtable))
$dcrs = (Get-Content -Raw {q(FIXTURES / 'dataCollectionRules.json')} | ConvertFrom-Json -AsHashtable)['value']
function Ctx($v) {{
    $e = @{{}}; foreach ($p in $params) {{ $e[$p.Name] = Get-EffectiveValue -Parameters $params -Values $v -Name $p.Name }}
    return @{{ Effective = $e; Usage = $usage; Lanes = $lanes; AsimRouteCount = (Get-AsimRouteCount -Folder {q(TEMPLATE)}); DataCollectionRules = $dcrs }}
}}
"""


def test_effective_values_keep_lists_as_lists(fake):
    got = ps(fake, LAB_CONTEXT + """
$v = @{ laneFamilies = @(); nativeVendors = @('okta') }
$e = (Ctx $v).Effective
""" + save("@{ empty = ($e['laneFamilies'] -is [array]); emptyCount = @($e['laneFamilies']).Count; one = ($e['nativeVendors'] -is [array]); lake = ($e['lakeCategories'] -is [array]); lakeCount = @($e['lakeCategories']).Count; estimate = (Get-DataflowEstimate -Effective $e -Lanes $lanes).Main }"))
    assert got == {"empty": True, "emptyCount": 0, "one": True, "lake": True, "lakeCount": 0, "estimate": 2}


def test_dataflow_estimate_matches_the_lab_deployment(fake):
    got = ps(fake, LAB_CONTEXT + save("Get-DataflowEstimate -Effective (Ctx $values).Effective -Lanes $lanes"))
    outputs = json.loads((FIXTURES / "deployment.json").read_text())["properties"]["outputs"]
    assert got["Main"] == outputs["dataFlowCount"]["value"] == 13
    assert got["Families"] == {r["family"]: r["dataFlowCount"] for r in outputs["laneDataCollectionRules"]["value"]}


def test_recommendations_on_the_lab(fake):
    got = ps(fake, LAB_CONTEXT + """
$asIs = @(Get-Recommendation -Context (Ctx $values))
$bare = $values.Clone(); $bare['laneFamilies'] = @(); $bare['enableAsim'] = $false; $bare['lakeTableName'] = ''
$fresh = @(Get-Recommendation -Context (Ctx $bare))
$big = $values.Clone(); $big['laneFamilies'] = @(); $big['nativeVendors'] = @('okta', 'crowdstrike-hosts', 'csl-cef', 'csl-acs', 'syslog', 'aws-cloudtrail', 'asim-alert', 'asim-dhcp', 'asim-user-management')
$c = Ctx $big; $c.AsimRouteCount = 12   # 1 catch-all + 12 ASIM + 1 lake + 9 lanes: over 20
$over = @(Get-Recommendation -Context $c)
""" + save("@{ asIs = @($asIs | ForEach-Object { $_.Id }); fresh = $fresh; over = $over }"))
    assert got["asIs"] == []            # the lab already follows every recommendation
    fresh = {r["Id"]: r for r in got["fresh"]}
    assert set(fresh) == {"lane-families-for-filled-tables", "asim-on", "lake-for-network", "family-only-lane"}
    fam = fresh["lane-families-for-filled-tables"]
    assert fam["Set"]["laneFamilies"] == ["csl", "syslog", "windows", "cloud", "endpoint", "saas"]
    assert None not in fresh["family-only-lane"]["Set"]["laneFamilies"]
    assert "CommonSecurityLog" in fam["Reason"] and "instead of, not as well as" in fam["Reason"] and "{" not in fam["Reason"]
    assert fresh["asim-on"]["Set"] == {"enableAsim": True, "excludeAsimFromAbstractTable": True}
    assert fresh["lake-for-network"]["Set"] == {"lakeTableName": "AbstractLake_CL", "lakeCategories": ["network"]}
    over = {r["Id"]: r for r in got["over"]}
    assert over["dataflow-limit"]["Warning"] is True and "23 dataflows on abstract-dcr" in over["dataflow-limit"]["Reason"]


def test_store_once_is_recommended_for_vendor_lanes_without_asim(fake):
    """Store-once keeps a main-rule lane's events out of AbstractEventLogs_CL with no ASIM route (main.bicep excludeLane),
    so it is recommended there too; a lane on its family's rule is stored once already, and so it is not."""
    got = ps(fake, LAB_CONTEXT + """
$v = $values.Clone(); $v['enableAsim'] = $false; $v['excludeAsimFromAbstractTable'] = $false; $v['laneFamilies'] = @()
$v['nativeVendors'] = @('csl-cef')
$main = @(Get-Recommendation -Context (Ctx $v) | ForEach-Object { $_.Id })
$f = $v.Clone(); $f['laneFamilies'] = @('csl')
$fam = @(Get-Recommendation -Context (Ctx $f) | ForEach-Object { $_.Id })
$o = $v.Clone(); $o['excludeNativeVendorsFromAsim'] = $false
$off = @(Get-Recommendation -Context (Ctx $o) | ForEach-Object { $_.Id })
$s = $v.Clone(); $s['excludeAsimFromAbstractTable'] = $true
$on = @(Get-Recommendation -Context (Ctx $s) | ForEach-Object { $_.Id })
""" + save("@{ main = $main; fam = $fam; off = $off; on = $on }"))
    assert "store-once" in got["main"]
    assert "store-once" not in got["fam"]
    assert "store-once" not in got["off"]
    assert "store-once" not in got["on"]


def test_a_family_rule_name_taken_by_another_tool_is_refused(fake, tmp_path):
    dcrs = json.loads((FIXTURES / "dataCollectionRules.json").read_text())
    for r in dcrs["value"]:
        if r["name"] == "abstract-dcr-csl":
            r["tags"] = {"owner": "someone-else"}
    (tmp_path / "dcrs.json").write_text(json.dumps(dcrs))
    got = ps(fake, LAB_CONTEXT + f"""
$taken = (Get-Content -Raw {q(tmp_path / 'dcrs.json')} | ConvertFrom-Json -AsHashtable)['value']
$e = (Ctx $values).Effective
$planned = @(Get-PlannedFamilyRules -Effective $e -Lanes $lanes)
$ok = @(Get-FamilyRuleConflict -Planned $planned -ExistingRules $dcrs)
$bad = @(Get-FamilyRuleConflict -Planned $planned -ExistingRules $taken)
""" + save("@{ planned = @($planned | ForEach-Object { $_.Name }); ok = $ok; bad = $bad }"))
    assert got["planned"] == [f"abstract-dcr-{f}" for f in ("csl", "syslog", "windows", "cloud", "endpoint", "saas")]
    assert got["ok"] == []
    assert [(c["Name"], c["Family"], c["Tags"]) for c in got["bad"]] == [("abstract-dcr-csl", "csl", "owner=someone-else")]


def test_answers_round_trip_and_refusals(fake, tmp_path):
    out = tmp_path / "answers.json"
    got = ps(fake, LAB_CONTEXT + f"""
$state = @{{ Values = @{{ enabledAnalyticsRules = @('finding'); laneFamilies = @(); nativeVendors = @('okta'); abstractApiKey = 'SECRET-VALUE-123'; workspaceRetentionDays = 30 }}
    Level = 'Standard'; SubscriptionId = 's'; ResourceGroup = 'rg'; Location = 'eastus'; CreateResourceGroup = $false; RegisterProviders = $false
    CarryOverAnalyticsRules = $false; CarryOverAutomationRules = $true; App = @{{ mode = 'none' }}; Verify = $true; Connect = $null }}
Write-JsonFile -Path {q(out)} -Value (New-AnswersObject -State $state -Parameters $params)
$back = Read-AnswersFile -Path {q(out)} -Parameters $params
$refusals = @()
foreach ($bad in @(@{{ abstractApiKey = 'k' }}, @{{ notAParameter = 1 }}, @{{ enableAsim = 'yes' }}, @{{ customTablePlan = 'Premium' }})) {{
    $doc = @{{ answersVersion = 1; parameters = $bad }}
    Write-JsonFile -Path {q(tmp_path / 'bad.json')} -Value $doc
    try {{ Read-AnswersFile -Path {q(tmp_path / 'bad.json')} -Parameters $params | Out-Null; $refusals += 'accepted' }}
    catch {{ $refusals += ('' + $script:StopCode + ' ' + $_.Exception.Message) }}
}}
""" + save("@{ back = $back['parameters']; refusals = $refusals }"))
    raw = json.loads(out.read_text())
    assert raw["parameters"]["enabledAnalyticsRules"] == ["finding"]   # a one-item list stays a list
    assert raw["parameters"]["laneFamilies"] == []                      # an empty list stays a list
    assert "abstractApiKey" not in raw["parameters"] and "SECRET-VALUE-123" not in out.read_text()
    assert raw["carryOverAutomationRules"] is True and raw["level"] == "Standard"
    assert got["back"]["nativeVendors"] == ["okta"] and got["back"]["workspaceRetentionDays"] == 30
    assert [r.split(" ")[0] for r in got["refusals"]] == ["2", "2", "2", "2"]
    assert "secure parameter" in got["refusals"][0] and "not a parameter" in got["refusals"][1]


def test_settings_from_the_lab_outputs(fake):
    got = ps(fake, LAB_CONTEXT + f"""
$ctx = @{{ TenantId = 't'; SubscriptionId = 's'; ResourceGroup = 'rg'; ClientId = 'c'; ClientSecretUri = 'https://kv.vault.azure.net/secrets/x/1';
    WorkspaceId = 'w'; GeneratedAt = '2026-12-01T00:00:00Z'; Template = (Get-TemplateInfo -Folder {q(TEMPLATE)}) }}
$s = Get-SettingsObject -Outputs $dep['properties']['outputs'] -Effective (Ctx $values).Effective -Context $ctx
$md = Get-SummaryText -Settings $s -Checks @([pscustomobject]@{{ Check = 'DCRLogErrors'; Status = 'pass'; Reason = 'none' }}) -Files @('a')
""" + save("@{ s = $s; md = $md }"))
    s = got["s"]
    dest = json.loads((FIXTURES / "deployment.json").read_text())["properties"]["outputs"]["abstractDestination"]["value"]
    assert s["tenantId"] == dest["tenant_id"] and s["dataCollectionEndpointUrl"] == dest["data_collection_endpoint"]
    assert s["mainRule"] == {"name": "abstract-dcr", "immutableId": dest["data_collection_rule_id"],
                             "streamName": "Custom-AbstractEventLogs_CL", "dataFlowCount": 13}
    assert [r["family"] for r in s["laneFamilyRules"]] == ["csl", "syslog", "windows", "cloud", "endpoint", "saas"]
    assert all(r["immutableId"].startswith("dcr-") and r["name"] == "abstract-dcr-" + r["family"] for r in s["laneFamilyRules"])
    assert s["template"]["contentVersion"] == "4.2.1" and s["template"]["templateHash"] == ARM["metadata"]["_generator"]["templateHash"]
    assert s["workspace"]["resourceId"].endswith("/abstract-sentinel-lab-ws")
    assert not {"clientSecret", "client_secret", "abstractApiKey"} & set(s)
    assert "abstract-dcr-endpoint" in got["md"] and "DCRLogErrors: pass" in got["md"]


def test_invalid_output_table_is_retried_once(fake, tmp_path):
    fake["env"]["FAKE_AZ_FAIL_FIRST_CREATE"] = "1"
    params = tmp_path / "p.json"
    params.write_text(json.dumps({"parameters": {"enableAsim": {"value": True}}}))
    got = ps(fake, f"""
$script:RetryWaitSeconds = 0
$state = @{{ ResourceGroup = 'rg'; SubscriptionId = 's'; TemplatePath = 'azuredeploy.json'; ParametersFile = {q(params)}; OutputFolder = {q(tmp_path)} }}
$d = Invoke-TemplateDeployment -State $state -Secure @{{}}
""" + save("$d['properties']['provisioningState']"))
    assert got == "Succeeded"
    assert len((fake["state"] / "create.json").read_text().splitlines()) == 2


ANSWERS = {
    "answersVersion": 1, "level": "Quick", "subscriptionId": "00000000-0000-0000-0000-000000000001",
    "resourceGroup": "abstract-sentinel-rg", "location": "eastus",
    "parameters": {"createWorkspace": False, "workspaceName": "abstract-sentinel-lab-ws", "keyVaultMode": "Existing", "keyVaultName": "kv-test"},
    "app": {"mode": "existing", "clientId": "00000000-0000-0000-0000-0000000000cc"},
    "verify": False,
}


def run_installer(fake, *args, answers=ANSWERS):
    need_pwsh()
    path = fake["tmp"] / "in-answers.json"
    path.write_text(json.dumps(answers))
    out = fake["tmp"] / "out"
    cmd = ["pwsh", "-NoProfile", "-NonInteractive", "-File", str(SCRIPT), "-AnswersFile", str(path), "-NonInteractive",
           "-OutputFolder", str(out), *args]
    r = subprocess.run(cmd, capture_output=True, text=True, env=fake["env"], timeout=600)
    return r, out


def test_a_non_interactive_run_deploys_keeps_the_rules_and_records(fake):
    fake["env"]["ABSTRACT_API_KEY"] = API_KEY
    r, out = run_installer(fake, "-Yes")
    assert r.returncode == 0, r.stdout + r.stderr
    created = json.loads((fake["state"] / "create.json").read_text().splitlines()[-1])
    # the six rules enabled in the workspace now are kept, though the answers file never names them
    assert sorted(created["enabledAnalyticsRules"]) == sorted(r["id"] for r in data("analytics-rules"))
    assert created["enableAutomationRules"] is False
    assert created["laneFamilies"] == ["csl", "syslog", "windows", "cloud", "endpoint", "saas"]   # from the previous deployment
    assert created["principalId"] == "00000000-0000-0000-0000-0000000000bb"
    assert created["abstractApiKey"] == "(secure, present)" and created["keyVaultMode"] == "Existing"
    names = sorted(p.name for p in out.iterdir())
    assert names == ["abstract-sentinel-answers.json", "abstract-sentinel-parameters.json", "abstract-sentinel-settings.json",
                     "abstract-sentinel-summary.md"]                    # the private secure-parameter folder is gone
    settings = json.loads((out / "abstract-sentinel-settings.json").read_text())
    assert settings["clientId"] == "00000000-0000-0000-0000-0000000000cc" and len(settings["laneFamilyRules"]) == 6
    answers = json.loads((out / "abstract-sentinel-answers.json").read_text())
    assert answers["carryOverAnalyticsRules"] is True and "enabledAnalyticsRules" not in answers["parameters"]
    everything = r.stdout + r.stderr + (fake["state"] / "az.log").read_text() + "".join(p.read_text() for p in out.iterdir())
    assert API_KEY not in everything


def test_a_non_interactive_run_without_yes_stops_at_the_preview(fake):
    fake["env"]["ABSTRACT_API_KEY"] = API_KEY
    r, out = run_installer(fake)
    assert r.returncode == 5, r.stdout + r.stderr
    assert not (fake["state"] / "create.json").exists()
    assert (out / "abstract-sentinel-answers.json").is_file()


def test_a_non_interactive_run_without_the_api_key_stops_before_azure_changes(fake):
    r, _ = run_installer(fake, "-Yes")
    assert r.returncode == 2, r.stdout + r.stderr
    assert "ABSTRACT_API_KEY" in r.stdout
    assert not (fake["state"] / "what-if.json").exists()


# --- the README and the setup guide ---------------------------------------------------------------------------------

def test_readme_and_setup_guide_carry_the_guided_installer_section():
    readme = (TEMPLATE / "README.md").read_text()
    assert readme.index("## Deploy") < readme.index("## Guided installer") < readme.index("## Prerequisites")
    guide = (ROOT / "docs" / "public" / "azure" / "GUIDE.md").read_text()
    for page in (readme, guide):
        section = page[page.index("## Guided installer"):]
        from tools.templates import links, model as tmodel
        t = tmodel.load_template(TEMPLATE)
        assert f"cd {links.home_repo(t).split('/')[1]}/{links.home_path(t, 'scripts')}" in section
        assert "./Install-AbstractSentinel.ps1 -AnswersFile <output-folder>/abstract-sentinel-answers.json -NonInteractive -Yes" in section
    assert "For [Abstract Security for Microsoft Sentinel: one-deploy solution]" in guide


def test_only_the_sentinel_solution_offers_a_guided_installer():
    from tools.templates.model import load_all
    assert [t.id for t in load_all(ROOT / "templates") if t.raw.get("guided_installer")] == [TEMPLATE.name]


def test_a_guided_installer_that_is_not_there_is_refused(tree):
    from tools.templates import guide_page
    from tools.templates.model import load_template
    t = load_template(tree / "azure" / "azure-source-fixture-hub")
    t.raw["guided_installer"] = {"script": "scripts/Missing.ps1", "text": "Runs it step by step.", "replay": "-Yes"}
    with pytest.raises(ValueError, match="scripts/Missing.ps1"):
        guide_page.installer_block(t)
    (t.path / "scripts").mkdir(exist_ok=True)
    (t.path / "scripts" / "Missing.ps1").write_text("Write-Output 1\n")
    assert "./Missing.ps1 -Yes" in guide_page.installer_block(t)
