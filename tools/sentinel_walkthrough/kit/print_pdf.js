// Print a live HTML guide or playbook to PDF so the PDF is exactly the page.
//   node print_pdf.js <url> <out.pdf> "<header title>"        (needs playwright-core and Google Chrome)
// Every <details> is opened first: a closed <details> hides its content in print whatever the CSS says.
// Then run pdffinish.py on the result for real bookmark titles, metadata and image recompression.
const path = require("path");
const fs = require("fs");
const ASSETS = path.join(__dirname, "..", "template", "assets");
const MARK = "data:image/png;base64," + fs.readFileSync(path.join(ASSETS, "abstract-logo-mark.png")).toString("base64");
const { chromium } = require(process.env.PWC || "playwright-core");
(async () => {
  const [url, out, title] = [process.argv[2], process.argv[3], process.argv[4] || "Abstract Security guide"];
  if (!url || !out) { console.error("usage: node print_pdf.js <url> <out.pdf> \"<header title>\""); process.exit(2); }
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  await page.goto(url, { waitUntil: "networkidle" });
  await page.evaluate(async () => {
    document.querySelectorAll("img").forEach((i) => { i.loading = "eager"; });
    await document.fonts.ready;
    document.querySelectorAll("details").forEach((d) => { d.open = true; });
  });
  await page.emulateMedia({ media: "print" });
  // hidden tabs only lay out under print media, so wait for their images after the switch
  await page.evaluate(async () => {
    await Promise.all([...document.images].map((i) => i.complete && i.naturalWidth ? 1 : new Promise((r) => { i.onload = i.onerror = r; setTimeout(r, 15000); })));
  });
  await page.pdf({
    path: path.resolve(out), format: "A4", printBackground: true, displayHeaderFooter: true, outline: true, tagged: true,
    margin: { top: "16mm", bottom: "16mm", left: "12mm", right: "12mm" },
    headerTemplate: `<div style="font:600 8px Barlow,Helvetica,Arial;color:#C2004C;width:100%;padding:0 12mm;letter-spacing:.08em;text-transform:uppercase;display:flex;align-items:center;gap:6px"><img src="${MARK}" style="height:11px"> ${title}</div>`,
    footerTemplate: `<div style="font:500 8px Barlow,Helvetica,Arial;color:#3F3F42;width:100%;padding:0 12mm;display:flex;justify-content:space-between"><span>Abstract Security</span><span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>`,
  });
  console.log(out);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
