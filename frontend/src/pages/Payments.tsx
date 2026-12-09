import { useEffect, useState } from "react";
import { promptDialog } from "../components/dialogs";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Avatar } from "../components/installations";
import { ErrorBox, Icon, Pager, PaymentBadge, Spinner, useAction } from "../components/ui";
import { fmtMoney, plural, PROVIDER_KEYS, TZ } from "../format";
import { useApi, useDebounced } from "../hooks";
import { useI18n } from "../i18n";
import { ExcelButton } from "../components/excel";
import { useAccountNames } from "../components/paycard";
import { PayLinksModal } from "../components/paylinks";
import { ReceiptCell } from "../components/receipt";
import type { Page, Payment } from "../types";

const LIMIT = 50;
const TABS = ["", "pending", "confirmed", "cancelled"] as const;
const PERIODS = ["all", "today", "7d", "month", "prev"] as const;
type Period = (typeof PERIODS)[number];

type Money = Record<string, string>;
type Summary = {
  counts: Record<string, number>;
  sums: Record<string, Money>;
  month: { sums: Money; count: number };
  prev_month: { sums: Money; count: number };
};

const PROVIDER_ICON: Record<string, string> = { manual: "wallet", card: "card", payme: "card", click: "card", uzum: "card", bitopay: "card", atmos: "card" };
const DATE = new Intl.DateTimeFormat("ru-RU", { timeZone: TZ, day: "2-digit", month: "2-digit", year: "numeric" });
const TIME = new Intl.DateTimeFormat("ru-RU", { timeZone: TZ, hour: "2-digit", minute: "2-digit" });

