import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { InstallationForm, PaymentModal } from "../components/installations";
import { TaskList } from "../components/tasks";
import { Empty, ErrorBox, Modal, PaymentBadge, Spinner, SubBadge, useAction } from "../components/ui";
import { AUDIT_ACTIONS, CUST_STATUS, daysUntil, fmtDate, fmtDateTime, fmtMoney, PROVIDERS } from "../format";
import { useApi } from "../hooks";
import type { AuditRow, Customer, Page, Payment, Subscription, Tariff } from "../types";

function Hero({ c, subs }: { c: Customer; subs: Subscription[] }) {
  const days = daysUntil(c.next_payment_at);
  const current = subs.find((s) => new Date(s.starts_at) <= new Date() && new Date(s.ends_at) >= new Date()) ?? subs[0];
  let pct = 0;
  if (current) {
    const total = new Date(current.ends_at).getTime() - new Date(current.starts_at).getTime();
    const left = new Date(current.ends_at).getTime() - Date.now();
    pct = total > 0 ? Math.min(100, Math.max(0, (left / total) * 100)) : 0;
  }
  const title = {
    trial: "Sinov muddati",
    active: "Obuna faol",
    overdue: "To'lov muddati o'tgan",
    blocked: "Bloklangan",
  }[c.subscription_status];
  return (
    <div className={`sub-hero ${c.subscription_status}`}>
      <div className="grow">
        <div style={{ fontWeight: 650, fontSize: 15 }}>{title}</div>
        <div className="lbl">
          {c.next_payment_at ? `Keyingi to'lov: ${fmtDate(c.next_payment_at)}` : "To'lov sanasi belgilanmagan"}
          {current && !current.is_trial && ` · ${current.months} oylik obuna`}
        </div>
        {c.subscription_status !== "blocked" && <div className="progress"><div style={{ width: `${pct}%` }} /></div>}
      </div>
      {days !== null && c.subscription_status !== "blocked" && (
        <div style={{ textAlign: "right" }}>
          <div className="big">{Math.abs(days)}</div>
          <div className="lbl">{days >= 0 ? "kun qoldi" : "kun o'tdi"}</div>
        </div>
      )}
    </div>
  );
}

