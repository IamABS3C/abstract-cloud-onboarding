// Print the ready-made PDFs of a guide from its Export PDF book, exactly as a reader's Save as PDF would.
//   PWC=<playwright-core> node print_book.mjs <page folder> <jobs.json>
// jobs.json: [{"out": "pdf/<name>.pdf", "print": ["form"], "with": ["trouble"]}, ...]. Each job opens
// index.html?print=...&with=..., waits for data-pb-ready (the book is built and its pictures loaded), and prints with the
// page's own print stylesheet (Letter, the dark cover full bleed). Needs Google Chrome.
import { createRequire } from "module";
import fs from "fs";
import path from "path";
import { pathToFileURL } from "url";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PWC || "playwright-core");
const [dir, jobsFile] = process.argv.slice(2);
if (!dir || !jobsFile) { console.error("usage: node print_book.mjs <page folder> <jobs.json>"); process.exit(2); }
const jobs = JSON.parse(fs.readFileSync(jobsFile, "utf8"));
const browser = await chromium.launch({ channel: "chrome", headless: true });
const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
for (const j of jobs) {
  const url = pathToFileURL(path.resolve(dir, "index.html")).href + `?print=${j.print.join(",")}&with=${(j.with || []).join(",")}`;
  await page.goto(url, { waitUntil: "load" });
  await page.waitForSelector("html[data-pb-ready]", { timeout: 120000 });
  const got = await page.evaluate(() => [...document.querySelectorAll("#printbook [data-pb-method]")].map((e) => e.getAttribute("data-pb-method")));
  if (got.join(",") !== j.print.join(",")) throw new Error(`${j.out}: the book holds ${got} instead of ${j.print}`);
  await page.emulateMedia({ media: "print" });
  await page.pdf({ path: path.resolve(dir, j.out), printBackground: true, preferCSSPageSize: true, outline: true, tagged: true });
  console.log(j.out);
}
await browser.close();
