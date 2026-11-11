/* The guide steps' behaviour, ported from the guide's own script: Done marks kept in this browser, code tabs, copy, and the
   screenshot lightbox. The playbook's router and the rest of the page script are not touched. */
(function () {
  "use strict";
  if (typeof document === "undefined") return;
  var KEY = "abstract-playbook-done";
  function load() { try { return JSON.parse(window.localStorage.getItem(KEY) || "{}") || {}; } catch (e) { return {}; } }
  function save(s) { try { window.localStorage.setItem(KEY, JSON.stringify(s)); } catch (e) { /* storage off */ } }
  var state = load();

  document.querySelectorAll(".gd input[data-step]").forEach(function (b) {
    var id = b.getAttribute("data-step"), li = b.closest(".step");
    b.checked = !!state[id];
    if (li) li.classList.toggle("isdone", b.checked);
    b.addEventListener("change", function () {
      if (b.checked) state[id] = true; else delete state[id];
      save(state);
      if (li) li.classList.toggle("isdone", b.checked);
    });
  });

  document.querySelectorAll(".gd .tabs").forEach(function (t) {
    t.addEventListener("click", function (ev) {
      var btn = ev.target.closest("button[data-i]");
      if (!btn) return;
      t.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-selected", b === btn ? "true" : "false"); });
      t.parentElement.querySelectorAll(".pane").forEach(function (p) { p.hidden = p.getAttribute("data-i") !== btn.getAttribute("data-i"); });
    });
  });

  function selectText(c) {
    var r = document.createRange(); r.selectNodeContents(c.parentElement.querySelector("code"));
    var s = window.getSelection(); s.removeAllRanges(); s.addRange(r); c.textContent = "Selected: press Copy";
  }
  document.addEventListener("click", function (ev) {
    var c = ev.target.closest ? ev.target.closest(".gd .copy") : null;
    if (c) {
      var text = c.parentElement.querySelector("code").textContent;
      var done = function () { c.textContent = "Copied"; c.classList.add("ok"); setTimeout(function () { c.textContent = "Copy"; c.classList.remove("ok"); }, 1600); };
      try { navigator.clipboard.writeText(text).then(done, function () { selectText(c); }); } catch (e) { selectText(c); }
      return;
    }
    var z = ev.target.closest ? ev.target.closest(".gd .zoom") : null;
    var d = document.getElementById("lightbox");
    if (z && d) {
      d.querySelector("img").src = z.getAttribute("data-src");
      d.querySelector("img").alt = z.getAttribute("aria-label") || "";
      if (d.showModal) d.showModal();
    }
  });
  var lb = document.getElementById("lightbox");
  if (lb) lb.addEventListener("click", function (ev) { if (ev.target === lb) lb.close(); });

  /* Printing shows every code block: open the closed ones. */
  window.addEventListener("beforeprint", function () { document.querySelectorAll(".gd details.code").forEach(function (d) { d.open = true; }); });
})();
