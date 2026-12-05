// args: piece-id step
const PAGE = 'https://iamabs3c.github.io/abstract-cloud-templates/sentinel-walkthrough/';
const RG = 'abs-r4-shots-1205', WS = 'abstract-sentinel-z2jneaoqp2alu';
const piece = args[0];
const D = '/private/tmp/claude-501/-Users-mherbert--claude/0f35a728-55c3-471c-b7d6-e71028adc4d9/scratchpad/r4/dep/';
const snap = async (p, n) => { await p.waitForTimeout(1500); await p.screenshot({ path: D + piece + '-' + n + '.png' }); };
await page.goto(PAGE, { waitUntil: 'domcontentloaded' }); await page.waitForTimeout(5000);
const sel = `a[href*="_pieces%2Fazure-destination-sentinel-solution%2F${piece}%2Fazuredeploy.json"]`;
const n = await page.locator(sel).count();
const href = n ? await page.locator(sel).first().getAttribute('href') : null;
const target = n ? await page.locator(sel).first().getAttribute('target') : null;
if (!n) return { piece, found: 0 };
const vis = await page.evaluate(s => { const a = document.querySelector(s); let e = a; const opened = []; while (e) { if (e.tagName === 'DETAILS' && !e.open) { e.open = true; opened.push('details'); } if (e.hidden) { e.hidden = false; opened.push('hidden'); } e = e.parentElement; } a.scrollIntoView({ block: 'center' }); const r = a.getBoundingClientRect(); return { opened, w: r.width, h: r.height, text: a.innerText }; }, sel);
await page.waitForTimeout(1000); await page.screenshot({ path: D + piece + '-button.png' });
const [pop] = await Promise.all([ctx.waitForEvent('page', { timeout: 15000 }).catch(() => null), page.locator(sel).first().click({ timeout: 10000 }).catch(async () => page.evaluate(s => document.querySelector(s).click(), sel))]);
const f = pop || page;
await f.waitForTimeout(30000); await snap(f, 'form');
const log = [];
const pick = async (label, value, typed) => { try { for (const x of f.frames()) { const c = x.getByRole('combobox', { name: label }); if (await c.count()) { await c.first().click(); await f.waitForTimeout(2500);
  await f.keyboard.type(typed); await f.waitForTimeout(8000); await f.keyboard.press('ArrowDown'); await f.waitForTimeout(500); await f.keyboard.press('Enter'); await f.waitForTimeout(4000);
  const v = await c.first().evaluate(e => (e.innerText || e.value || e.getAttribute('aria-label') || '') + ' | ' + (e.closest('[class]') ? e.closest('[class]').innerText : '')).catch(() => '');
  log.push(label + ' -> ' + v.slice(0, 120)); return; } } log.push(label + '=no combobox'); } catch (e) { log.push(label + ' ERR ' + e.message.split('\n')[0]); } };
if (args[1] === 'probe') { const out = []; for (const x of f.frames()) { try { out.push(...await x.evaluate(() => [...document.querySelectorAll('*')].filter(e => e.children.length < 3 && /Central US/.test(e.textContent || '') && (e.textContent || '').length < 40).map(e => e.tagName + ' role=' + e.getAttribute('role') + ' aria=' + e.getAttribute('aria-label') + ' lbl=' + e.getAttribute('aria-labelledby') + ' cls=' + (e.className || '').toString().slice(0, 60)))); } catch (e) {} } log.push(...out.slice(0, 15)); }
if (args[1] !== 'look' && args[1] !== 'probe') {
  await pick(/Resource group/, RG, RG);
  await f.waitForTimeout(4000);
  for (const x of f.frames()) { const r = x.locator('.fxc-dd-text-wrapper', { hasText: 'Central US' }); if (await r.count()) { await r.first().click(); await f.waitForTimeout(2500); await f.keyboard.type('East US'); await f.waitForTimeout(3000);
    const o = x.getByText('(US) East US', { exact: true }); if (await o.count()) { await o.last().click(); log.push('region clicked'); } else { await f.keyboard.press('ArrowDown'); await f.keyboard.press('Enter'); log.push('region keyed'); } await f.waitForTimeout(4000); break; } }
  await f.waitForTimeout(4000);
  for (const x of f.frames()) { const c = x.getByRole('combobox', { name: /Microsoft Sentinel workspace/ }); if (await c.count()) { await c.first().scrollIntoViewIfNeeded(); await f.waitForTimeout(1500);
    const bx = await c.first().boundingBox(); log.push('wsbox ' + JSON.stringify(bx));
    await f.mouse.click(bx.x + bx.width / 2, bx.y + bx.height / 2); await f.waitForTimeout(3000);
    await f.keyboard.type(WS, { delay: 30 }); await f.waitForTimeout(7000); await f.screenshot({ path: D + piece + '-wsfilter.png' });
    await f.mouse.click(bx.x + 60, bx.y + bx.height / 2 + 68); await f.waitForTimeout(5000);
    log.push('ws -> ' + (await c.first().innerText().catch(() => '')).slice(0, 80)); break; } }
  await snap(f, 'filled');
  if (args[1] === 'create') {
    for (const b of ['Review + create']) { const x = f.getByRole('button', { name: b }); if (await x.count()) { await x.first().click(); log.push('clicked ' + b); } }
    await f.waitForTimeout(25000); await snap(f, 'review');
    const c = f.getByRole('button', { name: 'Create', exact: true }); if (await c.count()) { await c.first().click(); log.push('clicked Create'); }
    await f.waitForTimeout(60000); await snap(f, 'deploying');
  }
}
const t = await f.evaluate(() => document.body.innerText.slice(-1200)).catch(e => e.message);
const r = { log, vis, piece, found: n, target, href: href.slice(0, 120), url: f.url().slice(0, 100), text: t };
if (pop) await pop.close().catch(() => {});
return r;
