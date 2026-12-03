/* The live-status strip, and the pieces that make the page feel current.
 *
 * None of this invents freshness. The pipeline refreshes when it refreshes;
 * what changes is that the page says where it is in that cycle instead of
 * presenting a day-old number exactly as it would a five-day-old one.
 */
import React, { useEffect, useRef, useState } from "react";
import { animate, emotionColor, pct, setDataVersion } from "./api.js";
import { useLang } from "./lang.jsx";
import {
  POLL_MS,
  fetchManifest,
  freshness,
  relativeTime,
} from "./live.js";

/* Poll the manifest and report when a new export lands.
 *
 * `version` increments only when generated_at actually changes, so it can be
 * used as a refetch key without causing a refetch on every poll.
 */
export function useLiveManifest() {
  const [state, setState] = useState({
    generatedAt: null,
    version: 0,
    justUpdated: false,
  });
  const seen = useRef(null);

  useEffect(() => {
    let alive = true;
    let timer = null;
    const controller = new AbortController();

    const poll = async () => {
      try {
        const manifest = await fetchManifest(controller.signal);
        if (!alive) return;
        const at = manifest?.generated_at ?? null;
        if (at && at !== seen.current) {
          const first = seen.current === null;
          seen.current = at;
          // Synchronously, BEFORE the state update that triggers the
          // refetch: those requests must carry the new stamp or they come
          // back from cache with the old data.
          setDataVersion(at);
          setState((s) => ({
            generatedAt: at,
            version: s.version + 1,
            // Do not announce "new data" on the first load; everything is
            // new then, and a badge saying so on arrival is noise.
            justUpdated: !first,
          }));
        }
      } catch {
        // Offline, or the poll was aborted on unmount. Leave the last known
        // timestamp in place: the clock keeps counting up, so the strip
        // starts reporting the data as old, which is exactly right.
      }
      if (alive) timer = window.setTimeout(poll, POLL_MS);
    };

    const onVisible = () => {
      // Checking the moment someone comes back is the one time a poll is
      // genuinely urgent - and not polling a hidden tab is why this is
      // cheap enough to run at all.
      if (document.visibilityState === "visible") {
        window.clearTimeout(timer);
        poll();
      }
    };

    poll();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      alive = false;
      window.clearTimeout(timer);
      controller.abort();
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);

  // Let the "new data" badge fade rather than persist.
  useEffect(() => {
    if (!state.justUpdated) return undefined;
    const t = window.setTimeout(
      () => setState((s) => ({ ...s, justUpdated: false })),
      12000,
    );
    return () => window.clearTimeout(t);
  }, [state.justUpdated, state.version]);

  return state;
}

/* A clock that re-renders on its own, so "4 minutes ago" does not sit there
   saying 4 minutes for an hour. */
function useTick(ms = 30000) {
  const [, setN] = useState(0);
  useEffect(() => {
    const id = window.setInterval(() => setN((n) => n + 1), ms);
    return () => window.clearInterval(id);
  }, [ms]);
}

export function LiveBar({ generatedAt, justUpdated, latestHour, expectedHours }) {
  const { t, lang } = useLang();
  useTick();
  const state = freshness(generatedAt, Date.now(), expectedHours);
  const ago = relativeTime(generatedAt, Date.now(), t);

  return (
    <div className={`livebar ${state.level}`}>
      <span className="pulse" aria-hidden="true" />
      {/* polite, not assertive: a data refresh must not interrupt whatever a
          screen-reader user is in the middle of. */}
      <span className="live-text" aria-live="polite">
        {ago ? t("updatedAgo", ago) : t("checking")}
        {state.level !== "fresh" ? <> · {t(`fresh.${state.level}`)}</> : null}
      </span>
      {latestHour ? (
        <span className="live-sub">
          {t("latestHour", new Date(latestHour).toLocaleString(lang))}
        </span>
      ) : null}
      {justUpdated ? <span className="live-new">{t("newData")}</span> : null}
    </div>
  );
}

/* A number that counts to its new value instead of jumping.
 *
 * Only on change, never on first paint: animating from zero on load would
 * make every visit look like a surge. Respects reduced motion by setting the
 * value outright.
 */
export function CountUp({ value, duration = 900 }) {
  const [shown, setShown] = useState(value);
  const from = useRef(value);
  const raf = useRef(0);

  useEffect(() => {
    if (value === from.current) return undefined;
    if (!animate()) {
      from.current = value;
      setShown(value);
      return undefined;
    }
    const start = performance.now();
    const a = from.current;
    const b = value;
    const step = (now) => {
      const t = Math.min(1, (now - start) / duration);
      // ease-out: fast first, settling at the end, so the eye catches the
      // change but the final number does not crawl.
      const eased = 1 - (1 - t) ** 3;
      setShown(Math.round(a + (b - a) * eased));
      if (t < 1) raf.current = requestAnimationFrame(step);
      else from.current = b;
    };
    raf.current = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf.current);
  }, [value, duration]);

  return <>{(shown ?? 0).toLocaleString()}</>;
}

/* "Since you were last here". Appears only when something actually moved -
   see changesSince() for the thresholds and why they are not zero. */
export function SinceLastVisit({ change, onDismiss }) {
  const { t, label } = useLang();
  if (!change) return null;
  const when = relativeTime(change.since, Date.now(), t);
  return (
    <div className="since">
      <div>
        <strong>Since you were last here{when ? ` (${when})` : ""}:</strong>{" "}
        {change.newPosts > 0 ? (
          <>{change.newPosts.toLocaleString()} more posts collected</>
        ) : (
          <>no new posts</>
        )}
        {change.moves.length ? (
          <>
            {" · "}
            {change.moves.map((m, i) => (
              <span key={m.emotion}>
                {i ? ", " : ""}
                <span
                  className="swatch"
                  style={{ background: emotionColor(m.emotion) }}
                />{" "}
                {label("emotion", m.emotion)} {m.delta > 0 ? "↑" : "↓"}{" "}
                {pct(m.share)}
              </span>
            ))}
          </>
        ) : null}
      </div>
      <button className="toggle" onClick={onDismiss} aria-label={t("dismiss")}>
        {t("dismiss")}
      </button>
    </div>
  );
}
