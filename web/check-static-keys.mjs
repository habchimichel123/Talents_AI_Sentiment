// Checks that every file the frontend asks for was actually exported.
//
// The static file naming is implemented twice - static_key() in
// exporter/build_static.py and staticKey() in src/staticKey.js - because the
// generator is Python and the consumer is a browser. Nothing at runtime checks
// they agree, and a mismatch is a 404 on the CDN: the dashboard is blank in
// production while every panel works in dev against a live API.
//
//   python -m exporter.build_static --out web/public   # writes the manifest
//   node check-static-keys.mjs
//
// The call sites are PARSED OUT OF App.jsx, never listed here. An earlier
// version of this script carried a hand-written list of the calls, which
// passed while production was broken: the list said the frontend sent
// `source: "all"` and the real code did not, so the check confirmed its own
// assumption. Reading the source is the whole point - if that regex ever stops
// matching, this script fails loudly rather than passing on an empty list.
import { readFileSync } from "node:fs";
import { staticKey } from "./src/staticKey.js";

const SOURCE_FILE = "src/App.jsx";
// The values `track` takes, matching TRACK_LABELS in App.jsx. Every call is
// expanded over all of them, because the reader can switch track at runtime
// and a missing file would only break for whoever clicked that option.
const TRACKS = ["all", "ai", "si"];
// A call site is expected to look like get("/api/...", { ...flat object... }).
const CALL_RE = /get\(\s*"(\/api\/[^"]+)"\s*(?:,\s*(\{[^{}]*\}))?\s*\)/g;
// Below this, assume the regex has drifted from the code rather than that the
// dashboard genuinely stopped fetching anything.
const MIN_EXPECTED_CALLS = 4;

const manifest = JSON.parse(readFileSync("public/api/manifest.json", "utf8"));
const exported = new Set(manifest.files);

const source = readFileSync(SOURCE_FILE, "utf8");
const calls = new Map(); // key -> {path, params}

for (const [, path, literal] of source.matchAll(CALL_RE)) {
  if (!literal) {
    calls.set(staticKey(path, {}), { path, params: {} });
    continue;
  }
  for (const track of TRACKS) {
    let params;
    try {
      // The literal comes from our own source file, not from user input.
      params = new Function("track", `return (${literal});`)(track);
    } catch (err) {
      console.error(`FAIL could not evaluate params at ${path}: ${literal}`);
      console.error(`     ${err.message}`);
      console.error(`     If the call now uses a variable other than \`track\`,`);
      console.error(`     teach this script about it rather than hard-coding the call.`);
      process.exit(1);
    }
    calls.set(staticKey(path, params), { path, params });
  }
}

const distinctPaths = new Set([...calls.values()].map((c) => c.path));
if (distinctPaths.size < MIN_EXPECTED_CALLS) {
  console.error(
    `FAIL found only ${distinctPaths.size} distinct endpoint(s) in ${SOURCE_FILE}, ` +
      `expected at least ${MIN_EXPECTED_CALLS}.`
  );
  console.error("     CALL_RE has probably stopped matching the real call sites.");
  console.error("     Refusing to report success on a list this script failed to build.");
  process.exit(1);
}

const missing = [...calls].filter(([key]) => !exported.has(key));
if (missing.length) {
  console.error(`FAIL ${missing.length} of ${calls.size} frontend call(s) have no exported file:\n`);
  for (const [key, { path, params }] of missing) {
    console.error(`  ${path} ${JSON.stringify(params)}`);
    console.error(`    wants: ${key}`);
  }
  console.error(
    `\nEither add the combination to SPECS in exporter/build_static.py, or pass the` +
      `\nmissing parameter explicitly at the call site. In static mode the parameters` +
      `\nare the filename, so an omitted default is a different file, not a default.`
  );
  process.exit(1);
}

// Sorting is the other way the two languages can disagree. Params are given
// here in a deliberately different order from the call sites above: if either
// side stops sorting, this key is not the one that was exported.
const orderCheck = staticKey("/api/mood/series", {
  bucket: "day", track: "all", days: 30, source: "all", topic: "all",
});
if (!exported.has(orderCheck)) {
  console.error(`FAIL parameter sorting disagrees across languages: ${orderCheck}`);
  process.exit(1);
}

console.log(
  `OK ${calls.size} call(s) across ${distinctPaths.size} endpoints, parsed from ` +
    `${SOURCE_FILE}, all resolve against ${exported.size} exported files ` +
    `(generated ${manifest.generated_at})`
);
