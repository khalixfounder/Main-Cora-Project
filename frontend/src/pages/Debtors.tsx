import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Avatar, PaymentModal } from "../components/installations";
import { ErrorBox, Icon, Spinner, useAction } from "../components/ui";
import { fmtDate, fmtMoney, plural } from "../format";
import { useApi, useDebounced } from "../hooks";
import { currentLang, useI18n } from "../i18n";
import type { Debtor } from "../types";

type Money = Record<string, string>;
type Summary = {
  count: number;
  sums: Money;
  avg_days: number;
  max_days: number;
  no_price: number;
  buckets: { key: string; count: number; sums: Money }[];
  owners: { user_id: number | null; count: number; sums: Money }[];
  pending: { count: number; customers: number; sums: Money };
  soon: { count: number; sums: Money };
};

const BUCKETS = ["1-7", "8-30", "31-60", "60+"] as const;
const BUCKET_COLOR: Record<string, string> = { "1-7": "#f59e0b", "8-30": "#f97316", "31-60": "#e11d48", "60+": "#9f1239" };
const TABS = ["", ...BUCKETS, "soon"] as const;

function bucketOf(days: number): string {
  if (days <= 7) return "1-7";
  if (days <= 30) return "8-30";
  if (days <= 60) return "31-60";
  return "60+";
}

function MoneyLines({ sums, big }: { sums: Money | undefined; big?: boolean }) {
  const entries = Object.entries(sums ?? {}).filter(([, v]) => Number(v) !== 0);
  const cls = big ? "money-big" : "money-mid";
  if (!entries.length) return <div className={cls}>{fmtMoney(0, "TJS")}</div>;
  return <>{entries.map(([cur, v], i) => <div key={cur} className={i === 0 ? cls : "money-more"}>{fmtMoney(v, cur)}</div>)}</>;
}

const money = (sums: Money | undefined) =>
  Object.entries(sums ?? {}).filter(([, v]) => Number(v)).map(([c, v]) => fmtMoney(v, c)).join(" · ") || "—";

