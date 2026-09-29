// Downloads: a template's files at their repo paths (so relative references keep working),
// checked against the catalog's sha256, plus a README with what the catalog knows about it.
import { api } from './api';
import { type Catalog, type Entry, type Format, TIER, kindLabel } from './catalog';

export function saveBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

async function sha256(text: string): Promise<string> {
  const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return [...new Uint8Array(d)].map((x) => x.toString(16).padStart(2, '0')).join('');
}

async function fetchChecked(paths: string[], c: Catalog) {
  const out: { path: string; content: string }[] = [];
  for (let i = 0; i < paths.length; i += 60) out.push(...(await api.files(paths.slice(i, i + 60))).files);
  for (const f of out) if ((await sha256(f.content)) !== c.files[f.path]?.sha256) throw new Error(`${f.path} does not match the catalog. Nothing was downloaded.`);
  return out;
}

/** The README that travels with a download: everything the template page says, in plain text. */
export function readme(e: Entry, f: Format, c: Catalog): string {
  const L = [`# ${e.title}`, '', e.summary, '',
    `Format: ${kindLabel(f.kind)} (\`${f.path}\`) · evidence: ${TIER[f.tier].label} — ${TIER[f.tier].means}`,
    `From ${c.source.repo} @ ${c.source.commit}.`, ''];
  const list = (title: string, xs?: string[]) => { if (xs?.length) L.push(`## ${title}`, '', ...xs.map((x) => `- ${x}`), ''); };
  list('Before you start', e.prerequisites);
  list('What it creates', e.creates);
  list('What it never touches', e.never_touches);
  if (e.permissions?.length) L.push('## Permissions', '', ...e.permissions.map((p) => `- ${p.who}: ${p.role} on ${p.scope}${p.why ? ` — ${p.why}` : ''}`), '');
  if (e.deploy_command) L.push('## Deploy', '', '```bash', e.deploy_command.trim(), '```', '');
  const req = f.parameters.filter((p) => p.required && !p.secret);
  const sec = f.parameters.filter((p) => p.secret);
  if (req.length) L.push('## Required parameters', '', ...req.map((p) => `- \`${p.name}\` (${p.type})${p.description ? ` — ${p.description}` : ''}`), '');
  if (sec.length) L.push('## Secrets', '', 'Set these at deploy time. Never commit them to a parameter file.', '', ...sec.map((p) => `- \`${p.name}\``), '');
  if (e.verification?.length) L.push('## Verify', '', ...e.verification.flatMap((v) => [`- **${v.check}**${v.healthy ? ` — healthy: ${v.healthy}` : ''}`, ...(v.command ? ['', '  ```', `  ${v.command.trim().replace(/\n/g, '\n  ')}`, '  ```'] : [])]), '');
  return `${L.join('\n')}\n`;
}

/** Download one format of a template. The recommended format also brings the files it depends on. */
export async function downloadTemplate(e: Entry, f: Format, c: Catalog) {
  // The recommended format also brings its dependencies and any file its deploy steps name.
  const named = f.recommended ? e.formats.filter((x) => x !== f && e.deploy_command?.includes(x.path)).flatMap((x) => x.files) : [];
  const paths = [...new Set([...f.files, ...(f.recommended ? [...e.depends_on_files, ...named] : [])])];
  const files = await fetchChecked(paths, c);
  const { default: JSZip } = await import('jszip');
  const z = new JSZip();
  const root = z.folder(`${e.id}-${f.kind}`)!;
  for (const x of files) root.file(x.path, x.content);
  root.file('README.md', readme(e, f, c));
  saveBlob(await z.generateAsync({ type: 'blob', platform: 'UNIX' }), `${e.id}-${f.kind}.zip`);
}

/** A single reference document, as itself. */
export async function downloadDoc(path: string, c: Catalog) {
  const [f] = await fetchChecked([path], c);
  saveBlob(new Blob([f!.content], { type: 'text/markdown' }), path.split('/').pop()!);
}
