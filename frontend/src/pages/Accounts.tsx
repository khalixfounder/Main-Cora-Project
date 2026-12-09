import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { CurrencySwitch } from "../components/installations";
import { BankCard, cardBackground, cardBrand, fmtCard, liveBalances, requisitesText, type Account } from "../components/paycard";
import { ConfirmDelete, Field, Icon, Modal, Spinner, useAction, useToast } from "../components/ui";
import { dayLabel, fmtMoney, toDateInput } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";

type Move = {
  type: "payment" | "expense" | "transfer"; id: number; date: string; amount: string; currency: string; sign: 1 | -1;
  title: string; sub: string | null; balance_after: string; customer_id?: number; color?: string | null;
  payroll?: boolean; category_code?: string | null; other_id?: number;
};
type AccountList = { items: Account[]; total: Record<string, string>; unassigned: { payments: number; expenses: number } };

const KINDS = ["card", "cash", "bank", "wallet"] as const;
const COLORS = ["", "#0c1f3d", "#1d4fa8", "#11806a", "#a1124e", "#5b21b6", "#c2410c", "#111827"];
const today = () => toDateInput(new Date().toISOString());

async function copy(text: string) {
  try { await navigator.clipboard.writeText(text); return true; } catch { return false; }
}

function AccountModal({ acc, onClose, onSaved }: { acc: Account | null; onClose: () => void; onSaved: (id: number) => void }) {
  const { t } = useI18n();
  const { settings } = useAuth();
  const [f, setF] = useState({
    name: acc?.name ?? "", kind: acc?.kind ?? "card", card_number: fmtCard(acc?.card_number), holder: acc?.holder ?? "",
    bank: acc?.bank ?? "", currency: acc?.currency ?? settings?.default_currency ?? "TJS",
    opening_balance: acc ? acc.opening_balance : "", color: acc?.color ?? "", note: acc?.note ?? "", is_primary: acc?.is_primary ?? false,
  });
  const { busy, run } = useAction();
  const brand = cardBrand(f.card_number);
  const preview: Account = {
    id: 0, name: f.name || t("acc.newName"), kind: f.kind, card_number: f.card_number.replace(/\D/g, "") || null,
    holder: f.holder || null, bank: f.bank || null, currency: f.currency, opening_balance: "0", color: f.color || null,
    is_primary: f.is_primary, is_active: true, note: null, balance: {}, month_in: {}, month_out: {},
  };
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const body = {
      name: f.name.trim(), kind: f.kind, card_number: f.card_number || null, holder: f.holder || null, bank: f.bank || null,
      currency: f.currency, opening_balance: f.opening_balance || "0", color: f.color || null, note: f.note || null,
      ...(acc ? {} : { is_primary: f.is_primary }),
    };
    const saved = await run(() => (acc ? api.patch<Account>(`/accounts/${acc.id}`, body) : api.post<Account>("/accounts", body)),
      acc ? t("common.saved") : t("common.added"));
    if (saved) onSaved(saved.id);
  };
  return (
    <Modal wide title={acc ? t("acc.edit") : t("acc.add")} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" form="acc-form" disabled={busy || !f.name.trim()}>{t("common.save")}</button>
    </>}>
      <div className="acc-form-wrap">
        <div className="acc-preview"><BankCard acc={preview} masked={false} showBalance={false} /></div>
        <form id="acc-form" className="form-grid" onSubmit={submit}>
          <Field label={t("acc.kindLabel")} full>
            <div className="seg">
              {KINDS.map((k) => <button type="button" key={k} className={f.kind === k ? "on" : ""} onClick={() => setF({ ...f, kind: k })}>{t(`acc.kind.${k}`)}</button>)}
            </div>
          </Field>
          <Field label={t("acc.name")} required>
            <input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder={t("acc.namePh")} required autoFocus />
          </Field>
          {f.kind !== "cash" && (
            <Field label={f.kind === "bank" ? t("acc.accountNumber") : t("acc.cardNumber")} hint={brand?.name}>
              <input className="input mono" inputMode="numeric" value={f.card_number} placeholder="0000 0000 0000 0000"
                onChange={(e) => setF({ ...f, card_number: e.target.value.replace(/[^\d ]/g, "").replace(/\s+/g, "").replace(/(.{4})/g, "$1 ").trim().slice(0, 29) })} />
            </Field>
          )}
          <Field label={t("acc.holder")}>
            <input className="input" value={f.holder} onChange={(e) => setF({ ...f, holder: e.target.value })} placeholder="ISM FAMILIYA" />
          </Field>
          <Field label={t("acc.bank")}>
            <input className="input" value={f.bank} onChange={(e) => setF({ ...f, bank: e.target.value })} placeholder={t("acc.bankPh")} />
          </Field>
          <Field label={t("acc.mainCurrency")}><CurrencySwitch value={f.currency} onChange={(c) => setF({ ...f, currency: c })} /></Field>
          <Field label={t("acc.opening")} hint={t("acc.openingHint")}>
            <input className="input" type="number" step="any" inputMode="decimal" value={f.opening_balance}
              onChange={(e) => setF({ ...f, opening_balance: e.target.value })} placeholder="0" />
          </Field>
          <Field label={t("acc.color")} full>
            <div className="acc-colors">
              {COLORS.map((c) => (
                <button type="button" key={c || "auto"} className={`acc-color${f.color === c ? " on" : ""}`} onClick={() => setF({ ...f, color: c })}
                  style={{ background: c ? c : cardBackground({ kind: f.kind, card_number: f.card_number, color: null }) }}
                  title={c ? c : t("acc.colorAuto")} aria-label={c ? c : t("acc.colorAuto")}>{!c && "A"}</button>
              ))}
            </div>
          </Field>
          <Field label={t("f.notes")} full><input className="input" value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></Field>
          {!acc && (
            <label className="check" style={{ gridColumn: "1 / -1" }}>
              <input type="checkbox" checked={f.is_primary} onChange={(e) => setF({ ...f, is_primary: e.target.checked })} /> {t("acc.makePrimaryHint")}
            </label>
          )}
        </form>
      </div>
    </Modal>
  );
}