export default function DebtorsPage() {
  const { can, settings, users, userName } = useAuth();
  const { t } = useI18n();
  const navigate = useNavigate();
  const { run } = useAction();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const dq = useDebounced(q);
  const tab = params.get("tab") ?? "";
  const region = params.get("region") ?? "";
  const user = params.get("user") ?? "";
  const [paying, setPaying] = useState<Debtor | null>(null);

  const set = (changes: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    setParams(next, { replace: true });
  };

  useEffect(() => {
    if ((params.get("q") ?? "") !== dq) set({ q: dq });
  }, [dq]); // eslint-disable-line react-hooks/exhaustive-deps

  const filters = { region, attached_user_id: user, q: dq };
  const soonView = tab === "soon";
  const list = useApi<Debtor[]>("/customers/debtors", {
    ...filters, view: soonView ? "soon" : undefined, bucket: !soonView && tab ? tab : undefined,
  });
  const summary = useApi<Summary>("/customers/debtors/summary", filters);
  const reloadAll = () => { list.reload(); summary.reload(); };

  const s = summary.data;
  const counts: Record<string, number | undefined> = {
    "": s?.count, soon: s?.soon.count, ...Object.fromEntries((s?.buckets ?? []).map((b) => [b.key, b.count])),
  };
  const filtered = Boolean(q || region || user);
  const clear = () => { setQ(""); setParams(new URLSearchParams(tab ? { tab } : {}), { replace: true }); };
  const exportCsv = () => run(() => api.download("/customers/debtors/export.csv", "debtors.csv", {
    ...filters, bucket: !soonView && tab ? tab : undefined, lang: currentLang(),
  }));
  const items = list.data ?? [];
  const maxOwner = Math.max(1, ...(s?.owners ?? []).map((o) => o.count));

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>{t("nav.debtors")} {s && <span className="count-pill danger">{s.count}</span>}</h1>
          <div className="sub">{t("debt.sub")}</div>
        </div>
        {can("export.data") && !soonView && (
          <button className="btn" onClick={exportCsv}><Icon name="download" size={16} /> {t("common.export")}</button>
        )}
      </div>

      <div className="pay-kpis">
        <div className="pay-kpi debt-total">
          <div className="pay-kpi-head">
            <span className="pay-kpi-ico"><Icon name="alert" size={18} /></span>
            <span className="label">{t("debt.total")}</span>
            {s && s.count > 0 && <span className="trend-pill down">{plural(s.count, "debt.debtors")}</span>}
          </div>
          {s ? <MoneyLines sums={s.sums} big /> : <div className="money-big">…</div>}
          {s && s.count > 0 && (
            <div className="debt-aging" aria-label={t("debt.aging")}>
              {s.buckets.filter((b) => b.count).map((b) => (
                <div key={b.key} style={{ flexGrow: b.count, background: BUCKET_COLOR[b.key] }} title={`${t(`debt.b.${b.key}`)}: ${b.count}`} />
              ))}
            </div>
          )}
          <div className="foot">
            {s && s.count > 0
              ? <>{t("debt.avg")}: <b>{plural(s.avg_days, "days.n")}</b> · {t("debt.oldest")}: <b>{plural(s.max_days, "days.n")}</b></>
              : t("debt.none")}
          </div>
        </div>

        <Link to="/payments?status=pending" className="pay-kpi pending">
          <div className="pay-kpi-head">
            <span className="pay-kpi-ico"><Icon name="clock" size={18} /></span>
            <span className="label">{t("debt.waiting")}</span>
            <span className="n-badge">{s?.pending.count ?? "·"}</span>
          </div>
          <MoneyLines sums={s?.pending.sums} />
          <div className="foot">{s && s.pending.count ? t("debt.waiting.hint", { n: s.pending.customers }) : t("debt.waiting.none")}</div>
        </Link>

        <button className={`pay-kpi soon${soonView ? " on" : ""}`} onClick={() => set({ tab: soonView ? "" : "soon" })}>
          <div className="pay-kpi-head">
            <span className="pay-kpi-ico"><Icon name="calendar" size={18} /></span>
            <span className="label">{t("debt.soon")}</span>
            <span className="n-badge">{s?.soon.count ?? "·"}</span>
          </div>
          <MoneyLines sums={s?.soon.sums} />
          <div className="foot">{t("debt.soon.hint")}</div>
        </button>
      </div>

      <div className="status-tabs six">
        {TABS.map((k) => (
          <button key={k || "all"} className={`status-tab d-${k === "" ? "all" : k === "soon" ? "soon" : k.replace("+", "p")}${tab === k ? " on" : ""}`}
            onClick={() => set({ tab: k })}>
            <span className="dot" />
            <span className="name">{k === "" ? t("common.all") : t(`debt.b.${k}`)}</span>
            <span className="n">{counts[k] ?? "·"}</span>
          </button>
        ))}
      </div>

      <div className="debt-layout">
        <div className="card inst-card">
          <div className="filters toolbar pay-toolbar">
            <div className="search-box">
              <Icon name="search" size={16} />
              <input className="input" placeholder={t("inst.search")} value={q} onChange={(e) => setQ(e.target.value)} />
              {q && <button className="clear-x" onClick={() => setQ("")} aria-label="clear"><Icon name="x" size={14} /></button>}
            </div>
            <select className="input" value={region} onChange={(e) => set({ region: e.target.value })}>
              <option value="">{t("filter.allRegions")}</option>
              {settings?.regions.map((r) => <option key={r}>{r}</option>)}
            </select>
            {users.length > 1 && (
              <select className="input" value={user} onChange={(e) => set({ user: e.target.value })}>
                <option value="">{t("filter.allUsers")}</option>
                {users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
              </select>
            )}
            {filtered && <button className="btn ghost sm" onClick={clear}><Icon name="x" size={14} /> {t("filter.reset")}</button>}
          </div>
          {list.error && <div className="card-pad"><ErrorBox error={list.error} /></div>}
          {list.loading && !list.data ? <Spinner /> : items.length ? (
            <div className="table-wrap">
              <table className="table inst-table debt-table">
                <thead>
                  <tr>
                    <th>{t("common.installation")}</th>
                    <th>{soonView ? t("debt.left") : t("debt.delay")}</th>
                    <th className="right">{t("debt.amount")}</th>
                    <th className="hide-md">{t("debt.lastPayment")}</th>
                    <th className="hide-md">{t("col.responsible")}</th>
                    <th aria-hidden />
                  </tr>
                </thead>
                <tbody>
                  {items.map((d) => {
                    const c = d.customer;
                    const owner = userName(c.attached_user_id);
                    const b = bucketOf(d.days_overdue);
                    return (
                      <tr key={c.id} className={`link${soonView ? "" : ` debt-${b.replace("+", "p")}`}`} onClick={() => navigate(`/installations/${c.id}`)}>
                        <td>
                          <div className="biz">
                            <Avatar name={c.business_name} />
                            <div className="biz-text">
                              <div className="title">{c.business_name}</div>
                              <div className="biz-meta">
                                {c.owner_name && <span>{c.owner_name}</span>}
                                {d.tariff_name && <span className="chip">{d.tariff_name}</span>}
                                {c.region && <span>{c.region}</span>}
                              </div>
                            </div>
                          </div>
                        </td>
                        <td className="nowrap">
                          {soonView ? (
                            <div className="age">
                              <span className="days-pill soon">{d.days_overdue >= 0 ? t("days.today") : plural(-d.days_overdue, "days.left")}</span>
                              <span className="due-left">{fmtDate(c.next_payment_at)}</span>
                            </div>
                          ) : (
                            <div className="age">
                              <span className="days-pill" style={{ "--c": BUCKET_COLOR[b] } as React.CSSProperties}>{plural(d.days_overdue, "days.n")}</span>
                              <div className="age-track"><div style={{ width: `${Math.min(100, (d.days_overdue / 90) * 100)}%`, background: BUCKET_COLOR[b] }} /></div>
                              <span className="due-left">{t("col.dueDate")}: {fmtDate(c.next_payment_at)}</span>
                            </div>
                          )}
                        </td>
                        <td className="right nowrap">
                          <div className="amount">{d.expected_amount ? fmtMoney(d.expected_amount, d.currency ?? "TJS") : <span className="muted">{t("debt.noPrice")}</span>}</div>
                          {d.pending && (
                            <div className="pend-chip" title={t("debt.waiting")}>
                              <Icon name="clock" size={11} /> {fmtMoney(d.pending.amount, d.pending.currency)}
                            </div>
                          )}
                        </td>
                        <td className="hide-md nowrap">
                          {d.last_payment ? (
                            <>
                              <div className="due-date">{fmtMoney(d.last_payment.amount, d.last_payment.currency)}</div>
                              <div className="due-left">{fmtDate(d.last_payment.paid_at)}</div>
                            </>
                          ) : <span className="muted small">{t("debt.neverPaid")}</span>}
                        </td>
                        <td className="hide-md">
                          {owner && owner !== "—" ? <span className="person"><Avatar name={owner} size={24} />{owner}</span> : <span className="muted">—</span>}
                        </td>
                        <td className="right nowrap" onClick={(e) => e.stopPropagation()}>
                          <div className="row-actions">
                            {c.phone && (
                              <a className="icon-x call" href={`tel:${c.phone}`} title={`${t("debt.call")}: ${c.phone}`} aria-label={t("debt.call")}>
                                <Icon name="phone" size={15} />
                              </a>
                            )}
                            {can("payments.create") && (
                              <button className="btn sm success" onClick={() => setPaying(d)}>
                                <Icon name="wallet" size={14} /> {t("debt.pay")}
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
          ) : (
            <div className="empty-state">
              <div className="empty-ico"><Icon name="check" size={28} /></div>
              <h3>{soonView ? t("debt.soon.empty") : t("debt.empty")}</h3>
              <p>{filtered || tab ? t("inst.empty.filtered") : t("debt.empty.hint")}</p>
            </div>
          )}
        </div>

        <aside className="card an-panel debt-side">
          <div className="an-panel-head">
            <h2>{t("debt.byOwner")}</h2>
            <div className="muted small">{t("debt.byOwner.sub")}</div>
          </div>
          {s && s.owners.length ? (
            <div className="owner-list">
              {s.owners.map((o) => {
                const name = o.user_id ? userName(o.user_id) : t("debt.noOwner");
                const on = Boolean(o.user_id) && user === String(o.user_id);
                return (
                  <button key={o.user_id ?? 0} className={`owner-row${on ? " on" : ""}`} disabled={!o.user_id}
                    onClick={() => set({ user: on ? "" : String(o.user_id) })}>
                    <Avatar name={name} size={32} />
                    <span className="owner-body">
                      <span className="owner-top"><b>{name}</b><span className="owner-n">{o.count}</span></span>
                      <span className="owner-sum">{money(o.sums)}</span>
                      <span className="hbar-track"><span style={{ width: `${(o.count / maxOwner) * 100}%` }} /></span>
                    </span>
                  </button>
                );
              })}
            </div>
          ) : <div className="muted small viz-empty">{t("debt.none")}</div>}
          {s && s.no_price > 0 && (
            <div className="debt-note"><Icon name="alert" size={14} /> {t("debt.noPrice.hint", { n: s.no_price })}</div>
          )}
        </aside>
      </div>

      {paying && (
        <PaymentModal customer={paying.customer} onClose={() => setPaying(null)} onSaved={() => { setPaying(null); reloadAll(); }} />
      )}
    </>
  );
}
