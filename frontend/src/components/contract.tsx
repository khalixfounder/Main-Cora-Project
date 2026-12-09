import { useRef, useState, type Dispatch, type SetStateAction } from "react";
import { confirmDialog } from "./dialogs";
import { api } from "../api";
import { useAuth } from "../auth";
import { fmtDate, fmtDateTime, fmtMoney, fromDateInput, PROVIDER_KEYS, toDateInput } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import type { Customer, Payment } from "../types";
import { CurrencySwitch } from "./installations";
import { MoneyInput } from "./money";
import { AccountSelect } from "./paycard";
import { Field, Icon, Modal, useAction } from "./ui";

// "bione" is kept only so old contracts still read well; new ones pick from this list.
export const SERVICES = ["erp", "pos", "crm", "production", "distribution", "logistics", "warehouse", "hr",
  "setup", "training", "migration", "hardware", "support", "integration"] as const;
const FILE_ACCEPT = ".pdf,.jpg,.jpeg,.png,.webp,.heic,.doc,.docx,.xls,.xlsx";
const MAX_MB = 15;

export type Contract = {
  id: number; customer_id: number; number: string | null; signed_at: string | null; amount: string | null;
  currency: string | null; services: string[]; notes: string | null; file_name: string | null; file_size: number | null;
  file_mime: string | null; created_by_id: number | null; created_at: string;
};

export type FeeDraft = { amount: string; currency: string; provider?: string; account?: string };

/** The method and account of an installation fee, as the API takes them. */
export function feeExtras(fee: FeeDraft, prefix = "install_fee_"): Record<string, string | number | null> {
  return { [`${prefix}provider`]: fee.provider || "manual", [`${prefix}account_id`]: fee.account ? Number(fee.account) : null };
}
export type ContractDraft = {
  has: "" | "yes" | "no"; number: string; signed_at: string; amount: string; currency: string;
  services: string[]; custom: string; notes: string; file: File | null;
};

export const emptyContract = (currency: string): ContractDraft => ({
  has: "", number: "", signed_at: toDateInput(new Date().toISOString()), amount: "", currency, services: [], custom: "", notes: "", file: null,
});

/** "1 500,50" → "1500.50"; null when it isn't a number ≥ 0. */
export function parseAmount(s: string): string | null {
  const v = s.replace(/\s/g, "").replace(",", ".");
  if (!/^\d+(\.\d{1,2})?$/.test(v)) return null;
  return v;
}

export function serviceLabel(code: string, t: (k: string) => string) {
  const k = `svc.${code}`;
  const v = t(k);
  return v === k ? code : v;
}

/** What blocks the form, as a translated message, or null when the answers are complete. */
export function checkDeal(fee: FeeDraft, c: ContractDraft, t: (k: string) => string): string | null {
  if (fee.amount.trim() === "" || parseAmount(fee.amount) === null) return t("deal.feeRequired");
  if (!c.has) return t("deal.contractRequired");
  if (c.has === "yes") {
    if (c.amount.trim() !== "" && parseAmount(c.amount) === null) return t("deal.badAmount");
    if (c.file && c.file.size > MAX_MB * 1024 * 1024) return t("deal.fileTooBig");
    if (!c.number.trim() && !c.amount.trim() && !c.file && !c.services.length) return t("deal.contractEmpty");
  }
  return null;
}

export async function saveContract(customerId: number, c: ContractDraft): Promise<Contract | null> {
  if (c.has !== "yes") return null;
  const form = new FormData();
  if (c.number.trim()) form.set("number", c.number.trim());
  if (c.signed_at) form.set("signed_at", fromDateInput(c.signed_at) ?? "");
  const amount = parseAmount(c.amount);
  if (amount !== null) { form.set("amount", amount); form.set("currency", c.currency); }
  const services = [...c.services, ...c.custom.split(",").map((x) => x.trim()).filter(Boolean)];
  form.set("services", JSON.stringify(services));
  if (c.notes.trim()) form.set("notes", c.notes.trim());
  if (c.file) form.set("file", c.file);
  return api.upload<Contract>(`/customers/${customerId}/contracts`, form);
}

