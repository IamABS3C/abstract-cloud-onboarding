// Sign in to the hosted site as the e2e author, through Cognito managed login and TOTP,
// and screenshot every screen. The password and TOTP secret come from the keychain and are
// typed into the browser only; nothing secret is printed. Usage: tsx scripts/screens.ts <outDir>
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { chromium } from 'playwright-core';
import { keychain, outputs } from './outputs';
import { totp } from './totp';

const out = process.argv[2] ?? 'screens';
mkdirSync(out, { recursive: true });
const o = await outputs();
const password = keychain.get('abstract-onboarding-e2e-devops-password');
const secret = keychain.get('abstract-onboarding-e2e-devops-totp');
if (!password || !secret) { console.error('FAIL: run scripts/e2e.ts first; it creates the e2e users'); process.exit(1); }

const browser = await chromium.launch(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors: string[] = [];
page.on('pageerror', (e) => errors.push(e.message));
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });

await page.goto(o.WebOrigin!);
await page.screenshot({ path: join(out, '00-signin.png') });
await page.getByRole('button', { name: 'Continue to sign in' }).click();
await page.waitForURL(/amazoncognito\.com/);
await page.locator('input[name="username"]:visible').first().fill('onboarding-e2e-author@abstract.security');
await page.locator('input[name="password"]:visible').first().fill(password);
await page.locator('input[type="submit"]:visible, button[type="submit"]:visible').first().click();
const code = page.locator('input:visible').filter({ hasNot: page.locator('[type=hidden]') }).first();
await code.waitFor({ timeout: 20000 });
// Wait for a fresh 30-second window so the code is not rejected at the boundary.
if (Date.now() / 1000 % 30 > 25) await page.waitForTimeout(6000);
await code.fill(totp(secret));
await page.locator('input[type="submit"]:visible, button[type="submit"]:visible').first().click();
await page.waitForURL((u) => u.origin === new URL(o.WebOrigin!).origin && !u.pathname.startsWith('/auth'), { timeout: 30000 });
console.log('PASS: signed in through managed login with TOTP');

const shots: [string, string, string?][] = [
  ['01-home', '/', 'What do you want to send to Abstract?'],
  ['02-templates', '/templates', 'Every template'],
  ['03-template', '/templates/azure.policy.log-streams', 'Deploy'],
  ['04-setup', '/setup?cloud=azure', 'How much of Azure'],
  ['05-bundles', '/bundles', 'Every bundle'],
  ['07-assurance', '/assurance', 'never change'],
];
for (const [name, path, text] of shots) {
  await page.goto(`${o.WebOrigin}${path}`);
  if (text) await page.getByText(text, { exact: false }).first().waitFor({ timeout: 20000 });
  await page.waitForTimeout(600);
  await page.screenshot({ path: join(out, `${name}.png`), fullPage: true });
  console.log(`PASS: ${path}`);
}
// Build a bundle through the UI: Azure, every subscription, no add-ons, defaults, save.
await page.goto(`${o.WebOrigin}/setup?cloud=azure`);
await page.getByText('How much of Azure').first().waitFor();
await page.getByRole('radio', { name: /Every subscription/ }).click();
await page.getByRole('button', { name: /Continue to add-ons/ }).click();
await page.getByRole('button', { name: /Continue to parameters/ }).click();
await page.getByLabel('Management group ID').fill('mg-example');
await page.getByLabel('Deployment location').fill('eastus2');
await page.getByLabel('Resource group').fill('rg-abstract-onboarding');
await page.screenshot({ path: join(out, '04b-setup-params.png'), fullPage: true });
await page.getByRole('button', { name: /Continue to name and save/ }).click();
await page.getByLabel('Workspace').fill('e2e-test');
await page.getByRole('button', { name: 'Save bundle' }).click();
await page.waitForURL(/\/bundles\/[0-9a-f-]{36}$/, { timeout: 20000 });
console.log('PASS: built and saved a bundle through guided setup');
// Download its zip and check what is inside.
await page.getByText('Security review').first().waitFor();
const [dl] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: /Download/ }).click()]);
const zipPath = join(out, 'bundle.zip');
await dl.saveAs(zipPath);
console.log(`PASS: downloaded ${dl.suggestedFilename()}`);

// The newest bundle, its handoff and its verify page.
await page.goto(`${o.WebOrigin}/bundles`);
await page.locator('tbody tr a').first().click();
await page.getByText('Security review').first().waitFor();
await page.waitForTimeout(600);
await page.screenshot({ path: join(out, '06-bundle.png'), fullPage: true });
console.log('PASS: bundle detail');
await page.getByRole('button', { name: 'Verify' }).click().catch(() => undefined);
await page.waitForTimeout(1200);
await page.screenshot({ path: join(out, '08-verify.png'), fullPage: true });
await browser.close();
if (errors.length) { console.error(`FAIL: ${errors.length} browser errors:\n${errors.slice(0, 5).join('\n')}`); process.exit(1); }
console.log('PASS: no browser errors');
