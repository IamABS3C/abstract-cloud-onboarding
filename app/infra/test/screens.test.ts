import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, it } from 'vitest';

// screens.ts once drove template ids that no longer existed. Every template it names must be a
// real templates/<cloud>/<id>/template.yml, and every route it visits one the app still serves.
const root = join(import.meta.dirname, '../../..');
const src = readFileSync(join(import.meta.dirname, '../scripts/screens.ts'), 'utf8');

it('every template the screenshot script opens exists', () => {
  const ids = [...src.matchAll(/\/templates\/([a-z0-9-]{3,})/g), ...src.matchAll(/const AZURE = '([a-z0-9-]+)'/g)].map((m) => m[1] ?? '');
  expect(ids.length).toBeGreaterThanOrEqual(3);
  for (const id of ids) {
    const cloud = id.split('-')[0] ?? '';
    expect(existsSync(join(root, 'templates', cloud, id, 'template.yml')), `templates/${cloud}/${id}/template.yml`).toBe(true);
  }
});

it('every page the screenshot script visits is a route the app serves', () => {
  const app = readFileSync(join(root, 'app/web/src/App.tsx'), 'utf8');
  const routes = [...app.matchAll(/<Route path="([^"]+)"/g)].map((m) => m[1] ?? '').filter((r) => r !== '*');
  const toRegex = (r: string) => new RegExp(`^${r.replace(/:[a-z]+/g, '[^/?]+')}(\\?.*)?$`);
  const paths = [...src.matchAll(/\['[^']+', [`']([^`']+)[`']/g)].map((m) => (m[1] ?? '').replace('${AZURE}', 'x'));
  expect(paths.length).toBeGreaterThanOrEqual(6);
  for (const p of paths) expect(routes.some((r) => toRegex(r).test(p)), p).toBe(true);
});
