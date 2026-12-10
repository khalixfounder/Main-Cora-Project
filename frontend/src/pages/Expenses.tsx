import { useMemo, useState, type FormEvent } from "react";
import { FilePick } from "../components/filepick";
import { MoneyInput } from "../components/money";
import { api } from "../api";
import { useAuth } from "../auth";
import { CurrencySwitch } from "../components/installations";
import { ColumnChart, compact } from "../components/charts";
import { AccountSelect } from "../components/paycard";
import { ConfirmDelete, Empty, Field, Icon, Modal, Spinner, useAction, useToast } from "../components/ui";
import { CURRENCIES, dayLabel as dayName, fmtMoney, monthLabel, toDateInput } from "../format";
import { useApi, useDebounced } from "../hooks";
import { useI18n } from "../i18n";
import { Delta } from "./Analytics";

export type ExpenseCategory = { id: number; name: string; code: string | null; color: string | null; position: number; is_active: boolean };
type Expense = {
  id: number; spent_on: string; category_id: number | null; amount: string; currency: string; method: string;
  payee: string | null; note: string | null; receipt: string | null; payroll: boolean; created_by_id: number | null;
  account_id: number | null;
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
    account_id: expense?.account_id ? String(expense.account_id) : "",
  });
  const [file, setFile] = useState<File | null>(null);
  const { busy, run } = useAction();
  const usable = cats.filter((c) => c.code !== "payroll" && (c.is_active || String(c.id) === f.category_id));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const body = { ...f, category_id: f.category_id ? Number(f.category_id) : null, payee: f.payee || null, note: f.note || null,
      account_id: f.account_id ? Number(f.account_id) : null };
    let waiting: number | null = null;
    const saved = await run(async () => {
      const x = expense ? await api.patch<Expense>(`/expenses/${expense.id}`, body) : await api.post<Expense>("/expenses", body).catch(async (err) => {
        // sent to the owner: the receipt goes along with the request
        if (err?.code === "approval_pending" && err.details?.id) {
          waiting = Number(err.details.id);
          if (file) {
            const form = new FormData();
            form.append("file", file);
            await api.putForm(`/approvals/${waiting}/receipt`, form).catch(() => undefined);
          }
        }
        throw err;
      });
      if (file) {
        const form = new FormData();
        form.append("file", file);
        await api.putForm(`/expenses/${x.id}/receipt`, form);
      }
      return x;
    }, expense ? t("common.saved") : t("common.added"));
    if (saved) onSaved();
    else if (waiting) onClose();
  };

  return (
    <Modal title={expense ? t("exp.edit") : t("exp.new")} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" form="expense-form" disabled={busy || !f.amount}>{t("common.save")}</button>
    </>}>
      <form id="expense-form" className="form-grid" onSubmit={submit}>
        <Field label={t("exp.amount")} required>
          <MoneyInput value={f.amount} autoFocus onChange={(v) => setF({ ...f, amount: v })} required />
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
        <AccountSelect value={f.account_id} onChange={(v) => setF({ ...f, account_id: v })} method={f.method} full />
        <Field label={t("f.notes")} full>
          <textarea className="input" rows={2} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />
        </Field>
        <div className="field full">
          <span>{t("exp.receipt")}</span>
          <FilePick file={file} onChange={setFile} existing={expense?.receipt} existingLabel={t("exp.receiptOpen")} />
        </div>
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

type Trend = { months: string[]; series: Record<string, string[]> };
const METHOD_ICON: Record<string, string> = { cash: "wallet", card: "card", transfer: "repeat" };
const tint = (hex: string | null | undefined, a = "1f") => `${hex && /^#[0-9a-f]{6}$/i.test(hex) ? hex : "#94a3b8"}${a}`;

