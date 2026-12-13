import { useState, type FormEvent } from "react";
import { confirmDialog } from "../components/dialogs";
import { TelegramLinkCard } from "../components/telegram";
import { api } from "../api";
import { useAuth } from "../auth";
import { Avatar } from "../components/installations";
import { ErrorBox, Icon, Modal, Spinner, useAction } from "../components/ui";
import { fmtDateTime } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";

type Sess = { id: string; device: string; user_agent: string | null; ip: string | null; created_at: string; last_seen_at: string;
  twofa: boolean; current: boolean; user?: { id: number; full_name: string; is_superadmin: boolean } };
type Attempt = { id: number; login: string; user_id: number | null; ip: string | null; device: string; success: boolean; reason: string | null; created_at: string };
type Mine = { twofa_enabled: boolean; twofa_policy: string; twofa_active: boolean; twofa_forced: boolean; tg_linked: boolean;
  password_changed_at: string | null; password_min_length: number; sessions: Sess[]; attempts: Attempt[] };
type Overview = {
  policy: { twofa_mode: string; lockout_attempts: number; lockout_minutes: number; password_min_length: number; session_idle_days: number; google_client_id: string };
  stats: { active_sessions: number; failed_24h: number; logins_24h: number; locked: number; users: number; twofa_users: number };
  sessions: Sess[]; attempts: Attempt[]; locked: { login: string; retry_after: number }[];
  admins_without_2fa: { id: number; full_name: string; tg_linked: boolean }[];
};

/** "5 daqiqa oldin", "2 soat oldin", else the date. */
function ago(iso: string, t: (k: string, v?: Record<string, string | number>) => string): string {
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60_000);
  if (m < 2) return t("sec.now");
  if (m < 60) return t("sec.minAgo", { n: m });
  if (m < 48 * 60) return t("sec.hAgo", { n: Math.round(m / 60) });
  return fmtDateTime(iso);
}

const deviceIcon = (d: string) => (/iPhone|Android|iPad/.test(d) ? "phone" : "globe");

export function strength(pw: string, min: number): number {
  let s = 0;
  if (pw.length >= min) s++;
  if (/[a-zа-я]/i.test(pw) && /\d/.test(pw)) s++;
  if (/[A-ZА-Я]/.test(pw) && /[a-zа-я]/.test(pw)) s++;
  if (/[^A-Za-z0-9А-Яа-я]/.test(pw) || pw.length >= min + 4) s++;
  return s;
}

function PasswordCard({ min, changed, onDone }: { min: number; changed: string | null; onDone: () => void }) {
  const { t } = useI18n();
  const { busy, run } = useAction();
  const [f, setF] = useState({ current: "", next: "", again: "" });
  const [err, setErr] = useState<string | null>(null);
  const s = strength(f.next, min);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (f.next !== f.again) return setErr(t("sec.pw.mismatch"));
    setErr(null);
    const r = await run(() => api.post<{ sessions_ended: number }>("/auth/password", { current_password: f.current, new_password: f.next }),
      t("sec.pw.changed"));
    if (r) { setF({ current: "", next: "", again: "" }); onDone(); }
  };
  return (
    <form className="card sec-card" onSubmit={submit}>
      <div className="sec-card-head">
        <span className="sec-ico c-violet"><Icon name="key" size={18} /></span>
        <div><h2>{t("sec.pw.title")}</h2><small>{changed ? t("sec.pw.last", { d: fmtDateTime(changed) }) : t("sec.pw.never")}</small></div>
      </div>
      <input className="input" type="password" autoComplete="current-password" placeholder={t("sec.pw.current")} value={f.current}
        onChange={(e) => setF({ ...f, current: e.target.value })} required />
      <input className="input" type="password" autoComplete="new-password" placeholder={t("sec.pw.new", { n: min })} value={f.next}
        onChange={(e) => setF({ ...f, next: e.target.value })} required minLength={min} />
      {f.next && (
        <div className={`pw-meter s${s}`}>
          {[0, 1, 2, 3].map((i) => <span key={i} className={i < s ? "on" : ""} />)}
          <small>{t(`sec.pw.s${s}`)}</small>
        </div>
      )}
      <input className="input" type="password" autoComplete="new-password" placeholder={t("sec.pw.again")} value={f.again}
        onChange={(e) => setF({ ...f, again: e.target.value })} required />
      {err && <ErrorBox error={err} />}
      <div className="sec-note"><Icon name="info" size={13} /> {t("sec.pw.note")}</div>
      <button className="btn primary" disabled={busy}>{t("sec.pw.submit")}</button>
    </form>
  );
}

