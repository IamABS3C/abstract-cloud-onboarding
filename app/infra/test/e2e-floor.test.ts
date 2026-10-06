import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, it } from 'vitest';

// release.sh refuses a run with fewer PASS lines than its floor, and it checks that floor only after
// the stack and the web app are deployed. A floor above what e2e can print fails every release
// after it has changed the live site, so the two numbers are pinned together here.
it('the release floor equals the number of checks e2e prints', () => {
  const e2e = readFileSync(join(import.meta.dirname, '../scripts/e2e.ts'), 'utf8');
  const checks = e2e.split('\n').filter((l) => /(^|[^A-Za-z])(expect|pass)\(/.test(l) && !/const (pass|expect) =|\? pass\(/.test(l)).length;
  const release = readFileSync(join(import.meta.dirname, '../../../scripts/release.sh'), 'utf8');
  const floor = Number(/\[ "\$passes" -ge (\d+) \]/.exec(release)?.[1]);
  expect(checks).toBeGreaterThan(0);
  expect(floor).toBe(checks);
});
