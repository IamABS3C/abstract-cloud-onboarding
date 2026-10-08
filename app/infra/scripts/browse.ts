// Look at a page the way a reviewer does: one headless browser per call, so parallel reviewers never share a tab.
// Prints the final URL, page errors and the page text, and saves a full-page screenshot.
// npx tsx scripts/browse.ts <url> <out.png> [--wait ms] [--click "text"]... [--width 1440]
import { existsSync } from 'node:fs';
import { chromium } from 'playwright-core';
const a = process.argv.slice(2); const url = a[0]!; const out = a[1]!;
let wait = 2500, width = 1440; const clicks: string[] = [];
for (let i = 2; i < a.length; i++) { if (a[i] === '--wait') wait = +a[++i]!; else if (a[i] === '--click') clicks.push(a[++i]!); else if (a[i] === '--width') width = +a[++i]!; }
const mac = `${process.env.HOME}/Library/Caches/ms-playwright/chromium-1228/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing`;
const exe = process.env.CHROMIUM ?? (existsSync(mac) ? mac : undefined);   // else Playwright's own browser
const b = await chromium.launch(exe ? { executablePath: exe } : {});
const p = await b.newPage({ viewport: { width, height: 900 } });
const errs: string[] = []; p.on('pageerror', (e) => errs.push(e.message));
await p.goto(url); await p.waitForTimeout(wait);
for (const c of clicks) { await p.getByText(c, { exact: false }).first().click(); await p.waitForTimeout(1500); }
await p.screenshot({ path: out, fullPage: true });
console.log('URL', p.url()); console.log('ERRORS', errs.join(' | ') || 'none');
console.log((await p.locator('body').innerText()).slice(0, 12000));
await b.close();
