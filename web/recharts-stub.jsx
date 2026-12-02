/* A stand-in for Recharts, used only by panels-smoke.mjs.
 *
 * Why stub at all: Recharts' ResponsiveContainer calls useRef, and under this
 * SSR harness it resolves a different React copy than the renderer, so it
 * throws "Cannot read properties of null (reading 'useRef')". That is an
 * artifact of the harness, not of the app - in a browser there is one React.
 *
 * Why not just skip the chart: ResponsiveContainer measures 0x0 under SSR, so
 * even if it rendered it would emit no marks and assert nothing. The stub is
 * strictly more informative, because each component emits the props the chart
 * would have been built from. That turns "did it crash" into "was it given
 * the right dataKeys, the right stack, and the right reference lines" - which
 * is the part of a chart that silently goes wrong.
 *
 * It deliberately does NOT emulate Recharts' rendering. Anything about visual
 * output - scales, overlap, label collisions - has to be checked in a browser.
 */
import React from "react";

const marker = (kind) => (props) =>
  React.createElement(
    "div",
    {
      "data-mark": kind,
      "data-key": props.dataKey ?? undefined,
      "data-stack": props.stackId ?? undefined,
      "data-x": props.x ?? undefined,
    },
    props.children ?? null,
  );

export const ResponsiveContainer = ({ children }) =>
  React.createElement("div", { "data-mark": "container" }, children);
export const AreaChart = ({ children }) =>
  React.createElement("div", { "data-mark": "areachart" }, children);
export const BarChart = ({ children }) =>
  React.createElement("div", { "data-mark": "barchart" }, children);
export const Area = marker("area");
export const Bar = marker("bar");
export const ReferenceLine = marker("refline");
export const CartesianGrid = marker("grid");
export const XAxis = marker("xaxis");
export const YAxis = marker("yaxis");
export const Tooltip = () => null;
