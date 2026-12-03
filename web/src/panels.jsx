/* Panels 4-8. Panels 1-3 and the shared marks live in components.jsx.
 *
 * Split by panel rather than by widget because the thing most likely to go
 * wrong here is a panel claiming more than its data supports, and that
 * reasoning reads better next to the chart it constrains than filed under a
 * generic component name.
 */
import React from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { animate, magnitudeColor, pct, stanceColor } from "./api.js";
import { Insight, LowSample, SegmentedBar } from "./components.jsx";
import { useLang } from "./lang.jsx";
import {
  attentionInsight,
  stancePointInsight,
  termInsight,
  unitInsight,
} from "./insights.js";

const AXIS = { fontSize: 11, fill: "var(--ink-2)" };

function shortDate(iso) {
  const d = new Date(iso);
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

/* An empty panel says why it is empty. Rendering nothing looks like a bug,
   and rendering a zero looks like a measurement. */
export function Empty({ children }) {
  return <div className="empty">{children}</div>;
}

/* Stack order is by agency: using -> forced -> avoiding -> observing. That
   puts the two "actually touching AI" bands adjacent, so the boundary the eye
   measures most accurately is the one that carries the most meaning. */
export const STANCE_ORDER = ["using", "forced", "avoiding", "observing"];

function StanceTooltip({ active, payload, label: axisLabel }) {
  const { label, t } = useLang();
  if (!active || !payload?.length) return null;
  const row = payload[0]?.payload;
  return (
    <div className="tooltip">
      <div className="t-title">{shortDate(axisLabel)}</div>
      {STANCE_ORDER.map((stance) => {
        const value = row?.[stance];
        if (value == null) return null;
        return (
          <div className="t-row" key={stance}>
            <span className="lab">
              <span
                className="swatch"
                style={{ background: stanceColor(stance) }}
              />
              {label("stance", stance)}
            </span>
            <span className="val">{pct(value)}</span>
          </div>
        );
      })}
      <div className="t-row" style={{ marginTop: 5 }}>
        <span className="lab">Sample</span>
        <span className="val">{row?.post_count} posts</span>
      </div>
      <Insight lines={stancePointInsight({ point: row, order: STANCE_ORDER, label, t })} />
    </div>
  );
}

/* Panel 4: using vs avoiding vs forced vs observing, over time.
   Four series rather than seven, so a 100% stacked area is readable where the
   emotion equivalent was not - and the stack earns its place here, because
   these four are mutually exclusive and do sum to the whole. */
export function StanceArea({ points, minSlice }) {
  const { label } = useLang();
  const usable = (points ?? []).filter((p) => !p.low_sample);
  if (!usable.length) {
    const last = points?.[points.length - 1];
    return <LowSample count={last?.post_count ?? 0} min={minSlice} />;
  }

  // A low-sample bucket becomes a gap rather than a plotted value: a day built
  // from six posts is not a measurement, and interpolating across it would
  // invent a trend. connectNulls stays off so the gap stays visible.
  const data = (points ?? []).map((p) => {
    // `shares` travels with the row so the tooltip can reason about the day
    // without looking it up by date.
    const row = { t: p.t, post_count: p.post_count, shares: p.shares };
    for (const stance of STANCE_ORDER) {
      row[stance] = p.low_sample ? null : (p.shares?.[stance] ?? 0);
    }
    return row;
  });

  return (
    <>
      <ResponsiveContainer width="100%" height={260}>
        <AreaChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="var(--grid)" vertical={false} />
          <XAxis
            dataKey="t"
            tickFormatter={shortDate}
            tick={AXIS}
            axisLine={{ stroke: "var(--axis)" }}
            tickLine={false}
            minTickGap={24}
          />
          <YAxis
            domain={[0, 1]}
            width={40}
            tickFormatter={(v) => `${Math.round(v * 100)}%`}
            tick={AXIS}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip
            content={<StanceTooltip />}
            cursor={{ stroke: "var(--axis)", strokeWidth: 1 }}
          />
          {STANCE_ORDER.map((stance) => (
            <Area
              key={stance}
              type="monotone"
              dataKey={stance}
              stackId="s"
              stroke={stanceColor(stance)}
              strokeWidth={2}
              fill={stanceColor(stance)}
              fillOpacity={0.55}
              dot={false}
              isAnimationActive={animate()}
              connectNulls={false}
              activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--surface)" }}
            />
          ))}
        </AreaChart>
      </ResponsiveContainer>
      <div className="seglegend">
        {STANCE_ORDER.map((stance) => (
          <span className="key" key={stance}>
            <span
              className="swatch"
              style={{ background: stanceColor(stance) }}
            />
            {label("stance", stance)}
          </span>
        ))}
      </div>
    </>
  );
}