function TransferModal({ accounts, from, onClose, onSaved }: { accounts: Account[]; from?: number; onClose: () => void; onSaved: () => void }) {
  const { t } = useI18n();
  const first = accounts.find((a) => a.id === from) ?? accounts[0];
  const [f, setF] = useState({
    from: String(first?.id ?? ""), to: String(accounts.find((a) => a.id !== first?.id)?.id ?? ""),
    amount: "", currency: first?.currency ?? "TJS", moved_on: today(), note: "",
  });
  const { busy, run } = useAction();
  const src = accounts.find((a) => String(a.id) === f.from);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const ok = await run(() => api.post("/accounts/transfers", {
      from_account_id: Number(f.from), to_account_id: Number(f.to), amount: f.amount, currency: f.currency, moved_on: f.moved_on, note: f.note || null,
    }), t("acc.transferDone"));
    if (ok) onSaved();
  };
  return (
    <Modal title={t("acc.transfer")} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" form="tr-form" disabled={busy || !f.amount || f.from === f.to}>{t("acc.transfer")}</button>
    </>}>
      <form id="tr-form" className="form-grid" onSubmit={submit}>
        <Field label={t("acc.from")}>
          <select className="input" value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })}>
            {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}{a.card_number ? ` · ${fmtCard(a.card_number, true)}` : ""}</option>)}
          </select>
          {src && <span className="small muted">{t("acc.balance")}: {Object.entries(src.balance).map(([c, v]) => fmtMoney(v, c)).join(" · ")}</span>}
        </Field>
        <Field label={t("acc.to")}>
          <select className="input" value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })}>
            {accounts.filter((a) => String(a.id) !== f.from).map((a) => <option key={a.id} value={a.id}>{a.name}{a.card_number ? ` · ${fmtCard(a.card_number, true)}` : ""}</option>)}
          </select>
        </Field>
        <Field label={t("exp.amount")} required>
          <input className="input" type="number" min={0.01} step="any" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} required autoFocus />
        </Field>
        <Field label={t("pay.currency")}><CurrencySwitch value={f.currency} onChange={(c) => setF({ ...f, currency: c })} /></Field>
        <Field label={t("exp.date")}><input className="input" type="date" value={f.moved_on} onChange={(e) => setF({ ...f, moved_on: e.target.value })} /></Field>
        <Field label={t("f.notes")}><input className="input" value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></Field>
      </form>
    </Modal>
  );
}