/** "How much was paid for the installation?" — always asked, 0 is a valid answer. */
export function InstallFeeField({ value, onChange }: { value: FeeDraft; onChange: (v: FeeDraft) => void }) {
  const { t } = useI18n();
  const bad = value.amount.trim() !== "" && parseAmount(value.amount) === null;
  return (
    <div className="deal-box fee">
      <div className="deal-head">
        <span className="deal-ico"><Icon name="wallet" size={17} /></span>
        <div><b>{t("deal.feeTitle")} <em className="req">*</em></b><small>{t("deal.feeHint")}</small></div>
      </div>
      <div className="deal-fee-row">
        <div className={`money-input${bad ? " invalid" : ""}`}>
          <MoneyInput placeholder="0" value={value.amount}
            onChange={(v) => onChange({ ...value, amount: v })} aria-label={t("deal.feeTitle")} required />
          <span>{value.currency}</span>
        </div>
        <CurrencySwitch value={value.currency} onChange={(c) => onChange({ ...value, currency: c })} />
        <button type="button" className={`btn sm${value.amount === "0" ? " primary" : ""}`} onClick={() => onChange({ ...value, amount: "0" })}>
          {t("deal.nothingPaid")}
        </button>
      </div>
      {Number(parseAmount(value.amount) ?? 0) > 0 && (
        <div className="form-grid deal-fee-how">
          <Field label={t("pay.method")}>
            <select className="input" value={value.provider || "manual"} onChange={(e) => onChange({ ...value, provider: e.target.value })}>
              {PROVIDER_KEYS.map((k) => <option key={k} value={k}>{t(`provider.${k}`)}</option>)}
            </select>
          </Field>
          <AccountSelect value={value.account ?? ""} onChange={(v) => onChange({ ...value, account: v })} method={value.provider || "manual"} />
        </div>
      )}
    </div>
  );
}

