import { useMemo, useState, type FormEvent } from "react";
import { RegionFields } from "./region";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { AccountSelect } from "./paycard";
import { useAuth } from "../auth";
import { PayLinksModal } from "./paylinks";
import { FilePick } from "./filepick";
import { CURRENCIES, daysLabel, GATEWAY_KEYS, daysUntil, fmtDate, fmtMoney, fromDateInput, priceIn, PROVIDER_KEYS, productLabel, regionLabel, toDateInput } from "../format";
import { useI18n } from "../i18n";
import { useApi } from "../hooks";
import type { Customer, Payment, Tariff } from "../types";
import { Field, Icon, Modal, SubBadge, useAction, useToast } from "./ui";
import { checkDeal, ContractFields, emptyContract, feeExtras, InstallFeeField, parseAmount, saveContract, type ContractDraft, type FeeDraft } from "./contract";
import { PhoneActions, PhoneInput } from "./phone";

/* ---------------------------------------------------------- currency pick */

export function CurrencySwitch({ value, onChange }: { value: string; onChange: (c: string) => void }) {
  const { settings } = useAuth();
  const list = settings?.currencies?.length ? settings.currencies : [...CURRENCIES];
  return (
    <div className="seg" role="group">
      {list.map((c) => (
        <button type="button" key={c} className={c === value ? "on" : ""} onClick={() => onChange(c)}>
          {c === "USD" ? "$ USD" : c === "UZS" ? "UZS so'm" : "TJS"}
        </button>
      ))}
    </div>
  );
}

/* ------------------------------------------------------ installation form */

type FormState = Record<string, string>;

