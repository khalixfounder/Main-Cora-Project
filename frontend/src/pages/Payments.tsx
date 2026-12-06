import { useSearchParams, Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Empty, ErrorBox, Icon, Pager, PaymentBadge, Spinner, useAction } from "../components/ui";
import { fmtDate, fmtMoney, plural, PAYMENT_STATUSES, PROVIDER_KEYS } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import type { Page, Payment } from "../types";

const LIMIT = 50;

export default function PaymentsPage() {
  const { can, userName } = useAuth();
  const { t } = useI18n();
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
          <h1>{t("nav.payments")}</h1>
          <div className="sub">{t("payments.sub")}</div>
        </div>
        {can("export.data") && (
          <button className="btn" onClick={() => run(() => api.download("/export/payments.csv", "payments.csv"))}>
            <Icon name="download" size={16} /> {t("common.export")}
          </button>
        )}
      </div>
      <div className="card">
        <div className="filters">
          <select className="input" value={status} onChange={(e) => setParam("status", e.target.value)}>
            <option value="">{t("filter.allStatuses")}</option>
            {PAYMENT_STATUSES.map((k) => <option key={k} value={k}>{t(`pay.${k}`)}</option>)}
          </select>
          <select className="input" value={provider} onChange={(e) => setParam("provider", e.target.value)}>
            <option value="">{t("filter.allMethods")}</option>
            {PROVIDER_KEYS.map((k) => <option key={k} value={k}>{t(`provider.${k}`)}</option>)}
          </select>
          <input className="input" type="date" value={from} onChange={(e) => setParam("from", e.target.value)} title={t("common.from")} />
          <input className="input" type="date" value={to} onChange={(e) => setParam("to", e.target.value)} title={t("common.to")} />
          {data && <span className="muted" style={{ alignSelf: "center" }}>{t("payments.pageTotal")}: <b>{fmtMoney(total)}</b></span>}
        </div>
        {error && <div className="card-pad"><ErrorBox error={error} /></div>}
        {loading && !data ? <Spinner /> : data && data.items.length ? (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>{t("common.date")}</th><th>{t("common.installation")}</th><th>{t("pay.amount")}</th><th>{t("pay.period")}</th><th>{t("pay.method")}</th><th>{t("col.status")}</th><th>{t("common.createdBy")}</th><th /></tr></thead>
              <tbody>
                {data.items.map((p) => (
                  <tr key={p.id}>
                    <td className="nowrap">{fmtDate(p.paid_at ?? p.created_at)}</td>
                    <td><Link to={`/installations/${p.customer_id}`}>{p.customer_name ?? `${t("common.installation")} #${p.customer_id}`}</Link>{p.note && <div className="small muted">{p.note}</div>}</td>
                    <td className="mono nowrap"><b>{fmtMoney(p.amount, p.currency)}</b></td>
                    <td>{p.months ? plural(p.months, "months.n") : "—"}</td>
                    <td>{t(`provider.${p.provider}`)}</td>
                    <td><PaymentBadge status={p.status} /></td>
                    <td>{userName(p.created_by_id)}</td>
                    <td className="right nowrap">
                      {can("payments.confirm") && p.status === "pending" && (
                        <button className="btn sm success" disabled={busy}
                          onClick={async () => { if (await run(() => api.post(`/payments/${p.id}/confirm`), t("pay.confirmed.toast"))) reload(); }}>
                          {t("pay.confirm")}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pager total={data.total} limit={LIMIT} offset={offset} onChange={(o) => setParam("offset", String(o))} />
          </div>
        ) : <Empty>{t("payments.empty")}</Empty>}
      </div>
    </>
  );
}
