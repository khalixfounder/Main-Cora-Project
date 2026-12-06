import { useState, type CSSProperties } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { CustomerTable, InstallationForm } from "../components/installations";
import { Empty, ErrorBox, Icon, Spinner } from "../components/ui";
import { fmtMoneyMap, TZ } from "../format";
import { useApi } from "../hooks";
import { currentLang, useI18n } from "../i18n";
import type { Dashboard, Listing } from "../types";

function Stat({ label, value, hint, color, icon, to, money }: {
  label: string; value: string | number; hint?: string; color: string; icon: string; to?: string; money?: boolean;
}) {
  const navigate = useNavigate();
  return (
    <div className={`card stat${to ? " clickable" : ""}`} style={{ "--c": color } as CSSProperties}
      onClick={to ? () => navigate(to) : undefined}>
      <div className="ico-chip"><Icon name={icon} size={20} /></div>
      <div className="label">{label}</div>
      <div className={`value${money ? " money" : ""}`}>{value}</div>
      {hint && <div className="hint">{hint}</div>}
    </div>
  );
}

function ListCard({ title, listing, empty, to }: { title: string; listing: Listing; empty: string; to: string }) {
  const { t } = useI18n();
  return (
    <div className="card">
      <div className="card-head">
        <h2 className="grow">{title}</h2>
        <span className="pill">{listing.total}</span>
        {listing.total > listing.items.length && <Link to={to} className="small">{t("common.all")} →</Link>}
      </div>
      {listing.items.length ? <CustomerTable items={listing.items} /> : <Empty>{empty}</Empty>}
    </div>
  );
}

// Browsers rarely ship Uzbek and Tajik month names, so those two are spelled out here.
const NAMES: Record<string, { months: string[]; days: string[] }> = {
  uz: {
    months: ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"],
    days: ["yakshanba", "dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba"],
  },
  tg: {
    months: ["январ", "феврал", "март", "апрел", "май", "июн", "июл", "август", "сентябр", "октябр", "ноябр", "декабр"],
    days: ["якшанбе", "душанбе", "сешанбе", "чоршанбе", "панҷшанбе", "ҷумъа", "шанбе"],
  },
};

function today(): string {
  const lang = currentLang();
  const now = new Date();
  const own = NAMES[lang];
  if (own) {
    const parts = Object.fromEntries(
      new Intl.DateTimeFormat("en-US", { timeZone: TZ, day: "numeric", month: "numeric", weekday: "short" })
        .formatToParts(now).map((p) => [p.type, p.value]),
    );
    const wd = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].indexOf(parts.weekday);
    return `${own.days[wd]}, ${parts.day} ${own.months[Number(parts.month) - 1]}`;
  }
  return new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "ru-RU", { timeZone: TZ, weekday: "long", day: "numeric", month: "long" }).format(now);
}

export default function DashboardPage() {
  const { can, me } = useAuth();
  const { t } = useI18n();
  const { data, error, loading, reload } = useApi<Dashboard>("/reports/dashboard");
  const [adding, setAdding] = useState(false);
  const navigate = useNavigate();

  if (loading && !data) return <Spinner />;
  if (error) return <ErrorBox error={error} />;
  if (!data) return null;
  const s = data.by_status;

  return (
    <>
      <div className="hero">
        <div className="grow">
          <div className="date"><Icon name="calendar" size={14} /> {today()}</div>
          <h1>{t("dash.hello", { name: me?.user.full_name.split(" ")[0] })}</h1>
          <div className="sub">{t("dash.sub")}</div>
        </div>
        <div className="kpis">
          <div className="kpi"><div className="n">{data.total}</div><div className="l">{t("dash.total")}</div></div>
          {data.revenue_this_month && (
            <div className="kpi"><div className="n">{fmtMoneyMap(data.revenue_this_month)}</div><div className="l">{t("dash.revenue")}</div></div>
          )}
        </div>
        {can("customers.create") && (
          <button className="btn primary" onClick={() => setAdding(true)}>
            <Icon name="plus" size={16} /> {t("inst.new")}
          </button>
        )}
      </div>

      <div className="grid grid-4" style={{ marginBottom: 18 }}>
        <Stat label={t("dash.total")} value={data.total} icon="store" hint={t("dash.thisMonth", { n: data.installed_this_month })} color="#1d6fd1" to="/installations" />
        <Stat label={t("dash.trial")} value={s.trial ?? 0} icon="clock" hint={t("dash.trialHint", { n: data.trial_ending.total })} color="#0ea5e9" to="/installations?status=trial" />
        <Stat label={t("dash.active")} value={s.active ?? 0} icon="check" hint={t("dash.activeHint", { n: data.expiring.total })} color="#10b981" to="/installations?status=active" />
        <Stat label={t("dash.overdue")} value={s.overdue ?? 0} icon="alert" hint={t("dash.blocked", { n: s.blocked ?? 0 })} color="#f43f5e" to="/debtors" />
      </div>

      {(data.revenue_this_month || data.mrr) && (
        <div className="grid grid-3" style={{ marginBottom: 18 }}>
          {data.revenue_this_month && (
            <Stat money label={t("dash.revenue")} value={fmtMoneyMap(data.revenue_this_month)} icon="wallet" color="#14b8a6" to="/payments" />
          )}
          {data.mrr && (
            <Stat money label={t("dash.mrr")} value={fmtMoneyMap(data.mrr)} icon="trend" hint={t("dash.mrrHint")} color="#6366f1" to="/reports" />
          )}
          {data.pending_payments !== undefined && (
            <Stat label={t("dash.pending")} value={data.pending_payments} icon="card" color="#f59e0b" to="/payments?status=pending" />
          )}
        </div>
      )}

      <div className="stack">
        <ListCard title={t("dash.list.trial")} listing={data.trial_ending} empty={t("dash.list.trial.empty")} to="/installations?status=trial" />
        <ListCard title={t("dash.list.expiring")} listing={data.expiring} empty={t("dash.list.expiring.empty")} to="/installations?status=active" />
        <ListCard title={t("dash.list.overdue")} listing={data.overdue} empty={t("dash.list.overdue.empty")} to="/debtors" />
      </div>

      {adding && (
        <InstallationForm onClose={() => setAdding(false)} onSaved={(c) => { setAdding(false); reload(); navigate(`/installations/${c.id}`); }} />
      )}
    </>
  );
}
