import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, it } from 'vitest';

// At 390 px the header once scrolled sideways inside itself and clipped "Staff sign-in" off the right
// edge (measured: its right edge at 426 px). On a phone the nav wraps to its own row and is the only
// part allowed to scroll; the header itself must never scroll or it hides the sign-in button again.
it('on a phone only the nav scrolls sideways, never the header', () => {
  const css = readFileSync(join(import.meta.dirname, '../src/styles/app.css'), 'utf8');
  const phone = /@media \(max-width: 720px\) \{([\s\S]*?)\n\}/.exec(css)?.[1] ?? '';
  const rule = (sel: string) => new RegExp(`^\\s*${sel.replace('.', '\\.')} \\{([^}]*)\\}`, 'm').exec(phone)?.[1] ?? '';
  expect(rule('.hdr')).toMatch(/flex-wrap: wrap/);
  expect(rule('.hdr')).not.toMatch(/overflow/);
  expect(rule('.hdr__nav')).toMatch(/overflow-x: auto/);
  expect(rule('.hdr__nav')).toMatch(/order: 3/);
});
