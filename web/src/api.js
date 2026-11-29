// Thin API client. In dev, Vite proxies /api to the FastAPI server; in
// production VITE_API_BASE points at the deployed API.
const BASE = import.meta.env.VITE_API_BASE ?? "";

export async function get(path, params = {}) {
  const url = new URL(`${BASE}${path}`, window.location.origin);
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, v);
  }
  const resp = await fetch(url, { headers: { Accept: "application/json" } });
  if (!resp.ok) {
    let detail = `${resp.status} ${resp.statusText}`;
    try {
      const body = await resp.json();
      if (body?.detail) detail = body.detail;
    } catch {
      // Non-JSON error body; the status line is all we have.
    }
    throw new Error(detail);
  }
  return resp.json();
}

export const EMOTION_LABELS = {
  fear: "Fear",
  excitement: "Excitement",
  neutral: "Neutral",
  anger: "Anger",
  trust: "Trust",
  resignation: "Resignation",
  humor: "Humor",
};

export const STANCE_LABELS = {
  using: "Using it",
  avoiding: "Avoiding it",
  forced: "Forced to use it",
  observing: "Just watching",
};

export const TOPIC_LABELS = {
  jobs: "Jobs",
  money: "Money",
  creativity: "Creativity",
  education: "Education",
  relationships: "Relationships",
  safety_si: "Safety / superintelligence",
  privacy: "Privacy",
  productivity: "Productivity",
  other: "Other",
};

// Read the emotion colour from the CSS custom properties, so light and dark
// mode are driven by one source of truth (styles.css) rather than duplicated
// in JS. Recharts needs concrete values, not var() references.
export function emotionColor(emotion) {
  if (typeof window === "undefined") return "#888888";
  const value = getComputedStyle(document.documentElement)
    .getPropertyValue(`--e-${emotion}`)
    .trim();
  return value || "#888888";
}

export function pct(share) {
  return `${Math.round((share ?? 0) * 100)}%`;
}
