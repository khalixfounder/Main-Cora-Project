import { useEffect, useMemo, useRef, useState } from "react";
import { COUNTRIES, countryName, countrySearchText, DEFAULT_COUNTRY, flag, joinPhone, splitPhone, type Country } from "../countries";
import { useI18n } from "../i18n";

/** Flag + dial code button that opens a searchable list of every country. */
export function CountryPicker({ value, onChange }: { value: Country; onChange: (c: Country) => void }) {
  const { lang, t } = useI18n();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  const search = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    setTimeout(() => search.current?.focus(), 0);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);

  const list = useMemo(() => {
    const rows = COUNTRIES.map((c) => ({ ...c, name: countryName(c.iso, lang), text: countrySearchText(c.iso) }));
    const [uz, tj, ...rest] = rows;
    const sorted = [uz, tj, ...rest.sort((a, b) => a.name.localeCompare(b.name, lang))];
    const s = q.trim().toLowerCase().replace(/^\+/, "");
    if (!s) return sorted;
    return sorted.filter((c) => (c.name.toLowerCase() + " " + c.text).replace(/[ʻ'’]/g, "").includes(s.replace(/[ʻ'’]/g, "")) || c.dial.slice(1).startsWith(s) || c.iso.toLowerCase() === s);
  }, [lang, q]);

  return (
    <div className="country-picker" ref={ref}>
      <button type="button" className="country-btn" onClick={() => setOpen((o) => !o)} title={countryName(value.iso, lang)}>
        <span className="flag">{flag(value.iso)}</span>
        <span>{value.dial}</span>
        <span className="caret">▾</span>
      </button>
      {open && (
        <div className="country-menu">
          <input ref={search} className="input" placeholder={t("phone.searchCountry")} value={q} onChange={(e) => setQ(e.target.value)} />
          <div className="country-list">
            {list.map((c, i) => (
              <button type="button" key={c.iso}
                className={`country-row${c.iso === value.iso ? " on" : ""}${i === 1 && !q ? " sep" : ""}`}
                onClick={() => { onChange(c); setOpen(false); setQ(""); }}>
                <span className="flag">{flag(c.iso)}</span>
                <span className="grow">{c.name}</span>
                <span className="muted">{c.dial}</span>
              </button>
            ))}
            {list.length === 0 && <div className="muted small" style={{ padding: 10 }}>{t("search.nothing")}</div>}
          </div>
        </div>
      )}
    </div>
  );
}

/** Phone field: `value` and `onChange` use the full number, e.g. "+998901234567". */
export function PhoneInput({ value, onChange, required, autoFocus }: {
  value: string; onChange: (v: string) => void; required?: boolean; autoFocus?: boolean;
}) {
  const [iso, setIso] = useState<string | undefined>();
  const parsed = splitPhone(value, iso);
  const [national, setNational] = useState(parsed.national);
  const country = parsed.country;

  // Follow outside changes (e.g. the form being reset or loaded).
  useEffect(() => {
    if (joinPhone(country, national) !== (value || "").replace(/[^\d+]/g, "")) setNational(splitPhone(value, iso).national);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);

  return (
    <div className="phone-input">
      <CountryPicker value={country} onChange={(c) => { setIso(c.iso); onChange(joinPhone(c, national)); }} />
      <input className="input" type="tel" inputMode="tel" autoFocus={autoFocus} required={required} value={national}
        placeholder={country.iso === "UZ" ? "90 123 45 67" : country.iso === "TJ" ? "90 123 4567" : ""}
        onChange={(e) => {
          const raw = e.target.value;
          // A pasted full number ("+992 …") picks its own country.
          if (raw.trim().startsWith("+")) {
            const p = splitPhone(raw);
            setIso(p.country.iso);
            setNational(p.national);
            onChange(joinPhone(p.country, p.national));
            return;
          }
          const clean = raw.replace(/[^\d\s-]/g, "");
          setNational(clean);
          onChange(joinPhone(country, clean));
        }} />
    </div>
  );
}

/** Login field: an email is sent as typed; digits are sent with the chosen country code. */
export function LoginInput({ value, onChange, country, onCountry }: {
  value: string; onChange: (v: string) => void; country: Country; onCountry: (c: Country) => void;
}) {
  const isEmail = /[a-zA-Z@]/.test(value);
  return (
    <div className="phone-input">
      {!isEmail && <CountryPicker value={country} onChange={onCountry} />}
      <input className="input" autoFocus autoComplete="username" value={value} onChange={(e) => onChange(e.target.value)} required />
    </div>
  );
}

/** What to send as `login`: email unchanged, otherwise "+<code><digits>". */
export function loginValue(value: string, country: Country): string {
  const v = value.trim();
  if (/[a-zA-Z@]/.test(v)) return v;
  if (v.startsWith("+")) return v.replace(/[^\d+]/g, "");
  return joinPhone(country, v) || v;
}

export { DEFAULT_COUNTRY };
