import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Empty, ErrorBox, Icon, Spinner, useAction } from "../components/ui";
import { fmtDate, fmtMoney } from "../format";
import { useApi } from "../hooks";
import type { Debtor } from "../types";

export default function DebtorsPage() {
  const { can, settings, users, userName } = useAuth();
  const [region, setRegion] = useState("");
  const [user, setUser] = useState("");
  const [minDays, setMinDays] = useState("");
  const navigate = useNavigate();
  const { run } = useAction();
  const params = { region, attached_user_id: user, min_days: minDays };
  const { data, error, loading } = useApi<Debtor[]>("/customers/debtors", params);
  const sum = (data ?? []).reduce((s, d) => s + Number(d.expected_amount ?? 0), 0);

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>Qarzdorlar</h1>
          <div className="sub">Sinov yoki obuna muddati o'tgan, to'lov qilinmagan ustanovkalar</div>
        </div>
        {can("export.data") && (
          <button className="btn" onClick={() => run(() => api.download("/customers/debtors/export.csv", "qarzdorlar.csv", params))}>
            <Icon name="download" size={16} /> Excel / CSV
          </button>
        )}
      </div>
      <div className="grid grid-2" style={{ marginBottom: 16 }}>
        <div className="card stat"><div className="label">Qarzdorlar soni</div><div className="value">{data?.length ?? "—"}</div></div>
        <div className="card stat"><div className="label">Kutilayotgan summa (tarif bo'yicha)</div><div className="value">{fmtMoney(sum)}</div></div>
      </div>
      <div className="card">
        <div className="filters">
          <select className="input" value={region} onChange={(e) => setRegion(e.target.value)}>
            <option value="">Barcha viloyatlar</option>
            {settings?.regions.map((r) => <option key={r}>{r}</option>)}
          </select>
          {users.length > 0 && (
            <select className="input" value={user} onChange={(e) => setUser(e.target.value)}>
              <option value="">Barcha xodimlar</option>
              {users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
            </select>
          )}
          <select className="input" value={minDays} onChange={(e) => setMinDays(e.target.value)}>
            <option value="">Har qanday kechikish</option>
            <option value="7">7 kundan ortiq</option>
            <option value="30">30 kundan ortiq</option>
            <option value="60">60 kundan ortiq</option>
          </select>
        </div>
        {error && <div className="card-pad"><ErrorBox error={error} /></div>}
        {loading && !data ? <Spinner /> : data && data.length ? (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Biznes</th><th>Telefon</th><th>Viloyat</th><th>To'lov sanasi</th><th>Kechikish</th><th className="right">Summa</th><th>Mas'ul</th></tr></thead>
              <tbody>
                {data.map((d) => (
                  <tr key={d.customer.id} className="link" onClick={() => navigate(`/installations/${d.customer.id}`)}>
                    <td><div className="title">{d.customer.business_name}</div><div className="small muted">{d.customer.owner_name}</div></td>
                    <td className="nowrap">{d.customer.phone ?? "—"}</td>
                    <td>{d.customer.region ?? "—"}</td>
                    <td>{fmtDate(d.customer.next_payment_at)}</td>
                    <td><span className={`badge ${d.days_overdue > 30 ? "danger" : "warning"}`}>{d.days_overdue} kun</span></td>
                    <td className="right mono">{d.expected_amount ? fmtMoney(d.expected_amount, d.currency ?? "UZS") : "—"}</td>
                    <td>{userName(d.customer.attached_user_id)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <Empty>Qarzdor yo'q 🎉</Empty>}
      </div>
    </>
  );
}
