import { useMemo, useState, type FormEvent } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { CurrencySwitch } from "../components/installations";
import { Badge, ConfirmDelete, Empty, Field, Icon, Modal, Spinner, useAction, useToast } from "../components/ui";
import { CURRENCIES, fmtDate, fmtMoney, toDateInput } from "../format";
import { useApi, useDebounced } from "../hooks";
import { useI18n } from "../i18n";

export type ExpenseCategory = { id: number; name: string; code: string | null; color: string | null; position: number; is_active: boolean };
type Expense = {
  id: number; spent_on: string; category_id: number | null; amount: string; currency: string; method: string;
  payee: string | null; note: string | null; receipt: string | null; payroll: boolean; created_by_id: number | null;
};
type ExpenseList = {
  items: Expense[]; total: number; totals: Record<string, string>;
  by_category: { category_id: number | null; totals: Record<string, string> }[];
};

const METHODS = ["cash", "card", "transfer"] as const;
const today = () => toDateInput(new Date().toISOString());

/** "This month", "last month", "this year" or any dates. */
function rangeFor(preset: string): { from: string; to: string } {
  const now = new Date();
  const ymd = (d: Date) => toDateInput(d.toISOString());
  const y = now.getFullYear(), m = now.getMonth();
  if (preset === "last") return { from: ymd(new Date(y, m - 1, 1, 12)), to: ymd(new Date(y, m, 0, 12)) };
  if (preset === "year") return { from: ymd(new Date(y, 0, 1, 12)), to: ymd(new Date(y, 11, 31, 12)) };
  return { from: ymd(new Date(y, m, 1, 12)), to: ymd(new Date(y, m + 1, 0, 12)) };
}

export function categoryName(c: ExpenseCategory | undefined, t: (k: string) => string): string {
  if (!c) return t("exp.noCategory");
  return c.code === "payroll" ? t("exp.cat.payroll") : c.name;
}

function ExpenseModal({ expense, cats, onClose, onSaved }: {
  expense: Expense | null; cats: ExpenseCategory[]; onClose: () => void; onSaved: () => void;
}) {
  const { t } = useI18n();
  const { settings } = useAuth();
  const [f, setF] = useState({
    spent_on: expense?.spent_on ?? today(),
    category_id: expense?.category_id ? String(expense.category_id) : "",
    amount: expense?.amount ?? "",
    currency: expense?.currency ?? settings?.default_currency ?? "TJS",
    method: expense?.method ?? "cash",
    payee: expense?.payee ?? "",
    note: expense?.note ?? "",
  });
  const [file, setFile] = useState<File | null>(null);
  const { busy, run } = useAction();
  const usable = cats.filter((c) => c.code !== "payroll" && (c.is_active || String(c.id) === f.category_id));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const body = { ...f, category_id: f.category_id ? Number(f.category_id) : null, payee: f.payee || null, note: f.note || null };
    const saved = await run(async () => {
      const x = expense ? await api.patch<Expense>(`/expenses/${expense.id}`, body) : await api.post<Expense>("/expenses", body);
      if (file) {
        const form = new FormData();
        form.append("file", file);
        await api.putForm(`/expenses/${x.id}/receipt`, form);
      }
      return x;
    }, expense ? t("common.saved") : t("common.added"));
    if (saved) onSaved();
  };

  return (
    <Modal title={expense ? t("exp.edit") : t("exp.new")} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" form="expense-form" disabled={busy || !f.amount}>{t("common.save")}</button>
    </>}>
      <form id="expense-form" className="form-grid" onSubmit={submit}>
        <Field label={t("exp.amount")} required>
          <input className="input" type="number" min={0.01} step="any" inputMode="decimal" value={f.amount} autoFocus
            onChange={(e) => setF({ ...f, amount: e.target.value })} required />
        </Field>
        <Field label={t("pay.currency")}>
          <CurrencySwitch value={f.currency} onChange={(c) => setF({ ...f, currency: c })} />
        </Field>
        <Field label={t("exp.category")}>
          <select className="input" value={f.category_id} onChange={(e) => setF({ ...f, category_id: e.target.value })}>
            <option value="">{t("exp.noCategory")}</option>
            {usable.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </Field>
        <Field label={t("exp.date")}>
          <input className="input" type="date" value={f.spent_on} onChange={(e) => setF({ ...f, spent_on: e.target.value })} required />
        </Field>
        <Field label={t("exp.payee")}>
          <input className="input" value={f.payee} placeholder={t("exp.payeeHint")} onChange={(e) => setF({ ...f, payee: e.target.value })} />
        </Field>
        <Field label={t("pay.method")}>
          <select className="input" value={f.method} onChange={(e) => setF({ ...f, method: e.target.value })}>
            {METHODS.map((m) => <option key={m} value={m}>{t(`exp.method.${m}`)}</option>)}
          </select>
        </Field>
        <Field label={t("f.notes")} full>
          <textarea className="input" rows={2} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />
        </Field>
        <Field label={t("exp.receipt")} full>
          <input className="input" type="file" accept="image/*,application/pdf" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          {expense?.receipt && !file && <a className="small" href={expense.receipt} target="_blank" rel="noreferrer">{t("exp.receiptOpen")}</a>}
        </Field>
      </form>
    </Modal>
  );
}

