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
     volume, is listed in `unknown`. */
  function loadReport(summary) {
    var out = { sources: [], volumes: {}, unknown: [] };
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

  /* choices: {sourceId: optionIndex}. A stale source id or an index with no option is ignored. */
  function planFromChoices(choices) {
    var lanes = [], asim = [], lake = [], rules = [], unmapped = [], chosenLake = {};
    var cat = {};
    catalog().forEach(function (s) { cat[s.id] = s; });
    var picked = choices && typeof choices === "object" ? choices : {};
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
      if (o.lake_categories && o.lake_categories.length) { lake = lake.concat(o.lake_categories); chosenLake[id] = true; }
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
     its events elsewhere. Returns [{source, message}] saying where they really go. */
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
        if (by) out.push({ source: s.id, message: s.name + " events go to " + route.table + " instead of " + stays + " because " + route.label + " is on for " + by.name + "." });
      });
    });
    return out;
  }

  /* Counted as main.bicep does: 1 + asimFlowCount + lakeFlowCount + number of native lanes. */
  function countDataflows(plan) {
    var p = plan || {};
    var asim = (p.asimSchemas || []).length;
    var lake = (p.lakeCategories || []).length > 0 ? 1 : 0;
    return 1 + asim + lake + (p.nativeVendors || []).length;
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
    return {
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

  return {
    loadReport: loadReport,
    planFromChoices: planFromChoices,
    countDataflows: countDataflows,
    conflicts: conflicts,
    exportParameters: exportParameters,
    estimate: estimate,
  };
});
