// End-to-end proof on staging: the public site signed out (catalog, zips, diagrams, Launch Stack
// copies), then staff data through Cognito with MFA, API Gateway, Lambda and S3. One e2e user.
// Prints PASS lines and never a secret; the passwords and TOTP secrets live in the keychain.
import { createHash, randomBytes } from 'node:crypto';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { ListObjectsV2Command, S3Client } from '@aws-sdk/client-s3';
import {
  AdminAddUserToGroupCommand, AdminCreateUserCommand, AdminInitiateAuthCommand, AdminRespondToAuthChallengeCommand, AdminSetUserPasswordCommand,
  AssociateSoftwareTokenCommand, CognitoIdentityProviderClient, VerifySoftwareTokenCommand,
} from '@aws-sdk/client-cognito-identity-provider';
import { nonEmpty } from './counts';
import { keychain, outputs, region } from './outputs';
import { totp } from './totp';

const o = await outputs();
const cog = new CognitoIdentityProviderClient({ region });
const fail = (m: string): never => { console.error(`FAIL: ${m}`); process.exit(1); };
const pass = (m: string) => console.log(`PASS: ${m}`);

async function user(email: string, group: string): Promise<string> {
  const key = `abstract-onboarding-e2e-${group}`;
  let password = keychain.get(`${key}-password`);
  if (!password) {
    password = `${randomBytes(18).toString('base64url')}Aa1`;
    await cog.send(new AdminCreateUserCommand({ UserPoolId: o.UserPoolId, Username: email, MessageAction: 'SUPPRESS', UserAttributes: [{ Name: 'email', Value: email }, { Name: 'email_verified', Value: 'true' }] }))
      .catch((e: Error) => { if (e.name !== 'UsernameExistsException') throw e; });
    await cog.send(new AdminSetUserPasswordCommand({ UserPoolId: o.UserPoolId, Username: email, Password: password, Permanent: true }));
    await cog.send(new AdminAddUserToGroupCommand({ UserPoolId: o.UserPoolId, Username: email, GroupName: group }));
    keychain.set(`${key}-password`, password);
  }
  const start = await cog.send(new AdminInitiateAuthCommand({ UserPoolId: o.UserPoolId, ClientId: o.E2eClientId, AuthFlow: 'ADMIN_USER_PASSWORD_AUTH', AuthParameters: { USERNAME: email, PASSWORD: password } }));
  if (start.ChallengeName === 'MFA_SETUP') {
    const assoc = await cog.send(new AssociateSoftwareTokenCommand({ Session: start.Session }));
    keychain.set(`${key}-totp`, assoc.SecretCode!);
    const v = await cog.send(new VerifySoftwareTokenCommand({ Session: assoc.Session, UserCode: totp(assoc.SecretCode!) }));
    const r = await cog.send(new AdminRespondToAuthChallengeCommand({ UserPoolId: o.UserPoolId, ClientId: o.E2eClientId, ChallengeName: 'MFA_SETUP', Session: v.Session, ChallengeResponses: { USERNAME: email } }));
    return r.AuthenticationResult?.IdToken ?? fail('no token after MFA setup');
  }
  if (start.ChallengeName !== 'SOFTWARE_TOKEN_MFA') fail(`unexpected challenge ${start.ChallengeName}`);
  const secret = keychain.get(`${key}-totp`) ?? fail(`the ${group} TOTP secret is missing from the keychain`);
  const r = await cog.send(new AdminRespondToAuthChallengeCommand({ UserPoolId: o.UserPoolId, ClientId: o.E2eClientId, ChallengeName: 'SOFTWARE_TOKEN_MFA', Session: start.Session, ChallengeResponses: { USERNAME: email, SOFTWARE_TOKEN_MFA_CODE: totp(secret) } }));
  return r.AuthenticationResult?.IdToken ?? fail('no token after MFA');
}

const call = async (token: string | null, method: string, path: string, body?: unknown) => {
  const r = await fetch(`${o.ApiUrl}${path}`, { method, headers: { ...(token ? { authorization: `Bearer ${token}` } : {}), ...(body ? { 'content-type': 'application/json' } : {}) }, body: body ? JSON.stringify(body) : undefined });
  const text = await r.text();
  let j: any = null;
  try { j = JSON.parse(text); } catch { /* not JSON */ }
  return { status: r.status, j };
};
const expect = (cond: unknown, m: string) => (cond ? pass(m) : fail(m));

const root = join(import.meta.dirname, '../..');
const local = JSON.parse(readFileSync(join(root, 'web/public/catalog/public.json'), 'utf8'));
const staffLocal = JSON.parse(readFileSync(join(root, '.build/data/staff.json'), 'utf8'));
const walk = (d: string): string[] => readdirSync(d).flatMap((f) => { const p = join(d, f); return statSync(p).isDirectory() ? walk(p) : [p]; });
const launchDir = join(root, '.build/launch');
const launchKeys = walk(launchDir).map((p) => relative(launchDir, p)).sort();
const sha = (b: Buffer) => createHash('sha256').update(b).digest('hex');
const n = local.templates.length;