export default function ExpensesPage() {
  const { t, lang } = useI18n();
  const { can, userName, settings } = useAuth();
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
  const trend = useApi<Trend>("/expenses/trend", { months: 12, category_id: cat });
  const [editing, setEditing] = useState<Expense | null | "new">(null);
  const [del, setDel] = useState<Expense | null>(null);
  const [catsOpen, setCatsOpen] = useState(false);
  const manage = can("expenses.manage");
  const catById = useMemo(() => new Map((cats.data ?? []).map((c) => [c.id, c])), [cats.data]);
  const totals = list.data?.totals ?? {};

  // the currency the page is told in: the one filtered on, else the biggest spend, else the default
  const fallback = settings?.default_currency || "TJS";
  const main = currency || (totals[fallback] ? fallback : Object.keys(totals)[0]) || fallback;
  const mainTotal = Number(totals[main] ?? 0);
  const others = Object.entries(totals).filter(([c]) => c !== main);

  // this month against the last one (or last against the one before)
  const series = (trend.data?.series[main] ?? []).map(Number);
  const prevIdx = preset === "month" ? series.length - 2 : preset === "last" ? series.length - 3 : -1;
  const prev = prevIdx >= 0 && series[prevIdx] ? series[prevIdx] : undefined;

  const days = useMemo(() => {
    const from = new Date(range.from), to = new Date(Math.min(new Date(range.to).getTime(), Date.now()));
    return Math.max(1, Math.round((to.getTime() - from.getTime()) / 86_400_000) + 1);
  }, [range.from, range.to]);

  // categories by their share of the main currency
  const byCat = useMemo(() => {
    const rows = (list.data?.by_category ?? []).map((r) => ({ ...r, main: Number(r.totals[main] ?? 0) }));
    return rows.sort((a, b) => b.main - a.main);
  }, [list.data, main]);
  const top = byCat[0]?.main ? byCat[0] : undefined;

  // rows grouped by day, newest first, with the day's total
  const groups = useMemo(() => {
    const out: { day: string; items: Expense[]; sum: Record<string, number> }[] = [];
    for (const x of list.data?.items ?? []) {
      let g = out[out.length - 1];
      if (!g || g.day !== x.spent_on) { g = { day: x.spent_on, items: [], sum: {} }; out.push(g); }
      g.items.push(x);
      g.sum[x.currency] = (g.sum[x.currency] ?? 0) + Number(x.amount);
    }
    return out;
  }, [list.data]);
  const todayStr = today();
  const yesterday = toDateInput(new Date(Date.now() - 86_400_000).toISOString());
  const dayLabel = (d: string) => d === todayStr ? t("exp.today") : d === yesterday ? t("exp.yesterday")
    : dayName(d, lang);
  const monthTick = (k: string) => monthLabel(k, lang);
  const monthTitle = (k: string) => monthLabel(k, lang, "long");
  const catOf = (id: number | null) => (id ? catById.get(id) : undefined);

  return (
    <>
      <div className="hero exp-hero">
        <div className="grow">
          <div className="date"><Icon name="wallet" size={14} /> {t("nav.expenses")} · {t(`exp.period.${preset}`)}</div>
          <div className="exp-hero-value">
            {fmtMoney(mainTotal, main)}
            {prev !== undefined && <Delta now={mainTotal} prev={prev} lowerIsBetter />}
          </div>
          <div className="exp-hero-pills">
            {others.map(([c, v]) => <span key={c} className="pill">{fmtMoney(v, c)}</span>)}
            {prev !== undefined && <span className="muted-inv">{t("exp.vsLast")}: {fmtMoney(prev, main)}</span>}
          </div>
        </div>
        <div className="kpis">
          <div className="kpi"><div className="n">{list.data?.total ?? "—"}</div><div className="l">{t("exp.countLabel")}</div></div>
          <div className="kpi"><div className="n">{fmtMoney(Math.round(mainTotal / days), main)}</div><div className="l">{t("exp.perDay")}</div></div>
          {top && <div className="kpi"><div className="n exp-top">{categoryName(catOf(top.category_id), t)}</div><div className="l">{t("exp.topCat")} · {Math.round((top.main / (mainTotal || 1)) * 100)}%</div></div>}
        </div>
        {manage && (
          <div className="exp-hero-actions">
            <button className="btn ghost-inv" onClick={() => setCatsOpen(true)}><Icon name="list" size={15} /> {t("exp.categories")}</button>
            <button className="btn primary" onClick={() => setEditing("new")}><Icon name="plus" size={16} /> {t("exp.new")}</button>
          </div>
        )}
      </div>

      <div className="exp-filters">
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
        <div className="seg">
          <button className={currency === "" ? "on" : ""} onClick={() => setCurrency("")}>{t("exp.allCur")}</button>
          {CURRENCIES.map((c) => <button key={c} className={currency === c ? "on" : ""} onClick={() => setCurrency(c)}>{c}</button>)}
        </div>
        <select className="input sm" value={cat} onChange={(e) => setCat(e.target.value)} aria-label={t("exp.category")}>
          <option value="">{t("exp.allCategories")}</option>
          {(cats.data ?? []).map((c) => <option key={c.id} value={c.id}>{categoryName(c, t)}</option>)}
        </select>
        <div className="search-box grow">
          <Icon name="search" size={16} />
          <input className="input" placeholder={t("exp.search")} value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
      </div>

      <div className="exp-grid">
        <div className="card an-panel">
          <div className="an-panel-head">
            <h3>{t("exp.trend")}</h3>
            <div className="muted small">{t("exp.trendSub", { cur: main })}</div>
          </div>
          {!trend.data ? <Spinner /> : (
            <ColumnChart labels={trend.data.months} values={series.length ? series : trend.data.months.map(() => 0)}
              tick={monthTick} title={monthTitle} name={`${t("nav.expenses")} · ${main}`}
              format={compact} color="#f47230" height={240} />
          )}
        </div>
        <div className="card an-panel">
          <div className="an-panel-head">
            <h3>{t("exp.byCategory")}</h3>
            <div className="muted small">{t("exp.shareSub", { cur: main })}</div>
          </div>
          {byCat.length === 0 ? <div className="muted small viz-empty">{t("exp.empty")}</div> : (
            <div className="exp-share">
              {byCat.map((r) => {
                const c = catOf(r.category_id);
                const id = String(r.category_id ?? "");
                const pct = mainTotal ? (r.main / mainTotal) * 100 : 0;
                const extra = Object.entries(r.totals).filter(([cur]) => cur !== main);
                return (
                  <button key={id || "none"} className={`exp-share-row${cat === id && id ? " on" : ""}`} onClick={() => setCat(cat === id ? "" : id)}>
                    <span className="exp-ico" style={{ background: tint(c?.color), color: c?.color ?? "#64748b" }}>
                      {c?.code === "payroll" ? <Icon name="briefcase" size={15} /> : categoryName(c, t).slice(0, 1).toUpperCase()}
                    </span>
                    <span className="exp-share-main">
                      <span className="exp-share-head">
                        <span className="name">{categoryName(c, t)}</span>
                        <b>{r.main ? fmtMoney(r.main, main) : "—"}</b>
                        <small>{r.main ? `${Math.round(pct)}%` : ""}</small>
                      </span>
                      <span className="exp-share-track"><span style={{ width: `${Math.max(pct, r.main ? 2 : 0)}%`, background: c?.color ?? "#94a3b8" }} /></span>
                      {extra.length > 0 && <span className="small muted">{extra.map(([cur, v]) => fmtMoney(v, cur)).join(" · ")}</span>}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>

      <div className="card exp-list">
        {!list.data ? <Spinner /> : groups.length === 0 ? (
          <Empty>
            <div className="stack" style={{ alignItems: "center", gap: 10 }}>
              <span>{t("exp.empty")}</span>
              {manage && <button className="btn primary sm" onClick={() => setEditing("new")}><Icon name="plus" size={14} /> {t("exp.new")}</button>}
            </div>
          </Empty>
        ) : groups.map((g) => (
          <div key={g.day} className="exp-day">
            <div className="exp-day-head">
              <span>{dayLabel(g.day)}</span>
              <b>{Object.entries(g.sum).map(([c, v]) => fmtMoney(v, c)).join(" · ")}</b>
            </div>
            {g.items.map((x) => {
              const c = catOf(x.category_id);
              return (
                <div key={x.id} className="exp-row">
                  <span className="exp-ico lg" style={{ background: tint(c?.color), color: c?.color ?? "#64748b" }}>
                    {x.payroll ? <Icon name="briefcase" size={18} /> : categoryName(c, t).slice(0, 1).toUpperCase()}
                  </span>
                  <div className="exp-row-main">
                    <div className="exp-row-title">{x.payee || categoryName(c, t)}{x.payroll && <span className="hr-tag">HR</span>}</div>
                    <div className="exp-row-sub">
                      <span className="cat-chip"><span className="dot" style={{ background: c?.color ?? "#94a3b8" }} />{categoryName(c, t)}</span>
                      <span><Icon name={METHOD_ICON[x.method] ?? "wallet"} size={13} /> {t(`exp.method.${x.method}`)}</span>
                      {x.created_by_id && <span className="hide-md">{userName(x.created_by_id)}</span>}
                      {x.note && <span className="exp-note">{x.note}</span>}
                    </div>
                  </div>
                  <div className="exp-row-amount">−{fmtMoney(x.amount, x.currency)}</div>
                  <div className="exp-row-actions">
                    {x.receipt && <a className="icon-btn" href={x.receipt} target="_blank" rel="noreferrer" title={t("exp.receiptOpen")}><Icon name="clip" size={16} /></a>}
                    {!x.payroll && manage && (
                      <>
                        <button className="icon-btn" onClick={() => setEditing(x)} title={t("common.edit")} aria-label={t("common.edit")}><Icon name="edit" size={16} /></button>
                        <button className="icon-btn del" onClick={() => setDel(x)} aria-label={t("common.delete")}><Icon name="trash" size={16} /></button>
                      </>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        ))}
      </div>

      {editing && cats.data && (
        <ExpenseModal expense={editing === "new" ? null : editing} cats={cats.data} onClose={() => setEditing(null)}
          onSaved={() => { setEditing(null); list.reload(); trend.reload(); }} />
      )}
      {catsOpen && cats.data && <CategoriesModal cats={cats.data} onClose={() => setCatsOpen(false)} onChanged={cats.reload} />}
      {del && (
        <ConfirmDelete title={t("exp.delete")} name={`${fmtMoney(del.amount, del.currency)} · ${del.payee ?? ""}`}
          onClose={() => setDel(null)}
          onConfirm={async () => { await api.del(`/expenses/${del.id}`); toast(t("common.deleted")); list.reload(); trend.reload(); }} />
      )}
    </>
  );
}
