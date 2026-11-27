// Node tests for the playbook's client logic. They run against the REAL catalog, dumped by catalog_json().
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

const catalog = JSON.parse(
  process.env.PB_CATALOG
    ? readFileSync(process.env.PB_CATALOG, "utf8")
    : execFileSync("bash", ["scripts/venv-python.sh", "-c",
        "import json; from tools.sentinel_playbook.catalog import catalog_json; print(json.dumps(catalog_json()))"],
        { cwd: ROOT, encoding: "utf8" }),
);
const PRICES = JSON.parse(readFileSync(path.join(ROOT, "tools/sentinel_playbook/prices.json"), "utf8"));
globalThis.CATALOG = catalog;
globalThis.PRICES = PRICES;
const PB = require("../app.js");

const byId = Object.fromEntries(catalog.map((s) => [s.id, s]));
const idx = (id, pred) => byId[id].options.findIndex(pred);
const recommended = (id) => idx(id, (o) => o.recommended);

test("load_report_unknown_and_empty", () => {
  for (const empty of [{}, null, undefined, { tables: [] }, { tables: "nope" }]) {
    assert.deepEqual(PB.loadReport(empty), { sources: [], volumes: {}, unknown: [], withData: [] });
  }
  const r = PB.loadReport({
    tables: [
      { TableName: "OktaV2_CL", BillableGBPerDay: 2.5 },
      { TableName: "CommonSecurityLog", BillableGBPerDay: 10 },
      { TableName: "NoSuchTable_CL", BillableGBPerDay: 1 },
      { TableName: "Broken_CL", BillableGBPerDay: "x" },
    ],
  });
  assert.deepEqual(r.unknown.sort(), ["Broken_CL", "NoSuchTable_CL"]);
  assert.equal(r.volumes.OktaV2_CL, 2.5);
  assert.equal(r.volumes.CommonSecurityLog, 10);
  assert.ok(r.sources.includes("okta") && r.sources.includes("check-point"));
  assert.ok(!("NoSuchTable_CL" in r.volumes));
  // a plain volumes map is accepted too
  assert.equal(PB.loadReport({ volumes: { Syslog: 3 } }).volumes.Syslog, 3);
  // withData lists every table with billable volume, known or not, so "0 match" can name what does have data
  assert.deepEqual(r.withData.sort(), ["CommonSecurityLog", "NoSuchTable_CL", "OktaV2_CL"]);
});

test("load_report_counts_tables_with_data_from_a_real_kit_run", () => {
  // Shape of a kit 1.3.0 tables.csv (workspace with 869 tables, 2 with billable data, none a playbook source; 2026-11-27)
  const csv = "TableName,HasDataInWindow,BillableGB,BillableGBPerDay\n" +
    "UserPeerAnalytics,True,0.14,0.0048\nIdentityInfo,True,0.003,0.0001\nSyslog,False,0,\nCommonSecurityLog,False,0,\n";
  const parsed = PB.parseTablesCsv(csv);
  assert.equal(parsed.error, undefined);
  const r = PB.loadReport({ tables: parsed.tables });
  assert.deepEqual(r.withData.sort(), ["IdentityInfo", "UserPeerAnalytics"]);
  assert.deepEqual(Object.keys(r.volumes), []);
});

test("plan_maps_lanes", () => {
  const cp = PB.planFromChoices({ "check-point": recommended("check-point") });
  assert.ok(cp.nativeVendors.includes("csl-cef"));
  assert.deepEqual(PB.planFromChoices({ okta: recommended("okta") }).nativeVendors, ["okta"]);
  const f = PB.planFromChoices({ "abstract-findings": recommended("abstract-findings") });
  assert.deepEqual(f.nativeVendors, ["asim-alert"]);
  assert.deepEqual(f.enabledAnalyticsRules, ["finding"]);
});

test("plan_maps_asim_and_lake", () => {
  const p = PB.planFromChoices({
    zscaler: idx("zscaler", (o) => o.table === "ASimWebSessionLogs"),
    "infoblox-dns": idx("infoblox-dns", (o) => o.table === "ASimDnsActivityLogs"),
    "aws-cloudtrail": idx("aws-cloudtrail", (o) => o.where === "Data lake"),
    "check-point": idx("check-point", (o) => o.where === "Data lake"),
  });
  assert.deepEqual(p.asimSchemas, ["Dns", "WebSession"]);
  assert.deepEqual(p.lakeCategories, ["iam", "network", "web"]); // unions the chosen options' lists, de-duplicated
  assert.deepEqual(p.nativeVendors, []);
  assert.equal(p.dataflows, 1 + 2 + 1 + 0);
  // an ASIM table reached through a lane goes through nativeVendors, never asimSchemas
  const u = PB.planFromChoices({ "user-changes": recommended("user-changes") });
  assert.deepEqual(u.asimSchemas, []);
  assert.deepEqual(u.nativeVendors, ["asim-user-management"]);
});

