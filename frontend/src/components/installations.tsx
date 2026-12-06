import { useMemo, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { daysLabel, daysUntil, fmtDate, fmtMoney, fromDateInput, PROVIDERS, toDateInput } from "../format";
import { useApi } from "../hooks";
import type { Customer, Payment, Tariff } from "../types";
import { Field, Modal, SubBadge, useAction } from "./ui";

/* ------------------------------------------------------ installation form */

type FormState = Record<string, string>;

const FIELDS = [
  "business_name", "owner_name", "phone", "region", "address", "business_type", "product",
  "devices_count", "branches_count", "attached_user_id", "installed_by_id", "bito_id", "tg_id", "notes",
] as const;

function toForm(c?: Customer): FormState {
  const f: FormState = {};
  for (const k of FIELDS) {
    const v = c ? (c as unknown as Record<string, unknown>)[k] : undefined;
    f[k] = v === null || v === undefined ? "" : String(v);
  }
  f.installed_at = toDateInput(c?.installed_at ?? new Date().toISOString());
  f.next_payment_at = toDateInput(c?.next_payment_at);
  return f;
}

const NUMERIC = new Set(["devices_count", "branches_count", "attached_user_id", "installed_by_id", "tg_id"]);

function toPayload(f: FormState): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const k of FIELDS) {
    const v = f[k].trim();
    out[k] = v === "" ? null : NUMERIC.has(k) ? Number(v) : v;
  }
  out.installed_at = fromDateInput(f.installed_at);
  return out;
}

export function InstallationForm({ customer, onClose, onSaved }: {
  customer?: Customer; onClose: () => void; onSaved: (c: Customer) => void;
}) {
  const { settings, users, me, can } = useAuth();
  const [f, setF] = useState<FormState>(() => toForm(customer));
  const { busy, run } = useAction();
  const set = (k: string) => (e: { target: { value: string } }) => setF((s) => ({ ...s, [k]: e.target.value }));
  const trialDays = settings?.trial_days ?? 14;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const payload = toPayload(f);
    if (!payload.attached_user_id) delete payload.attached_user_id;
    if (!payload.installed_by_id) delete payload.installed_by_id;
    if (customer) {
      if (f.next_payment_at !== toDateInput(customer.next_payment_at)) {
        payload.next_payment_at = fromDateInput(f.next_payment_at);
      }
      const saved = await run(() => api.patch<Customer>(`/customers/${customer.id}`, payload), "Saqlandi");
      if (saved) onSaved(saved);
    } else {
      const saved = await run(() => api.post<Customer>("/customers", payload), "Ustanovka qo'shildi");
      if (saved) onSaved(saved);
    }
  };

  const trialEnd = useMemo(() => {
    if (!f.installed_at) return null;
    const d = new Date(`${f.installed_at}T12:00:00+05:00`);
    d.setDate(d.getDate() + trialDays);
    return d.toISOString();
  }, [f.installed_at, trialDays]);

  const activeUsers = users.filter((u) => u.is_active);
  const userOptions = activeUsers.length ? activeUsers : me ? [me.user] : [];

  return (
    <Modal wide title={customer ? "Ustanovkani tahrirlash" : "Yangi ustanovka"} onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose}>Bekor qilish</button>
          <button className="btn primary" form="installation-form" disabled={busy}>Saqlash</button>
        </>
      }>
      <form id="installation-form" className="form-grid" onSubmit={submit}>
        <Field label="Biznes nomi" required full>
          <input className="input" value={f.business_name} onChange={set("business_name")} required autoFocus
            placeholder="Masalan: Baraka Market" />
        </Field>
        <Field label="Egasi (F.I.Sh.)">
          <input className="input" value={f.owner_name} onChange={set("owner_name")} />
        </Field>
        <Field label="Telefon">
          <input className="input" value={f.phone} onChange={set("phone")} placeholder="+998 90 123 45 67" />
        </Field>
        <Field label="Viloyat">
          <select className="input" value={f.region} onChange={set("region")}>
            <option value="">—</option>
            {settings?.regions.map((r) => <option key={r}>{r}</option>)}
          </select>
        </Field>
        <Field label="Manzil">
          <input className="input" value={f.address} onChange={set("address")} />
        </Field>
        <Field label="Mahsulot">
          <select className="input" value={f.product} onChange={set("product")}>
            <option value="">—</option>
            {settings?.products.map((p) => <option key={p}>{p}</option>)}
          </select>
        </Field>
        <Field label="Biznes turi">
          <input className="input" value={f.business_type} onChange={set("business_type")} placeholder="Do'kon, dorixona, kafe…" />
        </Field>
        <Field label="Ustanovka sanasi" required
          hint={!customer && trialEnd ? `Sinov muddati (${trialDays} kun) ${fmtDate(trialEnd)} gacha` : undefined}>
          <input className="input" type="date" value={f.installed_at} onChange={set("installed_at")} required />
        </Field>
        {customer && (
          <Field label="Keyingi to'lov sanasi" hint="Faqat xatoni tuzatish uchun o'zgartiring">
            <input className="input" type="date" value={f.next_payment_at} onChange={set("next_payment_at")} />
          </Field>
        )}
        <Field label="Kassa / qurilmalar soni">
          <input className="input" type="number" min={0} value={f.devices_count} onChange={set("devices_count")} />
        </Field>
        <Field label="Filiallar soni">
          <input className="input" type="number" min={0} value={f.branches_count} onChange={set("branches_count")} />
        </Field>
        <Field label="O'rnatgan xodim">
          <select className="input" value={f.installed_by_id} onChange={set("installed_by_id")}>
            <option value="">{customer ? "—" : "Men"}</option>
            {userOptions.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </select>
        </Field>
        <Field label="Mas'ul xodim">
          <select className="input" value={f.attached_user_id} onChange={set("attached_user_id")}
            disabled={!!customer && !can("customers.edit")}>
            {!customer && <option value="">Men</option>}
            {userOptions.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </select>
        </Field>
        <Field label="Bito ID">
          <input className="input" value={f.bito_id} onChange={set("bito_id")} />
        </Field>
        <Field label="Telegram ID">
          <input className="input" value={f.tg_id} onChange={set("tg_id")} inputMode="numeric" />
        </Field>
        <Field label="Izoh" full>
          <textarea className="input" value={f.notes} onChange={set("notes")} />
        </Field>
      </form>
    </Modal>
  );
}