function CategoriesModal({ cats, onClose, onChanged }: { cats: ExpenseCategory[]; onClose: () => void; onChanged: () => void }) {
  const { t } = useI18n();
  const toast = useToast();
  const [name, setName] = useState("");
  const [rows, setRows] = useState(cats);
  const add = async () => {
    if (!name.trim()) return;
    const c = await api.post<ExpenseCategory>("/expenses/categories", { name: name.trim() });
    setRows((r) => [...r, c]); setName(""); onChanged();
  };
  const save = async (c: ExpenseCategory) => {
    await api.patch(`/expenses/categories/${c.id}`, { name: c.name, color: c.color });
    toast(t("common.saved")); onChanged();
  };
  const remove = async (c: ExpenseCategory) => {
    await api.del(`/expenses/categories/${c.id}`);
    setRows((r) => r.filter((x) => x.id !== c.id)); onChanged();
  };
  return (
    <Modal title={t("exp.categories")} onClose={onClose} footer={<button className="btn" onClick={onClose}>{t("common.close")}</button>}>
      <div className="stack" style={{ gap: 8 }}>
        {rows.filter((c) => c.is_active).map((c) => (
          <div key={c.id} className="row" style={{ gap: 8 }}>
            <input type="color" className="cat-color" value={c.color ?? "#64748b"}
              onChange={(e) => setRows((r) => r.map((x) => (x.id === c.id ? { ...x, color: e.target.value } : x)))} />
            <input className="input grow" value={c.code === "payroll" ? categoryName(c, t) : c.name} disabled={c.code === "payroll"}
              onChange={(e) => setRows((r) => r.map((x) => (x.id === c.id ? { ...x, name: e.target.value } : x)))} />
            <button className="btn sm" onClick={() => save(c)}>{t("common.save")}</button>
            {c.code !== "payroll" && (
              <button className="icon-btn del" onClick={() => remove(c)} aria-label={t("common.delete")}><Icon name="trash" size={16} /></button>
            )}
          </div>
        ))}
        <div className="row" style={{ gap: 8, marginTop: 6 }}>
          <input className="input grow" placeholder={t("exp.newCategory")} value={name} onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") add(); }} />
          <button className="btn sm primary" onClick={add}><Icon name="plus" size={14} /> {t("common.add")}</button>
        </div>
      </div>
    </Modal>
  );
}