const FIELDS = [
  "business_name", "owner_name", "phone", "region", "address", "business_type", "product",
  "devices_count", "users_count", "branches_count", "attached_user_id", "installed_by_id", "bito_id", "tg_id", "notes", "currency",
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

const NUMERIC = new Set(["devices_count", "users_count", "branches_count", "attached_user_id", "installed_by_id", "tg_id"]);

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
  const { t } = useI18n();
  const [f, setF] = useState<FormState>(() => {
    const init = toForm(customer);
    if (!init.currency) init.currency = settings?.default_currency ?? "TJS";
    return init;
  });
  const { busy, run } = useAction();
  const toast = useToast();
  const set = (k: string) => (e: { target: { value: string } }) => setF((s) => ({ ...s, [k]: e.target.value }));
  const trialDays = settings?.trial_days ?? 14;
  const [fee, setFee] = useState<FeeDraft>({ amount: "", currency: f.currency || "TJS" });
  const [deal, setDeal] = useState<ContractDraft>(() => emptyContract(f.currency || "TJS"));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const payload = toPayload(f);
    if (!payload.attached_user_id) delete payload.attached_user_id;
    if (!payload.installed_by_id) delete payload.installed_by_id;
    if (customer) {
      if (f.next_payment_at !== toDateInput(customer.next_payment_at)) {
        payload.next_payment_at = fromDateInput(f.next_payment_at);
      }
      const saved = await run(() => api.patch<Customer>(`/customers/${customer.id}`, payload), t("common.saved"));
      if (saved) onSaved(saved);
    } else {
      const problem = checkDeal(fee, deal, t);
      if (problem) return toast(problem, true);
      payload.install_fee = parseAmount(fee.amount);
      payload.install_fee_currency = fee.currency;
      Object.assign(payload, feeExtras(fee));
      const saved = await run(() => api.post<Customer>("/customers", payload), t("inst.added"));
      if (saved) {
        if (deal.has === "yes") await run(() => saveContract(saved.id, deal));
        onSaved(saved);
      }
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
    <Modal wide title={customer ? t("inst.edit") : t("inst.new")} onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn primary" form="installation-form" disabled={busy}>{t("common.save")}</button>
        </>
      }>
      <form id="installation-form" className="form-grid" onSubmit={submit}>
        <Field label={t("f.businessName")} required full>
          <input className="input" value={f.business_name} onChange={set("business_name")} required autoFocus
            placeholder={t("f.businessName.ph")} />
        </Field>
        <Field label={t("f.ownerName")}>
          <input className="input" value={f.owner_name} onChange={set("owner_name")} />
        </Field>
        <Field label={t("f.phone")}>
          <PhoneInput value={f.phone} onChange={(v) => setF((s) => ({ ...s, phone: v }))} />
        </Field>
        <RegionFields value={f.region} onChange={(v) => setF((s) => ({ ...s, region: v }))} />
        <Field label={t("f.address")}>
          <input className="input" value={f.address} onChange={set("address")} />
        </Field>
        <Field label={t("f.product")}>
          <select className="input" value={f.product} onChange={set("product")}>
            <option value="">—</option>
            {settings?.products.map((p) => <option key={p} value={p}>{productLabel(p)}</option>)}
          </select>
        </Field>
        <Field label={t("f.currency")} hint={t("f.currency.hint")}>
          <CurrencySwitch value={f.currency} onChange={(c) => setF((s) => ({ ...s, currency: c }))} />
        </Field>
        <Field label={t("f.businessType")}>
          <input className="input" value={f.business_type} onChange={set("business_type")} placeholder={t("f.businessType.ph")} />
        </Field>
        <Field label={t("f.installedAt")} required
          hint={!customer && trialEnd ? t("f.trialHint", { days: trialDays, date: fmtDate(trialEnd) }) : undefined}>
          <input className="input" type="date" value={f.installed_at} onChange={set("installed_at")} required />
        </Field>
        {customer && (
          <Field label={t("f.nextPayment")} hint={t("f.nextPayment.hint")}>
            <input className="input" type="date" value={f.next_payment_at} onChange={set("next_payment_at")} />
          </Field>
        )}
        <Field label={t("f.users")} hint={t("f.users.hint", { n: settings?.users_included ?? 3 })}>
          <input className="input" type="number" min={0} value={f.users_count} onChange={set("users_count")} />
        </Field>
        <Field label={t("f.devices")}>
          <input className="input" type="number" min={0} value={f.devices_count} onChange={set("devices_count")} />
        </Field>
        <Field label={t("f.branches")}>
          <input className="input" type="number" min={0} value={f.branches_count} onChange={set("branches_count")} />
        </Field>
        <Field label={t("f.installedBy")}>
          <select className="input" value={f.installed_by_id} onChange={set("installed_by_id")}>
            <option value="">{customer ? "—" : t("common.me")}</option>
            {userOptions.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </select>
        </Field>
        <Field label={t("f.responsible")}>
          <select className="input" value={f.attached_user_id} onChange={set("attached_user_id")}
            disabled={!!customer && !can("customers.edit")}>
            {!customer && <option value="">{t("common.me")}</option>}
            {userOptions.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </select>
        </Field>
        <Field label={t("f.bitoId")}>
          <input className="input" value={f.bito_id} onChange={set("bito_id")} />
        </Field>
        <Field label={t("f.tgId")}>
          <input className="input" value={f.tg_id} onChange={set("tg_id")} inputMode="numeric" />
        </Field>
        <Field label={t("f.notes")} full>
          <textarea className="input" value={f.notes} onChange={set("notes")} />
        </Field>
        {!customer && (
          <div className="deal-stack">
            <InstallFeeField value={fee} onChange={setFee} />
            <ContractFields value={deal} onChange={setDeal} />
          </div>
        )}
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

type PlanCost = {
  tariff_id: number; months: number; bonus_months: number; total: string | number | null; currency: string;
  base?: string | number; users?: number; users_included?: number; extra_users?: number;
  per_user_month?: string | number; per_user_auto?: boolean; extra?: string | number;
};

export function PaymentModal({ customer, onClose, onSaved }: {
  customer: Customer; onClose: () => void; onSaved: (p: Payment) => void;
}) {
  const { can } = useAuth();
  const { t } = useI18n();
  const tariffs = useApi<Tariff[]>("/tariffs");
  const plans = (tariffs.data ?? []).filter((x) => x.months > 0 && !x.is_trial);
  const { settings } = useAuth();
  const [tariffId, setTariffId] = useState<number | null>(customer.tariff_id);
  const [currency, setCurrency] = useState<string>(customer.currency || settings?.default_currency || "TJS");
  const [provider, setProvider] = useState("manual");
  const [paidAt, setPaidAt] = useState(toDateInput(new Date().toISOString()));
  const [url, setUrl] = useState("");
  const [note, setNote] = useState("");
  const [confirm, setConfirm] = useState(can("payments.confirm"));
  const [account, setAccount] = useState("");
  const [linkFor, setLinkFor] = useState<Payment | null>(null);
  const [receipt, setReceipt] = useState<File | null>(null);
  const { busy, run } = useAction();
  // Payme / Click / Uzum: the money is not in yet; save as waiting, then show the links for the customer
  const viaGateway = GATEWAY_KEYS.includes(provider);
  const confirmNow = confirm && !viaGateway;

  const plan = plans.find((p) => p.id === tariffId) ?? null;
  // Price, period and free months are set once in Settings > Plans; here they are only shown.
  // The server adds the fee for staff accounts above the plan's included number.
  const costs = useApi<PlanCost[]>(`/customers/${customer.id}/plan-prices`, { currency });
  const costOf = (id: number | undefined) => (costs.data ?? []).find((c) => c.tariff_id === id);
  const cost = costOf(plan?.id);
  const bonusNow = plan?.bonus_months ?? 0;
  const priceOf = (tr: Tariff | null) => {
    if (!tr) return null;
    const c = costOf(tr.id);
    if (c) return c.total === null ? null : Number(c.total);
    return costs.data ? null : priceIn(tr, currency);
  };
  const price = priceOf(plan);
  const amount = price === null ? "" : String(price);
  const pick = (tr: Tariff) => setTariffId(tr.id);

  const newDue = useMemo(() => {
    if (!plan || !paidAt) return null;
    const paid = new Date(`${paidAt}T12:00:00+05:00`);
    const due = customer.next_payment_at ? new Date(customer.next_payment_at) : null;
    const base = due && due > paid ? due : paid;
    return addMonths(base, plan.months + bonusNow).toISOString();
  }, [plan, paidAt, customer.next_payment_at, bonusNow]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    let waiting: number | null = null;
    const p = await run(
      () =>
        api.post<Payment>(`/customers/${customer.id}/payments`, {
          amount,
          currency,
          tariff_id: tariffId,
          provider,
          paid_at: fromDateInput(paidAt),
          payment_url: url || null,
          note: note || null,
          confirm: confirmNow,
          account_id: account ? Number(account) : null,
        }).catch((err) => {
          // sent to the owner: the receipt goes along with the request
          if (err?.code === "approval_pending") waiting = Number(err.details?.id) || null;
          throw err;
        }),
      viaGateway ? t("pl.created") : confirmNow ? t("pay.accepted") : t("pay.pendingSaved"),
    );
    if (waiting) {
      if (receipt) {
        const form = new FormData();
        form.append("file", receipt);
        await run(() => api.putForm(`/approvals/${waiting}/receipt`, form));
      }
      onClose();
      return;
    }
    if (p && receipt) {
      const form = new FormData();
      form.append("file", receipt);
      await run(() => api.putForm(`/payments/${p.id}/receipt`, form));
    }
    if (p && viaGateway) setLinkFor(p);
    else if (p) onSaved(p);
  };

  if (linkFor) return <PayLinksModal paymentId={linkFor.id} onClose={() => onSaved(linkFor)} />;

  return (
    <Modal wide title={t("pay.modalTitle", { name: customer.business_name })} onClose={onClose}
      footer={
        <>
          {(!plan || !amount) && <span className="foot-hint">{!plan ? t("pay.pickPeriod") : t("pay.enterAmount")}</span>}
          <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn primary" form="payment-form" disabled={busy || !plan || !amount}>
            {viaGateway ? <><Icon name="external" size={14} /> {t("pl.make")}</> : confirmNow ? t("pay.accept") : t("pay.enter")}
          </button>
        </>
      }>
      <form id="payment-form" className="stack" onSubmit={submit}>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div className="field"><span>{t("pay.currency")}</span></div>
          <CurrencySwitch value={currency} onChange={setCurrency} />
        </div>
        <div>
          <div className="field"><span>{t("pay.period")}</span></div>
          <div className="plans" style={{ marginTop: 6 }}>
            {plans.map((tr) => {
              const on = tr.id === tariffId;
              const b = tr.bonus_months ?? 0;
              const pr = priceOf(tr);
              return (
                <div key={tr.id} className={`plan-wrap${on ? " on" : ""}`}>
                  <button type="button" className={`plan${on ? " selected" : ""}${pr === null ? " no-price" : ""}`} onClick={() => pick(tr)}>
                    <div className="m">{tr.months}{b > 0 && <span className="m-bonus">+{b}</span>}</div>
                    <div className="small muted">{t("common.monthsShort")}</div>
                    {b > 0 && <div className="plan-bonus">🎁 +{b} {t("pay.bonus")}</div>}
                    <div className="p">{pr !== null ? fmtMoney(pr, currency) : t("pay.noPrice")}</div>
                  </button>
                </div>
              );
            })}
          </div>
          {plans.length === 0 && <div className="muted small">{t("pay.noTariffs")}</div>}
          {plans.length > 0 && !plan && <div className="pay-hint"><Icon name="alert" size={14} /> {t("pay.pickPeriod")}</div>}
          {plan && price === null && (
            <div className="pay-hint"><Icon name="alert" size={14} />
              <span className="grow">{t("pay.noPriceFixed", { cur: t(`curName.${currency}`) })}</span>
              {can("tariffs.manage") && <Link className="btn sm" to="/settings#tariffs" onClick={onClose}>{t("pay.setPrice")}</Link>}
            </div>
          )}
        </div>
        <div className="form-grid">
          <Field label={`${t("pay.amount")} (${t(`curName.${currency}`)})`} required>
            <div className="amount-locked" title={t("pay.lockedHint")}>
              <b>{price !== null ? fmtMoney(price, currency) : "—"}</b>
              <span><Icon name="key" size={12} /> {t("pay.fromSettings")}</span>
            </div>
            {cost && cost.total !== null && (cost.extra_users ?? 0) > 0 && (
              <div className="users-breakdown">
                {t("pay.usersBreak", {
                  base: fmtMoney(Number(cost.base), currency), n: cost.extra_users!, inc: cost.users_included!,
                  per: fmtMoney(Number(cost.per_user_month), currency), m: cost.months, extra: fmtMoney(Number(cost.extra), currency),
                })}
              </div>
            )}
            {cost && cost.total !== null && (cost.extra_users ?? 0) === 0 && cost.users_included ? (
              <div className="users-breakdown soft">{t("pay.usersIncl", { n: cost.users ?? 0, inc: cost.users_included })}</div>
            ) : null}
          </Field>
          <Field label={t("pay.method")}>
            <select className="input" value={provider} onChange={(e) => setProvider(e.target.value)}>
              {PROVIDER_KEYS.map((k) => <option key={k} value={k}>{t(`provider.${k}`)}</option>)}
            </select>
          </Field>
          <Field label={t("pay.paidAt")}>
            <input className="input" type="date" value={paidAt} onChange={(e) => setPaidAt(e.target.value)} />
          </Field>
          <AccountSelect value={account} onChange={setAccount} method={provider} />
          {viaGateway && (
            <div className="pay-hint soft full"><Icon name="info" size={14} /> {currency === "UZS" ? t("pl.modalHint") : t("pl.uzsOnly")}</div>
          )}
          {provider !== "manual" && provider !== "card" && !viaGateway && (
            <Field label={t("pay.link")}>
              <input className="input" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" />
            </Field>
          )}
          <Field label={t("f.notes")} full>
            <input className="input" value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          {!viaGateway && (
            <div className="field full">
              <span>{t("pay.receipt")}</span>
              <FilePick file={receipt} onChange={setReceipt} />
            </div>
          )}
        </div>
        {newDue && (
          <div className="card card-pad" style={{ background: "var(--accent-50)", borderColor: "transparent" }}>
            {t("pay.currentDue")}: <b>{fmtDate(customer.next_payment_at)}</b> → {t("pay.newDue")}: <b>{fmtDate(newDue)}</b>
            {plan && bonusNow > 0 && (
              <div className="small bonus-note">{t("pay.bonusNote", { paid: plan.months, bonus: bonusNow, total: plan.months + bonusNow })}</div>
            )}
            {customer.next_payment_at && daysUntil(customer.next_payment_at)! > 0 && (
              <div className="small muted">{t("pay.keepDays")}</div>
            )}
          </div>
        )}
        {can("payments.confirm") && !viaGateway && (
          <label className="check">
            <input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />
            {t("pay.confirmNow")}
          </label>
        )}
      </form>
    </Modal>
  );
}

/* --------------------------------------------------------- customer table */

const AVATAR_TONES = [
  ["#1d6fd1", "#2ec5f0"], ["#6366f1", "#a78bfa"], ["#0ea5e9", "#22d3ee"], ["#10b981", "#34d399"],
  ["#f59e0b", "#fbbf24"], ["#ec4899", "#f472b6"], ["#14b8a6", "#5eead4"], ["#8b5cf6", "#c084fc"],
];

function initials(name: string): string {
  const words = name.replace(/[^\p{L}\p{N}\s]/gu, " ").trim().split(/\s+/).filter(Boolean);
  if (!words.length) return "?";
  return (words[0][0] + (words[1]?.[0] ?? "")).toUpperCase();
}

export function Avatar({ name, size = 38, src }: { name: string; size?: number; src?: string | null }) {
  const [broken, setBroken] = useState(false);
  let h = 0;
  for (const ch of name) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  const [a, b] = AVATAR_TONES[h % AVATAR_TONES.length];
  if (src && !broken) {
    return <img className="avatar photo" src={src} alt={name} width={size} height={size} style={{ width: size, height: size }} onError={() => setBroken(true)} />;
  }
  return (
    <span className="avatar" style={{ width: size, height: size, fontSize: size * 0.36, background: `linear-gradient(135deg, ${a}, ${b})` }}>
      {initials(name)}
    </span>
  );
}

const TRIAL_DAYS = 14;

/** How much of the current paid or trial period is left, 0..1, for the little bar under the due date. */
function periodLeft(c: Customer): number | null {
  const d = daysUntil(c.next_payment_at);
  if (d === null) return null;
  if (d <= 0) return 0;
  const span = c.subscription_status === "trial" ? TRIAL_DAYS : 30;
  return Math.min(1, d / span);
}

export function CustomerTable({ items, showDue = true }: { items: Customer[]; showDue?: boolean }) {
  const navigate = useNavigate();
  const { userName } = useAuth();
  const { t } = useI18n();
  return (
    <div className="table-wrap">
      <table className="table inst-table">
        <thead>
          <tr>
            <th>{t("col.business")}</th>
            <th>{t("f.phone")}</th>
            <th>{t("f.region")}</th>
            <th>{t("col.status")}</th>
            {showDue && <th>{t("col.dueDate")}</th>}
            <th>{t("col.responsible")}</th>
            <th aria-hidden />
          </tr>
        </thead>
        <tbody>
          {items.map((c) => {
            const d = daysUntil(c.next_payment_at);
            const left = periodLeft(c);
            const late = d !== null && d < 0;
            const soon = d !== null && d >= 0 && d <= 3;
            const owner = userName(c.attached_user_id);
            return (
              <tr key={c.id} className="link" onClick={() => navigate(`/installations/${c.id}`)}>
                <td>
                  <div className="biz">
                    <Avatar name={c.business_name} />
                    <div className="biz-text">
                      <div className="title">{c.business_name}</div>
                      <div className="biz-meta">
                        {c.owner_name && <span>{c.owner_name}</span>}
                        {c.product && <span className="chip">{productLabel(c.product)}</span>}
                        {c.currency && c.currency !== "TJS" && <span className="chip cur">{c.currency}</span>}
                      </div>
                    </div>
                  </div>
                </td>
                <td className="nowrap">
                  {c.phone ? <span className="with-ico">{c.phone}<PhoneActions phone={c.phone} sm /></span> : <span className="muted">—</span>}
                </td>
                <td>
                  {c.region ? <span className="with-ico"><Icon name="pin" size={14} />{regionLabel(c.region)}</span> : <span className="muted">—</span>}
                </td>
                <td><SubBadge status={c.subscription_status} /></td>
                {showDue && (
                  <td className="nowrap due">
                    <div className="due-date">{fmtDate(c.next_payment_at)}</div>
                    <div className={`due-left${late ? " late" : soon ? " soon" : ""}`}>{daysLabel(c.next_payment_at)}</div>
                    {left !== null && (
                      <div className={`meter ${late ? "late" : soon ? "soon" : c.subscription_status}`}>
                        <i style={{ width: `${Math.max(late ? 100 : 4, left * 100)}%` }} />
                      </div>
                    )}
                  </td>
                )}
                <td>
                  {owner && owner !== "—"
                    ? <span className="person"><Avatar name={owner} size={24} />{owner}</span>
                    : <span className="muted">—</span>}
                </td>
                <td className="chev"><Icon name="chevron" size={16} /></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
