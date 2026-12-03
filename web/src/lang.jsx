/* The current language, and everything that follows from it.
 *
 * A context rather than props, because the strings are needed six levels
 * down inside Recharts tooltips, and threading `t` through every chart
 * component would mean touching each one again the next time a label moves.
 *
 * Switching language changes `dir` on <html> as well as the strings. That is
 * not cosmetic: without it the Arabic text renders left-to-right with the
 * punctuation in the wrong place, and the whole layout - sidebars, chart
 * axes, the hero overlay - stays mirrored the wrong way round.
 */
import React, { createContext, useContext, useEffect, useMemo, useState } from "react";
import { DEFAULT_LANG, LANGUAGES, makeLabels, makeT } from "./i18n.js";

const LangContext = createContext(null);
const STORAGE_KEY = "ai-mood:lang";

/* The language to open in.
 *
 * Order: what this viewer last chose, then what their browser asks for, then
 * English. The browser check is `startsWith("ar")` because the header can be
 * "ar", "ar-SA", "ar-EG" and so on, and an exact match would miss all of
 * them.
 */
export function initialLang() {
  if (typeof window === "undefined") return DEFAULT_LANG;
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved && LANGUAGES[saved]) return saved;
  } catch {
    // Private window or blocked storage: fall through to the browser.
  }
  const nav = window.navigator?.languages ?? [window.navigator?.language];
  for (const tag of nav) {
    if (typeof tag === "string" && tag.toLowerCase().startsWith("ar")) return "ar";
  }
  return DEFAULT_LANG;
}

export function LangProvider({ children }) {
  const [lang, setLang] = useState(initialLang);

  useEffect(() => {
    const meta = LANGUAGES[lang] ?? LANGUAGES[DEFAULT_LANG];
    // On <html>, not a wrapper div: `dir` has to be above everything,
    // including anything portalled outside the React root, and `lang` is
    // what makes a screen reader switch voice.
    document.documentElement.setAttribute("dir", meta.dir);
    document.documentElement.setAttribute("lang", meta.code);
    try {
      window.localStorage.setItem(STORAGE_KEY, lang);
    } catch {
      // Remembering the choice is a convenience, not a requirement.
    }
  }, [lang]);

  const value = useMemo(() => {
    const meta = LANGUAGES[lang] ?? LANGUAGES[DEFAULT_LANG];
    return {
      lang,
      setLang,
      dir: meta.dir,
      rtl: meta.dir === "rtl",
      other: meta.other,
      t: makeT(lang),
      label: makeLabels(lang),
    };
  }, [lang]);

  return <LangContext.Provider value={value}>{children}</LangContext.Provider>;
}

export function useLang() {
  const ctx = useContext(LangContext);
  if (!ctx) {
    // Server-side rendering and the panel checks render components outside
    // the provider. English is the right answer there, and throwing would
    // make a translation bug look like a crash.
    return {
      lang: DEFAULT_LANG,
      setLang: () => {},
      dir: "ltr",
      rtl: false,
      other: "ar",
      t: makeT(DEFAULT_LANG),
      label: makeLabels(DEFAULT_LANG),
    };
  }
  return ctx;
}

export function LangToggle() {
  const { t, other, setLang } = useLang();
  return (
    <button
      type="button"
      className="toggle lang-toggle"
      onClick={() => setLang(other)}
      // The label is the language being switched TO, written in that
      // language - the convention people actually recognise.
      lang={other}
    >
      {t("switchTo")}
    </button>
  );
}
