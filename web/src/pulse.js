/* The five-emotion Pulse view.
 *
 * Nine emotions are stored, five are shown in the artwork. The two are not
 * alternatives: collapsing to five at classification time would have thrown
 * away distinctions nothing could recover - anger and resignation are not
 * the same thing, and a year of history that conflated them could never be
 * separated again. So the instrument records nine and the picture speaks
 * five, and this is the join.
 *
 * It mirrors PULSE_FROM_EMOTION in common/config.py. The mapping is served
 * by /api/meta so the two cannot drift; this file holds the same table as a
 * fallback for the first paint, before meta resolves, and for the checks
 * that run with no API at all.
 */

export const PULSE_ORDER = [
  "excitement",
  "anxiety",
  "disgust",
  "existential_threat",
  "indifference",
];

/* Every stored emotion has exactly one home, so the five shares always sum
   to the whole and nothing is silently dropped. */
const FALLBACK = {
  excitement: "excitement",
  // Trust is a positive orientation toward AI, the pole "excitement"
  // occupies in the five-emotion scheme.
  trust: "excitement",
  fear: "anxiety",
  anger: "disgust",
  disgust: "disgust",
  existential_threat: "existential_threat",
  neutral: "indifference",
  resignation: "indifference",
  humor: "indifference",
};

let mapping = FALLBACK;

/* Called once meta arrives. Ignores a payload that does not cover the
   fallback's keys, because a partial mapping would silently drop whichever
   emotions it omitted. */
export function setPulseMapping(fromApi) {
  if (!fromApi || typeof fromApi !== "object") return;
  const covered = Object.keys(FALLBACK).every((k) => typeof fromApi[k] === "string");
  if (covered) mapping = fromApi;
}

export function pulseOf(emotion) {
  return mapping[emotion] ?? "indifference";
}

/* Nine shares in, five out. */
export function pulseShares(shares) {
  const out = Object.fromEntries(PULSE_ORDER.map((k) => [k, 0]));
  for (const [emotion, share] of Object.entries(shares ?? {})) {
    if (typeof share !== "number" || share <= 0) continue;
    out[pulseOf(emotion)] += share;
  }
  return out;
}

/* Which stored emotion's colour represents a group in the legend.
 *
 * The canvas paints each stroke in its own nine-way colour, so a group has
 * no single colour of its own. The legend uses the member the group is
 * named after where there is one, which is the colour that dominates it in
 * practice. */
const COLOUR_KEY = {
  excitement: "excitement",
  anxiety: "fear",
  disgust: "disgust",
  existential_threat: "existential_threat",
  indifference: "neutral",
};

export function pulseColourKey(pulseEmotion) {
  return COLOUR_KEY[pulseEmotion] ?? "neutral";
}
