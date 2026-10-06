import { expect, it } from 'vitest';
import * as rules from '../src/rules';
import { RuleError, parseGroups, route } from '../src/rules';

it('parses groups in either claim shape', () => {
  expect(parseGroups('[security admin]')).toEqual(['security', 'admin']);
  expect(parseGroups(['a'])).toEqual(['a']);
  expect(parseGroups(undefined)).toEqual([]);
});

it('routes only health, me and staff', () => {
  expect(route('GET', '/health')).toBe('health');
  expect(route('GET', '/me/')).toBe('me');
  expect(route('GET', '/staff')).toBe('staff');
  for (const [m, p] of [['GET', '/catalog'], ['POST', '/files'], ['POST', '/links'], ['POST', '/staff'], ['GET', '/staff/x']] as const) {
    expect(route(m, p)).toBe(null);
  }
});

it('no presign helpers remain', () => {
  expect('checkPaths' in rules || 'pickFormat' in rules || 'launchStackUrl' in rules).toBe(false);
  expect(new RuleError(404, 'x').status).toBe(404);
});
