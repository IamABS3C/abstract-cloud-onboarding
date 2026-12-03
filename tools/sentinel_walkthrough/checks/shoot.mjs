// Headless checks of the built playbook: screenshots at a width, sideways-scroll and print-overflow measurements.
//   node shoot.mjs <index.html> <out-dir> <width> [hash ...]      (needs playwright-core and Google Chrome)
import { createRequire } from "module";
import path from "path";
import fs from "fs";
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PWC || path.resolve("app/infra/node_modules/playwright-core"));
const [file, out, width, ...hashes] = process.argv.slice(2);
fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "chrome", headless: true });
const page = await browser.newPage({ viewport: { width: +width, height: 900 } });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
const url = "file://" + path.resolve(file);
const report = { width: +width, views: {}, errors };
for (const h of hashes.length ? hashes : ["form"]) {
  const [hash, action] = h.split("!");
  await page.goto(url + "#" + hash, { waitUntil: "load" });
  await page.evaluate(() => document.fonts.ready);
  await page.evaluate(() => window.dispatchEvent(new HashChangeEvent("hashchange")));
  if (action === "open") await page.evaluate(() => { document.querySelectorAll("main details").forEach((d) => { d.open = true; }); });
  if (action === "steps") await page.evaluate(() => { document.getElementById("steps").scrollIntoView(); window.scrollBy(0, -90); });
  if (action && action.startsWith("more:")) await page.evaluate((id) => { const li = document.getElementById(id); const d = li.querySelector("details.more"); d.open = true; d.scrollIntoView(); window.scrollBy(0, -200); }, action.slice(5));
  if (action && action.startsWith("at:")) await page.evaluate((sel) => { const e = document.querySelector(sel); let p = e; while (p) { if (p.tagName === "DETAILS") p.open = true; p = p.parentElement; } if (e.tagName === "DETAILS") e.open = true; e.scrollIntoView(); window.scrollBy(0, -130); }, action.slice(3));
  await page.waitForTimeout(300);
  const m = await page.evaluate(() => {
    const de = document.documentElement;
    const wide = [...document.querySelectorAll("main *")].filter((e) => e.getBoundingClientRect().right > de.clientWidth + 1 && !e.closest(".tbl,pre,[hidden]") && e.offsetParent).slice(0, 5).map((e) => e.tagName + "." + e.className + " " + Math.round(e.getBoundingClientRect().right));
    const steps = [...document.querySelectorAll(".fstep:not([hidden]) .fnum")].map((n) => n.textContent);
    const visible = [...document.querySelectorAll(".fstep")].filter((li) => li.offsetParent).length;
    return { scrollWidth: de.scrollWidth, clientWidth: de.clientWidth, bodyScroll: document.body.scrollWidth, wide, steps, visible, method: (document.querySelector('input[name="method"]:checked') || {}).value };
  });
  report.views[h] = m;
  const name = process.env.NAME ? process.env.NAME.split(",")[hashes.indexOf(h)] : `${hash}${action ? "-" + action.replace(/[^a-z0-9]+/gi, "_") : ""}-${width}.png`;
  await page.screenshot({ path: path.join(out, name), fullPage: action !== "top" && +width < 600 ? false : false });
  if (action === "full") await page.screenshot({ path: path.join(out, name.replace(".png", "-full.png")), fullPage: true });
}
if (process.env.PRINT) {
  await page.goto(url + "#form", { waitUntil: "load" });
  await page.evaluate(() => { document.querySelectorAll("details").forEach((d) => { d.open = true; }); });
  await page.emulateMedia({ media: "print" });
  await page.setViewportSize({ width: 794 - 91, height: 1000 });   // A4 at 96 dpi less 12 mm margins
  report.print = await page.evaluate(() => {
    const w = document.documentElement.clientWidth;
    const over = [...document.querySelectorAll("table,pre,img")].filter((e) => e.offsetParent && e.getBoundingClientRect().width > w + 1);
    return { page: w, over: over.length, first: over.slice(0, 5).map((e) => e.tagName + " " + Math.round(e.getBoundingClientRect().width) + " " + (e.closest("section[id]") || {}).id) };
  });
}
console.log(JSON.stringify(report, null, 1));
await browser.close();
