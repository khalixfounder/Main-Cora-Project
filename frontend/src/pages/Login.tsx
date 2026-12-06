import { useState, type FormEvent } from "react";
import { useAuth } from "../auth";
import { ErrorBox, Field } from "../components/ui";
import { LangSwitch, useI18n } from "../i18n";

export default function LoginPage() {
  const { login } = useAuth();
  const { t } = useI18n();
  const [form, setForm] = useState({ login: "", password: "" });
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(form.login.trim(), form.password);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-page">
      <div className="login-art">
        <div className="row" style={{ gap: 12 }}>
          <img src="/logo-mark.png" alt="" style={{ width: 46 }} />
          <b style={{ fontSize: 22, letterSpacing: "0.06em" }}>CORA</b>
        </div>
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
            <input className="input" autoFocus autoComplete="username" value={form.login}
              onChange={(e) => setForm({ ...form, login: e.target.value })} required />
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