function TwoFACard({ mine, onDone }: { mine: Mine; onDone: () => void }) {
  const { t } = useI18n();
  const { busy, run } = useAction();
  const [ask, setAsk] = useState<boolean | null>(null);
  const [pw, setPw] = useState("");
  const on = mine.twofa_active;
  const confirm = async () => {
    const r = await run(() => api.put("/auth/2fa", { enabled: ask, password: pw }), t("common.saved"));
    if (r) { setAsk(null); setPw(""); onDone(); }
  };
  return (
    <div className={`card sec-card twofa${on ? " on" : ""}`}>
      <div className="sec-card-head">
        <span className={`sec-ico ${on ? "c-green" : "c-amber"}`}><Icon name="send" size={18} /></span>
        <div><h2>{t("sec.2fa.title")}</h2><small>{t("sec.2fa.sub")}</small></div>
        <span className={`sec-pill ${on ? "ok" : "warn"}`}>{on ? t("ch.on") : t("ch.off")}</span>
      </div>
      <p className="sec-text">{on ? t("sec.2fa.onText") : t("sec.2fa.offText")}</p>
      {!mine.tg_linked && <div className="sec-warn"><Icon name="alert" size={14} /> {t("sec.2fa.noTg")}</div>}
      {!mine.tg_linked && <TelegramLinkCard onLinked={onDone} />}
      {mine.twofa_forced && <div className="sec-note"><Icon name="shield" size={13} /> {t("sec.2fa.forced")}</div>}
      {!mine.twofa_forced && mine.tg_linked && (
        <button className={`btn ${mine.twofa_enabled ? "" : "primary"}`} onClick={() => setAsk(!mine.twofa_enabled)}>
          {mine.twofa_enabled ? t("sec.2fa.turnOff") : t("sec.2fa.turnOn")}
        </button>
      )}
      {ask !== null && (
        <Modal title={ask ? t("sec.2fa.turnOn") : t("sec.2fa.turnOff")} onClose={() => setAsk(null)}
          footer={<><button className="btn" onClick={() => setAsk(null)}>{t("common.cancel")}</button>
            <button className="btn primary" disabled={busy || !pw} onClick={confirm}>{t("common.save")}</button></>}>
          <p className="muted" style={{ marginTop: 0 }}>{t("sec.2fa.confirm")}</p>
          <input className="input" type="password" autoFocus value={pw} onChange={(e) => setPw(e.target.value)} placeholder={t("login.password")}
            onKeyDown={(e) => e.key === "Enter" && pw && confirm()} />
        </Modal>
      )}
    </div>
  );
}

