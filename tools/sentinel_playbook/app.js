/* Client logic for the Abstract x Microsoft Sentinel playbook: choices -> plan -> estimate -> parameters file.
   Pure functions. Reads window.CATALOG (the source catalog) and window.PRICES, both emitted by render().
   Loaded in the browser it attaches to window.PB; under node it is a CommonJS module (UMD-style guard, no bundler). */
(function (root, factory) {
  var api = factory(root);
  if (typeof module === "object" && module.exports) module.exports = api;
  root.PB = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function (root) {
  "use strict";

  var MAX_DATAFLOWS = 20; // Azure's limit per Data Collection Rule
  var DAYS_PER_MONTH = 30.4;
  var LAKE_TABLE = "AbstractLake_CL";
  var SCHEMA = "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#";
  // ASIM table -> the template's asimSchemas spelling (mirrors templates/azure/_modules/sentinel/sentinel-asim-routes.generated.json).
  var ASIM_SCHEMAS = {
    ASimAuditEventLogs: "AuditEvent",
    ASimAuthenticationEventLogs: "Authentication",
    ASimDnsActivityLogs: "Dns",
    ASimFileEventLogs: "FileEvent",
    ASimNetworkSessionLogs: "NetworkSession",
    ASimProcessEventLogs: "ProcessEvent",
    ASimRegistryEventLogs: "RegistryEvent",
    ASimWebSessionLogs: "WebSession",
  };

  function catalog() {
    return Array.isArray(root.CATALOG) ? root.CATALOG : [];
  }
  function sortedUnique(list) {
    return Array.from(new Set(list)).sort();
  }
  function num(v) {
    return typeof v === "number" && isFinite(v) ? v : typeof v === "string" && v.trim() !== "" && isFinite(Number(v)) ? Number(v) : null;
  }

  // Every table name the catalog knows.
  function knownTables() {
    var known = {};
    catalog().forEach(function (s) {
      known[s.default_table] = true;
      s.options.forEach(function (o) { known[o.table] = true; });
    });
    return known;
  }

  /* A discovery report's table volumes. Accepts summary.tables (rows with TableName and BillableGBPerDay,
     as the inventory kit's tables.csv names them, or table / gbPerDay) or summary.volumes ({table: GB/day}).
     Never throws: anything unreadable is skipped, and a table the catalog does not know, or with no usable
     volume, is listed in `unknown`. `withData` lists every table with billable volume above zero, known or not. */
  function loadReport(summary) {
    var out = { sources: [], volumes: {}, unknown: [], withData: [] };
    if (!summary || typeof summary !== "object") return out;
    var rows = [];
    if (Array.isArray(summary.tables)) {
      summary.tables.forEach(function (r) {
        if (!r || typeof r !== "object") return;
        var t = r.TableName || r.table || r.name;
        var gb = num(r.BillableGBPerDay !== undefined ? r.BillableGBPerDay : r.gbPerDay !== undefined ? r.gbPerDay : r.gb_per_day);
        if (typeof t === "string" && t) rows.push([t, gb]);
      });
    }
    if (summary.volumes && typeof summary.volumes === "object" && !Array.isArray(summary.volumes)) {
      Object.keys(summary.volumes).forEach(function (t) { rows.push([t, num(summary.volumes[t])]); });
    }
    var known = knownTables();
    var sources = [];
    rows.forEach(function (row) {
      var t = row[0], gb = row[1];
      if (gb !== null && gb > 0 && out.withData.indexOf(t) < 0) out.withData.push(t);
      if (gb === null || gb < 0 || !known[t]) {
        if (out.unknown.indexOf(t) < 0) out.unknown.push(t);
        return;
      }
      out.volumes[t] = (out.volumes[t] || 0) + gb;
      catalog().forEach(function (s) { if (s.default_table === t) sources.push(s.id); });
    });
    out.sources = sortedUnique(sources);
    return out;
  }

  /* What a report's tables say about sources. A table is evidence about a source only when that source alone writes it:
     CommonSecurityLog, Syslog or ASimWebSessionLogs in a report means one or more of the sources sharing it is present, never
     which one. Returns [{table, sources: [ids], shared}] for each report table some catalog source writes by default, sorted by
     table; `sources` is every catalog source on that table, `shared` is true when there is more than one. */
  function reportMatches(volumes) {
    var by = {};
    catalog().forEach(function (s) { (by[s.default_table] = by[s.default_table] || []).push(s.id); });
    return Object.keys(volumes || {}).filter(function (t) { return by[t]; }).sort().map(function (t) {
      return { table: t, sources: by[t].slice(), shared: by[t].length > 1 };
    });
  }

  /* choices: {sourceId: optionIndex}. A stale source id or an index with no option is ignored. */
  function planFromChoices(choices) {
    var lanes = [], asim = [], lake = [], rules = [], unmapped = [], chosenLake = {};
    var cat = {};
    catalog().forEach(function (s) { cat[s.id] = s; });
    var picked = choices && typeof choices === "object" ? choices : {};
    // A lake choice another source's route overrides sends nothing to the lake, so its categories stay out of the plan
    // unless a source without a conflict chose the same category.
    var overridden = {};
    conflicts(picked).forEach(function (c) { if (c.lake) overridden[c.source] = true; });
    Object.keys(picked).forEach(function (id) {
      var s = cat[id];
      var i = picked[id];
      if (!s || typeof i !== "number" || Math.floor(i) !== i || i < 0 || i >= s.options.length) return;
      var o = s.options[i];
      if (o.lane) lanes.push(o.lane);
      else if (/^ASim.+Logs$/.test(o.table)) {
        if (ASIM_SCHEMAS[o.table]) asim.push(ASIM_SCHEMAS[o.table]);
        else unmapped.push(s.id + ": " + o.table);
      }
      if (o.lake_categories && o.lake_categories.length && !overridden[id]) { lake = lake.concat(o.lake_categories); chosenLake[id] = true; }
      if (s.id === "abstract-findings" && o.recommended) rules.push("finding");
    });
    // A table moves to the lake only when every catalog source that lands in it has chosen the lake:
    // volumes are per table, so a shared table cannot be split by source.
    var byTable = {};
    catalog().forEach(function (s) { (byTable[s.default_table] = byTable[s.default_table] || []).push(s.id); });
    var lakeTables = Object.keys(byTable).filter(function (t) {
      return byTable[t].every(function (id) { return chosenLake[id]; });
    }).sort();
    var plan = {
      nativeVendors: sortedUnique(lanes),
      asimSchemas: sortedUnique(asim),
      lakeCategories: sortedUnique(lake),
      enabledAnalyticsRules: sortedUnique(rules),
      lakeTables: lakeTables,
      unmapped: unmapped,
    };
    plan.dataflows = countDataflows(plan);
    return plan;
  }

  var LANE_LABELS = {
    "csl-cef": "CEF", "csl-acs": "CommonSecurityLog (ACS)", syslog: "Syslog", okta: "Okta", "crowdstrike-hosts": "CrowdStrike hosts",
    "aws-cloudtrail": "AWS CloudTrail", "asim-alert": "ASIM alert", "asim-dhcp": "ASIM DHCP", "asim-user-management": "ASIM user management",
  };

  /* Lanes and ASIM routes are per format, not per vendor, and an event a lane or an ASIM route takes never goes to the
     lake or the Abstract table. So when a source picks the lake or Abstract-only, another source's choice can still pull
     its events elsewhere. Returns [{source, message, table, lake}]: where they really go, and whether a lake choice was
     overridden (planFromChoices then leaves that choice's lake categories out). */
  function conflicts(choices) {
    var out = [];
    var picked = choices && typeof choices === "object" ? choices : {};
    var cat = catalog();
    var chosen = function (s) {
      var i = picked[s.id];
      return typeof i === "number" && Math.floor(i) === i && i >= 0 && i < s.options.length ? s.options[i] : null;
    };
    cat.forEach(function (s) {
      var o = chosen(s);
      if (!o || o.lane || /^ASim.+Logs$/.test(o.table)) return;
      var stays = (o.lake_categories && o.lake_categories.length) ? "the data lake" : o.table === "AbstractEventLogs_CL" ? "the Abstract table" : null;
      if (!stays) return;
      var seen = {};
      s.options.forEach(function (alt) {
        var route = alt.lane ? { key: "lane:" + alt.lane, table: alt.table, label: "the " + (LANE_LABELS[alt.lane] || alt.lane) + " route", test: function (p) { return p && p.lane === alt.lane; } }
          : ASIM_SCHEMAS[alt.table] ? { key: "asim:" + alt.table, table: alt.table, label: "ASIM " + ASIM_SCHEMAS[alt.table], test: function (p) { return p && !p.lane && p.table === alt.table; } }
          : null;
        if (!route || seen[route.key]) return;
        seen[route.key] = true;
        var by = null;
        cat.forEach(function (other) {
          if (by || other.id === s.id) return;
          if (route.test(chosen(other))) by = other;
        });
        var lake = stays === "the data lake";
        if (by) out.push({ source: s.id, table: route.table, lake: lake,
          message: s.name + " events go to " + route.table + " instead of " + stays + " because " + route.label + " is on for " + by.name + "." +
            (lake ? " Its data lake choice is left out of the plan." : "") });
      });
    });
    return out;
  }

  /* root.LANES: lane name -> {outputStream, family, familyOnly, option} (an older build gave only the stream). */
  function laneInfo(name) {
    var l = (root.LANES || {})[name];
    if (typeof l === "string") return { outputStream: l, family: "main", familyOnly: false, option: name };
    return l || null;
  }
  /* The output streams of the lanes a plan turns on, for one rule, as main.bicep splits them: a lane is on when
     nativeVendors names it or its option; it runs on its family's own rule when that family is in laneFamilies, or always
     when it is familyOnly, and on the main rule otherwise. A name no lane answers to stays on the main rule as "lane:<name>"
     (the template refuses it, and it still counts). family: "main" (default) or a family name. */
  function laneStreams(plan, family) {
    var p = plan || {}, chosen = p.nativeVendors || [], fams = p.laneFamilies || [], rule = family || "main";
    var out = [], answered = {};
    Object.keys(root.LANES || {}).forEach(function (n) {
      var l = laneInfo(n);
      if (chosen.indexOf(n) < 0 && chosen.indexOf(l.option) < 0) return;
      answered[n] = answered[l.option] = true;
      var own = l.familyOnly || fams.indexOf(l.family) >= 0 ? l.family : "main";
      if (own === rule) out.push(l.outputStream);
    });
    if (rule === "main") chosen.forEach(function (v) { if (!answered[v]) out.push("lane:" + v); });
    return out;
  }
  /* Counted as main.bicep does for the main rule: 1 + asimFlowCount + lakeFlowCount + the lanes that run on it. */
  function countDataflows(plan) {
    var p = plan || {};
    var asim = (p.asimSchemas || []).length;
    var lake = (p.lakeCategories || []).length > 0 ? 1 : 0;
    return 1 + asim + lake + laneStreams(p, "main").length;
  }

  /* The deployment-parameters file for the solution template, or ok:false with the reason. */
  function exportParameters(plan) {
    var p = plan || {};
    var n = countDataflows(p);
    if (n > MAX_DATAFLOWS) {
      return { ok: false, reason: "The Data Collection Rule would have " + n + " dataflows; Azure allows " + MAX_DATAFLOWS + ". Remove ASIM schemas or lanes from the plan." };
    }
    var asim = (p.asimSchemas || []).slice();
    var lake = (p.lakeCategories || []).slice();
    var v = function (value) { return { value: value }; };
    var out = {
      ok: true,
      file: {
        $schema: SCHEMA,
        contentVersion: "1.0.0.0",
        parameters: {
          nativeVendors: v((p.nativeVendors || []).slice()),
          enableAsim: v(asim.length > 0),
          asimSchemas: v(asim),
          lakeTableName: v(lake.length > 0 ? LAKE_TABLE : ""),
          lakeCategories: v(lake),
          enabledAnalyticsRules: v((p.enabledAnalyticsRules || []).slice()),
        },
      },
    };
    if ((p.laneFamilies || []).length) out.file.parameters.laneFamilies = v(p.laneFamilies.slice());
    return out;
  }

  /* List-price estimate in USD per month: 30.4 x GB per day x ingest price per GB of the tier.
     `estimate: true` marks the result as an estimate for the UI. `before` puts every table on Analytics; `after` moves the plan's lakeTables to the lake. Retention is not included. */
  function estimate(volumes, plan, prices) {
    var tiers = (prices && prices.tiers) || {};
    var price = function (tier) { return (tiers[tier] && num(tiers[tier].ingest_per_gb)) || 0; };
    var lakeTables = (plan && plan.lakeTables) || [];
    var out = { estimate: true, before: 0, after: 0, perTable: [] };
    Object.keys(volumes || {}).sort().forEach(function (t) {
      var gb = num(volumes[t]);
      if (gb === null) return;
      var tier = lakeTables.indexOf(t) >= 0 ? "lake" : "analytics";
      var usd = DAYS_PER_MONTH * gb * price(tier);
      out.before += DAYS_PER_MONTH * gb * price("analytics");
      out.after += usd;
      out.perTable.push({ table: t, tier: tier, gbDay: gb, usdMonth: usd });
    });
    return out;
  }

  /* The discovery kit's tables.csv (Write-InventoryCsv: every field quoted, "" escapes a quote, CRLF line ends, a null is an
     empty string), read as RFC 4180. Returns {tables:[{TableName, BillableGBPerDay}]} for loadReport, or {tables:[], error}. */
  function parseCsv(text) {
    var rows = [], row = [], field = "", i = 0, q = false, n = text.length;
    while (i < n) {
      var c = text[i];
      if (q) {
        if (c === '"') { if (text[i + 1] === '"') { field += '"'; i += 2; continue; } q = false; i++; continue; }
        field += c; i++; continue;
      }
      if (c === '"') { q = true; i++; continue; }
      if (c === ",") { row.push(field); field = ""; i++; continue; }
      if (c === "\r" || c === "\n") {
        row.push(field); field = ""; rows.push(row); row = [];
        i += c === "\r" && text[i + 1] === "\n" ? 2 : 1; continue;
      }
      field += c; i++;
    }
    if (field !== "" || row.length) { row.push(field); rows.push(row); }
    return rows.filter(function (r) { return !(r.length === 1 && r[0] === ""); });
  }
  function parseTablesCsv(text) {
    if (typeof text !== "string" || !text.trim()) return { tables: [], error: "The file is empty." };
    var rows = parseCsv(text.replace(/^﻿/, ""));
    var head = rows.shift() || [];
    var ti = head.indexOf("TableName");
    var gi = head.indexOf("BillableGBPerDay");
    if (gi < 0) head.forEach(function (h, k) { if (gi < 0 && /gb.*per.*day/i.test(h)) gi = k; });
    if (ti < 0 || gi < 0) return { tables: [], error: "This is not the discovery kit's tables.csv: it needs the columns TableName and BillableGBPerDay." };
    var tables = [];
    rows.forEach(function (r) {
      if (r[ti]) tables.push({ TableName: r[ti], BillableGBPerDay: r[gi] === undefined ? "" : r[gi] });
    });
    return { tables: tables };
  }

  /* Choices are stored by table, not by option index, because indices shift when the catalog changes. `where` breaks a
     tie when two options of one source write the same table (Windows security events). */
  function storeChoices(choices) {
    var out = {}, cat = {};
    catalog().forEach(function (s) { cat[s.id] = s; });
    Object.keys(choices || {}).forEach(function (id) {
      var s = cat[id], i = choices[id];
      if (s && typeof i === "number" && s.options[i]) out[id] = { table: s.options[i].table, where: s.options[i].where };
    });
    return out;
  }
  function resolveChoices(stored) {
    var out = {}, cat = {};
    catalog().forEach(function (s) { cat[s.id] = s; });
    Object.keys(stored && typeof stored === "object" ? stored : {}).forEach(function (id) {
      var s = cat[id], v = stored[id];
      if (!s || v === null || v === undefined) return;
      var table = typeof v === "string" ? v : typeof v === "object" ? v.table : null;
      var where = typeof v === "object" ? v.where : null;
      if (typeof table !== "string") return;
      var hits = [];
      s.options.forEach(function (o, k) { if (o.table === table) hits.push(k); });
      if (!hits.length) return;
      var exact = hits.filter(function (k) { return s.options[k].where === where; });
      out[id] = exact.length ? exact[0] : hits[0];
    });
    return out;
  }
  /* Where each source lands before anyone chooses: its recommended option, else the option writing its default table. */
  function defaultChoices() {
    var out = {};
    catalog().forEach(function (s) {
      var k = -1;
      s.options.forEach(function (o, i) { if (k < 0 && o.recommended) k = i; });
      if (k < 0) s.options.forEach(function (o, i) { if (k < 0 && o.table === s.default_table) k = i; });
      out[s.id] = k < 0 ? 0 : k;
    });
    return out;
  }

  /* The output streams a Data Collection Rule should carry for a plan, as main.bicep builds them. The main rule (family
     omitted or "main"): the catch-all, one per ASIM schema, one for the lake, one per lane that runs on it. A family rule
     (family "endpoint", ...): one per lane that runs on that family's rule, and nothing else. */
  function expectedStreams(plan, family) {
    var p = plan || {};
    if (family && family !== "main") return laneStreams(p, family).sort();
    var out = ["Custom-AbstractEventLogs_CL"], bySchema = {};
    Object.keys(ASIM_SCHEMAS).forEach(function (t) { bySchema[ASIM_SCHEMAS[t]] = t; });
    (p.asimSchemas || []).forEach(function (s) { out.push(bySchema[s] ? "Microsoft-" + bySchema[s] : "Microsoft-ASim" + s + "Logs"); });
    if ((p.lakeCategories || []).length) out.push("Custom-" + (p.lakeTableName || LAKE_TABLE));
    return out.concat(laneStreams(p, "main")).sort();
  }
  /* A plan read back from an exported parameters file. */
  function planFromParameters(file) {
    var p = (file && file.parameters) || {};
    var val = function (k, d) { return p[k] && p[k].value !== undefined ? p[k].value : d; };
    var arr = function (k) { var v = val(k, []); return Array.isArray(v) ? v.slice() : []; };
    var plan = {
      nativeVendors: arr("nativeVendors"),
      laneFamilies: arr("laneFamilies"),
      asimSchemas: val("enableAsim", true) === false ? [] : arr("asimSchemas"),
      lakeCategories: val("lakeTableName", "") ? arr("lakeCategories") : [],
      lakeTableName: val("lakeTableName", ""),
      enabledAnalyticsRules: arr("enabledAnalyticsRules"),
    };
    plan.dataflows = countDataflows(plan);
    return plan;
  }
  /* Compare a DCR's dataFlows (the array, or the whole `az monitor data-collection rule show` object) with a plan, as a
     multiset of output streams: CommonSecurityLog legitimately appears once per CEF lane. */
  function driftCheck(dcr, plan, family) {
    var flows = Array.isArray(dcr) ? dcr : dcr && typeof dcr === "object" ? (dcr.dataFlows || (dcr.properties && dcr.properties.dataFlows)) : null;
    var expected = expectedStreams(plan, family);
    if (!Array.isArray(flows)) return { ok: false, error: "No dataFlows found. Paste the output of the az command above.", expected: expected.length, actual: 0, missing: [], extra: [] };
    var actual = flows.map(function (f) { return f && f.outputStream; }).filter(function (s) { return typeof s === "string"; }).sort();
    var left = actual.slice(), missing = [];
    expected.forEach(function (s) {
      var k = left.indexOf(s);
      if (k >= 0) left.splice(k, 1); else missing.push(s);
    });
    return { ok: !missing.length && !left.length, expected: expected.length, actual: actual.length, missing: missing, extra: left };
  }

  /* Scope switches: one per source family, {family: false} switches a family off; anything else is in scope. */
  function scopeFamilies() {
    var out = [];
    catalog().forEach(function (s) { if (out.indexOf(s.family) < 0) out.push(s.family); });
    return out;
  }
  function inScope(scope, family) { return !(scope && typeof scope === "object" && scope[family] === false); }
  function scopedChoices(choices, scope) {
    var out = {}, fam = {};
    catalog().forEach(function (s) { fam[s.id] = s.family; });
    Object.keys(choices || {}).forEach(function (id) { if (fam[id] && inScope(scope, fam[id])) out[id] = choices[id]; });
    return out;
  }
  /* A table leaves the estimate only when every catalog source that lands in it is out of scope. */
  function scopedVolumes(volumes, scope) {
    var by = {}, out = {};
    catalog().forEach(function (s) { (by[s.default_table] = by[s.default_table] || []).push(s.family); });
    Object.keys(volumes || {}).forEach(function (t) {
      if (!by[t] || by[t].some(function (f) { return inScope(scope, f); })) out[t] = volumes[t];
    });
    return out;
  }

  return {
    scopeFamilies: scopeFamilies,
    scopedChoices: scopedChoices,
    scopedVolumes: scopedVolumes,
    parseTablesCsv: parseTablesCsv,
    storeChoices: storeChoices,
    resolveChoices: resolveChoices,
    defaultChoices: defaultChoices,
    expectedStreams: expectedStreams,
    planFromParameters: planFromParameters,
    driftCheck: driftCheck,
    loadReport: loadReport,
    reportMatches: reportMatches,
    planFromChoices: planFromChoices,
    countDataflows: countDataflows,
    conflicts: conflicts,
    exportParameters: exportParameters,
    estimate: estimate,
  };
});
