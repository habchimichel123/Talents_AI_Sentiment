// Diffs the JavaScript key function against the Python generator's manifest.
//
// The same naming scheme is implemented in two languages (exporter/
// build_static.py and src/staticKey.js) because the generator is Python and
// the consumer is a browser. Nothing at runtime checks they agree, and a
// mismatch shows up only as a 404 on the deployed CDN. This closes that gap.
//
//   python -m exporter.build_static --out web/public   # writes the manifest
//   node check-static-keys.mjs
import { readFileSync } from "node:fs";
import { staticKey } from "./src/staticKey.js";

const manifest = JSON.parse(readFileSync("public/api/manifest.json", "utf8"));
const exported = new Set(manifest.files);

// Every call the frontend makes, with the parameters it passes.
const calls = [
  ["/api/meta", {}],
  ["/api/mood/now", { track: "all", source: "all", hours: 24 }],
  ["/api/mood/now", { track: "ai", source: "all", hours: 24 }],
  ["/api/mood/now", { track: "si", source: "all", hours: 24 }],
  ["/api/mood/series", { track: "all", source: "all", topic: "all", days: 30, bucket: "day" }],
  ["/api/mood/series", { track: "ai", source: "all", topic: "all", days: 30, bucket: "day" }],
  ["/api/mood/by-topic", { track: "all", source: "all", hours: 168 }],
  ["/api/stance/series", { track: "all", source: "all", days: 30, bucket: "day" }],
  ["/api/tracks", { hours: 168 }],
  ["/api/sources", { track: "all", hours: 168 }],
  ["/api/words", { track: "all", source: "all", days: 7 }],
  ["/api/reality-check", {}],
  ["/api/events", { days: 90 }],
];

// Param order here is deliberately scrambled relative to the call above: if
// either side stops sorting, these two disagree and the check fails.
const orderCheck = staticKey("/api/mood/series", {
  bucket: "day", track: "all", days: 30, source: "all", topic: "all",
});

const missing = [];
for (const [path, params] of calls) {
  const key = staticKey(path, params);
  if (!exported.has(key)) missing.push({ path, params, key });
}

let failed = false;
if (missing.length) {
  failed = true;
  console.error(`FAIL ${missing.length} frontend call(s) have no exported file:\n`);
  for (const m of missing) {
    console.error(`  ${m.path} ${JSON.stringify(m.params)}`);
    console.error(`    wanted: ${m.key}`);
  }
  console.error("\nAdd these to SPECS in exporter/build_static.py, or fix staticKey().");
}

if (!exported.has(orderCheck)) {
  failed = true;
  console.error(`FAIL parameter sorting disagrees across languages: ${orderCheck}`);
}

if (failed) process.exit(1);
console.log(
  `OK ${calls.length} frontend calls resolve against ${exported.size} exported files ` +
    `(generated ${manifest.generated_at})`
);
