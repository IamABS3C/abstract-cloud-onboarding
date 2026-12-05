const SUB = '507fb9e4-adf6-4813-aee4-793198e23390', RG = process.env.RG || 'abs-r4-shots-1205', WS = process.env.WS || 'x';
const wsId = `/subscriptions/${SUB}/resourceGroups/${RG}/providers/Microsoft.OperationalInsights/workspaces/${WS}`;
const enc = encodeURIComponent(wsId);
const neutral = async () => { for (const f of page.frames()) { try { await f.evaluate(([ws, rg]) => {
  const fix = v => v.split(ws).join('abstract-sentinel-workspace').split(rg).join('abstract-sentinel-rg').replace(/abstract-dce-[a-z0-9]{4}/g, 'abstract-dce').replace(/abskv[a-z0-9]{6,}/g, 'abstract-kv');
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) { const v = fix(n.nodeValue); if (v !== n.nodeValue) n.nodeValue = v; }
  document.querySelectorAll('input,textarea').forEach(i => { const v = fix(i.value || ''); if (v !== i.value) i.value = v; });
  document.querySelectorAll('[title],[aria-label]').forEach(el => ['title','aria-label'].forEach(a => { const v = el.getAttribute(a); if (v && fix(v) !== v) el.setAttribute(a, fix(v)); }));
}, [WS, RG]); } catch (e) {} } };
const S = async (name, wait) => { await page.waitForTimeout(wait || 15000); await neutral(); await shot('r4/' + name + '.png'); };
const text = async () => { let t = ''; for (const f of page.frames()) { try { t += await f.evaluate(() => document.body.innerText); } catch (e) {} } return t; };
const click = async (txt, exact = true) => { for (const f of page.frames()) { const l = f.getByText(txt, { exact }); if (await l.count().catch(() => 0)) { await l.first().click().catch(() => {}); return true; } } return false; };
const which = args[0];
const go = async u => page.goto('https://portal.azure.com/#view/' + u, { waitUntil: 'domcontentloaded' });
if (which === 'probe') { await go(args[1].replace('{ws}', enc)); await page.waitForTimeout(20000); return (await text()).slice(0, 1500); }
if (which === 'look') { await go(args[1].replace('{ws}', enc)); await page.waitForTimeout(25000); await page.screenshot({ path: '/private/tmp/claude-501/-Users-mherbert--claude/0f35a728-55c3-471c-b7d6-e71028adc4d9/scratchpad/r4/look.png' }); return page.url().slice(0, 120); }
const sentinel = b => go(`Microsoft_Azure_Security_Insights/MainMenuBlade/~/${b}/id/${enc}`);
const collapse = async () => { await page.mouse.click(473, 150); await page.waitForTimeout(1500); };
const waitText = async (t, ms = 60000) => { const end = Date.now() + ms; while (Date.now() < end) { if ((await text()).includes(t)) return true; await page.waitForTimeout(2000); } return false; };
const fill = async (ph, v) => { for (const f of page.frames()) { const l = f.getByPlaceholder(ph); if (await l.count().catch(() => 0)) { await l.first().fill(v); return true; } } return false; };
const out = [];
if (which === 'connectors') {
  await sentinel('DataConnectors'); await waitText('Abstract Security'); await page.waitForTimeout(15000); await collapse(); await S('connector-list', 4000);
  await click(args[1] || 'Abstract Security', false); await S('connector-abstract-pane', 10000);
  await click('Open connector page'); await S('connector-abstract', 15000);
}
if (which === 'hub') {
  await sentinel('ContentHub'); await waitText('Solutions'); await page.waitForTimeout(15000); await collapse();
  await click('Status : All', false); await page.waitForTimeout(2000); out.push(await click('Installed')); await page.keyboard.press('Escape'); await S('contenthub-installed', 6000);
  await click('Abstract Security for Microsoft Sentinel', false); await S('hub-abstract', 8000);
}
if (which === 'analytics') {
  await sentinel('Analytics'); await waitText('Active rules'); await page.waitForTimeout(15000); await collapse(); await S('analytics-active-rules', 3000);
  await click('Repeated auth', false); await page.waitForTimeout(3000); await page.mouse.click(1482, 262); await S('analytics-rule-detail', 8000); await page.keyboard.press('Escape');
  await click('Rule templates'); await page.waitForTimeout(8000); await fill('Search by ID, name, tactic or technique', 'Abstract'); await page.keyboard.press('Enter'); await S('analytics-rule-templates', 6000);
}
if (which === 'hunting') { await sentinel('Hunting'); await waitText('Queries'); await page.waitForTimeout(15000); await collapse(); await click('Queries'); await page.waitForTimeout(10000); out.push(await fill('Search queries', 'Abstract') || await fill('Search', 'Abstract')); await page.keyboard.press('Enter'); await S('hunting', 8000); }
if (which === 'automation') { await sentinel('Automation'); await waitText('Automation rules'); await page.waitForTimeout(15000); await collapse(); await click('Active playbooks'); await page.waitForTimeout(8000); out.push(await fill('Search', args[1] || RG)); await S('playbooks', 8000); }
if (which === 'runs') { await page.goto(`https://portal.azure.com/#@/resource/subscriptions/${SUB}/resourceGroups/${RG}/providers/Microsoft.Logic/workflows/${args[1]}/logicApp`, { waitUntil: 'domcontentloaded' }); await page.waitForTimeout(20000); await click('Runs history'); await S('playbook-runs', 8000); }
if (which === 'workbooks') { await sentinel('WorkbooksGallery'); await waitText('Templates'); await page.waitForTimeout(15000); await collapse(); await click('My workbooks', false); await S('workbooks-list', 8000);
  await click('Abstract Security for Microsoft Sentinel', false); await page.waitForTimeout(4000); await click('View saved workbook'); await S('wb-overview', 30000);
  for (const t of (args[1] || '').split(',').filter(Boolean)) { const [label, name] = t.split('='); await click(label); await S(name, 20000); } }
