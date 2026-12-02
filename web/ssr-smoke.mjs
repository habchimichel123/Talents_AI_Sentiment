/* Does the app render at all, and are all nine panels present?
 *
 * Renders App with no data, so every panel is in its loading state: this
 * proves the module graph links and that the page structure is there, and
 * nothing about the data. panels-smoke.mjs covers the payloads.
 *
 * React is loaded through ssr-entry.jsx rather than imported here - see that
 * file for why that is not incidental.
 */
import { createServer } from "vite";
import react from "@vitejs/plugin-react";

const vite = await createServer({
  configFile: false,
  root: process.cwd(),
  plugins: [react()],
  // Nothing here needs pre-bundled deps, and the scan is actively harmful:
  // reaching a module it has not seen makes Vite restart the server mid-
  // render. Its own cache dir, because Vite keys the cache by config and
  // `vite build` writes to the default one with a different config - sharing
  // it made this script pass or fail according to what had run before it.
  optimizeDeps: { noDiscovery: true, include: [] },
  cacheDir: "node_modules/.vite-ssr",
  server: { middlewareMode: true },
  appType: "custom",
});

try {
  const { renderApp } = await vite.ssrLoadModule("/ssr-entry.jsx");
  const html = renderApp();
  console.log("SSR render OK, html length", html.length);
  const titles = [...html.matchAll(/<h2>([^<]+)<\/h2>/g)].map((m) => m[1]);
  console.log("panels:", titles.join(" | "));
  const checks = {
    "h1 AI Mood": html.includes("AI Mood"),
    "scope statement block": html.includes('class="scope"'),
    "1 Mood right now": html.includes("Mood right now"),
    "2 Mood over time": html.includes("Mood over time"),
    "3 Mood by topic": html.includes("Mood by topic"),
    "4 Using vs avoiding": html.includes("Using it, or avoiding it"),
    "5 AI vs SI": html.includes("AI generally vs superintelligence"),
    "6 By platform": html.includes("By platform"),
    "7 Rising words": html.includes("Rising words and emojis"),
    "8 Reality check": html.includes("Reality check"),
    "10 Attention": html.includes("Attention: who is looking it up"),
    "9 About this data": html.includes("About this data"),
    "track selector": html.includes("Superintelligence / AGI"),
    // The brief's nine - eight cards plus the "About this data" footer,
    // which carries an <h2> of its own - plus the attention panel, which is
    // an addition to the brief. Counting guards against an edit that drops a
    // panel while leaving its title string present somewhere else.
    "ten panels": titles.length === 10,
  };
  let bad = 0;
  for (const [k, v] of Object.entries(checks)) {
    if (!v) bad++;
    console.log(`  ${v ? "ok  " : "MISS"}  ${k}`);
  }
  process.exitCode = bad ? 1 : 0;
} catch (e) {
  console.error("SSR FAILED:", e.message);
  console.error((e.stack || "").split("\n").slice(0, 8).join("\n"));
  process.exitCode = 1;
} finally {
  await vite.close();
}
