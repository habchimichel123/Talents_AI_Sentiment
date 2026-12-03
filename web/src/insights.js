/* Turning numbers into statements.
 *
 * A tooltip that says "Fear 21%" has told you nothing you could not read off
 * the bar. The question a reader actually has is "is that a lot?", and
 * answering it needs a comparison the chart is not already showing: against
 * the rest of the window, against the other topics, against the other
 * platforms.
 *
 * Every function here returns a sentence that is DERIVED from the data in
 * front of it. The line between the two kinds of statement matters:
 *
 *   "Jobs is the most fearful topic"              <- derived, defensible
 *   "People are afraid of losing their jobs"      <- a motive, not measured
 *
 * The second is the kind of sentence a mood dashboard is always tempted to
 * write and can never support, so nothing here does.
 *
 * All pure, so they can be tested without a browser.
 */
import { EMOTION_LABELS, STANCE_LABELS } from "./api.js";

/* Labels are injected rather than imported, because these functions are pure
   and run outside React (the checks call them directly). Callers inside the
   tree pass `label` from useLang(); without it the English names are used,
   which is the right fallback and never a crash. */
function emotionName(emotion, label) {
  return label ? label("emotion", emotion) : (EMOTION_LABELS[emotion] ?? emotion);
}

function stanceName(stance, label) {
  return label ? label("stance", stance) : (STANCE_LABELS[stance] ?? stance);
}

export const MIN_NOTEWORTHY = 0.02; // 2 percentage points

export function mean(values) {
  const nums = (values ?? []).filter((v) => typeof v === "number");
  if (!nums.length) return null;
  return nums.reduce((a, b) => a + b, 0) / nums.length;
}

export function points(delta) {
  const n = Math.round(delta * 100);
  if (n === 0) return "level with";
  return `${Math.abs(n)} point${Math.abs(n) === 1 ? "" : "s"} ${n > 0 ? "above" : "below"}`;
}

/* "about 1 in 5 posts". Only where the fraction is one a person can hold in
   their head - below ~4% the nearest "1 in N" is noise, and above half it is
   a clumsier way of saying "most". */
export function oneIn(share) {
  if (typeof share !== "number" || share < 0.04 || share > 0.5) return null;
  const n = Math.round(1 / share);
  return `about 1 in ${n} posts`;
}

/* Where a value sits in a set, as "2nd of 7". */
export function rankOf(value, values) {
  const sorted = [...values].sort((a, b) => b - a);
  const index = sorted.indexOf(value);
  if (index < 0) return null;
  return { rank: index + 1, of: sorted.length };
}

