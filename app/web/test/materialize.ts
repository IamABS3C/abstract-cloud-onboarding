// Write a bundle to disk from the built catalog, exactly as the zip would hold it, so the
// generated deploy.sh can be run for real (preview) against a test account.
// Usage: tsx test/materialize.ts <outDir> <bundle.json>
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { deploySh, plan, verifySh } from '../src/bundle';

const [out, spec] = process.argv.slice(2) as [string, string];
const root = join(import.meta.dirname, '../../.build/data');
const catalog = JSON.parse(readFileSync(join(root, 'catalog.json'), 'utf8'));
const b = { id: 'local-test', status: 'draft', createdBy: 'local', createdAt: '', updatedAt: '', catalogCommit: catalog.source.commit, ...JSON.parse(readFileSync(spec, 'utf8')) };
const p = plan(b, catalog);
for (const f of p.files) { mkdirSync(dirname(join(out, f)), { recursive: true }); copyFileSync(join(root, 'files', f), join(out, f)); }
for (const s of p.steps) if (s.paramFile && s.paramContent !== null) { mkdirSync(dirname(join(out, s.paramFile)), { recursive: true }); writeFileSync(join(out, s.paramFile), `${s.paramContent}\n`); }
writeFileSync(join(out, 'deploy.sh'), deploySh(p, b), { mode: 0o755 });
writeFileSync(join(out, 'verify.sh'), verifySh(p, b), { mode: 0o755 });
console.log(`wrote ${p.steps.length} steps, ${p.files.length} files to ${out}`);
