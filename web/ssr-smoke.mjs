import { createServer } from "vite";
import react from "@vitejs/plugin-react";
import React from "react";
import { renderToString } from "react-dom/server";

const vite = await createServer({
  configFile: false,
  root: process.cwd(),
  plugins: [react()],
  // Keep react/recharts on Node's resolver so the app graph and this script
  // share one React instance (otherwise hooks throw).
  ssr: { external: ["react", "react-dom", "react-dom/server", "recharts"] },
  // Nothing here needs pre-bundled deps, and the scan is actively harmful:
  // reaching a module it has not seen makes Vite restart the server mid-
  // render, which throws away the React instance above and surfaces as a
  // bogus "Cannot read properties of null (reading 'useState')". Adding any
  // new file under src/ used to be enough to trigger it.
  optimizeDeps: { noDiscovery: true, include: [] },
  server: { middlewareMode: true },
  appType: "custom",
});
try {
  const { default: App } = await vite.ssrLoadModule("/src/App.jsx");
  const html = renderToString(React.createElement(App));
  console.log("SSR render OK, html length", html.length);
  const checks = {
    "h1 AI Mood": html.includes("AI Mood"),
    "scope statement block": html.includes('class="scope"'),
    "Mood right now card": html.includes("Mood right now"),
    "Mood over time card": html.includes("Mood over time"),
    "Mood by topic card": html.includes("Mood by topic"),
    "About this data footer": html.includes("About this data"),
    "track selector": html.includes("Superintelligence / AGI"),
  };
  let bad = 0;
  for (const [k, v] of Object.entries(checks)) { if (!v) bad++; console.log(`  ${v ? "ok  " : "MISS"}  ${k}`); }
  process.exitCode = bad ? 1 : 0;
} catch (e) {
  console.error("SSR FAILED:", e.message);
  console.error((e.stack || "").split("\n").slice(0, 8).join("\n"));
  process.exitCode = 1;
} finally {
  await vite.close();
}
