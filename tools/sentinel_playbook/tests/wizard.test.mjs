// Node tests for the Builder tab's generators (wizard.js): labels, what goes into the commands and files, and that a secret never does.
// The data is PB_WIZARD (a JSON file of tools.sentinel_wizards.export.dashboard_data(), written by test_sentinel_playbook_node.py when
// that package exists), else the contract-shaped fixture. When bash, pwsh or terraform is on PATH, the generated text is also run
// through it: bash and PowerShell with a stub for the deploy command that prints what it was given, terraform with fmt.
import test from "node:test";
import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const WZ = require("../wizard.js");
const DATA = JSON.parse(readFileSync(process.env.PB_WIZARD || path.join(HERE, "fixtures/wizard-data.json"), "utf8"));
const ROUTES = DATA.routes;
const SECRET = "S3cr3t-SENTINEL-value'\"$x";

function has(cmd) { return spawnSync("sh", ["-c", `command -v ${cmd}`]).status === 0; }
function fieldsOf(r) { return WZ.fieldOrder(r).map((n) => [n, r.fields[n]]); }
function allOutputs(r, values, mode) {
  const o = WZ.outputs(r, values, mode || "all", "rg-test", DATA.mirror);
  return [o.az, o.ps, o.parameters, o.tfvars, o.cli].filter((x) => x !== undefined).join("\n");
}
// A value for a field that differs from its default and passes its own validation.
function changed(f) {
  if (f.type === "bool") return f.default !== true;
  if (f.type === "int") {
    const d = typeof f.default === "number" ? f.default : 0;
    const v = typeof f.max === "number" && d + 1 > f.max ? d - 1 : d + 1;
    return String(typeof f.min === "number" && v < f.min ? f.min : v);
  }
  if (f.type === "array" && f.allowed && f.allowed.length) {
    const d = JSON.stringify(f.default || []);
    const one = JSON.stringify([f.allowed[f.allowed.length - 1].value]);
    return one !== d ? one : "[]";
  }
  if (f.allowed && f.allowed.length) {
    const other = f.allowed.find((a) => a.value !== f.default);
    return other ? other.value : f.allowed[0].value;
  }
  if (f.type === "array") return '["one", "it\'s"]';
  if (f.type === "object") return '{"env": "prod", "owner": "it\'s"}';
  return "it's a value";
}

