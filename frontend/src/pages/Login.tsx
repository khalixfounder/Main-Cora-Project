import { useEffect, useRef, useState, type FormEvent } from "react";
import { GoogleButton } from "../components/google";
import { api } from "../api";
import { useAuth, type TwoFA } from "../auth";
import { ErrorBox, Field, Icon } from "../components/ui";
import { LangSwitch, useI18n } from "../i18n";
import { DEFAULT_COUNTRY, LoginInput, loginValue } from "../components/phone";
import type { Country } from "../countries";
import { strength } from "./Security";

export default function LoginPage() {
  const { login, loginGoogle, verifyCode } = useAuth();
  const [twofa, setTwofa] = useState<TwoFA | null>(null);
  const { t } = useI18n();
  const [form, setForm] = useState({ login: "", password: "" });
  const [country, setCountry] = useState(DEFAULT_COUNTRY);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [forgot, setForgot] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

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

  const google = async (credential: string) => {
    setBusy(true);
    setError(null);
    try {
      setTwofa(await loginGoogle(credential));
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
          <div className="row" style={{ gap: 8, marginTop: 18, flexWrap: "wrap", maxWidth: 520 }}>
            {["erp", "pos", "crm", "production", "distribution", "logistics", "stock", "hr"].map((k) => <span key={k} className="login-chip">{t(`login.chip.${k}`)}</span>)}
          </div>
        </div>
        <span className="small" style={{ color: "#7f95c4" }}>© {new Date().getFullYear()} Cora</span>
      </div>
      <div className="login-form">
        {twofa ? (
          <CodeStep title={t("2fa.title")} text={t("2fa.text", { hint: twofa.hint })} onBack={() => setTwofa(null)}
            onSubmit={(code) => verifyCode(twofa.challenge, code)}
            onResend={async () => {
              const r = await api.post<{ hint: string }>("/auth/login/2fa/resend", { challenge: twofa.challenge });
              return t("2fa.text", { hint: r.hint });
            }} />
        ) : forgot ? (
          <ForgotFlow initial={form.login} country={country}
            onBack={() => setForgot(false)}
            onDone={() => { setForgot(false); setForm({ ...form, password: "" }); setNotice(t("reset.done")); }} />
        ) : (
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
          <div className="forgot-row">
            <button type="button" className="link-btn" onClick={() => { setNotice(null); setError(null); setForgot(true); }}>
              {t("reset.link")}
            </button>
          </div>
          {notice && <div className="ok-box"><Icon name="check" size={15} /> {notice}</div>}
          <ErrorBox error={error} />
          <button className="btn primary" disabled={busy} style={{ padding: "10px 14px" }}>
            {busy ? t("login.busy") : t("login.submit")}
          </button>
          <GoogleButton onCredential={google} />
        </form>
        )}
      </div>
    </div>
  );
}

/** Six boxes for the code the Cora bot sent to the user's Telegram (sign-in or password reset). */
function CodeStep({ title, text, onSubmit, onResend, onBack, note }: {
  title: string; text: string; onSubmit: (code: string) => Promise<unknown>;
  onResend: () => Promise<string>; onBack: () => void; note?: string;
}) {
  const { t } = useI18n();
  const [digits, setDigits] = useState<string[]>(Array(6).fill(""));
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [wait, setWait] = useState(30);
  const [body, setBody] = useState(text);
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
      await onSubmit(code);
    } catch (err) {
      setError(err);
      setDigits(Array(6).fill(""));
      setTimeout(() => boxes.current[0]?.focus(), 0);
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
    boxes.current[Math.min(5, i + clean.length)]?.focus();
    if (next.every(Boolean)) submit(next.join(""));
  };
  const resend = async () => {
    try {
      setBody(await onResend());
      setWait(30);
      setError(null);
      setDigits(Array(6).fill(""));
    } catch (err) {
      setError(err);
    }
  };

  return (
    <form className="code-step" onSubmit={(e) => { e.preventDefault(); submit(digits.join("")); }}>
      <img src="/logo-full.png" alt="Cora" className="login-logo" />
      <div className="code-ico"><TgIcon /></div>
      <h2>{title}</h2>
      <p className="muted">{body}</p>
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
      {note && wait <= 0 && <div className="sec-note code-note"><Icon name="alert" size={13} /> {note}</div>}
    </form>
  );
}

