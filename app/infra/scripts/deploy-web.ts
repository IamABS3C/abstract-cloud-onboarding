// Build app/web, write its runtime config from the stack outputs, and publish it to the
// Amplify app as a manual deployment (the app is not connected to a Git provider).
// Prints the job status and the URL; succeeds only when Amplify reports SUCCEED.
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { AmplifyClient, CreateDeploymentCommand, GetJobCommand, StartDeploymentCommand, UpdateAppCommand } from '@aws-sdk/client-amplify';
import { outputs, region } from './outputs';

const o = await outputs();
const web = join(import.meta.dirname, '../../web');
if (!existsSync(join(web, 'public/catalog/public.json'))) {
  console.error('FAIL: app/web/public/catalog/public.json is missing. Run: pnpm catalog');
  process.exit(1);
}
const config = {
  apiUrl: o.ApiUrl, authority: o.CognitoAuthority, clientId: o.UserPoolClientId, domain: o.CognitoDomain, stage: 'staging',
  launchBucketUrl: o.LaunchBucketUrl,
};
writeFileSync(join(web, 'public/config.json'), `${JSON.stringify(config, null, 2)}\n`);
execFileSync('pnpm', ['--filter', '@onboarding/web', 'build'], { stdio: 'inherit' });
const zip = join(web, '.deploy.zip');
rmSync(zip, { force: true });
execFileSync('zip', ['-qr', zip, '.'], { cwd: join(web, 'dist') });

const amp = new AmplifyClient({ region });
// Security headers for every page. connect-src names exactly this stack's API and Cognito.
const csp = [
  "default-src 'self'", "script-src 'self'", "style-src 'self' 'unsafe-inline'", "img-src 'self' data:", "font-src 'self'",
  `connect-src 'self' ${o.ApiUrl} https://${o.CognitoDomain} https://cognito-idp.${region}.amazonaws.com`,
  "frame-ancestors 'none'", "base-uri 'self'", `form-action 'self' https://${o.CognitoDomain}`,
].join('; ');
const headers: [string, string][] = [
  ['Strict-Transport-Security', 'max-age=31536000; includeSubDomains'], ['X-Content-Type-Options', 'nosniff'], ['X-Frame-Options', 'DENY'],
  ['Referrer-Policy', 'no-referrer'], ['Permissions-Policy', 'camera=(), microphone=(), geolocation=()'], ['Content-Security-Policy', csp],
];
const customHeaders = ['customHeaders:', "  - pattern: '**'", '    headers:', ...headers.flatMap(([k, v]) => [`      - key: '${k}'`, `        value: "${v}"`])].join('\n');
await amp.send(new UpdateAppCommand({ appId: o.WebAppId, customHeaders }));
const d = await amp.send(new CreateDeploymentCommand({ appId: o.WebAppId, branchName: o.WebBranch }));
const put = await fetch(d.zipUploadUrl!, { method: 'PUT', body: readFileSync(zip), headers: { 'content-type': 'application/zip' } });
if (!put.ok) throw new Error(`upload failed: HTTP ${put.status}`);
await amp.send(new StartDeploymentCommand({ appId: o.WebAppId, branchName: o.WebBranch, jobId: d.jobId }));
for (let i = 0; i < 60; i++) {
  const j = await amp.send(new GetJobCommand({ appId: o.WebAppId, branchName: o.WebBranch, jobId: d.jobId! }));
  const s = j.job?.summary?.status;
  if (s === 'SUCCEED') { console.log(`PASS: deployment job ${d.jobId} SUCCEED → ${o.WebOrigin}`); process.exit(0); }
  if (s === 'FAILED' || s === 'CANCELLED') { console.error(`FAIL: deployment job ${d.jobId} ${s}`); process.exit(1); }
  await new Promise((r) => setTimeout(r, 5000));
}
console.error('FAIL: deployment did not finish in 5 minutes');
process.exit(1);
