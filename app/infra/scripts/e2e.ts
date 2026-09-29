// End-to-end proof on staging, through Cognito with MFA, API Gateway, Lambda and S3,
// plus the hosted site. One e2e user; every template must download whole and match the catalog.
// Prints PASS lines and never a secret; the passwords and TOTP secrets live in the keychain.
import { spawnSync } from 'node:child_process';
import { createHash, randomBytes } from 'node:crypto';
import {
  AdminAddUserToGroupCommand, AdminCreateUserCommand, AdminInitiateAuthCommand, AdminRespondToAuthChallengeCommand, AdminSetUserPasswordCommand,
  AssociateSoftwareTokenCommand, CognitoIdentityProviderClient, VerifySoftwareTokenCommand,
} from '@aws-sdk/client-cognito-identity-provider';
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

// Hosting: the shell and its config, and nothing without the API.
const page = await fetch(o.WebOrigin!);
expect(page.status === 200 && (await page.text()).includes('<div id="root">'), `site ${o.WebOrigin} serves the app shell`);
const cfg: any = await fetch(`${o.WebOrigin}/config.json`).then((r) => r.json()).catch(() => null);
expect(cfg?.clientId === o.UserPoolClientId && cfg?.apiUrl === o.ApiUrl, 'site config.json names this stack’s API and client');
expect(/Content-Security-Policy/i.test([...page.headers.keys()].join(' ')), 'site sends a Content-Security-Policy');

expect((await call(null, 'GET', '/health')).status === 200, 'API /health answers without a token');
expect((await call(null, 'GET', '/catalog')).status === 401, 'API /catalog refuses a request without a token');

const author = await user('onboarding-e2e-author@abstract.security', 'devops');
pass('signed in through Cognito with TOTP MFA');

const cat = await call(author, 'GET', '/catalog');
const n = cat.j?.entries?.length ?? 0;
const by = (c: string) => (cat.j?.entries ?? []).filter((e: any) => e.cloud === c).length;
expect(cat.status === 200 && n === 32 && by('aws') === 8 && by('azure') === 13 && by('gcp') === 11, `catalog: ${n} entries (aws ${by('aws')}, azure ${by('azure')}, gcp ${by('gcp')})`);
const shipped = Object.keys(cat.j?.files ?? {});
expect(shipped.length > 0 && !shipped.some((p) => /\.tfvars$|\.tfstate|\.orig$/.test(p)), `catalog ships ${shipped.length} files and none is a tfvars, tfstate or .orig`);

// Every template's recommended format, with the files it depends on, downloads whole and matches the catalog.
let files = 0;
for (const e of cat.j.entries) {
  const f = e.formats.find((x: any) => x.recommended);
  const paths = [...new Set([...f.files, ...e.depends_on_files])] as string[];
  const r = await call(author, 'POST', '/files', { paths });
  if (r.status !== 200 || r.j.files.length !== paths.length) fail(`${e.id}: /files answered ${r.status} with ${r.j?.files?.length} of ${paths.length}`);
  for (const x of r.j.files) if (createHash('sha256').update(x.encoding === 'base64' ? Buffer.from(x.content, 'base64') : x.content).digest('hex') !== cat.j.files[x.path].sha256) fail(`${x.path} does not match its catalog sha256`);
  files += paths.length;
}
pass(`all ${n} templates download whole: ${files} files, every sha256 matches`);
expect((await call(author, 'POST', '/files', { paths: ['templates/gcp/terraform/deployments/02-audit-logs-organization/terraform.tfvars'] })).status === 404, 'a tfvars path is refused by the API');
expect((await call(author, 'GET', '/bundles')).status === 404, 'the bundle routes are gone');

// Deploy links: every format's zip downloads through its presigned link and matches the catalog.
let zips = 0;
for (const e of cat.j.entries) for (const [i, f] of e.formats.entries()) {
  const l = await call(author, 'POST', '/links', { entryId: e.id, format: i, region: 'us-east-1' });
  if (l.status !== 200) fail(`${e.id} format ${i}: /links answered ${l.status}`);
  const bytes = Buffer.from(await (await fetch(l.j.download)).arrayBuffer());
  if (createHash('sha256').update(bytes).digest('hex') !== f.zip.sha256) fail(`${e.id} format ${i}: zip does not match the catalog`);
  if (!l.j.shell.includes(f.zip.folder)) fail(`${e.id}: the shell command does not open its folder`);
  zips++;
}
pass(`all ${zips} format zips download through presigned links and match the catalog`);
const launch = cat.j.entries.filter((e: any) => e.deploy.launch_stack).map((e: any) => e.id);
const az = cat.j.entries.filter((e: any) => e.deploy.azure_portal).map((e: any) => e.id);
const cfn = cat.j.entries.filter((e: any) => e.cloud === 'aws' && e.formats.find((f: any) => f.recommended).kind === 'cloudformation' && !['aws.multi-source'].includes(e.id)).length;
expect(launch.length === cfn && launch.length > 0 && !launch.includes('aws.multi-source') && !launch.includes('aws.stacksets'), `Launch Stack on ${launch.length} AWS templates: ${launch.join(', ')}`);
expect(az.length === 10 && !az.includes('azure.sentinel.destination-graph'), `Deploy to Azure on ${az.length} Azure templates (not the CLI-only Graph variant)`);
const ls = await call(author, 'POST', '/links', { entryId: 'aws.iam-role-s3-sqs', region: 'eu-west-1' });
const tplUrl = new URL(ls.j.launchStack.split('#')[1]!, 'https://x').searchParams.get('templateURL')!;
const v = spawnSync('aws', ['cloudformation', 'validate-template', '--region', 'eu-west-1', '--template-url', tplUrl, '--query', 'length(Parameters)', '--output', 'text'], { encoding: 'utf8' });
expect(v.status === 0 && Number(v.stdout.trim()) > 0, `CloudFormation (eu-west-1) accepts the Launch Stack template URL: ${v.stdout.trim()} parameters`);
expect((await call(author, 'POST', '/links', { entryId: 'aws.iam-role-s3-sqs', region: "us-east-1'; rm" })).status === 400, 'a malformed region is refused');

// The Google Cloud guided setup: its zip downloads, matches the catalog, and the command opens the walkthrough.
const gl = await call(author, 'POST', '/links', { guide: 'gcp' });
const gz = Buffer.from(await (await fetch(gl.j.download)).arrayBuffer());
expect(gl.status === 200 && createHash('sha256').update(gz).digest('hex') === cat.j.guides.gcp.zip.sha256 && gl.j.shell.includes('cloudshell launch-tutorial WALKTHROUGH.md'),
  `guided setup: zip matches the catalog, ${cat.j.guides.gcp.steps.length} steps, command opens the walkthrough`);
expect((await call(author, 'POST', '/links', { guide: 'nope' })).status === 404 && (await call(author, 'POST', '/links', { guide: '__proto__' })).status === 404, 'an unknown guide is refused, including inherited names');
