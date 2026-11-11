// Print the playbook page to the released PDF. Run by print_pdf.py, which builds the page, serves it on 127.0.0.1 and checks
// the result; by hand:
//
//   node tools/sentinel_playbook/print_pdf.mjs <page-url> <chromium-binary> <playwright-core-dir> <out.pdf> <public-base>
//
// Print media, bookmarks and tags, every view (print.css shows them all), every code block opened (the page's own
// beforeprint handler), every image loaded. A link to a file next to the page (files/..., shots/...) is rewritten to <public-base> first, so the PDF never
// points at the local server it was printed from; in-page links (#...) stay internal so the contents page still jumps.
import { createRequire } from "node:module";
import path from "node:path";

const [url, chromiumPath, pwDir, out, publicBase] = process.argv.slice(2);
if (!url || !chromiumPath || !pwDir || !out || !publicBase) {
  console.error("usage: print_pdf.mjs <page-url> <chromium-binary> <playwright-core-dir> <out.pdf> <public-base>");
  process.exit(2);
}
const require = createRequire(path.join(pwDir, "package.json"));
const { chromium } = require("playwright-core");

const errors = [];
const browser = await chromium.launch({ executablePath: chromiumPath });
try {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(url, { waitUntil: "networkidle" });
  await page.emulateMedia({ media: "print" });
  const rewritten = await page.evaluate(async (base) => {
    window.dispatchEvent(new Event("beforeprint"));
    document.querySelectorAll("details").forEach((d) => { d.open = true; });
    let n = 0;
    document.querySelectorAll("a[href]").forEach((a) => {
      const href = a.getAttribute("href");
      if (!href || href.startsWith("#") || /^[a-z][a-z0-9+.-]*:/i.test(href)) return;
      a.setAttribute("href", new URL(href, base).href);
      n++;
    });
    const imgs = Array.from(document.images);
    imgs.forEach((i) => { i.loading = "eager"; });
    await Promise.all(imgs.map((i) => (i.complete ? null : new Promise((r) => { i.onload = i.onerror = r; }))));
    await document.fonts.ready;
    return n;
  }, publicBase);
  await page.waitForLoadState("networkidle");
  // outline: PDF bookmarks from the headings; tagged: a structure tree for screen readers.
  await page.pdf({ path: out, preferCSSPageSize: true, printBackground: true, outline: true, tagged: true });
  console.log(JSON.stringify({ out, rewritten, pageErrors: errors }));
} finally {
  await browser.close();
}
process.exit(errors.length ? 1 : 0);
