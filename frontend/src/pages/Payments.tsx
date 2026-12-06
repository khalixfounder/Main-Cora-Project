import { useSearchParams, Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Empty, ErrorBox, Icon, Pager, PaymentBadge, Spinner, useAction } from "../components/ui";
import { fmtDate, fmtMoney, PAYMENT_STATUS, PROVIDERS } from "../format";
import { useApi } from "../hooks";
import type { Page, Payment } from "../types";

const LIMIT = 50;

export default function PaymentsPage() {
  const { can, userName } = useAuth();
  const [params, setParams] = useSearchParams();
  const status = params.get("status") ?? "";
  const provider = params.get("provider") ?? "";
  const from = params.get("from") ?? "";
  const to = params.get("to") ?? "";
  const offset = Number(params.get("offset") ?? 0);
  const { busy, run } = useAction();

  const setParam = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "offset") next.delete("offset");
    setParams(next, { replace: true });
  };

  const { data, error, loading, reload } = useApi<Page<Payment>>("/payments", {
    status, provider, limit: LIMIT, offset,
    paid_from: from ? `${from}T00:00:00+05:00` : undefined,
    paid_to: to ? `${to}T23:59:59+05:00` : undefined,
  });

  const total = (data?.items ?? []).filter((p) => p.status === "confirmed").reduce((s, p) => s + Number(p.amount), 0);

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>To'lovlar</h1>
          <div className="sub">Obuna to'lovlari, tasdiqlash va bekor qilish</div>
        </div>
        {can("export.data") && (
          <button className="btn" onClick={() => run(() => api.download("/export/payments.csv", "tolovlar.csv"))}>
            <Icon name="download" size={16} /> Eksport
          </button>
        )}
      </div>
      <div className="card">
        <div className="filters">
          <select className="input" value={status} onChange={(e) => setParam("status", e.target.value)}>
            <option value="">Barcha holatlar</option>
            {Object.entries(PAYMENT_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
          </select>
          <select className="input" value={provider} onChange={(e) => setParam("provider", e.target.value)}>
            <option value="">Barcha usullar</option>
            {Object.entries(PROVIDERS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <input className="input" type="date" value={from} onChange={(e) => setParam("from", e.target.value)} title="Dan" />
          <input className="input" type="date" value={to} onChange={(e) => setParam("to", e.target.value)} title="Gacha" />
          {data && <span className="muted" style={{ alignSelf: "center" }}>Sahifadagi tasdiqlangan: <b>{fmtMoney(total)}</b></span>}
        </div>
        {error && <div className="card-pad"><ErrorBox error={error} /></div>}
        {loading && !data ? <Spinner /> : data && data.items.length ? (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Sana</th><th>Ustanovka</th><th>Summa</th><th>Muddat</th><th>Usul</th><th>Holat</th><th>Kiritgan</th><th /></tr></thead>
              <tbody>
                {data.items.map((p) => (
                  <tr key={p.id}>
                    <td className="nowrap">{fmtDate(p.paid_at ?? p.created_at)}</td>
                    <td><Link to={`/installations/${p.customer_id}`}>{p.customer_name ?? `Ustanovka #${p.customer_id}`}</Link>{p.note && <div className="small muted">{p.note}</div>}</td>
                    <td className="mono nowrap"><b>{fmtMoney(p.amount, p.currency)}</b></td>
                    <td>{p.months ? `${p.months} oy` : "—"}</td>
                    <td>{PROVIDERS[p.provider]}</td>
                    <td><PaymentBadge status={p.status} /></td>
                    <td>{userName(p.created_by_id)}</td>
                    <td className="right nowrap">
                      {can("payments.confirm") && p.status === "pending" && (
                        <button className="btn sm success" disabled={busy}
                          onClick={async () => { if (await run(() => api.post(`/payments/${p.id}/confirm`), "Tasdiqlandi")) reload(); }}>
                          Tasdiqlash
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pager total={data.total} limit={LIMIT} offset={offset} onChange={(o) => setParam("offset", String(o))} />
          </div>
        ) : <Empty>To'lov topilmadi</Empty>}
      </div>
    </>
  );
}
