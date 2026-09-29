import { expect, it } from 'vitest';
import { RuleError, checkPaths, parseGroups } from '../src/rules';

const files = { 'templates/a.bicep': { size: 10 }, 'templates/b.yaml': { size: 4_400_000 }, 'templates/c.yaml': { size: 200_000 } };
const err = (f: () => unknown) => { try { f(); } catch (e) { return e as RuleError; } throw new Error('expected a RuleError'); };

it('serves only catalog paths', () => {
  expect(checkPaths(['templates/a.bicep', 'templates/a.bicep'], files)).toEqual(['templates/a.bicep']);
  expect(err(() => checkPaths(['templates/gcp/terraform/deployments/01-organization/terraform.tfvars'], files)).status).toBe(404);
  expect(err(() => checkPaths(['../catalog.json'], files)).status).toBe(404);
  expect(err(() => checkPaths(['constructor'], files)).status).toBe(404);
});
it('refuses empty, oversized and too-large requests', () => {
  expect(err(() => checkPaths([], files)).status).toBe(400);
  expect(err(() => checkPaths('templates/a.bicep', files)).status).toBe(400);
  expect(err(() => checkPaths(['templates/b.yaml', 'templates/c.yaml'], files)).status).toBe(413);
});
it('parses groups in either claim shape', () => {
  expect(parseGroups('[security admin]')).toEqual(['security', 'admin']);
  expect(parseGroups(['a'])).toEqual(['a']);
  expect(parseGroups(undefined)).toEqual([]);
});
