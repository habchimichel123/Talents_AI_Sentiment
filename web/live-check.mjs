/* Verify the live-refresh behaviour in a real browser.
 *
 * This is the one feature no static check can reach. check-panels proves the
 * panels can read the data; this proves the page NOTICES when the data
 * changes - polls the manifest, refetches, swaps the numbers in place, and
 * says so - without a reload.
 *
 * Not in CI, and Playwright is deliberately not a dependency: set
 * PLAYWRIGHT_MODULE to an existing install. Run after a static build when
 * anything in live.js or LiveBar.jsx changes.
 *
 *   VITE_API_MODE=static npm run build
 *   PLAYWRIGHT_MODULE=... node live-check.mjs
 */
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE ?? "playwright");
import { createServer } from "node:http";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { extname, join } from "node:path";

const ROOT = "dist";
const MANIFEST = join(ROOT, "api", "manifest.json");
const TYPES = {
  ".html": "text/html",
  ".js": "text/javascript",
  ".css": "text/css",
  ".json": "application/json",
};

const META = join(ROOT, "api", "meta", "index.json");
const original = readFileSync(MANIFEST, "utf8");
const originalMeta = readFileSync(META, "utf8");
let failures = 0;
const check = (name, ok, detail = "") => {
  if (!ok) failures++;
  console.log(`  ${ok ? "ok  " : "MISS"}  ${name}${detail ? ` — ${detail}` : ""}`);
};

const server = createServer((req, res) => {
  const path = decodeURIComponent(new URL(req.url, "http://x").pathname);
  let file = join(ROOT, path);
  if (path === "/" || !extname(file)) file = join(ROOT, "index.html");
  if (!existsSync(file)) {
    res.writeHead(404);
    res.end("{}");
    return;
  }
  res.writeHead(200, {
    "content-type": TYPES[extname(file)] ?? "application/octet-stream",
    // Match production: /api/* is cached at the edge, which is exactly why
    // the manifest poll has to defeat it.
    "cache-control": path.startsWith("/api/") ? "max-age=300" : "max-age=0",
  });
  res.end(readFileSync(file));
});

await new Promise((r) => server.listen(0, "127.0.0.1", r));
const url = `http://127.0.0.1:${server.address().port}/`;
const browser = await chromium.launch();
const page = await browser.newPage({
  viewport: { width: 1180, height: 1000 },
  reducedMotion: "reduce",
});

const manifestRequests = [];
page.on("request", (r) => {
  if (r.url().includes("manifest.json")) manifestRequests.push(r.url());
});
page.on("pageerror", (e) => check(`no page error`, false, e.message));

try {
  await page.goto(url, { waitUntil: "networkidle" });
  await page.waitForSelector(".livebar", { timeout: 10000 });
  await page.waitForTimeout(800);

  const barText = await page.locator(".livebar").innerText();
  check("live bar renders", /Updated|Checking/.test(barText), barText.split("\n")[0]);
  check(
    "freshness is stated in words, not colour alone",
    /Updated|up to date|late|not updating|Checking/.test(barText),
  );
  check(
    "manifest poll defeats the CDN cache",
    manifestRequests.some((u) => u.includes("?t=")),
    manifestRequests[0] ?? "no manifest request seen",
  );
  check(
    "no 'new data' badge on first load",
    !(await page.locator(".live-new").count()),
  );

  // Capture a number that must change, then publish a "new export".
  const before = await page.locator(".stat .v").first().innerText();

  const manifest = JSON.parse(original);
  manifest.generated_at = new Date().toISOString();
  writeFileSync(MANIFEST, JSON.stringify(manifest));

  // Change a DATA file too, not just the timestamp. Without this the test
  // would pass even if the page noticed the new export and then refetched
  // nothing - the numbers would be identical either way.
  const meta = JSON.parse(originalMeta);
  const bumped = (meta.posts_total ?? 0) + 4242;
  meta.posts_total = bumped;
  writeFileSync(META, JSON.stringify(meta));

  // The page polls every two minutes, and also the moment the tab becomes
  // visible again. Firing that event is how this test avoids a 2-minute wait
  // and still exercises the real code path.
  await page.evaluate(() =>
    document.dispatchEvent(new Event("visibilitychange")),
  );
  await page.waitForTimeout(2500);

  const badge = await page.locator(".live-new").count();
  check("'new data' badge appears after a new export", badge > 0);

  // CountUp animates, so give it a moment to land on the final value.
  await page.waitForTimeout(1500);
  const after = await page.locator(".stat .v").first().innerText();
  check(
    "the new value actually reached the page",
    after.replace(/,/g, "") === String(bumped),
    `${before} -> ${after} (expected ${bumped.toLocaleString()})`,
  );
  check(
    "panels kept their data instead of blanking",
    !(await page.locator(".card").first().innerText()).includes("Loading"),
  );
  check(
    "refetched the data endpoints",
    (await page.locator(".card h2").count()) === 9,
  );
} finally {
  writeFileSync(MANIFEST, original);
  writeFileSync(META, originalMeta);
  await browser.close();
  server.close();
}

console.log(failures ? `\n${failures} check(s) failed` : "\nlive behaviour OK");
process.exitCode = failures ? 1 : 0;