export function ordinal(n) {
  const suffix =
    n % 100 >= 11 && n % 100 <= 13
      ? "th"
      : { 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th";
  return `${n}${suffix}`;
}

/* Panel 1: one emotion in the headline mix, against its own recent history. */
export function emotionNowInsight({ emotion, share, count, history, label }) {
  const name = emotionName(emotion, label);
  const lines = [];
  const asOne = oneIn(share);
  if (asOne) lines.push(`${name} in ${asOne}${count ? ` (${count})` : ""}.`);

  const past = (history ?? []).map((p) => p.shares?.[emotion]).filter((v) => v != null);
  const baseline = mean(past);
  if (baseline != null && past.length >= 3) {
    const delta = share - baseline;
    lines.push(
      Math.abs(delta) < MIN_NOTEWORTHY
        ? `In line with the last ${past.length} days.`
        : `${points(delta)} its ${past.length}-day average.`,
    );
  }
  return lines;
}

/* Panel 2: one point on one emotion's line. */
export function seriesPointInsight({ emotion, point, series, label }) {
  const name = emotionName(emotion, label);
  const share = point?.share;
  const lines = [];
  if (typeof share !== "number") return lines;

  const all = series.map((p) => p.share).filter((v) => typeof v === "number");
  const baseline = mean(all);
  if (baseline != null && all.length >= 3) {
    const delta = share - baseline;
    if (Math.abs(delta) < MIN_NOTEWORTHY) {
      lines.push(`A typical day for ${name.toLowerCase()}.`);
    } else {
      lines.push(`${points(delta)} the ${all.length}-day average.`);
    }
    const max = Math.max(...all);
    const min = Math.min(...all);
    if (share === max && all.length >= 3) lines.push(`Highest in this window.`);
    else if (share === min && all.length >= 3) lines.push(`Lowest in this window.`);
  }
  if (point.post_count != null && point.post_count < 100) {
    lines.push(`Only ${point.post_count} posts, so treat the exact figure loosely.`);
  }
  return lines;
}

/* Panel 3: one topic, against how every topic reads on the same emotion. */
export function topicInsight({ topic, topics, order, labels, label }) {
  const row = topics.find((t) => t.topic === topic);
  if (!row) return [];
  const topicName = labels?.[topic] ?? topic;
  const lines = [];

  const leading = order.reduce(
    (best, e) => ((row.shares?.[e] ?? 0) > (row.shares?.[best] ?? 0) ? e : best),
    order[0],
  );
  const leadName = emotionName(leading, label);

  // The comparison that makes this a finding rather than a number: how this
  // topic reads against the same emotion everywhere else.
  const others = topics.filter((t) => t.topic !== topic);
  const baseline = mean(others.map((t) => t.shares?.[leading] ?? 0));
  const share = row.shares?.[leading] ?? 0;
  if (baseline != null && others.length >= 2) {
    const delta = share - baseline;
    lines.push(
      Math.abs(delta) < MIN_NOTEWORTHY
        ? `${leadName} leads here, as it does across topics generally.`
        : `${leadName} leads here, ${points(delta)} the other topics.`,
    );
  } else {
    lines.push(`${leadName} leads here.`);
  }

  const ranked = rankOf(
    share,
    topics.map((t) => t.shares?.[leading] ?? 0),
  );
  if (ranked && ranked.of > 2) {
    lines.push(
      ranked.rank === 1
        ? `The most ${leadName.toLowerCase()} topic of the ${ranked.of}.`
        : `${ordinal(ranked.rank)} most ${leadName.toLowerCase()} of ${ranked.of} topics.`,
    );
  }
  // Not "posts about <label>": the catch-all topic is literally called
  // "Other", and "250 posts about other" reads like a glitch.
  lines.push(
    topic === "other"
      ? `${row.post_count.toLocaleString()} posts that fit no other topic.`
      : `${row.post_count.toLocaleString()} posts about ${topicName.toLowerCase()}.`,
  );
  return lines;
}

/* Panels 5 and 6: what makes this platform or track different from the rest.
   Reporting its biggest DIVERGENCE rather than its biggest share, because the
   largest share is usually the same emotion everywhere and says nothing. */
export function unitInsight({ unit, units, order, label }) {
  const others = units.filter((u) => u.key !== unit.key && !u.low_sample);
  if (!others.length) return [`${unit.post_count.toLocaleString()} posts.`];

  let best = null;
  for (const emotion of order) {
    const share = unit.shares?.[emotion] ?? 0;
    const baseline = mean(others.map((u) => u.shares?.[emotion] ?? 0));
    if (baseline == null) continue;
    const delta = share - baseline;
    if (!best || Math.abs(delta) > Math.abs(best.delta)) {
      best = { emotion, delta, share };
    }
  }
  const lines = [];
  if (best && Math.abs(best.delta) >= MIN_NOTEWORTHY) {
    const name = emotionName(best.emotion, label);
    lines.push(`Most distinctive: ${name.toLowerCase()}, ${points(best.delta)} the others.`);
  } else {
    lines.push(`Reads much like the other sources.`);
  }
  if (unit.subtitle) lines.push(unit.subtitle);
  return lines;
}

/* Panel 4: what a day's stance split actually says. */
export function stancePointInsight({ point, order, label }) {
  if (!point) return [];
  const lines = [];
  const top = order.reduce(
    (best, s) => ((point.shares?.[s] ?? 0) > (point.shares?.[best] ?? 0) ? s : best),
    order[0],
  );
  const share = point.shares?.[top] ?? 0;
  lines.push(`${stanceName(top, label)} — ${Math.round(share * 100)}%`);

  // "observing" dominating is the normal state and the most misread number on
  // the panel: it means people are talking ABOUT AI without saying whether
  // they use it, not that nobody uses it.
  if (top === "observing") {
    lines.push("Most posts discuss AI without saying whether the author uses it.");
  }
  const using = point.shares?.using ?? 0;
  const avoiding = point.shares?.avoiding ?? 0;
  if (using + avoiding >= 0.05) {
    const ratio = avoiding > 0 ? using / avoiding : null;
    if (ratio && ratio >= 1.5) {
      lines.push(`Of those who say, ${ratio.toFixed(1)}x as many use it as avoid it.`);
    } else if (ratio && ratio <= 0.67) {
      lines.push(`Of those who say, more avoid it than use it.`);
    }
  }
  return lines;
}

/* Panel 7: a rising term. */
export function termInsight({ term, baselineComplete }) {
  const lines = [`${term.now.toLocaleString()} mentions in this period.`];
  if (!baselineComplete) {
    lines.push("No comparable earlier period yet, so this is a count, not a rise.");
    return lines;
  }
  if (term.is_new) {
    lines.push("Did not appear at all in the previous period.");
  } else if (term.ratio >= 1.5) {
    lines.push(`${term.ratio.toFixed(1)}x the previous period (${term.previous}).`);
  } else if (term.ratio <= 0.67) {
    lines.push(`Down from ${term.previous} in the previous period.`);
  } else {
    lines.push(`About level with the previous period (${term.previous}).`);
  }
  return lines;
}

/* Panel 10: a day of pageviews. */
export function attentionInsight({ point, series }) {
  const lines = [];
  const all = series.map((p) => p.views).filter((v) => typeof v === "number");
  const baseline = mean(all);
  if (baseline && all.length >= 3) {
    const ratio = point.views / baseline;
    if (ratio >= 1.15) {
      lines.push(`${Math.round((ratio - 1) * 100)}% above the ${all.length}-day average.`);
    } else if (ratio <= 0.85) {
      lines.push(`${Math.round((1 - ratio) * 100)}% below the ${all.length}-day average.`);
    } else {
      lines.push("A typical day for look-ups.");
    }
  }
  lines.push("Attention, not approval: this counts people who looked, not what they felt.");
  return lines;
}
