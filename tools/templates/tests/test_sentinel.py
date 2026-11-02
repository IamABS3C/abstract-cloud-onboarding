import json
import shutil
from pathlib import Path

import pytest

from tools.templates import generate, params, sentinel
from tools.templates.model import load_template

HERE = Path(__file__).parent
FIX = HERE / "fixtures" / "sentinel"
REPO = HERE.parents[2]
BASELINE = REPO / "internal" / "migration" / "sentinel-generated-baseline"
OUTPUTS = ["sentinel-destination.schema.json", "sentinel-asim-routes.generated.json",
           "all_fields.json", "all_fields.transform.kql"]


def test_regenerates_committed_outputs_byte_identical():
    got = sentinel.expected_files(REPO / "templates" / "azure" / "_modules" / "sentinel")
    assert sorted(got) == sorted(OUTPUTS)
    for name in OUTPUTS:
        assert got[name] == (BASELINE / name).read_text(encoding="utf-8"), name


def test_fixture_outputs_match_the_old_scripts():
    got = sentinel.expected_files(FIX)
    for name in OUTPUTS:
        assert got[name] == (FIX / name).read_text(encoding="utf-8"), name


def test_schema_derivation_rules():
    schema = json.loads(sentinel.expected_files(FIX)["sentinel-destination.schema.json"])
    cols = {c["name"]: c["type"] for c in schema["tableColumns"]}
    assert cols["TimeGenerated"] == "datetime"
    assert cols["action"] == "string" and cols["severity_score"] == "real"
    assert cols["cloud"] == "dynamic" and cols["ext"] == "dynamic"      # nested paths collapse to the root
    assert "cloud_account_id" not in cols
    assert "acs_type" in cols and "id" not in cols and "type" not in cols  # reserved keys renamed
    assert schema["transformKql"].startswith("source\n| extend TimeGenerated = case(")
    assert "project-away ['id'], ['type']" in schema["transformKql"]
    assert sentinel.expected_files(FIX)["all_fields.transform.kql"] == sentinel.TIME_KQL


def test_one_route_per_kql_sorted_by_stem():
    doc = json.loads(sentinel.expected_files(FIX)["sentinel-asim-routes.generated.json"])
    assert [r["name"] for r in doc["routes"]] == ["Authentication", "Dns"]
    assert [r["source"] for r in doc["routes"]] == ["Authentication.kql", "Dns.kql"]
    assert doc["routes"][1]["outputStream"] == "Microsoft-ASimDnsActivityLogs"
    assert not doc["routes"][1]["transformKql"].startswith("//")


def _mod(tmp_path) -> Path:
    d = tmp_path / "mod"
    shutil.copytree(FIX, d)
    return d


def test_unsupported_kql_function_is_refused(tmp_path):
    d = _mod(tmp_path)
    (d / "asim" / "Dns.kql").write_text("// ASIM schema: Dns\n// outputStream: Microsoft-ASimDnsActivityLogs\n"
                                        "source\n| extend a = bag_pack('k', 1)\n")
    with pytest.raises(ValueError, match="not supported in Azure Monitor"):
        sentinel.expected_files(d)


def test_kql_without_headers_or_source_is_refused(tmp_path):
    d = _mod(tmp_path)
    (d / "asim" / "Dns.kql").write_text("source\n| where true\n")
    with pytest.raises(ValueError, match="ASIM schema"):
        sentinel.expected_files(d)
    (d / "asim" / "Dns.kql").write_text("// ASIM schema: Dns\n// outputStream: Microsoft-ASimDnsActivityLogs\nfoo\n")
    with pytest.raises(ValueError, match="start from `source`"):
        sentinel.expected_files(d)


def _sentinel_repo(tmp_path) -> Path:
    root = tmp_path / "templates"
    (root / "azure" / "_modules").mkdir(parents=True)
    shutil.copytree(FIX, root / "azure" / "_modules" / "sentinel")
    return root


