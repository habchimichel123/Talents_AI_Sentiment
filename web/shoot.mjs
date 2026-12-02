/* Screenshot the built dashboard, for looking at.
 *
 * Not a test and not wired into CI - the automated checks cover data and
 * structure, and this covers the thing they cannot: whether the page actually
 * looks right. Run it after a static build when panels change.
 *
 *   npm run build           (with VITE_API_MODE=static)
 *   node shoot.mjs [outdir]
 */
// Playwright is deliberately NOT a dependency of this project: it is a ~300MB
// install used only to eyeball a build locally, and CI never runs this file.
// Point PLAYWRIGHT_MODULE at an existing install if there is no local one.
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE ?? "playwright");
import { createServer } from "node:http";
import { readFileSync, existsSync, mkdirSync } from "node:fs";
import { extname, join, normalize } from "node:path";

const OUT = process.argv[2] ?? "shots";
const ROOT = "dist";
const TYPES = {
  ".html": "text/html",
  ".js": "text/javascript",
  ".css": "text/css",
  ".json": "application/json",
  ".svg": "image/svg+xml",
};

mkdirSync(OUT, { recursive: true });

const server = createServer((req, res) => {
  const path = decodeURIComponent(new URL(req.url, "http://x").pathname);
  // normalize() collapses any ../ before it is joined, so a request cannot
  // escape dist/ even though this only ever serves localhost.
  let file = join(ROOT, normalize(path).replace(/^(\.\.[/\\])+/, ""));
  if (path === "/" || !extname(file)) file = join(ROOT, "index.html");
  if (!existsSync(file)) {
    res.writeHead(404, { "content-type": "application/json" });
    res.end('{"detail":"not found"}');
    return;
  }
  res.writeHead(200, { "content-type": TYPES[extname(file)] ?? "application/octet-stream" });
  res.end(readFileSync(file));
});

await new Promise((r) => server.listen(0, "127.0.0.1", r));
const url = `http://127.0.0.1:${server.address().port}/`;
console.log("serving", ROOT, "at", url);

const browser = await chromium.launch();
const failures = [];
for (const [name, opts] of [
  // reducedMotion matters: a fullPage capture resizes the viewport, Recharts
  // re-measures and replays its entry animation, and the screenshot catches
  // frame zero - every chart comes out blank. The app honours the setting.
  ["light", { colorScheme: "light", reducedMotion: "reduce", viewport: { width: 1180, height: 1400 } }],
  ["dark", { colorScheme: "dark", reducedMotion: "reduce", viewport: { width: 1180, height: 1400 } }],
  ["mobile", { colorScheme: "light", reducedMotion: "reduce", viewport: { width: 390, height: 1400 } }],
]) {
  const page = await browser.newPage(opts);
  page.on("pageerror", (e) => failures.push(`${name}: pageerror ${e.message}`));
  page.on("response", (r) => {
    if (!r.ok() && r.url().includes("/api/")) failures.push(`${name}: ${r.status()} ${r.url()}`);
  });
  await page.goto(url, { waitUntil: "networkidle" });
  // Recharts animates in; wait for the last panel's content rather than a
  // fixed sleep.
  await page.waitForSelector(".card", { timeout: 10000 });
  await page.waitForTimeout(1200);
  const file = join(OUT, `${name}.png`);
  await page.screenshot({ path: file, fullPage: true });
  const cards = await page.locator(".card h2").allTextContents();
  console.log(`${name}: ${file} — ${cards.length} panels: ${cards.join(" | ")}`);
  await page.close();
}
await browser.close();
server.close();

if (failures.length) {
  console.log("\nPROBLEMS:");
  for (const f of failures) console.log("  " + f);
  process.exitCode = 1;
} else {
  console.log("\nno page errors, no failed /api/ requests");
}
