// Node tests for the client helpers the views use: the discovery kit's tables.csv, stored choices, and the drift check.
import test from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "../../..");
const require = createRequire(import.meta.url);

// PB_DATA ({catalog, lanes} as JSON, written by test_sentinel_playbook_node.py) spares node a Python run; by hand, without it,
// the data comes from the repo's venv.
const data = JSON.parse(
  process.env.PB_DATA
    ? readFileSync(process.env.PB_DATA, "utf8")
    : execFileSync("bash", ["scripts/venv-python.sh", "-c",
    "import json; from tools.sentinel_playbook.catalog import catalog_json; from tools.sentinel_playbook.views import load_lanes; " +
    "print(json.dumps({'catalog': catalog_json(), 'lanes': load_lanes()}))"],
    { cwd: ROOT, encoding: "utf8" }),
);
globalThis.CATALOG = data.catalog;
globalThis.LANES = data.lanes;
const PB = require("../app.js");
const byId = Object.fromEntries(data.catalog.map((s) => [s.id, s]));

test("parse_tables_csv_reads_the_kit_format", () => {
  // Every field quoted, "" as the escape, CRLF line ends, empty string for a null: Write-InventoryCsv's format.
  const text = readFileSync(path.join(HERE, "fixtures/tables.csv"), "utf8");
  const r = PB.parseTablesCsv(text);
  assert.equal(r.error, undefined);
  assert.equal(r.tables.length, 5);
  assert.deepEqual(r.tables[0], { TableName: "CommonSecurityLog", BillableGBPerDay: "140.0167" });
  assert.equal(r.tables[4].TableName, 'Contoso_"Quoted"_CL');
  assert.equal(r.tables[3].BillableGBPerDay, "");
  const rep = PB.loadReport({ tables: r.tables });
  assert.equal(rep.volumes.CommonSecurityLog, 140.0167);
  assert.equal(rep.volumes.OktaV2_CL, 2);
  assert.ok(rep.unknown.includes("SigninLogs") || rep.volumes.SigninLogs === undefined);
  assert.ok(rep.sources.includes("okta") && rep.sources.includes("aws-cloudtrail"));
});

test("parse_tables_csv_with_bom_lf_and_bad_input", () => {
  const r = PB.parseTablesCsv('﻿TableName,BillableGBPerDay\nSyslog,3\n\n');
  assert.deepEqual(r.tables, [{ TableName: "Syslog", BillableGBPerDay: "3" }]);
  assert.ok(PB.parseTablesCsv("a,b\n1,2").error, "a file without TableName is reported");
  assert.ok(PB.parseTablesCsv("").error);
  assert.ok(PB.parseTablesCsv(null).error);
});

test("stored_choices_resolve_by_table_not_index", () => {
  const ct = byId["aws-cloudtrail"];
  const lake = ct.options.findIndex((o) => o.table === "AbstractLake_CL");
  assert.ok(lake > 0, "CloudTrail keeps its lake option");
  const stored = PB.storeChoices({ "aws-cloudtrail": lake });
  assert.deepEqual(stored["aws-cloudtrail"], { table: "AbstractLake_CL", where: ct.options[lake].where });
  assert.deepEqual(PB.resolveChoices(stored), { "aws-cloudtrail": lake });
  // A stale source, a table the source no longer offers (Okta's lake option was dropped) and junk are ignored.
  assert.deepEqual(PB.resolveChoices({ nope: { table: "X" }, okta: { table: "AbstractLake_CL" }, "aws-cloudtrail": 7, zscaler: null }), {});
  // A plain table string is accepted.
  assert.equal(PB.resolveChoices({ okta: "OktaV2_CL" }).okta, byId.okta.options.findIndex((o) => o.table === "OktaV2_CL"));
});

test("windows_options_share_a_table_and_resolve_by_where", () => {
  const w = byId["windows-security-events"];
  assert.equal(w.options[0].table, w.options[1].table);
  const back = PB.resolveChoices(PB.storeChoices({ "windows-security-events": 1 }));
  assert.equal(back["windows-security-events"], 1);
});

