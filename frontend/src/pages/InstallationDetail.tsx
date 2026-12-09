import { useState } from "react";
import { promptDialog } from "../components/dialogs";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { InstallationForm, PaymentModal } from "../components/installations";
import { DealCard } from "../components/contract";
import { TaskList } from "../components/tasks";
import { Empty, ErrorBox, Icon, Modal, PaymentBadge, Spinner, SubBadge, useAction } from "../components/ui";
import { auditLabel, daysUntil, fmtDate, fmtDateTime, fmtMoney, plural, productLabel, regionLabel, tariffLabel } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import type { AuditRow, Customer, Page, Payment, Subscription, Tariff } from "../types";
import { PhoneLine } from "../components/phone";
import { useAccountNames } from "../components/paycard";
import { PayLinksModal } from "../components/paylinks";
import { ReceiptCell } from "../components/receipt";

function Hero({ c, subs }: { c: Customer; subs: Subscription[] }) {
  const { t } = useI18n();
  const days = daysUntil(c.next_payment_at);
  const current = subs.find((s) => new Date(s.starts_at) <= new Date() && new Date(s.ends_at) >= new Date()) ?? subs[0];
  let pct = 0;
  if (current) {
    const total = new Date(current.ends_at).getTime() - new Date(current.starts_at).getTime();
    const left = new Date(current.ends_at).getTime() - Date.now();
    pct = total > 0 ? Math.min(100, Math.max(0, (left / total) * 100)) : 0;
  }
  const title = t(`hero.${c.subscription_status}`);
  return (
    <div className={`sub-hero ${c.subscription_status}`}>
      <div className="grow">
        <div style={{ fontWeight: 650, fontSize: 15 }}>{title}</div>
        <div className="lbl">
          {c.next_payment_at ? t("hero.next", { date: fmtDate(c.next_payment_at) }) : t("hero.noDate")}
          {current && !current.is_trial && ` · ${t("hero.plan", { n: current.months })}`}
        </div>
        {c.subscription_status !== "blocked" && <div className="progress"><div style={{ width: `${pct}%` }} /></div>}
      </div>
      {days !== null && c.subscription_status !== "blocked" && (
        <div style={{ textAlign: "right" }}>
          <div className="big">{Math.abs(days)}</div>
          <div className="lbl">{days >= 0 ? t("hero.daysLeft") : t("hero.daysPast")}</div>
        </div>
      )}
    </div>
  );
}