/** Today's date in Dushanbe as YYYY-MM-DD, `shift` days later. */
function day(shift = 0): string {
  const d = new Date(Date.now() + shift * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
}

function periodRange(p: Period): [string, string] {
  const today = day();
  const [y, m] = today.split("-").map(Number);
  const iso = (yy: number, mm: number, dd: number) => `${yy}-${String(mm).padStart(2, "0")}-${String(dd).padStart(2, "0")}`;
  switch (p) {
    case "today": return [today, today];
    case "7d": return [day(-6), today];
    case "month": return [iso(y, m, 1), today];
    case "prev": {
      const py = m === 1 ? y - 1 : y;
      const pm = m === 1 ? 12 : m - 1;
      return [iso(py, pm, 1), iso(py, pm, new Date(py, pm, 0).getDate())];
    }
    default: return ["", ""];
  }
}

function periodOf(from: string, to: string): Period | null {
  return PERIODS.find((p) => { const [f, t] = periodRange(p); return f === from && t === to; }) ?? null;
}

function MoneyLines({ sums, big }: { sums: Money | undefined; big?: boolean }) {
  const entries = Object.entries(sums ?? {}).filter(([, v]) => Number(v) !== 0);
  const cls = big ? "money-big" : "money-mid";
  if (!entries.length) return <div className={cls}>{fmtMoney(0, "TJS")}</div>;
  return (
    <>
      {entries.map(([cur, v], i) => <div key={cur} className={i === 0 ? cls : "money-more"}>{fmtMoney(v, cur)}</div>)}
    </>
  );
}

/** Change against last month, when both months are in one and the same currency. */
function trend(now: Money | undefined, prev: Money | undefined): number | null {
  const a = Object.keys(now ?? {});
  const b = Object.keys(prev ?? {});
  if (a.length !== 1 || b.length !== 1 || a[0] !== b[0]) return null;
  const p = Number(prev![b[0]]);
  if (!p) return null;
  return Math.round(((Number(now![a[0]]) - p) / p) * 100);
}

export default function PaymentsPage() {
  const { can, userName } = useAuth();
  const { t } = useI18n();
  const accName = useAccountNames();
  const [linkFor, setLinkFor] = useState<number | null>(null);
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const dq = useDebounced(q);
  const status = params.get("status") ?? "";
  const provider = params.get("provider") ?? "";
  const kind = params.get("kind") ?? "";
  const from = params.get("from") ?? "";
  const to = params.get("to") ?? "";
  const offset = Number(params.get("offset") ?? 0);
  const { busy, run } = useAction();

  const update = (changes: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    if (!("offset" in changes)) next.delete("offset");
    setParams(next, { replace: true });
  };
  const setParam = (key: string, value: string) => update({ [key]: value });

  useEffect(() => {
    if ((params.get("q") ?? "") !== dq) setParam("q", dq);
  }, [dq]); // eslint-disable-line react-hooks/exhaustive-deps

  const filters = {
    provider, q: dq, kind,
    paid_from: from ? `${from}T00:00:00+05:00` : undefined,
    paid_to: to ? `${to}T23:59:59+05:00` : undefined,
  };
  const list = useApi<Page<Payment>>("/payments", { ...filters, status, limit: LIMIT, offset });
  const summary = useApi<Summary>("/payments/summary", filters);
  const reloadAll = () => { list.reload(); summary.reload(); };

  const s = summary.data;
  const all = s ? Object.values(s.counts).reduce((a, n) => a + n, 0) : undefined;
  const change = s ? trend(s.month.sums, s.prev_month.sums) : null;
  const period = periodOf(from, to);
  const filtered = Boolean(q || provider || from || to || kind);
  const clear = () => { setQ(""); setParams(new URLSearchParams(), { replace: true }); };

  const confirm = async (p: Payment) => {
    if (await run(() => api.post(`/payments/${p.id}/confirm`), t("pay.confirmed.toast"))) reloadAll();
  };
  const cancel = async (p: Payment) => {
    const why = await promptDialog(t("pay.cancelReason"), { title: t("pay.cancelTitle"), danger: true, ok: t("pay.cancelGo") });
    if (why === null) return;
    if (await run(() => api.post(`/payments/${p.id}/cancel`, { reason: why }), t("pay.cancelled.toast"))) reloadAll();
  };

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>{t("nav.payments")} {all !== undefined && <span className="count-pill">{all}</span>}</h1>
        </div>
        <ExcelButton entity="payments" />
      </div>

      <div className="pay-kpis">
        <div className="pay-kpi income">
          <div className="pay-kpi-head">
            <span className="pay-kpi-ico"><Icon name="trend" size={18} /></span>
            <span className="label">{t("payments.month")}</span>
            {change !== null && (
              <span className={`trend-pill ${change >= 0 ? "up" : "down"}`}>{change >= 0 ? "▲" : "▼"} {Math.abs(change)}%</span>
            )}
          </div>
          {s ? <MoneyLines sums={s.month.sums} big /> : <div className="money-big">…</div>}
          <div className="foot">
            {s && plural(s.month.count, "payments.n")}
            {s && Object.keys(s.prev_month.sums).length > 0 && (
              <> · {t("payments.prevMonth")}: {Object.entries(s.prev_month.sums).map(([c, v]) => fmtMoney(v, c)).join(" · ")}</>
            )}
          </div>
        </div>

        <button className={`pay-kpi pending${status === "pending" ? " on" : ""}`} onClick={() => setParam("status", status === "pending" ? "" : "pending")}>
          <div className="pay-kpi-head">
            <span className="pay-kpi-ico"><Icon name="clock" size={18} /></span>
            <span className="label">{t("payments.waiting")}</span>
            <span className="n-badge">{s?.counts.pending ?? "·"}</span>
          </div>
          <MoneyLines sums={s?.sums.pending} />
          <div className="foot">{s && s.counts.pending > 0 ? t("payments.waiting.hint") : t("payments.waiting.none")}</div>
        </button>

        <div className="pay-kpi done">
          <div className="pay-kpi-head">
            <span className="pay-kpi-ico"><Icon name="check" size={18} /></span>
            <span className="label">{t("payments.confirmedSum")}</span>
            <span className="n-badge">{s?.counts.confirmed ?? "·"}</span>
          </div>
          <MoneyLines sums={s?.sums.confirmed} />
          <div className="foot">
            {period && period !== "all" ? t(`period.${period}`) : from || to ? `${from || "…"} — ${to || "…"}` : t("payments.allTime")}
          </div>
        </div>
      </div>

      <div className="status-tabs four">
        {TABS.map((k) => (
          <button key={k || "all"} className={`status-tab p-${k || "all"}${status === k ? " on" : ""}`} onClick={() => setParam("status", k)}>
            <span className="dot" />
            <span className="name">{k ? t(`pay.${k}`) : t("common.all")}</span>
            <span className="n">{k ? s?.counts[k] ?? "·" : all ?? "·"}</span>
          </button>
        ))}
      </div>

      <div className="card inst-card">
        <div className="filters toolbar pay-toolbar">
          <div className="search-box">
            <Icon name="search" size={16} />
            <input className="input" placeholder={t("payments.search")} value={q} onChange={(e) => setQ(e.target.value)} />
            {q && <button className="clear-x" onClick={() => setQ("")} aria-label="clear"><Icon name="x" size={14} /></button>}
          </div>
          <div className="seg">
            {PERIODS.map((p) => (
              <button key={p} className={period === p ? "on" : ""} onClick={() => { const [f, tt] = periodRange(p); update({ from: f, to: tt }); }}>
                {t(`period.${p}`)}
              </button>
            ))}
          </div>
          <input className="input date" type="date" value={from} onChange={(e) => setParam("from", e.target.value)} title={t("common.from")} />
          <input className="input date" type="date" value={to} onChange={(e) => setParam("to", e.target.value)} title={t("common.to")} />
          <select className="input" value={provider} onChange={(e) => setParam("provider", e.target.value)}>
            <option value="">{t("filter.allMethods")}</option>
            {PROVIDER_KEYS.map((k) => <option key={k} value={k}>{t(`provider.${k}`)}</option>)}
          </select>
          <select className="input" value={kind} onChange={(e) => setParam("kind", e.target.value)}>
            <option value="">{t("pay.kind.all")}</option>
            <option value="subscription">{t("pay.kind.subscription")}</option>
            <option value="installation">{t("pay.kind.installation")}</option>
          </select>
          {filtered && <button className="btn ghost sm" onClick={clear}><Icon name="x" size={14} /> {t("filter.reset")}</button>}
        </div>
        {list.error && <div className="card-pad"><ErrorBox error={list.error} /></div>}
        {list.loading && !list.data ? <Spinner /> : list.data && list.data.items.length ? (
          <>
            <div className="table-wrap">
              <table className="table inst-table pay-table">
                <thead>
                  <tr>
                    <th>{t("common.installation")}</th>
                    <th className="right">{t("pay.amount")}</th>
                    <th>{t("pay.method")}</th>
                    <th>{t("common.date")}</th>
                    <th>{t("col.status")}</th>
                    <th className="hide-md">{t("common.createdBy")}</th>
                    <th aria-hidden />
                  </tr>
                </thead>
                <tbody>
                  {list.data.items.map((p) => {
                    const name = p.customer_name ?? `${t("common.installation")} #${p.customer_id}`;
                    const by = userName(p.created_by_id);
                    const when = new Date(p.paid_at ?? p.created_at);
                    return (
                      <tr key={p.id} className={`link pay-${p.status}`} onClick={() => navigate(`/installations/${p.customer_id}`)}>
                        <td>
                          <div className="biz">
                            <Avatar name={name} />
                            <div className="biz-text">
                              <div className="title">{name}</div>
                              <div className="biz-meta">
                                <span>#{p.id}</span>
                                {p.kind === "installation" && <span className="chip kind-inst">{t("pay.kind.installation")}</span>}
                                {p.months ? <span className="chip">{plural(p.months, "months.n")}</span> : null}
                                {(p.bonus_months ?? 0) > 0 ? <span className="chip bonus">+{p.bonus_months} {t("pay.bonus")}</span> : null}
                                {p.note && <span className="note" title={p.note}>{p.note}</span>}
                              </div>
                            </div>
                          </div>
                        </td>
                        <td className="right nowrap" onClick={(e) => e.stopPropagation()}><div className="amount">{fmtMoney(p.amount, p.currency)}</div><ReceiptCell p={p} onChanged={reloadAll} /></td>
                        <td className="nowrap">
                          <span className={`method m-${p.provider}`}>
                            <Icon name={PROVIDER_ICON[p.provider] ?? "card"} size={14} /> {t(`provider.${p.provider}`)}
                          </span>
                          {accName(p.account_id) && <div className="pay-acc">{accName(p.account_id)}</div>}
                        </td>
                        <td className="nowrap">
                          <div className="due-date">{DATE.format(when)}</div>
                          <div className="due-left">{TIME.format(when)}</div>
                        </td>
                        <td><PaymentBadge status={p.status} /></td>
                        <td className="hide-md">
                          {by && by !== "—" ? <span className="person"><Avatar name={by} size={24} />{by}</span> : <span className="muted">—</span>}
                        </td>
                        <td className="right nowrap" onClick={(e) => e.stopPropagation()}>
                          <div className="row-actions">
                            {p.status === "pending" && (
                              <button className="btn sm" onClick={() => setLinkFor(p.id)} title={t("pl.title")}>
                                <Icon name="external" size={13} /> {t("pl.short")}
                              </button>
                            )}
                            {can("payments.confirm") && p.status === "pending" && (
                              <button className="btn sm success" disabled={busy} onClick={() => confirm(p)}>
                                <Icon name="check" size={14} /> {t("pay.confirm")}
                              </button>
                            )}
                            {can("payments.confirm") && p.status !== "cancelled" && (
                              <button className="icon-x" disabled={busy} onClick={() => cancel(p)} title={t("common.cancel")} aria-label={t("common.cancel")}>
                                <Icon name="x" size={15} />
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <Pager total={list.data.total} limit={LIMIT} offset={offset} onChange={(o) => setParam("offset", String(o))} />
          </>
        ) : (
          <div className="empty-state">
            <div className="empty-ico"><Icon name="wallet" size={28} /></div>
            <h3>{t("payments.empty")}</h3>
            <p>{filtered || status ? t("inst.empty.filtered") : t("payments.empty.first")}</p>
            {(filtered || status) && <button className="btn" onClick={clear}><Icon name="x" size={14} /> {t("filter.reset")}</button>}
          </div>
        )}
      </div>
      {linkFor !== null && <PayLinksModal paymentId={linkFor} onClose={() => { setLinkFor(null); reloadAll(); }} />}
    </>
  );
}
