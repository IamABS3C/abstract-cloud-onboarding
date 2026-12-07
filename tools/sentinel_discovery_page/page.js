/* Sentinel Discovery page: pick a method card, show that method's steps numbered 1..n, copy, lightbox. */
(function () {
  "use strict";
  function all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  var cards = all('.cards input[name="method"]');
  var byHash = {};
  cards.forEach(function (c) { byHash[c.getAttribute("data-hash")] = c.value; });
  var oldEl = document.getElementById("old-hashes");   // links to the methods the earlier page offered
  if (oldEl) {
    var old = JSON.parse(oldEl.textContent);
    Object.keys(old).forEach(function (h) { var to = cards.filter(function (c) { return c.getAttribute("data-hash") === old[h]; })[0]; if (to && !byHash[h]) byHash[h] = to.value; });
  }
  function current() { var c = cards.filter(function (x) { return x.checked; })[0]; return c ? c.value : cards[0].value; }
  function has(el, m) { return (" " + el.getAttribute("data-m") + " ").indexOf(" " + m + " ") >= 0; }
  function apply() {
    var m = current(), n = 0;
    all("[data-m]").forEach(function (el) { el.hidden = !has(el, m); });
    all(".fstep").forEach(function (li) {
      if (li.hidden) return;
      n += 1;
      var num = li.querySelector(".fnum"); if (num) num.textContent = n;
      var r = document.querySelector('.rail li[data-step="' + li.id + '"] b'); if (r) r.textContent = n;
    });
    var cn = document.getElementById("checknum"); if (cn) cn.textContent = n + 1;
    var rc = document.getElementById("railcheck"); if (rc) rc.textContent = n + 1;
    var steps = all(".fstep").filter(function (li) { return !li.hidden; });
    steps.forEach(function (li, i) {
      var a = li.querySelector(".nextlink"); if (!a) return;
      var nx = steps[i + 1];
      a.setAttribute("href", "#" + (nx ? nx.id : "check"));
      a.querySelector("span").textContent = nx ? nx.querySelector("h3").textContent : "Check it worked";
    });
  }
  cards.forEach(function (c) {
    c.addEventListener("change", function () {
      apply();
      if (history.replaceState) history.replaceState(null, "", "#" + c.getAttribute("data-hash"));
    });
  });
  function show() {
    var h = decodeURIComponent((location.hash || "").slice(1));
    if (byHash[h]) {
      cards.forEach(function (c) { c.checked = c.value === byHash[h]; });
      apply();
      return;
    }
    var el = h && document.getElementById(h);
    if (!el) return;
    var p = el;
    while (p) { if (p.tagName === "DETAILS") p.open = true; p = p.parentElement; }
    el.scrollIntoView();
  }
  document.addEventListener("click", function (ev) {
    var tb = ev.target.closest(".mtabs .tabs button");
    if (tb) {
      var box = tb.closest(".mtabs");
      all(".tabs button", box).forEach(function (b) { b.setAttribute("aria-selected", b === tb ? "true" : "false"); });
      Array.prototype.forEach.call(box.children, function (p) { if (p.classList.contains("pane")) p.hidden = p.getAttribute("data-i") !== tb.getAttribute("data-i"); });
      return;
    }
    var c = ev.target.closest(".copy");
    if (c) {
      var text = c.parentElement.querySelector("code").textContent;
      var done = function () { c.textContent = "Copied"; setTimeout(function () { c.textContent = "Copy"; }, 1600); };
      try { navigator.clipboard.writeText(text).then(done, function () {}); } catch (e) { /* the text stays selectable */ }
      return;
    }
    var z = ev.target.closest(".zoom");
    if (z) {
      var d = document.getElementById("lightbox");
      d.querySelector("img").src = z.getAttribute("data-src");
      d.querySelector("img").alt = z.getAttribute("aria-label");
      if (d.showModal) d.showModal();
    }
  });
  var lb = document.getElementById("lightbox");
  if (lb) lb.addEventListener("click", function (ev) { if (ev.target === lb || ev.target.classList.contains("close")) lb.close(); });
  all("[data-tick]").forEach(function (t) {
    t.addEventListener("change", function () {
      var li = document.getElementById(t.getAttribute("data-tick")); if (li) li.classList.toggle("ticked", t.checked);
    });
  });
  window.PrintbookAdapter = {   // Export PDF: an element belongs to a method when its data-m names it
    visible: function (el, m) { return has(el, m); },
    current: function () { var c = cards.filter(function (x) { return x.checked; })[0] || cards[0]; return c.getAttribute("data-hash"); }
  };
  window.addEventListener("hashchange", show);
  apply();
  show();
})();
