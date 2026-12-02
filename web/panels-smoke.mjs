/* Render each panel against the REAL exported JSON.
 *
 * ssr-smoke.mjs renders App with no data: every panel is in its loading
 * state, so it proves the module graph links and nothing else. The failure
 * mode that actually ships is a panel that renders fine empty and throws on
 * the live payload - reading `.map` on a field the API calls something else,
 * or on one that is null when a table is empty. This feeds the files the
 * exporter just wrote into each panel and asserts something recognisable
 * comes out.
 *
 * Recharts is replaced by recharts-stub.jsx, which emits each chart component
 * as a div carrying its dataKey / stackId / x. See that file for why. So the
 * assertions here cover payload shape, the derived DOM (legends, tables,
 * segmented bars, chips) and the props the charts are built from - never
 * their visual output, which only a browser shows. shoot.mjs does that.
 *
 *   python -m exporter.build_static
 *   npm run check-panels
 */
import { readFileSync } from "node:fs";
import { createServer } from "vite";
import react from "@vitejs/plugin-react";

const API = "public/api";

function load(rel) {
  try {
    return JSON.parse(readFileSync(`${API}/${rel}`, "utf8"));
  } catch (e) {
    console.error(`MISSING ${API}/${rel} - run the exporter first`);
    throw e;
  }
}

const vite = await createServer({
  configFile: false,
  root: process.cwd(),
  plugins: [react()],
  // Its own dep cache. Vite keys the cache by config, and this config aliases
  // recharts away, so sharing node_modules/.vite with `vite build` or
  // ssr-smoke.mjs makes each run invalidate the next one's.
  cacheDir: "node_modules/.vite-panels",
  resolve: {
    alias: {
      recharts: new URL("./recharts-stub.jsx", import.meta.url).pathname,
    },
  },
  optimizeDeps: { noDiscovery: true, include: [] },
  server: { middlewareMode: true },
  appType: "custom",
});

// The stub renders chart children (defs, linearGradient) inside a div, so
// React warns about element casing. That is a property of the stub, not of
// the app, and it buries the results.
const realError = console.error;
console.error = (...a) =>
  /incorrect casing|unrecognized in this browser|non-boolean attribute/i.test(
    String(a[0]),
  )
    ? undefined
    : realError(...a);

let bad = 0;
function check(name, html, ...needles) {
  const missing = needles.filter((n) => !html.includes(n));
  if (missing.length) {
    bad++;
    console.log(`  MISS  ${name} — not found: ${JSON.stringify(missing)}`);
  } else {
    console.log(`  ok    ${name} (${html.length} chars)`);
  }
}

