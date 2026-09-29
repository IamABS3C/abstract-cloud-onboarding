import { expect, it } from 'vitest';
import { RuleError, checkPaths, parseGroups } from '../src/rules';

const files = { 'templates/a.bicep': { size: 10 }, 'templates/b.yaml': { size: 4_400_000 }, 'templates/c.yaml': { size: 200_000 } };
const err = (f: () => unknown) => { try { f(); } catch (e) { return e as RuleError; } throw new Error('expected a RuleError'); };

it('serves only catalog paths', () => {
  expect(checkPaths(['templates/a.bicep', 'templates/a.bicep'], files)).toEqual(['templates/a.bicep']);
  expect(err(() => checkPaths(['templates/gcp/terraform/deployments/02-audit-logs-organization/terraform.tfvars'], files)).status).toBe(404);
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

import { launchStackUrl, pickFormat, shellCommand } from '../src/rules';
const entries = [{ id: 'aws.k', cloud: 'aws', deploy: { launch_stack: true }, formats: [{ kind: 'cloudformation', path: 'templates/k.yaml', recommended: true, zip: { key: 'zips/aws.k/0-cloudformation.zip', name: 'aws.k-cloudformation.zip', folder: 'aws.k-cloudformation' } }, { kind: 'shell', path: 'x.sh' }] }];
it('links only catalog entries and formats that have a zip', () => {
  expect(pickFormat({ entryId: 'aws.k' }, entries).format.kind).toBe('cloudformation');
  expect(err(() => pickFormat({ entryId: 'nope' }, entries)).status).toBe(404);
  expect(err(() => pickFormat({ entryId: 'aws.k', format: 1 }, entries)).status).toBe(404);
  expect(err(() => pickFormat({ entryId: 'aws.k', format: 'x' }, entries)).status).toBe(404);
  expect(err(() => pickFormat({ entryId: 'aws.k', region: 'us-east-1; rm' }, entries)).status).toBe(400);
});
it('builds the shell command and the Launch Stack URL', () => {
  expect(shellCommand('https://b.s3/x?sig=1&a=2', 'aws.k-cloudformation')).toBe("curl -fsSL 'https://b.s3/x?sig=1&a=2' -o abstract-template.zip && unzip -oq abstract-template.zip && cd 'aws.k-cloudformation' && ls");
  const u = launchStackUrl('https://b.s3/t.yaml?X-Amz=1&y=2', 'eu-west-1', 'abstract-k');
  expect(u).toContain('https://eu-west-1.console.aws.amazon.com/cloudformation/home?region=eu-west-1#/stacks/create/review?templateURL=https%3A%2F%2Fb.s3%2Ft.yaml%3FX-Amz%3D1%26y%3D2&stackName=abstract-k');
});

import { guideCommand } from '../src/rules';
it('builds the guided-setup command: fetch, open the folder, open the walkthrough or run the script', () => {
  expect(guideCommand('https://b/x?s=1', 'abstract-gcp-setup', 'WALKTHROUGH.md', 'scripts/abstract-gcp-setup.sh'))
    .toBe("curl -fsSL 'https://b/x?s=1' -o abstract-setup.zip && unzip -oq abstract-setup.zip && cd 'abstract-gcp-setup' && chmod +x scripts/abstract-gcp-setup.sh && (cloudshell launch-tutorial WALKTHROUGH.md 2>/dev/null || ./scripts/abstract-gcp-setup.sh)");
});
