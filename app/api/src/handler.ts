// The onboarding API: one Lambda behind an HTTP API with a Cognito JWT authorizer.
// It serves the catalog and template files from a private bucket and keeps bundles,
// their review trail and verify results in DynamoDB. It never deploys anything and
// never accepts a secret.
import { randomUUID } from 'node:crypto';
import type { APIGatewayProxyEventV2WithJWTAuthorizer, APIGatewayProxyResultV2 } from 'aws-lambda';
import { GetObjectCommand, S3Client } from '@aws-sdk/client-s3';
import { DynamoDBClient } from '@aws-sdk/client-dynamodb';
import { DynamoDBDocumentClient, GetCommand, QueryCommand, TransactWriteCommand } from '@aws-sdk/lib-dynamodb';
import {
  type Action, type BundleInput, type Caller, type Catalog, type CheckResult, type Status,
  RuleError, canEdit, canOperate, parseGroups, parseVerify, transition, validateBundle,
} from './rules';

const s3 = new S3Client({});
const ddb = DynamoDBDocumentClient.from(new DynamoDBClient({}), { marshallOptions: { removeUndefinedValues: true } });
const BUCKET = process.env.DATA_BUCKET!;
const TABLE = process.env.TABLE!;
const MAX_BATCH_BYTES = 4_500_000;

interface Bundle extends BundleInput {
  id: string; status: Status; createdBy: string; createdAt: string; updatedAt: string;
  reviewedBy?: string; verify?: { at: string; by: string; results: CheckResult[] };
  catalogCommit: string; catalogHash?: string;
}

let cached: { at: number; catalog: Catalog & { source?: { commit?: string; hash?: string } }; raw: string } | null = null;
async function catalog() {
  if (cached && Date.now() - cached.at < 60_000) return cached;
  const r = await s3.send(new GetObjectCommand({ Bucket: BUCKET, Key: 'catalog.json' }));
  const raw = await r.Body!.transformToString();
  cached = { at: Date.now(), catalog: JSON.parse(raw), raw };
  return cached;
}

const json = (status: number, body: unknown): APIGatewayProxyResultV2 => ({
  statusCode: status, headers: { 'content-type': 'application/json', 'cache-control': 'no-store' }, body: JSON.stringify(body),
});

function caller(ev: APIGatewayProxyEventV2WithJWTAuthorizer): Caller {
  const c = ev.requestContext.authorizer?.jwt?.claims ?? {};
  const email = String(c.email ?? '');
  if (!email) throw new RuleError(401, 'Sign in again.');
  return { email, groups: parseGroups(c['cognito:groups']) };
}

function body(ev: APIGatewayProxyEventV2WithJWTAuthorizer): unknown {
  if (!ev.body) return {};
  const text = ev.isBase64Encoded ? Buffer.from(ev.body, 'base64').toString('utf8') : ev.body;
  try { return JSON.parse(text); } catch { throw new RuleError(400, 'Body is not valid JSON.'); }
}

async function getBundle(id: string): Promise<Bundle> {
  if (!/^[0-9a-f-]{36}$/.test(id)) throw new RuleError(404, 'No such bundle.');
  const r = await ddb.send(new GetCommand({ TableName: TABLE, Key: { pk: `BUNDLE#${id}`, sk: 'META' } }));
  if (!r.Item) throw new RuleError(404, 'No such bundle.');
  const { pk: _pk, sk: _sk, gsi1pk: _g1, gsi1sk: _g2, ...b } = r.Item;
  return b as Bundle;
}

async function events(id: string) {
  const r = await ddb.send(new QueryCommand({
    TableName: TABLE, KeyConditionExpression: 'pk = :p AND begins_with(sk, :e)',
    ExpressionAttributeValues: { ':p': `BUNDLE#${id}`, ':e': 'EVENT#' }, ScanIndexForward: true,
  }));
  return (r.Items ?? []).map(({ type, by, at, note, from, to }) => ({ type, by, at, note, from, to }));
}