if (which === 'attrs') { await sentinel('DataConnectors'); await page.waitForTimeout(30000); const r = [];
  for (const f of page.frames()) { try { r.push(...await f.evaluate(() => [...document.querySelectorAll('[aria-label],[title]')].map(e => (e.getAttribute('aria-label') || '') + ' | ' + (e.getAttribute('title') || '') + ' | ' + e.tagName).filter(s => /ollapse|bstract/.test(s)).slice(0, 30))); } catch (e) {} }
  return r; }

if (out.length) return out;
if (which === 'rgplaybooks') { await page.goto(`https://portal.azure.com/#@/resource/subscriptions/${SUB}/resourceGroups/${RG}/overview`, { waitUntil: 'domcontentloaded' }); await waitText('Resources'); await page.waitForTimeout(15000);
  out.push(await fill('Filter for any field...', 'Abstract-')); await S('rg-playbooks', 8000); return out; }
if (which === 'logicapps') { await page.goto('https://portal.azure.com/#browse/Microsoft.Logic%2Fworkflows', { waitUntil: 'domcontentloaded' }); await page.waitForTimeout(20000);
  out.push(await fill('Filter for any field...', RG)); await S('logicapps', 10000); return out; }
if (which === 'wb') { await page.goto(`https://portal.azure.com/#@/resource${args[1]}/workbook`, { waitUntil: 'domcontentloaded' }); await page.waitForTimeout(45000);
  await S('wb-first', 3000);
  for (const t of (args[2] || '').split(',').filter(Boolean)) { const [label, name] = t.split('='); if (label.startsWith('...')) { await page.mouse.click(1433, 523); await page.waitForTimeout(2500); await page.mouse.click(1366, 748); out.push(label); } else out.push(label + ':' + await click(label)); await S(name, 30000); } return out; }
if (which === 'wblist') { await sentinel('WorkbooksGallery'); await waitText('My workbooks'); await page.waitForTimeout(12000); out.push(await click('My workbooks')); await S('workbooks-list', 10000); return out; }
if (which === 'autorules') { await sentinel('Automation'); await waitText('Automation rules'); await page.waitForTimeout(15000); await S('automation-rules', 3000); return out; }
