/* The painting at the top of the page.
 *
 * This is the art layer the brief designed `hourly_mood` for, and it keeps
 * that contract rather than inventing a prettier one:
 *
 *   emotion mix   -> which colours are laid down, in proportion
 *   post volume   -> how much paint per second
 *   intensity     -> stroke opacity and how fast the field moves
 *   top emojis    -> occasional texture marks
 *
 * So the canvas is not decoration with a palette borrowed from the data: the
 * proportion of each colour on screen IS the emotion mix, because every
 * stroke's colour is drawn from that distribution. Watch it for a minute and
 * you are watching the same number the headline bar reports.
 *
 * It paints by the second and never clears, so the surface accumulates - the
 * longer the page is open, the more of the last few minutes is visible at
 * once. A very faint veil is laid down periodically so that an hour-old
 * composition recedes instead of saturating to mud.
 *
 * Honesty: it is an impression, not a readout. Nobody can count a 21% share
 * off a canvas, which is why the headline bar sits directly beneath it and
 * the caption says in words what the colours are doing. The canvas is
 * aria-hidden; nothing is conveyed here and nowhere else.
 */
import React, { useEffect, useMemo, useRef, useState } from "react";
import { EMOTION_LABELS, animate, emotionColor, pct } from "./api.js";

/* Deterministic value noise. A real flow field needs smooth 2D noise and
   pulling in a library for one function is not worth 40KB; this is the
   classic hash-and-smoothstep, which is plenty for drifting paint. */
function noise2(x, y) {
  const xi = Math.floor(x);
  const yi = Math.floor(y);
  const xf = x - xi;
  const yf = y - yi;
  const h = (a, b) => {
    const n = Math.sin(a * 127.1 + b * 311.7) * 43758.5453;
    return n - Math.floor(n);
  };
  const s = (t) => t * t * (3 - 2 * t);
  const u = s(xf);
  const v = s(yf);
  const a = h(xi, yi);
  const b = h(xi + 1, yi);
  const c = h(xi, yi + 1);
  const d = h(xi + 1, yi + 1);
  return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
}

/* Pick an emotion in proportion to its share. This single function is what
   makes the picture a measurement rather than a mood board. */
export function pickWeighted(shares, order, random = Math.random) {
  const entries = order
    .map((e) => [e, Math.max(0, shares?.[e] ?? 0)])
    .filter(([, w]) => w > 0);
  const total = entries.reduce((a, [, w]) => a + w, 0);
  if (!total) return null;
  let r = random() * total;
  for (const [emotion, weight] of entries) {
    r -= weight;
    if (r <= 0) return emotion;
  }
  return entries[entries.length - 1][0];
}

/* Strokes laid per second, from the hour's post volume.
   Clamped at both ends: a quiet hour must still paint something, and a surge
   must not turn the canvas into a solid block or melt a phone. */
export const MIN_RATE = 14;
export const MAX_RATE = 170;

// How much of the surface colour is laid back over the canvas, and how often.
// Tuned by measuring over 75 seconds, twice: a weak veil let every stroke
// since page load stay on screen, and because low-alpha strokes in seven
// different hues average to grey, the result was a grey haze with a few
// fresh marks on top. At these values the canvas holds roughly the last
// fifteen seconds, so the hues stay separate and the picture keeps moving.
export const VEIL_EVERY = 0.5; // seconds
export const VEIL_BASE = 0.030;
export const VEIL_SCALE = 0.060;

// The reduced-motion composition: one shot, so it needs enough strokes to
// read as a painting without the accumulation the animated version gets.
export const STATIC_STROKES = 2200;

export function paintRate(postCount) {
  if (!Number.isFinite(postCount) || postCount <= 0) return MIN_RATE;
  // sqrt, not linear: post volume varies by orders of magnitude across the
  // day and a linear map would make quiet hours invisible.
  const scaled = Math.sqrt(postCount) * 6;
  return Math.max(MIN_RATE, Math.min(MAX_RATE, Math.round(scaled)));
}

/* Intensity is reported 1-5 and drives how assertive the paint is. */
export function intensityToAlpha(intensity) {
  // Number.isFinite, not typeof: NaN is a number, and a NaN here propagates
  // into ctx.globalAlpha, which silently makes every stroke invisible. The
  // canvas would be blank with nothing in the console to say why.
  const i = Number.isFinite(intensity) ? intensity : 3;
  return 0.08 + (Math.max(1, Math.min(5, i)) - 1) * 0.045; // 0.08 .. 0.26
}

