import { useState, type FormEvent } from "react";
import { useAuth } from "../auth";
import { ErrorBox, Field } from "../components/ui";
import { LangSwitch, useI18n } from "../i18n";
import { DEFAULT_COUNTRY, LoginInput, loginValue } from "../components/phone";

export default function LoginPage() {
  const { login } = useAuth();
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
      await login(loginValue(form.login, country), form.password);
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
      </div>
    </div>
  );
}
