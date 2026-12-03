/* The "live" layer: knowing when new data has landed, without a reload.
 *
 * The data refreshes in batches and is served as static files from a CDN.
 * Nothing here makes it more frequent - it makes the page honest about WHEN,
 * which is the part a static dashboard usually gets wrong: it shows numbers
 * with no indication of whether they are five minutes or five days old, and
 * the only way to find out is to reload and see if anything moved.
 *
 * The manifest is the signal. The exporter writes `generated_at` into
 * api/manifest.json on every run, so one small request answers "is what I am
 * looking at current?" without re-fetching eleven endpoints to find out.
 */

const MANIFEST = "api/manifest.json";

// Updates land roughly daily (see EXPECTED_UPDATE_HOURS in common/config.py
// for why), so a two-minute poll was 700 requests a day to catch one event.
// Five minutes still finds a new export while someone is still looking at
// the page, including the manual runs, at a fifth of the traffic.
export const POLL_MS = 300_000;

/* Fetch the manifest, defeating the CDN cache.
 *
 * `/api/*` is served with max-age=300, so a plain fetch could answer from
 * cache for five minutes and report data as stale that is already fresh -
 * the one request in this app that must not be cached. `cache: "no-store"`
 * states the intent; the timestamp survives proxies that ignore it.
 */
export async function fetchManifest(signal) {
  const url = `${MANIFEST}?t=${Date.now()}`;
  const resp = await fetch(url, { cache: "no-store", signal });
  if (!resp.ok) throw new Error(`manifest ${resp.status}`);
  return resp.json();
}

/* "4 minutes ago". Deliberately coarse: second-level precision would imply a
   freshness the pipeline does not have. */
export function relativeTime(iso, now = Date.now(), t = null) {
  if (!iso) return null;
  const then = Date.parse(iso);
  if (Number.isNaN(then)) return null;
  // `t` is optional so this stays callable from tests and from code outside
  // the React tree; without it the English wording is the fallback.
  const say = t ?? ((key, n) =>
    ({
      justNow: "just now",
      minutesAgo: `${n} minute${n === 1 ? "" : "s"} ago`,
      hoursAgo: `${n} hour${n === 1 ? "" : "s"} ago`,
      daysAgo: `${n} day${n === 1 ? "" : "s"} ago`,
    })[key]);
  const secs = Math.max(0, Math.round((now - then) / 1000));
  if (secs < 90) return say("justNow");
  const mins = Math.round(secs / 60);
  if (mins < 60) return say("minutesAgo", mins);
  const hours = Math.round(mins / 60);
  if (hours < 24) return say("hoursAgo", hours);
  return say("daysAgo", Math.round(hours / 24));
}

/* How the freshness dot should read.
 *
 * The thresholds come from the actual cadence, not from taste, and they are
 * derived from one number rather than written down separately - which is how
 * they went wrong before. They were tuned for an hourly pipeline that turns
 * out to run about daily, so the strip would have said "not updating" almost
 * permanently while the data was perfectly normal. A freshness indicator that
 * is always red is the same as not having one.
 *
 * `expectedHours` comes from the API (meta.expected_update_hours), so the
 * page cannot disagree with the pipeline about how often it refreshes.
 */
export const DEFAULT_EXPECTED_HOURS = 24;

export function freshness(iso, now = Date.now(), expectedHours = DEFAULT_EXPECTED_HOURS) {
  const then = iso ? Date.parse(iso) : NaN;
  if (Number.isNaN(then)) return { level: "unknown", label: "age unknown" };
  const expected = expectedHours > 0 ? expectedHours : DEFAULT_EXPECTED_HOURS;
  const hours = (now - then) / 3600000;
  // A quarter over is still within normal jitter for a best-effort schedule.
  if (hours < expected * 1.25) return { level: "fresh", label: "up to date" };
  if (hours < expected * 2.5) return { level: "late", label: "an update looks late" };
  return { level: "stale", label: "not updating" };
}

const SEEN_KEY = "ai-mood:last-seen";

/* What the viewer saw last time, for the "since you were here" strip.
 *
 * localStorage only: this is a per-viewer convenience, it never leaves the
 * browser, and the page must render correctly without it. Every access is
 * wrapped because it throws outright in a private window with site data
 * blocked, and comes back empty after a cache clear.
 */
export function readLastSeen() {
  try {
    const raw = window.localStorage.getItem(SEEN_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? parsed : null;
  } catch {
    return null;
  }
}

export function writeLastSeen(snapshot) {
  try {
    window.localStorage.setItem(SEEN_KEY, JSON.stringify(snapshot));
  } catch {
    // Private window, blocked storage, or quota. The strip simply never
    // appears, which is the correct degradation for a convenience.
  }
}

/* Compare the current headline numbers with the remembered ones.
 *
 * Returns null when there is nothing worth saying, which is most visits.
 * A strip that appears every time, reporting a 0.2-point move, trains people
 * to ignore it.
 */
export const MIN_SHARE_MOVE = 0.02; // 2 percentage points
export const MIN_GAP_MS = 20 * 60 * 1000; // 20 minutes

export function changesSince(previous, current, now = Date.now()) {
  if (!previous || !current) return null;
  if (previous.generatedAt === current.generatedAt) return null;
  const prevAt = Date.parse(previous.at);
  if (Number.isNaN(prevAt) || now - prevAt < MIN_GAP_MS) return null;

  const moves = [];
  for (const [emotion, share] of Object.entries(current.shares ?? {})) {
    const before = previous.shares?.[emotion];
    if (typeof before !== "number") continue;
    const delta = share - before;
    if (Math.abs(delta) >= MIN_SHARE_MOVE) moves.push({ emotion, delta, share });
  }
  moves.sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta));

  const newPosts = (current.postsTotal ?? 0) - (previous.postsTotal ?? 0);
  if (!moves.length && newPosts <= 0) return null;
  return { since: previous.at, moves: moves.slice(0, 3), newPosts };
}