test("default_choices_are_recommended_or_default_table", () => {
  const d = PB.defaultChoices();
  for (const s of data.catalog) {
    const rec = s.options.findIndex((o) => o.recommended);
    const def = s.options.findIndex((o) => o.table === s.default_table);
    const want = rec >= 0 ? rec : def >= 0 ? def : 0;
    assert.equal(d[s.id], want, s.id);
  }
  assert.ok(PB.planFromChoices(d).dataflows <= 20);
});

test("drift_check_reproduces_the_lab_dcr", () => {
  const dcr = JSON.parse(readFileSync(path.join(ROOT, "tools/sentinel-solution/lab/evidence/67-dcr-after-precedence.json"), "utf8"));
  const flows = dcr.dataFlows || dcr.properties.dataFlows;
  const full = {
    nativeVendors: Object.keys(data.lanes).sort(),
    asimSchemas: ["AuditEvent", "Authentication", "Dns", "FileEvent", "NetworkSession", "ProcessEvent", "RegistryEvent", "WebSession"],
    lakeCategories: ["network"],
    lakeTableName: "AbstractLake_CL",
  };
  const r = PB.driftCheck(flows, full);
  assert.deepEqual({ ok: r.ok, expected: r.expected, actual: r.actual, missing: r.missing, extra: r.extra },
    { ok: true, expected: 19, actual: 19, missing: [], extra: [] });
  // The whole `az ... show` object works too, and a missing lane is named.
  const less = PB.driftCheck(dcr, { ...full, nativeVendors: full.nativeVendors.filter((v) => v !== "okta") });
  assert.equal(less.ok, false);
  assert.deepEqual(less.extra, ["Custom-OktaV2_CL"]);
  const dup = PB.driftCheck(flows.filter((f) => f.outputStream !== "Microsoft-CommonSecurityLog"), full);
  assert.deepEqual(dup.missing, ["Microsoft-CommonSecurityLog", "Microsoft-CommonSecurityLog"]);
  assert.equal(PB.driftCheck("nonsense", full).ok, false);
});

test("drift_check_splits_lanes_by_family", () => {
  // A lane whose family is in laneFamilies leaves the main rule for its family's rule; a familyOnly lane is never on the
  // main rule; one option (cisco-umbrella) turns on several lanes.
  const plan = { nativeVendors: ["okta", "cisco-umbrella", "syslog"], laneFamilies: ["saas"], asimSchemas: [], lakeCategories: [] };
  const umbrella = Object.keys(data.lanes).filter((n) => data.lanes[n].option === "cisco-umbrella").map((n) => data.lanes[n].outputStream);
  assert.equal(umbrella.length, 3);
  assert.deepEqual(PB.expectedStreams(plan, "saas"), ["Custom-OktaV2_CL", ...umbrella].sort());
  assert.deepEqual(PB.expectedStreams(plan), ["Custom-AbstractEventLogs_CL", "Microsoft-Syslog"]);
  assert.equal(PB.countDataflows(plan), 2);
  // without the family, okta is back on the main rule and the Umbrella lanes (familyOnly) are on no rule this plan makes
  const plain = { ...plan, laneFamilies: [] };
  assert.deepEqual(PB.expectedStreams(plain), ["Custom-AbstractEventLogs_CL", "Custom-OktaV2_CL", "Microsoft-Syslog"]);
  const exp = PB.exportParameters(plan);
  assert.deepEqual(exp.file.parameters.laneFamilies, { value: ["saas"] });
  assert.equal(PB.exportParameters(plain).file.parameters.laneFamilies, undefined);
});

test("plan_from_parameters_round_trips_export", () => {
  const plan = PB.planFromChoices(PB.defaultChoices());
  const exp = PB.exportParameters(plan);
  assert.ok(exp.ok);
  const back = PB.planFromParameters(exp.file);
  assert.deepEqual(back.nativeVendors, plan.nativeVendors);
  assert.deepEqual(back.asimSchemas, plan.asimSchemas);
  assert.equal(PB.expectedStreams(back).length, plan.dataflows);
  assert.equal(PB.planFromParameters({}).nativeVendors.length, 0);
});