/** The two-party agreement: asked yes/no, then number, date, agreed sum, services and the signed file. */
export function ContractFields({ value, onChange }: { value: ContractDraft; onChange: Dispatch<SetStateAction<ContractDraft>> }) {
  const { t } = useI18n();
  const fileRef = useRef<HTMLInputElement>(null);
  const set = (patch: Partial<ContractDraft>) => onChange((v) => ({ ...v, ...patch }));
  const toggle = (code: string) => onChange((v) => ({ ...v, services: v.services.includes(code) ? v.services.filter((x) => x !== code) : [...v.services, code] }));
  return (
    <div className="deal-box contract">
      <div className="deal-head">
        <span className="deal-ico c2"><Icon name="file" size={17} /></span>
        <div><b>{t("deal.contractTitle")} <em className="req">*</em></b><small>{t("deal.contractHint")}</small></div>
        <div className="seg deal-yesno">
          <button type="button" className={value.has === "yes" ? "on" : ""} onClick={() => set({ has: "yes" })}>{t("deal.yes")}</button>
          <button type="button" className={value.has === "no" ? "on" : ""} onClick={() => set({ has: "no" })}>{t("deal.no")}</button>
        </div>
      </div>
      {value.has === "yes" && (
        <div className="deal-body">
          <div className="form-grid">
            <Field label={t("deal.number")}>
              <input className="input" value={value.number} maxLength={64} placeholder="№ 2026-014" onChange={(e) => set({ number: e.target.value })} />
            </Field>
            <Field label={t("deal.signedAt")}>
              <input className="input" type="date" value={value.signed_at} onChange={(e) => set({ signed_at: e.target.value })} />
            </Field>
            <Field label={t("deal.amount")} hint={t("deal.amountHint")} full>
              <div className="deal-fee-row">
                <div className="money-input">
                  <input className="input" inputMode="decimal" placeholder="0" value={value.amount} onChange={(e) => set({ amount: e.target.value })} />
                  <span>{value.currency}</span>
                </div>
                <CurrencySwitch value={value.currency} onChange={(c) => set({ currency: c })} />
              </div>
            </Field>
          </div>
          <div className="field">
            <span className="field-label">{t("deal.services")}</span>
            <div className="svc-chips">
              {SERVICES.map((s) => (
                <button type="button" key={s} className={value.services.includes(s) ? "on" : ""} onClick={() => toggle(s)}>
                  {value.services.includes(s) && <Icon name="check" size={12} />} {serviceLabel(s, t)}
                </button>
              ))}
            </div>
            <input className="input" value={value.custom} placeholder={t("deal.customServices")} onChange={(e) => set({ custom: e.target.value })} />
          </div>
          <div className="field">
            <span className="field-label">{t("deal.file")}</span>
            <input ref={fileRef} type="file" accept={FILE_ACCEPT} hidden onChange={(e) => set({ file: e.target.files?.[0] ?? null })} />
            {value.file ? (
              <div className="deal-file">
                <Icon name="clip" size={15} /> <b>{value.file.name}</b> <small>{(value.file.size / 1024 / 1024).toFixed(2)} MB</small>
                <button type="button" className="link-btn" onClick={() => { set({ file: null }); if (fileRef.current) fileRef.current.value = ""; }}>{t("common.delete")}</button>
              </div>
            ) : (
              <button type="button" className="deal-drop" onClick={() => fileRef.current?.click()}
                onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files?.[0]; if (f) set({ file: f }); }}>
                <Icon name="clip" size={18} /> <span>{t("deal.fileDrop")}</span> <small>PDF, JPG, PNG, Word, Excel · {MAX_MB} MB</small>
              </button>
            )}
          </div>
          <Field label={t("f.notes")}>
            <textarea className="input" rows={2} value={value.notes} onChange={(e) => set({ notes: e.target.value })} placeholder={t("deal.notesPh")} />
          </Field>
        </div>
      )}
    </div>
  );
}

