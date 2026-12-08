// Sentinel setup playbook: one guided flow. The method cards and the Options choose the steps; this script filters the
// page by those choices, renumbers the steps 1 to N, keeps the rail, the Next links and the step counts in step, and
// builds the parameters file. The page reads correctly before this runs: the build hides what the default choices
// (the Deploy to Azure form, CEF sources) exclude and numbers their steps.
(function () {
  "use strict";
  var W = window.SentinelWalkthrough;
  var D = JSON.parse(document.getElementById("wt-data").textContent);
  var KEY = "abstract-sentinel-playbook", TICKS = "abstract-sentinel-playbook-done";
  var OPTS = { appMode: ["Existing", "CreateWithScript"], installContentHub: [false, true], createDestination: [false, true] };
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function load(k) { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch (e) { return null; } }
  function save(k, s) { try { localStorage.setItem(k, JSON.stringify(s)); return true; } catch (e) { return false; } }
  function clear(k) { try { localStorage.removeItem(k); } catch (e) {} }
  function all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  var byHash = {};
  Object.keys(D.cards).forEach(function (m) { byHash[D.cards[m]] = m; });
  Object.keys(D.oldHash || {}).forEach(function (h) { if (!byHash[h] && isMethodName(D.oldHash[h])) byHash[h] = D.oldHash[h]; });   // links to the earlier method cards
  function isMethodName(m) { return Object.prototype.hasOwnProperty.call(D.cards, m); }
  function isMethod(m) { return Object.prototype.hasOwnProperty.call(D.cards, m); }

  var answers = clone(D.default);
  (function restore() {
    var s = load(KEY);
    if (!s || typeof s !== "object") return;
    var meth = D.old[s.method] || s.method;   // a method the earlier page offered without a card opens the card that replaced it
    if (typeof meth === "string" && isMethod(meth)) answers.method = meth;
    if (Array.isArray(s.sources)) {
      var known = Object.keys(D.srcLabels);
      answers.sources = s.sources.filter(function (v) { return v !== D.catchall && known.indexOf(v) !== -1; }).concat([D.catchall]);
    }
    Object.keys(OPTS).forEach(function (k) { if (s.opts && OPTS[k].indexOf(s.opts[k]) !== -1) answers.options[k] = s.opts[k]; });
    if (s.workspace === "new" || s.workspace === "existing") answers.options.workspace = s.workspace;
  })();
  (function fromHash() {   // a link can open a method: #form, #azure-cli, #bicep, #by-hand-portal, #by-hand-cli
    var h = (window.location && location.hash || "").replace("#", "");
    if (byHash[h]) answers.method = byHash[h];
  })();

  // ---- template parameters from the answers (same rules as params_for and params_file in model.py)
  function get(path) { return W.get(answers, path); }
  function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }
  function paramsFor() {
    var out = {};
    D.param_map.forEach(function (e) {
      var v = get(e.from), p = e.parameter;
      if (e.op === "copy") out[p] = clone(v === undefined ? null : v);
      else if (e.op === "eq") out[p] = v === e.value;
      else if (e.op === "has") out[p] = (v || []).indexOf(e.value) !== -1;
      else if (e.op === "lake_table") out[p] = v ? e.value : "";
      else if (e.op === "if_lake") out[p] = get("options.lake") ? (v || []).slice() : [];
      else if (e.op === "sources") out[p] = v.filter(function (s) { return s !== "anything-else"; });
      else if (e.op === "families") {
        var want = (v || []).slice();
        answers.sources.forEach(function (s) { if (e.family_only[s]) want.push(e.family_only[s]); });
        out[p] = e.family_order.filter(function (f) { return want.indexOf(f) !== -1; });
      }
    });
    return out;
  }
  function paramsFile() {
    var all_ = paramsFor(), p = {};
    D.param_map.forEach(function (e) { if (!same(all_[e.parameter], e.default)) p[e.parameter] = all_[e.parameter]; });
    if (answers.options.workspace === "existing") p.workspaceName = "<your-sentinel-workspace>";
    p.principalId = D.app;
    if (answers.options.appMode === "CreateWithScript") { delete p.principalId; p.appManagedIdentityResourceId = D.identity; }
    if (answers.options.createDestination) {
      p.abstractVendorAccountId = D.vendor;
      if (answers.options.appMode !== "CreateWithScript") p.abstractClientId = D.client;
    }
    var params = {};
    Object.keys(p).forEach(function (k) { params[k] = { value: p[k] }; });
    return { "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#", contentVersion: "1.0.0.0", parameters: params };
  }
  var SEP = " › ";
  function baseRows() {
    var ws = answers.options.workspace === "existing" ? "Use existing, then pick your workspace" : "Create new";
    var app = answers.options.appMode === "CreateWithScript" ? "Create it with a deployment script"
      : "Pick or register, then pick the app you registered by its name. Or choose Enter the Object ID and paste the service principal Object ID";
    return [["Basics" + SEP + "Resource group and Region", "Your resource group and its region"], ["Basics" + SEP + "Log Analytics workspace", ws],
      ["Abstract app" + SEP + "How to identify the Abstract app", app]];
  }
  function chipsHtml(path) {
    return '<span class="where inl">' + path.split(SEP).map(function (x) { return "<span>" + esc(x) + "</span>"; }).join('<span class="sep" aria-hidden="true"></span>') + "</span>";
  }
  function formRows() {
    var all_ = paramsFor(), rows = [];
    D.param_map.forEach(function (e) {
      var v = all_[e.parameter];
      if (same(v, e.default) || !e.form.length) return;
      var val = typeof v === "boolean" ? (v ? "On" : "Off") : Array.isArray(v) ? (v.map(function (x) { return D.labels[x] || x; }).join(", ") || "None") : String(D.labels[v] || v);
      var f = e.parameter === "keyVaultMode" ? e.form[e.form.length - 1] : e.form[0];
      if (e.parameter === "excludeAsimFromAbstractTable") { f = "Data collection" + SEP + "Fallback table"; val = D.fallback; }
      rows.push([f, val]);
    });
    return rows;
  }
  function esc(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }

  // ---- the flow: which steps, in what order (same rule as flow_ids and options_summary in page.py)
  function flowFor(a) { return D.steps.filter(function (s) { return W.applies(s.when, a); }).map(function (s) { return s.id; }); }
  function summary(a) {
    var vend = a.sources.filter(function (s) { return s !== D.catchall; }).map(function (s) { return D.srcLabels[s] || s; });
    var o = a.options;
    var out = ["Vendors: " + (vend.join(", ") || "none, everything goes to AbstractEventLogs_CL"),
      "Workspace: " + (o.workspace === "existing" ? "use an existing one" : "create a new one")];
    if (D.templated.indexOf(a.method) !== -1) {
      var ex = D.extras.filter(function (e) { return o[e[0]] === e[1]; }).map(function (e) { return e[2]; });
      out.push("The template also: " + (ex.length ? ex.join(", ") : "nothing extra"));
    }
    return out.join(" · ");
  }
  var titles = {};
  var ownTitles = {};
  D.steps.forEach(function (s) { titles[s.id] = s.title; ownTitles[s.id] = s.titles || {}; });

  // ---- apply the choices to the page
  function apply() {
    all("[data-when]").forEach(function (el) {
      var ok = true;
      try { ok = W.applies(JSON.parse(el.getAttribute("data-when")), answers); } catch (e) { ok = true; }
      el.hidden = !ok;
    });
    var ids = flowFor(answers);
    ids.forEach(function (id, i) {
      var li = document.getElementById("s-" + id);
      if (li) {
        var n = li.querySelector(".fnum"); if (n) n.textContent = i + 1;
        var nx = li.querySelector(".nextlink");
        if (nx) {
          var to = i + 1 < ids.length ? ids[i + 1] : null;
          nx.setAttribute("href", to ? "#s-" + to : "#check");
          nx.querySelector("span").textContent = to ? (ownTitles[to][answers.method] || titles[to]) : "Check it worked";
        }
      }
      var r = document.querySelector('.rail li[data-step="' + id + '"] b');
      if (r) r.textContent = i + 1;
    });
    ["checknum", "railcheck"].forEach(function (k) { var e = document.getElementById(k); if (e) e.textContent = ids.length + 1; });
    all("[data-count-for]").forEach(function (b) { b.textContent = flowFor(Object.assign(clone(answers), { method: b.getAttribute("data-count-for") })).length + 1; });
    var os = document.getElementById("optsum");
    if (os) os.textContent = summary(answers);
    all(".mtabs").forEach(function (t) {
      var b = all("button[data-m]", t).filter(function (x) { return x.getAttribute("data-m").split(" ").indexOf(answers.method) !== -1; })[0];
      if (b) pick(t, b);
    });
    all(".formset").forEach(function (fs) {
      var tb = fs.querySelector("tbody");
      if (tb) tb.innerHTML = baseRows().concat(formRows()).map(function (r) {
        return '<tr><td data-l="Tab and field">' + chipsHtml(r[0]) + '</td><td data-l="Set to">' + esc(r[1]) + "</td></tr>";
      }).join("");
    });
    all(".paramsview code").forEach(function (pv) { pv.textContent = JSON.stringify(paramsFile(), null, 2); });
    all('input[name="method"]').forEach(function (r) { r.checked = r.value === answers.method; });
    all('input[name="source"]').forEach(function (r) { r.checked = answers.sources.indexOf(r.value) !== -1; });
    all('input[name="workspace"]').forEach(function (r) { r.checked = r.value === answers.options.workspace; });
    all('input[name="opt"]').forEach(function (r) { r.checked = answers.options[r.value] === OPTS[r.value][1]; });
    var ticks = load(TICKS) || {};
    all("input[data-tick]").forEach(function (c) { c.checked = !!ticks[c.getAttribute("data-tick")]; });
    all(".rail li[data-step]").forEach(function (li) { li.classList.toggle("ticked", !!ticks[li.getAttribute("data-step")]); });
    all(".fstep").forEach(function (li) { li.classList.toggle("ticked", !!ticks[li.id.slice(2)]); });
    all(".files").forEach(function (f) { f.hidden = !all(".dls>li", f).some(function (li) { return !li.hidden; }); });
  }
  function remember() {
    var ok = save(KEY, { method: answers.method, workspace: answers.options.workspace, sources: answers.sources.filter(function (s) { return s !== D.catchall; }),
      opts: { appMode: answers.options.appMode, installContentHub: answers.options.installContentHub, createDestination: answers.options.createDestination } });
    var el = document.getElementById("chsaved");
    if (el) el.textContent = ok ? "Your choices are kept in this browser." : "Your choices last until you close this page.";
  }
  function setHash() {
    try { if (window.history && history.replaceState) history.replaceState(null, "", "#" + D.cards[answers.method]); } catch (e) {}
  }
  var ch = document.getElementById("chooser");
  if (ch) {
    ch.addEventListener("change", function (ev) {
      var t = ev.target;
      if (t.name === "method") { answers.method = t.value; setHash(); }
      else if (t.name === "source") {
        answers.sources = all('input[name="source"]:checked', ch).map(function (x) { return x.value; }).concat([D.catchall]);
      } else if (t.name === "opt") answers.options[t.value] = OPTS[t.value][t.checked ? 1 : 0];
      else if (t.name === "workspace") answers.options.workspace = t.value;
      remember(); apply();
    });
    var rs = document.getElementById("chreset");
    if (rs) rs.addEventListener("click", function () { answers = clone(D.default); clear(KEY); setHash(); apply(); });
  }
  document.addEventListener("change", function (ev) {
    var c = ev.target;
    if (!c || !c.getAttribute || c.getAttribute("data-tick") === null) return;
    var ticks = load(TICKS) || {};
    if (c.checked) ticks[c.getAttribute("data-tick")] = true; else delete ticks[c.getAttribute("data-tick")];
    save(TICKS, ticks); apply();
  });

  // ---- anchors: a method name picks the method; any other anchor opens what holds it and scrolls there
  function show() {
    var id = (location.hash || "").replace("#", "");
    if (byHash[id]) {
      if (answers.method !== byHash[id]) { answers.method = byHash[id]; remember(); apply(); }
      return;
    }
    id = D.moved[id] || id;
    var el = id && document.getElementById(id);
    if (!el) return;
    var p = el;
    while (p) { if (p.tagName === "DETAILS") p.open = true; p = p.parentElement; }
    if (el.tagName === "DETAILS") el.open = true;
    el.scrollIntoView();
  }

  // ---- tabs, copy, lightbox, downloads
  function pick(box, btn) {
    all(".tabs button", box).forEach(function (b) { b.setAttribute("aria-selected", b === btn ? "true" : "false"); });
    Array.prototype.forEach.call(box.children, function (p) { if (p.classList.contains("pane")) p.hidden = p.getAttribute("data-i") !== btn.getAttribute("data-i"); });
  }
  document.addEventListener("click", function (ev) {
    var tb = ev.target.closest(".mtabs .tabs button");
    if (tb) { pick(tb.closest(".mtabs"), tb); return; }
    var c = ev.target.closest(".copy");
    if (c) {
      var text = c.parentElement.querySelector("code").textContent;
      var done = function () { c.textContent = "Copied"; c.classList.add("ok"); setTimeout(function () { c.textContent = "Copy"; c.classList.remove("ok"); }, 1600); };
      try { navigator.clipboard.writeText(text).then(done, function () { selectText(c); }); } catch (e) { selectText(c); }
      return;
    }
    var z = ev.target.closest(".zoom");
    if (z) {
      var d = document.getElementById("lightbox");
      d.querySelector("img").src = z.getAttribute("data-src");
      d.querySelector("img").alt = z.getAttribute("aria-label");
      if (d.showModal) d.showModal();
      return;
    }
    var b = ev.target.closest("[data-build='parameters']");
    if (b) {
      var blob = new Blob([JSON.stringify(paramsFile(), null, 2) + "\n"], { type: "application/json" });
      var u = URL.createObjectURL(blob), l = document.createElement("a");
      l.href = u; l.download = "abstract.parameters.json"; document.body.appendChild(l); l.click(); l.remove();
      setTimeout(function () { URL.revokeObjectURL(u); }, 1000);
    }
  });
  function selectText(c) {
    var r = document.createRange(); r.selectNodeContents(c.parentElement.querySelector("code"));
    var s = window.getSelection(); s.removeAllRanges(); s.addRange(r); c.textContent = "Selected";
  }
  var lb = document.getElementById("lightbox");
  if (lb && lb.addEventListener) lb.addEventListener("click", function (ev) { if (ev.target === lb || ev.target.classList.contains("close")) lb.close(); });
  window.addEventListener("beforeprint", function () { all("details").forEach(function (d) { d.open = true; }); });
  // the rail marks the step in view
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (en) {
        if (en.isIntersecting) all(".rail li[data-step]").forEach(function (li) { li.classList.toggle("on", "s-" + li.getAttribute("data-step") === en.target.id); });
      });
    }, { rootMargin: "-140px 0px -65% 0px" });
    all(".fstep").forEach(function (p) { io.observe(p); });
  }
  window.PrintbookAdapter = {   // Export PDF: an element belongs to a method when its condition holds with that method chosen
    visible: function (el, meth) {
      var w = el.getAttribute("data-when");
      return !w || W.applies(JSON.parse(w), Object.assign(clone(answers), { method: meth }));
    },
    current: function () { return D.cards[answers.method]; }
  };
  window.SentinelPlaybook = { paramsFile: paramsFile, formRows: formRows, baseRows: baseRows, flow: flowFor, summary: summary,
    answers: function () { return answers; }, set: function (a) { answers = a; apply(); } };
  window.addEventListener("hashchange", show);
  apply();
  show();
})();