/* ----------------------------------------------------------- payment modal */

function addMonths(d: Date, months: number): Date {
  const r = new Date(d);
  const day = r.getDate();
  r.setDate(1);
  r.setMonth(r.getMonth() + months);
  const last = new Date(r.getFullYear(), r.getMonth() + 1, 0).getDate();
  r.setDate(Math.min(day, last));
  return r;
}

export function PaymentModal({ customer, onClose, onSaved }: {
  customer: Customer; onClose: () => void; onSaved: (p: Payment) => void;
}) {
  const { can } = useAuth();
  const tariffs = useApi<Tariff[]>("/tariffs");
  const plans = (tariffs.data ?? []).filter((t) => t.months > 0 && !t.is_trial);
  const [tariffId, setTariffId] = useState<number | null>(customer.tariff_id);
  const [amount, setAmount] = useState("");
  const [provider, setProvider] = useState("manual");
  const [paidAt, setPaidAt] = useState(toDateInput(new Date().toISOString()));
  const [url, setUrl] = useState("");
  const [note, setNote] = useState("");
  const [confirm, setConfirm] = useState(can("payments.confirm"));
  const { busy, run } = useAction();

  const plan = plans.find((p) => p.id === tariffId) ?? null;

  const pick = (t: Tariff) => {
    setTariffId(t.id);
    if (Number(t.price) > 0) setAmount(String(Number(t.price)));
  };

  const newDue = useMemo(() => {
    if (!plan || !paidAt) return null;
    const paid = new Date(`${paidAt}T12:00:00+05:00`);
    const due = customer.next_payment_at ? new Date(customer.next_payment_at) : null;
    const base = due && due > paid ? due : paid;
    return addMonths(base, plan.months).toISOString();
  }, [plan, paidAt, customer.next_payment_at]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const p = await run(
      () =>
        api.post<Payment>(`/customers/${customer.id}/payments`, {
          amount,
          tariff_id: tariffId,
          provider,
          paid_at: fromDateInput(paidAt),
          payment_url: url || null,
          note: note || null,
          confirm,
        }),
      confirm ? "To'lov qabul qilindi, obuna uzaytirildi" : "To'lov kiritildi, tasdiqlash kutilmoqda",
    );
    if (p) onSaved(p);
  };

  return (
    <Modal wide title={`Obuna to'lovi — ${customer.business_name}`} onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose}>Bekor qilish</button>
          <button className="btn primary" form="payment-form" disabled={busy || !plan || !amount}>
            {confirm ? "Qabul qilish" : "Kiritish"}
          </button>
        </>
      }>
      <form id="payment-form" className="stack" onSubmit={submit}>
        <div>
          <div className="field"><span>Obuna muddati</span></div>
          <div className="plans" style={{ marginTop: 6 }}>
            {plans.map((t) => (
              <button type="button" key={t.id} className={`plan${t.id === tariffId ? " selected" : ""}`} onClick={() => pick(t)}>
                <div className="m">{t.months}</div>
                <div className="small muted">oy</div>
                <div className="p">{Number(t.price) > 0 ? fmtMoney(t.price, t.currency) : "narx kiritilmagan"}</div>
              </button>
            ))}
          </div>
          {plans.length === 0 && <div className="muted small">Tariflar yo'q. Sozlamalar → Tariflar bo'limida qo'shing.</div>}
        </div>
        <div className="form-grid">
          <Field label="Summa" required>
            <input className="input" type="number" min={1} step="any" value={amount} onChange={(e) => setAmount(e.target.value)} required />
          </Field>
          <Field label="To'lov usuli">
            <select className="input" value={provider} onChange={(e) => setProvider(e.target.value)}>
              {Object.entries(PROVIDERS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </Field>
          <Field label="To'langan sana">
            <input className="input" type="date" value={paidAt} onChange={(e) => setPaidAt(e.target.value)} />
          </Field>
          {provider !== "manual" ? (
            <Field label="To'lov havolasi">
              <input className="input" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" />
            </Field>
          ) : <div />}
          <Field label="Izoh" full>
            <input className="input" value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
        </div>
        {newDue && (
          <div className="card card-pad" style={{ background: "var(--accent-50)", borderColor: "transparent" }}>
            Hozirgi muddat: <b>{fmtDate(customer.next_payment_at)}</b> → yangi muddat: <b>{fmtDate(newDue)}</b>
            {customer.next_payment_at && daysUntil(customer.next_payment_at)! > 0 && (
              <div className="small muted">Qolgan kunlar saqlanadi: muddat hozirgi sanadan uzaytiriladi.</div>
            )}
          </div>
        )}
        {can("payments.confirm") && (
          <label className="check">
            <input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />
            Darhol tasdiqlash (obuna shu zahoti uzaytiriladi)
          </label>
        )}
      </form>
    </Modal>
  );
}

/* --------------------------------------------------------- customer table */

export function CustomerTable({ items, showDue = true }: { items: Customer[]; showDue?: boolean }) {
  const navigate = useNavigate();
  const { userName } = useAuth();
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th>Biznes</th>
            <th>Telefon</th>
            <th>Viloyat</th>
            <th>Holat</th>
            {showDue && <th>To'lov sanasi</th>}
            <th>Mas'ul</th>
          </tr>
        </thead>
        <tbody>
          {items.map((c) => {
            const d = daysUntil(c.next_payment_at);
            return (
              <tr key={c.id} className="link" onClick={() => navigate(`/installations/${c.id}`)}>
                <td>
                  <div className="title">{c.business_name}</div>
                  <div className="small muted">{c.owner_name ?? ""}{c.product ? ` · ${c.product}` : ""}</div>
                </td>
                <td className="nowrap">{c.phone ?? "—"}</td>
                <td>{c.region ?? "—"}</td>
                <td><SubBadge status={c.subscription_status} /></td>
                {showDue && (
                  <td className="nowrap">
                    {fmtDate(c.next_payment_at)}
                    <div className={`small ${d !== null && d < 0 ? "" : "muted"}`} style={d !== null && d < 0 ? { color: "var(--danger)" } : undefined}>
                      {daysLabel(c.next_payment_at)}
                    </div>
                  </td>
                )}
                <td>{userName(c.attached_user_id)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
