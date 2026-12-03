/* Load the DEPLOYED site in a real browser and check it works.
 *
 * Everything else in this repo verifies the build. This verifies the thing
 * people actually open: the CDN serving the files, the JSON resolving at its
 * real paths, the painting painting, and the page making no claim it cannot
 * support.
 *
 * It runs in CI rather than locally because *.pages.dev is unreachable from
 * some networks - including the one this was written on, where DNS resolves
 * to Cloudflare and the TCP connect then hangs, while every other host is
 * fine. A check that cannot be run is not a check, so it lives where it can.
 *
 *   node site-check.mjs https://ai-mood-c0d.pages.dev/
 */
// Resolved the same way as the other browser scripts here, so this can also
// be run locally against a staging URL by pointing PLAYWRIGHT_MODULE at an
// existing install.
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE ?? "playwright");

const URL_ = process.argv[2] ?? "https://ai-mood-c0d.pages.dev/";
let bad = 0;
const check = (name, ok, detail = "") => {
  if (!ok) bad++;
  console.log(`  ${ok ? "ok  " : "MISS"}  ${name}${detail ? ` — ${detail}` : ""}`);
};

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });

const failedRequests = [];
const pageErrors = [];
page.on("pageerror", (e) => pageErrors.push(e.message));
page.on("response", (r) => {
  if (!r.ok() && new URL(r.url()).pathname.startsWith("/api/")) {
    failedRequests.push(`${r.status()} ${new URL(r.url()).pathname}`);
  }
});

