import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "../api";
import { useAuth, type TwoFA } from "../auth";
import { ErrorBox, Field } from "../components/ui";
import { LangSwitch, useI18n } from "../i18n";
import { DEFAULT_COUNTRY, LoginInput, loginValue } from "../components/phone";

export default function LoginPage() {
  const { login, verifyCode } = useAuth();
  const [twofa, setTwofa] = useState<TwoFA | null>(null);
  const { t } = useI18n();
  const [form, setForm] = useState({ login: "", password: "" });
  const [country, setCountry] = useState(DEFAULT_COUNTRY);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setTwofa(await login(loginValue(form.login, country), form.password));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-page">
      <div className="login-art">
        <img src="/logo-full-light.png" alt="CORA" style={{ width: 170 }} />
        <div>
          <h2>{t("login.headline")}</h2>
          <p>{t("login.text")}</p>
          <div className="row" style={{ gap: 8, marginTop: 18 }}>
            {["BITO ERP", "BITO POS", "BiOne"].map((p) => <span key={p} className="login-chip">{p}</span>)}
          </div>
        </div>
        <span className="small" style={{ color: "#7f95c4" }}>© {new Date().getFullYear()} Cora</span>
      </div>
      <div className="login-form">
        {twofa ? <CodeStep twofa={twofa} onBack={() => setTwofa(null)} verify={verifyCode} /> : (
        <form onSubmit={submit}>
          <div style={{ display: "flex", justifyContent: "flex-end" }}><LangSwitch /></div>
          <img src="/logo-full.png" alt="Cora" className="login-logo" />
          <Field label={t("login.login")}>
            <LoginInput value={form.login} onChange={(v) => setForm({ ...form, login: v })} country={country} onCountry={setCountry} />
          </Field>
          <Field label={t("login.password")}>
            <input className="input" type="password" autoComplete="current-password" value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })} required />
          </Field>
          <ErrorBox error={error} />
          <button className="btn primary" disabled={busy} style={{ padding: "10px 14px" }}>
            {busy ? t("login.busy") : t("login.submit")}
          </button>
        </form>
        )}
      </div>
    </div>
  );
}

/** Second step: the 6-digit code the Cora bot sent to the user's Telegram. */
function CodeStep({ twofa, onBack, verify }: { twofa: TwoFA; onBack: () => void; verify: (c: string, code: string) => Promise<void> }) {
  const { t } = useI18n();
  const [digits, setDigits] = useState<string[]>(Array(6).fill(""));
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [wait, setWait] = useState(30);
  const [hint, setHint] = useState(twofa.hint);
  const boxes = useRef<(HTMLInputElement | null)[]>([]);

  useEffect(() => { boxes.current[0]?.focus(); }, []);
  useEffect(() => {
    if (wait <= 0) return;
    const id = setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(id);
  }, [wait]);

  const submit = async (code: string) => {
    if (code.length !== 6 || busy) return;
    setBusy(true);
    setError(null);
    try {
      await verify(twofa.challenge, code);
    } catch (err) {
      setError(err);
      setDigits(Array(6).fill(""));
      boxes.current[0]?.focus();
    } finally {
      setBusy(false);
    }
  };
  const put = (i: number, value: string) => {
    const clean = value.replace(/\D/g, "");
    if (!clean) { setDigits((d) => d.map((x, j) => (j === i ? "" : x))); return; }
    const next = [...digits];
    for (let k = 0; k < clean.length && i + k < 6; k++) next[i + k] = clean[k];
    setDigits(next);
    const pos = Math.min(5, i + clean.length);
    boxes.current[pos]?.focus();
    if (next.every(Boolean)) submit(next.join(""));
  };
  const resend = async () => {
    try {
      const r = await api.post<{ hint: string }>("/auth/login/2fa/resend", { challenge: twofa.challenge });
      setHint(r.hint);
      setWait(30);
      setError(null);
    } catch (err) {
      setError(err);
    }
  };

  return (
    <form className="code-step" onSubmit={(e) => { e.preventDefault(); submit(digits.join("")); }}>
      <img src="/logo-full.png" alt="Cora" className="login-logo" />
      <div className="code-ico">
        <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M21 4 3 11l6 2 2 6 3-4 5 4 2-15zM9 13l8-6" /></svg>
      </div>
      <h2>{t("2fa.title")}</h2>
      <p className="muted">{t("2fa.text", { hint })}</p>
      <div className="code-boxes">
        {digits.map((d, i) => (
          <input key={i} ref={(el) => { boxes.current[i] = el; }} className="code-box" inputMode="numeric" autoComplete={i === 0 ? "one-time-code" : "off"}
            maxLength={i === 0 ? 6 : 1} value={d} disabled={busy} aria-label={`${i + 1}`}
            onChange={(e) => put(i, e.target.value)}
            onKeyDown={(e) => { if (e.key === "Backspace" && !d && i > 0) boxes.current[i - 1]?.focus(); }}
            onPaste={(e) => { e.preventDefault(); put(0, e.clipboardData.getData("text")); }} />
        ))}
      </div>
      <ErrorBox error={error} />
      <button className="btn primary" disabled={busy || digits.some((d) => !d)} style={{ padding: "10px 14px" }}>
        {busy ? t("login.busy") : t("2fa.confirm")}
      </button>
      <div className="code-links">
        <button type="button" className="link-btn" onClick={onBack}>← {t("2fa.back")}</button>
        <button type="button" className="link-btn" onClick={resend} disabled={wait > 0}>
          {wait > 0 ? t("2fa.resendIn", { n: wait }) : t("2fa.resend")}
        </button>
      </div>
    </form>
  );
}