test("stale_choice_ignored", () => {
  const p = PB.planFromChoices({ "not-a-source": 0, okta: 99, "check-point": -1, "palo-alto": recommended("palo-alto") });
  assert.deepEqual(p.nativeVendors, ["csl-cef"]);
  assert.deepEqual(PB.planFromChoices({ "not-a-source": 0 }).nativeVendors, []);
  assert.deepEqual(PB.planFromChoices(null).nativeVendors, []);
});

test("dataflow_count_matches_bicep", () => {
  const plan = { nativeVendors: ["okta", "syslog"], asimSchemas: ["Dns"], lakeCategories: ["network"], enabledAnalyticsRules: [] };
  assert.equal(PB.countDataflows(plan), 1 + 1 + 1 + 2);
  assert.equal(PB.countDataflows({ nativeVendors: [], asimSchemas: [], lakeCategories: [], enabledAnalyticsRules: [] }), 1);
});

test("export_blocks_over_20_dataflows", () => {
  const eight = ["AuditEvent", "Authentication", "Dns", "FileEvent", "NetworkSession", "ProcessEvent", "RegistryEvent", "WebSession"];
  const nine = ["asim-alert", "okta", "crowdstrike-hosts", "aws-cloudtrail", "csl-cef", "csl-acs", "syslog", "asim-dhcp", "asim-user-management"];
  const plan = { nativeVendors: nine, asimSchemas: eight, lakeCategories: [], enabledAnalyticsRules: [] };
  assert.equal(PB.countDataflows(plan), 18);
  assert.equal(PB.exportParameters(plan).ok, true);
  const over = { ...plan, lakeCategories: ["network"], nativeVendors: [...nine, "x1", "x2"] };
  const r = PB.exportParameters(over);
  assert.equal(r.ok, false);
  assert.match(r.reason, /20/);
  assert.equal(r.file, undefined);
});

test("export_file_shape", () => {
  const plan = PB.planFromChoices({ okta: recommended("okta"), "abstract-findings": recommended("abstract-findings"),
    zscaler: idx("zscaler", (o) => o.table === "ASimWebSessionLogs"), "aws-cloudtrail": idx("aws-cloudtrail", (o) => o.where === "Data lake") });
  const r = PB.exportParameters(plan);
  assert.equal(r.ok, true);
  assert.equal(r.file.$schema, "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#");
  assert.equal(r.file.contentVersion, "1.0.0.0");
  const v = (k) => r.file.parameters[k].value;
  assert.deepEqual(v("nativeVendors"), ["asim-alert", "okta"]);
  assert.deepEqual(v("asimSchemas"), ["WebSession"]);
  assert.equal(v("enableAsim"), true);
  assert.deepEqual(v("lakeCategories"), ["iam"]);
  assert.equal(v("lakeTableName"), "AbstractLake_CL");
  assert.deepEqual(v("enabledAnalyticsRules"), ["finding"]);
  const none = PB.exportParameters(PB.planFromChoices({})).file.parameters;
  assert.equal(none.enableAsim.value, false);
  assert.equal(none.lakeTableName.value, "");
});

test("estimate_math", () => {
  const P = 4.3;
  const prices = { tiers: { analytics: { ingest_per_gb: P }, lake: { ingest_per_gb: 0.15 } } };
  const e = PB.estimate({ CommonSecurityLog: 10 }, { lakeTables: [] }, prices);
  assert.ok(Math.abs(e.before - 304 * P) < 1e-9);
  assert.ok(Math.abs(e.after - 304 * P) < 1e-9);
  assert.deepEqual(e.perTable.map((t) => [t.table, t.tier, t.gbDay]), [["CommonSecurityLog", "analytics", 10]]);
  assert.ok(Math.abs(e.perTable[0].usdMonth - 304 * P) < 1e-9);
  const moved = PB.estimate({ CommonSecurityLog: 10 }, { lakeTables: ["CommonSecurityLog"] }, prices);
  assert.ok(Math.abs(moved.after - 304 * 0.15) < 1e-9);
  assert.ok(Math.abs(moved.before - 304 * P) < 1e-9);
  assert.equal(moved.perTable[0].tier, "lake");
  assert.deepEqual(PB.estimate({}, { lakeTables: [] }, prices), { estimate: true, before: 0, after: 0, perTable: [] });
  assert.equal(e.estimate, true);
});

test("plan_lake_tables_only_when_every_source_on_the_table_moves", () => {
  const lake = (id) => idx(id, (o) => o.where === "Data lake");
  assert.deepEqual(PB.planFromChoices({ "aws-cloudtrail": lake("aws-cloudtrail") }).lakeTables, ["AWSCloudTrail"]);
  assert.deepEqual(PB.planFromChoices({ "check-point": lake("check-point") }).lakeTables, []);
});

