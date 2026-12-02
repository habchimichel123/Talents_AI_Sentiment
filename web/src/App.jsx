import React, { useEffect, useMemo, useState } from "react";
import { EMOTION_LABELS, TOPIC_LABELS, get, pct } from "./api.js";
import { Artwork } from "./Artwork.jsx";
import { CountUp, LiveBar, SinceLastVisit, useLiveManifest } from "./LiveBar.jsx";
import { emotionNowInsight } from "./insights.js";
import { changesSince, readLastSeen, writeLastSeen } from "./live.js";
import {
  DataTable,
  EmotionSmallMultiples,
  Legend,
  LowSample,
  SegmentedBar,
  TopicBars,
} from "./components.jsx";
import {
  Attention,
  BarStack,
  EventList,
  RealityCheck,
  RisingTerms,
  StanceArea,
  StanceTable,
  TrackGlossary,
  snapEventsToBuckets,
} from "./panels.jsx";

const TRACK_LABELS = {
  all: "All AI talk",
  ai: "AI generally",
  si: "Superintelligence / AGI",
};

function useAsync(fn, deps) {
  const [state, setState] = useState({ loading: true, data: null, error: null });
  useEffect(() => {
    let alive = true;
    // Keep the previous data visible while refetching. An hourly refresh
    // that blanked every panel back to "Loading..." would make the page feel
    // less current, not more - and `loading` is only read to decide the
    // FIRST paint, so panels swap values in place instead of flickering.
    setState((s) => ({ ...s, loading: s.data === null, error: null }));
    fn()
      .then((data) => alive && setState({ loading: false, data, error: null }))
      .catch(
        (error) =>
          alive && setState((s) => ({ loading: false, data: s.data, error })),
      );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return state;
}

function Card({ title, note, children }) {
  return (
    <section className="card">
      <h2>{title}</h2>
      {note ? <p className="note">{note}</p> : null}
      {children}
    </section>
  );
}

export default function App() {
  const [track, setTrack] = useState("all");
  // `version` changes only when the exporter has written a new snapshot, so
  // adding it to the dependency lists below refetches on a real update and
  // never on a poll that found nothing.
  const live = useLiveManifest();
  const v = live.version;
  const [showTable, setShowTable] = useState(false);
  const [showStance, setShowStance] = useState(false);

  // Every parameter is passed explicitly, including the ones whose value
  // equals the API's default. In static mode the parameters ARE the filename
  // (see staticKey.js), so an omitted `source: "all"` asks for a file the
  // exporter never wrote and 404s, while working fine against a live API that
  // fills the default in. `npm run check-keys` parses these very call sites.
  const meta = useAsync(() => get("/api/meta"), [v]);
  const now = useAsync(
    () => get("/api/mood/now", { track, source: "all", hours: 24 }),
    [track, v],
  );
  const series = useAsync(
    () => get("/api/mood/series", { track, source: "all", topic: "all", bucket: "day", days: 30 }),
    [track, v],
  );
  const byTopic = useAsync(
    () => get("/api/mood/by-topic", { track, source: "all", hours: 168 }),
    [track, v],
  );
  const stance = useAsync(
    () => get("/api/stance/series", { track, source: "all", days: 30, bucket: "day" }),
    [track, v],
  );
  // Panel 5 compares the two tracks with each other, so it is not filtered by
  // the track selector - that would leave one bar comparing itself.
  const tracks = useAsync(() => get("/api/tracks", { hours: 168 }), [v]);
  const sources = useAsync(() => get("/api/sources", { track, hours: 168 }), [track, v]);
  const words = useAsync(
    () => get("/api/words", { track, source: "all", days: 7 }),
    [track, v],
  );
  const surveys = useAsync(() => get("/api/reality-check"), [v]);
  const events = useAsync(() => get("/api/events", { days: 90 }), [v]);
  const attention = useAsync(() => get("/api/attention", { days: 30 }), [v]);

  const order = useMemo(
    () =>
      meta.data?.emotion_stack_order ?? [
        "fear",
        "excitement",
        "neutral",
        "anger",
        "trust",
        "resignation",
        "humor",
      ],
    [meta.data],
  );
  const minSlice = meta.data?.min_slice_posts ?? 30;

  // Panel 7 compares this period with the one before it. If the archive is
  // younger than two periods, the previous period is empty and every term
  // looks "new" - which would read as a surge that never happened.
  const baselineComplete = useMemo(() => {
    const from = meta.data?.history_from;
    if (!from) return false;
    const periodDays = words.data?.period_days ?? 7;
    const needed = Date.now() - periodDays * 2 * 86400000;
    return Date.parse(from) <= needed;
  }, [meta.data, words.data]);

  const eventsInSeries = useMemo(
    () => snapEventsToBuckets(events.data?.events ?? [], series.data?.points ?? []),
    [events.data, series.data],
  );
  // Two events on one day are two entries in the list but one line on the
  // chart. Drawing the line twice stacks identical strokes, which renders
  // darker than the others and reads as a more important day.
  const eventBuckets = useMemo(
    () => [...new Set(eventsInSeries.map((e) => e.bucket))],
    [eventsInSeries],
  );

  const trackUnits = useMemo(
    () =>
      (tracks.data?.tracks ?? []).map((t) => ({
        key: t.track,
        title: TRACK_LABELS[t.track] ?? t.track,
        post_count: t.post_count,
        low_sample: t.low_sample,
        shares: t.shares,
        counts: t.counts,
        subtitle: t.avg_intensity ? `average intensity ${t.avg_intensity}/5` : "",
      })),
    [tracks.data],
  );

  const sourceUnits = useMemo(
    () =>
      (sources.data?.sources ?? []).map((s) => ({
        key: s.source,
        title: s.source,
        post_count: s.post_count,
        low_sample: s.low_sample,
        shares: s.shares,
        counts: s.counts,
        subtitle: s.label,
      })),
    [sources.data],
  );

  // Remember the headline numbers per viewer, so the next visit can say what
  // moved. Read once on mount: reading it later would compare the snapshot
  // with itself after the first write.
  const [lastSeen] = useState(() => readLastSeen());
  const [dismissed, setDismissed] = useState(false);

  const snapshot = useMemo(() => {
    if (!live.generatedAt || !now.data?.shares || !meta.data) return null;
    return {
      generatedAt: live.generatedAt,
      at: new Date().toISOString(),
      shares: now.data.shares,
      postsTotal: meta.data.posts_total ?? 0,
    };
  }, [live.generatedAt, now.data, meta.data]);

  const change = useMemo(
    () => (dismissed ? null : changesSince(lastSeen, snapshot)),
    [lastSeen, snapshot, dismissed],
  );

  useEffect(() => {
    // Written after the comparison above has been made against the OLD value
    // in `lastSeen`, which was captured on mount.
    if (snapshot) writeLastSeen(snapshot);
  }, [snapshot]);

  /* What the painting and the hero headline are allowed to say.
   *
   * `now` covers the last 24 hours and is legitimately empty when the
   * aggregator has not caught up, or at the start of collection. Painting
   * from an all-zero mix produces a blank canvas, and naming a "dominant"
   * emotion from it names whichever one happens to sort first - a claim with
   * nothing behind it. So fall back to the most recent day that actually has
   * a sample, and say which window is on screen rather than implying it is
   * the last hour. */
  const heroMood = useMemo(() => {
    const live = now.data;
    if (live && !live.low_sample && live.post_count > 0) {
      return {
        shares: live.shares,
        postCount: live.post_count,
        intensity: live.avg_intensity,
        window: "the last 24 hours",
        stale: false,
      };
    }
    const recent = [...(series.data?.points ?? [])]
      .reverse()
      .find((p) => !p.low_sample && p.post_count > 0);
    if (recent) {
      return {
        shares: recent.shares,
        postCount: recent.post_count,
        intensity: null,
        window: new Date(recent.t).toLocaleDateString(undefined, {
          month: "long",
          day: "numeric",
        }),
        stale: true,
      };
    }
    return null;
  }, [now.data, series.data]);

  const heroDominant = useMemo(() => {
    if (!heroMood?.shares) return null;
    const entries = Object.entries(heroMood.shares).filter(([, v]) => v > 0);
    if (!entries.length) return null;
    return entries.reduce((a, b) => (b[1] > a[1] ? b : a))[0];
  }, [heroMood]);

  const dominant = useMemo(() => {
    if (!now.data?.shares) return null;
    const entries = Object.entries(now.data.shares);
    if (!entries.length) return null;
    return entries.reduce((a, b) => (b[1] > a[1] ? b : a));
  }, [now.data]);

  if (meta.error) {
    return (
      <div className="wrap">
        <div className="err">
          Could not reach the API: {String(meta.error.message)}
          <br />
          Start it with <code>uvicorn api.main:app --reload</code>.
        </div>
      </div>
    );
  }

  return (
    <>
      <Artwork
        shares={heroMood?.shares}
        order={order}
        postCount={heroMood?.postCount}
        intensity={heroMood?.intensity}
        emojis={words.data?.emojis}
        dominant={heroDominant}
        window={heroMood?.window}
        stale={heroMood?.stale}
        loading={now.loading && !now.data}
      />
      <div className="wrap" id="dashboard">
      <header className="site">
        <div>
          <p className="sub">
            How public online conversation feels about AI and superintelligence.
            {/* No fixed claim: the collector runs on a best-effort schedule
                that GitHub drops under load, so "updated hourly" was simply
                untrue. The strip below reports the real age instead. */}
            {" "}Updated in batches, usually about once a day.
          </p>
        </div>
        <div className="row" style={{ margin: 0 }}>
          <label htmlFor="track">Showing</label>
          <select
            id="track"
            value={track}
            onChange={(e) => setTrack(e.target.value)}
          >
            {Object.entries(TRACK_LABELS).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </div>
      </header>

      <LiveBar
        generatedAt={live.generatedAt}
        justUpdated={live.justUpdated}
        latestHour={meta.data?.latest_hour}
        expectedHours={meta.data?.expected_update_hours}
      />

      <SinceLastVisit change={change} onDismiss={() => setDismissed(true)} />

      {/* Required by the brief: this must appear on the site, not be buried. */}
      <p className="scope">{meta.data?.scope_statement}</p>

      <Card
        title="Mood right now"
        note={`Emotion mix of posts from the last 24 hours. Sample: ${
          now.data?.post_count ?? 0
        } posts.`}
      >
        {now.loading ? (
          <p className="note">Loading…</p>
        ) : now.data?.low_sample ? (
          <LowSample count={now.data.post_count} min={minSlice} />
        ) : (
          <>
            <div className="hero">
              <span className="big">
                {dominant ? EMOTION_LABELS[dominant[0]] : "—"}
              </span>
              <span className="meta">
                leads at {dominant ? pct(dominant[1]) : "—"} of{" "}
                {now.data.post_count} posts
                {now.data.avg_intensity
                  ? ` · average intensity ${now.data.avg_intensity}/5`
                  : ""}
              </span>
            </div>
            <SegmentedBar
              shares={now.data.shares}
              counts={now.data.counts}
              order={order}
            />
            {dominant ? (
              <p className="panel-insight">
                {emotionNowInsight({
                  emotion: dominant[0],
                  share: dominant[1],
                  count: now.data.counts?.[dominant[0]],
                  history: series.data?.points ?? [],
                }).join(" ")}
              </p>
            ) : null}
            <button
              className="toggle"
              style={{ marginTop: 14 }}
              onClick={() => setShowTable((v) => !v)}
              aria-expanded={showTable}
            >
              {showTable ? "Hide numbers" : "Show numbers"}
            </button>
            {showTable ? (
              <DataTable order={order} rows={now.data} />
            ) : null}
          </>
        )}
      </Card>

      <Card
        title="Mood over time"
        note="Each emotion's share of daily posts, over the last 30 days. All panels use the same 0–60% scale, so they can be compared with each other."
      >
        {series.loading ? (
          <p className="note">Loading…</p>
        ) : (
          <>
            <EmotionSmallMultiples
              points={series.data?.points ?? []}
              order={order}
              minSlice={minSlice}
              eventBuckets={eventBuckets}
            />
            <EventList events={eventsInSeries} />
          </>
        )}
      </Card>

      <Card
        title="Mood by topic"
        note={`What people are talking about, and how they feel about each. Last 7 days. Topics with fewer than ${minSlice} posts are omitted.`}
      >
        {byTopic.loading ? (
          <p className="note">Loading…</p>
        ) : (
          <>
            <TopicBars
              topics={byTopic.data?.topics ?? []}
              order={order}
              labels={TOPIC_LABELS}
              minSlice={minSlice}
            />
            {/* Seven stacked series identified by colour alone is exactly the
                case a legend exists for; the hover tooltip is not a
                substitute on a touch screen. */}
            <Legend order={order} />
          </>
        )}
      </Card>

      <Card
        title="Using it, or avoiding it"
        note="What people say about their own relationship with AI, by day. Days with too few posts are left as gaps rather than drawn."
      >
        {stance.loading ? (
          <p className="note">Loading…</p>
        ) : (
          <>
            <StanceArea points={stance.data?.points ?? []} minSlice={minSlice} />
            <button
              className="toggle"
              style={{ marginTop: 14 }}
              onClick={() => setShowStance((v) => !v)}
              aria-expanded={showStance}
            >
              {showStance ? "Hide numbers" : "Show numbers"}
            </button>
            {showStance ? <StanceTable points={stance.data?.points ?? []} /> : null}
          </>
        )}
      </Card>

      <Card
        title="AI generally vs superintelligence"
        note="The same emotion mix for each track, over the last 7 days. This panel ignores the selector above, since the comparison is the point."
      >
        {tracks.loading ? (
          <p className="note">Loading…</p>
        ) : (
          <BarStack units={trackUnits} order={order} minSlice={minSlice} />
        )}
        <TrackGlossary />
      </Card>

      <Card
        title="By platform"
        note="The same emotions per source, over the last 7 days. These are different audiences, not a sample of one population, so the differences between them are partly differences between the platforms themselves."
      >
        {sources.loading ? (
          <p className="note">Loading…</p>
        ) : (
          <BarStack units={sourceUnits} order={order} minSlice={minSlice} />
        )}
      </Card>

      <Card
        title="Rising words and emojis"
        note={`Most prominent terms over the last ${
          words.data?.period_days ?? 7
        } days, against the ${words.data?.period_days ?? 7} days before. Drawn from each hour's top terms, so this ranks what stood out, not every word used.`}
      >
        {words.loading ? (
          <p className="note">Loading…</p>
        ) : (
          <RisingTerms
            terms={words.data?.keywords ?? []}
            emojis={words.data?.emojis ?? []}
            baselineComplete={baselineComplete}
            periodDays={words.data?.period_days ?? 7}
          />
        )}
      </Card>

      <Card
        title="Attention: who is looking it up"
        note="Daily Wikipedia pageviews for AI topics, over the last 30 days. Every other panel measures people who posted; this one measures people who went looking and said nothing."
      >
        {attention.loading ? (
          <p className="note">Loading…</p>
        ) : (
          <Attention
            total={attention.data?.total ?? []}
            articles={attention.data?.articles ?? []}
            caveat={attention.data?.caveat}
          />
        )}
      </Card>

      <Card title="Reality check" note={surveys.data?.note}>
        {surveys.loading ? (
          <p className="note">Loading…</p>
        ) : (
          <RealityCheck points={surveys.data?.points ?? []} />
        )}
      </Card>

      <footer className="site">
        <h2>About this data</h2>
        <p>{meta.data?.scope_statement}</p>

        <div className="statgrid">
          <div className="stat">
            <div className="v">
              <CountUp value={meta.data?.posts_total ?? 0} />
            </div>
            <div className="k">posts collected</div>
          </div>
          <div className="stat">
            <div className="v">
              <CountUp value={meta.data?.posts_24h ?? 0} />
            </div>
            <div className="k">in the last 24h</div>
          </div>
          <div className="stat">
            <div className="v">
              <CountUp value={meta.data?.posts_labelled ?? 0} />
            </div>
            <div className="k">classified</div>
          </div>
          <div className="stat">
            <div className="v">
              {meta.data?.false_match_rate != null
                ? `${Math.round(meta.data.false_match_rate * 100)}%`
                : "—"}
            </div>
            <div className="k">keyword false matches, discarded</div>
          </div>
        </div>

        <p>
          <strong>How it works.</strong> Public posts matching a fixed keyword
          list are collected in batches from the sources below, then each post is
          labelled by a language model against a fixed, versioned rubric
          (currently <code>{meta.data?.rubric_version}</code>) on three axes:
          emotion, topic, and whether the author uses, avoids, or is forced to
          use AI. Posts the rubric judges not to be about AI are discarded. No
          usernames, handles, or profile data are stored at any point.
        </p>

        <p>
          <strong>Sources and their skews.</strong> Each platform has a
          different audience, so their numbers are not interchangeable:
        </p>
        <ul>
          {Object.entries(meta.data?.source_labels ?? {}).map(([k, v]) => (
            <li key={k}>{v}</li>
          ))}
        </ul>

        <p>
          <strong>Limits.</strong> Sarcasm is common in AI conversation and is
          the hardest thing here to label correctly. Bots and engagement-farming
          posts are not fully filtered. Bluesky is sampled from a window of each
          hour rather than exhaustively. Slices with fewer than {minSlice} posts
          are hidden rather than shown as if they meant something. This is a
          measure of public posting, not of public opinion.
        </p>

        <p>
          Latest data hour:{" "}
          {meta.data?.latest_hour
            ? new Date(meta.data.latest_hour).toLocaleString()
            : "none yet"}
          {meta.data?.history_from
            ? ` · history begins ${new Date(
                meta.data.history_from,
              ).toLocaleDateString()}`
            : ""}
        </p>
      </footer>
      </div>
    </>
  );
}