function SessionRow({ s, onEnd, showUser }: { s: Sess; onEnd?: () => void; showUser?: boolean }) {
  const { t } = useI18n();
  return (
    <div className={`sess-row${s.current ? " current" : ""}`}>
      {showUser && s.user ? <Avatar name={s.user.full_name} size={34} /> : <span className="sess-ico"><Icon name={deviceIcon(s.device)} size={17} /></span>}
      <div className="sess-main">
        <b>{showUser && s.user ? s.user.full_name : s.device}
          {s.current && <span className="sess-this">{t("sec.thisDevice")}</span>}
          {s.twofa && <span className="sess-2fa" title={t("sec.2fa.title")}><Icon name="shield" size={11} /> 2FA</span>}</b>
        <small>{showUser ? `${s.device} · ` : ""}{s.ip ?? "—"} · {t("sec.since", { d: fmtDateTime(s.created_at) })}</small>
      </div>
      <span className={`sess-seen${Date.now() - new Date(s.last_seen_at).getTime() < 10 * 60_000 ? " live" : ""}`}>{ago(s.last_seen_at, t)}</span>
      {onEnd && !s.current && <button className="btn ghost sm danger-text" onClick={onEnd}>{t("sec.end")}</button>}
    </div>
  );
}

const REASON_TONE: Record<string, string> = { ok: "ok", bad_password: "bad", "2fa_bad": "bad", locked: "bad", inactive: "bad", "2fa_sent": "info", unlock: "info", reset_sent: "info", reset_bad: "bad", reset: "ok" };

function Attempts({ items, showLogin }: { items: Attempt[]; showLogin?: boolean }) {
  const { t } = useI18n();
  if (!items.length) return <div className="muted small viz-empty">{t("sec.noAttempts")}</div>;
  return (
    <div className="att-list">
      {items.map((a) => (
        <div key={a.id} className={`att-row t-${REASON_TONE[a.reason ?? ""] ?? "info"}`}>
          <span className="att-dot" />
          <div className="att-main">
            <b>{t(`sec.r.${a.reason ?? "ok"}`)}</b>
            <small>{showLogin ? `${a.login} · ` : ""}{a.device} · {a.ip ?? "—"}</small>
          </div>
          <span className="att-time">{ago(a.created_at, t)}</span>
        </div>
      ))}
    </div>
  );
}

function PolicyCard({ p, onSaved }: { p: Overview["policy"]; onSaved: () => void }) {
  const { t } = useI18n();
  const { can } = useAuth();
  const { busy, run } = useAction();
  const [f, setF] = useState({ ...p });
  const editable = can("settings.manage");
  const save = async () => {
    const keys = Object.keys(f) as (keyof typeof f)[];
    const ok = await run(async () => {
      for (const k of keys) if (f[k] !== p[k]) await api.put(`/settings/${k}`, { value: f[k] });
      return true;
    }, t("common.saved"));
    if (ok) onSaved();
  };
  const num = (k: "lockout_attempts" | "lockout_minutes" | "password_min_length" | "session_idle_days", min: number, max: number) => (
    <label className="pol-num">
      <span>{t(`sec.p.${k}`)}</span>
      <input className="input" type="number" min={min} max={max} value={f[k]} disabled={!editable}
        onChange={(e) => setF({ ...f, [k]: Math.max(min, Math.min(max, Number(e.target.value) || min)) })} />
    </label>
  );
  return (
    <div className="card sec-card policy">
      <div className="sec-card-head">
        <span className="sec-ico c-blue"><Icon name="shield" size={18} /></span>
        <div><h2>{t("sec.policy")}</h2><small>{t("sec.policy.sub")}</small></div>
      </div>
      <div className="pol-2fa">
        <span>{t("sec.p.twofa_mode")}</span>
        <div className="seg">
          {["off", "admins", "all"].map((m) => (
            <button key={m} type="button" className={f.twofa_mode === m ? "on" : ""} disabled={!editable} onClick={() => setF({ ...f, twofa_mode: m })}>
              {t(`sec.mode.${m}`)}
            </button>
          ))}
        </div>
        <small>{t(`sec.mode.${f.twofa_mode}.hint`)}</small>
      </div>
      <div className="pol-grid">
        {num("lockout_attempts", 3, 20)}
        {num("lockout_minutes", 1, 1440)}
        {num("password_min_length", 8, 64)}
        {num("session_idle_days", 1, 365)}
      </div>
      <label className="field pol-google">
        <span>{t("sec.p.google_client_id")}</span>
        <input className="input" value={f.google_client_id} disabled={!editable} placeholder="1234567890-xxxx.apps.googleusercontent.com"
          onChange={(e) => setF({ ...f, google_client_id: e.target.value.trim() })} spellCheck={false} autoComplete="off" />
        <span className="hint">{t("sec.p.google_client_id.hint", { origin: window.location.origin })}</span>
      </label>
      {editable && <button className="btn primary" disabled={busy} onClick={save}>{t("common.save")}</button>}
    </div>
  );
}

