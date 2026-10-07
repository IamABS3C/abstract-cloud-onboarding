import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, it } from 'vitest';
import { nonEmpty } from '../scripts/counts';

it('a count of zero, or no count at all, is not enough', () => {
  expect(nonEmpty(1)).toBe(true);
  expect(nonEmpty(43, 12, 3)).toBe(true);
  for (const bad of [[0], [3, 0], [], [-1], [Number.NaN], [0.5]]) expect(nonEmpty(...bad)).toBe(false);
});

// Every PASS line in e2e that reports how many items it checked must come from a check that also
// requires at least one item, so "all 0 zips" can never be a pass again.
it('no e2e check reports a count it did not require to be at least one', () => {
  const e2e = readFileSync(join(import.meta.dirname, '../scripts/e2e.ts'), 'utf8').split('\n');
  const counted = e2e.filter((l) => /(^|[^A-Za-z])(expect|pass)\(/.test(l) && /`[^`]*\$\{[^}]*(length|zips|\bn\b)[^}]*\}/.test(l));
  expect(counted.length).toBeGreaterThan(0);
  for (const l of counted) expect(l, l.trim()).toMatch(/expect\(nonEmpty\(/);
});
