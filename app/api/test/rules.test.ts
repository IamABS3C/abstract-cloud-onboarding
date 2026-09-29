import { describe, expect, it } from 'vitest';
import { type Catalog, RuleError, canEdit, parseGroups, parseVerify, transition, validateBundle } from '../src/rules';

const catalog: Catalog = {
  files: {},
  entries: [
    { id: 'azure.event-hub.source', cloud: 'azure', title: 'Event Hub source', formats: [{ kind: 'bicep', recommended: true, parameters: [
      { name: 'namespaceName' }, { name: 'sku', allowed: ['Standard', 'Premium'] }, { name: 'sharedKey', secret: true },
    ] }] },
    { id: 'aws.kinesis', cloud: 'aws', title: 'Kinesis', formats: [{ kind: 'cloudformation', recommended: true, parameters: [] }] },
  ],
};
const good = { name: 'Azure pilot', workspace: 'northwind-logistics', cloud: 'azure', items: [{ entryId: 'azure.event-hub.source', formatKind: 'bicep', params: { namespaceName: 'evhns-x', sku: 'Standard' } }] };
const err = (f: () => unknown) => { try { f(); } catch (e) { return e as RuleError; } throw new Error('expected a RuleError'); };

describe('validateBundle', () => {
  it('accepts a valid bundle and drops empty values', () => {
    const b = validateBundle({ ...good, items: [{ ...good.items[0], params: { namespaceName: 'evhns-x', sku: '' } }] }, catalog);
    expect(b.items[0]!.params).toEqual({ namespaceName: 'evhns-x' });
  });
  it('refuses a secret parameter outright', () => {
    expect(err(() => validateBundle({ ...good, items: [{ ...good.items[0], params: { sharedKey: 'x' } }] }, catalog)).message).toMatch(/never entered here/);
  });
  it('refuses unknown parameters, disallowed values, other clouds and duplicates', () => {
    expect(err(() => validateBundle({ ...good, items: [{ ...good.items[0], params: { bogus: 1 } }] }, catalog)).status).toBe(400);
    expect(err(() => validateBundle({ ...good, items: [{ ...good.items[0], params: { sku: 'Basic' } }] }, catalog)).message).toMatch(/one of/);
    expect(err(() => validateBundle({ ...good, items: [{ entryId: 'aws.kinesis', formatKind: 'cloudformation', params: {} }] }, catalog)).message).toMatch(/not a azure/);
    expect(err(() => validateBundle({ ...good, items: [good.items[0], good.items[0]] }, catalog)).message).toMatch(/already/);
  });
  it('refuses a bad workspace or name', () => {
    expect(err(() => validateBundle({ ...good, workspace: 'Northwind Logistics' }, catalog)).status).toBe(400);
    expect(err(() => validateBundle({ ...good, name: '<script>' }, catalog)).status).toBe(400);
  });
});

describe('transition', () => {
  const author = { email: 'a@x.test', groups: [] };
  const reviewer = { email: 'r@x.test', groups: ['security'] };
  const reviewerAuthor = { email: 'a@x.test', groups: ['security'] };
  it('walks draft → review → approved → deployed', () => {
    expect(transition('draft', 'submit', author, author.email)).toBe('review_pending');
    expect(transition('review_pending', 'approve', reviewer, author.email)).toBe('approved');
    expect(transition('approved', 'mark_deployed', author, author.email)).toBe('deployed');
  });
  it('keeps review separate from authorship', () => {
    expect(err(() => transition('review_pending', 'approve', reviewerAuthor, author.email)).status).toBe(403);
    expect(err(() => transition('review_pending', 'approve', author, author.email)).status).toBe(403);
    expect(err(() => transition('draft', 'submit', reviewer, author.email)).status).toBe(403);
  });
  it('refuses actions that do not fit the status', () => {
    expect(err(() => transition('draft', 'approve', reviewer, author.email)).status).toBe(409);
    expect(err(() => transition('review_pending', 'mark_deployed', author, author.email)).status).toBe(409);
  });
  it('only lets the author edit before approval', () => {
    expect(canEdit('draft', author, author.email)).toBe(true);
    expect(canEdit('approved', author, author.email)).toBe(false);
    expect(canEdit('draft', reviewer, author.email)).toBe(false);
  });
});

describe('parseVerify', () => {
  it('reads result lines and ignores everything else', () => {
    const out = 'Checking…\n{"check":"Assignments","status":"passed","detail":"4"}\nnoise\n{"check":"Events","status":"bogus"}\n{"check":"Hub","status":"failed","detail":"0 messages"}';
    expect(parseVerify(out).map((r) => r.status)).toEqual(['passed', 'failed']);
  });
  it('says so when there is nothing to read', () => {
    expect(err(() => parseVerify('hello')).status).toBe(400);
    expect(err(() => parseVerify('x'.repeat(70000))).status).toBe(413);
  });
});

it('parses groups in either claim shape', () => {
  expect(parseGroups('[security admin]')).toEqual(['security', 'admin']);
  expect(parseGroups(['a'])).toEqual(['a']);
  expect(parseGroups(undefined)).toEqual([]);
});

describe('target', () => {
  it('keeps valid fields and refuses odd ones', () => {
    const b = validateBundle({ ...good, target: { resourceGroup: 'rg-abstract', location: 'eastus2', awsRegion: '' } }, catalog);
    expect(b.target).toEqual({ resourceGroup: 'rg-abstract', location: 'eastus2' });
    expect(err(() => validateBundle({ ...good, target: { location: 'East US' } }, catalog)).status).toBe(400);
    expect(err(() => validateBundle({ ...good, target: { bogus: 'x' } }, catalog)).status).toBe(400);
    expect(err(() => validateBundle({ ...good, target: { awsRegion: 'us-gov-west-1' } }, catalog)).status).toBe(400);
  });
});

describe('after approval', () => {
  const author = { email: 'a@x.test', groups: [] };
  const other = { email: 'o@x.test', groups: [] };
  const devops = { email: 'd@x.test', groups: ['devops'] };
  it('an approval cannot be undone by reopening', () => {
    expect(err(() => transition('approved', 'reopen', author, author.email)).status).toBe(409);
    expect(err(() => transition('deployed', 'reopen', author, author.email)).status).toBe(409);
    expect(transition('review_pending', 'reopen', author, author.email)).toBe('draft');
  });
  it('only the author, devops or an admin marks it deployed', () => {
    expect(err(() => transition('approved', 'mark_deployed', other, author.email)).status).toBe(403);
    expect(transition('approved', 'mark_deployed', devops, author.email)).toBe('deployed');
  });
  it('accepts a numeric allowed value sent as text', () => {
    const c: Catalog = { files: {}, entries: [{ id: 'aws.k', cloud: 'aws', title: 'K', formats: [{ kind: 'cloudformation', recommended: true, parameters: [{ name: 'Shards', allowed: [1, 2, 4] }] }] }] };
    expect(validateBundle({ name: 'k', workspace: 'w', cloud: 'aws', items: [{ entryId: 'aws.k', formatKind: 'cloudformation', params: { Shards: '2' } }] }, c).items[0]!.params.Shards).toBe('2');
  });
});
