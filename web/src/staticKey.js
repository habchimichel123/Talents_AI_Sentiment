// The static-export file naming, in one place so it can be tested.
//
// MUST match static_key() in exporter/build_static.py byte for byte: params
// sorted by name, joined as `name-value` with `_`, `index` when there are
// none. A mismatch is a 404 on the CDN - missing data in production only,
// working fine in dev against the live API.
//
// `node check-static-keys.mjs` diffs this against the manifest the Python
// generator writes, so the two cannot drift silently. Keys are lowercase
// ASCII, so JS string `<` and Python `sorted()` order identically.
export function staticKey(path, params = {}) {
  const entries = Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== null && v !== "")
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  const name = entries.length
    ? entries.map(([k, v]) => `${k}-${v}`).join("_")
    : "index";
  return `${path.replace(/^\//, "")}/${name}.json`;
}
