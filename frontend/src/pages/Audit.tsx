import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Avatar } from "../components/installations";
import { Icon, Spinner } from "../components/ui";
import { auditLabel, fmtDateTime } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import type { AuditRow, Page } from "../types";

const LIMIT = 40;
type Row = AuditRow & { entity_name?: string | null };
type Summary = {
  total: number; today: number; people: number; sensitive: number;
  categories: Record<string, number>; days: { day: string; count: number }[]; top: { actor_id: number; count: number }[];
};

const CATS: { key: string; icon: string; color: string; prefixes: string[] }[] = [
  { key: "security", icon: "key", color: "#e5484d", prefixes: ["auth", "security", "access"] },
  { key: "leads", icon: "funnel", color: "#1d6fd1", prefixes: ["lead", "stage", "pipeline"] },
  { key: "customers", icon: "store", color: "#0ea5b7", prefixes: ["customer"] },
  { key: "payments", icon: "card", color: "#12a46b", prefixes: ["payment"] },
  { key: "tasks", icon: "check", color: "#7c5cff", prefixes: ["task"] },
  { key: "support", icon: "lifebuoy", color: "#f59e0b", prefixes: ["support", "chat"] },
  { key: "team", icon: "users", color: "#d946ef", prefixes: ["user", "role", "team"] },
  { key: "settings", icon: "gear", color: "#64748b", prefixes: ["setting", "tariff", "integration"] },
  { key: "export", icon: "download", color: "#0f766e", prefixes: ["export"] },
];
const catOf = (action: string) => CATS.find((c) => c.prefixes.includes(action.split(".")[0])) ?? CATS[7];
const SENSITIVE = ["payment.confirm", "payment.cancel", "role.", "user.roles", "user.password_reset", "user.create", "setting.",
  "integration.", "security.", "auth.password", "auth.2fa", "auth.reset", "export.", "access.denied", "customer.archive", "lead.delete", "lead.archive", "lead.bulk."];
const isSensitive = (a: string) => SENSITIVE.some((p) => (p.endsWith(".") ? a.startsWith(p) : a === p || a.startsWith(p)));
const PERIODS = [{ key: "1", days: 1 }, { key: "7", days: 7 }, { key: "30", days: 30 }, { key: "90", days: 90 }];
const LINK: Record<string, string> = { customers: "/installations/", leads: "/leads/", support_tickets: "/support/" };

const dayKey = (iso: string) => new Date(iso).toLocaleDateString("en-CA");
const sinceIso = (days: number) => {
  const d = new Date();
  d.setHours(0, 0, 0, 0);
  d.setDate(d.getDate() - (days - 1));
  return d.toISOString();
};

