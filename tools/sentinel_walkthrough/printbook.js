// Export PDF, shared by the two Sentinel guides. The reader ticks one or more methods and the
// optional sections; the page then builds a print book from the live page: a dark cover, one chapter per method (the
// method's steps, filtered and numbered as the page would show them, and Check it worked), then the chosen sections.
// "Save as PDF" prints it; the print stylesheet shows the book and nothing else. ?print=<method,...>&with=<section,...>
// opens the book directly (the ready-made PDFs are printed that way) and sets data-pb-ready on <html> when its pictures
// have loaded. The page supplies window.PrintbookAdapter.visible(element, method): whether an element belongs to a method.
(function () {
  "use strict";
  var cfgEl = document.getElementById("pb-data");
  if (!cfgEl) return;
  var C = JSON.parse(cfgEl.textContent);
  var book = document.getElementById("printbook");
  var panel = document.getElementById("pbpanel");
  function all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function esc(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
  function method(id) { return C.methods.filter(function (m) { return m.id === id; })[0]; }
  function section(id) { return C.sections.filter(function (s) { return s.id === id; })[0]; }
  function adapter() { return window.PrintbookAdapter || { visible: function () { return true; }, current: function () { return C.methods[0].id; } }; }

  // one chapter's copy of the page: what belongs to the method stays and shows, the rest goes
  function prep(node, m, prefix) {
    var A = adapter();
    all(C.marker, node).forEach(function (el) {
      if (!node.contains(el)) return;
      if (A.visible(el, m.key)) el.removeAttribute("hidden"); else el.parentNode.removeChild(el);
    });
    all(".files", node).forEach(function (f) {   // a downloads box shows when any of its files belongs to this method
      f.hidden = !all(".dls>li", f).some(function (li) { return !li.hidden; });
    });
    all(".mtabs", node).forEach(function (t) {   // every tab of a step prints, each under its label
      var labels = all(".tabs button", t).map(function (b) { return b.textContent; });
      all(".tabs", t).forEach(function (b) { b.parentNode.removeChild(b); });
      all(".pane", t).forEach(function (p, i) {
        p.hidden = false;
        if (labels.length > 1) p.insertAdjacentHTML("afterbegin", '<p class="pbtab">' + esc(labels[i] || "") + "</p>");
      });
    });
    all(".fdone,.fnav,.copy,.rail,.railh,.totop", node).forEach(function (e) { e.parentNode.removeChild(e); });
    all("details", node).forEach(function (d) { d.open = true; });
    all("img", node).forEach(function (i) { i.loading = "eager"; });
    all("[id]", node).forEach(function (e) { e.id = prefix + e.id; });
    var n = 0;
    all(".fstep", node).forEach(function (li) {
      if (li.hidden) { li.parentNode.removeChild(li); return; }
      n += 1;
      var f = li.querySelector(".fnum"); if (f) f.textContent = n;
    });
    var cn = node.querySelector(".chead .fnum"); if (cn) cn.textContent = n + 1;
    return n;
  }

  function build(ms, ss) {
    book.innerHTML = "";
    var logo = document.querySelector(".top .logo");
    var chosen = ms.map(function (id) { return method(id).label; });
    var extra = ss.map(function (id) { return section(id).label; });
    var cover = document.createElement("section");
    cover.className = "pbcover";
    cover.innerHTML = '<div class="pbbrand"></div><p class="pbeye">' + esc(C.eyebrow) + "</p><h1>" + esc(C.title) + "</h1>"
      + '<p class="pblede">' + esc(C.lede) + "</p>"
      + '<div class="pbwhat"><p class="pbk">In this PDF</p><ol>' + chosen.map(function (t) { return "<li>" + esc(t) + "</li>"; }).join("")
      + extra.map(function (t) { return '<li class="pbx">' + esc(t) + "</li>"; }).join("") + "</ol></div>"
      + '<p class="pbsrc">' + esc(C.site) + "</p>";
    if (logo) cover.querySelector(".pbbrand").appendChild(logo.cloneNode(true));
    book.appendChild(cover);
    ms.forEach(function (id, i) {
      var m = method(id);
      var ch = document.createElement("section");
      ch.className = "pbch";
      ch.setAttribute("data-pb-method", id);
      ch.innerHTML = '<p class="pbk">Method ' + (i + 1) + " of " + ms.length + "</p><h2>" + esc(m.label) + '</h2><p class="pblede2">' + esc(m.line) + "</p>";
      var steps = document.createElement("ol");
      steps.className = "flow";
      all(C.flow + " > .fstep").forEach(function (li) { steps.appendChild(li.cloneNode(true)); });
      ch.appendChild(steps);
      var chk = document.querySelector(C.check);
      if (chk) ch.appendChild(chk.cloneNode(true));
      prep(ch, m, "pb-" + id + "-");
      book.appendChild(ch);
    });
    ss.forEach(function (id) {
      var s = section(id);
      var sec = document.createElement("section");
      sec.className = "pbsec";
      sec.setAttribute("data-pb-section", id);
      sec.innerHTML = '<p class="pbk">' + esc(C.sectionKicker) + "</p><h2>" + esc(s.label) + "</h2>";
      s.ids.forEach(function (eid) {
        var el = document.getElementById(eid);
        if (el) sec.appendChild(el.cloneNode(true));
      });
      all("details", sec).forEach(function (d) { d.open = true; });
      all("img", sec).forEach(function (i) { i.loading = "eager"; });
      all("[id]", sec).forEach(function (e) { e.id = "pb-" + id + "-" + e.id; });
      book.appendChild(sec);
    });
    // links in the book point at the published guide, whatever copy is printed (a local copy would put its own file
    // paths in the PDF); a link within the page has no target in the book, so it keeps its text and loses the link
    all("a[href]", book).forEach(function (a) {
      var h = a.getAttribute("href");
      if (h.charAt(0) === "#") { a.removeAttribute("href"); return; }
      try { a.setAttribute("href", new URL(h, C.site).href); } catch (e) { a.removeAttribute("href"); }
    });
    document.documentElement.setAttribute("data-pb-methods", ms.join(","));
    document.documentElement.setAttribute("data-pb-sections", ss.join(","));
    return Promise.all(all("img", book).map(function (i) {
      return i.complete && i.naturalWidth ? 1 : new Promise(function (r) { i.onload = i.onerror = r; setTimeout(r, 15000); });
    }));
  }

  function chosen() {
    return {
      ms: all('input[name="pbm"]:checked', panel).map(function (x) { return x.value; }),
      ss: all('input[name="pbs"]:checked', panel).map(function (x) { return x.value; })
    };
  }
  function preview(on) { document.body.classList.toggle("pbmode", on); if (on) window.scrollTo(0, 0); }
  function sync() {
    var c = chosen(), ok = c.ms.length > 0;
    all("[data-pb-go]", panel).forEach(function (b) { b.disabled = !ok; });
    var n = document.getElementById("pbcount");
    if (n) n.textContent = ok ? c.ms.length + (c.ms.length === 1 ? " method" : " methods") + (c.ss.length ? " and " + c.ss.length + (c.ss.length === 1 ? " section" : " sections") : "") : "Tick at least one method.";
  }
  if (panel) {
    panel.addEventListener("change", sync);
    panel.addEventListener("click", function (ev) {
      var b = ev.target.closest("[data-pb-go]");
      if (b) {
        var c = chosen();
        if (!c.ms.length) return;
        build(c.ms, c.ss).then(function () {
          if (panel.close) panel.close();
          preview(true);
          if (b.getAttribute("data-pb-go") === "print") setTimeout(function () { window.print(); }, 50);
        });
        return;
      }
      if (ev.target === panel || ev.target.closest(".pbclose")) panel.close();
    });
  }
  document.addEventListener("click", function (ev) {
    if (ev.target.closest("[data-pb-open]") && panel) {
      var cur = adapter().current();
      all('input[name="pbm"]', panel).forEach(function (x) { if (!document.body.classList.contains("pbmode")) x.checked = x.value === cur; });
      sync();
      if (panel.showModal) panel.showModal();
      ev.preventDefault();
      return;
    }
    if (ev.target.closest("[data-pb-back]")) { preview(false); return; }
    if (ev.target.closest("[data-pb-print]")) window.print();
  });
  window.addEventListener("beforeprint", function () {   // printing the page without the panel prints the method on screen
    if (!document.body.classList.contains("pbmode") || !book.children.length) build([adapter().current()], []);
  });

  var q = new URLSearchParams(location.search);
  if (q.has("print")) {
    var ms = q.get("print").split(",").filter(method);
    var ss = (q.get("with") || "").split(",").filter(section);
    if (!ms.length) ms = [adapter().current()];
    build(ms, ss).then(function () { return document.fonts ? document.fonts.ready : 1; }).then(function () {
      preview(true);
      document.documentElement.setAttribute("data-pb-ready", "1");
    });
  }
  window.Printbook = { build: build };
})();