def test_generate_writes_and_checks_the_sentinel_outputs(tmp_path):
    root = _sentinel_repo(tmp_path)
    # the fixture carries the outputs; remove them to start from a clean module
    for n in OUTPUTS:
        (root / "azure" / "_modules" / "sentinel" / n).unlink()
    stale = generate.run(root, check=True)
    assert sorted(stale) == sorted(f"templates/azure/_modules/sentinel/{n}" for n in OUTPUTS)
    generate.run(root, check=False)
    assert generate.run(root, check=True) == []
    out = root / "azure" / "_modules" / "sentinel" / "all_fields.json"
    out.write_text(out.read_text() + " ")
    assert generate.run(root, check=True) == ["templates/azure/_modules/sentinel/all_fields.json"]


def _asim_template(tree, values):
    folder = tree / "azure" / "azure-source-fixture-hub"
    form = json.loads((folder / "createUiDefinition.json").read_text())
    form["parameters"]["basics"].append({"name": "asimSchemas", "type": "Microsoft.Common.DropDown",
                                         "constraints": {"allowedValues": [{"label": v, "value": v} for v in values]}})
    (folder / "createUiDefinition.json").write_text(json.dumps(form))
    shutil.copytree(FIX, tree / "azure" / "_modules" / "sentinel")
    return load_template(folder), json.loads((folder / "azuredeploy.json").read_text())


def test_form_asim_list_must_match_the_kql_stems(tree):
    t, arm = _asim_template(tree, ["Authentication", "Dns"])
    assert params.check(t, arm=arm) == []


def test_form_offering_a_missing_stem_and_omitting_a_present_one(tree):
    t, arm = _asim_template(tree, ["Authentication", "Bogus"])
    out = params.check(t, arm=arm)
    assert any("asimSchemas offers Bogus, which has no _modules/sentinel/asim/Bogus.kql" in p for p in out)
    assert any("Dns" in p and "asimSchemas" in p and "does not offer" in p for p in out)


def _asim_default(tree, default):
    t, arm = _asim_template(tree, ["Authentication", "Dns"])
    form = t.path / "createUiDefinition.json"
    doc = json.loads(form.read_text())
    next(e for e in doc["parameters"]["basics"] if e["name"] == "asimSchemas")["defaultValue"] = default
    form.write_text(json.dumps(doc))
    return t, arm


def test_form_default_naming_a_stem_that_is_not_offered_is_reported(tree):
    t, arm = _asim_default(tree, ["Authentication", "Bogus"])
    out = params.check(t, arm=arm)
    assert any("asimSchemas defaultValue includes Bogus" in p for p in out)
    assert not any("Authentication" in p for p in out)


def test_form_default_made_only_of_offered_stems_is_clean(tree):
    t, arm = _asim_default(tree, ["Authentication", "Dns"])
    assert params.check(t, arm=arm) == []


def test_column_typo_is_reported_with_kql_and_table(tmp_path):
    d = _mod(tmp_path)
    assert sentinel.column_problems(d) == []
    kql = d / "asim" / "Dns.kql"
    kql.write_text(kql.read_text().replace("DnsQuery =", "NotAColumn ="))
    assert sentinel.column_problems(d) == ["Dns.kql: column NotAColumn is not a column of ASimDnsActivityLogs"]


def test_lint_reports_sentinel_columns_under_the_modules_label(tmp_path):
    from tools.templates import lint
    root = _sentinel_repo(tmp_path)
    assert [f for f in lint.run(root) if f.check == "sentinel-columns"] == []
    kql = root / "azure" / "_modules" / "sentinel" / "asim" / "Dns.kql"
    kql.write_text(kql.read_text().replace("DnsQuery =", "NotAColumn ="))
    hits = [f for f in lint.run(root) if f.check == "sentinel-columns"]
    assert len(hits) == 1 and hits[0].template == "azure/_modules"
    assert "Dns.kql" in hits[0].output and "NotAColumn" in hits[0].output and "ASimDnsActivityLogs" in hits[0].output