try {
  const resp = await page.goto(URL_, { waitUntil: "networkidle", timeout: 60000 });
  check("page loads", resp?.status() === 200, `HTTP ${resp?.status()}`);

  await page.waitForSelector(".hero-art canvas", { timeout: 20000 });

  // The painting needs time: it seeds on the first frame the mix is
  // non-empty, which is after the data arrives.
  await page.waitForTimeout(9000);

  const hero = await page.evaluate(() => {
    const c = document.querySelector(".hero-art canvas");
    const ctx = c.getContext("2d");
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    // Compare against the canvas's own corner, so this works in either theme
    // without hardcoding a background colour.
    const bg = [d[0], d[1], d[2]];
    let inked = 0;
    let samples = 0;
    const hues = new Set();
    for (let i = 0; i < d.length; i += 4 * 97) {
      samples++;
      const dev =
        Math.abs(d[i] - bg[0]) + Math.abs(d[i + 1] - bg[1]) + Math.abs(d[i + 2] - bg[2]);
      if (dev > 24) {
        inked++;
        hues.add(`${d[i] >> 5},${d[i + 1] >> 5},${d[i + 2] >> 5}`);
      }
    }
    const rect = document.querySelector(".hero-art").getBoundingClientRect();
    return {
      coverage: Math.round((100 * inked) / samples),
      distinctHues: hues.size,
      heroHeight: Math.round(rect.height),
      viewport: window.innerHeight,
      lede: document.querySelector(".hero-lede")?.textContent?.trim(),
      note: document.querySelector(".hero-note")?.textContent?.trim().slice(0, 120),
      legend: [...document.querySelectorAll(".hero-legend .key")].map((k) =>
        k.textContent.trim(),
      ),
      live: document.querySelector(".livebar")?.textContent?.trim(),
      sub: document.querySelector(".sub")?.textContent?.trim(),
      cards: [...document.querySelectorAll(".card h2")].map((h) => h.textContent),
      insights: document.querySelectorAll(".unit-insight, .panel-insight").length,
    };
  });

  console.log("\n  hero lede   :", hero.lede);
  console.log("  hero note   :", hero.note);
  console.log("  legend      :", hero.legend.join("  "));
  console.log("  live strip  :", hero.live);
  console.log("  sub         :", hero.sub);
  console.log("  cards       :", hero.cards.length, "—", hero.cards.join(" | "));
  console.log(
    `  canvas      : ${hero.coverage}% inked, ${hero.distinctHues} distinct colours\n`,
  );

  check(
    "hero fills the viewport",
    Math.abs(hero.heroHeight - hero.viewport) < 40,
    `${hero.heroHeight}px vs ${hero.viewport}px`,
  );
  check("the canvas actually painted", hero.coverage >= 8, `${hero.coverage}% inked`);
  check(
    "it painted in several colours, not one",
    hero.distinctHues >= 4,
    `${hero.distinctHues} distinct`,
  );
  check("the legend names the mix", hero.legend.length >= 3);
  check(
    "the lede does not claim a mood with no data behind it",
    !!hero.lede &&
      (hero.legend.length > 0 || /Not enough posts/.test(hero.lede)),
    hero.lede,
  );
  check(
    "no hourly promise in the visible copy",
    !/hourly/i.test(`${hero.sub} ${hero.note}`),
    hero.sub,
  );
  check("all nine panels render", hero.cards.length === 9, `${hero.cards.length} cards`);
  check("insights are on the page", hero.insights >= 2, `${hero.insights} blocks`);
  check("no failed /api/ requests", failedRequests.length === 0, failedRequests.join(", "));
  check("no page errors", pageErrors.length === 0, pageErrors.join(" | "));

  // --- Arabic -------------------------------------------------------------
  // The claim is that the UI switches FULLY. The way that fails is not a
  // crash, it is four English labels left among the Arabic, so this counts
  // Latin-script words in the visible copy rather than just looking for one
  // Arabic string.
  const toggle = page.locator(".lang-toggle");
  if (await toggle.count()) {
    await toggle.click();
    await page.waitForTimeout(2500);
    const ar = await page.evaluate(() => {
      const copy = [
        document.querySelector(".sub"),
        document.querySelector(".scope"),
        document.querySelector(".hero-lede"),
        document.querySelector(".hero-note"),
        ...document.querySelectorAll(".card h2"),
        ...document.querySelectorAll(".card > .note"),
        ...document.querySelectorAll(".hero-legend .key"),
        ...document.querySelectorAll(".stat .k"),
        // These were the blind spot: the scan reported the page clean while
        // the headline block and every insight were still English, because
        // it simply never looked at them.
        document.querySelector(".hero .big"),
        document.querySelector(".hero .meta"),
        ...document.querySelectorAll(".panel-insight"),
        ...document.querySelectorAll(".unit-insight"),
        ...document.querySelectorAll(".seglegend .key"),
        ...document.querySelectorAll("table.surveys th"),
        ...document.querySelectorAll(".terms h3"),
        ...document.querySelectorAll(".glossary dt"),
      ]
        .filter(Boolean)
        .map((el) => el.textContent.trim());
      // Words of 3+ Latin letters. Product names (ChatGPT, Bluesky) are
      // legitimately Latin, so they are allowed by name.
      const ALLOWED = /ChatGPT|Bluesky|Mastodon|Hacker News|YouTube|Wikipedia|Claude|Gemini|Copilot|AI|AGI|SI|Pew|Ipsos|English/i;
      const leftovers = [];
      for (const text of copy) {
        for (const w of text.match(/[A-Za-z]{3,}/g) ?? []) {
          if (!ALLOWED.test(w)) leftovers.push(w);
        }
      }
      return {
        dir: document.documentElement.getAttribute("dir"),
        lang: document.documentElement.getAttribute("lang"),
        cards: [...document.querySelectorAll(".card h2")].map((h) => h.textContent),
        leftovers: [...new Set(leftovers)],
        scope: document.querySelector(".scope")?.textContent?.slice(0, 60),
      };
    });
    console.log("  arabic dir  :", ar.dir, "lang:", ar.lang);
    console.log("  arabic cards:", ar.cards.join(" | "));
    console.log("  arabic scope:", ar.scope);
    check("switching to Arabic sets dir=rtl", ar.dir === "rtl", ar.dir);
    check("switching to Arabic sets lang=ar", ar.lang === "ar", ar.lang);
    check(
      "no untranslated English left in the visible copy",
      ar.leftovers.length === 0,
      ar.leftovers.slice(0, 8).join(", "),
    );
    await page.screenshot({ path: "site-arabic.png", fullPage: true });
    // Back to English for the hero screenshot below.
    await toggle.click();
    await page.waitForTimeout(1500);
  } else {
    bad++;
    console.log("  MISS  no language toggle on the page");
  }

  await page.screenshot({ path: "site-hero.png" });
  await page.screenshot({ path: "site-full.png", fullPage: true });
  console.log("\n  screenshots: site-hero.png, site-full.png");
} catch (e) {
  bad++;
  console.log(`  MISS  threw: ${e.message}`);
} finally {
  await browser.close();
}

console.log(bad ? `\n${bad} check(s) failed` : "\nthe deployed site is fine");
process.exitCode = bad ? 1 : 0;
