import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { CustomerTable, InstallationForm } from "../components/installations";
import { Empty, ErrorBox, Icon, Spinner } from "../components/ui";
import { fmtMoneyMap } from "../format";
import { useApi } from "../hooks";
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
  return (
    <div className="card">
      <div className="card-head">
        <h2 className="grow">{title}</h2>
        <span className="pill">{listing.total}</span>
        {listing.total > listing.items.length && <Link to={to} className="small">Hammasi →</Link>}
      </div>
      {listing.items.length ? <CustomerTable items={listing.items} /> : <Empty>{empty}</Empty>}
    </div>
  );
}

export default function DashboardPage() {
  const { can, me } = useAuth();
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
          <h1>Assalomu alaykum, {me?.user.full_name.split(" ")[0]}</h1>
          <div className="sub">Ustanovkalar va obunalar holati</div>
        </div>
        {can("customers.create") && (
          <button className="btn primary" onClick={() => setAdding(true)}>
            <Icon name="plus" size={16} /> Yangi ustanovka
          </button>
        )}
      </div>

      <div className="grid grid-4" style={{ marginBottom: 16 }}>
        <Stat label="Jami ustanovkalar" value={data.total} hint={`Bu oy: +${data.installed_this_month}`} color="var(--accent)" to="/installations" />
        <Stat label="Sinov muddatida" value={s.trial ?? 0} hint={`${data.trial_ending.total} tasi 3 kun ichida tugaydi`} color="var(--info)" to="/installations?status=trial" />
        <Stat label="Faol obuna" value={s.active ?? 0} hint={`${data.expiring.total} tasi 7 kun ichida tugaydi`} color="var(--success)" to="/installations?status=active" />
        <Stat label="Muddati o'tgan" value={s.overdue ?? 0} hint={`Bloklangan: ${s.blocked ?? 0}`} color="var(--danger)" to="/debtors" />
      </div>

      {(data.revenue_this_month || data.mrr) && (
        <div className="grid grid-3" style={{ marginBottom: 16 }}>
          {data.revenue_this_month && <Stat label="Bu oy tushum" value={fmtMoneyMap(data.revenue_this_month)} color="var(--teal)" to="/payments" />}
          {data.mrr && <Stat label="Oylik daromad (MRR)" value={fmtMoneyMap(data.mrr)} hint="Faol obunalar, oyiga" color="var(--accent)" to="/reports" />}
          {data.pending_payments !== undefined && (
            <Stat label="Tasdiq kutayotgan to'lovlar" value={data.pending_payments} color="var(--warning)" to="/payments?status=pending" />
          )}
        </div>
      )}

      <div className="stack">
        <ListCard title="Sinov muddati tugayapti (3 kun)" listing={data.trial_ending} empty="Yaqin kunlarda sinovi tugaydigan ustanovka yo'q" to="/installations?status=trial" />
        <ListCard title="Obunasi tugayapti (7 kun)" listing={data.expiring} empty="Yaqin 7 kunda obunasi tugaydigan mijoz yo'q" to="/installations?status=active" />
        <ListCard title="Muddati o'tganlar" listing={data.overdue} empty="Qarzdor yo'q" to="/debtors" />
      </div>

      {adding && (
        <InstallationForm onClose={() => setAdding(false)} onSaved={(c) => { setAdding(false); reload(); navigate(`/installations/${c.id}`); }} />
      )}
    </>
  );
}