try {
  // Everything comes from one graph entry, React included - see ssr-entry.jsx.
  const entry = await vite.ssrLoadModule("/ssr-entry.jsx");
  const { panels: P, components: C, render: r } = entry;

  const meta = load("meta/index.json");
  const order = meta.emotion_stack_order;
  const minSlice = meta.min_slice_posts;

  // --- Panel 4 ------------------------------------------------------------
  const stance = load(
    "stance/series/bucket-day_days-30_source-all_track-all.json",
  );
  const stanceHtml = r(P.StanceArea, { points: stance.points, minSlice });
  check(
    "StanceArea legend + stacked areas",
    stanceHtml,
    "Using it",
    "Forced to use it",
    ...P.STANCE_ORDER.map((s) => `data-key="${s}"`),
  );
  // All four bands must share one stackId, or they plot on top of each other
  // instead of summing - a chart that looks plausible and is wrong.
  const stacks = new Set(
    [...stanceHtml.matchAll(/data-stack="([^"]+)"/g)].map((m) => m[1]),
  );
  if (stacks.size !== 1) {
    bad++;
    console.log(`  MISS  StanceArea areas are not in one stack: ${[...stacks]}`);
  }
  check(
    "StanceTable",
    r(P.StanceTable, { points: stance.points }),
    "<table",
    "Posts",
  );

  // --- Panel 5 ------------------------------------------------------------
  const tracks = load("tracks/hours-168.json");
  const trackUnits = tracks.tracks.map((t) => ({
    key: t.track,
    title: t.track,
    post_count: t.post_count,
    low_sample: t.low_sample,
    shares: t.shares,
    counts: t.counts,
    subtitle: "",
  }));
  check(
    "BarStack (tracks)",
    r(P.BarStack, { units: trackUnits, order, minSlice }),
    "posts",
    "segbar",
  );

  // --- Panel 6 ------------------------------------------------------------
  // Includes a source with zero posts, which must be labelled rather than
  // dropped, and must not render a segmented bar of NaN widths.
  const sources = load("sources/hours-168_track-all.json");
  const sourceUnits = sources.sources.map((s) => ({
    key: s.source,
    title: s.source,
    post_count: s.post_count,
    low_sample: s.low_sample,
    shares: s.shares,
    counts: s.counts,
    subtitle: s.label,
  }));
  const sourcesHtml = r(P.BarStack, { units: sourceUnits, order, minSlice });
  check("BarStack (sources)", sourcesHtml, "bluesky", "hackernews", "Not shown");
  if (sourcesHtml.includes("NaN")) {
    bad++;
    console.log("  MISS  BarStack (sources) rendered NaN");
  }

  // --- Panel 7 ------------------------------------------------------------
  const words = load("words/days-7_source-all_track-all.json");
  check(
    "RisingTerms",
    r(P.RisingTerms, {
      terms: words.keywords,
      emojis: words.emojis,
      baselineComplete: false,
      periodDays: words.period_days,
    }),
    "Words",
    "Emojis",
    words.keywords[0]?.term ?? "Words",
  );

  // --- Panel 8 ------------------------------------------------------------
  // The figures and the event markers are curated in scripts/seed_*.py and
  // applied to the database by the workflow. Asserting only "renders without
  // throwing" would accept the empty state, which is exactly what a deploy
  // looks like when the seeders never ran against THIS database - the panel
  // would quietly ship blank and every other check would still pass.
  const survey = load("reality-check/index.json");
  if (!survey.points.length) {
    bad++;
    console.log(
      "  MISS  RealityCheck has no figures — run `python -m scripts.seed_surveys`" +
        " against this database (the workflow does it after Migrate)",
    );
  }
  check("RealityCheck", r(P.RealityCheck, { points: survey.points }), "<table");

  // --- Attention panel -----------------------------------------------------
  const attention = load("attention/days-30.json");
  if (!attention.total.length) {
    bad++;
    console.log(
      "  MISS  attention has no pageview data — run the `attention` pipeline" +
        " stage against this database",
    );
  }
  check(
    "Attention",
    r(P.Attention, {
      total: attention.total,
      articles: attention.articles,
      caveat: attention.caveat,
    }),
    // The caveat is the panel's honesty requirement: pageviews are attention,
    // not opinion. If it ever stops rendering, the chart starts implying
    // something it cannot support.
    "attention, not opinion",
    attention.articles[0]?.label ?? "Which pages",
  );

  // --- Event markers on panel 2 -------------------------------------------
  const series = load(
    "mood/series/bucket-day_days-30_source-all_topic-all_track-all.json",
  );
  const events = load("events/days-90.json");
  const pts = series.points;

  if (!events.events.length) {
    bad++;
    console.log(
      "  MISS  no event markers — run `python -m scripts.seed_events` against" +
        " this database (the workflow does it after Migrate)",
    );
  }

  // Synthetic events first, so this can never pass vacuously on an empty
  // events table. The three are the boundary cases: mid-series (must snap),
  // late on the FINAL day (must snap - a day bucket is labelled at its start,
  // and testing against that label alone drops it), and long before the
  // series begins (must be dropped, not clamped onto the first bucket).
  const mid = pts[Math.floor(pts.length / 2)].t;
  const lastDayLate = new Date(
    Date.parse(pts[pts.length - 1].t) + 20 * 3600000,
  ).toISOString();
  const ancient = new Date(Date.parse(pts[0].t) - 400 * 86400000).toISOString();
  const synthetic = P.snapEventsToBuckets(
    [
      { t: mid, title: "mid" },
      { t: lastDayLate, title: "late on the last day" },
      { t: ancient, title: "before the series" },
    ],
    pts,
  );
  const kept = synthetic.map((e) => e.title);
  if (
    kept.length !== 2 ||
    !kept.includes("mid") ||
    !kept.includes("late on the last day")
  ) {
    bad++;
    console.log(
      `  MISS  snapEventsToBuckets boundaries, kept: ${JSON.stringify(kept)}`,
    );
  } else if (synthetic[0].bucket !== mid) {
    bad++;
    console.log(
      `  MISS  mid event snapped to ${synthetic[0].bucket}, expected ${mid}`,
    );
  } else {
    console.log(
      "  ok    snapEventsToBuckets boundaries (mid + last-day kept, out-of-range dropped)",
    );
  }

  const snapped = P.snapEventsToBuckets(events.events, pts);
  const bucketSet = new Set(pts.map((p) => p.t));
  const offGrid = snapped.filter((e) => !bucketSet.has(e.bucket));
  if (offGrid.length) {
    bad++;
    console.log(
      `  MISS  snapEventsToBuckets produced ${offGrid.length} off-grid marker(s)`,
    );
  } else {
    console.log(
      `  ok    snapEventsToBuckets (${events.events.length} real event(s) -> ${snapped.length} on grid)`,
    );
  }

  // One reference line per event per small multiple. Driven by the synthetic
  // events so the count is non-zero regardless of the events table.
  const multsHtml = r(C.EmotionSmallMultiples, {
    points: pts,
    order,
    minSlice,
    eventBuckets: synthetic.map((e) => e.bucket),
  });
  check("EmotionSmallMultiples", multsHtml, "Fear", "Excitement");
  const reflines = [...multsHtml.matchAll(/data-mark="refline"/g)].length;
  const expected = synthetic.length * order.length;
  if (reflines !== expected) {
    bad++;
    console.log(
      `  MISS  expected ${expected} event marker(s), rendered ${reflines}`,
    );
  } else {
    console.log(
      `  ok    event markers (${reflines} refline(s) across ${order.length} panels)`,
    );
  }

  process.exitCode = bad ? 1 : 0;
  console.log(bad ? `\n${bad} check(s) failed` : "\nall panel checks passed");
} catch (e) {
  console.error("PANEL SMOKE FAILED:", e.message);
  console.error((e.stack || "").split("\n").slice(0, 10).join("\n"));
  process.exitCode = 1;
} finally {
  await vite.close();
}