test("fixture_keeps_crlf", () => {
  const raw = readFileSync(path.join(HERE, "fixtures/tables.csv"), "utf8");
  assert.ok(raw.includes('"\r\n"'), "the kit writes CRLF line ends; the fixture must keep them");
});

test("scope_switches_filter_choices_and_volumes", () => {
  const fams = PB.scopeFamilies();
  assert.deepEqual(fams, [...new Set(data.catalog.map((s) => s.family))]);
  const all = PB.defaultChoices();
  assert.deepEqual(PB.scopedChoices(all, {}), all);
  const noFw = PB.scopedChoices(all, { Firewalls: false });
  assert.ok(!("check-point" in noFw) && "okta" in noFw);
  assert.ok(!PB.planFromChoices(noFw).nativeVendors.includes("csl-cef"));
  // CommonSecurityLog is written only by firewalls, Syslog by Infoblox DHCP and Linux (both Network services).
  const vols = { CommonSecurityLog: 10, Syslog: 2, OktaV2_CL: 1, AbstractLake_CL: 3 };
  assert.deepEqual(PB.scopedVolumes(vols, { Firewalls: false }), { Syslog: 2, OktaV2_CL: 1, AbstractLake_CL: 3 });
  assert.deepEqual(PB.scopedVolumes(vols, null), vols);
});

test("report_matches_never_name_one_source_for_a_shared_table", () => {
  // A report holding only CommonSecurityLog says one or more of the five CEF/ACS firewalls is present, never which.
  const shared = PB.reportMatches({ CommonSecurityLog: 140 });
  assert.equal(shared.length, 1);
  assert.equal(shared[0].table, "CommonSecurityLog");
  assert.equal(shared[0].shared, true);
  assert.ok(shared[0].sources.includes("check-point") && shared[0].sources.length > 1);
  // A table one source alone writes names that source.
  const own = PB.reportMatches({ OktaV2_CL: 2, CommonSecurityLog: 1, Syslog: 3, NoSuchTable_CL: 1 });
  assert.deepEqual(own.map((m) => m.table), ["CommonSecurityLog", "OktaV2_CL", "Syslog"]);
  assert.deepEqual(own.find((m) => m.table === "OktaV2_CL"), { table: "OktaV2_CL", sources: ["okta"], shared: false });
  assert.equal(own.find((m) => m.table === "Syslog").shared, true);
  for (const empty of [undefined, null, {}]) assert.deepEqual(PB.reportMatches(empty), []);
  // Every table shared by more than one catalog source is reported as shared.
  const counts = {};
  data.catalog.forEach((s) => { counts[s.default_table] = (counts[s.default_table] || 0) + 1; });
  const all = Object.fromEntries(Object.keys(counts).map((t) => [t, 1]));
  for (const m of PB.reportMatches(all)) assert.equal(m.shared, counts[m.table] > 1, m.table);
});

test("ui_flags_a_shared_table_without_naming_a_source", () => {
  const ui = readFileSync(path.join(HERE, "../ui.js"), "utf8");
  assert.ok(ui.includes("One or more of these sources is in your report"));
  assert.ok(ui.includes("PB.reportMatches(report && report.volumes)"));
  // The per-source "In your report" flag is only drawn for a table one source alone writes.
  assert.equal(ui.split('title="In your report"').length - 1, 1);
  assert.ok(ui.includes(`">table</i>'\n          : '<i class="inrep" title="In your report">report</i>')`));
  assert.ok(!/report\.sources\.map/.test(ui), "the Discover list names sources from report.sources");
});

test("family_note_names_the_sources_that_share_the_table", () => {
  const ui = readFileSync(path.join(HERE, "../ui.js"), "utf8");
  // The note names the sharing sources, so "these" never takes in a source on another table in the same family.
  assert.ok(ui.includes("m.sources.map(function (id) { return byId[id] ? byId[id].name : id; })"));
  assert.ok(ui.includes('", the table they share, is in it.</p>"'));
});
