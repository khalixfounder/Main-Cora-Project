import { useState, type FormEvent } from "react";
import { useAuth } from "../auth";
import { ErrorBox, Field } from "../components/ui";

export default function LoginPage() {
  const { login } = useAuth();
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
      <div className="login-art" />
      <div className="login-form">
        <form onSubmit={submit}>
          <img src="/logo-full.png" alt="Task Flow" className="login-logo" />
          <Field label="Email yoki telefon">
            <input className="input" autoFocus autoComplete="username" value={form.login}
              onChange={(e) => setForm({ ...form, login: e.target.value })} required />
          </Field>
          <Field label="Parol">
            <input className="input" type="password" autoComplete="current-password" value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })} required />
          </Field>
          <ErrorBox error={error} />
          <button className="btn primary" disabled={busy} style={{ padding: "10px 14px" }}>
            {busy ? "Kirilmoqda…" : "Kirish"}
          </button>
        </form>
      </div>
    </div>
  );
}
