import { expect, it } from 'vitest';
import type { Catalog, Entry, Param } from '../src/catalog';
import { readme } from '../src/download';

const param = (name: string, x: Partial<Param> = {}): Param => ({ name, type: 'string', description: '', default: null, default_is_expression: false, required: false, secret: false, allowed: null, ...x });
const e: Entry = {
  id: 'azure.x', cloud: 'azure', title: 'Event Hub source', summary: 'The base every Azure source builds on.', category: 'source', scope: 'Resource group', transport: 'event-hub',
  corpus: null, tier: 'validated', tier_evidence: '', depends_on_files: [], sources: [],
  creates: ['An Event Hubs namespace'], never_touches: ['Existing namespaces'], permissions: [{ who: 'Deployer', role: 'Contributor', scope: 'the resource group' }],
  deploy_command: 'az deployment group create -g <rg> --template-file eventhub-source.bicep',
  verification: [{ check: 'Namespace is active', command: 'az eventhubs namespace show -g <rg> -n <ns>', healthy: 'Active' }],
  formats: [{ kind: 'bicep', label: 'Bicep', path: 'templates/x.bicep', recommended: true, tier: 'validated', files: ['templates/x.bicep'],
    parameters: [param('namespaceName', { required: true, description: 'Globally unique.' }), param('sharedKey', { secret: true, required: true })] }],
};
const c = { version: 1, source: { repo: 'r', commit: 'abc1234', built_at: '' }, entries: [e], held: [], docs: [], files: {} } as Catalog;

it('the README carries what the page says and names secrets without values', () => {
  const md = readme(e, e.formats[0]!, c);
  for (const s of ['# Event Hub source', 'An Event Hubs namespace', 'Existing namespaces', 'Deployer: Contributor on the resource group',
    'az deployment group create', '`namespaceName` (string) — Globally unique.', '- `sharedKey`', 'healthy: Active', 'r @ abc1234']) expect(md).toContain(s);
  expect(md).toMatch(/## Secrets\n\nSet these at deploy time/);
  expect(md).not.toContain('`sharedKey` (string)');
});
