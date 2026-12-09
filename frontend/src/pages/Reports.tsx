import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { ErrorBox, Spinner } from "../components/ui";
import { fmtMoney, fmtMoneyMap, regionLabel, sourceLabel } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import type { SubStatus } from "../types";

type SubReport = {
  month: string;
  revenue: Record<string, string>;
  payments_count: number;
  bonus_months?: number;
  bonus_payments?: number;
  expenses?: Record<string, string>;
  profit?: Record<string, string>;
  mrr: Record<string, string>;
  expected_payments: Record<string, string>;
  overdue_amount: Record<string, string>;
  customers_by_status: Record<string, number>;
  new_customers: number;
  churned_customers: number;
};

type LeadReport = {
  total: number;
  by_status: Record<string, number>;
  by_source: Record<string, number>;
  by_region: Record<string, number>;
  conversion_rate: number;
  by_responsible: { user_id: number; total: number; won: number }[];
};

function currentMonth(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

function Bars({ data, label }: { data: Record<string, number>; label?: (k: string) => string }) {
  const { t } = useI18n();
  const entries = Object.entries(data).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...entries.map(([, v]) => v));
  if (!entries.length) return <div className="muted">{t("common.noData")}</div>;
  return (
    <div className="stack" style={{ gap: 8 }}>
      {entries.map(([k, v]) => (
        <div key={k}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span>{k ? (label ? label(k) : k) : t("common.notSet")}</span>
            <b className="mono">{v}</b>
          </div>
          <div style={{ height: 6, background: "var(--bg)", borderRadius: 6, marginTop: 4 }}>
            <div style={{ width: `${(v / max) * 100}%`, height: "100%", background: "var(--accent)", borderRadius: 6 }} />
          </div>
        </div>
      ))}
    </div>
  );
}

export default function ReportsPage() {
  const { userName } = useAuth();
  const { t } = useI18n();
  const [month, setMonth] = useState(currentMonth());
  const subs = useApi<SubReport>("/reports/subscriptions", { month });
  const navigate = useNavigate();
  const [from, to] = (() => {
    const [y, m] = month.split("-").map(Number);
    const next = m === 12 ? `${y + 1}-01` : `${y}-${String(m + 1).padStart(2, "0")}`;
    return [`${month}-01T00:00:00+05:00`, `${next}-01T00:00:00+05:00`];
  })();
  const leads = useApi<LeadReport>("/reports/leads", { date_from: from, date_to: to });

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>{t("nav.reports")}</h1>
        </div>
        <input className="input" type="month" style={{ width: "auto" }} value={month} onChange={(e) => setMonth(e.target.value || currentMonth())} />
      </div>
      {subs.error && <ErrorBox error={subs.error} />}
      {!subs.data ? <Spinner /> : (
        <>
          <div className="grid grid-4" style={{ marginBottom: 16 }}>
            <div className="card stat"><div className="label">{t("rep.revenue")}</div><div className="value" style={{ fontSize: 20 }}>{fmtMoneyMap(subs.data.revenue)}</div><div className="hint">{t("rep.paymentsCount", { n: subs.data.payments_count })}</div>{(subs.data.bonus_months ?? 0) > 0 && <div className="hint bonus-note">{t("rep.bonusGiven", { n: subs.data.bonus_months ?? 0, p: subs.data.bonus_payments ?? 0 })}</div>}</div>
            <div className="card stat"><div className="label">{t("rep.mrr")}</div><div className="value" style={{ fontSize: 20 }}>{fmtMoneyMap(subs.data.mrr)}</div></div>
            <div className="card stat"><div className="label">{t("rep.expected")}</div><div className="value" style={{ fontSize: 20 }}>{fmtMoneyMap(subs.data.expected_payments)}</div><div className="hint">{t("rep.expected.hint")}</div></div>
            <div className="card stat"><div className="label">{t("rep.debt")}</div><div className="value" style={{ fontSize: 20, color: "var(--danger)" }}>{fmtMoneyMap(subs.data.overdue_amount)}</div></div>
          </div>
          {subs.data.expenses && (
            <div className="grid grid-2" style={{ marginBottom: 16 }}>
              <div className="card stat clickable" onClick={() => navigate("/expenses")}><div className="label">{t("rep.expenses")}</div><div className="value" style={{ fontSize: 20 }}>{fmtMoneyMap(subs.data.expenses)}</div><div className="hint">{t("rep.expensesHint")}</div></div>
              <div className="card stat"><div className="label">{t("rep.profit")}</div><div className="value" style={{ fontSize: 20 }}>
                {Object.entries(subs.data.profit ?? {}).map(([c, v], i) => <span key={c} style={{ color: Number(v) < 0 ? "var(--danger)" : "var(--success)" }}>{i ? " · " : ""}{fmtMoney(v, c)}</span>)}
                {Object.keys(subs.data.profit ?? {}).length === 0 && fmtMoneyMap({})}
              </div><div className="hint">{t("rep.profitHint")}</div></div>
            </div>
          )}
          <div className="grid grid-3" style={{ marginBottom: 16 }}>
            <div className="card stat"><div className="label">{t("rep.newInstallations")}</div><div className="value">{subs.data.new_customers}</div></div>
            <div className="card stat"><div className="label">{t("rep.churn")}</div><div className="value">{subs.data.churned_customers}</div></div>
            <div className="card card-pad">
              <h3 style={{ marginBottom: 10 }}>{t("rep.subStatuses")}</h3>
              <Bars data={subs.data.customers_by_status as Record<SubStatus, number>} label={(k) => t(`sub.${k}`)} />
            </div>
          </div>
        </>
      )}
      {leads.data && (
        <div className="grid grid-3">
          <div className="card card-pad">
            <h3 style={{ marginBottom: 6 }}>{t("nav.leads")}: {leads.data.total}</h3>
            <div className="muted" style={{ marginBottom: 12 }}>{t("rep.conversion")}: <b>{(leads.data.conversion_rate * 100).toFixed(1)}%</b></div>
            <Bars data={leads.data.by_source} label={sourceLabel} />
          </div>
          <div className="card card-pad">
            <h3 style={{ marginBottom: 12 }}>{t("rep.byRegion")}</h3>
            <Bars data={Object.fromEntries(Object.entries(leads.data.by_region).map(([k, v]) => [regionLabel(k), v]))} />
          </div>
          <div className="card card-pad">
            <h3 style={{ marginBottom: 12 }}>{t("rep.byUser")}</h3>
            <div className="table-wrap">
            <table className="table">
              <tbody>
                {leads.data.by_responsible.map((r) => (
                  <tr key={r.user_id}><td>{userName(r.user_id)}</td><td className="right mono">{r.total}</td><td className="right mono" style={{ color: "var(--success)" }}>{r.won}</td></tr>
                ))}
              </tbody>
            </table>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