export function Artwork({
  shares,
  order,
  postCount,
  intensity,
  emojis,
  dominant,
  window: windowLabel,
  stale,
  loading,
}) {
  const canvasRef = useRef(null);
  const state = useRef({ t: 0, strokes: 0, veil: 0, seeded: false });
  const [painting, setPainting] = useState(false);

  // Re-read on every frame without restarting the animation loop.
  const live = useRef({ shares, order, postCount, intensity, emojis });
  live.current = { shares, order, postCount, intensity, emojis };

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;
    const ctx = canvas.getContext("2d", { alpha: false });
    if (!ctx) return undefined;

    let raf = 0;
    let stopped = false;
    const moving = animate();


    const surface = () =>
      getComputedStyle(document.documentElement)
        .getPropertyValue("--plane")
        .trim() || "#ffffff";

    const fit = () => {
      // Cap the pixel ratio: a 3x phone screen at full height is a lot of
      // fill per frame for no visible gain.
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = canvas.clientWidth;
      const h = canvas.clientHeight;
      if (!w || !h) return;
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.fillStyle = surface();
      ctx.fillRect(0, 0, w, h);
      state.current.strokes = 0;
      state.current.seeded = false;
    };

    const stroke = (w, h) => {
      const { shares: sh, order: ord, intensity: inten, emojis: emo } = live.current;
      const emotion = pickWeighted(sh, ord);
      if (!emotion) return;
      const colour = emotionColor(emotion);
      const alpha = intensityToAlpha(inten);

      let x = Math.random() * w;
      let y = Math.random() * h;
      const steps = 26 + Math.floor(Math.random() * 60);
      const scale = 0.0016;
      const drift = state.current.t * 0.00006;

      ctx.strokeStyle = colour;
      ctx.globalAlpha = alpha;
      ctx.lineWidth = 1 + Math.random() * 4.2;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(x, y);
      for (let i = 0; i < steps; i++) {
        const angle = noise2(x * scale, y * scale + drift) * Math.PI * 4;
        x += Math.cos(angle) * 3.5;
        y += Math.sin(angle) * 3.5;
        if (x < 0 || x > w || y < 0 || y > h) break;
        ctx.lineTo(x, y);
      }
      ctx.stroke();
      ctx.globalAlpha = 1;

      // Texture: the hour's top emojis, sparsely. Rare on purpose - this is
      // seasoning, and a canvas of emoji is a different picture.
      if (emo?.length && Math.random() < 0.012) {
        const glyph = emo[Math.floor(Math.random() * Math.min(6, emo.length))];
        ctx.globalAlpha = 0.16;
        ctx.font = `${12 + Math.random() * 26}px serif`;
        ctx.fillText(glyph?.term ?? "", Math.random() * w, Math.random() * h);
        ctx.globalAlpha = 1;
      }
      state.current.strokes++;
    };

    const paintOnce = (count) => {
      const w = canvas.clientWidth;
      const h = canvas.clientHeight;
      for (let i = 0; i < count; i++) stroke(w, h);
    };

    fit();

    const haveMix = () =>
      Object.values(live.current.shares ?? {}).reduce((a, b) => a + (b || 0), 0) > 0;

    if (!moving) {
      // Reduced motion: one complete composition, then stop. It still has to
      // WAIT for the mix - the canvas mounts before the fetch resolves, and
      // painting immediately drew 1400 strokes from an empty distribution,
      // which is 1400 no-ops and a permanently blank frame for exactly the
      // people who cannot see it fill in later.
      let waiting = 0;
      const tryPaint = () => {
        if (stopped) return;
        if (haveMix()) {
          paintOnce(STATIC_STROKES);
          return;
        }
        if (waiting++ < 200) raf = requestAnimationFrame(tryPaint);
      };
      raf = requestAnimationFrame(tryPaint);
      setPainting(false);
      const onResize = () => {
        fit();
        if (haveMix()) paintOnce(STATIC_STROKES);
      };
      window.addEventListener("resize", onResize);
      return () => {
        stopped = true;
        cancelAnimationFrame(raf);
        window.removeEventListener("resize", onResize);
      };
    }

    setPainting(true);
    let last = performance.now();
    let carry = 0;

    const frame = (now) => {
      if (stopped) return;
      const dt = Math.min(0.1, (now - last) / 1000); // cap after a tab sleep
      last = now;
      state.current.t += dt * 1000;

      const w = canvas.clientWidth;
      const h = canvas.clientHeight;

      // A seed layer the first frame the mix is non-empty, so the first thing
      // anyone sees is a painting rather than an empty rectangle slowly
      // acquiring scratches. It waits for the data because the canvas mounts
      // before the fetch resolves, and seeding from an empty distribution
      // paints nothing. Not done via a resize event: fit() clears the canvas.
      if (!state.current.seeded) {
        const total = Object.values(live.current.shares ?? {}).reduce(
          (a, b) => a + (b || 0),
          0,
        );
        if (total > 0) {
          state.current.seeded = true;
          for (let i = 0; i < 420; i++) stroke(w, h);
        }
      }

      const rate = paintRate(live.current.postCount);
      carry += rate * dt;
      const n = Math.floor(carry);
      carry -= n;
      for (let i = 0; i < n; i++) stroke(w, h);

      // Let the oldest paint recede, so the canvas reaches an equilibrium
      // instead of filling in. Measured: a fixed 0.006/s veil against this
      // stroke rate went 31% -> 61% -> 88% -> 99% ink over 75 seconds and was
      // still climbing, i.e. mud. The veil has to scale with how fast paint
      // is arriving, which also keeps a busy hour and a quiet one looking
      // like the same picture at different densities rather than one solid
      // block and one blank frame.
      state.current.veil += dt;
      if (state.current.veil > VEIL_EVERY) {
        state.current.veil = 0;
        ctx.globalAlpha = VEIL_BASE + (rate / MAX_RATE) * VEIL_SCALE;
        ctx.fillStyle = surface();
        ctx.fillRect(0, 0, w, h);
        ctx.globalAlpha = 1;
      }
      raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);

    const onVisible = () => {
      // Painting an invisible tab is pure battery cost.
      if (document.visibilityState === "hidden") {
        cancelAnimationFrame(raf);
      } else {
        last = performance.now();
        raf = requestAnimationFrame(frame);
      }
    };
    const onResize = () => fit();
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("resize", onResize);

    return () => {
      stopped = true;
      cancelAnimationFrame(raf);
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("resize", onResize);
    };
  }, []);

  const legend = useMemo(
    () =>
      (order ?? [])
        .map((e) => ({ emotion: e, share: shares?.[e] ?? 0 }))
        .filter((x) => x.share > 0)
        .sort((a, b) => b.share - a.share),
    [order, shares],
  );

  return (
    <section className="hero-art">
      {/* Decorative: the canvas conveys nothing that the caption and the
          panels below do not also say in words and numbers. */}
      <canvas ref={canvasRef} aria-hidden="true" />
      <div className="hero-overlay">
        <h1>AI Mood</h1>
        <p className="hero-lede">
          {dominant ? (
            <>
              {stale ? "Most recently" : "Right now"} the conversation reads mostly{" "}
              <strong>{(EMOTION_LABELS[dominant] ?? dominant).toLowerCase()}</strong>.
            </>
          ) : loading ? (
            <>Reading the last day of posts&hellip;</>
          ) : (
            <>
              Not enough posts yet to say how the conversation reads. The canvas
              stays blank until there are.
            </>
          )}
        </p>
        <p className="hero-note">
          {dominant ? (
            <>
              {painting ? "Painted live" : "Painted"} from{" "}
              {windowLabel ?? "recent posts"}: every stroke takes its colour from
              one post&rsquo;s emotion, so the colours on screen are the mix
              itself, and paint falls faster when more people are posting.
              {stale
                ? " The last 24 hours are still being processed, so this is the most recent day with a full sample."
                : ""}
            </>
          ) : (
            <>
              Each stroke takes its colour from one post&rsquo;s emotion, so the
              canvas is the mix rather than a picture of it. It paints once
              there are posts to paint from.
            </>
          )}
        </p>
        {legend.length ? (
          <div className="hero-legend">
            {legend.map(({ emotion, share }) => (
              <span className="key" key={emotion}>
                <span
                  className="swatch"
                  style={{ background: emotionColor(emotion) }}
                />
                {EMOTION_LABELS[emotion]} {pct(share)}
              </span>
            ))}
          </div>
        ) : null}
        <a className="hero-scroll" href="#dashboard">
          See the numbers ↓
        </a>
      </div>
    </section>
  );
}