export default function AuditPage() {
  const { t } = useI18n();
  const { users, userName } = useAuth();
  const [period, setPeriod] = useState("7");
  const [actor, setActor] = useState("");
  const [cat, setCat] = useState("");
  const [onlyRisky, setOnlyRisky] = useState(false);
  const [hideLogins, setHideLogins] = useState(true);
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState<Row[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState<number | null>(null);

  const days = PERIODS.find((p) => p.key === period)!.days;
  const date_from = useMemo(() => sinceIso(days), [days]);
  const params = useMemo(() => ({
    date_from, actor_id: actor, category: cat, sensitive: onlyRisky ? "true" : "", hide_logins: hideLogins ? "true" : "", q: query,
  }), [date_from, actor, cat, onlyRisky, hideLogins, query]);
  const summary = useApi<Summary>("/audit/summary", { date_from, actor_id: actor });

  useEffect(() => { const id = setTimeout(() => setQuery(q), 300); return () => clearTimeout(id); }, [q]);

  const load = async (offset: number) => {
    setLoading(true);
    try {
      const page = await api.get<Page<Row>>("/audit", { ...params, limit: LIMIT, offset });
      setRows((r) => (offset ? [...r, ...page.items] : page.items));
      setTotal(page.total);
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => { setOpen(null); load(0); }, [params]); // eslint-disable-line react-hooks/exhaustive-deps

  const groups = useMemo(() => {
    const g: [string, Row[]][] = [];
    for (const r of rows) {
      const k = dayKey(r.created_at);
      if (!g.length || g[g.length - 1][0] !== k) g.push([k, []]);
      g[g.length - 1][1].push(r);
    }
    return g;
  }, [rows]);

  const exportCsv = async () => {
    const page = await api.get<Page<Row>>("/audit", { ...params, limit: 1000, offset: 0 });
    const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const lines = [[t("audit.time"), t("audit.actor"), t("audit.action"), "code", t("audit.object"), t("audit.change")].map(esc).join(",")];
    for (const r of page.items) {
      lines.push([fmtDateTime(r.created_at), r.actor_id ? userName(r.actor_id) : t("common.system"), auditLabel(r.action), r.action,
        r.entity_type ? `${t(`entity.${r.entity_type}`)} ${r.entity_name ?? "#" + r.entity_id}` : "",
        JSON.stringify({ before: r.before, after: r.after, meta: r.meta })].map(esc).join(","));
    }
    const blob = new Blob(["﻿" + lines.join("\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `cora-audit-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  const s = summary.data;
  return (
    <>
      <div className="page-head">
        <div className="grow"><h1>{t("nav.audit")}</h1></div>
        <button className="btn" onClick={exportCsv}><Icon name="download" size={15} /> CSV</button>
      </div>

      <div className="au-bar">
        <div className="au-periods">
          {PERIODS.map((p) => (
            <button key={p.key} className={period === p.key ? "on" : ""} onClick={() => setPeriod(p.key)}>{t(`audit.period.${p.key}`)}</button>
          ))}
        </div>
        <select className="input au-actor" value={actor} onChange={(e) => setActor(e.target.value)}>
          <option value="">{t("filter.allUsers")}</option>
          {users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
        </select>
      </div>

      <div className="au-stats">
        <Stat icon="list" tone="c-blue" label={t("audit.s.total")} value={s?.total} />
        <Stat icon="clock" tone="c-violet" label={t("audit.s.today")} value={s?.today} />
        <Stat icon="users" tone="c-green" label={t("audit.s.people")} value={s?.people} />
        <Stat icon="alert" tone="c-red" label={t("audit.s.sensitive")} value={s?.sensitive}
          onClick={() => setOnlyRisky(true)} active={onlyRisky} />
      </div>

      {s && <Activity summary={s} days={days} userName={userName} onPick={(id) => setActor(String(id))} />}

      <div className="card au-journal">
        <div className="au-filters">
          <div className="au-cats">
            <button className={!cat ? "on" : ""} onClick={() => setCat("")}>{t("audit.cat.all")} <em>{s?.total ?? ""}</em></button>
            {CATS.map((c) => (
              <button key={c.key} className={cat === c.key ? "on" : ""} style={{ ["--c" as string]: c.color }}
                onClick={() => setCat(cat === c.key ? "" : c.key)} disabled={!s?.categories[c.key] && cat !== c.key}>
                <Icon name={c.icon} size={13} /> {t(`audit.cat.${c.key}`)} <em>{s?.categories[c.key] ?? 0}</em>
              </button>
            ))}
          </div>
          <div className="au-tools">
            <div className="rl-search"><Icon name="search" size={15} /><input value={q} placeholder={t("audit.search")} onChange={(e) => setQ(e.target.value)} /></div>
            <label className={`au-check${onlyRisky ? " on" : ""}`}><input type="checkbox" checked={onlyRisky} onChange={(e) => setOnlyRisky(e.target.checked)} /> <Icon name="alert" size={13} /> {t("audit.onlyRisky")}</label>
            <label className={`au-check${hideLogins ? " on" : ""}`}><input type="checkbox" checked={hideLogins} onChange={(e) => setHideLogins(e.target.checked)} /> {t("audit.hideLogins")}</label>
          </div>
        </div>

        {loading && !rows.length ? <Spinner /> : rows.length === 0 ? (
          <div className="au-empty"><Icon name="list" size={28} /><b>{t("audit.empty")}</b><span>{t("audit.emptyHint")}</span></div>
        ) : (
          <div className="au-timeline">
            {groups.map(([day, list]) => (
              <section key={day}>
                <h3 className="au-day">{dayTitle(day, t)} <em>{list.length}</em></h3>
                {list.map((r) => (
                  <Entry key={r.id} r={r} open={open === r.id} onToggle={() => setOpen(open === r.id ? null : r.id)}
                    actor={r.actor_id ? userName(r.actor_id) : t("common.system")} />
                ))}
              </section>
            ))}
            {rows.length < total && (
              <button className="btn au-more" disabled={loading} onClick={() => load(rows.length)}>
                {loading ? t("common.loading") : t("audit.more", { n: total - rows.length })}
              </button>
            )}
          </div>
        )}
      </div>
    </>
  );
}

function Stat({ icon, tone, label, value, onClick, active }: { icon: string; tone: string; label: string; value?: number; onClick?: () => void; active?: boolean }) {
  return (
    <button type="button" className={`au-stat ${tone}${onClick ? " click" : ""}${active ? " on" : ""}`} onClick={onClick} disabled={!onClick}>
      <span className={`sec-ico ${tone}`}><Icon name={icon} size={17} /></span>
      <div><b>{value ?? "—"}</b><small>{label}</small></div>
    </button>
  );
}

function dayTitle(day: string, t: (k: string) => string) {
  const today = new Date().toLocaleDateString("en-CA");
  const y = new Date(); y.setDate(y.getDate() - 1);
  if (day === today) return t("audit.today");
  if (day === y.toLocaleDateString("en-CA")) return t("audit.yesterday");
  return new Date(day + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
}

/** Events per day (one series, so no legend) and the busiest people. */
function Activity({ summary, days, userName, onPick }: { summary: Summary; days: number; userName: (id: number) => string; onPick: (id: number) => void }) {
  const { t } = useI18n();
  const [hover, setHover] = useState<number | null>(null);
  const series = useMemo(() => {
    const map = new Map(summary.days.map((d) => [d.day, d.count]));
    const n = Math.max(days, 7);
    return Array.from({ length: n }, (_, i) => {
      const d = new Date(); d.setDate(d.getDate() - (n - 1 - i));
      const key = d.toLocaleDateString("en-CA");
      return { key, count: map.get(key) ?? 0, date: d };
    });
  }, [summary.days, days]);
  const max = Math.max(1, ...series.map((d) => d.count));
  const topMax = Math.max(1, ...summary.top.map((x) => x.count));
  const h = hover !== null ? series[hover] : null;
  return (
    <div className="au-activity">
      <div className="card au-chart">
        <div className="au-chart-head">
          <b>{t("audit.activity")}</b>
          <span className="muted small">{h ? `${h.date.toLocaleDateString(undefined, { day: "numeric", month: "short" })} · ${t("audit.events", { n: h.count })}` : t("audit.peak", { n: max })}</span>
        </div>
        <div className="au-bars" onMouseLeave={() => setHover(null)}>
          {series.map((d, i) => (
            <div key={d.key} className={`au-bar-col${hover === i ? " hover" : ""}`} onMouseEnter={() => setHover(i)}
              title={`${d.date.toLocaleDateString()} — ${d.count}`}>
              <span style={{ height: `${d.count ? Math.max(4, (d.count / max) * 100) : 0}%` }} />
            </div>
          ))}
        </div>
        <div className="au-axis">
          <span>{series[0].date.toLocaleDateString(undefined, { day: "numeric", month: "short" })}</span>
          <span>{t("audit.today")}</span>
        </div>
      </div>
      <div className="card au-top">
        <b>{t("audit.topPeople")}</b>
        {summary.top.length === 0 ? <span className="muted small">—</span> : summary.top.map((x) => (
          <button key={x.actor_id} className="au-top-row" onClick={() => onPick(x.actor_id)}>
            <Avatar name={userName(x.actor_id)} size={28} />
            <span className="au-top-main"><span>{userName(x.actor_id)}</span><i><em style={{ width: `${(x.count / topMax) * 100}%` }} /></i></span>
            <b>{x.count}</b>
          </button>
        ))}
      </div>
    </div>
  );
}

function fmtValue(v: unknown, t: (k: string) => string): string {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "boolean") return v ? t("audit.yes") : t("audit.no");
  if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}T/.test(v)) return fmtDateTime(v);
  if (Array.isArray(v) && v.every((x) => typeof x !== "object")) return v.map((x) => String(x).replace(/^(config|secret)\./, "")).join(", ") || "—";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

function fieldLabel(k: string, t: (k: string) => string) {
  for (const key of [`audit.f.${k}`, `f.${k}`]) { const v = t(key); if (v !== key) return v; }
  return k;
}

function Entry({ r, open, onToggle, actor }: { r: Row; open: boolean; onToggle: () => void; actor: string }) {
  const { t } = useI18n();
  const c = catOf(r.action);
  const risky = isSensitive(r.action);
  const before = r.before ?? {};
  const after = r.after ?? {};
  const changed = [...new Set([...Object.keys(before), ...Object.keys(after)])]
    .filter((k) => JSON.stringify(before[k]) !== JSON.stringify(after[k]));
  const meta = Object.entries(r.meta ?? {}).filter(([, v]) => v !== null && v !== "" && !(Array.isArray(v) && !v.length));
  const ip = typeof r.meta?.ip === "string" ? r.meta.ip : null;
  const device = typeof r.meta?.device === "string" ? r.meta.device : null;
  const hasMore = changed.length > 0 || meta.length > 0;
  const name = r.entity_name ?? (r.entity_id ? `#${r.entity_id}` : null);
  const link = r.entity_type && r.entity_id && LINK[r.entity_type] ? LINK[r.entity_type] + r.entity_id : null;

  return (
    <div className={`au-entry${open ? " open" : ""}${risky ? " risky" : ""}`} style={{ ["--c" as string]: c.color }}>
      <div className="au-row" onClick={hasMore ? onToggle : undefined} role={hasMore ? "button" : undefined}>
        <span className="au-ico"><Icon name={c.icon} size={15} /></span>
        <div className="au-main">
          <div className="au-line">
            <b>{actor}</b>
            <span className="au-act">{auditLabel(r.action)}</span>
            {r.entity_type && name && (
              link ? <Link className="au-obj" to={link} onClick={(e) => e.stopPropagation()}>{t(`entity.${r.entity_type}`)} · {name}</Link>
                : <span className="au-obj">{t(`entity.${r.entity_type}`)} · {name}</span>
            )}
            {risky && <em className="rl-risk"><Icon name="alert" size={10} /> {t("roles.risk")}</em>}
          </div>
          <div className="au-sub">
            <code>{r.action}</code>
            {changed.length > 0 && <span>{t("audit.nFields", { n: changed.length })}</span>}
            {device && <span><Icon name="globe" size={11} /> {device}</span>}
            {ip && <span>IP {ip}</span>}
          </div>
        </div>
        <span className="au-time">{new Date(r.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
        {hasMore && <span className="au-chev"><Icon name="chevron" size={14} /></span>}
      </div>
      {open && (
        <div className="au-detail">
          {changed.length > 0 && (
            <table className="au-diff">
              <thead><tr><th>{t("audit.field")}</th><th>{t("audit.before")}</th><th>{t("audit.after")}</th></tr></thead>
              <tbody>
                {changed.map((k) => (
                  <tr key={k}>
                    <td>{fieldLabel(k, t)}</td>
                    <td className="old">{fmtValue(before[k], t)}</td>
                    <td className="new">{fmtValue(after[k], t)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {meta.length > 0 && (
            <dl className="au-meta">
              {meta.map(([k, v]) => <div key={k}><dt>{fieldLabel(k, t)}</dt><dd>{fmtValue(v, t)}</dd></div>)}
            </dl>
          )}
          <div className="au-foot">{fmtDateTime(r.created_at)} · ID {r.id}</div>
        </div>
      )}
    </div>
  );
}
