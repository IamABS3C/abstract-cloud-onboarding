// The onboarding API: one Lambda behind an HTTP API with a Cognito JWT authorizer.
// It serves the template catalog and the template files from a private bucket. It never
// deploys anything, stores nothing, and never accepts a secret.
import type { APIGatewayProxyEventV2WithJWTAuthorizer, APIGatewayProxyResultV2 } from 'aws-lambda';
import { GetObjectCommand, S3Client } from '@aws-sdk/client-s3';
import { getSignedUrl } from '@aws-sdk/s3-request-presigner';
import { type Caller, type LinkEntry, RuleError, checkPaths, guideCommand, launchStackUrl, parseGroups, pickFormat, shellCommand } from './rules';

const s3 = new S3Client({});
const BUCKET = process.env.DATA_BUCKET!;

interface Guide { script: string; walkthrough: string; zip: { key: string; name: string; folder: string } }
interface Catalog { files: Record<string, { size: number; sha256: string }>; entries: LinkEntry[]; guides?: Record<string, Guide> }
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
      // Pictures travel as base64; everything else is text.
      if (/\.png$/i.test(p)) return { path: p, sha256: cat.files[p]!.sha256, encoding: 'base64', content: Buffer.from(await r.Body!.transformToByteArray()).toString('base64') };
      return { path: p, sha256: cat.files[p]!.sha256, content: await r.Body!.transformToString() };
    }));
    return json(200, { files });
  }
  // Short-lived links: the download, the cloud shell command that fetches the same zip, and for
  // CloudFormation the console's Launch Stack page. Nothing in the bucket is ever public.
  if (method === 'POST' && path === '/links') {
    const { catalog: cat } = await catalog();
    const guideId = (body(ev) as { guide?: unknown }).guide;
    if (guideId !== undefined) {
      const g = cat.guides && Object.hasOwn(cat.guides, String(guideId)) ? cat.guides[String(guideId)] : undefined;
      if (!g) throw new RuleError(404, 'No such guide.');
      const download = await getSignedUrl(s3, new GetObjectCommand({ Bucket: BUCKET, Key: g.zip.key, ResponseContentDisposition: `attachment; filename="${g.zip.name}"` }), { expiresIn: 900 });
      console.log(JSON.stringify({ level: 'info', event: 'links', who: who.email, guide: guideId }));
      return json(200, { download, shell: guideCommand(download, g.zip.folder, g.walkthrough, g.script), expiresInSeconds: 900 });
    }
    const { entry, format, region } = pickFormat(body(ev), cat.entries);
    const zip = format.zip!;
    const download = await getSignedUrl(s3, new GetObjectCommand({ Bucket: BUCKET, Key: zip.key, ResponseContentDisposition: `attachment; filename="${zip.name}"` }), { expiresIn: 900 });
    const out: Record<string, unknown> = { download, shell: shellCommand(download, zip.folder), expiresInSeconds: 900 };
    if (entry.deploy?.launch_stack && format.kind === 'cloudformation') {
      const tpl = await getSignedUrl(s3, new GetObjectCommand({ Bucket: BUCKET, Key: `files/${format.path}` }), { expiresIn: 3600 });
      out.launchStack = launchStackUrl(tpl, region, `abstract-${entry.id.replace(/^aws\./, '').replace(/[^a-z0-9-]/g, '-')}`.slice(0, 120));
    }
    console.log(JSON.stringify({ level: 'info', event: 'links', who: who.email, entry: entry.id, kind: format.kind }));
    return json(200, out);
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
