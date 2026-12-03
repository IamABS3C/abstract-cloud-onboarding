
// Sentinel setup playbook: views, the chooser, filtering by the reader's choices, the parameters file.
// The page reads correctly before this runs: the build hides what the default choices (the form, Check Point) exclude.
(function () {
  "use strict";
  var W = window.SentinelWalkthrough;
  var D = JSON.parse(document.getElementById("wt-data").textContent);
  var KEY = "abstract-sentinel-playbook";
  var OPTS = { appMode: ["Existing", "CreateWithScript"], installContentHub: [false, true], createDestination: [false, true] };
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function load() { try { return JSON.parse(localStorage.getItem(KEY) || "null"); } catch (e) { return null; } }
  function save(s) { try { localStorage.setItem(KEY, JSON.stringify(s)); return true; } catch (e) { return false; } }
  function clear() { try { localStorage.removeItem(KEY); } catch (e) {} }

  var answers = clone(D.default);
  (function restore() {
    var s = load();
    if (!s || typeof s !== "object") return;
    if (typeof s.method === "string" && document.querySelector('input[name="method"][value="' + s.method + '"]')) answers.method = s.method;
    if (Array.isArray(s.sources)) {
      answers.sources = s.sources.filter(function (v) { return document.querySelector('input[name="source"][value="' + v + '"]'); }).concat(["anything-else"]);
    }
    Object.keys(OPTS).forEach(function (k) { if (s.opts && OPTS[k].indexOf(s.opts[k]) !== -1) answers.options[k] = s.opts[k]; });
    if (s.workspace === "new" || s.workspace === "existing") answers.options.workspace = s.workspace;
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
    var all = paramsFor(), p = {};
    D.param_map.forEach(function (e) { if (!same(all[e.parameter], e.default)) p[e.parameter] = all[e.parameter]; });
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
  var SEP = " \u203a ";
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
    var all = paramsFor(), rows = [];
    D.param_map.forEach(function (e) {
      var v = all[e.parameter];
      if (same(v, e.default) || !e.form.length) return;
      var val = typeof v === "boolean" ? (v ? "On" : "Off") : Array.isArray(v) ? (v.map(function (x) { return D.labels[x] || x; }).join(", ") || "None") : String(D.labels[v] || v);
      var f = e.parameter === "keyVaultMode" ? e.form[e.form.length - 1] : e.form[0];
      rows.push([f, val]);
    });
    return rows;
  }
  function esc(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }

  // ---- apply the choices to the page
  function apply() {
    document.querySelectorAll("[data-when]").forEach(function (el) {
      var ok = true;
      try { ok = W.applies(JSON.parse(el.getAttribute("data-when")), answers); } catch (e) { ok = true; }
      el.hidden = !ok;
    });
    document.querySelectorAll(".qs").forEach(function (st) {
      var n = st.querySelectorAll(".qstep:not([hidden])").length;
      var c = st.querySelector("[data-count]");
      if (c) c.textContent = n + (n === 1 ? " step" : " steps");
    });
    var i = 0;
    document.querySelectorAll(".qsteps>.qs").forEach(function (st) { if (!st.hidden) { i += 1; st.querySelector(".qn").textContent = i; } });
    var r = 0;   // the hero rail and the badge count the same visible stages
    document.querySelectorAll(".hrail .hstep").forEach(function (h) { if (!h.hidden) { r += 1; h.querySelector("b").textContent = r; } });
    var badge = document.getElementById("stagecount");
    if (badge) badge.textContent = r;
    document.querySelectorAll(".mtabs").forEach(function (t) {
      var b = Array.prototype.filter.call(t.querySelectorAll("button[data-m]"), function (x) { return x.getAttribute("data-m").split(" ").indexOf(answers.method) !== -1; })[0];
      if (b) pick(t, b);
    });
    var fs = document.getElementById("formset");
    if (fs) {
      fs.querySelector("tbody").innerHTML = baseRows().concat(formRows()).map(function (r) {
        return '<tr><td data-l="Tab and field">' + chipsHtml(r[0]) + '</td><td data-l="Set to">' + esc(r[1]) + "</td></tr>";
      }).join("");
    }
    var pv = document.querySelector("#paramsview code");
    if (pv) pv.textContent = JSON.stringify(paramsFile(), null, 2);
    document.querySelectorAll('input[name="method"]').forEach(function (r) { r.checked = r.value === answers.method; });
    document.querySelectorAll('input[name="source"]').forEach(function (r) { r.checked = answers.sources.indexOf(r.value) !== -1; });
    document.querySelectorAll('input[name="workspace"]').forEach(function (r) { r.checked = r.value === answers.options.workspace; });
    document.querySelectorAll('input[name="opt"]').forEach(function (r) { r.checked = answers.options[r.value] === OPTS[r.value][1]; });
  }
  function remember() {
    var ok = save({ method: answers.method, workspace: answers.options.workspace, sources: answers.sources.filter(function (s) { return s !== "anything-else"; }),
      opts: { appMode: answers.options.appMode, installContentHub: answers.options.installContentHub, createDestination: answers.options.createDestination } });
    var el = document.getElementById("chsaved");
    if (el) el.textContent = ok ? "Your choices are kept in this browser." : "Your choices last until you close this page.";
  }
  var ch = document.getElementById("chooser");
  if (ch) {
    ch.addEventListener("change", function (ev) {
      var t = ev.target;
      if (t.name === "method") answers.method = t.value;
      else if (t.name === "source") {
        answers.sources = Array.prototype.map.call(ch.querySelectorAll('input[name="source"]:checked'), function (x) { return x.value; }).concat(["anything-else"]);
      } else if (t.name === "opt") answers.options[t.value] = OPTS[t.value][t.checked ? 1 : 0];
      else if (t.name === "workspace") answers.options.workspace = t.value;
      remember(); apply();
    });
    document.getElementById("chreset").addEventListener("click", function () { answers = clone(D.default); clear(); apply(); });
  }

  // ---- views
  var backTo = null;
  function viewFor(hash) {
    var id = (hash || "").replace("#", "");
    if (id === "quick" || !id) return { view: "quick", anchor: null };
    if (D.views.indexOf(id) !== -1) return { view: id, anchor: null };
    var el = document.getElementById(id);
    if (el) { var v = el.closest("[data-view]"); if (v) return { view: v.getAttribute("data-view"), anchor: el }; }
    return { view: "quick", anchor: null };
  }
  function show() {
    var t = viewFor(location.hash);
    document.querySelectorAll("[data-view]").forEach(function (s) { s.hidden = s.getAttribute("data-view") !== t.view; });
    document.body.classList.toggle("quickmode", t.view === "quick");
    document.querySelectorAll("[data-tab]").forEach(function (a) {
      if (a.getAttribute("data-tab") === t.view) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    var pill = document.getElementById("backpill");
    pill.hidden = !(backTo && t.view !== "quick");
    if (t.view === "quick" && !t.anchor) backTo = null;
    document.querySelectorAll(".jump[open]").forEach(function (j) { j.open = false; });
    if (t.anchor) {
      var p = t.anchor;
      while (p) { if (p.tagName === "DETAILS") p.open = true; p = p.parentElement; }
      if (t.anchor.tagName === "LI" && t.anchor.firstElementChild && t.anchor.firstElementChild.tagName === "DETAILS") t.anchor.firstElementChild.open = true;
      t.anchor.scrollIntoView();
    } else window.scrollTo(0, 0);
  }
  document.addEventListener("click", function (ev) {
    var a = ev.target.closest("a[data-from]");
    if (a) { backTo = a.getAttribute("data-from"); return; }
    var q = ev.target.closest("#view-quick a[href^='#']");
    if (q && viewFor(q.getAttribute("href")).view !== "quick") {
      var from = q.closest(".qstep, .part");
      backTo = from ? from.id : "view-quick";
    }
  });
  document.getElementById("backpill").addEventListener("click", function (ev) {
    ev.preventDefault();
    var id = backTo || "q-steps";
    backTo = null;
    if (location.hash === "#" + id) show(); else location.hash = "#" + id;
  });

  // ---- tabs, copy, lightbox, downloads
  function pick(box, btn) {
    box.querySelectorAll(".tabs button").forEach(function (b) { b.setAttribute("aria-selected", b === btn ? "true" : "false"); });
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
  lb.addEventListener("click", function (ev) { if (ev.target === lb || ev.target.classList.contains("close")) lb.close(); });
  var qo = document.getElementById("qopen");
  if (qo) qo.addEventListener("click", function () {
    var open = qo.getAttribute("data-open") !== "1";
    document.querySelectorAll(".qsteps details").forEach(function (d) { d.open = open; });
    qo.setAttribute("data-open", open ? "1" : "0");
    qo.textContent = open ? "Close every step" : "Open every step";
  });
  window.addEventListener("beforeprint", function () { document.querySelectorAll("details").forEach(function (d) { d.open = true; }); });
  var links = document.querySelectorAll(".toc a");
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (en) {
        if (en.isIntersecting) links.forEach(function (a) { a.classList.toggle("on", a.getAttribute("href") === "#" + en.target.id); });
      });
    }, { rootMargin: "-130px 0px -70% 0px" });
    document.querySelectorAll(".view:not(#view-quick) .part").forEach(function (p) { io.observe(p); });
  }
  window.SentinelPlaybook = { paramsFile: paramsFile, formRows: formRows, baseRows: baseRows, answers: function () { return answers; }, set: function (a) { answers = a; apply(); } };
  window.addEventListener("hashchange", show);
  apply();
  show();
})();
