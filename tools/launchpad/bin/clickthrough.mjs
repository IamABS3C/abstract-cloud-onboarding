// Headless click-through of the full Launchpad page. Run by
// tools/templates/tests/test_launchpad_clickthrough.py against a live server:
//
//   node tools/launchpad/bin/clickthrough.mjs <base-url> <chromium-binary> <playwright-core-dir>
//
// It drives Home, then each intent card, then the first actions of Onboard, then the
// templates-only flow and the template library. It prints one JSON object and exits 1
// when any check fails or the page throws. Every check here is a defect that shipped:
// the home page drew nothing, the first click on Onboard swapped in an old one-team
// screen, the templates card opened a library where every template errored, and quoted
// values in the code viewer rendered as a literal &#39;.
import { createRequire } from 'node:module';
import path from 'node:path';

const [base, chromiumPath, pwDir] = process.argv.slice(2);
if (!base || !chromiumPath || !pwDir) {
  console.error('usage: clickthrough.mjs <base-url> <chromium-binary> <playwright-core-dir>');
  process.exit(2);
}
const require = createRequire(path.join(pwDir, 'package.json'));
const { chromium } = require('playwright-core');

const failures = [];
const passed = [];
const pageErrors = [];
function check(name, ok, detail) {
  if (ok) passed.push(name);
  else failures.push(`${name}${detail ? ': ' + detail : ''}`);
}

const browser = await chromium.launch({ executablePath: chromiumPath });
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  page.on('pageerror', (e) => pageErrors.push(e.message));
  const main = () => page.locator('#main').innerText();
  const crumb = () => page.locator('#crumb').textContent();   // innerText is CSS-uppercased
  const hash = () => page.evaluate(() => location.hash);
  const home = async () => {
    await page.evaluate(() => clearIntent());
    await page.waitForSelector('.intent-card', { timeout: 20000 });
  };

  // ── Home ────────────────────────────────────────────────────────────────
  await page.goto(base + '#/');
  await page.waitForSelector('.intent-card', { timeout: 30000 });
  check('home draws four intent cards', (await page.locator('.intent-card').count()) === 4);

  // ── Each intent lands on its own task view ─────────────────────────────
  const intents = [
    ['Onboard a new AWS log source', '#/onboard', 'Onboard a new AWS log source'],
    ["Data isn't arriving", '#/diagnose', "Data isn't arriving"],
    ['Just give me the IAM templates', '#/templates-only', 'Just give me the templates'],
    ['Look something up', '#/reference', null],
  ];
  for (const [card, wantHash, wantCrumb] of intents) {
    await home();
    await page.locator('.intent-card', { hasText: card }).click();
    await page.waitForTimeout(800);
    check(`intent "${card}" routes to ${wantHash}`, (await hash()) === wantHash, await hash());
    if (wantCrumb) check(`intent "${card}" draws its view`, (await crumb()).includes(wantCrumb), await crumb());
    check(`intent "${card}" draws content`, (await main()).trim().length > 40);
  }

  // ── Onboard: the first actions must keep the one-page view ─────────────
  const onboardIntact = async (after) => {
    const text = await main();
    check(`onboard after ${after}: URL unchanged`, (await hash()) === '#/onboard', await hash());
    check(`onboard after ${after}: still the onboarding view`,
      (await crumb()).includes('Onboard a new AWS log source'), await crumb());
    check(`onboard after ${after}: step 10 still shown`, text.includes('Confirm data is arriving'));
    check(`onboard after ${after}: two-people note still shown`, text.includes('Two people?'));
  };
  await home();
  await page.locator('.intent-card', { hasText: 'Onboard a new AWS log source' }).click();
  await page.waitForSelector('#main .steprow', { timeout: 10000 });
  await page.getByRole('button', { name: 'Mint', exact: true }).click();
  await page.waitForTimeout(600);
  await onboardIntact('Mint');
  const ext = await page.locator('#s-ext').inputValue();
  check('Mint fills the External ID', /^[0-9a-f-]{36}$/i.test(ext), ext);
  await page.locator('#d-intgrid .srccard').first().click();
  await page.waitForTimeout(1500);
  await onboardIntact('picking a source');
  check('onboard: a source pick shows its configure step',
    !(await main()).includes('Pick a source in step 3 first.'));

  // ── Templates only: paste the values, pick a source, get real files ────
  await home();
  await page.locator('.intent-card', { hasText: 'Just give me the IAM templates' }).click();
  await page.waitForSelector('#d-acct', { timeout: 10000 });
  // Tab commits the value the way a person does. A synthetic 'change' on a still-focused
  // input fires a second, native change when the redraw removes it, which is a test
  // artefact rather than a page defect.
  await page.locator('#d-acct').fill('111122223333');
  await page.locator('#d-acct').press('Tab');
  await page.waitForTimeout(300);
  await page.locator('#d-ext').fill('8d0f1a2b-3c4d-4e5f-8a9b-0c1d2e3f4a5b');
  await page.locator('#d-ext').press('Tab');
  await page.waitForTimeout(300);
  await page.locator('#d-intgrid .srccard').first().click();
  await page.waitForTimeout(2000);
  check('templates-only stays on its view', (await hash()) === '#/templates-only', await hash());
  const code = page.locator('#d-code pre.code').first();
  check('templates-only generates a template', (await code.count()) === 1);
  if (await code.count()) {
    const t = await code.innerText();
    check('templates-only code shows no raw entity', !t.includes('&#39;') && !t.includes('&amp;'));
  }

  // ── Template library: every sample must generate ───────────────────────
  await page.evaluate(() => { location.hash = '#/templates'; });
  await page.waitForTimeout(1500);
  const libText = await main();
  check('library sample bucket is a legal S3 name', !libText.includes('uppercase letters'));
  const lib = page.locator('#tpl-code pre.code');
  check('library renders a template', (await lib.count()) === 1);
  if (await lib.count()) {
    const t = await lib.innerText();
    check('library code shows quotes, not &#39;', !t.includes('&#39;') && t.includes("'"));
  }
} catch (e) {
  failures.push(`driver: ${e.message.split('\n')[0]}`);
} finally {
  await browser.close();
}
for (const e of pageErrors) failures.push(`page error: ${e}`);
console.log(JSON.stringify({ passed, failures }, null, 2));
process.exit(failures.length ? 1 : 0);