/** On the installation page: what was paid for the setup and the signed contracts. */
export function DealCard({ customer, onChanged }: { customer: Customer; onChanged: () => void }) {
  const { t } = useI18n();
  const { can, userName } = useAuth();
  const contracts = useApi<Contract[]>(`/customers/${customer.id}/contracts`);
  const payments = useApi<Payment[]>(can("payments.view") ? `/customers/${customer.id}/payments` : null);
  const { busy, run } = useAction();
  const [editFee, setEditFee] = useState(false);
  const [adding, setAdding] = useState(false);
  const [fee, setFee] = useState<FeeDraft>({ amount: customer.install_fee ?? "", currency: customer.install_fee_currency ?? customer.currency });
  const [draft, setDraft] = useState<ContractDraft>(() => ({ ...emptyContract(customer.currency), has: "yes" }));
  const canEdit = can("customers.edit");

  const saveFee = async () => {
    const amount = parseAmount(fee.amount);
    if (amount === null) return;
    const ok = await run(() => api.put(`/customers/${customer.id}/install-fee`, { amount, currency: fee.currency, ...feeExtras(fee, "") }), t("common.saved"));
    if (ok) { setEditFee(false); payments.reload(); onChanged(); }
  };
  const addContract = async () => {
    const err = checkDeal({ amount: "0", currency: "TJS" }, draft, t);
    if (err) return void run(async () => { throw new Error(err); });
    const ok = await run(() => saveContract(customer.id, draft), t("deal.contractSaved"));
    if (ok) { setAdding(false); setDraft({ ...emptyContract(customer.currency), has: "yes" }); contracts.reload(); }
  };
  const remove = async (c: Contract) => {
    if (!(await confirmDialog(t("deal.deleteConfirm"), { danger: true }))) return;
    const ok = await run(async () => { await api.del(`/customers/contracts/${c.id}`); return true; }, t("common.deleted"));
    if (ok) contracts.reload();
  };
  const download = (c: Contract) => run(async () => { await api.download(`/customers/contracts/${c.id}/file`, c.file_name ?? "contract"); return true; });

  return (
    <div className="card card-pad deal-card">
      <div className="card-head" style={{ padding: 0, marginBottom: 12 }}>
        <h2 className="grow">{t("deal.cardTitle")}</h2>
        {canEdit && <button className="btn sm" onClick={() => setAdding(true)}><Icon name="plus" size={14} /> {t("deal.addContract")}</button>}
      </div>
      <div className={`deal-fee-line${customer.install_fee === null ? " missing" : ""}`}>
        <span className="deal-ico"><Icon name="wallet" size={16} /></span>
        <div className="grow">
          <small>{t("deal.feeTitle")}</small>
          {customer.install_fee === null ? <b>{t("deal.feeMissing")}</b>
            : Number(customer.install_fee) === 0 ? <b>{t("deal.feeZero")}</b>
            : <b>{fmtMoney(customer.install_fee, customer.install_fee_currency ?? customer.currency)}</b>}
        </div>
        {canEdit && can("payments.create") && <button className="btn sm" onClick={() => {
          const p = (payments.data ?? []).find((x) => x.kind === "installation" && x.status === "confirmed");
          setFee({ amount: customer.install_fee ?? "", currency: customer.install_fee_currency ?? customer.currency,
            provider: p?.provider ?? "manual", account: p?.account_id ? String(p.account_id) : "" });
          setEditFee(true);
        }}>{customer.install_fee === null ? t("deal.enter") : t("common.edit")}</button>}
      </div>
      {(contracts.data ?? []).length === 0 ? (
        <div className="deal-none"><Icon name="file" size={16} /> {t("deal.noContract")}</div>
      ) : (contracts.data ?? []).map((c) => (
        <div key={c.id} className="deal-contract">
          <div className="deal-contract-top">
            <b>{t("deal.contract")} {c.number ? `№ ${c.number}` : ""}</b>
            {c.signed_at && <span className="muted small">{fmtDate(c.signed_at)}</span>}
            <span className="grow" />
            {c.amount !== null && <b className="deal-sum">{fmtMoney(c.amount, c.currency ?? customer.currency)}</b>}
          </div>
          {c.services.length > 0 && <div className="svc-chips static">{c.services.map((s) => <span key={s}>{serviceLabel(s, t)}</span>)}</div>}
          {c.notes && <p className="muted small" style={{ margin: 0 }}>{c.notes}</p>}
          <div className="deal-contract-foot">
            {c.file_name ? (
              <button className="link-btn" onClick={() => download(c)} disabled={busy}><Icon name="download" size={13} /> {c.file_name}</button>
            ) : <span className="muted small">{t("deal.noFile")}</span>}
            <span className="grow" />
            <small className="muted">{c.created_by_id ? userName(c.created_by_id) : ""} · {fmtDateTime(c.created_at)}</small>
            {canEdit && <button className="icon-btn" title={t("common.delete")} onClick={() => remove(c)}><Icon name="trash" size={14} /></button>}
          </div>
        </div>
      ))}

      {editFee && (
        <Modal title={t("deal.feeTitle")} onClose={() => setEditFee(false)}
          footer={<><button className="btn" onClick={() => setEditFee(false)}>{t("common.cancel")}</button>
            <button className="btn primary" disabled={busy || parseAmount(fee.amount) === null} onClick={saveFee}>{t("common.save")}</button></>}>
          <InstallFeeField value={fee} onChange={setFee} />
        </Modal>
      )}
      {adding && (
        <Modal wide title={t("deal.addContract")} onClose={() => setAdding(false)}
          footer={<><button className="btn" onClick={() => setAdding(false)}>{t("common.cancel")}</button>
            <button className="btn primary" disabled={busy} onClick={addContract}>{t("common.save")}</button></>}>
          <ContractFields value={draft} onChange={setDraft} />
        </Modal>
      )}
    </div>
  );
}
