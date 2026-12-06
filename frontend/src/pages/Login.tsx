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
      <div className="login-art">
        <div className="row" style={{ gap: 12 }}>
          <img src="/logo-mark.png" alt="" style={{ width: 44, background: "#fff", borderRadius: 12, padding: 5 }} />
          <b style={{ fontSize: 20 }}>Task Flow</b>
        </div>
        <div>
          <h2>Ustanovkalar, obunalar va sotuv bitta joyda</h2>
          <p>
            Har bir yangi ustanovkani kiriting: 14 kunlik sinov muddati avtomatik boshlanadi, keyin 1, 3, 6, 9
            yoki 12 oylik obuna to'lovlari va muddatlari nazorat qilinadi.
          </p>
        </div>
        <span className="small" style={{ color: "#6b7fb0" }}>© {new Date().getFullYear()} Task Flow</span>
      </div>
      <div className="login-form">
        <form onSubmit={submit}>
          <img src="/logo-full.png" alt="Task Flow" style={{ width: 240, margin: "0 auto 10px" }} />
          <h1 style={{ textAlign: "center" }}>Tizimga kirish</h1>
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
