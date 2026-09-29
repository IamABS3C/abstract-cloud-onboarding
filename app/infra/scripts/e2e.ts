// End-to-end proof on staging, through Cognito with MFA, API Gateway, Lambda, S3 and
// DynamoDB, plus the hosted site. Two users: an author (devops) and a reviewer (security).
// Prints PASS lines and never a secret; the passwords and TOTP secrets live in the keychain.
import { randomBytes } from 'node:crypto';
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
const reviewer = await user('onboarding-e2e-reviewer@abstract.security', 'security');
pass('two users signed in through Cognito with TOTP MFA');

const cat = await call(author, 'GET', '/catalog');
const n = cat.j?.entries?.length ?? 0;
const by = (c: string) => (cat.j?.entries ?? []).filter((e: any) => e.cloud === c).length;
expect(cat.status === 200 && n === 32 && by('aws') === 8 && by('azure') === 13 && by('gcp') === 11, `catalog: ${n} entries (aws ${by('aws')}, azure ${by('azure')}, gcp ${by('gcp')})`);
const shipped = Object.keys(cat.j?.files ?? {});
expect(shipped.length > 0 && !shipped.some((p) => /\.tfvars$|\.tfstate|\.orig$/.test(p)), `catalog ships ${shipped.length} files and none is a tfvars, tfstate or .orig`);

const entry = cat.j.entries.find((e: any) => e.id === 'azure.event-hub.source');
const fmt = entry.formats.find((f: any) => f.recommended);
const files = await call(author, 'POST', '/files', { paths: fmt.files });
expect(files.status === 200 && files.j.files.length === fmt.files.length && files.j.files.every((f: any) => f.content.length > 0), `fetched ${fmt.files.length} template files for ${entry.id}`);
expect((await call(author, 'POST', '/files', { paths: ['templates/gcp/terraform/deployments/01-organization/terraform.tfvars'] })).status === 404, 'a tfvars path is refused by the API');

const secret = fmt.parameters.find((p: any) => p.secret);
if (secret) expect((await call(author, 'POST', '/bundles', { name: 'e2e', workspace: 'e2e-test', cloud: 'azure', items: [{ entryId: entry.id, formatKind: fmt.kind, params: { [secret.name]: 'x' } }] })).status === 400, `a secret parameter (${secret.name}) is refused`);

const created = await call(author, 'POST', '/bundles', { name: `e2e ${new Date().toISOString().slice(0, 16)}`, workspace: 'e2e-test', cloud: 'azure', items: [{ entryId: entry.id, formatKind: fmt.kind, params: {} }] });
expect(created.status === 201 && created.j.status === 'draft', 'author created a draft bundle');
const id = created.j.id;
expect((await call(author, 'POST', `/bundles/${id}/actions`, { action: 'submit' })).j?.status === 'review_pending', 'author sent it for review');
expect((await call(author, 'POST', `/bundles/${id}/actions`, { action: 'approve' })).status === 403, 'the author cannot approve their own bundle');
expect((await call(reviewer, 'POST', `/bundles/${id}/actions`, { action: 'approve' })).j?.status === 'approved', 'the security reviewer approved it');
expect((await call(author, 'POST', `/bundles/${id}/actions`, { action: 'reopen' })).status === 409, 'an approved bundle cannot be reopened');
expect((await call(reviewer, 'POST', `/bundles/${id}/verify`, { output: '{"check":"x","status":"passed"}' })).status === 403, 'someone who is not its author or DevOps cannot record verify results');
expect((await call(author, 'POST', `/bundles/${id}/actions`, { action: 'mark_deployed' })).j?.status === 'deployed', 'author marked it deployed');
const v = await call(author, 'POST', `/bundles/${id}/verify`, { output: '{"check":"e2e","status":"passed","detail":"ok"}\n' });
expect(v.status === 200 && v.j.verify.results.length === 1, 'verify output was parsed and stored');
const got = await call(reviewer, 'GET', `/bundles/${id}`);
expect(got.j?.events?.map((e: any) => e.type).join(',') === 'created,submit,approve,mark_deployed,verified', 'the review trail holds every step in order');
const list = await call(reviewer, 'GET', '/bundles');
expect(list.j?.bundles?.some((b: any) => b.id === id), 'the bundle is listed');
