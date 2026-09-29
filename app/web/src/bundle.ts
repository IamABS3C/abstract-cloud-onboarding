// Turn a saved bundle into what DevOps runs: the template files at their repo paths,
// one parameter file per step, deploy.sh (preview by default), verify.sh, README.md
// and manifest.json. Pure functions, unit-tested in test/bundle.test.ts; zip() is the
// only part that touches the network.
import type { Bundle, ParamValue } from './api';
import type { Catalog, Entry, Format, Param } from './catalog';

export const DEPLOYABLE = ['bicep', 'arm-json', 'cloudformation', 'terraform', 'shell'];

export interface Step {
  n: number; slug: string; entry: Entry; format: Format; params: Record<string, ParamValue>;
  paramFile: string | null; paramContent: string | null;
  secrets: Param[]; missing: Param[]; dir?: string;
}
export interface Plan { steps: Step[]; files: string[]; needs: string[]; cfnBucket: boolean; sizes: Record<string, number> }

const pad = (n: number) => String(n).padStart(2, '0');
const slugOf = (id: string) => id.replace(/^(aws|azure|gcp)\./, '').replace(/[^a-z0-9]+/g, '-');
const q = (s: string) => `'${s.replace(/'/g, `'\\''`)}'`;

/** The format a bundle deploys: the one the author picked, if it can be run from a shell. */
export function deployFormat(e: Entry, kind?: string): Format {
  return e.formats.find((f) => f.kind === kind && DEPLOYABLE.includes(f.kind))
    ?? e.formats.find((f) => f.recommended && DEPLOYABLE.includes(f.kind))
    ?? e.formats.find((f) => DEPLOYABLE.includes(f.kind))
    ?? e.formats[0]!;
}

function coerce(p: Param, v: ParamValue): unknown {
  const t = p.type.toLowerCase();
  if (typeof v !== 'string') return v;
  if (t === 'int' || t === 'number') return Number(v);
  if (t === 'bool') return v === 'true';
  if (t === 'object' || t === 'array' || t.startsWith('list') || t.startsWith('map') || t.startsWith('set')) {
    try { return JSON.parse(v); } catch { return v; }
  }
  return v;
}

export function plan(bundle: Pick<Bundle, 'items' | 'target' | 'cloud'>, catalog: Catalog): Plan {
  const byId = new Map(catalog.entries.map((e) => [e.id, e]));
  const files = new Set<string>();
  const needs = new Set<string>();
  let cfnBucket = false;
  const steps = bundle.items.map((it, i): Step => {
    const entry = byId.get(it.entryId);
    if (!entry) throw new Error(`The catalog no longer has ${it.entryId}. Edit the bundle to remove it.`);
    const format = deployFormat(entry, it.formatKind);
    const n = i + 1;
    const slug = `${pad(n)}-${slugOf(entry.id)}`;
    format.files.forEach((f) => files.add(f));
    entry.depends_on_files.forEach((f) => files.add(f));
    const declared = format.parameters;
    const secrets = declared.filter((p) => p.secret);
    const missing = declared.filter((p) => !p.secret && p.required && (it.params[p.name] === undefined || it.params[p.name] === ''));
    const values = Object.fromEntries(declared.filter((p) => !p.secret && it.params[p.name] !== undefined).map((p) => [p.name, coerce(p, it.params[p.name]!)]));
    let paramFile: string | null = null;
    let paramContent: string | null = null;
    let dir: string | undefined;
    if (format.kind === 'bicep' || format.kind === 'arm-json') {
      paramFile = `params/${slug}.parameters.json`;
      paramContent = JSON.stringify({
        $schema: 'https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#', contentVersion: '1.0.0.0',
        parameters: Object.fromEntries(Object.entries(values).map(([k, v]) => [k, { value: v }])),
      }, null, 2);
      const scope = format.target_scope ?? 'resourceGroup';
      needs.add(scope === 'resourceGroup' ? 'RESOURCE_GROUP' : 'LOCATION');
      if (scope === 'managementGroup') needs.add('MANAGEMENT_GROUP_ID');
    } else if (format.kind === 'cloudformation') {
      paramFile = `params/${slug}.overrides`;
      paramContent = Object.entries(values).map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v) : String(v)}`).join('\n');
      needs.add('AWS_REGION');
      if ((catalog.files[format.path]?.size ?? 0) > 51_200) cfnBucket = true;
    } else if (format.kind === 'terraform') {
      dir = catalog.files[format.path] ? format.path.replace(/\/[^/]+$/, '') : format.path;
      paramFile = `${dir}/abstract.auto.tfvars.json`;
      paramContent = JSON.stringify(values, null, 2);
    }
    return { n, slug, entry, format, params: it.params, paramFile, paramContent, secrets, missing, dir };
  });
  if (cfnBucket) needs.add('CFN_S3_BUCKET');
  const sizes = Object.fromEntries(steps.map((s) => [s.format.path, catalog.files[s.format.path]?.size ?? 0]));
  return { steps, files: [...files].sort(), needs: [...needs], cfnBucket, sizes };
}

