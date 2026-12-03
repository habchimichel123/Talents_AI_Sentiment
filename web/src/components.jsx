import React, { useEffect, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  EMOTION_LABELS,
  NARROW_QUERY,
  TOPIC_LABELS_SHORT,
  animate,
  emotionColor,
  pct,
} from "./api.js";
import { seriesPointInsight, topicInsight } from "./insights.js";
import { useLang } from "./lang.jsx";

const AXIS = { fontSize: 11, fill: "var(--ink-2)" };

/* The part of a tooltip that says what the number MEANS. Rendered last and
   set apart, so the figure is still the first thing read. */
export function Insight({ lines }) {
  if (!lines?.length) return null;
  return (
    <div className="t-insight">
      {lines.map((line, i) => (
        <div key={i}>{line}</div>
      ))}
    </div>
  );
}

function shortDate(iso) {
  const d = new Date(iso);
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

/* Is the viewport narrow? Charts need this as a NUMBER - an axis width is a
   prop, not something CSS can restyle - so the breakpoint has to be readable
   from JS as well as from the stylesheet.

   Starts false and corrects in an effect, because there is no window during
   the server-side render; the first client paint then matches the real size. */
export function useNarrow() {
  const [narrow, setNarrow] = useState(false);
  useEffect(() => {
    if (!window.matchMedia) return undefined;
    const mq = window.matchMedia(NARROW_QUERY);
    const update = () => setNarrow(mq.matches);
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);
  return narrow;
}

/* A slice too thin to mean anything is not drawn as if it did. */
export function LowSample({ count, min, what }) {
  const { t } = useLang();
  return (
    <div className="lowsample">
      {t("lowSample", count, min, what ?? t("posts"))}
    </div>
  );
}

/* Panel 1: the headline. One segmented bar, direct-labelled.
   A 7-way stacked time series would ask people to tell 7 colours apart at
   once, which no categorical palette can do accessibly. A single segmented
   bar only ever puts ADJACENT colours side by side, which is the case the
   palette was validated for. */
export function SegmentedBar({ shares, counts, order, minLabelShare = 0.07 }) {
  const { label } = useLang();
  return (
    <>
      <div
        className="segbar"
        role="img"
        aria-label={order
          .map((e) => `${EMOTION_LABELS[e]} ${pct(shares[e])}`)
          .join(", ")}
      >
        {order.map((emotion) => {
          const share = shares[emotion] ?? 0;
          if (share <= 0) return null;
          return (
            <div
              key={emotion}
              className="seg"
              data-emotion={emotion}
              style={{
                flexGrow: share,
                flexBasis: 0,
                background: emotionColor(emotion),
              }}
              title={`${label("emotion", emotion)}: ${pct(share)} (${
                counts[emotion] ?? 0
              } posts)`}
            >
              {share >= minLabelShare ? pct(share) : ""}
            </div>
          );
        })}
      </div>
      <div className="seglegend">
        {order.map((emotion) => (
          <span className="key" key={emotion}>
            <span
              className="swatch"
              style={{ background: emotionColor(emotion) }}
            />
            {label("emotion", emotion)} {pct(shares[emotion])}
          </span>
        ))}
      </div>
    </>
  );
}

/* The table view the contrast warning obliges us to provide. */
export function DataTable({ order, rows, firstCol = "Emotion" }) {
  const { label, t } = useLang();
  return (
    <table className="dataview">
      <thead>
        <tr>
          <th>{firstCol}</th>
          <th>{t("posts")}</th>
          <th>%</th>
        </tr>
      </thead>
      <tbody>
        {order.map((key) => (
          <tr key={key}>
            <td>{label("emotion", key)}</td>
            <td>{rows.counts[key] ?? 0}</td>
            <td>{pct(rows.shares[key])}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function SparkTooltip({ active, payload, label: axisLabel, emotion, series }) {
  const { label, t } = useLang();
  if (!active || !payload?.length) return null;
  const point = payload[0].payload;
  return (
    <div className="tooltip">
      <div className="t-title">{shortDate(axisLabel)}</div>
      <div className="t-row">
        <span className="lab">
          <span
            className="swatch"
            style={{ background: emotionColor(emotion) }}
          />
          {label("emotion", emotion)}
        </span>
        <span className="val">{pct(point.share)}</span>
      </div>
      <div className="t-row">
        <span className="lab">{t("sample")}</span>
        <span className="val">
          {point.post_count} {t("posts")}
        </span>
      </div>
      <Insight lines={seriesPointInsight({ emotion, point, series: series ?? [], label, t })} />
    </div>
  );
}

/* Panel 2: mood over time, as small multiples.
   Each panel is a single series, so there is no colour-telling-apart problem
   and each emotion's own trend is readable instead of being a band whose
   thickness you have to estimate inside a stack. */
export function EmotionSmallMultiples({
  points,
  order,
  minSlice,
  eventBuckets = [],
}) {
  const { label, t } = useLang();
  // One scale across all nine panels, which is what the note above them
  // claims. A fixed [0, 0.6] does NOT give that: Recharts extends a domain
  // its data exceeds, so a day where one emotion took 100% rescaled that
  // panel alone and the panels quietly stopped being comparable - which is
  // the single comparison the small-multiple layout exists to support.
  // 0.6 stays the floor, so a quiet week is not magnified into drama.
  const maxShare = (points ?? []).reduce(
    (m, p) => order.reduce((n, e) => Math.max(n, p.shares?.[e] ?? 0), m),
    0,
  );
  const domainTop = Math.min(1, Math.max(0.6, Math.ceil(maxShare * 10) / 10));
  if (!points?.length) {
    return <LowSample count={0} min={minSlice} />;
  }
  return (
    <div className="smallmults">
      {order.map((emotion) => {
        const series = points.map((p) => ({
          t: p.t,
          share: p.shares?.[emotion] ?? 0,
          post_count: p.post_count,
        }));
        const last = series[series.length - 1];
        const color = emotionColor(emotion);
        return (
          <div className="mult" key={emotion}>
            <h3>
              <span className="swatch" style={{ background: color }} />
              {label("emotion", emotion)}
            </h3>
            <p className="pct">{pct(last?.share)}</p>
            <ResponsiveContainer width="100%" height={92}>
              <AreaChart
                data={series}
                // top: 8 so the 60% tick label is not clipped by the
                // chart's top edge - at top: 2 it rendered as "50%".
                margin={{ top: 8, right: 4, bottom: 0, left: 0 }}
              >
                <defs>
                  <linearGradient
                    id={`fill-${emotion}`}
                    x1="0"
                    y1="0"
                    x2="0"
                    y2="1"
                  >
                    <stop offset="0%" stopColor={color} stopOpacity={0.3} />
                    <stop offset="100%" stopColor={color} stopOpacity={0.04} />
                  </linearGradient>
                </defs>
                <CartesianGrid
                  stroke="var(--grid)"
                  vertical={false}
                  strokeDasharray="0"
                />
                <XAxis dataKey="t" hide />
                {/* Event markers. Drawn unlabelled: seven 92px panels cannot
                    carry seven text labels, so the names are listed once
                    below the panel instead. Buckets are pre-snapped by
                    snapEventsToBuckets - a ReferenceLine whose x is not an
                    exact category value does not render at all. */}
                {eventBuckets.map((bucket, i) => (
                  <ReferenceLine
                    key={`${bucket}-${i}`}
                    x={bucket}
                    stroke="var(--axis)"
                    strokeDasharray="3 3"
                    strokeWidth={1}
                  />
                ))}
                {/* One shared 0-max domain would flatten the small emotions;
                    a per-panel domain would imply they are comparable in
                    size. 0-60% is a fixed scale wide enough for every
                    emotion share, so panels stay comparable. */}
                <YAxis
                  domain={[0, domainTop]}
                  // 30 clipped the leading digit: "60%" rendered as "0%"
                  // with the 6 cut off by the container's left edge.
                  width={38}
                  ticks={[0, domainTop / 2, domainTop]}
                  tickFormatter={(v) => `${Math.round(v * 100)}%`}
                  tick={AXIS}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip
                  content={<SparkTooltip emotion={emotion} series={series} />}
                  cursor={{ stroke: "var(--axis)", strokeWidth: 1 }}
                />
                <Area
                  type="monotone"
                  dataKey="share"
                  stroke={color}
                  strokeWidth={2}
                  fill={`url(#fill-${emotion})`}
                  dot={false}
                  isAnimationActive={animate()}
                  activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--surface)" }}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        );
      })}
    </div>
  );
}

function TopicTooltip({ active, payload, label: axisLabel, topics, order, labels }) {
  const { label, t } = useLang();
  if (!active || !payload?.length) return null;
  const row = payload[0]?.payload;
  return (
    <div className="tooltip">
      <div className="t-title">{axisLabel}</div>
      {payload
        .filter((p) => p.value > 0)
        .sort((a, b) => b.value - a.value)
        .map((p) => (
          <div className="t-row" key={p.dataKey}>
            <span className="lab">
              <span className="swatch" style={{ background: p.fill }} />
              {label("emotion", p.dataKey)}
            </span>
            <span className="val">{pct(p.value)}</span>
          </div>
        ))}
      <div className="t-row" style={{ marginTop: 5 }}>
        <span className="lab">{t("sample")}</span>
        <span className="val">
          {row?.post_count} {t("posts")}
        </span>
      </div>
      <Insight
        lines={topicInsight({
          topic: row?.key,
          topics: topics ?? [],
          order: order ?? [],
          labels,
          label,
          t,
        })}
      />
    </div>
  );
}

/* Panel 3: emotion mix per topic. Horizontal 100% stacked bars - adjacent
   segments only, 2px gaps, legend plus the table view below. */
export function TopicBars({ topics, order, labels, minSlice }) {
  const { label: tl } = useLang();
  const narrow = useNarrow();
  const usable = topics.filter((t) => !t.low_sample);
  if (!usable.length) {
    return <LowSample count={topics[0]?.post_count ?? 0} min={minSlice} />;
  }
  // On a 390px screen a 132px label column leaves the bars about a third of
  // the width, which is the part carrying the data. Shorten the labels that
  // need it and narrow the column, rather than shrinking the bars further.
  const data = usable.map((t) => ({
    topic:
      (narrow ? tl("topicShort", t.topic) : null) ?? labels[t.topic] ?? t.topic,
    // The raw key, so the tooltip can look this row up among its peers; the
    // displayed label is abbreviated on narrow screens and is not an id.
    key: t.topic,
    post_count: t.post_count,
    ...t.shares,
  }));
  const axisTick = narrow ? { ...AXIS, fontSize: 10 } : AXIS;

  return (
    <ResponsiveContainer width="100%" height={Math.max(220, data.length * 38)}>
      <BarChart
        data={data}
        layout="vertical"
        // left stays 4 on desktop: at 0 the longest label ("Safety /
        // superintelligence") stopped wrapping and was clipped to
        // "afety / superintelligence" instead.
        margin={{ top: 4, right: narrow ? 4 : 12, bottom: 4, left: narrow ? 0 : 4 }}
        barCategoryGap={8}
      >
        <CartesianGrid stroke="var(--grid)" horizontal={false} />
        <XAxis
          type="number"
          domain={[0, 1]}
          tickFormatter={(v) => `${Math.round(v * 100)}%`}
          tick={axisTick}
          axisLine={{ stroke: "var(--axis)" }}
          tickLine={false}
          // 0/50/100 on a narrow screen; the default ticks collide.
          ticks={narrow ? [0, 0.5, 1] : undefined}
        />
        <YAxis
          type="category"
          dataKey="topic"
          width={narrow ? 78 : 132}
          tick={axisTick}
          axisLine={false}
          tickLine={false}
        />
        <Tooltip
          content={<TopicTooltip topics={usable} order={order} labels={labels} />}
          cursor={{ fill: "var(--grid)" }}
        />
        {order.map((emotion, i) => (
          <Bar
            key={emotion}
            dataKey={emotion}
            stackId="a"
            isAnimationActive={animate()}
            fill={emotionColor(emotion)}
            // 2px surface gap between segments.
            stroke="var(--surface)"
            strokeWidth={2}
            radius={
              i === 0
                ? [4, 0, 0, 4]
                : i === order.length - 1
                  ? [0, 4, 4, 0]
                  : 0
            }
          />
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}

export function Legend({ order }) {
  const { label } = useLang();
  return (
    <div className="seglegend">
      {order.map((emotion) => (
        <span className="key" key={emotion}>
          <span
            className="swatch"
            style={{ background: emotionColor(emotion) }}
          />
          {label("emotion", emotion)}
        </span>
      ))}
    </div>
  );
}