function CompanySecurity() {
  const { t } = useI18n();
  const { run } = useAction();
  const ov = useApi<Overview>("/security/overview");
  if (!ov.data) return ov.loading ? <Spinner /> : <ErrorBox error={ov.error} />;
  const d = ov.data;
  const cover = d.stats.users ? Math.round((d.stats.twofa_users / d.stats.users) * 100) : 0;
  const end = async (sid: string) => { if (await run(async () => { await api.del(`/security/sessions/${sid}`); return true; }, t("sec.ended"))) ov.reload(); };
  const unlock = async (login: string) => { if (await run(() => api.post("/security/unlock", { login }), t("sec.unlocked"))) ov.reload(); };
  return (
    <>
      <div className="sec-section-title"><Icon name="shield" size={16} /> {t("sec.company")}</div>
      <div className="sec-stats">
        <div className="sec-stat c-blue"><small>{t("sec.s.sessions")}</small><b>{d.stats.active_sessions}</b></div>
        <div className="sec-stat c-green"><small>{t("sec.s.logins")}</small><b>{d.stats.logins_24h}</b></div>
        <div className={`sec-stat ${d.stats.failed_24h ? "c-red" : "c-gray"}`}><small>{t("sec.s.failed")}</small><b>{d.stats.failed_24h}</b></div>
        <div className={`sec-stat ${d.stats.locked ? "c-red" : "c-gray"}`}><small>{t("sec.s.locked")}</small><b>{d.stats.locked}</b></div>
        <div className="sec-stat c-violet"><small>{t("sec.s.cover")}</small><b>{cover}%</b>
          <span className="sec-bar"><span style={{ width: `${cover}%` }} /></span><em>{d.stats.twofa_users} / {d.stats.users}</em></div>
      </div>

      {(d.admins_without_2fa.length > 0 || d.locked.length > 0) && (
        <div className="sec-alerts">
          {d.admins_without_2fa.length > 0 && (
            <div className="sec-alert warn">
              <Icon name="alert" size={16} />
              <div><b>{t("sec.a.no2fa", { n: d.admins_without_2fa.length })}</b>
                <small>{d.admins_without_2fa.map((a) => `${a.full_name}${a.tg_linked ? "" : ` (${t("sec.a.noTg")})`}`).join(", ")}</small></div>
            </div>
          )}
          {d.locked.map((l) => (
            <div key={l.login} className="sec-alert bad">
              <Icon name="alert" size={16} />
              <div><b>{t("sec.a.locked", { login: l.login })}</b><small>{t("sec.a.lockedFor", { n: Math.ceil(l.retry_after / 60) })}</small></div>
              <button className="btn sm" onClick={() => unlock(l.login)}>{t("sec.unlock")}</button>
            </div>
          ))}
        </div>
      )}

      <div className="sec-grid">
        <PolicyCard p={d.policy} onSaved={ov.reload} />
        <div className="card sec-card">
          <div className="sec-card-head">
            <span className="sec-ico c-green"><Icon name="users" size={18} /></span>
            <div><h2>{t("sec.allSessions")}</h2><small>{t("sec.allSessions.sub")}</small></div>
          </div>
          <div className="sess-list">
            {d.sessions.map((s) => <SessionRow key={s.id} s={s} showUser onEnd={() => end(s.id)} />)}
          </div>
        </div>
      </div>
      <div className="card sec-card">
        <div className="sec-card-head">
          <span className="sec-ico c-gray"><Icon name="list" size={18} /></span>
          <div><h2>{t("sec.attempts")}</h2><small>{t("sec.attempts.sub")}</small></div>
        </div>
        <Attempts items={d.attempts} showLogin />
      </div>
    </>
  );
}