export default function InstallationDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { can, userName } = useAuth();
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

  const tariffName = (tid: number | null) => tariffs.data?.find((t) => t.id === tid)?.name ?? "—";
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
          <div className="small"><a onClick={() => navigate("/installations")} style={{ cursor: "pointer" }}>← Ustanovkalar</a></div>
          <h1 style={{ marginTop: 4 }}>{c.business_name}</h1>
          <div className="row sub">
            <SubBadge status={c.subscription_status} />
            <span>{CUST_STATUS[c.status]}</span>
            {c.product && <span className="pill">{c.product}</span>}
            {c.archived_at && <span className="badge muted">Arxivda</span>}
          </div>
        </div>
        {can("payments.create") && !c.archived_at && (
          <button className="btn primary" onClick={() => setPaying(true)}>To'lov qabul qilish</button>
        )}
        {can("customers.edit") && <button className="btn" onClick={() => setEditing(true)}>Tahrirlash</button>}
        {can("customers.edit") && !blocked && <button className="btn danger" onClick={() => setBlocking(true)}>Bloklash</button>}
        {can("customers.edit") && blocked && (
          <button className="btn" disabled={busy} onClick={() => act(`/customers/${c.id}/unblock`, {}, "Blokdan chiqarildi")}>Blokdan chiqarish</button>
        )}
        {can("customers.archive") && (
          <button className="btn ghost" disabled={busy}
            onClick={() => act(`/customers/${c.id}/${c.archived_at ? "unarchive" : "archive"}`, {}, c.archived_at ? "Arxivdan chiqarildi" : "Arxivlandi")}>
            {c.archived_at ? "Arxivdan chiqarish" : "Arxivlash"}
          </button>
        )}
      </div>

      <div className="detail-grid">
        <div className="stack">
          <Hero c={c} subs={subs.data ?? []} />

          <div className="card">
            <div className="card-head"><h2 className="grow">Obuna davrlari</h2></div>
            {subs.data?.length ? (
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Davr</th><th>Turi</th><th>Tarif</th><th className="right">Summa</th></tr></thead>
                  <tbody>
                    {subs.data.map((s) => (
                      <tr key={s.id}>
                        <td className="nowrap">{fmtDate(s.starts_at)} — {fmtDate(s.ends_at)}</td>
                        <td>{s.is_trial ? <span className="badge info">Sinov</span> : <span className="badge success">{s.months} oy</span>}</td>
                        <td>{s.is_trial ? "—" : tariffName(s.tariff_id)}</td>
                        <td className="right mono">{s.is_trial ? "—" : fmtMoney(s.amount, s.currency)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <Empty>Obuna davri yo'q</Empty>}
          </div>

          {can("payments.view") && (
            <div className="card">
              <div className="card-head"><h2 className="grow">To'lovlar</h2></div>
              {payments.data?.length ? (
                <div className="table-wrap">
                  <table className="table">
                    <thead><tr><th>Sana</th><th>Summa</th><th>Muddat</th><th>Usul</th><th>Holat</th><th>Tasdiqlagan</th><th /></tr></thead>
                    <tbody>
                      {payments.data.map((p) => (
                        <tr key={p.id}>
                          <td className="nowrap">{fmtDate(p.paid_at ?? p.created_at)}</td>
                          <td className="mono nowrap"><b>{fmtMoney(p.amount, p.currency)}</b></td>
                          <td>{p.months ? `${p.months} oy` : "—"}</td>
                          <td>{PROVIDERS[p.provider]}</td>
                          <td><PaymentBadge status={p.status} /></td>
                          <td>{p.confirmed_by_id ? userName(p.confirmed_by_id) : "—"}</td>
                          <td className="right nowrap">
                            {can("payments.confirm") && p.status === "pending" && (
                              <button className="btn sm success" disabled={busy}
                                onClick={async () => { if (await run(() => api.post(`/payments/${p.id}/confirm`), "Tasdiqlandi")) reloadAll(); }}>
                                Tasdiqlash
                              </button>
                            )}{" "}
                            {can("payments.confirm") && p.status !== "cancelled" && (
                              <button className="btn sm danger" disabled={busy}
                                onClick={async () => {
                                  const why = window.prompt("Bekor qilish sababi:");
                                  if (why === null) return;
                                  if (await run(() => api.post(`/payments/${p.id}/cancel`, { reason: why }), "Bekor qilindi")) reloadAll();
                                }}>
                                Bekor
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <Empty>To'lov hali yo'q</Empty>}
            </div>
          )}

          {can("tasks.view") && <TaskList customerId={c.id} title="Vazifalar" />}
        </div>

        <div className="stack">
          <div className="card card-pad">
            <h2 style={{ marginBottom: 14 }}>Ma'lumotlar</h2>
            <dl className="kv">
              <dt>Egasi</dt><dd>{c.owner_name ?? "—"}</dd>
              <dt>Telefon</dt><dd>{c.phone ? <a href={`tel:${c.phone}`}>{c.phone}</a> : "—"}</dd>
              <dt>Viloyat</dt><dd>{c.region ?? "—"}</dd>
              <dt>Manzil</dt><dd>{c.address ?? "—"}</dd>
              <dt>Biznes turi</dt><dd>{c.business_type ?? "—"}</dd>
              <dt>Mahsulot</dt><dd>{c.product ?? "—"}</dd>
              <dt>Tarif</dt><dd>{tariffName(c.tariff_id)}</dd>
              <dt>Ustanovka</dt><dd>{fmtDate(c.installed_at)}</dd>
              <dt>O'rnatgan</dt><dd>{userName(c.installed_by_id)}</dd>
              <dt>Qurilmalar</dt><dd>{c.devices_count ?? "—"}</dd>
              <dt>Filiallar</dt><dd>{c.branches_count ?? "—"}</dd>
              <dt>Mas'ul</dt><dd>{userName(c.attached_user_id)}</dd>
              <dt>Bito ID</dt><dd>{c.bito_id ?? "—"}</dd>
              <dt>Telegram ID</dt><dd>{c.tg_id ?? "—"}</dd>
              <dt>Kiritilgan</dt><dd>{fmtDateTime(c.created_at)}</dd>
            </dl>
            {c.notes && <div className="timeline" style={{ marginTop: 14 }}><div className="note">{c.notes}</div></div>}
          </div>

          {history.data && (
            <div className="card card-pad">
              <h2 style={{ marginBottom: 14 }}>O'zgarishlar tarixi</h2>
              <ul className="timeline">
                {history.data.items.map((h) => (
                  <li key={h.id}>
                    <div><b>{AUDIT_ACTIONS[h.action] ?? h.action}</b></div>
                    <div className="small muted">{h.actor_id === null ? "Tizim" : userName(h.actor_id)}</div>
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
      {paying && <PaymentModal customer={c} onClose={() => setPaying(false)} onSaved={() => { setPaying(false); reloadAll(); }} />}
      {blocking && (
        <Modal title="Ustanovkani bloklash" onClose={() => setBlocking(false)}
          footer={
            <>
              <button className="btn" onClick={() => setBlocking(false)}>Bekor qilish</button>
              <button className="btn danger" disabled={busy}
                onClick={async () => { if (await act(`/customers/${c.id}/block`, { reason }, "Bloklandi")) setBlocking(false); }}>
                Bloklash
              </button>
            </>
          }>
          <label className="field">
            <span>Sabab</span>
            <textarea className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Masalan: 2 oy to'lamadi" />
          </label>
        </Modal>
      )}
    </>
  );
}