/* The table view that the light stance palette's contrast warning obliges. */
export function StanceTable({ points }) {
  const { label, t } = useLang();
  const rows = (points ?? []).filter((p) => !p.low_sample).slice(-14).reverse();
  if (!rows.length) return null;
  return (
    <table className="dataview">
      <thead>
        <tr>
          <th>{t("day")}</th>
          {STANCE_ORDER.map((s) => (
            <th key={s}>{label("stance", s)}</th>
          ))}
          <th>{t("posts")}</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((p) => (
          <tr key={p.t}>
            <td>{shortDate(p.t)}</td>
            {STANCE_ORDER.map((s) => (
              <td key={s}>{pct(p.shares?.[s])}</td>
            ))}
            <td>{p.post_count}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/* The AI / AGI / SI distinction, for panel 5.
 *
 * The track selector offers "Superintelligence / AGI" without saying what
 * that means, and the two terms are routinely used as if interchangeable.
 * The last line is the one that keeps the panel honest: the split is made by
 * keyword, so it records which conversation a post belongs to, not a claim
 * about what the technology is or when it arrives.
 */
export function TrackGlossary() {
  return (
    <dl className="glossary">
      <div>
        <dt>AI</dt>
        <dd>
          The technology that exists today: chatbots, image generators, coding
          assistants, recommendation feeds. Each system is built for particular
          tasks, however broad the range has become.
        </dd>
      </div>
      <div>
        <dt>AGI — artificial general intelligence</dt>
        <dd>
          A hypothetical system that matches human ability across essentially
          any cognitive task, rather than being built for specific ones. It
          does not exist; whether it is close, far off, or incoherent as a goal
          is exactly what people argue about.
        </dd>
      </div>
      <div>
        <dt>SI — superintelligence</dt>
        <dd>
          Also hypothetical, and a step beyond AGI: substantially better than
          the best humans at essentially everything, including improving
          itself. This is the term most tied to the safety and existential-risk
          conversation.
        </dd>
      </div>
      <div>
        <dt>How this dashboard splits them</dt>
        <dd>
          By keyword, nothing cleverer. A post counts as{" "}
          <strong>superintelligence</strong> if it mentions AGI,
          superintelligence, AI safety, AI alignment, AI doom or existential
          risk; everything else matching the AI keyword list counts as{" "}
          <strong>AI generally</strong>. A post mentioning both counts as
          superintelligence, since that is the narrower signal. So this
          measures which conversation someone is having — not which technology
          actually exists.
        </dd>
      </div>
    </dl>
  );
}

/* Panels 5 and 6 are the same shape: one segmented bar per unit, each with its
   own sample size. Reusing the headline mark means the comparison people make
   across panels is between like and like.

   A unit under the minimum is listed and labelled rather than dropped. Silently
   omitting a platform would imply it was not collected at all. */
export function BarStack({ units, order, minSlice }) {
  const { label, t } = useLang();
  const shown = units.filter((u) => !u.low_sample);
  if (!shown.length) {
    const best = units.reduce((a, u) => Math.max(a, u.post_count ?? 0), 0);
    return <LowSample count={best} min={minSlice} />;
  }
  return (
    <div className="barstack">
      {units.map((unit) => (
        <div className="unit" key={unit.key}>
          <h3>{unit.title}</h3>
          <p className="cap">
            {unit.low_sample
              ? `Not shown — ${unit.post_count.toLocaleString()} posts, under the ${minSlice} minimum.`
              : `${unit.post_count.toLocaleString()} posts${
                  unit.subtitle ? ` · ${unit.subtitle}` : ""
                }`}
          </p>
          {unit.low_sample ? null : (
            <>
              <SegmentedBar
                shares={unit.shares}
                counts={unit.counts}
                order={order}
              />
              {/* Always visible rather than on hover: these bars are the
                  comparison, and the thing worth knowing is how this one
                  DIFFERS from its peers, which no amount of staring at
                  seven stacked colours will tell you. */}
              <p className="unit-insight">
                {unitInsight({ unit, units, order, label, t }).join(" ")}
              </p>
            </>
          )}
        </div>
      ))}
    </div>
  );
}

/* Panel 7: rising words and emojis.
   Magnitude, so one hue and bar length - not a categorical colour per word,
   which would imply the words are a taxonomy. Bars scale against the top term
   in the list, so the comparison is within the panel and nothing suggests a
   share of the corpus. */
export function RisingTerms({ terms, emojis, baselineComplete, periodDays }) {
  const { t: tr } = useLang();
  const list = terms ?? [];
  const chips = emojis ?? [];
  const topN = list.reduce((a, t) => Math.max(a, t.now), 1);
  const colour = magnitudeColor();

  return (
    <>
      {baselineComplete ? null : (
        <Empty>
          The archive is not yet {periodDays * 2} days old, so the previous
          period is empty and every term below counts as new. Rise and fall
          starts working once there is that much history — the counts
          themselves are real now.
        </Empty>
      )}
      <div className="terms" style={{ marginTop: baselineComplete ? 0 : 16 }}>
        <div>
          <h3>Words</h3>
          {list.length ? (
            list.map((t) => (
              <div className="termrow" key={t.term}>
                <span className="name">
                  <span className="text">{t.term}</span>
                  {baselineComplete && t.is_new ? (
                    <span className="badge">new</span>
                  ) : null}
                </span>
                <span
                  className="n"
                  title={termInsight({ term: t, baselineComplete, t: tr }).join(" ")}
                >
                  {t.now.toLocaleString()}
                  {baselineComplete && !t.is_new
                    ? ` (${t.delta >= 0 ? "+" : ""}${t.delta})`
                    : ""}
                </span>
                <span className="track">
                  <span
                    style={{
                      width: `${Math.max(2, (t.now / topN) * 100)}%`,
                      background: colour,
                    }}
                  />
                </span>
              </div>
            ))
          ) : (
            <Empty>No word appeared often enough to rank yet.</Empty>
          )}
        </div>
        <div>
          <h3>Emojis</h3>
          {chips.length ? (
            <div className="chips">
              {chips.map((e) => (
                <span className="chip" key={e.term}>
                  <span className="glyph">{e.term}</span>
                  <span className="n">{e.now.toLocaleString()}</span>
                </span>
              ))}
            </div>
          ) : (
            <Empty>No emoji appeared often enough to rank yet.</Empty>
          )}
        </div>
      </div>
    </>
  );
}

/* Panel 10: Wikipedia pageviews.
 *
 * The only panel here that is not about how people feel, so it is drawn to
 * look different on purpose - one line and a ranked list, no emotion colours
 * anywhere - and the API's own caveat is printed above it rather than
 * paraphrased.
 *
 * One series, not seven. A line per article would need seven categorical
 * hues that nobody can tell apart at a glance, and would also invite reading
 * the small pages against the big ones when ChatGPT alone is three times
 * every other page combined. The total is the trend; the ranked bars carry
 * the composition, as magnitude in a single hue.
 */
function AttentionTooltip({ active, payload, label, series }) {
  const { t } = useLang();
  if (!active || !payload?.length) return null;
  const point = payload[0].payload;
  return (
    <div className="tooltip">
      <div className="t-title">{shortDate(label)}</div>
      <div className="t-row">
        <span className="lab">Pageviews</span>
        <span className="val">
          {Number(payload[0].value).toLocaleString()}
        </span>
      </div>
      <Insight lines={attentionInsight({ point, series: series ?? [], t })} />
    </div>
  );
}

export function Attention({ total, articles, caveat }) {
  const series = total ?? [];
  const list = articles ?? [];
  if (!series.length) {
    return (
      <Empty>
        No pageview data yet. Wikipedia publishes daily counts about a day
        behind, so this fills in after the first run that reaches it.
      </Empty>
    );
  }
  const colour = magnitudeColor();
  const top = list.reduce((a, x) => Math.max(a, x.total), 1);

  return (
    <>
      <Empty>{caveat}</Empty>
      <div style={{ marginTop: 16 }}>
        <ResponsiveContainer width="100%" height={200}>
          <AreaChart
            data={series}
            margin={{ top: 8, right: 8, bottom: 0, left: 0 }}
          >
            <defs>
              <linearGradient id="fill-attention" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={colour} stopOpacity={0.3} />
                <stop offset="100%" stopColor={colour} stopOpacity={0.04} />
              </linearGradient>
            </defs>
            <CartesianGrid stroke="var(--grid)" vertical={false} />
            <XAxis
              dataKey="t"
              tickFormatter={shortDate}
              tick={AXIS}
              axisLine={{ stroke: "var(--axis)" }}
              tickLine={false}
              minTickGap={24}
            />
            <YAxis
              width={54}
              tick={AXIS}
              axisLine={false}
              tickLine={false}
              tickFormatter={(v) =>
                v >= 1000 ? `${Math.round(v / 1000)}k` : String(v)
              }
            />
            <Tooltip
              content={<AttentionTooltip series={series} />}
              cursor={{ stroke: "var(--axis)", strokeWidth: 1 }}
            />
            <Area
              type="monotone"
              dataKey="views"
              stroke={colour}
              strokeWidth={2}
              fill="url(#fill-attention)"
              dot={false}
              isAnimationActive={animate()}
              activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--surface)" }}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <h3 style={{ fontSize: "0.85rem", margin: "16px 0 10px" }}>
        Which pages, over this period
      </h3>
      {list.map((a) => (
        <div className="termrow" key={a.article}>
          <span className="name">
            <span className="text">{a.label}</span>
          </span>
          <span className="n">{a.total.toLocaleString()}</span>
          <span className="track">
            <span
              style={{
                width: `${Math.max(2, (a.total / top) * 100)}%`,
                background: colour,
              }}
            />
          </span>
        </div>
      ))}
    </>
  );
}

/* Panel 8: published survey figures beside our own numbers.
   Deliberately a table, not a chart. These measure different populations and
   different questions, so plotting them on one axis next to our shares would
   assert a like-for-like comparison that does not exist. */
export function RealityCheck({ points }) {
  if (!points?.length) {
    return (
      <Empty>
        No survey figures have been entered yet. They are added by hand from
        published reports, with a link to each, so that they can be checked.
        See <code>scripts/seed_surveys.py</code>.
      </Empty>
    );
  }
  return (
    <table className="surveys">
      <thead>
        <tr>
          <th>Figure</th>
          <th>Who was asked</th>
          <th>Question</th>
          <th>Source</th>
        </tr>
      </thead>
      <tbody>
        {points.map((p, i) => {
          // Seeded as "<population>: <question>". Splitting it out gives the
          // population a column of its own, because "US adults" and
          // "32-country average" are the difference between two figures
          // meaning the same thing and meaning very different things.
          const [population, question] = splitPopulation(p.question);
          return (
            <tr key={`${p.publisher}-${p.question}-${i}`}>
              <td className="v">{formatPercent(p.value)}</td>
              <td className="who">{population}</td>
              <td>{question}</td>
              <td className="src">
                {p.url ? (
                  <a href={p.url} target="_blank" rel="noreferrer noopener">
                    {p.publisher}
                  </a>
                ) : (
                  p.publisher
                )}
                <span className="when">{formatMonth(p.published_at)}</span>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/* "US adults: say X" -> ["US adults", "say X"]. A row seeded without the
   prefix keeps its whole text as the question rather than losing any of it;
   scripts/seed_surveys.py refuses to add one, but an older row might. */
export function splitPopulation(text) {
  const at = (text ?? "").indexOf(":");
  if (at < 0) return ["", text ?? ""];
  return [text.slice(0, at).trim(), text.slice(at + 1).trim()];
}

function formatPercent(value) {
  if (value == null || Number.isNaN(Number(value))) return "—";
  // Stored as 0-100, and pollsters publish whole points.
  return `${Math.round(Number(value))}%`;
}

function formatMonth(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleDateString(undefined, { month: "short", year: "numeric" });
}

/* Event markers for panel 2.
   An event has an exact timestamp; the series has buckets. Recharts plots a
   ReferenceLine on a category axis only when its x matches a category exactly,
   so an unsnapped timestamp does not render at all - a silent disappearance
   rather than a visible approximation. Snapping to the nearest bucket makes
   the marker land somewhere real, and events outside the window are dropped
   instead of being clamped onto the first or last bucket, which would put a
   launch from six months ago on today's column. */
export function snapEventsToBuckets(events, points) {
  if (!events?.length || !points?.length) return [];
  const times = points
    .map((p) => ({ t: p.t, ms: Date.parse(p.t) }))
    .filter((x) => !Number.isNaN(x.ms));
  if (!times.length) return [];
  const first = times[0].ms;
  const last = times[times.length - 1].ms;

  // A bucket is labelled at its START, so the last bucket covers the time up
  // to one width past its own label. Testing against `last` alone silently
  // drops every event that happened later than midnight on the final day -
  // which, for a daily series, is nearly every event anyone would add today.
  // The smallest gap between consecutive buckets is the width: the series can
  // have holes, and using the average would make one gap widen the window.
  let width = 0;
  for (let i = 1; i < times.length; i++) {
    const gap = times[i].ms - times[i - 1].ms;
    if (gap > 0 && (width === 0 || gap < width)) width = gap;
  }

  const out = [];
  for (const event of events) {
    const ms = Date.parse(event.t);
    if (Number.isNaN(ms) || ms < first || ms >= last + width) continue;
    const nearest = times.reduce((a, b) =>
      Math.abs(b.ms - ms) < Math.abs(a.ms - ms) ? b : a,
    );
    out.push({ ...event, bucket: nearest.t });
  }
  return out;
}

export function EventList({ events }) {
  if (!events?.length) return null;
  return (
    <ul className="events">
      {events.map((e, i) => (
        <li key={`${e.t}-${i}`}>
          {shortDate(e.t)} —{" "}
          {e.url ? (
            <a href={e.url} target="_blank" rel="noreferrer noopener">
              {e.title}
            </a>
          ) : (
            e.title
          )}
        </li>
      ))}
    </ul>
  );
}