// Hosting: the shell, its config, its headers, and SPA deep links.
const page = await fetch(o.WebOrigin!);
expect(page.status === 200 && (await page.text()).includes('<div id="root">'), `site ${o.WebOrigin} serves the app shell`);
const cfg: any = await fetch(`${o.WebOrigin}/config.json`).then((r) => r.json()).catch(() => null);
expect(cfg?.clientId === o.UserPoolClientId && cfg?.apiUrl === o.ApiUrl && cfg?.launchBucketUrl === o.LaunchBucketUrl, 'site config.json names this stack’s API, client and Launch Stack bucket');
expect(/Content-Security-Policy/i.test([...page.headers.keys()].join(' ')), 'site sends a Content-Security-Policy');
const deep = await fetch(`${o.WebOrigin}/templates/${local.templates[0].id}`);
// A customer's plan link carries its answers in the query string; it must open signed out too.
const planLink = await fetch(`${o.WebOrigin}/setup/aws?a=1.0.0.0`);
expect(deep.status === 200 && (await deep.text()).includes('<div id="root">') && planLink.status === 200 && (await planLink.text()).includes('<div id="root">'),
  'a template deep link and a shared plan link both serve the app shell');

// Public catalog, signed out.
const pub: any = await fetch(`${o.WebOrigin}/catalog/public.json`).then((r) => r.json());
expect(nonEmpty(n) && pub.templates.length === n && pub.source.commit === local.source.commit, `public catalog signed out: ${n} templates at ${pub.source.commit}`);
let zips = 0;
for (const t of pub.templates) {
  const r = await fetch(`${o.WebOrigin}/catalog/${t.zip.path}`);
  const b = Buffer.from(await r.arrayBuffer());
  if (r.status !== 200 || sha(b) !== t.zip.sha256) fail(`${t.id}: zip answered ${r.status} or does not match its sha256 (got ${r.headers.get('content-type')})`);
  zips++;
}
expect(nonEmpty(zips) && zips === n, `all ${zips} zips download signed out and match their sha256`);
const diagrams = pub.templates.filter((t: any) => t.diagram);
for (const t of diagrams) { const r = await fetch(`${o.WebOrigin}/catalog/${t.diagram}`); if (r.status !== 200 || !/image\/png/.test(r.headers.get('content-type') ?? '')) fail(`${t.id}: diagram answered ${r.status}`); }
expect(nonEmpty(diagrams.length) && diagrams.length === local.templates.filter((t: any) => t.diagram).length, `all ${diagrams.length} diagrams load`);

// Guided setup: the guides load signed out, and every template a plan names is in the catalog.
const guides: any = await fetch(`${o.WebOrigin}/catalog/guides.json`).then((r) => r.json()).catch(() => null);
const ids = new Set(pub.templates.map((t: any) => t.id));
const named = Object.values(guides?.guides ?? {}).flatMap((g: any) => [...(g.before ?? []), ...(g.after ?? []), ...g.plans.flatMap((p: any) => p.steps)]
  .flatMap((s: any) => [...(s.template ? [s.template] : []), ...(s.choose_template ?? [])]));
expect(nonEmpty(named.length) && Object.keys(guides?.guides ?? {}).length === 3 && named.every((id: string) => ids.has(id)),
  `setup guides load signed out for 3 clouds, and all ${named.length} template references resolve`);

// Launch Stack: every key opens anonymously, byte-identical; the bucket holds nothing else and is not listable.
const launch = pub.templates.filter((t: any) => t.launch_stack_key);
for (const t of launch) {
  const r = await fetch(`${o.LaunchBucketUrl}/${t.launch_stack_key}`);
  if (r.status !== 200 || sha(Buffer.from(await r.arrayBuffer())) !== sha(readFileSync(join(launchDir, t.launch_stack_key)))) fail(`${t.id}: Launch Stack object answered ${r.status} or differs from the build`);
}
expect(nonEmpty(launch.length) && launch.length === local.templates.filter((t: any) => t.launch_stack_key).length, `all ${launch.length} Launch Stack templates open anonymously and match the build`);
const listed = (await new S3Client({ region }).send(new ListObjectsV2Command({ Bucket: o.LaunchBucket }))).Contents?.map((c) => c.Key!).sort() ?? [];
expect(nonEmpty(launchKeys.length) && JSON.stringify(listed) === JSON.stringify(launchKeys), `the Launch Stack bucket holds exactly the ${launchKeys.length} built templates and nothing else`);
expect((await fetch(`${o.LaunchBucketUrl}/`)).status === 403, 'the Launch Stack bucket cannot be listed anonymously');

// API: staff only.
expect((await call(null, 'GET', '/health')).status === 200, 'API /health answers without a token');
expect((await call(null, 'GET', '/staff')).status === 401, 'API /staff refuses a request without a token');
const author = await user('onboarding-e2e-author@abstract.security', 'devops');
pass('signed in through Cognito with TOTP MFA');
expect((await call(author, 'GET', '/me')).status === 200, 'API /me answers a signed-in user');
const st = await call(author, 'GET', '/staff');
expect(nonEmpty(n, staffLocal.notes.length, staffLocal.scenarios.length) && st.status === 200 && Object.keys(st.j.templates).length === n && st.j.notes.length === staffLocal.notes.length && st.j.scenarios.length === staffLocal.scenarios.length,
  `staff catalog: ${n} templates, ${staffLocal.notes.length} notes, ${staffLocal.scenarios.length} use cases`);
for (const [m, p] of [['GET', '/catalog'], ['POST', '/files'], ['POST', '/links']] as const) {
  if ((await call(author, m, p, m === 'POST' ? {} : undefined)).status !== 404) fail(`${m} ${p} still answers`);
}
pass('the old /catalog, /files and /links routes are gone');
