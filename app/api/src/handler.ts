// The onboarding API: one Lambda behind an HTTP API with a Cognito JWT authorizer. It serves the
// staff catalog from a private bucket to signed-in staff. Customers never call it: the public
// catalog is a static file on the site. It deploys nothing, stores nothing, accepts no secret.
import type { APIGatewayProxyEventV2WithJWTAuthorizer, APIGatewayProxyResultV2 } from 'aws-lambda';
import { GetObjectCommand, S3Client } from '@aws-sdk/client-s3';
import { type Caller, RuleError, parseGroups, route } from './rules';

const s3 = new S3Client({});
const BUCKET = process.env.DATA_BUCKET!;

let cached: { at: number; raw: string } | null = null;
async function staff() {
  if (cached && Date.now() - cached.at < 60_000) return cached.raw;
  const r = await s3.send(new GetObjectCommand({ Bucket: BUCKET, Key: 'staff.json' }));
  cached = { at: Date.now(), raw: await r.Body!.transformToString() };
  return cached.raw;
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

async function handle(ev: APIGatewayProxyEventV2WithJWTAuthorizer): Promise<APIGatewayProxyResultV2> {
  const r = route(ev.requestContext.http.method, ev.rawPath);
  if (r === 'health') return json(200, { ok: true });
  if (r === null) return json(404, { detail: 'Not found' });
  const who = caller(ev);
  if (r === 'me') return json(200, who);
  console.log(JSON.stringify({ level: 'info', event: 'staff', who: who.email }));
  return { statusCode: 200, headers: { 'content-type': 'application/json', 'cache-control': 'private, max-age=60' }, body: await staff() };
}

export async function handler(ev: APIGatewayProxyEventV2WithJWTAuthorizer): Promise<APIGatewayProxyResultV2> {
  try {
    return await handle(ev);
  } catch (e) {
    if (e instanceof RuleError) return json(e.status, { detail: e.message });
    console.error(JSON.stringify({ level: 'error', path: ev.rawPath, name: (e as Error).name, message: (e as Error).message }));
    return json(500, { detail: 'Something went wrong on our side. Try again.' });
  }
}
