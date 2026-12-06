import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { DICTS } from "./locales";

export type Lang = "uz" | "tg" | "ru" | "en";

export const LANGS: { code: Lang; label: string; short: string }[] = [
  { code: "uz", label: "O'zbekcha", short: "UZ" },
  { code: "tg", label: "Тоҷикӣ", short: "TJ" },
  { code: "ru", label: "Русский", short: "RU" },
  { code: "en", label: "English", short: "EN" },
];

const STORAGE = "cora.lang";

function initialLang(): Lang {
  const saved = localStorage.getItem(STORAGE) as Lang | null;
  if (saved && saved in DICTS) return saved;
  const nav = navigator.language.slice(0, 2);
  if (nav === "tg" || nav === "ru" || nav === "en" || nav === "uz") return nav;
  return "ru";
}

let lang: Lang = initialLang();

export function currentLang(): Lang {
  return lang;
}

/** Translate `key`; `{name}` placeholders are filled from `params`. Missing keys fall back to Russian, then the key. */
export function t(key: string, params?: Record<string, string | number | null | undefined>): string {
  let text = DICTS[lang][key] ?? DICTS.ru[key] ?? key;
  if (params) {
    for (const [k, v] of Object.entries(params)) text = text.split(`{${k}}`).join(v == null ? "" : String(v));
  }
  return text;
}

type I18nState = { lang: Lang; setLang: (l: Lang) => void; t: typeof t };
const I18nContext = createContext<I18nState | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [value, setValue] = useState<Lang>(lang);
  const setLang = useCallback((l: Lang) => {
    lang = l;
    localStorage.setItem(STORAGE, l);
    document.documentElement.lang = l;
    setValue(l);
  }, []);
  // A new `t` identity per language makes every consumer re-render on change.
  const state = useMemo<I18nState>(() => ({ lang: value, setLang, t: (k, p) => t(k, p) }), [value, setLang]);
  return <I18nContext.Provider value={state}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nState {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error("useI18n outside I18nProvider");
  return ctx;
}

export function LangSwitch({ dark }: { dark?: boolean }) {
  const { lang: current, setLang } = useI18n();
  return (
    <div className={`lang-switch${dark ? " dark" : ""}`} role="group" aria-label="Language">
      {LANGS.map((l) => (
        <button key={l.code} type="button" title={l.label} className={l.code === current ? "on" : ""} onClick={() => setLang(l.code)}>
          {l.short}
        </button>
      ))}
    </div>
  );
}

/** The same choice in one small pill, for phones where four buttons don't fit. */
export function LangSelect() {
  const { lang: current, setLang } = useI18n();
  return (
    <label className="lang-compact" title="Language">
      <span>{LANGS.find((l) => l.code === current)?.short}</span>
      <select value={current} onChange={(e) => setLang(e.target.value as typeof current)} aria-label="Language">
        {LANGS.map((l) => <option key={l.code} value={l.code}>{l.short} · {l.label}</option>)}
      </select>
    </label>
  );
}
