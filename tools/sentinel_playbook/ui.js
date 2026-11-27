/* Page script for the Sentinel playbook: wires the Plan, Discover and Prove views to window.PB (app.js).
   Choices and a loaded report are kept in this browser only (localStorage), choices keyed by source id and option table. */
(function () {
  "use strict";
  var PB = window.PB;
  if (!PB || typeof document === "undefined") return;
  var CAT = Array.isArray(window.CATALOG) ? window.CATALOG : [];
  var PROOF = window.PROOF || { sources: {} };
  var PRICES = window.PRICES || {};
  var COLOURS = window.FAMILY_COLOURS || {};
  var EXAMPLE = window.EXAMPLE_VOLUMES || {};
  var K_CHOICES = "pb.choices.v1", K_REPORT = "pb.report.v1", K_SEL = "pb.selected.v1", K_SCOPE = "pb.scope.v1";

  function load(k) { try { var v = window.localStorage.getItem(k); return v ? JSON.parse(v) : null; } catch (e) { return null; } }
  function save(k, v) {
    try { if (v === null) window.localStorage.removeItem(k); else window.localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* storage off */ }
  }
  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function usd(n) { return "$" + Math.round(n).toLocaleString("en-US"); }
  function gb(n) { return n < 1 ? n.toFixed(2) : n < 10 ? n.toFixed(1) : Math.round(n).toLocaleString("en-US"); }
  var byId = {}, KNOWN = {};
  CAT.forEach(function (s) { byId[s.id] = s; KNOWN[s.default_table] = true; s.options.forEach(function (o) { KNOWN[o.table] = true; }); });

  /* ---- state ---- */
  var choices = Object.assign({}, PB.defaultChoices(), PB.resolveChoices(load(K_CHOICES)));
  var report = null;
  if (window.REPORT) {
    var r0 = PB.loadReport(window.REPORT);
    report = { file: "Your discovery report", volumes: r0.volumes, sources: r0.sources, unknown: r0.unknown, withData: r0.withData, tables: Object.keys(r0.volumes).length + r0.unknown.length };
  } else {
    report = load(K_REPORT);
    if (!report || typeof report.volumes !== "object") report = null;
  }
  var scope = load(K_SCOPE);
  if (!scope || typeof scope !== "object") scope = {};
  function inScope(f) { return scope[f] !== false; }
  var selected = load(K_SEL);
  function fixSelected() {
    if (!byId[selected] || !inScope(byId[selected].family)) {
      var first = CAT.filter(function (s) { return inScope(s.family); })[0];
      selected = first ? first.id : null;
    }
  }
  fixSelected();

  function scoped() { return PB.scopedChoices(choices, scope); }
  function plan() { return PB.planFromChoices(scoped()); }
  function conflicts() { return PB.conflicts(scoped()); }

  /* ---- Start: scope switches. Any element with data-family="<family>" hides when that family is off. ---- */
  function renderScope() {
    var host = $("scope-switches");
    if (host) {
      host.innerHTML = PB.scopeFamilies().map(function (f) {
        var on = inScope(f), names = CAT.filter(function (s) { return s.family === f; }).map(function (s) { return s.name; });
        return '<button type="button" class="scope' + (on ? " on" : "") + '" role="switch" aria-checked="' + on + '" data-scope="' + esc(f) +
          '" style="--c:' + (COLOURS[f] || "var(--pink)") + '"><span class="sw"></span><b>' + esc(f) + '</b><em>' + (on ? "In scope" : "Not in scope") +
          "</em><span class=\"names\">" + esc(names.join(", ")) + "</span></button>";
      }).join("") + '<button type="button" class="linkbtn" data-scope-all>Include everything</button>';
    }
    Array.prototype.forEach.call(document.querySelectorAll("[data-family]"), function (el) {
      el.classList.toggle("off", !inScope(el.getAttribute("data-family")));
    });
  }

  /* ---- copy and print ---- */
  function copyText(text, done) {
    var fallback = function () {
      var ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      var ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      document.body.removeChild(ta);
      done(ok);
    };
    try {
      if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(function () { done(true); }, fallback);
      else fallback();
    } catch (e) { fallback(); }
  }
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest ? ev.target.closest("[data-copy]") : null;
    if (b) {
      var pre = b.closest(".code").querySelector("pre");
      copyText(pre.textContent, function (ok) { b.textContent = ok ? "Copied" : "Select and copy"; setTimeout(function () { b.textContent = "Copy"; }, 1600); });
      return;
    }
    var p = ev.target.closest ? ev.target.closest("[data-print]") : null;
    if (p) { ev.preventDefault(); window.print(); }
  });

  /* ---- Plan: grid ---- */
  function tileLabel(s, goes) {
    if (goes) return goes; // a route chosen for another source takes these events: show where they really land
    var o = s.options[choices[s.id]];
    if (!o) return s.default_table;
    return s.keep_on_microsoft && o.table !== "AbstractEventLogs_CL" && o.where.indexOf("Keep") === 0 ? s.default_table : o.table;
  }
  function renderGrid() {
    var grid = $("plan-grid");
    if (!grid) return;
    var fams = [], groups = {};
    CAT.forEach(function (s) { if (!groups[s.family]) { groups[s.family] = []; fams.push(s.family); } groups[s.family].push(s); });
    var hit = {}, goes = {};
    conflicts().forEach(function (c) { hit[c.source] = (hit[c.source] || []).concat(c.message); if (!goes[c.source]) goes[c.source] = c.table; });
    // A table several sources share says one or more of them is in the report, never which: those tiles say "table", and the
    // family says which shared table was found. A table only one source writes marks that source.
    var inRep = {}, famShared = {};
    PB.reportMatches(report && report.volumes).forEach(function (m) {
      m.sources.forEach(function (id) { inRep[id] = m; });
      if (!m.shared || !byId[m.sources[0]]) return;
      var f = byId[m.sources[0]].family;
      (famShared[f] = famShared[f] || []).push(m);
    });
    var off = fams.filter(function (f) { return !inScope(f); });
    grid.innerHTML = fams.map(function (f) {
      var c = COLOURS[f] || "var(--pink)";
      if (!inScope(f)) return "";
      // Named, because a family can also hold sources on other tables (Infoblox DNS sits beside the two Syslog sources).
      var shared = (famShared[f] || []).map(function (m) {
        return '<p class="fine famrep">One or more of these sources is in your report: ' +
          esc(m.sources.map(function (id) { return byId[id] ? byId[id].name : id; }).join(", ")) + ". " + esc(m.table) +
          ", the table they share, is in it.</p>";
      }).join("");
      return '<div class="cat"><p class="cl" style="--c:' + c + '">' + esc(f) + "</p>" + shared + groups[f].map(function (s) {
        var cls = "src" + (s.keep_on_microsoft ? " keep" : "") + (s.id === selected ? " on" : "") + (hit[s.id] ? " conf" : "");
        var m = inRep[s.id];
        var flags = (m ? (m.shared
          ? '<i class="inrep" title="Its table, ' + esc(m.table) + ', is in your report: one or more of the sources that write it is">table</i>'
          : '<i class="inrep" title="In your report">report</i>') : "") +
          (hit[s.id] ? '<i class="warn" title="' + esc(hit[s.id].join(" ")) + '">check</i>' : "");
        return '<button type="button" class="' + cls + '" data-s="' + esc(s.id) + '" style="--c:' + c + '" aria-pressed="' + (s.id === selected) + '">' +
          "<b>" + esc(s.name) + "</b>" + flags + "<span>" + esc(tileLabel(s, goes[s.id])) + "</span></button>";
      }).join("") + "</div>";
    }).join("") + (off.length ? '<p class="fine offnote">' + off.length + " famil" + (off.length === 1 ? "y is" : "ies are") +
      ' switched off: ' + esc(off.join(", ")) + '. <a href="#start-scope">Change your scope</a>.</p>' : "");
  }

  /* ---- Plan: option cards ---- */
  function proofLine(s, o) {
    var p = PROOF.sources && PROOF.sources[s.id];
    if (!p || p.table !== o.table) return "";
    var rest = p.rows_sent - p.rows_landed;
    var tail = rest > 0 && p.rest_to ? "; the other " + rest + " landed in " + esc(p.rest_to) :
      rest > 0 && p.rest_to_abstract ? "; the other " + rest + " matched no route and landed in the Abstract table" : "";
    var on = p.measured_on ? ", measured on " + esc(p.measured_on) : "";
    var basis = p.basis ? " " + esc(p.basis) : "";
    return '<p class="proof">Lab run' + on + ': ' + p.rows_landed + " of " + p.rows_sent + " rows landed in " + esc(p.table) + ", " + p.refused + " refused" + tail + "." + basis + "</p>";
  }
  function renderCards() {
    var s = byId[selected];
    var cards = $("plan-cards");
    if (!cards) return;
    if (!s) {
      $("plan-selh").innerHTML = 'Nothing <span class="bar">in scope.</span>';
      cards.innerHTML = ""; $("plan-keep").hidden = true; $("plan-nolake").hidden = true; $("plan-conflicts").innerHTML = "";
      return;
    }
    $("plan-selh").innerHTML = 'Where should <span class="bar">' + esc(s.name) + "</span> land?";
    var keep = $("plan-keep");
    keep.hidden = !s.keep_on_microsoft;
    keep.innerHTML = s.keep_on_microsoft ? "<b>Keep it on Microsoft.</b> " + esc(s.reason) : "";
    cards.innerHTML = s.options.map(function (o, i) {
      var p = PROOF.sources && PROOF.sources[s.id];
      var rec = o.recommended && p && p.table === o.table;
      var picked = choices[s.id] === i;
      return '<div class="opt' + (rec ? " rec" : "") + (picked ? " picked" : "") + '" role="button" tabindex="0" aria-pressed="' + picked + '" data-i="' + i + '">' +
        (rec ? '<span class="badge">Recommended</span>' : "") + (picked ? '<span class="mine">Your choice</span>' : "") +
        "<h4>" + esc(o.where) + "</h4><code>" + esc(o.table) + "</code>" +
        '<div class="gc"><div class="g"><b>Gives you</b>' + esc(o.gives) + '</div><div class="c"><b>Costs you</b>' + esc(o.costs) + "</div></div>" +
        '<div class="lights">' + o.lights.map(function (x) { return "<span>" + esc(x) + "</span>"; }).join("") + "</div>" +
        (rec ? proofLine(s, o) : "") + "</div>";
    }).join("");
    var nl = $("plan-nolake");
    nl.hidden = !s.no_lake_reason;
    nl.innerHTML = s.no_lake_reason ? "<b>No data lake option.</b> " + esc(s.no_lake_reason) : "";
    var mine = conflicts().filter(function (c) { return c.source === s.id; });
    $("plan-conflicts").innerHTML = mine.map(function (c) { return '<p class="conflict">' + esc(c.message) + "</p>"; }).join("");
  }

  /* ---- Plan: estimate ---- */
  function volumes() {
    if (report && report.volumes && Object.keys(report.volumes).length) return { v: report.volumes, mine: true };
    return { v: EXAMPLE, mine: false };
  }
  function price(tier) { var t = PRICES.tiers && PRICES.tiers[tier]; return t ? Number(t.ingest_per_gb).toFixed(2) : "?"; }
  function renderEstimate() {
    var box = $("plan-est");
    if (!box) return;
    var vol = volumes();
    var est = PB.estimate(PB.scopedVolumes(vol.v, scope), plan(), PRICES);
    var tag = vol.mine ? '<span class="chip rep">from your report</span>' : '<span class="chip ex">example volumes</span>';
    var saved = est.before - est.after;
    var rows = est.perTable.map(function (t) {
      return "<tr><th scope=\"row\"><code>" + esc(t.table) + "</code></th><td>" + gb(t.gbDay) + "</td><td>" + (t.tier === "lake" ? "Data lake" : "Analytics") +
        "</td><td>" + usd(t.usdMonth) + "</td></tr>";
    }).join("");
    // report.unknown holds both tables outside the catalog and catalog tables with no usable volume (an empty BillableGBPerDay).
    var listed = vol.mine && report.unknown ? report.unknown : [];
    var noVol = listed.filter(function (t) { return KNOWN[t]; }), outside = listed.filter(function (t) { return !KNOWN[t]; });
    var plural = function (n, one, many) { return n + " table" + (n === 1 ? one : many); };
    var unknown = (noVol.length ? '<p class="fine">' + plural(noVol.length, " in your report has", "s in your report have") +
        " no billable volume: " + esc(noVol.join(", ")) + ".</p>" : "") +
      (outside.length ? '<p class="fine">' + plural(outside.length, " in your report is", "s in your report are") +
        " outside this playbook's sources and left out of the estimate.</p>" : "");
    var hint = saved > 0 ? "" : '<p class="fine">No table in this plan moves to the data lake yet. Choose a Data lake option on a source, such as AWS CloudTrail, to see the difference.</p>';
    box.innerHTML =
      '<div class="esthead">' + tag + '<span class="chip">estimate</span></div>' +
      '<div class="estnums">' +
      '<div class="estn"><small>All on the Analytics tier · estimate</small><b>' + usd(est.before) + "</b><span>per month</span></div>" +
      '<div class="estn"><small>With your plan · estimate</small><b>' + usd(est.after) + "</b><span>per month</span></div>" +
      '<div class="estn hi"><small>Difference · estimate</small><b>' + usd(saved) + "</b><span>per month</span></div></div>" +
      '<div class="tblwrap"><table class="tbl"><thead><tr><th>Table</th><th>GB per day' + (vol.mine ? "" : " (example)") +
      "</th><th>Tier</th><th>USD per month (estimate)</th></tr></thead><tbody>" + rows + "</tbody></table></div>" + hint + unknown +
      '<p class="fine">List prices for ' + esc(PRICES.region || "") + ", read " + esc(String(PRICES.retrieved_utc || "").slice(0, 10)) +
      " from the Azure Retail Prices API: Analytics $" + price("analytics") + " and data lake $" + price("lake") +
      " per GB ingested, " + (PRICES.days_per_month || 30.4) + " days a month. Retention, commitment tiers and benefits are left out.</p>";
  }

  /* ---- Plan: dataflows and export ---- */
  function renderFlows() {
    var box = $("plan-flows");
    if (!box) return;
    var p = plan(), n = p.dataflows, pct = Math.min(100, (n / 20) * 100);
    var all = conflicts();
    box.innerHTML = '<div class="meter' + (n > 20 ? " over" : "") + '"><i style="width:' + pct + '%"></i></div>' +
      '<p class="flowtxt"><b>' + n + "</b> of 20 dataflows: 1 for the Abstract table, " + p.asimSchemas.length + " ASIM, " +
      (p.lakeCategories.length ? 1 : 0) + " lake, " + p.nativeVendors.length + " native routes.</p>" +
      (all.length ? '<div class="conflicts">' + all.map(function (c) { return '<p class="conflict">' + esc(c.message) + "</p>"; }).join("") + "</div>" : "");
  }
  function exportMsg(html, cls) { var m = $("plan-export-msg"); if (m) { m.className = "status" + (cls ? " " + cls : ""); m.innerHTML = html; } }
  function wireExport() {
    var dl = $("plan-download"), cp = $("plan-copy");
    if (dl) dl.addEventListener("click", function () {
      var r = PB.exportParameters(plan());
      if (!r.ok) { exportMsg(esc(r.reason), "bad"); return; }
      try {
        var blob = new Blob([JSON.stringify(r.file, null, 2) + "\n"], { type: "application/json" });
        var a = document.createElement("a");
        a.href = URL.createObjectURL(blob); a.download = "plan.parameters.json";
        document.body.appendChild(a); a.click(); document.body.removeChild(a);
        setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
        exportMsg("Saved <code>plan.parameters.json</code>.", "good");
      } catch (e) { exportMsg("This browser could not save the file. Use Copy plan JSON instead.", "bad"); }
    });
    if (cp) cp.addEventListener("click", function () {
      var text = JSON.stringify({ choices: PB.storeChoices(choices), plan: plan() }, null, 2);
      copyText(text, function (ok) { exportMsg(ok ? "Plan JSON copied." : "Copy was blocked by the browser.", ok ? "good" : "bad"); });
    });
  }

  // The numbers say what they are out of: every table in the report, the ones with billable data, and the matches.
  function countLine(r) {
    if (!Array.isArray(r.withData)) {
      return Object.keys(r.volumes).length + " of its " + (r.tables || 0) + " tables match this playbook's sources. Load the report again " +
        "to see how many tables have billable data.";
    }
    var withData = r.withData.length, n = Object.keys(r.volumes).length;
    return (r.tables || 0) + " tables, " + withData + " with billable data in the report's window; " + n +
      (n === 1 ? " matches" : " match") + " this playbook's sources.";
  }
  function noMatchLine(r) {
    if (!Array.isArray(r.withData)) return "<p>None of its tables match this playbook's sources.</p>";
    var w = r.withData;
    if (!w.length) return "<p>No table in this report has billable data in its window, so there is nothing to match yet.</p>";
    var shown = w.slice(0, 8).map(esc).join(", ") + (w.length > 8 ? " and " + (w.length - 8) + " more" : "");
    return "<p>The table" + (w.length === 1 ? " with data is " : "s with data are ") + shown +
      ". None of them is a source this playbook covers.</p>";
  }

  function renderReportState() {
    var html = report
      ? "<p><b>Volumes from " + esc(report.file) + ".</b> " + countLine(report) +
        ' <button type="button" class="linkbtn" data-clear-report>Clear</button></p>' +
        (report.context ? "<p>" + esc(report.context) + "</p>" : "")
      : '<p>No report loaded: the estimate uses <b>example</b> volumes. <a href="#discover-load">Load your report</a>.</p>';
    var p = $("plan-report");
    if (p) p.innerHTML = html;
    var d = $("report-status");
    var matches = PB.reportMatches(report && report.volumes);
    if (d) d.innerHTML = report
      ? html + (matches.length ? "<p>Tables found: " + matches.map(function (m) {
          var names = m.sources.map(function (id) { return esc(byId[id] ? byId[id].name : id); });
          return esc(m.table) + (m.shared ? " (one or more of " + names.join(", ") + ")" : " (" + names[0] + ")");
        }).join("; ") + '. <a href="#plan">Open the plan</a>.</p>' : noMatchLine(report))
      : "<p>No report loaded. The plan shows example volumes, labelled example.</p>";
  }

  function renderPlan() { renderScope(); renderGrid(); renderCards(); renderEstimate(); renderFlows(); renderReportState(); }

  document.addEventListener("click", function (ev) {
    if (!ev.target.closest) return;
    var tile = ev.target.closest("#plan-grid .src");
    if (tile) { selected = tile.getAttribute("data-s"); save(K_SEL, selected); renderGrid(); renderCards(); return; }
    var card = ev.target.closest("#plan-cards .opt");
    if (card) { choose(Number(card.getAttribute("data-i"))); return; }
    if (ev.target.closest("#plan-reset")) { choices = PB.defaultChoices(); save(K_CHOICES, null); renderPlan(); return; }
    if (ev.target.closest("[data-clear-report]")) { report = null; save(K_REPORT, null); renderPlan(); return; }
    var sw = ev.target.closest("[data-scope]");
    if (sw) { var f = sw.getAttribute("data-scope"); scope[f] = !inScope(f); if (scope[f]) delete scope[f]; save(K_SCOPE, scope); fixSelected(); renderPlan(); return; }
    if (ev.target.closest("[data-scope-all]")) { scope = {}; save(K_SCOPE, null); fixSelected(); renderPlan(); }
  });
  document.addEventListener("keydown", function (ev) {
    if ((ev.key === "Enter" || ev.key === " ") && ev.target.closest && ev.target.closest("#plan-cards .opt")) {
      ev.preventDefault(); choose(Number(ev.target.closest("#plan-cards .opt").getAttribute("data-i")));
    }
  });
  function choose(i) {
    choices[selected] = i;
    save(K_CHOICES, PB.storeChoices(choices));
    renderPlan();
  }

  /* ---- Discover: load the report ---- */
  function readFile(f) {
    return f.text ? f.text() : new Promise(function (ok, bad) { var r = new FileReader(); r.onload = function () { ok(r.result); }; r.onerror = bad; r.readAsText(f); });
  }
  // The plan reads two files from a discovery report: tables.csv (volumes) and summary.json (run context). They arrive as
  // the kit's inventory.zip, the report folder, or the two files, chosen or dropped.
  var WANTED = /^(tables\.csv|summary\.json)$/i;
  function baseName(n) { return String(n || "").split(/[\\/]/).pop(); }
  function u16(v, o) { return v.getUint16(o, true); }
  function u32(v, o) { return v.getUint32(o, true); }
  /* tables.csv and summary.json from a zip, with the browser's own DecompressionStream (deflate-raw); no library. */
  function readZip(file) {
    return file.arrayBuffer().then(function (buf) {
      var v = new DataView(buf), eocd = -1;
      for (var i = buf.byteLength - 22; i >= Math.max(0, buf.byteLength - 65557); i--) { if (u32(v, i) === 0x06054b50) { eocd = i; break; } }
      if (eocd < 0) throw new Error(file.name + " is not a zip file.");
      var count = u16(v, eocd + 10), off = u32(v, eocd + 16), jobs = [];
      for (var n = 0; n < count; n++) {
        if (u32(v, off) !== 0x02014b50) break;
        var method = u16(v, off + 10), csize = u32(v, off + 20), nlen = u16(v, off + 28), elen = u16(v, off + 30),
            clen = u16(v, off + 32), local = u32(v, off + 42);
        var name = new TextDecoder().decode(new Uint8Array(buf, off + 46, nlen));
        off += 46 + nlen + elen + clen;
        if (!WANTED.test(baseName(name))) continue;
        var start = local + 30 + u16(v, local + 26) + u16(v, local + 28), raw = new Uint8Array(buf, start, csize);
        if (method === 0) { jobs.push(Promise.resolve({ name: baseName(name), text: new TextDecoder().decode(raw) })); continue; }
        if (method !== 8 || typeof DecompressionStream === "undefined") {
          throw new Error("This browser cannot open " + file.name + ". Unzip it and choose tables.csv and summary.json.");
        }
        jobs.push((function (nm, bytes) {
          return new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate-raw"))).text()
            .then(function (t) { return { name: nm, text: t }; });
        })(baseName(name), raw));
      }
      return Promise.all(jobs);
    });
  }
  /* Every file of a dropped folder (two levels deep is enough for the report folder and its csv/ subfolder). */
  function filesFromEntry(entry, depth) {
    if (entry.isFile) return new Promise(function (ok) { entry.file(function (f) { ok([f]); }, function () { ok([]); }); });
    if (!entry.isDirectory || depth > 2) return Promise.resolve([]);
    var reader = entry.createReader(), all = [];
    return new Promise(function (ok) {
      (function batch() {
        reader.readEntries(function (list) {
          if (!list.length) { Promise.all(all).then(function (parts) { ok([].concat.apply([], parts)); }); return; }
          list.forEach(function (e) { all.push(filesFromEntry(e, depth + 1)); });
          batch();
        }, function () { ok([]); });
      })();
    });
  }
  function importFiles(files) {
    files = Array.prototype.slice.call(files || []);
    var d0 = $("report-status");
    if (!files.length) { if (d0) d0.innerHTML = '<p class="bad">No files were chosen.</p>'; return; }
    var zips = files.filter(function (f) { return /\.zip$/i.test(f.name); });
    var plain = files.filter(function (f) { return !/\.zip$/i.test(f.name); });
    // A whole kit folder holds about 50 files; the plan reads only tables.csv and summary.json.
    var skipped = 0;
    if (plain.length > 1 || zips.length) {
      var keep = plain.filter(function (f) { return WANTED.test(baseName(f.name)); });
      skipped = plain.length - keep.length;
      if (keep.length || zips.length) plain = keep;
    }
    var skipNote = skipped ? '<p class="fine">' + skipped + " other kit file" + (skipped === 1 ? " was" : "s were") +
      " not needed here and " + (skipped === 1 ? "was" : "were") + " skipped.</p>" : "";
    Promise.all(plain.map(function (f) { return readFile(f).then(function (t) { return [{ name: baseName(f.name), text: t }]; }); })
      .concat(zips.map(readZip))).then(function (parts) {
      var all = [].concat.apply([], parts);
      if (zips.length && !all.length) {
        if (d0) d0.innerHTML = '<p class="bad">' + esc(zips.map(function (z) { return z.name; }).join(", ")) +
          " holds no tables.csv or summary.json. Choose the zip the discovery wrote, inventory.zip.</p>";
        return;
      }
      var next = { file: "", volumes: {}, sources: [], unknown: [], withData: [], tables: 0, context: "" };
      var errors = [], names = [];
      all.forEach(function (f) {
        var t = (f.text || "").replace(/^﻿/, "");
        if (/\.json$/i.test(f.name) || /^\s*\{/.test(t)) {
          var obj;
          try { obj = JSON.parse(t); } catch (e) { errors.push(f.name + " is not valid JSON."); return; }
          if (obj && (obj.tables || obj.volumes)) { merge(next, PB.loadReport(obj)); names.push(f.name); return; }
          if (obj && obj.kit) {
            var pr = obj.parameters || {};
            next.context = "Workspace " + (pr.workspaceName || "unknown") + ", read over " + (pr.days || "?") + " days, generated " + (obj.generatedUtc || "?") +
              ", " + (obj.readErrorCount || 0) + " read errors.";
            names.push(f.name); return;
          }
          errors.push(f.name + " holds no table volumes."); return;
        }
        var parsed = PB.parseTablesCsv(t);
        if (parsed.error) { errors.push(f.name + ": " + parsed.error); return; }
        merge(next, PB.loadReport({ tables: parsed.tables }));
        names.push(f.name);
      });
      next.file = names.join(" and ") + (zips.length ? " (from " + zips.map(function (z) { return z.name; }).join(", ") + ")" : "");
      if (!Object.keys(next.volumes).length && !next.unknown.length) {
        var d = $("report-status");
        if (d) d.innerHTML = "<p class=\"bad\">" + esc(errors.concat(next.context ? ["summary.json has run totals only. Add tables.csv for volumes per table."] : []).join(" ") ||
          "No table volumes found.") + "</p>" + (next.context ? "<p>" + esc(next.context) + "</p>" : "") + skipNote;
        return;
      }
      report = next;
      save(K_REPORT, report);
      renderPlan();
      if (errors.length) $("report-status").insertAdjacentHTML("beforeend", '<p class="bad">' + esc(errors.join(" ")) + "</p>");
      if (skipNote) $("report-status").insertAdjacentHTML("beforeend", skipNote);
    }).catch(function (e) {
      if (d0) d0.innerHTML = '<p class="bad">' + esc(e && e.message ? e.message : "The files could not be read.") + "</p>";
    });
  }
  var input = $("report-file");
  if (input) input.addEventListener("change", function () { importFiles(input.files); input.value = ""; });
  var folderInput = $("report-folder"), folderBtn = $("report-pick-folder");
  if (folderBtn && folderInput) folderBtn.addEventListener("click", function () { folderInput.click(); });
  if (folderInput) folderInput.addEventListener("change", function () { importFiles(folderInput.files); folderInput.value = ""; });
  var dropZone = $("report-drop");
  if (dropZone) {
    ["dragenter", "dragover"].forEach(function (t) {
      dropZone.addEventListener(t, function (ev) { ev.preventDefault(); dropZone.classList.add("over"); });
    });
    dropZone.addEventListener("dragleave", function () { dropZone.classList.remove("over"); });
    dropZone.addEventListener("drop", function (ev) {
      ev.preventDefault(); dropZone.classList.remove("over");
      var dt = ev.dataTransfer, items = dt && dt.items ? Array.prototype.slice.call(dt.items) : [];
      var entries = items.map(function (it) { return it.webkitGetAsEntry ? it.webkitGetAsEntry() : null; }).filter(Boolean);
      if (entries.length) {
        Promise.all(entries.map(function (en) { return filesFromEntry(en, 0); })).then(function (parts) { importFiles([].concat.apply([], parts)); });
      } else {
        importFiles(dt ? dt.files : []);
      }
    });
  }
  function merge(into, rep) {
    Object.keys(rep.volumes).forEach(function (t) { into.volumes[t] = (into.volumes[t] || 0) + rep.volumes[t]; });
    rep.sources.forEach(function (s) { if (into.sources.indexOf(s) < 0) into.sources.push(s); });
    rep.unknown.forEach(function (s) { if (into.unknown.indexOf(s) < 0) into.unknown.push(s); });
    (rep.withData || []).forEach(function (s) { if (into.withData.indexOf(s) < 0) into.withData.push(s); });
    into.tables += Object.keys(rep.volumes).length + rep.unknown.length;
  }

  /* ---- Prove: drift check ---- */
  var run = $("drift-run");
  if (run) run.addEventListener("click", function () {
    var out = $("drift-result");
    var flows;
    try { flows = JSON.parse($("drift-flows").value); } catch (e) { out.innerHTML = '<p class="bad">Paste the JSON the az command printed.</p>'; return; }
    var pf = $("drift-params").files && $("drift-params").files[0];
    var go = function (p, from) {
      var r = PB.driftCheck(flows, p);
      if (r.error) { out.innerHTML = '<p class="bad">' + esc(r.error) + "</p>"; return; }
      var list = function (xs) { return xs.map(function (x) { return "<code>" + esc(x) + "</code>"; }).join(", "); };
      out.innerHTML = r.ok
        ? '<p class="good"><b>No drift.</b> The rule\'s ' + r.actual + " dataflows match " + esc(from) + ".</p>"
        : '<p class="bad"><b>Drift.</b> The rule has ' + r.actual + " dataflows; " + esc(from) + " expects " + r.expected + ".</p>" +
          (r.missing.length ? "<p>In the plan, not on the rule: " + list(r.missing) + ".</p>" : "") +
          (r.extra.length ? "<p>On the rule, not in the plan: " + list(r.extra) + ".</p>" : "");
    };
    if (!pf) { go(plan(), "the plan in this browser"); return; }
    readFile(pf).then(function (t) {
      var obj;
      try { obj = JSON.parse(t); } catch (e) { out.innerHTML = '<p class="bad">' + esc(pf.name) + " is not valid JSON.</p>"; return; }
      go(PB.planFromParameters(obj), pf.name);
    });
  });

  wireExport();
  renderPlan();
})();
