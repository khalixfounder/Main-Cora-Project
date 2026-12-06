import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Empty, ErrorBox, Icon, Spinner, useAction } from "../components/ui";
import { fmtDate, fmtMoney, plural, sumByCurrency } from "../format";
import { useApi } from "../hooks";
import { currentLang, useI18n } from "../i18n";
import type { Debtor } from "../types";

export default function DebtorsPage() {
  const { can, settings, users, userName } = useAuth();
  const { t } = useI18n();
  const [region, setRegion] = useState("");
  const [user, setUser] = useState("");
  const [minDays, setMinDays] = useState("");
  const navigate = useNavigate();
  const { run } = useAction();
  const params = { region, attached_user_id: user, min_days: minDays };
  const { data, error, loading } = useApi<Debtor[]>("/customers/debtors", params);
  const sum = sumByCurrency((data ?? []).map((d) => ({ amount: d.expected_amount, currency: d.currency })));

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>{t("nav.debtors")}</h1>
          <div className="sub">{t("debt.sub")}</div>
        </div>
        {can("export.data") && (
          <button className="btn" onClick={() => run(() => api.download("/customers/debtors/export.csv", "debtors.csv", { ...params, lang: currentLang() }))}>
            <Icon name="download" size={16} /> Excel / CSV
          </button>
        )}
      </div>
      <div className="grid grid-2" style={{ marginBottom: 16 }}>
        <div className="card stat"><div className="label">{t("debt.count")}</div><div className="value">{data?.length ?? "—"}</div></div>
        <div className="card stat"><div className="label">{t("debt.expected")}</div><div className="value">{sum}</div></div>
      </div>
      <div className="card">
        <div className="filters">
          <select className="input" value={region} onChange={(e) => setRegion(e.target.value)}>
            <option value="">{t("filter.allRegions")}</option>
            {settings?.regions.map((r) => <option key={r}>{r}</option>)}
          </select>
          {users.length > 0 && (
            <select className="input" value={user} onChange={(e) => setUser(e.target.value)}>
              <option value="">{t("filter.allUsers")}</option>
              {users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
            </select>
          )}
          <select className="input" value={minDays} onChange={(e) => setMinDays(e.target.value)}>
            <option value="">{t("debt.anyDelay")}</option>
            {[7, 30, 60].map((n) => <option key={n} value={n}>{t("debt.moreThan", { n })}</option>)}
          </select>
        </div>
        {error && <div className="card-pad"><ErrorBox error={error} /></div>}
        {loading && !data ? <Spinner /> : data && data.length ? (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>{t("col.business")}</th><th>{t("f.phone")}</th><th>{t("f.region")}</th><th>{t("col.dueDate")}</th><th>{t("debt.delay")}</th><th className="right">{t("pay.amount")}</th><th>{t("col.responsible")}</th></tr></thead>
              <tbody>
                {data.map((d) => (
                  <tr key={d.customer.id} className="link" onClick={() => navigate(`/installations/${d.customer.id}`)}>
                    <td><div className="title">{d.customer.business_name}</div><div className="small muted">{d.customer.owner_name}</div></td>
                    <td className="nowrap">{d.customer.phone ?? "—"}</td>
                    <td>{d.customer.region ?? "—"}</td>
                    <td>{fmtDate(d.customer.next_payment_at)}</td>
                    <td><span className={`badge ${d.days_overdue > 30 ? "danger" : "warning"}`}>{plural(d.days_overdue, "days.n")}</span></td>
                    <td className="right mono">{d.expected_amount ? fmtMoney(d.expected_amount, d.currency ?? "TJS") : "—"}</td>
                    <td>{userName(d.customer.attached_user_id)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <Empty>{t("debt.empty")} 🎉</Empty>}
      </div>
    </>
  );
}