test("data_follows_the_contract", () => {
  assert.equal(DATA.schema, "abstract-sentinel-wizards/1");
  const groups = new Set(DATA.groups.map((g) => g.id));
  assert.ok(ROUTES.length >= 3);
  for (const r of ROUTES) {
    assert.ok(groups.has(r.group), `${r.id}: unknown group ${r.group}`);
    assert.ok(["arm", "cli", "steps"].includes(r.kind), r.id);
    for (const s of r.steps) for (const n of s.fields) assert.ok(r.fields[n], `${r.id}: step ${s.id} names ${n}, which is not a field`);
    for (const k of Object.keys(r.fixed || {})) assert.ok(!(k in r.fields), `${r.id}: fixed ${k} is also shown`);
    for (const [n, f] of Object.entries(r.fields)) {
      for (const k of Object.keys(f.showIf || {})) assert.ok(k in r.fields || k in (r.fixed || {}), `${r.id}.${n}: showIf on ${k}`);
      assert.equal(!!f.secret, f.type === "securestring", `${r.id}.${n}: secret and securestring disagree`);
    }
    if (r.kind === "arm") assert.match(r.templateUri, /^https:\/\//, r.id);
  }
});

test("every_input_has_a_label", () => {
  for (const r of ROUTES) {
    const html = WZ.formHtml(r, WZ.initialValues(r), "all");
    const ids = [...html.matchAll(/<(?:input|select|textarea)\b[^>]*\bid="([^"]+)"/g)].map((m) => m[1]);
    const wraps = [...html.matchAll(/data-wz-wrap="([^"]+)"/g)].map((m) => m[1]);
    assert.deepEqual(new Set(wraps), new Set(Object.keys(r.fields).filter((n) => r.steps.some((s) => s.fields.includes(n)))), r.id);
    for (const n of wraps) {
      const f = r.fields[n];
      const want = f.type === "array" && f.allowed && f.allowed.length ? f.allowed.length : 1;
      assert.equal(ids.filter((id) => id === WZ.fieldId(r, n) || id.startsWith(WZ.fieldId(r, n) + "-") && /-\d+$/.test(id)).length, want, `${r.id}.${n}`);
    }
    for (const id of ids) assert.ok(html.includes(`for="${id}"`), `${r.id}: ${id} has no label`);
    assert.equal(new Set(ids).size, ids.length, `${r.id}: duplicate ids`);
    const panel = WZ.panelHtml(r, "");
    if (r.kind !== "steps") assert.ok(panel.includes('for="wz-rg"') && panel.includes('id="wz-rg"'), r.id);
    assert.ok(panel.includes('aria-live="polite"'), r.id);
  }
});

test("defaults_give_only_the_fixed_values", () => {
  for (const r of ROUTES.filter((x) => x.kind !== "steps")) {
    const d = WZ.deployment(r, WZ.initialValues(r), "all");
    const fixed = r.fixed || {};
    assert.deepEqual(d.params.map((p) => p.name).sort(), Object.keys(fixed).sort(), r.id);
    for (const p of d.params) assert.deepEqual(p.value, fixed[p.name]);
  }
});

test("fixed_values_are_in_every_command_and_file_even_at_their_default", () => {
  for (const r of ROUTES.filter((x) => x.kind === "arm")) {
    const o = WZ.outputs(r, WZ.initialValues(r), "recommended", "rg", DATA.mirror);
    const file = JSON.parse(o.parameters);
    for (const [k, v] of Object.entries(r.fixed || {})) {
      assert.ok(o.az.includes(`${k}=${v}`), `${r.id}: az lacks ${k}`);
      assert.ok(o.ps.includes(`${k} = ${WZ.psLit(v)}`), `${r.id}: PowerShell lacks ${k}`);
      assert.deepEqual(file.parameters[k], { value: v });
      if (o.tfvars) assert.ok(o.tfvars.includes(`${k} = ${WZ.hcl(v)}`), `${r.id}: tfvars lacks ${k}`);
    }
  }
});

test("a_changed_field_is_in_and_a_default_one_is_out", () => {
  for (const r of ROUTES.filter((x) => x.kind !== "steps")) {
    for (const [n, f] of fieldsOf(r)) {
      if (f.secret) continue;
      const values = WZ.initialValues(r);
      values[n] = changed(f);
      if (!WZ.visible(r, n, values, "all") || WZ.parse(f, values[n]).value === f.default) continue; // a single allowed value cannot differ
      const d = WZ.deployment(r, values, "all");
      assert.ok(d.params.some((p) => p.name === n), `${r.id}.${n}: changed value left out`);
      values[n] = WZ.initialValue(f);
      assert.ok(!WZ.deployment(r, values, "all").params.some((p) => p.name === n), `${r.id}.${n}: default value written`);
    }
  }
});

test("hidden_fields_are_left_out", () => {
  for (const r of ROUTES.filter((x) => x.kind !== "steps")) {
    for (const [n, f] of fieldsOf(r)) {
      if (f.secret) continue;
      const values = WZ.initialValues(r);
      values[n] = changed(f);
      if (f.advanced) assert.ok(!WZ.deployment(r, values, "recommended").params.some((p) => p.name === n), `${r.id}.${n}: tuning field used`);
      if (f.showIf) {
        for (const [k, want] of Object.entries(f.showIf)) {
          if (!(k in r.fields) || r.fields[k].type !== "bool") continue;
          values[k] = !want;
          assert.ok(!WZ.visible(r, n, values, "all"));
          assert.ok(!WZ.deployment(r, values, "all").params.some((p) => p.name === n), `${r.id}.${n}: shown only when ${k}, yet written`);
        }
      }
    }
  }
});

test("a_list_in_showIf_means_any_of_its_values", () => {
  const r = {
    id: "any-of", fixed: {}, steps: [{ id: "s", fields: ["mode", "key"] }],
    fields: {
      mode: { label: "Mode", type: "string", default: "None", allowed: [{ value: "None" }, { value: "Create" }, { value: "Existing" }], advanced: false, required: false, secret: false },
      key: { label: "Key", type: "securestring", default: "", advanced: false, required: false, secret: true, showIf: { mode: ["Create", "Existing"] } },
    },
  };
  const values = WZ.initialValues(r);
  assert.equal(values.key, true, "a secret behind showIf is asked for once shown");
  for (const [mode, shown] of [["None", false], ["Create", true], ["Existing", true]]) {
    values.mode = mode;
    assert.equal(WZ.visible(r, "key", values, "all"), shown, mode);
    assert.equal(WZ.deployment(r, values, "all").secrets.some((s) => s.name === "key"), shown, mode);
  }
});

test("a_secret_is_never_written", () => {
  let checked = 0;
  for (const r of ROUTES.filter((x) => x.kind !== "steps")) {
    const values = WZ.initialValues(r);
    for (const [n, f] of fieldsOf(r)) values[n] = f.secret ? SECRET : changed(f);
    // make every showIf true so each secret is visible
    for (const [, f] of fieldsOf(r)) for (const [k, v] of Object.entries(f.showIf || {})) if (k in r.fields && !r.fields[k].secret) values[k] = typeof v === "boolean" ? v : String(Array.isArray(v) ? v[0] : v);
    const text = allOutputs(r, values, "all");
    assert.ok(!text.includes("S3cr3t-SENTINEL"), `${r.id}: a secret value reached the output`);
    const secrets = fieldsOf(r).filter(([n, f]) => f.secret && WZ.visible(r, n, values, "all"));
    if (!secrets.length) continue;
    const o = WZ.outputs(r, values, "all", "rg", DATA.mirror);
    for (const [n] of secrets) {
      checked++;
      const body = o.az || o.cli;
      assert.match(body, new RegExp(`read -rsp '[^']*' ${n.replace(/([a-z0-9])([A-Z])/g, "$1_$2").toUpperCase()}`), `${r.id}.${n}: bash does not prompt`);
      if (o.ps) assert.match(o.ps, /Read-Host -AsSecureString/);
      if (o.parameters) assert.ok(!(n in JSON.parse(o.parameters).parameters), `${r.id}.${n}: secret in parameters.json`);
      if (o.tfvars) assert.ok(!new RegExp(`^${n} =`, "m").test(o.tfvars), `${r.id}.${n}: secret in tfvars`);
    }
  }
  assert.ok(checked > 0, "no route shows a secret field: the test proved nothing");
});

test("parameters_json_parses_and_names_only_real_fields", () => {
  for (const r of ROUTES.filter((x) => x.kind === "arm")) {
    const values = WZ.initialValues(r);
    for (const [n, f] of fieldsOf(r)) if (!f.secret) values[n] = changed(f);
    const file = JSON.parse(WZ.outputs(r, values, "all", "rg", DATA.mirror).parameters);
    assert.equal(file.$schema, "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#");
    assert.equal(file.contentVersion, "1.0.0.0");
    for (const k of Object.keys(file.parameters)) assert.ok(k in r.fields || k in (r.fixed || {}), `${r.id}: ${k} is not a field`);
    for (const v of Object.values(file.parameters)) assert.deepEqual(Object.keys(v), ["value"]);
  }
});

test("tfvars_only_where_the_route_has_terraform_and_cli_routes_use_deploy_sh", () => {
  for (const r of ROUTES) {
    const o = WZ.outputs(r, WZ.initialValues(r), "all", "rg", DATA.mirror);
    assert.equal(o.tfvars !== undefined, r.kind === "arm" && !!r.terraform, r.id);
    if (r.kind === "cli") {
      assert.ok(o.cli.includes("./deploy.sh 'rg'") && o.cli.includes("--yes"), r.id);
      assert.ok(o.cli.includes(`templates/azure/${r.template}`), r.id);
      assert.equal(o.az, undefined);
    }
    if (r.kind === "steps") assert.deepEqual(Object.keys(o), ["deployment"]);
  }
});

test("validation_messages", () => {
  const f = { type: "int", min: 1, max: 90, default: 30 };
  assert.equal(WZ.parse(f, "abc").error, "Enter a whole number.");
  assert.equal(WZ.parse(f, "0").error, "Use 1 or more.");
  assert.equal(WZ.parse(f, "91").error, "Use 90 or less.");
  assert.deepEqual(WZ.parse(f, " 7 "), { value: 7 });
  assert.ok(WZ.parse({ type: "array" }, '{"a":1}').error);
  assert.ok(WZ.parse({ type: "object" }, "[1]").error);
  assert.ok(WZ.parse({ type: "array" }, "[oops").error);
  const req = ROUTES.flatMap((r) => fieldsOf(r).filter(([, x]) => x.required && !x.secret).map(([n]) => [r, n]))[0];
  if (req) {
    const [r, n] = req;
    const values = WZ.initialValues(r);
    values[n] = "";
    const d = WZ.deployment(r, values, "all");
    if (WZ.visible(r, n, values, "all")) assert.ok(d.missing.includes(r.fields[n].label) && d.errors[n] === "Required.");
  }
});

test("bash_quoting_round_trips", { skip: !has("bash") }, () => {
  for (const r of ROUTES.filter((x) => x.kind === "arm")) {
    const values = WZ.initialValues(r);
    for (const [n, f] of fieldsOf(r)) values[n] = f.secret ? true : changed(f);
    const o = WZ.outputs(r, values, "all", "rg it's", DATA.mirror);
    const d = o.deployment;
    // The trailing cat drains stdin: a route with no secrets never reads it, and bash exiting before node finished writing
    // the input failed this test with spawnSync EPIPE in CI (PR 68).
    const script = "az(){ printf '%s\\n' \"$@\"; }\n" + o.az + "\ncat >/dev/null";
    const input = d.secrets.map(() => "typed-at-prompt").join("\n") + "\n";
    const args = execFileSync("bash", ["-c", script], { input, encoding: "utf8" }).split("\n");
    assert.ok(args.includes("rg it's"), r.id);
    assert.ok(args.includes(r.templateUri), r.id);
    for (const p of d.params) {
      const want = typeof p.value === "string" ? `${p.name}=${p.value}` : typeof p.value === "object" ? `${p.name}=${JSON.stringify(p.value)}` : `${p.name}=${p.value}`;
      assert.ok(args.includes(want), `${r.id}: ${want} did not survive bash`);
    }
    for (const s of d.secrets) assert.ok(args.includes(`${s.name}=typed-at-prompt`), `${r.id}: ${s.name} not read from the prompt`);
  }
});

test("powershell_parses_and_carries_the_values", { skip: !has("pwsh") }, () => {
  const stub = "function Read-Host { param([switch]$AsSecureString, $Prompt) ConvertTo-SecureString 'typed' -AsPlainText -Force }\n" +
    "function New-AzResourceGroupDeployment { param($ResourceGroupName, $Name, $TemplateUri, $TemplateParameterObject)\n" +
    "  $o = @{}; if ($TemplateParameterObject) { foreach ($k in $TemplateParameterObject.Keys) { $v = $TemplateParameterObject[$k]; if ($v -is [securestring]) { $v = '<secure>' }; $o[$k] = $v } }\n" +
    "  'WZOUT ' + (@{ rg = $ResourceGroupName; uri = $TemplateUri; p = $o } | ConvertTo-Json -Depth 10 -Compress) }\n";
  const arm = ROUTES.filter((x) => x.kind === "arm");
  const outs = arm.map((r) => {
    const values = WZ.initialValues(r);
    for (const [n, f] of fieldsOf(r)) values[n] = f.secret ? true : changed(f);
    return WZ.outputs(r, values, "all", "rg it's", DATA.mirror);
  });
  const script = stub + outs.map((o) => "& {\n" + o.ps + "\n}\n").join("");
  const dir = mkdtempSync(path.join(os.tmpdir(), "wz-"));
  const file = path.join(dir, "routes.ps1");
  writeFileSync(file, script, "utf8");
  let out;
  try { out = execFileSync("pwsh", ["-NoProfile", "-NonInteractive", "-File", file], { encoding: "utf8" }); } finally { rmSync(dir, { recursive: true, force: true }); }
  const lines = out.split("\n").filter((l) => l.startsWith("WZOUT "));
  assert.equal(lines.length, arm.length, "PowerShell did not run every route's command");
  arm.forEach((r, i) => {
    const o = outs[i];
    const got = JSON.parse(lines[i].slice(6));
    assert.equal(got.rg, "rg it's");
    assert.equal(got.uri, r.templateUri);
    const d = o.deployment;
    for (const p of d.params) {
      let v = got.p[p.name];
      if (Array.isArray(p.value) && !Array.isArray(v)) v = v === null || v === undefined ? [] : [v]; // a one-item array unwraps in ConvertTo-Json
      assert.deepEqual(v, p.value, `${r.id}: ${p.name}`);
    }
    for (const s of d.secrets) assert.equal(got.p[s.name], "<secure>", `${r.id}: ${s.name} is not a SecureString`);
  });
});

test("tfvars_is_valid_hcl", { skip: !has("terraform") }, () => {
  for (const r of ROUTES.filter((x) => x.kind === "arm" && x.terraform)) {
    const values = WZ.initialValues(r);
    for (const [n, f] of fieldsOf(r)) values[n] = f.secret ? true : changed(f);
    const tf = WZ.outputs(r, values, "all", "rg", DATA.mirror).tfvars;
    const res = spawnSync("terraform", ["fmt", "-"], { input: tf, encoding: "utf8" });
    assert.equal(res.status, 0, `${r.id}: ${res.stderr}`);
  }
});

test("hcl_and_shell_escaping", () => {
  assert.equal(WZ.hcl("a${b}%{c}\"d"), '"a$${b}%%{c}\\"d"');
  assert.equal(WZ.hcl({ "a-b": [1, true] }), '{ "a-b" = [1, true] }');
  assert.equal(WZ.sq("it's"), "'it'\\''s'");
  assert.equal(WZ.psLit("it’s"), "'it’’s'");
  assert.equal(WZ.psLit({ a: [] }), "@{ a = @() }");
  const at = WZ.azCommand({ template: "t", templateUri: "https://x/y.json" }, { params: [{ name: "p", value: "@file" }], secrets: [] }, "rg");
  assert.ok(at.includes(`'{"p":{"value":"@file"}}'`), "a value starting with @ goes in the JSON form");
});

test("clone_url_comes_from_the_mirror", () => {
  const c = WZ.cloneUrl(DATA.mirror);
  assert.deepEqual(c, { url: DATA.mirror.repo, dir: DATA.mirror.repo.split("/").pop() });
  assert.ok(!/\.git$/.test(c.url), "a .git suffix reads as another repository to the mirror link check");
  assert.equal(WZ.cloneUrl({ repo: "https://example.com/x/" }), null);
});

// requiredIf: required only while other fields hold given values. Generator logic, on a contract-shaped route.
test("required_if_follows_the_other_fields", () => {
  const route = {
    id: "t", kind: "arm", fixed: {}, steps: [{ id: "s", label: "S", fields: ["deployDataPlane", "workspaceName", "keyVaultMode", "abstractApiKey"] }],
    fields: {
      deployDataPlane: { label: "Data plane", type: "bool", default: true },
      workspaceName: { label: "Workspace name", type: "string", default: "", requiredIf: { deployDataPlane: false } },
      keyVaultMode: { label: "Store the key", type: "string", default: "None", allowed: [{ value: "None" }, { value: "Create" }, { value: "Existing" }] },
      abstractApiKey: { label: "Abstract API key", type: "securestring", secret: true, required: true, showIf: { keyVaultMode: ["Create", "Existing"] } },
    },
  };
  const v = WZ.initialValues(route);
  assert.ok(!WZ.deployment(route, v, "all").missing.includes("Workspace name"), "not required with the data plane on");
  v.deployDataPlane = false;
  assert.ok(WZ.deployment(route, v, "all").missing.includes("Workspace name"), "required with the data plane off");
  v.workspaceName = "sentinel-prod";
  assert.ok(!WZ.deployment(route, v, "all").missing.includes("Workspace name"));
  // the key: hidden (so never missing) with None; with Create, a key the command will not ask for is missing
  v.abstractApiKey = false;
  assert.ok(!WZ.deployment(route, v, "all").missing.includes("Abstract API key"));
  for (const mode of ["Create", "Existing"]) {
    v.keyVaultMode = mode;
    const d = WZ.deployment(route, v, "all");
    assert.ok(d.missing.includes("Abstract API key"), mode);
    assert.ok(d.errors.abstractApiKey, mode);
  }
  v.abstractApiKey = true;
  assert.ok(!WZ.deployment(route, v, "all").missing.includes("Abstract API key"));
  assert.ok(WZ.fieldHtml(route, "workspaceName", "").includes("Required when Data plane is off"));
});

// The real routes (PB_WIZARD from the export; the fixture has none of these).
const BY = Object.fromEntries(ROUTES.map((r) => [r.id, r]));
test("the_stored_key_and_the_custom_workspace_are_required_on_the_real_routes", { skip: !BY.custom }, () => {
  for (const r of ROUTES.filter((x) => x.fields.abstractApiKey && x.fields.keyVaultMode && x.fields.keyVaultMode.allowed.some((a) => a.value === "Create"))) {
    const v = WZ.initialValues(r);
    v.keyVaultMode = "Create";
    v.abstractApiKey = false;
    assert.ok(WZ.deployment(r, v, "all").missing.includes(r.fields.abstractApiKey.label), `${r.id}: the key is not required with Create`);
  }
  const c = BY.custom, v = WZ.initialValues(c);
  assert.deepEqual(c.fields.workspaceName.requiredIf, { deployDataPlane: false });
  assert.ok(!WZ.deployment(c, v, "all").missing.includes(c.fields.workspaceName.label));
  v.deployDataPlane = false;
  v.createWorkspace = false;
  assert.ok(WZ.deployment(c, v, "all").missing.includes(c.fields.workspaceName.label), "custom: workspace name not required with the data plane off");
});