const VARS: Record<string, { from: (b: Pick<Bundle, 'target'>) => string | undefined; help: string }> = {
  RESOURCE_GROUP: { from: (b) => b.target.resourceGroup, help: 'resource group for resource-group-scoped templates' },
  LOCATION: { from: (b) => b.target.location, help: 'Azure region for deployment metadata, e.g. eastus2' },
  MANAGEMENT_GROUP_ID: { from: (b) => b.target.managementGroupId, help: 'management group the policy is assigned at' },
  AWS_REGION: { from: (b) => b.target.awsRegion, help: 'AWS region for the stacks, e.g. us-east-1' },
  CFN_S3_BUCKET: { from: () => undefined, help: 'an S3 bucket you own; CloudFormation needs one for templates over 51,200 bytes' },
};

// Values still needed are asked for when the script runs, never stored in the bundle.
const ask = (name: string, secret: boolean) => secret
  ? `read -rs -p ${q(`${name} (not echoed, not stored): `)} V; echo`
  : `read -r -p ${q(`${name}: `)} V`;

function command(s: Step, b: Pick<Bundle, 'target'>, big: boolean): { preview: string[]; apply: string[] } {
  const f = s.format;
  const name = `abstract-${s.slug}`.slice(0, 64);
  const needed = [...s.missing.map((p) => ({ p, secret: false })), ...s.secrets.filter((p) => p.required).map((p) => ({ p, secret: true }))];
  if (f.kind === 'bicep' || f.kind === 'arm-json') {
    const scope = f.target_scope ?? 'resourceGroup';
    // az wants the whole command path before any option: az deployment <scope> <verb> <options>.
    const [noun, where] = scope === 'resourceGroup' ? ['group', `-g "$RESOURCE_GROUP"`]
      : scope === 'subscription' ? ['sub', `-l "$LOCATION"`]
      : scope === 'managementGroup' ? ['mg', `-m "$MANAGEMENT_GROUP_ID" -l "$LOCATION"`]
      : ['tenant', `-l "$LOCATION"`];
    const pre = ['A=()', ...needed.map(({ p, secret }) => `${ask(p.name, secret)}; A+=(${q(`${p.name}=`)}"$V"); unset V`)];
    const tail = `${where} -n ${q(name)} --template-file ${q(f.path)} --parameters ${q(`@${s.paramFile}`)} \${A[@]+"\${A[@]}"}`;
    // The Microsoft Graph extension has no what-if; the preview compiles it instead.
    const preview = s.entry.id === 'azure.sentinel.destination-graph'
      ? [`az bicep build --file ${q(f.path)} --stdout > /dev/null && echo "compiles; what-if is not supported for the Graph extension"`]
      : [...pre, `az deployment ${noun} what-if ${tail}`];
    return { preview, apply: [...pre, `az deployment ${noun} create ${tail}`] };
  }
  if (f.kind === 'cloudformation') {
    const stack = `${b.target.stackPrefix || 'abstract'}-${s.slug}`.slice(0, 120);
    const load = `P=(); while IFS= read -r l; do [ -n "$l" ] && P+=("$l"); done < ${q(s.paramFile!)}`;
    const pre = [load, ...needed.map(({ p, secret }) => `${ask(p.name, secret)}; P+=(${q(`${p.name}=`)}"$V"); unset V`)];
    const base = `aws cloudformation deploy --region "$AWS_REGION" --stack-name ${q(stack)} --template-file ${q(f.path)} --capabilities CAPABILITY_IAM CAPABILITY_NAMED_IAM CAPABILITY_AUTO_EXPAND \${CFN_S3_BUCKET:+--s3-bucket "$CFN_S3_BUCKET"} \${P[@]+--parameter-overrides "\${P[@]}"}`;
    // A change set would keep a secret; with one required, the preview only validates the template.
    const preview = s.secrets.some((p) => p.required)
      ? [big ? `echo "Preview skipped for step ${s.n}: it needs a secret, and the template is too large to validate inline. Apply asks for it."`
        : `aws cloudformation validate-template --region "$AWS_REGION" --template-body ${q(`file://${f.path}`)} > /dev/null && echo "Template is valid. A change set is not created for step ${s.n}, because it would keep the secret; apply asks for it."`]
      // A change-set preview leaves an empty stack in REVIEW_IN_PROGRESS until it is applied or deleted.
      : [...pre, `${base} --no-execute-changeset`, `echo "Preview only: stack ${stack} now waits in REVIEW_IN_PROGRESS. Apply, or delete it: aws cloudformation delete-stack --region $AWS_REGION --stack-name ${stack}"`];
    return { preview, apply: [...pre, base] };
  }
  if (f.kind === 'terraform') {
    const d = q(s.dir!);
    // TF_VAR_ keeps values off the command line; terraform reads them from the environment.
    const pre = needed.map(({ p, secret }) => `${ask(p.name, secret)}; export TF_VAR_${p.name}="$V"; unset V`);
    return {
      preview: [...pre, `terraform -chdir=${d} init -input=false`, `terraform -chdir=${d} plan -out=abstract.tfplan`],
      apply: [...pre, `terraform -chdir=${d} init -input=false`, `terraform -chdir=${d} plan -out=abstract.tfplan`, `terraform -chdir=${d} apply abstract.tfplan`],
    };
  }
  if (f.kind === 'shell') return { preview: [`echo "step ${s.n} runs a script; read ${f.path} first, then run: ./deploy.sh apply"`], apply: [`bash ${q(f.path)}`] };
  return { preview: [`echo "step ${s.n}: ${f.label} is not run from a shell; see README.md"`], apply: [`echo "step ${s.n}: ${f.label} is not run from a shell; see README.md"`] };
}

export function deploySh(p: Plan, b: Pick<Bundle, 'name' | 'target' | 'id'>): string {
  const out = [
    '#!/usr/bin/env bash',
    `# ${b.name} — generated by Abstract Cloud Onboarding (bundle ${b.id}).`,
    '# Default is a PREVIEW: what-if, change sets and plans. Nothing is created.',
    '#   ./deploy.sh          preview every step',
    '#   ./deploy.sh apply    deploy every step, in order, asking before each one',
    '# Secrets are never in this bundle. Anything secret is asked for when it runs and is not stored.',
    'set -euo pipefail',
    'cd "$(dirname "$0")"',
    'MODE="${1:-preview}"',
    '[ "$MODE" = preview ] || [ "$MODE" = apply ] || { echo "usage: $0 [preview|apply]"; exit 2; }',
    '',
  ];
  for (const v of p.needs) {
    const val = VARS[v]!.from(b) ?? '';
    out.push(`${v}="\${${v}:-${val}}"   # ${VARS[v]!.help}`);
    if (v !== 'CFN_S3_BUCKET') out.push(`[ -n "$${v}" ] || { echo "Set ${v} at the top of deploy.sh or in the environment."; exit 2; }`);
  }
  if (p.cfnBucket) out.push('[ -n "$CFN_S3_BUCKET" ] || { echo "Set CFN_S3_BUCKET: at least one template is over 51,200 bytes."; exit 2; }');
  out.push('', 'ask() { [ "$MODE" = preview ] && return 0; read -r -p "$1 [y/N] " a; [ "$a" = y ] || [ "$a" = Y ]; }', '');
  for (const s of p.steps) {
    const c = command(s, b, (p.sizes[s.format.path] ?? 0) > 51_200);
    out.push(`# ── ${pad(s.n)} ${s.entry.title} (${s.format.label}) ─────────`);
    if (s.missing.length) out.push(`# Still needed: ${s.missing.map((m) => m.name).join(', ')} — asked for below, or add them to ${s.paramFile}.`);
    out.push(`echo; echo "== ${pad(s.n)} ${s.entry.title.replace(/"/g, "'")} ($MODE)"`);
    out.push(`if ask "Deploy step ${s.n}?"; then`);
    out.push('  if [ "$MODE" = preview ]; then');
    c.preview.forEach((l) => out.push(`    ${l}`));
    out.push('  else');
    c.apply.forEach((l) => out.push(`    ${l}`));
    out.push('  fi', 'fi', '');
  }
  out.push('echo; echo "Done ($MODE). After an apply, run ./verify.sh and paste its output into the bundle’s Verify page."');
  return `${out.join('\n')}\n`;
}

const SHELL_CLI = /^(az|aws|gcloud|gsutil|bq|terraform|curl|kubectl|jq|bash|sh|python3?)\b/;
/**
 * True only for commands that read and never write: each part of the pipeline is a known
 * read verb (show, list, describe, get…) or a text filter, and nothing returns a secret.
 * Anything else is listed for a person to run, never executed by verify.sh.
 */
export function readOnly(cmd: string): boolean {
  const bare = cmd.replace(/'[^']*'|"(?:[^"\\]|\\.)*"/g, 'Q').replace(/\\\n/g, ' ');
  if (/[`<]|\$\(|>|\b(eval|sudo|rm|exec|source)\b/.test(bare.replace(/2>&1/g, ''))) return false;
  const parts = bare.split(/\n|;|&&|\|\||\|/).map((x) => x.trim()).filter(Boolean);
  if (!parts.length) return false;
  const words = (x: string) => x.split(/\s+/).filter((w) => w && !w.startsWith('-') && w !== 'Q');
  const SECRETY = /^(list-keys|keys|secret|secrets|list-connection-strings|get-access-token|print-access-token|get-secret-value|get-parameter|get-parameters|get-session-token|get-login-password|get-authorization-token|get-credentials|access)$/;
  return parts.every((part) => {
    const [tool, ...rest] = words(part);
    if (!tool) return false;
    if (['jq', 'grep', 'head', 'tail', 'wc', 'sort', 'uniq', 'cut', 'tr', 'echo'].includes(tool)) return true;
    if (rest.some((x) => SECRETY.test(x))) return false;
    if (tool === 'az') return rest.some((x) => /^(show|list|summarize|query|exists|get)$/.test(x));
    if (tool === 'aws') return rest[0] === 's3' ? rest[1] === 'ls' : /^(describe-|list-|get-)/.test(rest[1] ?? '');
    if (tool === 'gcloud' || tool === 'bq') return rest.some((x) => /^(describe|list|get-iam-policy|read|show|ls)$/.test(x));
    if (tool === 'gsutil') return rest[0] === 'ls';
    if (tool === 'terraform') return ['output', 'show'].includes(rest[0] ?? '') || (rest[0] === 'state' && rest[1] === 'list');
    return false;
  });
}

const norm = (x: string) => x.toLowerCase().replace(/[^a-z0-9]/g, '');

/** A value the bundle already knows for a <placeholder>: from where it deploys, or a parameter of the same name. */
function knownValue(ph: string, p: Plan, b: Pick<Bundle, 'target'>): string {
  const n = norm(ph);
  const t = b.target ?? {};
  if (['resourcegroup', 'rg', 'resourcegroupname'].includes(n)) return t.resourceGroup ?? '';
  if (['mgid', 'managementgroupid', 'managementgroup'].includes(n)) return t.managementGroupId ?? '';
  if (['location', 'azureregion'].includes(n)) return t.location ?? '';
  if (['region', 'awsregion'].includes(n)) return t.awsRegion ?? t.location ?? '';
  for (const s of p.steps) for (const [k, v] of Object.entries(s.params)) if ([n, `${n}name`, `${n}id`].includes(norm(k))) return String(v);
  return '';
}

/** verify.sh: runs each read-only check the catalog names and prints one JSON line per check. */
export function verifySh(p: Plan, b: Pick<Bundle, 'name' | 'id' | 'target'>): string {
  // A deployment-name placeholder is this step's own deployment, which deploy.sh names.
  const checks = p.steps.flatMap((s) => (s.entry.verification ?? []).map((c) => ({
    ...c, title: `${pad(s.n)} ${c.check}`,
    command: c.command?.replace(/<(deployment-name|deployment|deploymentName)>/g, `abstract-${s.slug}`.slice(0, 64)),
  })));
  const runnable = (c: { command?: string }) => !!c.command && SHELL_CLI.test(c.command.trim());
  const holes = new Map<string, string>();
  for (const c of checks.filter(runnable)) for (const m of c.command!.matchAll(/<([^<>\s]{1,40})>/g)) holes.set(m[1]!, `PH_${m[1]!.replace(/[^A-Za-z0-9]+/g, '_').replace(/^_|_$/g, '')}`);
  const out = [
    '#!/usr/bin/env bash',
    `# Checks for ${b.name} (bundle ${b.id}). Prints one JSON line per check; paste the output into the Verify page.`,
    '# "passed" means the command ran and printed something. Read each detail against what healthy looks like in README.md.',
    '# It only runs commands that read (show, list, describe, get). Anything else, and every query or console check,',
    '# is listed as not_started with what to run and where.',
    'set -uo pipefail',
    'emit() { python3 -c \'import json,sys;print(json.dumps({"check":sys.argv[1],"status":sys.argv[2],"detail":sys.argv[3][:500]}))\' "$1" "$2" "$3"; }',
    '',
  ];
  for (const [ph, v] of holes) out.push(`${v}="\${${v}:-${knownValue(ph, p, b).replace(/["$`\\]/g, '')}}"   # fills <${ph}>`);
  out.push('');
  for (const c of checks) {
    const title = q(c.title);
    if (!c.command) { out.push(`emit ${title} not_started ${q(`Check by hand: ${c.healthy ?? 'see README.md'}`)}`); continue; }
    if (runnable(c) && !readOnly(c.command)) { out.push(`emit ${title} not_started ${q(`Not run automatically because it is not a read-only command. Read it, then run it yourself: ${c.command.replace(/\s+/g, ' ').trim()}`)}`); continue; }
    if (!runnable(c)) { out.push(`emit ${title} not_started ${q(`Run this query where the data lands: ${c.command.replace(/\s+/g, ' ').trim()}${c.healthy ? ` — healthy: ${c.healthy}` : ''}`)}`); continue; }
    const needed = [...new Set([...c.command.matchAll(/<([^<>\s]{1,40})>/g)].map((m) => holes.get(m[1]!)!))];
    let cmd = c.command;
    for (const [ph, v] of holes) cmd = cmd.split(`<${ph}>`).join(`\${${v}}`);
    const guard = needed.length ? `if ${needed.map((v) => `[ -z "\${${v}}" ]`).join(' || ')}; then emit ${title} not_started ${q(`Set ${needed.join(', ')} at the top of verify.sh`)}; else ` : '';
    out.push(`${guard}o=$( { ${cmd}
; } 2>&1 ); rc=$?; if [ $rc -eq 0 ] && [ -n "$o" ]; then emit ${title} passed "$o"; else emit ${title} failed "exit $rc: $o"; fi${needed.length ? '; fi' : ''}`);
  }
  if (!checks.length) out.push(`emit 'No checks' not_started 'The templates in this bundle name no verification commands yet.'`);
  return `${out.join('\n')}\n`;
}

