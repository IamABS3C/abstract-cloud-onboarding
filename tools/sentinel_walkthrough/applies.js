// Evaluates a walkthrough.json condition (applies_when, shown_when, a download's applies_when) against the reader's
// answers. Same rules as applies() in model.py; tools/templates/tests/test_sentinel_walkthrough.py runs both on a matrix.
// Works as a classic browser script, an ES module or CommonJS: it always sets globalThis.SentinelWalkthrough, and also
// module.exports where that exists. No dependencies.
(function (root) {
  "use strict";
  function get(answers, path) {
    var cur = answers;
    var parts = path.split(".");
    for (var i = 0; i < parts.length; i++) {
      cur = cur !== null && typeof cur === "object" && !Array.isArray(cur) ? cur[parts[i]] : undefined;
    }
    return cur;
  }
  function applies(cond, answers) {
    if (cond === true || cond === null || cond === undefined) return true;
    if (cond === false) return false;
    var keys = typeof cond === "object" && !Array.isArray(cond) ? Object.keys(cond) : [];
    if (keys.length !== 1) throw new Error("bad condition " + JSON.stringify(cond));
    var k = keys[0], v = cond[k];
    if (k === "all") return v.every(function (c) { return applies(c, answers); });
    if (k === "any") return v.some(function (c) { return applies(c, answers); });
    if (k === "not") return !applies(v, answers);
    if (k === "nonempty") { var n = get(answers, v); return Array.isArray(n) ? n.length > 0 : !!n; }
    var x = get(answers, k);
    if (Array.isArray(x)) return x.some(function (i) { return v.indexOf(i) !== -1; });
    return v.indexOf(x) !== -1;
  }
  var api = { applies: applies, get: get };
  root.SentinelWalkthrough = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