def test_real_mappings_match_the_table_definitions():
    mod = REPO / "templates" / "azure" / "_modules" / "sentinel"
    assert sentinel.column_problems(mod) == []
    tables = sorted((mod / "asim" / "tables").glob("*.json"))
    assert len(tables) == 9
    for t in tables:
        doc = json.loads(t.read_text(encoding="utf-8"))
        assert doc["columns"] and all("name" in c for c in doc["columns"]), t.name
    have = {t.stem for t in tables}
    for route in json.loads(sentinel.routes_file(mod))["routes"]:
        assert route["table"] in have, route["name"]


def test_asim_element_without_allowed_values_offers_nothing(tree):
    t, arm = _asim_template(tree, ["Authentication", "Dns"])
    form = t.path / "createUiDefinition.json"
    doc = json.loads(form.read_text())
    next(e for e in doc["parameters"]["basics"] if e["name"] == "asimSchemas").pop("constraints")
    form.write_text(json.dumps(doc))
    out = params.asim_problems(t)
    assert len(out) == len(sentinel.asim_stems(t.path.parent / "_modules" / "sentinel")) == 2
    assert all("does not offer" in p for p in out)


# --- the column gate reads the project block by KQL structure, not by indentation (B5) ---

REAL_MOD = REPO / "templates" / "azure" / "_modules" / "sentinel"
# Columns per mapping, counted independently (a looser assignment regex over the one-per-line
# layout) by the final review: a parser that silently under-reads also reports "0 problems".
REAL_COUNTS = {"AuditEvent": 29, "Authentication": 32, "Dns": 34, "FileEvent": 35, "NetworkSession": 42,
               "ProcessEvent": 31, "RegistryEvent": 27, "WebSession": 36}


def _real_mod(tmp_path) -> Path:
    d = tmp_path / "sentinel"
    shutil.copytree(REAL_MOD, d)
    return d


def _edit_dns(d, old, new):
    kql = d / "asim" / "Dns.kql"
    text = kql.read_text()
    assert old in text
    kql.write_text(text.replace(old, new, 1))


def test_the_parser_reads_every_projected_column_of_the_real_mappings():
    got = {p.stem: sentinel.projected_columns(p.read_text(encoding="utf-8")) for p in sorted((REAL_MOD / "asim").glob("*.kql"))}
    assert {k: len(v) for k, v in got.items()} == REAL_COUNTS
    assert sentinel.column_problems(REAL_MOD) == []


@pytest.mark.parametrize("indent", ["  ", "\t", "        ", ""])
def test_a_bad_column_is_caught_whatever_the_indentation(tmp_path, indent):
    d = _real_mod(tmp_path)
    _edit_dns(d, "\n    DnsQuery = ", f"\n{indent}BogusColumnA = ")
    assert sentinel.column_problems(d) == ["Dns.kql: column BogusColumnA is not a column of ASimDnsActivityLogs"]


def test_a_bad_column_sharing_a_line_with_another_is_caught(tmp_path):
    d = _real_mod(tmp_path)
    _edit_dns(d, "    EventType = 'Query',", "    EventType = 'Query', BogusColumnB = 'x',")
    assert sentinel.column_problems(d) == ["Dns.kql: column BogusColumnB is not a column of ASimDnsActivityLogs"]


def test_a_project_written_on_one_line_is_read(tmp_path):
    d = _real_mod(tmp_path)
    kql = d / "asim" / "Dns.kql"
    head, block = kql.read_text().split("| project\n", 1)
    one_line = ", ".join(line.strip().rstrip(",") for line in block.splitlines() if line.strip())
    kql.write_text(head + "| project " + one_line.replace("DnsQuery =", "BogusColumnC =") + "\n")
    assert sentinel.column_problems(d) == ["Dns.kql: column BogusColumnC is not a column of ASimDnsActivityLogs"]


