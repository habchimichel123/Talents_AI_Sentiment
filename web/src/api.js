import { staticKey } from "./staticKey.js";

// Thin API client, with two modes.
//
//   live   (default) real query strings against a running FastAPI server. In
//          dev, Vite proxies /api to localhost:8000; in production
//          VITE_API_BASE would point at a deployed API.
//   static pre-rendered JSON files on a CDN, with no server at all. The
//          hourly pipeline runs `python -m exporter.build_static`, which
//          writes one file per (path, params) combination.
//
// The default is "live" so `npm run dev` keeps working untouched; CI sets
// VITE_API_MODE=static for the deployed build.
const BASE = import.meta.env.VITE_API_BASE ?? "";
const MODE = import.meta.env.VITE_API_MODE ?? "live";

function staticUrl(path, params) {
  return new URL(`${BASE}/${staticKey(path, params)}`, window.location.origin);
}

function liveUrl(path, params) {
  const url = new URL(`${BASE}${path}`, window.location.origin);
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, v);
  }
  return url;
}

// The export the page is currently showing, as its `generated_at` string.
//
// Data files are served with `max-age=300` (see web/public/_headers), which
// is right for first-time visitors and wrong for a page that has just been
// told a new export exists: without this the browser answers the refetch
// from its own cache, so the live strip announces "new data" beside numbers
// that have not moved. Caught by live-check.mjs, not by anything static.
//
// A version STAMP rather than a timestamp or `no-store`: the URL changes
// only when the data actually changes, so each export is still cached hard
// at the edge and by the browser, and repeat visits inside an hour stay
// free. Cache-busting every request would throw that away.
let dataVersion = null;

export function setDataVersion(version) {
  dataVersion = version;
}

export async function get(path, params = {}) {
  const url = MODE === "static" ? staticUrl(path, params) : liveUrl(path, params);
  if (dataVersion) url.searchParams.set("v", dataVersion);
  const resp = await fetch(url, { headers: { Accept: "application/json" } });
  if (!resp.ok) {
    let detail = `${resp.status} ${resp.statusText}`;
    try {
      const body = await resp.json();
      if (body?.detail) detail = body.detail;
    } catch {
      // Non-JSON error body; the status line is all we have.
    }
    if (resp.status === 404 && MODE === "static") {
      detail =
        `No exported data for ${path} (${JSON.stringify(params)}). ` +
        `Add this combination to SPECS in exporter/build_static.py.`;
    }
    throw new Error(detail);
  }
  // A static host configured with an SPA fallback answers a missing JSON file
  // with index.html and a 200, which would surface as a confusing parse error
  // rather than "this file is missing". Say which it is.
  try {
    return await resp.json();
  } catch {
    const kind = resp.headers.get("content-type") ?? "unknown content type";
    throw new Error(
      `${url.pathname} returned ${kind} instead of JSON. ` +
        (MODE === "static"
          ? "A catch-all rewrite to index.html will do this; /api/* must 404 instead."
          : "Check that the API server is the thing answering this path.")
    );
  }
}

// Kept as the English fallback and for code that runs outside React (the
// SSR checks, panels-smoke). Inside components use `label()` from useLang(),
// which is language-aware; these are what it falls back to.
export const EMOTION_LABELS = {
  fear: "Fear",
  excitement: "Excitement",
  neutral: "Neutral",
  anger: "Anger",
  trust: "Trust",
  resignation: "Resignation",
  humor: "Humor",
};

export const STANCE_LABELS = {
  using: "Using it",
  avoiding: "Avoiding it",
  forced: "Forced to use it",
  observing: "Just watching",
};

// The one place the mobile breakpoint is written down for JS. It must match
// the @media rule in styles.css; two different numbers would mean the layout
// and the chart disagree about when the screen is narrow.
export const NARROW_QUERY = "(max-width: 560px)";

// Short forms for the narrow layout. Only the ones that need it: a label the
// axis cannot fit is worse than an abbreviation, because Recharts wraps on
// word boundaries and a long label eats the width the bars need.
export const TOPIC_LABELS_SHORT = {
  safety_si: "Safety / SI",
  relationships: "Relations",
  productivity: "Productivity",
};

export const TOPIC_LABELS = {
  jobs: "Jobs",
  money: "Money",
  creativity: "Creativity",
  education: "Education",
  relationships: "Relationships",
  safety_si: "Safety / superintelligence",
  privacy: "Privacy",
  productivity: "Productivity",
  other: "Other",
};

// Read a colour from the CSS custom properties, so light and dark mode are
// driven by one source of truth (styles.css) rather than duplicated in JS.
// Recharts needs concrete values, not var() references.
function cssColor(name) {
  if (typeof window === "undefined") return "#888888";
  const value = getComputedStyle(document.documentElement)
    .getPropertyValue(name)
    .trim();
  return value || "#888888";
}

export function emotionColor(emotion) {
  return cssColor(`--e-${emotion}`);
}

// Stances get their own hues rather than borrowing the emotion ones: these
// are a different set of entities, and reusing a colour across two taxonomies
// invites reading "orange" as excitement in a chart that has no emotions in
// it. Both ramps are drawn from the same validated steps. Unlike the emotion
// colours, these are not mirrored in common/config.py - the art layer reads
// emotion mix, not stance, so there is no second consumer to keep in sync.
export function stanceColor(stance) {
  return cssColor(`--s-${stance}`);
}

// Magnitude, not identity: one hue, used for the rising-terms bars.
export function magnitudeColor() {
  return cssColor("--e-trust");
}

// Recharts animates marks in from zero on mount AND on every resize. Honour
// the OS setting, which is both the accessible behaviour and the only way a
// full-page screenshot is deterministic: resizing the viewport to capture it
// restarts the animation, so the capture lands on frame zero and the chart
// looks empty.
export function animate() {
  if (typeof window === "undefined" || !window.matchMedia) return false;
  return !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function pct(share) {
  return `${Math.round((share ?? 0) * 100)}%`;
}
