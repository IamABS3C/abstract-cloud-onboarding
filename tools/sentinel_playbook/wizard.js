/* Build your deployment: the route menu, the fields each route needs, and the commands and files that deploy it.
   Reads window.WIZARD, the JSON tools.sentinel_wizards.export.dashboard_data() returns (tools/sentinel_wizards/CONTRACT.md).
   The generators are pure functions on window.WZ (and module.exports under node, for the tests); the page wiring at the end
   runs only in a browser. Nothing here calls the network. A secret is never written into a command or a file: the command
   asks for it when it runs. */
(function (root, factory) {
  var api = factory(root);
  if (typeof module === "object" && module.exports) module.exports = api;
  root.WZ = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function (root) {
  "use strict";

  var PARAMS_SCHEMA = "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#";
  // ARM expressions a template uses as a default, said in words. The playbook's print summary (views/wizard.py) uses the same map.
  var EXPR_WORDS = {
    "[resourceGroup().location]": "the resource group's region",
    "[resourceGroup().name]": "this resource group",
    "[subscription().subscriptionId]": "this subscription",
    "[utcNow()]": "the time of the deployment",
  };

  function esc(s) {
    return String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  // An attribute, escaped. Writing id attributes through it keeps the page's id scan (which reads this script too) to real ids.
  function att(name, v) { return " " + name + '="' + esc(v) + '"'; }
  function isExpr(v) { return typeof v === "string" && /^\[[\s\S]*\]$/.test(v) && v.slice(0, 2) !== "[["; }
  function canon(v) {
    if (Array.isArray(v)) return v.map(canon);
    if (v && typeof v === "object") { var o = {}; Object.keys(v).sort().forEach(function (k) { o[k] = canon(v[k]); }); return o; }
    return v;
  }
  function same(a, b) { return JSON.stringify(canon(a)) === JSON.stringify(canon(b)); }
  function isEmptyDefault(d) {
    return d === null || d === undefined || d === "" || (Array.isArray(d) && !d.length) || (typeof d === "object" && d && !Array.isArray(d) && !Object.keys(d).length);
  }
  function defaultWords(f) {
    var d = f.default;
    if (d === null || d === undefined || d === "") return "";
    if (isExpr(d)) return EXPR_WORDS[d] || "set by the template";
    if (typeof d === "boolean") return d ? "on" : "off";
    if (typeof d === "object") return JSON.stringify(d);
    return String(d);
  }

  /* ---- the route model ---- */
  function routeIndex(data) {
    var by = {};
    ((data && data.routes) || []).forEach(function (r) { by[r.id] = r; });
    return by;
  }
  // Every field the route shows, in step order, each once.
  function fieldOrder(route) {
    var seen = {}, out = [];
    (route.steps || []).forEach(function (s) {
      (s.fields || []).forEach(function (n) { if (!seen[n] && route.fields && route.fields[n]) { seen[n] = true; out.push(n); } });
    });
    Object.keys(route.fields || {}).forEach(function (n) { if (!seen[n]) { seen[n] = true; out.push(n); } });
    return out;
  }
  function badges(route) {
    var b = [];
    if (route.recommended) b.push({ cls: "rec", text: "Recommended" });
    if (route.kind === "cli") b.push({ cls: "cli", text: "CLI only" });
    if (route.kind === "steps") b.push({ cls: "steps", text: "Steps" });
    if (route.preview || /push/.test(route.id || "")) b.push({ cls: "pre", text: "Preview" });
    return b;
  }

  /* ---- values: what the inputs hold (strings, booleans) and what they mean ---- */
  // A secret field's value is whether the command asks for it (true/false); its text is never held.
  function initialValue(f) {
    if (f.secret) return !!(f.required || f.showIf);
    if (f.type === "bool") return f.default === true;
    var d = f.default;
    if (d === null || d === undefined || isExpr(d)) return "";
    if (f.type === "array" && f.allowed && f.allowed.length) return JSON.stringify(Array.isArray(d) ? d : []);
    if (f.type === "array" || f.type === "object") return isEmptyDefault(d) ? "" : JSON.stringify(d);
    return String(d);
  }
  function initialValues(route) {
    var v = {};
    fieldOrder(route).forEach(function (n) { v[n] = initialValue(route.fields[n]); });
    return v;
  }
  function exampleValue(f) {
    if (f.example === null || f.example === undefined) return null;
    if (f.type === "bool") return /^(true|on|yes)$/i.test(String(f.example));
    return String(f.example);
  }
  // -> {empty} | {value} | {error}
  function parse(f, raw) {
    if (f.type === "bool") return { value: raw === true || raw === "true" };
    var s = raw === null || raw === undefined ? "" : String(raw);
    if (f.type !== "string" && f.type !== "securestring") s = s.trim();
    if (s === "") return { empty: true };
    if (f.type === "int") {
      if (!/^-?\d+$/.test(s)) return { error: "Enter a whole number." };
      var n = Number(s);
      if (typeof f.min === "number" && n < f.min) return { error: "Use " + f.min + " or more." };
      if (typeof f.max === "number" && n > f.max) return { error: "Use " + f.max + " or less." };
      return { value: n };
    }
    if (f.type === "array" || f.type === "object") {
      var v;
      try { v = JSON.parse(s); } catch (e) { return { error: f.type === "array" ? 'Enter a JSON list, such as ["okta"].' : 'Enter a JSON object, such as {"env": "prod"}.' }; }
      if (f.type === "array" && !Array.isArray(v)) return { error: 'Enter a JSON list, in square brackets, such as ["okta"].' };
      if (f.type === "object" && (!v || typeof v !== "object" || Array.isArray(v))) return { error: 'Enter a JSON object, in braces, such as {"env": "prod"}.' };
      if (f.type === "array" && f.allowed && f.allowed.length) {
        var ok = f.allowed.map(function (a) { return a.value; });
        var bad = v.filter(function (x) { return ok.indexOf(x) < 0; });
        if (bad.length) return { error: "Not one of the listed values: " + bad.join(", ") + "." };
      }
      return { value: v };
    }
    if (f.allowed && f.allowed.length && !f.allowed.some(function (a) { return a.value === s; })) return { error: "Pick one of the listed values." };
    return { value: s };
  }

  /* ---- what shows: the depth switch and showIf ---- */
  function effective(route, name, values, mode, depth) {
    if (route.fixed && Object.prototype.hasOwnProperty.call(route.fixed, name)) return route.fixed[name];
    var f = route.fields && route.fields[name];
    if (!f) return undefined;
    if ((depth || 0) > 8 || !visible(route, name, values, mode, (depth || 0) + 1)) return f.default;
    var p = parse(f, values[name]);
    return p.empty || p.error ? f.default : p.value;
  }
  function visible(route, name, values, mode, depth) {
    var f = route.fields[name];
    if (!f) return false;
    if (f.advanced && mode !== "all") return false;
    if (f.showIf) {
      // A list in showIf means any of its values (the field it reads is a string with allowed values, never an array).
      return Object.keys(f.showIf).every(function (k) {
        var want = f.showIf[k], have = effective(route, k, values, mode, depth);
        return Array.isArray(want) ? want.some(function (w) { return same(have, w); }) : same(have, want);
      });
    }
    return true;
  }

  // required, or requiredIf: required only while every listed field holds that value (as showIf reads them).
  function isRequired(route, name, values, mode) {
    var f = route.fields[name];
    if (!f) return false;
    if (f.required) return true;
    if (!f.requiredIf) return false;
    return Object.keys(f.requiredIf).every(function (k) { return same(effective(route, k, values, mode), f.requiredIf[k]); });
  }
  function conditionWords(route, cond) {
    return Object.keys(cond).map(function (k) {
      var other = (route.fields[k] && route.fields[k].label) || k, v = cond[k];
      return other + " is " + (typeof v === "boolean" ? (v ? "on" : "off") : String(v));
    }).join(" and ");
  }

  /* ---- the deployment the inputs describe ---- */
  // {params: [{name, value, fixed}], secrets: [{name, label, envVar, psVar}], errors: {name: text}, missing: [label]}
  function deployment(route, values, mode) {
    var out = { params: [], secrets: [], errors: {}, missing: [] };
    var fixed = route.fixed || {};
    Object.keys(fixed).forEach(function (k) { out.params.push({ name: k, value: fixed[k], fixed: true }); });
    fieldOrder(route).forEach(function (n) {
      if (Object.prototype.hasOwnProperty.call(fixed, n)) return;
      var f = route.fields[n];
      if (!visible(route, n, values, mode)) return;
      var req = isRequired(route, n, values, mode);
      if (f.secret) {
        if (values[n]) out.secrets.push({ name: n, label: f.label || n, envVar: envName(n), psVar: psName(n) });
        else if (req) { out.missing.push(f.label || n); out.errors[n] = "Required: tick it so the command asks for it."; }
        return;
      }
      var p = parse(f, values[n]);
      if (p.error) { out.errors[n] = p.error; return; }
      if (p.empty) { if (req) { out.missing.push(f.label || n); out.errors[n] = "Required."; } return; }
      if (same(p.value, f.default)) return;
      out.params.push({ name: n, value: p.value, fixed: false });
    });
    return out;
  }
  function envName(n) { return n.replace(/([a-z0-9])([A-Z])/g, "$1_$2").replace(/[^A-Za-z0-9]+/g, "_").toUpperCase(); }
  function psName(n) { return n.replace(/[^A-Za-z0-9_]/g, "_"); }

  /* ---- bash (az CLI and deploy.sh) ---- */
  function sq(s) { return "'" + String(s).replace(/'/g, "'\\''") + "'"; }
  function bashParam(p) {
    var v = p.value;
    if (typeof v === "boolean" || typeof v === "number") return p.name + "=" + v;
    if (typeof v === "string") {
      // az reads a value that starts with @ as a file name, so such a value goes in the inline JSON form.
      if (v.charAt(0) === "@") { var o = {}; o[p.name] = { value: v }; return sq(JSON.stringify(o)); }
      return /^[A-Za-z0-9._:\/+,-]+$/.test(v) && /^[A-Za-z0-9._-]+$/.test(p.name) ? p.name + "=" + v : sq(p.name + "=" + v);
    }
    return sq(p.name + "=" + JSON.stringify(v));
  }
  function readLines(secrets) {
    return secrets.map(function (s) { return "read -rsp " + sq(s.label + ": ") + " " + s.envVar + "; echo"; });
  }
  function paramBlock(d, cont) {
    var items = d.params.map(bashParam).concat(d.secrets.map(function (s) { return s.name + '="$' + s.envVar + '"'; }));
    if (!items.length) return [];
    return ["  --parameters" + cont].concat(items.map(function (x, i) { return "    " + x + (i < items.length - 1 ? cont : ""); }));
  }
  function rgArg(rg) { return sq(rg && String(rg).trim() ? String(rg).trim() : "<resource-group>"); }
  function azCommand(route, d, rg) {
    var c = " \\";
    var lines = ["az deployment group create" + c, "  --resource-group " + rgArg(rg) + c, "  --name " + sq(route.template || route.id) + c,
      "  --template-uri " + sq(route.templateUri)];
    var block = paramBlock(d, c);
    if (block.length) lines[lines.length - 1] += c;
    return readLines(d.secrets).concat(lines, block).join("\n");
  }
  function cloneUrl(mirror) {
    var m = /^https:\/\/raw\.([a-z0-9.-]+?)usercontent\.com\/([^/]+)\/([^/]+)\//.exec((mirror && mirror.raw) || "");
    return m ? { url: "https://" + m[1] + ".com/" + m[2] + "/" + m[3] + ".git", dir: m[3] } : null;
  }
  function cliCommand(route, d, rg, mirror) {
    var repo = cloneUrl(mirror);
    var items = d.params.map(bashParam).concat(d.secrets.map(function (s) { return s.name + '="$' + s.envVar + '"'; }));
    var tail = items.length ? " --parameters " + items.join(" ") : "";
    var lines = readLines(d.secrets);
    if (repo) lines.push("git clone --depth 1 " + repo.url, "cd " + repo.dir + "/templates/azure/" + route.template);
    else lines.push("cd templates/azure/" + route.template);
    lines.push("./deploy.sh " + rgArg(rg) + tail + "         # preview: what-if, changes nothing",
      "./deploy.sh " + rgArg(rg) + " --yes" + tail + "   # deploy");
    return lines.join("\n");
  }

  /* ---- PowerShell ---- */
  function psq(s) { return "'" + String(s).replace(/['‘’‚‛]/g, "$&$&") + "'"; }
  function psKey(k) { return /^[A-Za-z_][A-Za-z0-9_]*$/.test(k) ? k : psq(k); }
  function psLit(v) {
    if (v === null || v === undefined) return "$null";
    if (typeof v === "boolean") return v ? "$true" : "$false";
    if (typeof v === "number") return String(v);
    if (typeof v === "string") return psq(v);
    if (Array.isArray(v)) return "@(" + v.map(psLit).join(", ") + ")";
    var ks = Object.keys(v);
    return ks.length ? "@{ " + ks.map(function (k) { return psKey(k) + " = " + psLit(v[k]); }).join("; ") + " }" : "@{}";
  }
  function psCommand(route, d, rg) {
    var c = " `";
    var pre = d.secrets.map(function (s) { return "$" + s.psVar + " = Read-Host -AsSecureString -Prompt " + psq(s.label); });
    var lines = ["New-AzResourceGroupDeployment" + c,
      "  -ResourceGroupName " + psq(rg && String(rg).trim() ? String(rg).trim() : "<resource-group>") + c,
      "  -Name " + psq(route.template || route.id) + c,
      "  -TemplateUri " + psq(route.templateUri)];
    var items = d.params.map(function (p) { return "    " + psKey(p.name) + " = " + psLit(p.value); })
      .concat(d.secrets.map(function (s) { return "    " + psKey(s.name) + " = $" + s.psVar; }));
    if (items.length) { lines[lines.length - 1] += c; lines.push("  -TemplateParameterObject @{"); lines = lines.concat(items, ["  }"]); }
    return pre.concat(lines).join("\n");
  }

  /* ---- files ---- */
  function parametersFile(d) {
    var params = {};
    d.params.forEach(function (p) { params[p.name] = { value: p.value }; });
    return JSON.stringify({ $schema: PARAMS_SCHEMA, contentVersion: "1.0.0.0", parameters: params }, null, 2) + "\n";
  }
  function hclString(s) { return JSON.stringify(String(s)).replace(/\$\{/g, "$$${").replace(/%\{/g, "%%{"); }
  function hcl(v) {
    if (v === null || v === undefined) return "null";
    if (typeof v === "boolean" || typeof v === "number") return String(v);
    if (typeof v === "string") return hclString(v);
    if (Array.isArray(v)) return "[" + v.map(hcl).join(", ") + "]";
    var ks = Object.keys(v);
    return ks.length ? "{ " + ks.map(function (k) { return hclString(k) + " = " + hcl(v[k]); }).join(", ") + " }" : "{}";
  }
  function tfvars(d, rg) {
    var lines = ["resource_group_name = " + hclString(rg && String(rg).trim() ? String(rg).trim() : "<resource-group>")];
    d.params.forEach(function (p) { lines.push(p.name + " = " + hcl(p.value)); });
    d.secrets.forEach(function (s) {
      lines.push("# " + s.name + " is a secret and is not in this file. Set it before terraform plan:",
        "#   read -rsp " + sq(s.label + ": ") + " TF_VAR_" + s.name + "; echo; export TF_VAR_" + s.name);
    });
    return lines.join("\n") + "\n";
  }

  function outputs(route, values, mode, rg, mirror) {
    var d = deployment(route, values, mode);
    var o = { deployment: d };
    if (route.kind === "arm") {
      o.az = azCommand(route, d, rg);
      o.ps = psCommand(route, d, rg);
      o.parameters = parametersFile(d);
      if (route.terraform) o.tfvars = tfvars(d, rg);
    } else if (route.kind === "cli") {
      o.cli = cliCommand(route, d, rg, mirror);
    }
    return o;
  }

  /* ---- markup for one field (a string, so node can test it) ---- */
  function slug(s) { return String(s).replace(/[^A-Za-z0-9_-]+/g, "-"); }
  function fieldId(route, name) { return "wz-" + slug(route.id) + "-" + slug(name); }
  function fieldHtml(route, name, value) {
    var f = route.fields[name], id = fieldId(route, name), hid = id + "-help", mid = id + "-msg";
    var label = esc(f.label || name);
    var flags = (f.required ? '<i class="req">Required</i>' : f.requiredIf ? '<i class="req">Required when ' +
      esc(conditionWords(route, f.requiredIf)) + "</i>" : "") + (f.advanced ? '<i class="adv">Tuning</i>' : "") +
      (f.secret ? '<i class="sec">Secret</i>' : "");
    var desc = 'aria-describedby="' + mid + '"';
    var input;
    if (f.secret) {
      input = '<label class="wz-check" for="' + id + '"><input type="checkbox"' + att("id", id) + ' data-wz-field="' + esc(name) + '"' +
        (value ? " checked" : "") + " " + desc + '><span><b>' + label + "</b>" + flags +
        '<em>Asked for when the command runs, with the input hidden. Never typed on this page.</em></span></label>' +
        '<input type="password" class="wz-mask" value="" placeholder="Entered at run time" disabled aria-hidden="true" tabindex="-1">';
    } else if (f.type === "bool") {
      input = '<label class="wz-check" for="' + id + '"><input type="checkbox"' + att("id", id) + ' data-wz-field="' + esc(name) + '"' +
        (value === true ? " checked" : "") + " " + desc + "><span><b>" + label + "</b>" + flags + "</span></label>";
    } else {
      var lab = '<label class="wz-lab" for="' + id + '"><b>' + label + "</b>" + flags + "</label>";
      if (f.type === "array" && f.allowed && f.allowed.length) {
        var picked = [];
        try { picked = JSON.parse(value || "[]"); } catch (e) { picked = []; }
        if (!Array.isArray(picked)) picked = [];
        input = '<fieldset class="wz-multi" ' + desc + '><legend class="wz-lab"><b>' + label + "</b>" + flags + '</legend><div class="wz-opts">' +
          f.allowed.map(function (a, i) {
            var oid = id + "-" + i;
            return '<label class="wz-opt" for="' + oid + '"><input type="checkbox"' + att("id", oid) + ' data-wz-multi="' + esc(name) + '" value="' + esc(a.value) + '"' +
              (picked.indexOf(a.value) >= 0 ? " checked" : "") + "><span>" + esc(a.label || a.value) + "</span></label>";
          }).join("") + "</div></fieldset>";
      } else if (f.allowed && f.allowed.length) {
        input = lab + '<select' + att("id", id) + ' data-wz-field="' + esc(name) + '" ' + desc + ">" +
          (f.required && !f.default ? '<option value="">Choose…</option>' : "") +
          f.allowed.map(function (a) {
            return '<option value="' + esc(a.value) + '"' + (String(a.value) === String(value) ? " selected" : "") + ">" + esc(a.label || a.value) + "</option>";
          }).join("") + "</select>";
      } else if (f.type === "array" || f.type === "object") {
        input = lab + '<textarea' + att("id", id) + ' data-wz-field="' + esc(name) + '" rows="2" spellcheck="false" ' + desc +
          ' placeholder="' + esc(f.type === "array" ? "[]" : "{}") + '">' + esc(value) + "</textarea>";
      } else if (f.type === "int") {
        input = lab + '<input type="number" inputmode="numeric" step="1"' + att("id", id) + ' data-wz-field="' + esc(name) + '" value="' + esc(value) + '"' +
          (typeof f.min === "number" ? ' min="' + f.min + '"' : "") + (typeof f.max === "number" ? ' max="' + f.max + '"' : "") +
          ' placeholder="' + esc(defaultWords(f)) + '" ' + desc + ">";
      } else {
        input = lab + '<input type="text"' + att("id", id) + ' data-wz-field="' + esc(name) + '" value="' + esc(value) + '" autocomplete="off" spellcheck="false"' +
          ' placeholder="' + esc(isExpr(f.default) ? "Default: " + defaultWords(f) : f.example ? "e.g. " + f.example : "") + '" ' + desc + ">";
      }
    }
    var dw = defaultWords(f);
    var help = '<div class="wz-help"' + att("id", hid) + ' hidden>' + (f.help ? "<p>" + esc(f.help) + "</p>" : "") +
      (f.findIt ? '<p><b>Find it:</b> <span class="wz-path">' + esc(f.findIt) + "</span></p>" : "") +
      (f.example !== null && f.example !== undefined && !f.secret ? "<p><b>Example:</b> <code>" + esc(f.example) + "</code></p>" : "") +
      (dw ? "<p><b>Default:</b> <code>" + esc(dw) + "</code></p>" : "") +
      (f.example !== null && f.example !== undefined && !f.secret
        ? '<button type="button" class="linkbtn" data-wz-example="' + esc(name) + '">Insert example</button>' : "") +
      "</div>";
    var info = '<button type="button" class="wz-info" aria-expanded="false" aria-controls="' + hid + '" aria-label="About ' + label + '">i</button>';
    return '<div class="wz-field" data-wz-wrap="' + esc(name) + '">' + '<div class="wz-row">' + input + info + "</div>" + help +
      '<p class="wz-msg"' + att("id", mid) + ' role="alert"></p></div>';
  }

  function formHtml(route, values, mode) {
    var head = '<div class="wz-head"><div><p class="kick" style="--c:var(--pink)">' + esc(groupLabel(route)) + "</p><h3>" + esc(route.label) + "</h3>" +
      '<p class="wz-pitch">' + esc(route.pitch) + "</p></div>";
    var hasAdv = fieldOrder(route).some(function (n) { return route.fields[n].advanced; });
    var depth = hasAdv && route.kind !== "steps" ? '<div class="wz-depth" role="group" aria-label="How many settings to show">' +
      '<button type="button" data-wz-mode="recommended" aria-pressed="' + (mode !== "all") + '">Recommended settings</button>' +
      '<button type="button" data-wz-mode="all" aria-pressed="' + (mode === "all") + '">Show every setting</button></div>' : "";
    head += depth + "</div>";
    if (route.kind === "steps") {
      var list = (route.steps || []).length ? '<ol class="steps wz-steps">' + route.steps.map(function (s) {
        return "<li><b>" + esc(s.label) + "</b><span>" + esc(s.intro) + "</span></li>";
      }).join("") + "</ol>" : '<p class="fine wz-advnote">No template: you build it in the Azure portal, step by step.</p>';
      return head + list + '<div class="wz-next">' + (route.next || []).map(function (n, i) {
        return '<a class="cta' + (i ? " ghost" : "") + '" href="' + esc(n.href) + '">' + esc(n.label) + " <i>→</i></a>";
      }).join("") + "</div>";
    }
    var steps = (route.steps || []).map(function (s, i) {
      var fields = (s.fields || []).filter(function (n) { return route.fields && route.fields[n]; });
      if (!fields.length) return "";
      return '<fieldset class="wz-step" data-wz-step="' + esc(s.id) + '"><legend><span class="wz-n" aria-hidden="true"></span>' + esc(s.label) + "</legend>" +
        (s.intro ? '<p class="fine">' + esc(s.intro) + "</p>" : "") + fields.map(function (n) { return fieldHtml(route, n, values[n]); }).join("") + "</fieldset>";
    }).join("");
    var note = hasAdv ? '<p class="fine wz-advnote" data-wz-advnote' + (mode === "all" ? " hidden" : "") +
      ">Tuning settings are hidden and use the template's defaults. <b>Show every setting</b> lists them.</p>" : "";
    return head + note + (steps || '<p class="fine">This route has no settings to fill in.</p>');
  }
  var GROUPS = {};
  function groupLabel(route) { return GROUPS[route.group] || route.group || ""; }

  /* ---- the right-hand panel ---- */
  function codeBlock(key, label, extra) {
    return '<div class="code" data-wz-out="' + key + '"><div class="code-h"><span>' + esc(label) + '</span><span class="wz-btns">' + (extra || "") +
      '<button type="button" class="copy" data-copy>Copy</button></span></div><pre><code></code></pre></div>';
  }
  function listsHtml(route) {
    var li = function (xs) { return (xs || []).map(function (x) { return "<li>" + esc(x) + "</li>"; }).join(""); };
    var roles = (route.permissions || []).map(function (p) {
      return "<li><b>" + esc(p.role) + '</b><span class="wz-where">' + esc(p.where) + "</span>" + (p.why ? esc(p.why) : "") + "</li>";
    }).join("");
    if (!(route.creates || []).length && !roles && !(route.neverTouches || []).length) return "";
    return '<div class="wz-lists">' +
      (route.creates && route.creates.length ? '<div class="wz-list mk"><p class="cl" style="--c:var(--teal)">Creates</p><ul>' + li(route.creates) + "</ul></div>" : "") +
      (roles ? '<div class="wz-list rl"><p class="cl" style="--c:var(--amber)">Needs these roles</p><ul>' + roles + "</ul></div>" : "") +
      (route.neverTouches && route.neverTouches.length ? '<div class="wz-list nt"><p class="cl" style="--c:var(--blue)">Never touches</p><ul>' + li(route.neverTouches) + "</ul></div>" : "") +
      "</div>";
  }
  function panelHtml(route, rg) {
    var h = '<p class="wz-live" data-wz-live aria-live="polite" role="status"></p>';
    if (route.kind === "steps") {
      return h + '<p class="wz-none"><b>Nothing to deploy from here.</b> This route has no template: you build each part in the Azure portal, ' +
        "following the steps the links on this route open.</p>" + listsHtml(route);
    }
    if (route.portalUrl) {
      h += '<div class="wz-deploy"><a class="cta" href="' + esc(route.portalUrl) + '" target="_blank" rel="noopener">Deploy to Azure <i>→</i></a>' +
        '<p class="fine">The Azure portal opens the wizard for <b>' + esc(route.label) + "</b>. The values you type here travel in the commands and the " +
        "parameters file below, not in the portal link: in the portal you enter them again.</p></div>";
    }
    h += '<label class="wz-lab" for="wz-rg"><b>Resource group</b></label><input type="text" id="wz-rg" autocomplete="off" spellcheck="false" ' +
      'placeholder="e.g. rg-sentinel" value="' + esc(rg || "") + '">' +
      '<p class="fine">It must exist first: <code>az group create --name &lt;name&gt; --location &lt;region&gt;</code>.</p>';
    h += '<div class="wz-warn" data-wz-warn hidden></div>';
    if (route.kind === "cli") {
      h += codeBlock("cli", "Bash · Azure Cloud Shell · deploy.sh") +
        '<p class="fine">This route deploys from a shell only. The first line previews the change; <code>--yes</code> deploys.</p>';
    } else {
      h += codeBlock("az", "Azure CLI · Bash") +
        '<p class="fine">Swap <code>create</code> for <code>what-if</code> to preview the change first. Values left at their default are not listed.</p>' +
        codeBlock("ps", "Azure PowerShell") +
        codeBlock("parameters", "parameters.json", '<button type="button" class="copy" data-wz-save="parameters">Download</button>') +
        '<p class="fine" data-wz-secretnote hidden>Secrets are not in the file. Pass them on the command line when you deploy, from a prompt.</p>';
      if (route.terraform) {
        h += codeBlock("tfvars", "terraform.tfvars", '<button type="button" class="copy" data-wz-save="tfvars">Download</button>') +
          '<p class="fine">Put it in the template\'s <code>terraform</code> folder, then <code>terraform init</code> and <code>terraform plan</code>. ' +
          "Each variable has the parameter's name.</p>";
      }
      h += '<p class="status" data-wz-savemsg aria-live="polite"></p>';
    }
    if (route.next && route.next.length) {
      h += '<div class="wz-next">' + route.next.map(function (n) { return '<a class="cta ghost" href="' + esc(n.href) + '">' + esc(n.label) + " <i>→</i></a>"; }).join("") + "</div>";
    }
    return h + listsHtml(route);
  }

  var api = {
    EXPR_WORDS: EXPR_WORDS, PARAMS_SCHEMA: PARAMS_SCHEMA,
    fieldOrder: fieldOrder, badges: badges, initialValue: initialValue, initialValues: initialValues, exampleValue: exampleValue,
    parse: parse, visible: visible, isRequired: isRequired, deployment: deployment, outputs: outputs, azCommand: azCommand, psCommand: psCommand,
    cliCommand: cliCommand, parametersFile: parametersFile, tfvars: tfvars, fieldHtml: fieldHtml, formHtml: formHtml,
    panelHtml: panelHtml, fieldId: fieldId, defaultWords: defaultWords, sq: sq, psLit: psLit, hcl: hcl, cloneUrl: cloneUrl,
  };

  /* ---- the page ---- */
  if (typeof document === "undefined") return api;
  var DATA = root.WIZARD;
  var menu = document.getElementById("wz-menu");
  if (!DATA || !menu) return api;
  (DATA.groups || []).forEach(function (g) { GROUPS[g.id] = g.label; });
  var BY = routeIndex(DATA);
  var KEY = "pb.builder.v1";
  var store = (function () { try { return JSON.parse(root.localStorage.getItem(KEY) || "null") || {}; } catch (e) { return {}; } })();
  function persist() { try { root.localStorage.setItem(KEY, JSON.stringify(store)); } catch (e) { /* storage off */ } }
  store.values = store.values && typeof store.values === "object" ? store.values : {};
  var form = document.getElementById("wz-form"), panel = document.getElementById("wz-out");
  var current = null, values = null, mode = store.mode === "all" ? "all" : "recommended";

  function firstRoute() {
    var rec = (DATA.routes || []).filter(function (r) { return r.recommended; })[0];
    return rec || (DATA.routes || [])[0];
  }
  function fromHash() {
    var h = (root.location.hash || "").slice(1);
    try { h = decodeURIComponent(h); } catch (e) { /* keep it */ }
    var m = /^builder\/(.+)$/.exec(h);
    return m && BY[m[1]] ? m[1] : null;
  }
  function select(id, fromUser) {
    var route = BY[id] || firstRoute();
    if (!route) return;
    current = route;
    var saved = store.values[route.id] || {};
    values = initialValues(route);
    Object.keys(values).forEach(function (n) {
      if (Object.prototype.hasOwnProperty.call(saved, n) && typeof saved[n] === typeof values[n]) values[n] = saved[n];
    });
    store.route = route.id; persist();
    Array.prototype.forEach.call(menu.querySelectorAll("[data-route]"), function (b) {
      var on = b.getAttribute("data-route") === route.id;
      b.setAttribute("aria-current", on ? "true" : "false");
      b.classList.toggle("on", on);
    });
    form.innerHTML = formHtml(route, values, mode);
    panel.innerHTML = panelHtml(route, store.rg || "");
    panel.scrollTop = 0;
    refresh(true);
    if (fromUser && root.history && root.history.replaceState) root.history.replaceState(null, "", "#builder/" + route.id);
    // A route picked far down the menu: bring its fields into view, below the sticky header.
    if (fromUser) {
      var head = document.querySelector("header.top"), top = form.getBoundingClientRect().top;
      var below = head ? head.getBoundingClientRect().bottom : 0;
      if (top < below || top > root.innerHeight * 0.6) root.scrollTo({ top: root.pageYOffset + top - below - 16, behavior: "smooth" });
    }
  }
  function refresh(quiet) {
    var route = current;
    Array.prototype.forEach.call(form.querySelectorAll("[data-wz-wrap]"), function (w) {
      w.hidden = !visible(route, w.getAttribute("data-wz-wrap"), values, mode);
    });
    Array.prototype.forEach.call(form.querySelectorAll("fieldset.wz-step"), function (fs) {
      fs.hidden = !fs.querySelector("[data-wz-wrap]:not([hidden])");
    });
    var adv = form.querySelector("[data-wz-advnote]");
    if (adv) adv.hidden = mode === "all";
    var o = outputs(route, values, mode, store.rg || "", DATA.mirror);
    var d = o.deployment;
    Array.prototype.forEach.call(form.querySelectorAll("[data-wz-wrap]"), function (w) {
      var n = w.getAttribute("data-wz-wrap"), msg = w.querySelector(".wz-msg");
      var err = !w.hidden && d.errors[n] ? d.errors[n] : "";
      if (msg.textContent !== err) msg.textContent = err;
      var input = w.querySelector("[data-wz-field]");
      if (input) input.setAttribute("aria-invalid", err ? "true" : "false");
    });
    ["az", "ps", "parameters", "tfvars", "cli"].forEach(function (k) {
      var box = panel.querySelector('[data-wz-out="' + k + '"] code');
      if (box && o[k] !== undefined) box.textContent = o[k];
    });
    var warn = panel.querySelector("[data-wz-warn]");
    var bad = Object.keys(d.errors).filter(function (n) { return d.errors[n] !== "Required."; }).map(function (n) { return route.fields[n].label || n; });
    if (warn) {
      var parts = [];
      if (d.missing.length) parts.push("Still to fill in: " + d.missing.join(", ") + ".");
      if (bad.length) parts.push("Not used until fixed: " + bad.join(", ") + ".");
      warn.hidden = !parts.length;
      warn.textContent = parts.join(" ");
    }
    var sn = panel.querySelector("[data-wz-secretnote]");
    if (sn) sn.hidden = !d.secrets.length;
    var live = panel.querySelector("[data-wz-live]");
    if (live && route.kind !== "steps") {
      var set = d.params.filter(function (p) { return !p.fixed; }).length;
      live.textContent = "Commands updated: " + set + " setting" + (set === 1 ? "" : "s") + " changed from the defaults" +
        (d.secrets.length ? ", " + d.secrets.length + " secret asked for at run time" : "") + (d.missing.length ? ", " + d.missing.length + " still to fill in" : "") + ".";
    } else if (live) live.textContent = "";
    if (!quiet) { store.values[route.id] = values; persist(); }
  }

  function saveFile(name, text, mime) {
    var msg = panel.querySelector("[data-wz-savemsg]");
    var say = function (t, ok) { if (msg) { msg.className = "status " + (ok ? "good" : "bad"); msg.textContent = t; } };
    var blobSave = function () {
      try {
        var a = document.createElement("a");
        a.href = URL.createObjectURL(new Blob([text], { type: mime })); a.download = name;
        document.body.appendChild(a); a.click(); document.body.removeChild(a);
        setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
        say("Saved " + name + ".", true);
      } catch (e) { say("This browser could not save the file. Use Copy instead.", false); }
    };
    // In the claude.ai artifact the page saves through the downloads capability; on the public site, a link with download.
    var c = root.claude;
    if (c && typeof c.use === "function") {
      Promise.resolve().then(function () { return c.use("downloads"); }).then(function (dl) {
        if (!dl || typeof dl.save !== "function") { blobSave(); return; }
        return dl.save({ filename: name, data: new Blob([text], { type: mime }) }).then(function () { say("Saved " + name + ".", true); }, function (err) {
          say(err && err.code === "declined" ? "Download cancelled." : "Could not save " + name + ". Use Copy instead.", false);
        });
      }, blobSave);
      return;
    }
    blobSave();
  }

  menu.addEventListener("click", function (ev) {
    var b = ev.target.closest && ev.target.closest("[data-route]");
    if (b) select(b.getAttribute("data-route"), true);
  });
  // Arrow keys move along the menu; Enter and Space press the button as usual.
  menu.addEventListener("keydown", function (ev) {
    if (["ArrowDown", "ArrowUp", "Home", "End"].indexOf(ev.key) < 0) return;
    var all = Array.prototype.slice.call(menu.querySelectorAll("[data-route]"));
    var i = all.indexOf(document.activeElement);
    if (i < 0) return;
    ev.preventDefault();
    var j = ev.key === "Home" ? 0 : ev.key === "End" ? all.length - 1 : (i + (ev.key === "ArrowDown" ? 1 : -1) + all.length) % all.length;
    all[j].focus();
  });
  form.addEventListener("input", onField);
  form.addEventListener("change", onField);
  function onField(ev) {
    var el = ev.target, multi = el.getAttribute && el.getAttribute("data-wz-multi");
    if (multi && current) {
      values[multi] = JSON.stringify(Array.prototype.filter.call(form.querySelectorAll('[data-wz-multi="' + multi + '"]'), function (c) { return c.checked; })
        .map(function (c) { return c.value; }));
      refresh(false);
      return;
    }
    var n = el.getAttribute && el.getAttribute("data-wz-field");
    if (!n || !current) return;
    values[n] = el.type === "checkbox" ? el.checked : el.value;
    refresh(false);
  }
  form.addEventListener("click", function (ev) {
    var t = ev.target;
    var m = t.closest && t.closest("[data-wz-mode]");
    if (m) {
      mode = m.getAttribute("data-wz-mode") === "all" ? "all" : "recommended";
      store.mode = mode; persist();
      Array.prototype.forEach.call(form.querySelectorAll("[data-wz-mode]"), function (b) { b.setAttribute("aria-pressed", String(b === m)); });
      refresh(false);
      return;
    }
    var info = t.closest && t.closest(".wz-info");
    if (info) {
      var box = document.getElementById(info.getAttribute("aria-controls"));
      var open = info.getAttribute("aria-expanded") !== "true";
      info.setAttribute("aria-expanded", String(open));
      if (box) box.hidden = !open;
      return;
    }
    var ex = t.closest && t.closest("[data-wz-example]");
    if (ex) {
      var name = ex.getAttribute("data-wz-example"), f = current.fields[name];
      var input = document.getElementById(fieldId(current, name));
      var v = exampleValue(f);
      if (v === null) return;
      var boxes = form.querySelectorAll('[data-wz-multi="' + name + '"]');
      if (boxes.length) {
        var want = [];
        try { want = JSON.parse(v); } catch (e) { want = []; }
        Array.prototype.forEach.call(boxes, function (c) { c.checked = Array.isArray(want) && want.indexOf(c.value) >= 0; });
        values[name] = JSON.stringify(Array.prototype.filter.call(boxes, function (c) { return c.checked; }).map(function (c) { return c.value; }));
        refresh(false);
        boxes[0].focus();
        return;
      }
      if (!input) return;
      if (input.type === "checkbox") input.checked = v; else input.value = v;
      values[name] = input.type === "checkbox" ? input.checked : input.value;
      refresh(false);
      input.focus();
    }
  });
  panel.addEventListener("input", function (ev) {
    if (ev.target.id !== "wz-rg") return;
    store.rg = ev.target.value; persist();
    refresh(true);
  });
  panel.addEventListener("click", function (ev) {
    var b = ev.target.closest && ev.target.closest("[data-wz-save]");
    if (!b || !current) return;
    var o = outputs(current, values, mode, store.rg || "", DATA.mirror);
    if (b.getAttribute("data-wz-save") === "parameters") saveFile(current.id + ".parameters.json", o.parameters, "application/json");
    else saveFile("terraform.tfvars", o.tfvars, "text/plain");
  });
  root.addEventListener("hashchange", function () { var id = fromHash(); if (id && (!current || id !== current.id)) select(id, false); });
  select(fromHash() || store.route, false);
  return api;
});