function Ledger({ acc, onChanged }: { acc: Account; onChanged: () => void }) {
  const { t, lang } = useI18n();
  const { can } = useAuth();
  const toast = useToast();
  const [cur, setCur] = useState("");
  const led = useApi<{ items: Move[]; total: number }>(`/accounts/${acc.id}/ledger`, { currency: cur, limit: 300 });
  useEffect(() => { setCur(""); }, [acc.id]);
  const groups = useMemo(() => {
    const out: { day: string; items: Move[] }[] = [];
    for (const m of led.data?.items ?? []) {
      const g = out[out.length - 1];
      if (g && g.day === m.date) g.items.push(m); else out.push({ day: m.date, items: [m] });
    }
    return out;
  }, [led.data]);
  const currencies = Object.keys(acc.balance);
  const now = today();
  const yesterday = toDateInput(new Date(Date.now() - 86_400_000).toISOString());
  const label = (d: string) => (d === now ? t("exp.today") : d === yesterday ? t("exp.yesterday") : dayLabel(d, lang));
  return (
    <div className="card acc-ledger">
      <div className="acc-ledger-head">
        <div>
          <h3>{t("acc.history")}</h3>
          <div className="muted small">{t("acc.historySub", { n: led.data?.total ?? 0 })}</div>
        </div>
        {currencies.length > 1 && (
          <div className="seg">
            <button className={cur === "" ? "on" : ""} onClick={() => setCur("")}>{t("exp.allCur")}</button>
            {currencies.map((c) => <button key={c} className={cur === c ? "on" : ""} onClick={() => setCur(c)}>{c}</button>)}
          </div>
        )}
      </div>
      {!led.data ? <Spinner /> : groups.length === 0 ? (
        <div className="acc-empty"><span><Icon name="card" size={26} /></span>{t("acc.noMoves")}</div>
      ) : groups.map((g) => (
        <div key={g.day} className="exp-day">
          <div className="exp-day-head"><span>{label(g.day)}</span></div>
          {g.items.map((m) => (
            <div key={`${m.type}${m.id}`} className={`acc-move t-${m.type} ${m.sign > 0 ? "in" : "out"}`}>
              <span className="acc-move-ico">
                <Icon name={m.type === "transfer" ? "repeat" : m.type === "payment" ? "download" : m.payroll ? "briefcase" : "send"} size={17} />
              </span>
              <div className="acc-move-main">
                <div className="acc-move-title">
                  {m.type === "payment" && m.customer_id ? <Link to={`/installations/${m.customer_id}`}>{m.title}</Link> : (m.title || "—")}
                </div>
                <div className="acc-move-sub">
                  {m.type === "payment" ? `${t("acc.move.payment")} · ${t(`pay.kind.${m.sub}`)}`
                    : m.type === "transfer" ? `${m.sign > 0 ? t("acc.move.transferIn") : t("acc.move.transferOut")}${m.sub ? ` · ${m.sub}` : ""}`
                    : `${t("acc.move.expense")}${m.category_code === "payroll" ? ` · ${t("exp.cat.payroll")}` : m.sub && m.sub !== m.title ? ` · ${m.sub}` : ""}`}
                </div>
              </div>
              <div className="acc-move-right">
                <b className={m.sign > 0 ? "pos" : ""}>{m.sign > 0 ? "+" : "−"}{fmtMoney(m.amount, m.currency)}</b>
                <small>{fmtMoney(m.balance_after, m.currency)}</small>
              </div>
              {m.type === "transfer" && can("accounts.manage") && (
                <button className="icon-btn del" aria-label={t("common.delete")}
                  onClick={async () => { await api.del(`/accounts/transfers/${m.id}`); toast(t("common.deleted")); led.reload(); onChanged(); }}>
                  <Icon name="trash" size={15} />
                </button>
              )}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

export default function AccountsPage() {
  const { t } = useI18n();
  const { can, settings } = useAuth();
  const toast = useToast();
  const list = useApi<AccountList>("/accounts");
  const [sel, setSel] = useState<number | null>(null);
  const [edit, setEdit] = useState<Account | "new" | null>(null);
  const [transfer, setTransfer] = useState(false);
  const [close, setClose] = useState<Account | null>(null);
  const [shown, setShown] = useState(false);
  const manage = can("accounts.manage");
  const items = list.data?.items ?? [];
  const acc = items.find((a) => a.id === sel) ?? items.find((a) => a.is_primary) ?? items[0];
  const total = list.data?.total ?? {};
  const main = total[settings?.default_currency ?? "TJS"] !== undefined ? settings?.default_currency ?? "TJS" : Object.keys(total)[0] ?? "TJS";
  const monthIn: Record<string, number> = {}, monthOut: Record<string, number> = {};
  for (const a of items) {
    for (const [c, v] of Object.entries(a.month_in)) monthIn[c] = (monthIn[c] ?? 0) + Number(v);
    for (const [c, v] of Object.entries(a.month_out)) monthOut[c] = (monthOut[c] ?? 0) + Number(v);
  }
  const un = list.data?.unassigned;
  const primary = items.find((a) => a.is_primary);
  const reload = () => list.reload();

  const copyNumber = async (a: Account) => { if (a.card_number && await copy(a.card_number)) toast(t("acc.copied")); };
  const copyForCustomer = async (a: Account) => { if (await copy(requisitesText(a, t))) toast(t("acc.copiedMsg")); };
  const makePrimary = async (a: Account) => { await api.post(`/accounts/${a.id}/primary`, {}); toast(t("acc.primaryDone", { name: a.name })); reload(); };
  const attach = async () => {
    if (!primary) return;
    const r = await api.post<{ payments: number; expenses: number }>(`/accounts/${primary.id}/attach-unassigned`, {});
    toast(t("acc.attached", { p: r.payments, e: r.expenses })); reload();
  };

  return (
    <>
      <div className="hero acc-hero">
        <div className="grow">
          <div className="date"><Icon name="card" size={14} /> {t("nav.accounts")}</div>
          <div className="exp-hero-value">{fmtMoney(total[main] ?? 0, main)}</div>
          <div className="exp-hero-pills">
            {Object.entries(total).filter(([c, v]) => c !== main && Number(v) !== 0).map(([c, v]) => <span key={c} className="pill">{fmtMoney(v, c)}</span>)}
            <span className="muted-inv">{t("acc.totalAll")}</span>
          </div>
        </div>
        <div className="kpis">
          <div className="kpi"><div className="n acc-in">{monthIn[main] ? "+" : ""}{fmtMoney(monthIn[main] ?? 0, main)}</div><div className="l">{t("acc.monthIn")}</div></div>
          <div className="kpi"><div className="n acc-out">{monthOut[main] ? "−" : ""}{fmtMoney(monthOut[main] ?? 0, main)}</div><div className="l">{t("acc.monthOut")}</div></div>
          <div className="kpi"><div className="n">{items.length}</div><div className="l">{t("acc.count")}</div></div>
        </div>
        {manage && (
          <div className="exp-hero-actions">
            {items.length > 1 && <button className="btn ghost-inv" onClick={() => setTransfer(true)}><Icon name="repeat" size={15} /> {t("acc.transfer")}</button>}
            <button className="btn primary" onClick={() => setEdit("new")}><Icon name="plus" size={16} /> {t("acc.add")}</button>
          </div>
        )}
      </div>

      {manage && primary && un && (un.payments > 0 || un.expenses > 0) && (
        <div className="acc-banner">
          <Icon name="info" size={18} />
          <span className="grow">{t("acc.unassigned", { p: un.payments, e: un.expenses, name: primary.name })}</span>
          <button className="btn sm primary" onClick={attach}>{t("acc.attach")}</button>
        </div>
      )}

      {!list.data ? <Spinner /> : items.length === 0 ? (
        <div className="card hr-empty">
          <span className="hr-empty-ico"><Icon name="card" size={26} /></span>
          <b>{t("acc.emptyTitle")}</b>
          <span className="muted">{t("acc.emptyText")}</span>
          {manage && <button className="btn primary" onClick={() => setEdit("new")}><Icon name="plus" size={15} /> {t("acc.add")}</button>}
        </div>
      ) : (
        <>
          <div className="acc-cards">
            {items.map((a) => <BankCard key={a.id} acc={a} selected={acc?.id === a.id} onClick={() => setSel(a.id)} masked={!(shown && acc?.id === a.id)} />)}
            {manage && (
              <button className="bank-card-add" onClick={() => setEdit("new")}>
                <span><Icon name="plus" size={22} /></span>{t("acc.add")}
              </button>
            )}
          </div>

          {acc && (
            <div className="acc-detail">
              <div className="card acc-side">
                <div className="acc-side-head">
                  <div className="grow">
                    <h3>{acc.name}{acc.is_primary && <span className="acc-star"><Icon name="spark" size={12} /> {t("acc.primary")}</span>}</h3>
                    <div className="muted small">{[t(`acc.kind.${acc.kind}`), cardBrand(acc.card_number)?.name, acc.bank].filter(Boolean).join(" · ")}</div>
                  </div>
                </div>
                {acc.card_number && (
                  <div className="acc-number">
                    <span className="mono">{fmtCard(acc.card_number, !shown)}</span>
                    <button className="icon-btn" onClick={() => setShown((v) => !v)} title={shown ? t("acc.hide") : t("acc.show")} aria-label={shown ? t("acc.hide") : t("acc.show")}>
                      <Icon name={shown ? "x" : "search"} size={15} />
                    </button>
                    <button className="icon-btn" onClick={() => copyNumber(acc)} title={t("acc.copy")} aria-label={t("acc.copy")}><Icon name="copy" size={15} /></button>
                  </div>
                )}
                {acc.holder && <div className="acc-holder"><small>{t("acc.holder")}</small><b>{acc.holder}</b></div>}
                <div className="acc-balances">
                  {liveBalances(acc.balance).map(([c, v]) => (
                    <div key={c}><small>{t("acc.balance")} · {c}</small><b className={Number(v) < 0 ? "neg" : ""}>{fmtMoney(v, c)}</b></div>
                  ))}
                </div>
                <div className="acc-month">
                  <div><small>{t("acc.monthIn")}</small><b className="pos">{Object.entries(acc.month_in).map(([c, v]) => `+${fmtMoney(v, c)}`).join(" · ") || "—"}</b></div>
                  <div><small>{t("acc.monthOut")}</small><b>{Object.entries(acc.month_out).map(([c, v]) => `−${fmtMoney(v, c)}`).join(" · ") || "—"}</b></div>
                </div>
                <div className="acc-actions">
                  <button className="btn primary" onClick={() => copyForCustomer(acc)}><Icon name="send" size={15} /> {t("acc.shareCustomer")}</button>
                  {manage && (
                    <>
                      {!acc.is_primary && <button className="btn" onClick={() => makePrimary(acc)}><Icon name="spark" size={15} /> {t("acc.makePrimary")}</button>}
                      {items.length > 1 && <button className="btn" onClick={() => setTransfer(true)}><Icon name="repeat" size={15} /> {t("acc.transfer")}</button>}
                      <button className="btn" onClick={() => setEdit(acc)}><Icon name="edit" size={15} /> {t("common.edit")}</button>
                      <button className="icon-btn del" onClick={() => setClose(acc)} aria-label={t("acc.close")} title={t("acc.close")}><Icon name="trash" size={16} /></button>
                    </>
                  )}
                </div>
                {acc.is_primary && <p className="small muted" style={{ margin: 0 }}>{t("acc.primaryHint")}</p>}
                {acc.note && <p className="small muted" style={{ margin: 0 }}>{acc.note}</p>}
              </div>
              <Ledger acc={acc} onChanged={reload} />
            </div>
          )}
        </>
      )}

      {edit && <AccountModal acc={edit === "new" ? null : edit} onClose={() => setEdit(null)} onSaved={(id) => { setEdit(null); setSel(id); reload(); }} />}
      {transfer && items.length > 1 && <TransferModal accounts={items} from={acc?.id} onClose={() => setTransfer(false)} onSaved={() => { setTransfer(false); reload(); }} />}
      {close && (
        <ConfirmDelete title={t("acc.close")} name={close.name} text={t("acc.closeText")} onClose={() => setClose(null)}
          onConfirm={async () => { await api.del(`/accounts/${close.id}`); setSel(null); reload(); }} />
      )}
    </>
  );
}