export function readme(p: Plan, b: Bundle, c: Catalog): string {
  const L: string[] = [
    `# ${b.name}`, '',
    `Workspace \`${b.workspace}\` · ${p.steps.length} templates · built by ${b.createdBy} · catalog commit \`${b.catalogCommit}\`.`, '',
    'Run `./deploy.sh` first: it previews every step and creates nothing. Then `./deploy.sh apply`, then `./verify.sh`.',
    'Secrets are never in this bundle. Anything secret is asked for at run time and is not stored.', '',
  ];
  for (const s of p.steps) {
    const e = s.entry;
    L.push(`## ${pad(s.n)} ${e.title}`, '', e.summary, '', `Format: ${s.format.label} (\`${s.format.path}\`) · evidence: ${s.format.tier}`, '');
    if (e.creates?.length) L.push('**Creates**', '', ...e.creates.map((x) => `- ${x}`), '');
    if (e.never_touches?.length) L.push('**Never touches**', '', ...e.never_touches.map((x) => `- ${x}`), '');
    if (e.permissions?.length) L.push('**Permissions**', '', ...e.permissions.map((x) => `- ${x.who}: ${x.role} on ${x.scope}${x.why ? ` — ${x.why}` : ''}`), '');
    if (e.prerequisites?.length) L.push('**Before you start**', '', ...e.prerequisites.map((x) => `- ${x}`), '');
    if (s.secrets.length) L.push(`**Asked for at run time:** ${s.secrets.map((x) => `\`${x.name}\``).join(', ')}`, '');
    if (s.missing.length) L.push(`**Still needed:** ${s.missing.map((x) => `\`${x.name}\``).join(', ')}`, '');
    if (e.deploy_command) L.push("**The template's own instructions**", '', '```bash', e.deploy_command.trim(), '```', '');
    if (e.verification?.length) L.push('**What healthy looks like**', '', ...e.verification.map((v) => `- ${v.check}: ${v.healthy ?? ''}`), '');
  }
  L.push('---', `Generated from ${c.source.repo} @ ${c.source.commit}.`);
  return `${L.join('\n')}\n`;
}

async function sha256(text: string): Promise<string> {
  const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return [...new Uint8Array(d)].map((x) => x.toString(16).padStart(2, '0')).join('');
}

/** Build the zip. Every template file is checked against the catalog's sha256 before it goes in. */
export async function zip(b: Bundle, c: Catalog, fetchFiles: (paths: string[]) => Promise<{ path: string; content: string }[]>): Promise<Blob> {
  const { default: JSZip } = await import('jszip');
  const p = plan(b, c);
  const z = new JSZip();
  const root = z.folder(`${b.workspace}-${b.id.slice(0, 8)}`)!;
  const got: { path: string; content: string }[] = [];
  for (let i = 0; i < p.files.length; i += 60) got.push(...(await fetchFiles(p.files.slice(i, i + 60))));
  for (const f of got) {
    if ((await sha256(f.content)) !== c.files[f.path]?.sha256) throw new Error(`${f.path} does not match the catalog. Nothing was downloaded.`);
    root.file(f.path, f.content);
  }
  for (const s of p.steps) if (s.paramFile && s.paramContent !== null) root.file(s.paramFile, `${s.paramContent}\n`);
  root.file('deploy.sh', deploySh(p, b), { unixPermissions: 0o755 });
  root.file('verify.sh', verifySh(p, b), { unixPermissions: 0o755 });
  root.file('README.md', readme(p, b, c));
  root.file('manifest.json', `${JSON.stringify({
    bundle: { id: b.id, name: b.name, workspace: b.workspace, cloud: b.cloud, status: b.status, createdBy: b.createdBy, reviewedBy: b.reviewedBy ?? null },
    catalog: c.source, generatedAt: new Date().toISOString(),
    steps: p.steps.map((s) => ({ n: s.n, entry: s.entry.id, format: s.format.kind, path: s.format.path, paramFile: s.paramFile })),
    files: p.files.map((f) => ({ path: f, sha256: c.files[f]?.sha256 })),
  }, null, 2)}\n`);
  return z.generateAsync({ type: 'blob', platform: 'UNIX' });
}
