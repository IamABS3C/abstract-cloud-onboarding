// Lab: render each HTML report the installer writes at 1024, 1280 and 1440 px, light and dark, screenshot its top, and
// fail when the header or the logo is clipped, overflows its parent or the page, or overlaps the title.
//   PWC=<playwright-core> node report_header_check.cjs <out-dir> <report.html>...
// With CDP=<port> it drives a new tab of a running browser (closed afterwards); otherwise it launches a headless browser:
// CHROME=<path to Chrome, Edge or Chromium>, or Playwright's own. test_report_header.py runs it in the test suite.
const { chromium } = require(process.env.PWC || 'playwright-core');
const fs = require('fs'); const path = require('path');
(async () => {
  const [out, ...files] = process.argv.slice(2);
  fs.mkdirSync(out, { recursive: true });
  const b = process.env.CDP ? await chromium.connectOverCDP('http://127.0.0.1:' + process.env.CDP)
    : await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME, headless: true } : {});
  const ctx = process.env.CDP ? b.contexts()[0] : await b.newContext();
  const page = await ctx.newPage();
  const results = []; let failed = 0;
  for (const f of files) {
    for (const w of [1024, 1280, 1440]) {
      for (const scheme of ['light', 'dark']) {
        await page.setViewportSize({ width: w, height: 900 });
        await page.emulateMedia({ colorScheme: scheme });
        await page.goto('file://' + path.resolve(f), { waitUntil: 'load' });
        await page.waitForTimeout(400);
        const r = await page.evaluate(() => {
          const box = el => { const x = el.getBoundingClientRect(); return { l: x.left, t: x.top, r: x.right, b: x.bottom, w: x.width, h: x.height }; };
          const visible = el => { const s = getComputedStyle(el); const x = el.getBoundingClientRect(); return s.display !== 'none' && s.visibility !== 'hidden' && x.width > 0 && x.height > 0; };
          const header = document.querySelector('header');
          if (!header) return { problems: ['no header'] };
          const logo = [...header.querySelectorAll('.logo, svg, img')].find(visible);
          const title = header.querySelector('h1');
          const H = box(header), vw = document.documentElement.clientWidth, problems = [];
          if (!logo) problems.push('no visible logo in the header');
          const L = logo ? box(logo) : null, T = title ? box(title) : null;
          if (L) {
            if (L.h < 24) problems.push(`logo only ${L.h.toFixed(0)} px tall`);
            if (L.l < -0.5 || L.r > vw + 0.5) problems.push('logo outside the viewport');
            if (L.l < H.l - 0.5 || L.r > H.r + 0.5 || L.t < H.t - 0.5 || L.b > H.b + 0.5) problems.push('logo outside its header');
            if (T && !(L.r <= T.l || T.r <= L.l || L.b <= T.t || T.b <= L.t)) problems.push('logo overlaps the title');
          }
          if (header.scrollWidth > header.clientWidth + 1) problems.push('header content wider than the header');
          if (document.documentElement.scrollWidth > vw + 1) problems.push('page wider than the viewport');
          if (T && (T.r > vw + 0.5)) problems.push('title clipped');
          return { header: H, logo: L, title: T, problems };
        });
        const shot = path.join(out, `${path.basename(f, '.html')}-${w}-${scheme}.png`);
        await page.screenshot({ path: shot, clip: { x: 0, y: 0, width: w, height: Math.min(900, Math.ceil((r.header ? r.header.b : 300) + 160)) } });
        results.push({ file: path.basename(f), width: w, scheme, shot: path.basename(shot), logoHeight: r.logo ? Math.round(r.logo.h) : 0, problems: r.problems });
        if (r.problems.length) failed++;
      }
    }
  }
  await page.close();
  if (!process.env.CDP) await b.close();
  fs.writeFileSync(path.join(out, 'header-check.json'), JSON.stringify(results, null, 1));
  for (const x of results) console.log(`${x.problems.length ? 'FAIL' : 'ok  '} ${x.file} ${x.width} ${x.scheme} logo ${x.logoHeight}px ${x.problems.join('; ')}`);
  console.log(`${results.length - failed} of ${results.length} renders pass`);
  process.exit(failed ? 1 : 0);
})();