def test_a_preceding_project_away_or_rename_does_not_stand_in_for_the_project_block(tmp_path):
    d = _real_mod(tmp_path)
    _edit_dns(d, "| project\n", "| project-rename\n    NotAnOutputColumn = _sev\n| project-away\n    _rcode\n| project\n")
    assert sentinel.column_problems(d) == []
    _edit_dns(d, "\n    DnsQuery = ", "\n    BogusColumnD = ")
    assert sentinel.column_problems(d) == ["Dns.kql: column BogusColumnD is not a column of ASimDnsActivityLogs"]


def test_pipes_commas_and_equals_inside_strings_and_calls_do_not_split_columns(tmp_path):
    d = _real_mod(tmp_path)
    _edit_dns(d, "    EventType = 'Query',",
              "    EventType = iif(_rcode == 'a|b, c = d', 'Query', \"x, Y = z | w\"), // trailing, Bogus = 1\n")
    assert sentinel.column_problems(d) == []


def test_a_project_item_the_parser_cannot_read_is_a_problem_not_a_skip(tmp_path):
    d = _real_mod(tmp_path)
    _edit_dns(d, "    DnsQuery = tostring(dns.question.name),", "    tostring(dns.question.name),")
    problems = sentinel.column_problems(d)
    assert len(problems) == 1 and problems[0].startswith("Dns.kql: cannot read project item"), problems


def test_a_mapping_with_no_project_block_is_a_problem(tmp_path):
    d = _real_mod(tmp_path)
    _edit_dns(d, "| project\n", "| project-away _x\n| extend\n")
    assert sentinel.column_problems(d) == ["Dns.kql: no top-level `| project` block to check"]


def test_selection_flag_mirrors_each_route_filter():
    # The catch-all exclusion is generated from each route's own steps before `| project`, never restated by hand.
    doc = json.loads(sentinel.expected_files(REPO / "templates" / "azure" / "_modules" / "sentinel")["sentinel-asim-routes.generated.json"])
    for r in doc["routes"]:
        flag = f"_sel_{r['name']}"
        assert r["selectedFlag"] == flag
        assert "| project" not in r["selectionKql"]
        assert r["selectionKql"].splitlines()[-1].startswith(f"| extend {flag} = ")
        before = r["transformKql"].split("\n| project", 1)[0]
        last = r["selectionKql"].splitlines()[-1]
        for step in before.split("\n"):
            if step.startswith("| where "):
                cond = step[len("| where "):]
                for t in sorted(r["tempColumns"], key=len, reverse=True):
                    cond = __import__("re").sub(r"(?<![\w'])_" + t[len(flag) + 1:] + r"\b", t, cond)
                assert "(" + cond + ")" in last, (r["name"], cond)
        assert all(t.startswith(flag + "_") for t in r["tempColumns"])
        # no un-renamed temporary column survives in the selection
        for t in r["tempColumns"]:
            assert f" _{t[len(flag) + 1:]} " not in r["selectionKql"].replace("(", " ").replace(")", " ").replace(",", " ")


def test_selection_renames_only_temporary_columns():
    kql = "source\n| extend _category = tolower(tostring(event.category))\n| where _category has 'dns' and isnotempty(user_name)\n| project TimeGenerated = now()"
    sel, flag, temps = sentinel.selection_kql("Dns", kql)
    assert flag == "_sel_Dns" and temps == ["_sel_Dns_category"]
    assert sel == ("| extend _sel_Dns_category = tolower(tostring(event.category))\n"
                   "| extend _sel_Dns = (_sel_Dns_category has 'dns' and isnotempty(user_name))")


def test_selection_refuses_steps_it_cannot_mirror():
    with pytest.raises(ValueError, match="unexpected step"):
        sentinel.selection_kql("Dns", "source\n| summarize count() by x\n| project y = 1")