test("shared_lane_conflict", () => {
  const lake = (id) => idx(id, (o) => o.where === "Data lake");
  const both = PB.conflicts({ "check-point": lake("check-point"), "palo-alto": recommended("palo-alto") });
  assert.equal(both.length, 1);
  assert.equal(both[0].source, "check-point");
  assert.equal(both[0].message, "Check Point events go to CommonSecurityLog instead of the data lake because the CEF route is on for Palo Alto. Its data lake choice is left out of the plan.");
  assert.equal(both[0].table, "CommonSecurityLog");
  assert.deepEqual(PB.conflicts({ "check-point": lake("check-point") }), []);
  // a different lane (csl-acs) does not take Check Point's CEF events
  assert.deepEqual(PB.conflicts({ "check-point": lake("check-point"), "cisco-asa": recommended("cisco-asa") }), []);
  // Abstract-only is pulled the same way; an ASIM route pulls too
  const abs = idx("zscaler", (o) => o.table === "AbstractEventLogs_CL");
  const web = idx("squid", (o) => o.table === "ASimWebSessionLogs");
  const z = PB.conflicts({ zscaler: abs, squid: web });
  assert.equal(z.length, 1);
  assert.match(z[0].message, /Zscaler events go to ASimWebSessionLogs instead of the Abstract table because ASIM WebSession is on for Squid/);
  assert.deepEqual(PB.conflicts(null), []);
  assert.deepEqual(PB.conflicts({ "no-such": 0 }), []);
});

test("no_lake_option_without_a_measured_category", () => {
  for (const id of ["infoblox-dns", "infoblox-dhcp", "crowdstrike-hosts", "crowdstrike-process", "user-changes", "everything-else", "okta", "palo-alto", "f5-big-ip-asm", "zscaler", "netskope", "squid"]) {
    assert.equal(idx(id, (o) => o.where === "Data lake"), -1, id);
    assert.ok(byId[id].no_lake_reason, id);
  }
});

test("browser_global", () => {
  assert.equal(globalThis.PB, PB);
});

test("lake_choice_in_conflict_is_left_out_of_the_plan", () => {
  const lake = (id) => idx(id, (o) => o.where === "Data lake");
  // Check Point's CEF events are taken by Palo Alto's CEF route, so its lake categories (network, web) must not be exported.
  const p = PB.planFromChoices({ "check-point": lake("check-point"), "palo-alto": recommended("palo-alto") });
  assert.deepEqual(p.lakeCategories, []);
  assert.equal(p.dataflows, 2);
  // A category another source chose without a conflict stays: Cisco ASA's lake (network) is not overridden here.
  const q = PB.planFromChoices({ "check-point": lake("check-point"), "palo-alto": recommended("palo-alto"), "cisco-asa": lake("cisco-asa") });
  assert.deepEqual(q.lakeCategories, ["network"]);
  // The whole default plan with Check Point moved to the lake exports no lake category at all.
  const d = { ...PB.defaultChoices(), "check-point": lake("check-point") };
  assert.deepEqual(PB.planFromChoices(d).lakeCategories, []);
  // An Abstract-table conflict leaves the plan unchanged and says nothing about the lake.
  const abs = idx("zscaler", (o) => o.table === "AbstractEventLogs_CL");
  const z = PB.conflicts({ zscaler: abs, squid: idx("squid", (o) => o.table === "ASimWebSessionLogs") });
  assert.ok(!/left out of the plan/.test(z[0].message));
});

test("default_choices_export_no_conflicted_category", () => {
  const d = PB.defaultChoices();
  assert.deepEqual(PB.conflicts(d), []);
  const f = PB.exportParameters(PB.planFromChoices(d)).file.parameters;
  assert.deepEqual(f.lakeCategories.value, []);
  assert.equal(f.lakeTableName.value, "");
});

// The proof line is built inside ui.js's IIFE; pull proofLine out and run it against the real public projection.
function loadProofLine() {
  const src = readFileSync(path.join(ROOT, "tools/sentinel_playbook/ui.js"), "utf8");
  const fn = src.slice(src.indexOf("function proofLine"), src.indexOf("function renderCards"));
  const proof = JSON.parse(execFileSync("bash", ["scripts/venv-python.sh", "-c",
    "import json; from tools.sentinel_playbook.build import page_data; print(json.dumps(page_data()['PROOF']))"], { cwd: ROOT, encoding: "utf8" }));
  const esc = (x) => String(x);
  return new Function("PROOF", "esc", fn + "; return proofLine;")(proof, esc);
}

test("web_proxy_cards_show_the_shared_route_basis", () => {
  const proofLine = loadProofLine();
  for (const id of ["zscaler", "netskope", "squid"]) {
    const o = byId[id].options.find((x) => x.recommended);
    assert.match(proofLine(byId[id], o), /Shared ASIM web route, proven in Abstract's lab on 4 events across Zscaler, Netskope and Squid\./, id);
  }
});

test("infoblox_dns_card_names_where_the_rest_landed_not_the_abstract_table", () => {
  const proofLine = loadProofLine();
  const o = byId["infoblox-dns"].options.find((x) => x.recommended);
  const line = proofLine(byId["infoblox-dns"], o);
  assert.match(line, /the other 1 landed in CommonSecurityLog/);
  assert.doesNotMatch(line, /Abstract table/);
});
