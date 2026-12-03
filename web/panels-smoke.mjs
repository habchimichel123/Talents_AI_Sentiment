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

  const I = await vite.ssrLoadModule("/src/insights.js");
  // --- translations --------------------------------------------------------
  // The failure mode of piecemeal translation is a page that is 90% Arabic
  // with four English labels left in it, and nothing in a build catches that
  // on its own.
  const I18N = await vite.ssrLoadModule("/src/i18n.js");
  const gaps = I18N.checkTranslations();
  if (gaps.length) {
    bad++;
    console.log(`  MISS  ${gaps.length} translation gap(s): ${gaps.slice(0, 5).join("; ")}`);
  } else {
    console.log(
      `  ok    translations complete (${Object.keys(I18N.STRINGS.en).length} keys, en + ar)`,
    );
  }
  // Taxonomy labels are keyed by stored value, so a missing one shows as raw
  // snake_case on a chart.
  const missingLabels = [];
  for (const lang of ["en", "ar"]) {
    for (const kind of ["emotion", "pulse", "stance", "topic"]) {
      const a = Object.keys(I18N.LABELS.en[kind]);
      const b = Object.keys(I18N.LABELS[lang][kind]);
      for (const k of a) if (!b.includes(k)) missingLabels.push(`${lang}.${kind}.${k}`);
    }
  }
  if (missingLabels.length) {
    bad++;
    console.log(`  MISS  taxonomy labels missing: ${missingLabels.join(", ")}`);
  } else {
    console.log("  ok    taxonomy labelled in both languages");
  }

  const meta = load("meta/index.json");

  // Is there anything to check against? A database with no aggregates for
  // the current rubric is a real state - a fresh clone, or the window after
  // a RUBRIC_VERSION bump and before the backfill. Everything below this
  // point needs rows, so say so once and stop, rather than reporting a dozen
  // empty panels as a dozen separate failures.
  const probe = load(
    "mood/series/bucket-day_days-30_source-all_topic-all_track-all.json",
  ).points;
  if (!probe.some((p) => !p.low_sample)) {
    // Before giving up, render every panel against SYNTHETIC data. Without
    // this the whole suite skips on a machine with no aggregates, and a
    // component that simply does not run - a hook never called, a variable
    // never in scope - ships to CI undetected. That is not hypothetical:
    // StanceArea called label() without obtaining it, passed here, and
    // failed in CI where there was data to render.
    const order9 = meta.emotion_stack_order;
    const shares = Object.fromEntries(order9.map((e, i) => [e, i === 0 ? 0.5 : 0.5 / (order9.length - 1)]));
    const counts = Object.fromEntries(order9.map((e) => [e, 10]));
    const stancePts = [
      {
        t: "2026-12-01T00:00:00+00:00",
        post_count: 120,
        low_sample: false,
        shares: { using: 0.3, avoiding: 0.1, forced: 0.1, observing: 0.5 },
      },
    ];
    const units = [
      { key: "bluesky", title: "bluesky", post_count: 120, low_sample: false, shares, counts, subtitle: "x" },
      { key: "youtube", title: "youtube", post_count: 90, low_sample: false, shares, counts, subtitle: "y" },
    ];
    const cases = [
      ["StanceArea", P.StanceArea, { points: stancePts, minSlice: 30 }],
      ["StanceTable", P.StanceTable, { points: stancePts }],
      ["BarStack", P.BarStack, { units, order: order9, minSlice: 30 }],
      ["RisingTerms", P.RisingTerms, { terms: [{ term: "x", now: 5, previous: 1, delta: 4, ratio: 2, is_new: false }], emojis: [{ term: "x", now: 3 }], baselineComplete: true, periodDays: 7 }],
      ["RealityCheck", P.RealityCheck, { points: [] }],
      ["Attention", P.Attention, { total: [{ t: "2026-12-01", views: 10 }], articles: [{ article: "a", label: "A", total: 10, points: [] }], caveat: "c" }],
      ["TrackGlossary", P.TrackGlossary, {}],
      ["EmotionSmallMultiples", C.EmotionSmallMultiples, { points: [{ t: "2026-12-01T00:00:00+00:00", post_count: 100, low_sample: false, shares }], order: order9, minSlice: 30 }],
      ["TopicBars", C.TopicBars, { topics: [{ topic: "jobs", post_count: 100, low_sample: false, shares }], order: order9, labels: { jobs: "Jobs" }, minSlice: 30 }],
      ["SegmentedBar", C.SegmentedBar, { shares, counts, order: order9 }],
    ];
    for (const [name, Component, props] of cases) {
      try {
        const html = r(Component, props);
        if (!html || html.length < 10) throw new Error("rendered nothing");
      } catch (e) {
        bad++;
        console.log(`  MISS  ${name} fails to render: ${e.message}`);
      }
    }
    if (!bad) console.log(`  ok    all ${cases.length} panels render on synthetic data`);

    console.log(
      "  SKIP  no aggregates for the current rubric - run the backfill and" +
        " the aggregator, then re-export",
    );
    console.log(
      bad
        ? `${bad} check(s) failed`
        : "translation and taxonomy checks passed; panel checks skipped",
    );
    await vite.close();
    process.exit(bad ? 1 : 0);
  }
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
    // Not a column heading: those are translated now, so asserting English
    // copy here would fail the build the moment a label is reworded.
    "<tbody>",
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
  check(
    "BarStack (sources)",
    sourcesHtml,
    "bluesky",
    "hackernews",
    "Not shown",
    // Each platform must say how it differs, not just show seven colours.
    "unit-insight",
  );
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

  // --- Insights ------------------------------------------------------------
  // Every tooltip now makes a claim, so these check the claims are built from
  // the data rather than printed with holes in them. A sentence reading
  // "undefined points above NaN" is worse than the bare number it replaced.
  const BAD = /undefined|NaN|null|\[object/;
  const sentences = [];
  const topicsAll = load("mood/by-topic/hours-168_source-all_track-all.json").topics;
  const seriesAll = load(
    "mood/series/bucket-day_days-30_source-all_topic-all_track-all.json",
  ).points;

  for (const emotion of order) {
    sentences.push(
      ...I.emotionNowInsight({
        emotion,
        share: seriesAll.at(-1)?.shares?.[emotion] ?? 0,
        count: seriesAll.at(-1)?.counts?.[emotion] ?? 0,
        history: seriesAll,
      }),
    );
    const line = seriesAll.map((p) => ({
      share: p.shares?.[emotion] ?? 0,
      post_count: p.post_count,
    }));
    sentences.push(
      ...I.seriesPointInsight({ emotion, point: line.at(-1), series: line }),
    );
  }
  for (const t of topicsAll) {
    sentences.push(
      ...I.topicInsight({ topic: t.topic, topics: topicsAll, order, labels: {} }),
    );
  }
  for (const p of stance.points) {
    sentences.push(...I.stancePointInsight({ point: p, order: P.STANCE_ORDER }));
  }
  for (const w of words.keywords.slice(0, 5)) {
    sentences.push(...I.termInsight({ term: w, baselineComplete: true }));
    sentences.push(...I.termInsight({ term: w, baselineComplete: false }));
  }
  const att = load("attention/days-30.json");
  for (const pt of att.total) {
    sentences.push(...I.attentionInsight({ point: pt, series: att.total }));
  }

  const broken = sentences.filter((x) => typeof x !== "string" || BAD.test(x));
  if (broken.length) {
    bad++;
    console.log(`  MISS  ${broken.length} insight(s) with holes: ${JSON.stringify(broken.slice(0, 3))}`);
  } else if (sentences.length < 20) {
    bad++;
    console.log(`  MISS  only ${sentences.length} insight(s) produced — check the builders`);
  } else {
    console.log(`  ok    insights (${sentences.length} sentences, none with holes)`);
  }

  // Degenerate inputs must produce nothing rather than nonsense.
  const empty = [
    ...I.emotionNowInsight({ emotion: "fear", share: 0, count: 0, history: [] }),
    ...I.seriesPointInsight({ emotion: "fear", point: {}, series: [] }),
    ...I.topicInsight({ topic: "nope", topics: [], order, labels: {} }),
    ...I.stancePointInsight({ point: null, order: P.STANCE_ORDER }),
  ];
  if (empty.some((x) => BAD.test(x))) {
    bad++;
    console.log(`  MISS  empty input produced nonsense: ${JSON.stringify(empty)}`);
  } else {
    console.log("  ok    insights degrade quietly on empty input");
  }

  // --- The painting -------------------------------------------------------
  // The hero claims "every stroke takes its colour from one post's emotion,
  // so the colours on screen are the mix itself". That is a factual claim
  // about pickWeighted, and if it drifts the page is lying in large type.
  const A = await vite.ssrLoadModule("/src/Artwork.jsx");
  const nowMix = load("mood/series/bucket-day_days-30_source-all_topic-all_track-all.json")
    .points.filter((p) => !p.low_sample)
    .at(-1)?.shares;
  if (!nowMix) {
    // Not a failure: with no aggregates yet there is no mix to compare
    // against. The claim it verifies is about pickWeighted, which is still
    // exercised by the empty-mix check below.
    console.log("  SKIP  no usable mix yet to test the painting against");
  } else {
    // Deterministic draws, so this cannot flake.
    let seed = 42;
    const rng = () => {
      seed = (seed * 1664525 + 1013904223) % 4294967296;
      return seed / 4294967296;
    };
    const draws = 40000;
    const tally = {};
    for (let i = 0; i < draws; i++) {
      const e = A.pickWeighted(nowMix, order, rng);
      tally[e] = (tally[e] ?? 0) + 1;
    }
    const worst = order.reduce((w, e) => {
      const want = nowMix[e] ?? 0;
      const got = (tally[e] ?? 0) / draws;
      return Math.max(w, Math.abs(want - got));
    }, 0);
    if (worst > 0.01) {
      bad++;
      console.log(`  MISS  stroke colours do not match the mix (off by ${(worst * 100).toFixed(1)} points)`);
    } else {
      console.log(`  ok    stroke colours match the emotion mix (max ${(worst * 100).toFixed(2)} points off over ${draws} draws)`);
    }
  }

  // An empty or all-zero mix must paint nothing rather than pick a colour at
  // random - that is what makes the blank canvas honest.
  if (A.pickWeighted({}, order) !== null || A.pickWeighted({ fear: 0 }, order) !== null) {
    bad++;
    console.log("  MISS  pickWeighted invents a colour from an empty mix");
  } else {
    console.log("  ok    an empty mix paints nothing");
  }

  // Paint rate and alpha must stay inside their bounds for any input,
  // including the broken ones - a NaN rate freezes the loop.
  const rates = [undefined, null, 0, -5, 1, 700, 1e9, NaN].map(A.paintRate);
  const alphas = [undefined, null, 0, 3, 5, 99, NaN].map(A.intensityToAlpha);
  if (rates.some((r) => !Number.isFinite(r) || r < A.MIN_RATE || r > A.MAX_RATE)) {
    bad++;
    console.log(`  MISS  paintRate out of bounds: ${JSON.stringify(rates)}`);
  } else if (alphas.some((a) => !Number.isFinite(a) || a <= 0 || a > 0.5)) {
    bad++;
    console.log(`  MISS  intensityToAlpha out of bounds: ${JSON.stringify(alphas)}`);
  } else {
    console.log("  ok    paint rate and opacity stay bounded on bad input");
  }

  // --- Event markers on panel 2 -------------------------------------------
  const series = load(
    "mood/series/bucket-day_days-30_source-all_topic-all_track-all.json",
  );
  const events = load("events/days-90.json");
  const pts = series.points;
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