/** Write the bundle and its event together, and only if nobody changed it since it was read. */
async function save(b: Bundle, prevUpdatedAt: string | null, event: Record<string, unknown>) {
  const meta = { pk: `BUNDLE#${b.id}`, sk: 'META', gsi1pk: 'BUNDLE', gsi1sk: `${b.updatedAt}#${b.id}`, ...b };
  await ddb.send(new TransactWriteCommand({
    TransactItems: [
      { Put: prevUpdatedAt
        ? { TableName: TABLE, Item: meta, ConditionExpression: 'updatedAt = :u', ExpressionAttributeValues: { ':u': prevUpdatedAt } }
        : { TableName: TABLE, Item: meta, ConditionExpression: 'attribute_not_exists(pk)' } },
      { Put: { TableName: TABLE, Item: { pk: `BUNDLE#${b.id}`, sk: `EVENT#${b.updatedAt}#${randomUUID().slice(0, 8)}`, at: b.updatedAt, ...event } } },
    ],
  })).catch((e: Error) => {
    if (e.name === 'TransactionCanceledException') throw new RuleError(409, 'Someone else changed this bundle. Reload and try again.');
    throw e;
  });
}

async function route(ev: APIGatewayProxyEventV2WithJWTAuthorizer): Promise<APIGatewayProxyResultV2> {
  const method = ev.requestContext.http.method;
  const path = ev.rawPath.replace(/\/+$/, '') || '/';
  if (method === 'GET' && path === '/health') return json(200, { ok: true });

  const who = caller(ev);
  if (method === 'GET' && path === '/me') return json(200, who);

  if (method === 'GET' && path === '/catalog') {
    const c = await catalog();
    return { statusCode: 200, headers: { 'content-type': 'application/json', 'cache-control': 'private, max-age=60' }, body: c.raw };
  }

  if (method === 'POST' && path === '/files') {
    const b = body(ev) as { paths?: unknown };
    const { catalog: cat } = await catalog();
    if (!Array.isArray(b.paths) || !b.paths.length || b.paths.length > 400) throw new RuleError(400, 'Ask for 1 to 400 files.');
    const paths = [...new Set(b.paths.map(String))];
    const unknown = paths.filter((p) => !cat.files[p]);
    if (unknown.length) throw new RuleError(404, `Not in the catalog: ${unknown.slice(0, 3).join(', ')}`);
    const total = paths.reduce((n, p) => n + cat.files[p]!.size, 0);
    if (total > MAX_BATCH_BYTES) throw new RuleError(413, 'Too many bytes in one request. Ask for fewer files.');
    const files = await Promise.all(paths.map(async (p) => {
      const r = await s3.send(new GetObjectCommand({ Bucket: BUCKET, Key: `files/${p}` }));
      return { path: p, sha256: cat.files[p]!.sha256, content: await r.Body!.transformToString() };
    }));
    return json(200, { files });
  }

  if (method === 'GET' && path === '/bundles') {
    const r = await ddb.send(new QueryCommand({
      TableName: TABLE, IndexName: 'byUpdated', KeyConditionExpression: 'gsi1pk = :b',
      ExpressionAttributeValues: { ':b': 'BUNDLE' }, ScanIndexForward: false, Limit: 100,
    }));
    const bundles = (r.Items ?? []).map(({ id, name, workspace, cloud, status, createdBy, updatedAt, reviewedBy, items }) =>
      ({ id, name, workspace, cloud, status, createdBy, updatedAt, reviewedBy, itemCount: Array.isArray(items) ? items.length : 0, entryIds: (items ?? []).map((i: { entryId: string }) => i.entryId) }));
    return json(200, { bundles });
  }

  if (method === 'POST' && path === '/bundles') {
    const { catalog: cat } = await catalog();
    const input = validateBundle(body(ev), cat);
    const now = new Date().toISOString();
    const b: Bundle = { ...input, id: randomUUID(), status: 'draft', createdBy: who.email, createdAt: now, updatedAt: now, catalogCommit: cat.source?.commit ?? 'unknown', catalogHash: cat.source?.hash };
    await save(b, null, { type: 'created', by: who.email });
    return json(201, b);
  }

  const m = path.match(/^\/bundles\/([^/]+)(\/actions|\/verify)?$/);
  if (m) {
    const id = m[1]!;
    const tail = m[2];
    if (method === 'GET' && !tail) {
      const [b, ev2] = await Promise.all([getBundle(id), events(id)]);
      return json(200, { ...b, events: ev2 });
    }
    if (method === 'PUT' && !tail) {
      const prev = await getBundle(id);
      if (!canEdit(prev.status, who, prev.createdBy)) throw new RuleError(409, 'Only its author can edit a bundle, and only before it is approved.');
      const { catalog: cat } = await catalog();
      const input = validateBundle(body(ev), cat);
      const b: Bundle = { ...prev, ...input, status: 'draft', reviewedBy: undefined, updatedAt: new Date().toISOString(), catalogCommit: cat.source?.commit ?? prev.catalogCommit, catalogHash: cat.source?.hash };
      await save(b, prev.updatedAt, { type: 'edited', by: who.email, from: prev.status, to: 'draft' });
      return json(200, b);
    }
    if (method === 'POST' && tail === '/actions') {
      const a = body(ev) as { action?: string; note?: unknown };
      const action = String(a.action ?? '') as Action;
      if (!['submit', 'approve', 'request_changes', 'mark_deployed', 'reopen'].includes(action)) throw new RuleError(400, 'Unknown action.');
      const note = typeof a.note === 'string' ? a.note.slice(0, 1000) : undefined;
      if (action === 'request_changes' && !note?.trim()) throw new RuleError(400, 'Say what needs to change.');
      const prev = await getBundle(id);
      const to = transition(prev.status, action, who, prev.createdBy);
      // Approve what will be downloaded: a bundle saved against an older catalog is re-saved first.
      if (action === 'approve') {
        const { catalog: cat } = await catalog();
        if (!prev.catalogHash || prev.catalogHash !== cat.source?.hash) throw new RuleError(409, `The templates changed since this bundle was saved (catalog ${prev.catalogCommit} → ${cat.source?.commit}). Its author re-saves it, then it is reviewed again.`);
      }
      const b: Bundle = { ...prev, status: to, updatedAt: new Date().toISOString(), reviewedBy: action === 'approve' || action === 'request_changes' ? who.email : prev.reviewedBy };
      await save(b, prev.updatedAt, { type: action, by: who.email, note, from: prev.status, to });
      return json(200, b);
    }
    if (method === 'POST' && tail === '/verify') {
      const results = parseVerify((body(ev) as { output?: unknown }).output);
      const prev = await getBundle(id);
      if (prev.status !== 'approved' && prev.status !== 'deployed') throw new RuleError(409, 'Verify results are recorded after a bundle is approved.');
      if (!canOperate(who, prev.createdBy)) throw new RuleError(403, 'Only its author, DevOps or an admin can record verify results.');
      const b: Bundle = { ...prev, updatedAt: new Date().toISOString(), verify: { at: new Date().toISOString(), by: who.email, results } };
      await save(b, prev.updatedAt, { type: 'verified', by: who.email, note: `${results.filter((r) => r.status === 'passed').length} of ${results.length} passed` });
      return json(200, b);
    }
  }
  return json(404, { detail: 'Not found' });
}

export async function handler(ev: APIGatewayProxyEventV2WithJWTAuthorizer): Promise<APIGatewayProxyResultV2> {
  try {
    return await route(ev);
  } catch (e) {
    if (e instanceof RuleError) return json(e.status, { detail: e.message });
    console.error(JSON.stringify({ level: 'error', path: ev.rawPath, name: (e as Error).name, message: (e as Error).message }));
    return json(500, { detail: 'Something went wrong on our side. Try again.' });
  }
}
