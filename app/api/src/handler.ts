// The onboarding API: one Lambda behind an HTTP API with a Cognito JWT authorizer.
// It serves the template catalog and the template files from a private bucket. It never
// deploys anything, stores nothing, and never accepts a secret.
import type { APIGatewayProxyEventV2WithJWTAuthorizer, APIGatewayProxyResultV2 } from 'aws-lambda';
import { GetObjectCommand, S3Client } from '@aws-sdk/client-s3';
import { type Caller, RuleError, checkPaths, parseGroups } from './rules';

const s3 = new S3Client({});
const BUCKET = process.env.DATA_BUCKET!;

interface Catalog { files: Record<string, { size: number; sha256: string }> }
let cached: { at: number; catalog: Catalog; raw: string } | null = null;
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

function body(ev: APIGatewayProxyEventV2WithJWTAuthorizer): Record<string, unknown> {
  if (!ev.body) return {};
  const text = ev.isBase64Encoded ? Buffer.from(ev.body, 'base64').toString('utf8') : ev.body;
  try { return JSON.parse(text); } catch { throw new RuleError(400, 'Body is not valid JSON.'); }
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
    const { catalog: cat } = await catalog();
    const paths = checkPaths(body(ev).paths, cat.files);
    const files = await Promise.all(paths.map(async (p) => {
      const r = await s3.send(new GetObjectCommand({ Bucket: BUCKET, Key: `files/${p}` }));
      return { path: p, sha256: cat.files[p]!.sha256, content: await r.Body!.transformToString() };
    }));
    return json(200, { files });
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
