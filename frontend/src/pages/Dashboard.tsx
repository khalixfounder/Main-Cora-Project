import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { CustomerTable, InstallationForm } from "../components/installations";
import { Empty, ErrorBox, Icon, Spinner } from "../components/ui";
import { fmtMoneyMap } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import type { Dashboard, Listing } from "../types";

function Stat({ label, value, hint, color, to }: { label: string; value: string | number; hint?: string; color: string; to?: string }) {
  const navigate = useNavigate();
  return (
    <div className={`card stat${to ? " clickable" : ""}`} onClick={to ? () => navigate(to) : undefined}>
      <div className="bar" style={{ background: color }} />
      <div className="label">{label}</div>
      <div className="value">{value}</div>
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
      <div className="page-head">
        <div className="grow">
          <h1>{t("dash.hello", { name: me?.user.full_name.split(" ")[0] })}</h1>
          <div className="sub">{t("dash.sub")}</div>
        </div>
        {can("customers.create") && (
          <button className="btn primary" onClick={() => setAdding(true)}>
            <Icon name="plus" size={16} /> {t("inst.new")}
          </button>
        )}
      </div>

      <div className="grid grid-4" style={{ marginBottom: 16 }}>
        <Stat label={t("dash.total")} value={data.total} hint={t("dash.thisMonth", { n: data.installed_this_month })} color="var(--accent)" to="/installations" />
        <Stat label={t("dash.trial")} value={s.trial ?? 0} hint={t("dash.trialHint", { n: data.trial_ending.total })} color="var(--info)" to="/installations?status=trial" />
        <Stat label={t("dash.active")} value={s.active ?? 0} hint={t("dash.activeHint", { n: data.expiring.total })} color="var(--success)" to="/installations?status=active" />
        <Stat label={t("dash.overdue")} value={s.overdue ?? 0} hint={t("dash.blocked", { n: s.blocked ?? 0 })} color="var(--danger)" to="/debtors" />
      </div>

      {(data.revenue_this_month || data.mrr) && (
        <div className="grid grid-3" style={{ marginBottom: 16 }}>
          {data.revenue_this_month && <Stat label={t("dash.revenue")} value={fmtMoneyMap(data.revenue_this_month)} color="var(--teal)" to="/payments" />}
          {data.mrr && <Stat label={t("dash.mrr")} value={fmtMoneyMap(data.mrr)} hint={t("dash.mrrHint")} color="var(--accent)" to="/reports" />}
          {data.pending_payments !== undefined && (
            <Stat label={t("dash.pending")} value={data.pending_payments} color="var(--warning)" to="/payments?status=pending" />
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