export default function ExpensesPage() {
  const { t } = useI18n();
  const { can, userName } = useAuth();
  const toast = useToast();
  const [preset, setPreset] = useState("month");
  const [custom, setCustom] = useState(rangeFor("month"));
  const range = preset === "custom" ? custom : rangeFor(preset);
  const [currency, setCurrency] = useState("");
  const [cat, setCat] = useState("");
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const cats = useApi<ExpenseCategory[]>("/expenses/categories");
  const list = useApi<ExpenseList>("/expenses", { date_from: range.from, date_to: range.to, currency, category_id: cat, q: dq, limit: 300 });
  const [editing, setEditing] = useState<Expense | null | "new">(null);
  const [del, setDel] = useState<Expense | null>(null);
  const [catsOpen, setCatsOpen] = useState(false);
  const manage = can("expenses.manage");
  const catById = useMemo(() => new Map((cats.data ?? []).map((c) => [c.id, c])), [cats.data]);

  // the biggest categories first, measured in the main currency of the period
  const byCat = useMemo(() => {
    const rows = list.data?.by_category ?? [];
    const main = Object.keys(list.data?.totals ?? {})[0];
    return [...rows].sort((a, b) => Number(b.totals[main] ?? 0) - Number(a.totals[main] ?? 0));
  }, [list.data]);

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>{t("nav.expenses")}</h1>
          <div className="muted small">{t("exp.sub")}</div>
        </div>
        {manage && <button className="btn" onClick={() => setCatsOpen(true)}><Icon name="list" size={15} /> {t("exp.categories")}</button>}
        {manage && <button className="btn primary" onClick={() => setEditing("new")}><Icon name="plus" size={16} /> {t("exp.new")}</button>}
      </div>

      <div className="card card-pad exp-filters">
        <div className="seg">
          {["month", "last", "year", "custom"].map((p) => (
            <button key={p} className={preset === p ? "on" : ""} onClick={() => setPreset(p)}>{t(`exp.period.${p}`)}</button>
          ))}
        </div>
        {preset === "custom" && (
          <div className="row" style={{ gap: 6 }}>
            <input className="input sm" type="date" value={custom.from} onChange={(e) => setCustom({ ...custom, from: e.target.value })} />
            <span className="muted">—</span>
            <input className="input sm" type="date" value={custom.to} onChange={(e) => setCustom({ ...custom, to: e.target.value })} />
          </div>
        )}
        <select className="input sm" value={currency} onChange={(e) => setCurrency(e.target.value)} aria-label={t("pay.currency")}>
          <option value="">{t("exp.allCurrencies")}</option>
          {CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
        <select className="input sm" value={cat} onChange={(e) => setCat(e.target.value)} aria-label={t("exp.category")}>
          <option value="">{t("exp.allCategories")}</option>
          {(cats.data ?? []).map((c) => <option key={c.id} value={c.id}>{categoryName(c, t)}</option>)}
        </select>
        <div className="search-box grow">
          <Icon name="search" size={16} />
          <input className="input" placeholder={t("exp.search")} value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
      </div>

      <div className="grid grid-3 exp-totals">
        {CURRENCIES.map((c) => (
          <div key={c} className={`card stat${list.data?.totals[c] ? "" : " dim"}`}>
            <div className="label">{t("exp.total")} · {c}</div>
            <div className="value" style={{ fontSize: 22 }}>{fmtMoney(list.data?.totals[c] ?? 0, c)}</div>
          </div>
        ))}
      </div>

      {byCat.length > 0 && (
        <div className="card card-pad" style={{ marginBottom: 16 }}>
          <h3 style={{ marginBottom: 10 }}>{t("exp.byCategory")}</h3>
          <div className="exp-cats">
            {byCat.map((r) => {
              const c = r.category_id ? catById.get(r.category_id) : undefined;
              return (
                <button key={r.category_id ?? 0} className={`exp-cat${cat === String(r.category_id ?? "") ? " on" : ""}`}
                  onClick={() => setCat(cat === String(r.category_id ?? "") ? "" : String(r.category_id ?? ""))}>
                  <span className="dot" style={{ background: c?.color ?? "#94a3b8" }} />
                  <span className="grow">{categoryName(c, t)}</span>
                  <b>{Object.entries(r.totals).map(([cur, v]) => fmtMoney(v, cur)).join(" · ")}</b>
                </button>
              );
            })}
          </div>
        </div>
      )}

      <div className="card">
        {!list.data ? <Spinner /> : list.data.items.length === 0 ? <Empty>{t("exp.empty")}</Empty> : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr>
                <th>{t("exp.date")}</th><th>{t("exp.category")}</th><th>{t("exp.payee")}</th>
                <th className="hide-md">{t("pay.method")}</th><th className="right">{t("exp.amount")}</th><th />
              </tr></thead>
              <tbody>
                {list.data.items.map((x) => {
                  const c = x.category_id ? catById.get(x.category_id) : undefined;
                  return (
                    <tr key={x.id}>
                      <td className="nowrap">{fmtDate(x.spent_on)}</td>
                      <td><span className="cat-chip"><span className="dot" style={{ background: c?.color ?? "#94a3b8" }} />{categoryName(c, t)}</span></td>
                      <td>
                        <div>{x.payee ?? "—"}</div>
                        {x.note && <div className="small muted">{x.note}</div>}
                      </td>
                      <td className="hide-md">{t(`exp.method.${x.method}`)}</td>
                      <td className="right nowrap"><b>{fmtMoney(x.amount, x.currency)}</b></td>
                      <td className="right nowrap">
                        {x.receipt && <a className="icon-btn" href={x.receipt} target="_blank" rel="noreferrer" title={t("exp.receiptOpen")}><Icon name="clip" size={16} /></a>}
                        {x.payroll ? <Badge tone="info">HR</Badge> : manage && (
                          <>
                            <button className="btn sm" onClick={() => setEditing(x)}>{t("common.edit")}</button>{" "}
                            <button className="icon-btn del" onClick={() => setDel(x)} aria-label={t("common.delete")}><Icon name="trash" size={16} /></button>
                          </>
                        )}
                        {x.created_by_id && <div className="small muted">{userName(x.created_by_id)}</div>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {editing && cats.data && (
        <ExpenseModal expense={editing === "new" ? null : editing} cats={cats.data} onClose={() => setEditing(null)}
          onSaved={() => { setEditing(null); list.reload(); }} />
      )}
      {catsOpen && cats.data && <CategoriesModal cats={cats.data} onClose={() => setCatsOpen(false)} onChanged={cats.reload} />}
      {del && (
        <ConfirmDelete title={t("exp.delete")} name={`${fmtMoney(del.amount, del.currency)} · ${del.payee ?? ""}`}
          onClose={() => setDel(null)}
          onConfirm={async () => { await api.del(`/expenses/${del.id}`); toast(t("common.deleted")); list.reload(); }} />
      )}
    </>
  );
}