export default function SecurityPage() {
  const { t } = useI18n();
  const { can } = useAuth();
  const { run } = useAction();
  const mine = useApi<Mine>("/auth/security");
  const m = mine.data;
  const endOne = async (sid: string) => { if (await run(async () => { await api.del(`/auth/sessions/${sid}`); return true; }, t("sec.ended"))) mine.reload(); };
  const endOthers = async () => {
    if (!(await confirmDialog(t("sec.endOthers.confirm"), { danger: true }))) return;
    if (await run(() => api.post("/auth/sessions/end-others"), t("sec.ended"))) mine.reload();
  };

  const score = m ? (m.twofa_active ? 40 : 0) + (m.tg_linked ? 15 : 0)
    + (m.password_changed_at && Date.now() - new Date(m.password_changed_at).getTime() < 180 * 864e5 ? 25 : 0)
    + (m.sessions.length <= 3 ? 20 : 10) : 0;
  const level = score >= 80 ? "high" : score >= 50 ? "mid" : "low";

  return (
    <>
      <div className="page-head"><div className="grow"><h1>{t("nav.security")}</h1></div></div>
      {!m ? <Spinner /> : (
        <>
          <div className={`sec-hero l-${level}`}>
            <div className="sec-ring" style={{ ["--p" as string]: `${score}%` }}><b>{score}</b><small>/100</small></div>
            <div className="sec-hero-text">
              <small>{t("sec.score")}</small>
              <h2>{t(`sec.level.${level}`)}</h2>
              <ul>
                <li className={m.twofa_active ? "ok" : ""}><Icon name={m.twofa_active ? "check" : "alert"} size={13} /> {t("sec.tip.2fa")}</li>
                <li className={m.password_changed_at ? "ok" : ""}><Icon name={m.password_changed_at ? "check" : "alert"} size={13} /> {t("sec.tip.pw")}</li>
                <li className={m.sessions.length <= 3 ? "ok" : ""}><Icon name={m.sessions.length <= 3 ? "check" : "alert"} size={13} /> {t("sec.tip.devices", { n: m.sessions.length })}</li>
              </ul>
            </div>
          </div>

          <div className="sec-grid">
            <div className="card sec-card">
              <div className="sec-card-head">
                <span className="sec-ico c-blue"><Icon name="globe" size={18} /></span>
                <div><h2>{t("sec.devices")}</h2><small>{t("sec.devices.sub")}</small></div>
                {m.sessions.length > 1 && <button className="btn sm danger-text" onClick={endOthers}>{t("sec.endOthers")}</button>}
              </div>
              <div className="sess-list">
                {m.sessions.map((s) => <SessionRow key={s.id} s={s} onEnd={() => endOne(s.id)} />)}
                {!m.sessions.length && <div className="muted small viz-empty">{t("sec.noSessions")}</div>}
              </div>
            </div>
            <TwoFACard mine={m} onDone={mine.reload} />
            <PasswordCard min={m.password_min_length} changed={m.password_changed_at} onDone={mine.reload} />
            <div className="card sec-card">
              <div className="sec-card-head">
                <span className="sec-ico c-gray"><Icon name="clock" size={18} /></span>
                <div><h2>{t("sec.myLogins")}</h2><small>{t("sec.myLogins.sub")}</small></div>
              </div>
              <Attempts items={m.attempts} />
            </div>
          </div>
          {can("users.manage") && <CompanySecurity />}
        </>
      )}
    </>
  );
}
