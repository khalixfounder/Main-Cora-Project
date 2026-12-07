import { useEffect, useMemo, useRef, useState } from "react";
import { COUNTRIES, countryName, countrySearchText, DEFAULT_COUNTRY, flag, joinPhone, splitPhone, type Country } from "../countries";
import { createPortal } from "react-dom";
import qrcode from "qrcode-generator";
import { useI18n } from "../i18n";
import { Icon, Modal, useToast } from "./ui";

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


/** A number as a dialable link: "tel:+992901234567". */
export const telHref = (phone: string) => `tel:${phone.replace(/[^\d+]/g, "")}`;
/** WhatsApp chat with the number (digits only, with the country code). */
export const waHref = (phone: string) => `https://wa.me/${phone.replace(/\D/g, "")}`;

function WhatsAppIcon({ size = 16 }: { size?: number }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden>
      <path d="M12 2.2a9.8 9.8 0 0 0-8.4 14.8L2.2 21.8l4.9-1.3A9.8 9.8 0 1 0 12 2.2z" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" />
      <path d="M8.7 7.3c.2-.4.5-.4.8-.4h.6c.2 0 .4.1.5.4l.8 1.9c.1.2.1.4 0 .6l-.5.7c-.1.2-.1.4 0 .6.6 1 1.3 1.7 2.3 2.3.2.1.4.1.6 0l.7-.6c.2-.1.4-.2.6-.1l1.9.9c.2.1.4.3.4.5 0 .6-.3 1.4-1 1.8-.7.4-1.9.5-3.7-.3-2.2-1-3.8-3.1-4.1-3.7-.3-.5-.9-1.7-.9-2.8 0-1 .5-1.5.7-1.8z" fill="currentColor" />
    </svg>
  );
}

/**
 * Call and WhatsApp buttons for a phone number: the call opens the phone app,
 * WhatsApp opens a chat with that number. Clicks never reach the row behind them.
 */
export function PhoneActions({ phone, sm }: { phone: string | null | undefined; sm?: boolean }) {
  const { t } = useI18n();
  const [dial, setDial] = useState(false);
  if (!phone || phone.replace(/\D/g, "").length < 5) return null;
  const stop = (e: { stopPropagation: () => void }) => e.stopPropagation();
  // A phone dials straight away; a computer usually has no phone app, so it shows the number and a QR to scan.
  const call = (e: { preventDefault: () => void }) => {
    if (onComputer()) { e.preventDefault(); setDial(true); }
  };
  return (
    <span className={`phone-acts${sm ? " sm" : ""}`} onClick={stop} onMouseDown={stop}>
      {dial && <CallDialog phone={phone} onClose={() => setDial(false)} />}
      <a className="pa call" href={telHref(phone)} onClick={call} title={`${t("phone.call")}: ${phone}`} aria-label={t("phone.call")}>
        <Icon name="phone" size={sm ? 13 : 15} />
      </a>
      <a className="pa wa" href={waHref(phone)} target="_blank" rel="noreferrer" title={`${t("phone.whatsapp")}: ${phone}`} aria-label={t("phone.whatsapp")}>
        <WhatsAppIcon size={sm ? 14 : 16} />
      </a>
    </span>
  );
}

/** A mouse and no touch screen: a computer, where tel: links usually lead nowhere. */
function onComputer(): boolean {
  return window.matchMedia("(hover: hover) and (pointer: fine)").matches && !("ontouchstart" in window);
}

/** Calling from a computer: the number to read or copy, and a QR the phone camera turns into a call. */
function CallDialog({ phone, onClose }: { phone: string; onClose: () => void }) {
  const { t } = useI18n();
  const toast = useToast();
  const href = telHref(phone);
  const svg = useMemo(() => {
    const qr = qrcode(0, "M");
    qr.addData(href);
    qr.make();
    return qr.createSvgTag({ cellSize: 5, margin: 2, scalable: true });
  }, [href]);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(phone.replace(/[^\d+]/g, ""));
      toast(t("phone.copied"));
    } catch {
      toast(phone);
    }
  };
  return createPortal(
    <div onClick={(e) => e.stopPropagation()} onMouseDown={(e) => e.stopPropagation()}>
      <Modal title={t("phone.call")} onClose={onClose} footer={<>
        <a className="btn" href={href} onClick={onClose}><Icon name="phone" size={15} /> {t("phone.fromComputer")}</a>
        <button className="btn primary" onClick={copy}>{t("phone.copy")}</button>
      </>}>
        <div className="call-dialog">
          <a className="call-number" href={href}>{phone}</a>
          <div className="call-qr" dangerouslySetInnerHTML={{ __html: svg }} />
          <p className="muted small">{t("phone.scanHint")}</p>
        </div>
      </Modal>
    </div>,
    document.body,
  );
}

/** The number itself (tap to call) followed by the call and WhatsApp buttons. */
export function PhoneLine({ phone, sm }: { phone: string | null | undefined; sm?: boolean }) {
  if (!phone) return <span className="muted">—</span>;
  return (
    <span className="phone-line" onClick={(e) => e.stopPropagation()}>
      <a href={telHref(phone)} className="phone-num">{phone}</a>
      <PhoneActions phone={phone} sm={sm} />
    </span>
  );
}
