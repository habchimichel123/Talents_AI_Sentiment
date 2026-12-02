/* Single entry point for the SSR-based checks (ssr-smoke, panels-smoke).
 *
 * Everything the checks need - React, the renderer, and the app modules - is
 * imported HERE, inside Vite's module graph, and handed back through one
 * object. The checks import nothing from React themselves.
 *
 * Why it matters: when a check script imported React itself and Vite loaded
 * the app's React separately, Node resolved the two under different drive
 * letter casings on Windows (C:\... vs c:\...) and treated them as different
 * modules. Two React instances means the hook dispatcher is null for one of
 * them, which surfaces as "Cannot read properties of null (reading
 * 'useState')" - an error that says nothing about the real cause, and that
 * came and went depending on which directory the command was run from and
 * what had previously written to Vite's dep cache.
 *
 * One graph, one React, no externals, no dependency on how it was invoked.
 */
import React from "react";
import { renderToString } from "react-dom/server";
import App from "./src/App.jsx";
import * as components from "./src/components.jsx";
import * as panels from "./src/panels.jsx";

export { React, renderToString, App, components, panels };

export function renderApp() {
  return renderToString(React.createElement(App));
}

export function render(Component, props) {
  return renderToString(React.createElement(Component, props));
}