export default function InstallationDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { can, userName } = useAuth();
  const { t } = useI18n();
  const accName = useAccountNames();
  const [linkFor, setLinkFor] = useState<number | null>(null);
  const customer = useApi<Customer>(`/customers/${id}`);
  const subs = useApi<Subscription[]>(`/customers/${id}/subscriptions`);
  const payments = useApi<Payment[]>(can("payments.view") ? `/customers/${id}/payments` : null);
  const tariffs = useApi<Tariff[]>("/tariffs", { include_inactive: true });
  const history = useApi<Page<AuditRow>>(can("audit.view") ? "/audit" : null, { entity_type: "customers", entity_id: id, limit: 20 });
  const [editing, setEditing] = useState(false);
  const [paying, setPaying] = useState(false);
  const [blocking, setBlocking] = useState(false);
  const [reason, setReason] = useState("");
  const { busy, run } = useAction();

  if (customer.loading && !customer.data) return <Spinner />;
  if (customer.error) return <ErrorBox error={customer.error} />;
  const c = customer.data;
  if (!c) return null;

  const tariffName = (tid: number | null) => { const x = tariffs.data?.find((y) => y.id === tid); return x ? tariffLabel(x.name, x.months) : "—"; };
  const reloadAll = () => {
    customer.reload();
    subs.reload();
    payments.reload();
    history.reload();
  };

  const act = async (path: string, body: unknown, msg: string) => {
    const r = await run(() => api.post<Customer>(path, body), msg);
    if (r) reloadAll();
    return r;
  };

  const blocked = c.status === "blocked" || c.subscription_status === "blocked";

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <div className="small"><a onClick={() => navigate("/installations")} style={{ cursor: "pointer" }}>← {t("nav.installations")}</a></div>
          <h1 style={{ marginTop: 4 }}>{c.business_name}</h1>
          <div className="row sub">
            <SubBadge status={c.subscription_status} />
            <span>{t(`cust.${c.status}`)}</span>
            {c.product && <span className="pill">{productLabel(c.product)}</span>}
            {c.archived_at && <span className="badge muted">{t("common.archived")}</span>}
          </div>
        </div>
        {can("payments.create") && !c.archived_at && (
          <button className="btn primary" onClick={() => setPaying(true)}>{t("pay.accept")}</button>
        )}
        {can("customers.edit") && <button className="btn" onClick={() => setEditing(true)}>{t("common.edit")}</button>}
        {can("customers.edit") && !blocked && <button className="btn danger" onClick={() => setBlocking(true)}>{t("inst.block")}</button>}
        {can("customers.edit") && blocked && (
          <button className="btn" disabled={busy} onClick={() => act(`/customers/${c.id}/unblock`, {}, t("inst.unblocked"))}>{t("inst.unblock")}</button>
        )}
        {can("customers.archive") && (
          <button className="btn ghost" disabled={busy}
            onClick={() => act(`/customers/${c.id}/${c.archived_at ? "unarchive" : "archive"}`, {}, c.archived_at ? t("common.unarchived") : t("common.archivedToast"))}>
            {c.archived_at ? t("common.unarchive") : t("common.archive")}
          </button>
        )}
      </div>

      <div className="detail-grid">
        <div className="stack">
          <Hero c={c} subs={subs.data ?? []} />

          <div className="card">
            <div className="card-head"><h2 className="grow">{t("inst.periods")}</h2></div>
            {subs.data?.length ? (
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>{t("inst.period")}</th><th>{t("inst.kind")}</th><th>{t("inst.tariff")}</th><th className="right">{t("pay.amount")}</th></tr></thead>
                  <tbody>
                    {subs.data.map((s) => (
                      <tr key={s.id}>
                        <td className="nowrap">{fmtDate(s.starts_at)} — {fmtDate(s.ends_at)}</td>
                        <td>{s.is_trial ? <span className="badge info">{t("sub.trial")}</span> : <span className="badge success">{plural(s.months ?? 0, "months.n")}</span>}
                          {!s.is_trial && (s.bonus_months ?? 0) > 0 && <span className="badge bonus">+{s.bonus_months} {t("pay.bonus")}</span>}</td>
                        <td>{s.is_trial ? "—" : tariffName(s.tariff_id)}</td>
                        <td className="right mono">{s.is_trial ? "—" : fmtMoney(s.amount, s.currency)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <Empty>{t("inst.noPeriods")}</Empty>}
          </div>

          {can("payments.view") && (
            <div className="card">
              <div className="card-head"><h2 className="grow">{t("nav.payments")}</h2></div>
              {payments.data?.length ? (
                <div className="table-wrap">
                  <table className="table">
                    <thead><tr><th>{t("common.date")}</th><th>{t("pay.amount")}</th><th>{t("pay.period")}</th><th>{t("pay.method")}</th><th>{t("col.status")}</th><th>{t("pay.confirmedBy")}</th><th /></tr></thead>
                    <tbody>
                      {payments.data.map((p) => (
                        <tr key={p.id}>
                          <td className="nowrap">{fmtDate(p.paid_at ?? p.created_at)}</td>
                          <td className="mono nowrap"><b>{fmtMoney(p.amount, p.currency)}</b><div><ReceiptCell p={p} onChanged={reloadAll} /></div></td>
                          <td>{p.kind === "installation" ? <span className="chip kind-inst">{t("pay.kind.installation")}</span> : p.months ? <>{plural(p.months, "months.n")}{(p.bonus_months ?? 0) > 0 && <span className="badge bonus">+{p.bonus_months} {t("pay.bonus")}</span>}</> : "—"}</td>
                          <td>{t(`provider.${p.provider}`)}{accName(p.account_id) && <div className="pay-acc">{accName(p.account_id)}</div>}</td>
                          <td><PaymentBadge status={p.status} /></td>
                          <td>{p.confirmed_by_id ? userName(p.confirmed_by_id) : "—"}</td>
                          <td className="right nowrap">
                            {p.status === "pending" && (
                              <button className="btn sm" onClick={() => setLinkFor(p.id)} title={t("pl.title")}><Icon name="external" size={13} /> {t("pl.short")}</button>
                            )}{" "}
                            {can("payments.confirm") && p.status === "pending" && (
                              <button className="btn sm success" disabled={busy}
                                onClick={async () => { if (await run(() => api.post(`/payments/${p.id}/confirm`), t("pay.confirmed.toast"))) reloadAll(); }}>
                                {t("pay.confirm")}
                              </button>
                            )}{" "}
                            {can("payments.confirm") && p.status !== "cancelled" && (
                              <button className="btn sm danger" disabled={busy}
                                onClick={async () => {
                                  const why = await promptDialog(t("pay.cancelReason"), { title: t("pay.cancelTitle"), danger: true, ok: t("pay.cancelGo") });
                                  if (why === null) return;
                                  if (await run(() => api.post(`/payments/${p.id}/cancel`, { reason: why }), t("pay.cancelled.toast"))) reloadAll();
                                }}>
                                {t("common.cancel")}
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <Empty>{t("inst.noPayments")}</Empty>}
            </div>
          )}

          {can("tasks.view") && <TaskList customerId={c.id} title={t("nav.tasks")} />}
        </div>

        <div className="stack">
          <DealCard customer={c} onChanged={reloadAll} />
          <div className="card card-pad">
            <h2 style={{ marginBottom: 14 }}>{t("inst.info")}</h2>
            <dl className="kv">
              <dt>{t("f.ownerName")}</dt><dd>{c.owner_name ?? "—"}</dd>
              <dt>{t("f.phone")}</dt><dd><PhoneLine phone={c.phone} /></dd>
              <dt>{t("f.region")}</dt><dd>{regionLabel(c.region)}</dd>
              <dt>{t("f.address")}</dt><dd>{c.address ?? "—"}</dd>
              <dt>{t("f.businessType")}</dt><dd>{c.business_type ?? "—"}</dd>
              <dt>{t("f.product")}</dt><dd>{productLabel(c.product)}</dd>
              <dt>{t("inst.tariff")}</dt><dd>{tariffName(c.tariff_id)}</dd>
              <dt>{t("f.installedAt")}</dt><dd>{fmtDate(c.installed_at)}</dd>
              <dt>{t("f.installedBy")}</dt><dd>{userName(c.installed_by_id)}</dd>
              <dt>{t("f.users")}</dt><dd>{c.users_count ?? "—"}</dd>
              <dt>{t("f.devices")}</dt><dd>{c.devices_count ?? "—"}</dd>
              <dt>{t("f.branches")}</dt><dd>{c.branches_count ?? "—"}</dd>
              <dt>{t("col.responsible")}</dt><dd>{userName(c.attached_user_id)}</dd>
              <dt>{t("f.bitoId")}</dt><dd>{c.bito_id ?? "—"}</dd>
              <dt>{t("f.tgId")}</dt><dd>{c.tg_id ?? "—"}</dd>
              <dt>{t("common.createdAt")}</dt><dd>{fmtDateTime(c.created_at)}</dd>
            </dl>
            {c.notes && <div className="timeline" style={{ marginTop: 14 }}><div className="note">{c.notes}</div></div>}
          </div>

          {history.data && (
            <div className="card card-pad">
              <h2 style={{ marginBottom: 14 }}>{t("inst.history")}</h2>
              <ul className="timeline">
                {history.data.items.map((h) => (
                  <li key={h.id}>
                    <div><b>{auditLabel(h.action)}</b></div>
                    <div className="small muted">{h.actor_id === null ? t("common.system") : userName(h.actor_id)}</div>
                    <div className="when">{fmtDateTime(h.created_at)}</div>
                    {h.after && Object.keys(h.after).length > 0 && h.action !== "customer.create" && (
                      <div className="small muted">{Object.keys(h.after).join(", ")}</div>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>

      {editing && <InstallationForm customer={c} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); reloadAll(); }} />}
      {linkFor !== null && <PayLinksModal paymentId={linkFor} onClose={() => { setLinkFor(null); reloadAll(); }} />}
      {paying && <PaymentModal customer={c} onClose={() => setPaying(false)} onSaved={() => { setPaying(false); reloadAll(); }} />}
      {blocking && (
        <Modal title={t("inst.blockTitle")} onClose={() => setBlocking(false)}
          footer={
            <>
              <button className="btn" onClick={() => setBlocking(false)}>{t("common.cancel")}</button>
              <button className="btn danger" disabled={busy}
                onClick={async () => { if (await act(`/customers/${c.id}/block`, { reason }, t("inst.blocked"))) setBlocking(false); }}>
                {t("inst.block")}
              </button>
            </>
          }>
          <label className="field">
            <span>{t("common.reason")}</span>
            <textarea className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("inst.blockReason.ph")} />
          </label>
        </Modal>
      )}
    </>
  );
}