const TgIcon = () => (
  <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M21 4 3 11l6 2 2 6 3-4 5 4 2-15zM9 13l8-6" /></svg>
);

/** Forgotten password: login → code from the Cora bot in Telegram → a new password. */
function ForgotFlow({ initial, country: c0, onBack, onDone }: {
  initial: string; country: Country; onBack: () => void; onDone: () => void;
}) {
  const { t } = useI18n();
  const [step, setStep] = useState<"login" | "code" | "password">("login");
  const [loginText, setLoginText] = useState(initial);
  const [country, setCountry] = useState(c0);
  const [challenge, setChallenge] = useState("");
  const [token, setToken] = useState<{ reset_token: string; password_min_length: number; name: string } | null>(null);
  const [pw, setPw] = useState({ next: "", again: "" });
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const ask = async () => {
    const r = await api.post<{ challenge: string }>("/auth/password/forgot", { login: loginValue(loginText, country) });
    setChallenge(r.challenge);
  };
  const go = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try { await fn(); } catch (err) { setError(err); } finally { setBusy(false); }
  };

  if (step === "code") {
    return (
      <CodeStep title={t("reset.codeTitle")} text={t("reset.codeText")} note={t("reset.noCode")} onBack={() => setStep("login")}
        onSubmit={async (code) => {
          const r = await api.post<{ reset_token: string; password_min_length: number; name: string }>(
            "/auth/password/forgot/verify", { challenge, code });
          setToken(r);
          setStep("password");
        }}
        onResend={async () => { await ask(); return t("reset.codeText"); }} />
    );
  }

  if (step === "password" && token) {
    const min = token.password_min_length || 10;
    const s = strength(pw.next, min);
    return (
      <form className="code-step" onSubmit={(e) => {
        e.preventDefault();
        if (pw.next !== pw.again) return setError(t("sec.pw.mismatch"));
        go(async () => {
          await api.post("/auth/password/reset", { challenge, reset_token: token.reset_token, new_password: pw.next });
          onDone();
        });
      }}>
        <img src="/logo-full.png" alt="Cora" className="login-logo" />
        <div className="code-ico ok"><Icon name="key" size={24} /></div>
        <h2>{t("reset.newTitle")}</h2>
        <p className="muted">{t("reset.newText", { name: token.name })}</p>
        <div className="reset-fields">
          <input className="input" type="password" autoComplete="new-password" autoFocus placeholder={t("sec.pw.new", { n: min })}
            value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} required minLength={min} />
          {pw.next && (
            <div className={`pw-meter s${s}`}>
              {[0, 1, 2, 3].map((i) => <span key={i} className={i < s ? "on" : ""} />)}
              <small>{t(`sec.pw.s${s}`)}</small>
            </div>
          )}
          <input className="input" type="password" autoComplete="new-password" placeholder={t("sec.pw.again")}
            value={pw.again} onChange={(e) => setPw({ ...pw, again: e.target.value })} required />
        </div>
        <ErrorBox error={error} />
        <div className="sec-note"><Icon name="info" size={13} /> {t("reset.note")}</div>
        <button className="btn primary" disabled={busy} style={{ padding: "10px 14px" }}>
          {busy ? t("login.busy") : t("reset.save")}
        </button>
      </form>
    );
  }

  return (
    <form className="code-step" onSubmit={(e) => { e.preventDefault(); go(async () => { await ask(); setStep("code"); }); }}>
      <img src="/logo-full.png" alt="Cora" className="login-logo" />
      <div className="code-ico"><TgIcon /></div>
      <h2>{t("reset.title")}</h2>
      <p className="muted">{t("reset.text")}</p>
      <div className="reset-fields">
        <LoginInput value={loginText} onChange={setLoginText} country={country} onCountry={setCountry} />
      </div>
      <ErrorBox error={error} />
      <button className="btn primary" disabled={busy || !loginText.trim()} style={{ padding: "10px 14px" }}>
        {busy ? t("login.busy") : t("reset.send")}
      </button>
      <div className="sec-note"><Icon name="info" size={13} /> {t("reset.noTg")}</div>
      <div className="code-links">
        <button type="button" className="link-btn" onClick={onBack}>← {t("reset.toLogin")}</button>
      </div>
    </form>
  );
}
