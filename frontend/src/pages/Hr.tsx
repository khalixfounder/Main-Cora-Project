import { useState, type FormEvent } from "react";
import { MoneyInput } from "../components/money";
import { useSearchParams } from "react-router-dom";
import { api } from "../api";
import { confirmDialog } from "../components/dialogs";
import { useAuth } from "../auth";
import { Avatar, CurrencySwitch } from "../components/installations";
import { AccountSelect } from "../components/paycard";
import { PhoneActions, PhoneInput } from "../components/phone";
import { Badge, ConfirmDelete, Empty, Field, Icon, Modal, Spinner, useAction, useToast } from "../components/ui";
import { fmtDate, fmtMoney, monthLabel, toDateInput } from "../format";
import { useApi, useDebounced } from "../hooks";
import { useI18n } from "../i18n";
import type { Role, User } from "../types";

type Employee = {
  id: number; full_name: string; user_id: number | null; phone: string | null; position: string | null; department: string | null;
  employment: string; status: string; hired_on: string | null; left_on: string | null; birth_date: string | null;
  salary: string; profit_percent: string; currency: string; pay_day: number | null; passport: string | null; tax_id: string | null; card: string | null;
  address: string | null; emergency_contact: string | null; notes: string | null; away: { kind: string; until: string } | null;
};
type Entry = { id: number; employee_id: number; period: string; kind: string; amount: string; currency: string; paid_on: string; method: string; note: string | null; created_by_id: number | null };
type AbsenceRow = { id: number; employee_id: number; kind: string; starts_on: string; ends_on: string; note: string | null; days: number };
type EmployeeCard = Employee & { entries: Entry[]; absences: AbsenceRow[] };
type SheetRow = { employee_id: number; full_name: string; position: string | null; currency: string; salary: string; profit_percent: string; profit_base: string; profit_share: string; bonus: string; deduction: string; advance: string; paid: string; due: string; days_away: number; pay_day: number | null; status: string };
type Sheet = { period: string; rows: SheetRow[]; totals: Record<string, Record<string, string>> };

const TABS = ["people", "payroll", "absences"] as const;
const ENTRY_KINDS = ["advance", "bonus", "deduction", "salary"] as const;
const ABS_KINDS = ["vacation", "sick", "unpaid", "trip", "other"] as const;
const METHODS = ["cash", "card", "transfer"] as const;
const thisMonth = () => toDateInput(new Date().toISOString()).slice(0, 7);
const today = () => toDateInput(new Date().toISOString());

function statusTone(s: string): "success" | "warning" | "info" | undefined {
  return s === "working" ? "success" : s === "left" ? undefined : s === "sick" ? "warning" : "info";
}

function EmployeeForm({ employee, onClose, onSaved }: { employee: Employee | null; onClose: () => void; onSaved: (e: Employee) => void }) {
  const { t, lang } = useI18n();
  const { settings, can } = useAuth();
  const toast = useToast();
  const users = useApi<{ items: User[] }>("/users", { limit: 500 });
  const roles = useApi<Role[]>(can("users.create") ? "/roles" : null);
  const [acc, setAcc] = useState({ email: "", phone: "", password: "", role: "", show: true });
  const e = employee;
  const [f, setF] = useState({
    full_name: e?.full_name ?? "", user_id: e?.user_id ? String(e.user_id) : "", phone: e?.phone ?? "",
    position: e?.position ?? "", department: e?.department ?? "", employment: e?.employment ?? "full",
    status: e?.status ?? "working", hired_on: e?.hired_on ?? "", left_on: e?.left_on ?? "", birth_date: e?.birth_date ?? "",
    salary: e?.salary ?? "", profit_percent: e && Number(e.profit_percent) ? String(Number(e.profit_percent)) : "", currency: e?.currency ?? settings?.default_currency ?? "TJS", pay_day: e?.pay_day ? String(e.pay_day) : "",
    passport: e?.passport ?? "", tax_id: e?.tax_id ?? "", card: e?.card ?? "", address: e?.address ?? "",
    emergency_contact: e?.emergency_contact ?? "", notes: e?.notes ?? "",
  });
  const { busy, run } = useAction();
  const set = (k: keyof typeof f) => (ev: { target: { value: string } }) => setF((s) => ({ ...s, [k]: ev.target.value }));
  const submit = async (ev: FormEvent) => {
    ev.preventDefault();
    const n = (v: string) => (v.trim() ? v.trim() : null);
    const body = {
      ...f, user_id: f.user_id && f.user_id !== "new" ? Number(f.user_id) : null as number | null, phone: n(f.phone), position: n(f.position), department: n(f.department),
      hired_on: n(f.hired_on), left_on: n(f.left_on), birth_date: n(f.birth_date), salary: f.salary || "0", profit_percent: f.profit_percent.trim().replace(",", ".") || "0",
      pay_day: f.pay_day ? Number(f.pay_day) : null, passport: n(f.passport), tax_id: n(f.tax_id), card: n(f.card),
      address: n(f.address), emergency_contact: n(f.emergency_contact), notes: n(f.notes),
    };
    if (f.user_id === "new") {
      if (!acc.email.trim() && !(acc.phone || f.phone)) return toast(t("hr.acc.needLogin"), true);
      if (acc.password.length < 8) return toast(t("team.password.hint"), true);
      const u = await run(() => api.post<User>("/users", {
        full_name: f.full_name.trim(), email: acc.email.trim() || null, phone: n(acc.phone) ?? n(f.phone), password: acc.password,
        role_ids: acc.role ? [Number(acc.role)] : [], language: lang,
      }), t("hr.acc.created"));
      if (!u) return;
      body.user_id = u.id;
      setF((s) => ({ ...s, user_id: String(u.id) }));
      users.reload();
    }
    const saved = await run(() => (e ? api.patch<Employee>(`/hr/employees/${e.id}`, body) : api.post<Employee>("/hr/employees", body)),
      e ? t("common.saved") : t("common.added"));
    if (saved) onSaved(saved);
  };
  return (
    <Modal wide title={e ? t("hr.editEmployee") : t("hr.newEmployee")} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" form="hr-form" disabled={busy}>{t("common.save")}</button>
    </>}>
      <form id="hr-form" className="form-grid" onSubmit={submit}>
        <Field label={t("team.fullName")} required><input className="input" value={f.full_name} onChange={set("full_name")} required autoFocus /></Field>
        <Field label={t("f.phone")}><PhoneInput value={f.phone} onChange={(v) => setF((s) => ({ ...s, phone: v }))} /></Field>
        <Field label={t("hr.position")}><input className="input" value={f.position} onChange={set("position")} placeholder={t("hr.positionHint")} /></Field>
        <Field label={t("hr.department")}><input className="input" value={f.department} onChange={set("department")} /></Field>
        <Field label={t("hr.salary")}>
          <MoneyInput value={f.salary} onChange={(v) => setF((s) => ({ ...s, salary: v }))} />
        </Field>
        <Field label={t("hr.profitPercent")} hint={t("hr.profitPercentHint")}>
          <input className="input" type="number" min={0} max={100} step="0.01" value={f.profit_percent} onChange={set("profit_percent")} placeholder="0" />
        </Field>
        <Field label={t("pay.currency")}><CurrencySwitch value={f.currency} onChange={(c) => setF((s) => ({ ...s, currency: c }))} /></Field>
        <Field label={t("hr.payDay")}><input className="input" type="number" min={1} max={31} value={f.pay_day} onChange={set("pay_day")} placeholder="10" /></Field>
        <Field label={t("hr.employment")}>
          <select className="input" value={f.employment} onChange={set("employment")}>
            {["full", "part", "contract", "intern"].map((k) => <option key={k} value={k}>{t(`hr.employment.${k}`)}</option>)}
          </select>
        </Field>
        <Field label={t("hr.hiredOn")}><input className="input" type="date" value={f.hired_on} onChange={set("hired_on")} /></Field>
        <Field label={t("col.status")}>
          <select className="input" value={f.status} onChange={set("status")}>
            {["working", "vacation", "sick", "left"].map((k) => <option key={k} value={k}>{t(`hr.status.${k}`)}</option>)}
          </select>
        </Field>
        {f.status === "left" && <Field label={t("hr.leftOn")}><input className="input" type="date" value={f.left_on} onChange={set("left_on")} /></Field>}
        <Field label={t("hr.login")}>
          <select className="input" value={f.user_id} onChange={set("user_id")}>
            <option value="">{t("hr.noLogin")}</option>
            {can("users.create") && <option value="new">+ {t("hr.acc.new")}</option>}
            {(users.data?.items ?? []).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </select>
        </Field>
        {f.user_id === "new" && (
          <div className="hr-acc" style={{ gridColumn: "1 / -1" }}>
            <div className="hr-acc-head"><Icon name="key" size={16} /> <b>{t("hr.acc.title")}</b><small>{t("hr.acc.lead")}</small></div>
            <div className="form-grid">
              <Field label={t("hr.acc.email")} hint={t("hr.acc.emailHint")}>
                <input className="input" type="email" value={acc.email} onChange={(ev) => setAcc({ ...acc, email: ev.target.value })}
                  placeholder="ism@gmail.com" autoComplete="off" />
              </Field>
              <Field label={t("hr.acc.phone")} hint={t("hr.acc.phoneHint")}>
                <PhoneInput value={acc.phone || f.phone} onChange={(v) => setAcc({ ...acc, phone: v })} />
              </Field>
              <Field label={t("login.password")} required hint={t("team.password.hint")}>
                <div className="row" style={{ gap: 6 }}>
                  <input className="input" type={acc.show ? "text" : "password"} value={acc.password} minLength={8} required
                    onChange={(ev) => setAcc({ ...acc, password: ev.target.value })} autoComplete="new-password" />
                  <button type="button" className="btn" title={t("hr.acc.generate")} onClick={() => setAcc({ ...acc, password: genPassword(), show: true })}>
                    <Icon name="key" size={14} /> {t("hr.acc.generate")}
                  </button>
                </div>
              </Field>
              <Field label={t("hr.acc.role")}>
                <select className="input" value={acc.role} onChange={(ev) => setAcc({ ...acc, role: ev.target.value })}>
                  <option value="">—</option>
                  {(roles.data ?? []).map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
                </select>
              </Field>
            </div>
            <small className="muted">{t("hr.acc.tell")}</small>
          </div>
        )}
        <Field label={t("hr.birthDate")}><input className="input" type="date" value={f.birth_date} onChange={set("birth_date")} /></Field>
        <Field label={t("hr.passport")}><input className="input" value={f.passport} onChange={set("passport")} /></Field>
        <Field label={t("hr.taxId")}><input className="input" value={f.tax_id} onChange={set("tax_id")} /></Field>
        <Field label={t("hr.card")}><input className="input" value={f.card} onChange={set("card")} inputMode="numeric" /></Field>
        <Field label={t("f.address")}><input className="input" value={f.address} onChange={set("address")} /></Field>
        <Field label={t("hr.emergency")}><input className="input" value={f.emergency_contact} onChange={set("emergency_contact")} placeholder={t("hr.emergencyHint")} /></Field>
        <Field label={t("f.notes")} full><textarea className="input" rows={2} value={f.notes} onChange={set("notes")} /></Field>
      </form>
    </Modal>
  );
}

function EntryForm({ employee, kind, period, onClose, onSaved }: {
  employee: { id: number; full_name: string; currency: string }; kind: string; period: string; onClose: () => void; onSaved: () => void;
}) {
  const { t } = useI18n();
  const [f, setF] = useState({ kind, period, amount: "", paid_on: today(), method: "cash", note: "", account_id: "" });
  const { busy, run } = useAction();
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const ok = await run(() => api.post(`/hr/employees/${employee.id}/entries`, {
      ...f, note: f.note || null, account_id: f.account_id ? Number(f.account_id) : null,
    }), t("common.saved"));
    if (ok) onSaved();
  };
  return (
    <Modal title={`${t(`hr.kind.${f.kind}`)}: ${employee.full_name}`} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" form="entry-form" disabled={busy || !f.amount}>{t("common.save")}</button>
    </>}>
      <form id="entry-form" className="form-grid" onSubmit={submit}>
        <Field label={t("hr.entryKind")}>
          <select className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
            {ENTRY_KINDS.map((k) => <option key={k} value={k}>{t(`hr.kind.${k}`)}</option>)}
          </select>
        </Field>
        <Field label={`${t("exp.amount")} (${employee.currency})`} required>
          <MoneyInput value={f.amount} autoFocus onChange={(v) => setF({ ...f, amount: v })} required />
        </Field>
        <Field label={t("hr.period")}><input className="input" type="month" value={f.period} onChange={(e) => setF({ ...f, period: e.target.value })} required /></Field>
        <Field label={t("exp.date")}><input className="input" type="date" value={f.paid_on} onChange={(e) => setF({ ...f, paid_on: e.target.value })} /></Field>
        {(f.kind === "advance" || f.kind === "salary") && (
          <Field label={t("pay.method")}>
            <select className="input" value={f.method} onChange={(e) => setF({ ...f, method: e.target.value })}>
              {METHODS.map((m) => <option key={m} value={m}>{t(`exp.method.${m}`)}</option>)}
            </select>
          </Field>
        )}
        {(f.kind === "advance" || f.kind === "salary") && <AccountSelect value={f.account_id} onChange={(v) => setF({ ...f, account_id: v })} />}
        <Field label={t("f.notes")} full><input className="input" value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></Field>
        <p className="small muted" style={{ gridColumn: "1 / -1", margin: 0 }}>{t(`hr.kindHint.${f.kind}`)}</p>
      </form>
    </Modal>
  );
}

function AbsenceForm({ employees, employeeId, onClose, onSaved }: { employees: Employee[]; employeeId?: number; onClose: () => void; onSaved: () => void }) {
  const { t } = useI18n();
  const [f, setF] = useState({ employee: employeeId ? String(employeeId) : "", kind: "vacation", starts_on: today(), ends_on: today(), note: "" });
  const { busy, run } = useAction();
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const ok = await run(() => api.post(`/hr/employees/${f.employee}/absences`, { kind: f.kind, starts_on: f.starts_on, ends_on: f.ends_on, note: f.note || null }), t("common.saved"));
    if (ok) onSaved();
  };
  return (
    <Modal title={t("hr.addAbsence")} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" form="abs-form" disabled={busy || !f.employee}>{t("common.save")}</button>
    </>}>
      <form id="abs-form" className="form-grid" onSubmit={submit}>
        <Field label={t("hr.employee")} required>
          <select className="input" value={f.employee} onChange={(e) => setF({ ...f, employee: e.target.value })} required disabled={!!employeeId}>
            <option value="">—</option>
            {employees.map((x) => <option key={x.id} value={x.id}>{x.full_name}</option>)}
          </select>
        </Field>
        <Field label={t("hr.absenceKind")}>
          <select className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
            {ABS_KINDS.map((k) => <option key={k} value={k}>{t(`hr.abs.${k}`)}</option>)}
          </select>
        </Field>
        <Field label={t("hr.from")}><input className="input" type="date" value={f.starts_on} onChange={(e) => setF({ ...f, starts_on: e.target.value })} /></Field>
        <Field label={t("hr.to")}><input className="input" type="date" value={f.ends_on} onChange={(e) => setF({ ...f, ends_on: e.target.value })} /></Field>
        <Field label={t("f.notes")} full><input className="input" value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></Field>
      </form>
    </Modal>
  );
}

/** One person: the card, every payment and fine, the days away. */
function EmployeeView({ id, employees, onClose, onChanged }: { id: number; employees: Employee[]; onClose: () => void; onChanged: () => void }) {
  const { t, lang } = useI18n();
  const { can, userName } = useAuth();
  const toast = useToast();
  const card = useApi<EmployeeCard>(`/hr/employees/${id}`);
  const [edit, setEdit] = useState(false);
  const [entry, setEntry] = useState<string | null>(null);
  const [absence, setAbsence] = useState(false);
  const [drop, setDrop] = useState(false);
  const manage = can("hr.manage");
  const e = card.data;
  const reload = () => { card.reload(); onChanged(); };
  return (
    <Modal wide title={e?.full_name ?? "…"} onClose={onClose} footer={<button className="btn" onClick={onClose}>{t("common.close")}</button>}>
      {!e ? <Spinner /> : (
        <div className="stack" style={{ gap: 16 }}>
          <div className="hr-head hr-profile">
            <Avatar name={e.full_name} size={56} />
            <div className="grow">
              <div className="row" style={{ gap: 8 }}>
                <b style={{ fontSize: 18 }}>{e.full_name}</b>
                <Badge tone={statusTone(e.away ? e.away.kind === "sick" ? "sick" : "vacation" : e.status)}>
                  {e.away ? `${t(`hr.abs.${e.away.kind}`)} · ${fmtDate(e.away.until)}` : t(`hr.status.${e.status}`)}
                </Badge>
              </div>
              <div className="muted">{[e.position, e.department].filter(Boolean).join(" · ") || "—"}</div>
              {e.phone && <div className="small">{e.phone} <PhoneActions phone={e.phone} sm /></div>}
            </div>
            <div className="right">
              <div className="small muted">{t("hr.salary")}</div>
              <b style={{ fontSize: 20 }}>{fmtMoney(e.salary, e.currency)}</b>
              {Number(e.profit_percent) > 0 && <div className="small muted">+ {t("hr.profitOf", { p: Number(e.profit_percent) })}</div>}
              {e.pay_day && <div className="small muted">{t("hr.payDayShort", { d: e.pay_day })}</div>}
            </div>
          </div>
          {manage && (
            <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
              <button className="btn sm" onClick={() => setEntry("advance")}><Icon name="wallet" size={14} /> {t("hr.kind.advance")}</button>
              <button className="btn sm" onClick={() => setEntry("bonus")}><Icon name="spark" size={14} /> {t("hr.kind.bonus")}</button>
              <button className="btn sm" onClick={() => setEntry("deduction")}><Icon name="alert" size={14} /> {t("hr.kind.deduction")}</button>
              <button className="btn sm" onClick={() => setAbsence(true)}><Icon name="calendar" size={14} /> {t("hr.addAbsence")}</button>
              <span className="grow" />
              <button className="btn sm" onClick={() => setEdit(true)}>{t("common.edit")}</button>
              {!e.entries.length && <button className="icon-btn del" onClick={() => setDrop(true)} aria-label={t("common.delete")}><Icon name="trash" size={16} /></button>}
            </div>
          )}
          <dl className="hr-facts">
            <div><dt>{t("hr.hiredOn")}</dt><dd>{fmtDate(e.hired_on)}</dd></div>
            <div><dt>{t("hr.employment")}</dt><dd>{t(`hr.employment.${e.employment}`)}</dd></div>
            <div><dt>{t("hr.birthDate")}</dt><dd>{fmtDate(e.birth_date)}</dd></div>
            <div><dt>{t("hr.login")}</dt><dd>{e.user_id ? userName(e.user_id) : "—"}</dd></div>
            <div><dt>{t("hr.passport")}</dt><dd>{e.passport ?? "—"}</dd></div>
            <div><dt>{t("hr.taxId")}</dt><dd>{e.tax_id ?? "—"}</dd></div>
            <div><dt>{t("hr.card")}</dt><dd>{e.card ?? "—"}</dd></div>
            <div><dt>{t("hr.emergency")}</dt><dd>{e.emergency_contact ?? "—"}</dd></div>
            <div><dt>{t("f.address")}</dt><dd>{e.address ?? "—"}</dd></div>
            {e.left_on && <div><dt>{t("hr.leftOn")}</dt><dd>{fmtDate(e.left_on)}</dd></div>}
          </dl>
          {e.notes && <p className="muted" style={{ margin: 0 }}>{e.notes}</p>}

          <div>
            <h3 style={{ marginBottom: 8 }}>{t("hr.history")}</h3>
            {e.entries.length === 0 ? <div className="muted small">{t("hr.noEntries")}</div> : (
              <div className="table-wrap"><table className="table">
                <thead><tr><th>{t("exp.date")}</th><th>{t("hr.entryKind")}</th><th>{t("hr.period")}</th><th className="right">{t("exp.amount")}</th><th /></tr></thead>
                <tbody>
                  {e.entries.map((x) => (
                    <tr key={x.id}>
                      <td>{fmtDate(x.paid_on)}</td>
                      <td><span className={`hr-kind k-${x.kind}`}>{t(`hr.kind.${x.kind}`)}</span>{x.note && <div className="small muted">{x.note}</div>}</td>
                      <td>{monthLabel(x.period, lang, "long")}</td>
                      <td className="right"><b>{x.kind === "deduction" ? "−" : ""}{fmtMoney(x.amount, x.currency)}</b></td>
                      <td className="right">{manage && (
                        <button className="icon-btn del" aria-label={t("common.delete")}
                          onClick={async () => { await api.del(`/hr/entries/${x.id}`); toast(t("common.deleted")); reload(); }}>
                          <Icon name="trash" size={15} />
                        </button>
                      )}</td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
            )}
          </div>
          <div>
            <h3 style={{ marginBottom: 8 }}>{t("hr.absences")}</h3>
            {e.absences.length === 0 ? <div className="muted small">{t("hr.noAbsences")}</div> : (
              <div className="stack" style={{ gap: 6 }}>
                {e.absences.map((a) => (
                  <div key={a.id} className="hr-abs">
                    <span className={`hr-kind a-${a.kind}`}>{t(`hr.abs.${a.kind}`)}</span>
                    <span>{fmtDate(a.starts_on)} — {fmtDate(a.ends_on)}</span>
                    <span className="muted">{t("hr.days", { n: a.days })}</span>
                    {a.note && <span className="muted small">{a.note}</span>}
                    <span className="grow" />
                    {manage && <button className="icon-btn del" aria-label={t("common.delete")}
                      onClick={async () => { await api.del(`/hr/absences/${a.id}`); reload(); }}><Icon name="trash" size={15} /></button>}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
      {edit && e && <EmployeeForm employee={e} onClose={() => setEdit(false)} onSaved={() => { setEdit(false); reload(); }} />}
      {entry && e && <EntryForm employee={e} kind={entry} period={thisMonth()} onClose={() => setEntry(null)} onSaved={() => { setEntry(null); reload(); }} />}
      {absence && e && <AbsenceForm employees={employees} employeeId={e.id} onClose={() => setAbsence(false)} onSaved={() => { setAbsence(false); reload(); }} />}
      {drop && e && <ConfirmDelete title={t("hr.deleteEmployee")} name={e.full_name} onClose={() => setDrop(false)}
        onConfirm={async () => { await api.del(`/hr/employees/${e.id}`); onChanged(); onClose(); }} />}
    </Modal>
  );
}

/** Given so far against what is owed for the month, as a share 0..1. */
function payShare(r: SheetRow | undefined): { given: number; payable: number; share: number } {
  if (!r) return { given: 0, payable: 0, share: 0 };
  const payable = Number(r.salary) + Number(r.profit_share) + Number(r.bonus) - Number(r.deduction);
  const given = Number(r.advance) + Number(r.paid);
  return { given, payable, share: payable > 0 ? Math.min(1, given / payable) : 0 };
}

function Progress({ share, tone }: { share: number; tone?: "ok" | "warn" }) {
  return <span className={`hr-progress${tone ? ` ${tone}` : ""}`}><span style={{ width: `${Math.round(share * 100)}%` }} /></span>;
}

function useTenure() {
  const { t } = useI18n();
  return (from: string | null) => {
    if (!from) return null;
    const a = new Date(`${from}T12:00:00`), b = new Date();
    let m = (b.getFullYear() - a.getFullYear()) * 12 + b.getMonth() - a.getMonth();
    if (b.getDate() < a.getDate()) m -= 1;
    if (m < 0) return null;
    const y = Math.floor(m / 12);
    m %= 12;
    if (!y && !m) return t("hr.newcomer");
    return [y ? t("hr.years", { n: y }) : "", m ? t("hr.months", { n: m }) : ""].filter(Boolean).join(" ");
  };
}

/** Everything written for a month in one currency: open it from the payroll card, remove a wrong line. */
function MonthEntries({ period, currency, manage, onClose, onChanged }: {
  period: string; currency: string; manage: boolean; onClose: () => void; onChanged: () => void;
}) {
  const { t, lang } = useI18n();
  const toast = useToast();
  const list = useApi<(Entry & { full_name: string })[]>("/hr/entries", { period, currency });
  const drop = async (x: Entry & { full_name: string }) => {
    const ok = await confirmDialog(t("hr.entryDeleteAsk", { kind: t(`hr.kind.${x.kind}`), amount: fmtMoney(x.amount, x.currency), name: x.full_name }),
      { danger: true, ok: t("common.delete") });
    if (!ok) return;
    try {
      await api.del(`/hr/entries/${x.id}`);
      toast(t("common.deleted"));
      list.reload();
      onChanged();
    } catch (e) {
      toast((e as Error).message, true);
    }
  };
  return (
    <Modal wide title={`${t("hr.monthEntries")} · ${monthLabel(period, lang, "long")} · ${currency}`} onClose={onClose}>
      {!list.data ? <Spinner /> : list.data.length === 0 ? <Empty>{t("hr.noEntries")}</Empty> : (
        <div className="table-wrap"><table className="table">
          <thead><tr><th>{t("exp.date")}</th><th>{t("hr.employee")}</th><th>{t("hr.entryKind")}</th><th className="right">{t("exp.amount")}</th><th /></tr></thead>
          <tbody>
            {list.data.map((x) => (
              <tr key={x.id}>
                <td className="nowrap">{fmtDate(x.paid_on)}</td>
                <td>{x.full_name}</td>
                <td><span className={`hr-kind k-${x.kind}`}>{t(`hr.kind.${x.kind}`)}</span>{x.note && <div className="small muted">{x.note}</div>}</td>
                <td className="right nowrap"><b>{x.kind === "deduction" ? "−" : ""}{fmtMoney(x.amount, x.currency)}</b></td>
                <td className="right">{manage && (
                  <button className="icon-btn del" aria-label={t("common.delete")} title={t("common.delete")} onClick={() => drop(x)}>
                    <Icon name="trash" size={15} />
                  </button>
                )}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </Modal>
  );
}

/** A readable starting password: no look-alike letters, 12 characters. */
function genPassword(): string {
  const abc = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  const buf = new Uint32Array(12);
  crypto.getRandomValues(buf);
  return Array.from(buf, (x) => abc[x % abc.length]).join("");
}

function PayrollTab({ open }: { open: (id: number) => void }) {
  const { t } = useI18n();
  const { can } = useAuth();
  const toast = useToast();
  const [period, setPeriod] = useState(thisMonth());
  const sheet = useApi<Sheet>("/hr/payroll", { period });
  const { run } = useAction();
  const [entry, setEntry] = useState<{ row: SheetRow; kind: string } | null>(null);
  const [payAll, setPayAll] = useState(false);
  const [payFrom, setPayFrom] = useState("");
  const [detail, setDetail] = useState<string | null>(null);
  const manage = can("hr.manage");
  const rows = sheet.data?.rows ?? [];
  const owed = rows.filter((r) => Number(r.due) > 0);
  const pay = async (r: SheetRow) => {
    if (await run(() => api.post("/hr/payroll/pay", { employee_id: r.employee_id, period }), t("hr.paidToast", { name: r.full_name }))) sheet.reload();
  };
  const payEveryone = async () => {
    for (const r of owed) await api.post("/hr/payroll/pay", { employee_id: r.employee_id, period, account_id: payFrom ? Number(payFrom) : null });
    toast(t("hr.paidAll", { n: owed.length }));
    sheet.reload();
  };
  return (
    <>
      {detail && <MonthEntries period={period} currency={detail} manage={manage} onClose={() => setDetail(null)} onChanged={sheet.reload} />}
      <div className="hr-toolbar">
        <input className="input sm" type="month" value={period} onChange={(e) => e.target.value && setPeriod(e.target.value)} style={{ width: 180 }} />
        <span className="muted small grow">{t("hr.payrollHint")}</span>
        {manage && owed.length > 1 && (
          <button className="btn primary" onClick={() => setPayAll(true)}><Icon name="wallet" size={15} /> {t("hr.payAll", { n: owed.length })}</button>
        )}
      </div>
      {sheet.data && Object.keys(sheet.data.totals).length > 0 && (
        <div className="hr-sum-grid">
          {Object.entries(sheet.data.totals).map(([cur, x]) => {
            const payable = Number(x.salary) + Number(x.profit_share) + Number(x.bonus) - Number(x.deduction);
            const given = Number(x.advance) + Number(x.paid);
            const share = payable > 0 ? Math.min(1, given / payable) : 0;
            return (
              <div key={cur} className="card hr-sum clickable" role="button" tabIndex={0} title={t("hr.monthEntriesOpen")}
                onClick={() => setDetail(cur)} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && setDetail(cur)}>
                <div className="hr-sum-top">
                  <div>
                    <div className="hr-sum-label">{Number(x.due) < 0 ? t("hr.overpaid") : t("hr.toPay")} · {cur}</div>
                    <div className={`hr-sum-value${Number(x.due) < 0 ? " neg" : ""}`}>{fmtMoney(Math.abs(Number(x.due)), cur)}</div>
                    {Number(x.due) < 0 && <div className="small neg">{t("hr.overpaid")}</div>}
                  </div>
                  <div className="hr-ring" style={{ ["--p" as string]: `${Math.round(share * 100)}` }}><span>{Math.round(share * 100)}%</span></div>
                </div>
                <Progress share={share} tone={share >= 1 ? "ok" : undefined} />
                <div className="hr-sum-meta">
                  <span>{t("hr.fund")}: <b>{fmtMoney(x.salary, cur)}</b></span>
                  {Number(x.profit_share) > 0 && <span className="pos">+{fmtMoney(x.profit_share, cur)} {t("hr.profitShort")}</span>}
                  {Number(x.bonus) > 0 && <span className="pos">+{fmtMoney(x.bonus, cur)}</span>}
                  {Number(x.deduction) > 0 && <span className="neg">−{fmtMoney(x.deduction, cur)}</span>}
                  <span>{t("hr.paidOut")}: <b>{fmtMoney(given, cur)}</b></span>
                </div>
              </div>
            );
          })}
        </div>
      )}
      <div className="card">
        {!sheet.data ? <Spinner /> : rows.length === 0 ? <Empty>{t("hr.emptyPeople")}</Empty> : (
          <div className="table-wrap"><table className="table hr-sheet">
            <thead><tr>
              <th>{t("hr.employee")}</th><th className="right">{t("hr.salary")}</th><th className="right">+ {t("hr.profitShort")}</th><th className="right hide-md">+ {t("hr.kind.bonus")}</th>
              <th className="right hide-md">− {t("hr.kind.deduction")}</th><th className="right">− {t("hr.kind.advance")}</th>
              <th className="right hide-md">− {t("hr.paid")}</th><th className="right">{t("hr.due")}</th><th />
            </tr></thead>
            <tbody>
              {rows.map((r) => {
                const due = Number(r.due);
                const s = payShare(r);
                return (
                  <tr key={r.employee_id}>
                    <td>
                      <button className="hr-person" onClick={() => open(r.employee_id)}>
                        <Avatar name={r.full_name} size={34} />
                        <span><b>{r.full_name}</b><small>{r.position ?? ""}{r.days_away ? ` · ${t("hr.awayDays", { n: r.days_away })}` : ""}</small></span>
                      </button>
                    </td>
                    <td className="right nowrap">{fmtMoney(r.salary, r.currency)}</td>
                    <td className="right nowrap pos" title={Number(r.profit_percent) ? t("hr.profitFrom", { p: Number(r.profit_percent), base: fmtMoney(r.profit_base, r.currency) }) : undefined}>
                      {Number(r.profit_share) ? `+${fmtMoney(r.profit_share, r.currency)}` : Number(r.profit_percent) ? `${Number(r.profit_percent)}%` : "—"}
                    </td>
                    <td className="right nowrap pos hide-md">{Number(r.bonus) ? `+${fmtMoney(r.bonus, r.currency)}` : "—"}</td>
                    <td className="right nowrap neg hide-md">{Number(r.deduction) ? `−${fmtMoney(r.deduction, r.currency)}` : "—"}</td>
                    <td className="right nowrap">{Number(r.advance) ? fmtMoney(r.advance, r.currency) : "—"}</td>
                    <td className="right nowrap hide-md">{Number(r.paid) ? fmtMoney(r.paid, r.currency) : "—"}</td>
                    <td className="right nowrap hr-due-cell">
                      {due > 0 ? <b>{fmtMoney(r.due, r.currency)}</b> : due < 0
                        ? <button className="hr-over" title={t("hr.monthEntriesOpen")} onClick={() => setDetail(r.currency)}>{t("hr.overpaid")}: <b>{fmtMoney(-due, r.currency)}</b></button>
                        : <span className="hr-done"><Icon name="check" size={14} /> {t("hr.settled")}</span>}
                      <Progress share={s.share} tone={s.share >= 1 ? "ok" : undefined} />
                    </td>
                    <td className="right nowrap">
                      {manage && (
                        <div className="hr-row-actions">
                          <button className="icon-btn" title={t("hr.addEntry")} aria-label={t("hr.addEntry")} onClick={() => setEntry({ row: r, kind: "advance" })}><Icon name="plus" size={16} /></button>
                          {due > 0 && <button className="btn sm primary" onClick={() => pay(r)}>{t("hr.pay")}</button>}
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table></div>
        )}
      </div>
      {entry && (
        <EntryForm employee={{ id: entry.row.employee_id, full_name: entry.row.full_name, currency: entry.row.currency }}
          kind={entry.kind} period={period} onClose={() => setEntry(null)} onSaved={() => { setEntry(null); sheet.reload(); }} />
      )}
      {payAll && (
        <Modal title={t("hr.payAllTitle")} onClose={() => setPayAll(false)} footer={<>
          <button className="btn" onClick={() => setPayAll(false)}>{t("common.cancel")}</button>
          <button className="btn primary" onClick={async () => { setPayAll(false); await payEveryone(); }}>{t("hr.payAll", { n: owed.length })}</button>
        </>}>
          <div className="stack" style={{ gap: 8 }}>
            {owed.map((r) => (
              <div key={r.employee_id} className="row" style={{ gap: 10 }}>
                <Avatar name={r.full_name} size={28} /><span className="grow">{r.full_name}</span><b>{fmtMoney(r.due, r.currency)}</b>
              </div>
            ))}
            <div className="form-grid" style={{ marginTop: 6 }}><AccountSelect value={payFrom} onChange={setPayFrom} full /></div>
            <div className="hr-payall-total">
              {Object.entries(sheet.data?.totals ?? {}).map(([cur, x]) => <b key={cur}>{fmtMoney(x.due, cur)}</b>)}
            </div>
          </div>
        </Modal>
      )}
    </>
  );
}

function AbsencesTab({ employees, open }: { employees: Employee[]; open: (id: number) => void }) {
  const { t } = useI18n();
  const { can } = useAuth();
  const list = useApi<{ items: AbsenceRow[] }>("/hr/absences");
  const [adding, setAdding] = useState(false);
  const name = (id: number) => employees.find((e) => e.id === id)?.full_name ?? `#${id}`;
  const now = today();
  const items = list.data?.items ?? [];
  const current = items.filter((a) => a.starts_on <= now && a.ends_on >= now);
  const upcoming = items.filter((a) => a.starts_on > now).sort((a, b) => a.starts_on.localeCompare(b.starts_on));
  const daysLeft = (d: string) => Math.round((new Date(`${d}T12:00:00`).getTime() - new Date(`${now}T12:00:00`).getTime()) / 86_400_000);
  const Block = ({ a, soon }: { a: AbsenceRow; soon?: boolean }) => (
    <button className={`card hr-away a-${a.kind}`} onClick={() => open(a.employee_id)}>
      <Avatar name={name(a.employee_id)} size={40} />
      <span className="grow">
        <b>{name(a.employee_id)}</b>
        <small><span className={`hr-kind a-${a.kind}`}>{t(`hr.abs.${a.kind}`)}</span> {fmtDate(a.starts_on)} — {fmtDate(a.ends_on)}</small>
      </span>
      <span className="hr-away-days">
        <b>{soon ? daysLeft(a.starts_on) : daysLeft(a.ends_on) + 1}</b>
        <small>{soon ? t("hr.startsIn") : t("hr.daysLeft")}</small>
      </span>
    </button>
  );
  return (
    <>
      <div className="hr-toolbar">
        <span className="grow" />
        {can("hr.manage") && <button className="btn primary" onClick={() => setAdding(true)}><Icon name="plus" size={15} /> {t("hr.addAbsence")}</button>}
      </div>
      {(current.length > 0 || upcoming.length > 0) && (
        <div className="hr-away-grid">
          {current.length > 0 && (
            <div>
              <h3 className="hr-h">{t("hr.awayNow")} <span className="count-chip">{current.length}</span></h3>
              <div className="stack" style={{ gap: 8 }}>{current.map((a) => <Block key={a.id} a={a} />)}</div>
            </div>
          )}
          {upcoming.length > 0 && (
            <div>
              <h3 className="hr-h">{t("hr.upcoming")} <span className="count-chip">{upcoming.length}</span></h3>
              <div className="stack" style={{ gap: 8 }}>{upcoming.slice(0, 6).map((a) => <Block key={a.id} a={a} soon />)}</div>
            </div>
          )}
        </div>
      )}
      <div className="card">
        {!list.data ? <Spinner /> : items.length === 0 ? <Empty>{t("hr.noAbsences")}</Empty> : (
          <div className="table-wrap"><table className="table">
            <thead><tr><th>{t("hr.employee")}</th><th>{t("hr.absenceKind")}</th><th>{t("hr.from")}</th><th>{t("hr.to")}</th><th className="right">{t("hr.daysCol")}</th></tr></thead>
            <tbody>
              {items.map((a) => (
                <tr key={a.id} className={a.starts_on <= now && a.ends_on >= now ? "row-now" : ""}>
                  <td><button className="hr-person" onClick={() => open(a.employee_id)}><Avatar name={name(a.employee_id)} size={30} /><span><b>{name(a.employee_id)}</b></span></button></td>
                  <td><span className={`hr-kind a-${a.kind}`}>{t(`hr.abs.${a.kind}`)}</span>{a.note && <div className="small muted">{a.note}</div>}</td>
                  <td>{fmtDate(a.starts_on)}</td><td>{fmtDate(a.ends_on)}</td><td className="right"><b>{a.days}</b></td>
                </tr>
              ))}
            </tbody>
          </table></div>
        )}
      </div>
      {adding && <AbsenceForm employees={employees} onClose={() => setAdding(false)} onSaved={() => { setAdding(false); list.reload(); }} />}
    </>
  );
}

const STATUS_DOT: Record<string, string> = { working: "#10b981", vacation: "#3b82f6", sick: "#f43f5e", left: "#94a3b8", trip: "#f59e0b", unpaid: "#64748b", other: "#64748b" };

function EmployeeCardTile({ e, row, onOpen }: { e: Employee; row?: SheetRow; onOpen: () => void }) {
  const { t } = useI18n();
  const tenure = useTenure();
  const s = payShare(row);
  const state = e.away ? e.away.kind : e.status;
  const label = e.away ? `${t(`hr.abs.${e.away.kind}`)} · ${fmtDate(e.away.until)}` : t(`hr.status.${e.status}`);
  return (
    <button className={`card hr-tile${e.status === "left" ? " gone" : ""}`} onClick={onOpen}>
      <div className="hr-tile-top">
        <span className="hr-av"><Avatar name={e.full_name} size={48} /><i style={{ background: STATUS_DOT[state] ?? "#94a3b8" }} /></span>
        <span className="hr-tile-name">
          <b>{e.full_name}</b>
          <small>{e.position ?? "—"}</small>
        </span>
      </div>
      <div className="hr-tile-chips">
        <span className="hr-status" style={{ color: STATUS_DOT[state], background: `${STATUS_DOT[state] ?? "#94a3b8"}1a` }}>{label}</span>
        {e.department && <span className="hr-chip">{e.department}</span>}
      </div>
      <div className="hr-tile-salary">
        <span className="small muted">{t("hr.salary")}</span>
        <b>{Number(e.salary) ? fmtMoney(e.salary, e.currency) : "—"}</b>
      </div>
      {row && s.payable > 0 && (
        <div className="hr-tile-pay">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span className="small muted">{t("hr.thisMonth")}</span>
            <span className="small"><b>{fmtMoney(s.given, e.currency)}</b> / {fmtMoney(s.payable, e.currency)}</span>
          </div>
          <Progress share={s.share} tone={s.share >= 1 ? "ok" : undefined} />
        </div>
      )}
      <div className="hr-tile-foot">
        <span><Icon name="calendar" size={13} /> {tenure(e.hired_on) ?? "—"}</span>
        {e.phone && <span><Icon name="phone" size={13} /> {e.phone}</span>}
      </div>
    </button>
  );
}

export default function HrPage() {
  const { t, lang } = useI18n();
  const { can, settings } = useAuth();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as (typeof TABS)[number]) ?? "people";
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const [showLeft, setShowLeft] = useState(false);
  const list = useApi<{ items: Employee[]; payroll: Record<string, string> }>("/hr/employees", { q: dq, include_left: showLeft });
  const month = useApi<Sheet>("/hr/payroll", { period: thisMonth() });
  const [adding, setAdding] = useState(false);
  const [openId, setOpenId] = useState<number | null>(null);
  const manage = can("hr.manage");
  const people = list.data?.items ?? [];
  const active = people.filter((p) => p.status !== "left");
  const away = active.filter((p) => p.away || p.status === "vacation" || p.status === "sick");
  const rowBy = new Map((month.data?.rows ?? []).map((r) => [r.employee_id, r]));
  const fund = list.data?.payroll ?? {};
  const mainCur = Object.keys(fund).sort((a, b) => Number(fund[b]) - Number(fund[a]))[0] ?? settings?.default_currency ?? "TJS";
  const due = month.data?.totals[mainCur]?.due;
  const departments = [...new Set(active.map((p) => p.department).filter(Boolean))] as string[];
  const [dept, setDept] = useState("");
  const shown = dept ? people.filter((p) => p.department === dept) : people;
  const reload = () => { list.reload(); month.reload(); };
  const importUsers = async () => {
    const r = await api.post<{ added: number }>("/hr/employees/import-users", {});
    toast(t("hr.imported", { n: r.added }));
    reload();
  };

  return (
    <>
      <div className="hero hr-hero">
        <div className="grow">
          <div className="date"><Icon name="briefcase" size={14} /> HR · {monthLabel(thisMonth(), lang, "long")}</div>
          <h1>{t("hr.heroTitle")}</h1>
          <div className="sub">{t("hr.sub")}</div>
        </div>
        <div className="kpis">
          <div className="kpi"><div className="n">{active.length}</div><div className="l">{t("hr.headcount")}</div></div>
          <div className="kpi"><div className="n">{fund[mainCur] ? fmtMoney(fund[mainCur], mainCur) : "—"}</div><div className="l">{t("hr.fund")}</div></div>
          <div className="kpi"><div className="n">{due !== undefined ? fmtMoney(due, mainCur) : "—"}</div><div className="l">{t("hr.toPay")} · {t("hr.thisMonth").toLowerCase()}</div></div>
          <div className="kpi"><div className="n">{away.length}</div><div className="l">{t("hr.awayNow")}</div></div>
        </div>
        {manage && (
          <div className="exp-hero-actions">
            <button className="btn ghost-inv" onClick={importUsers}><Icon name="users" size={15} /> {t("hr.import")}</button>
            <button className="btn primary" onClick={() => setAdding(true)}><Icon name="plus" size={16} /> {t("hr.newEmployee")}</button>
          </div>
        )}
      </div>

      <div className="seg hr-tabs">
        {TABS.map((k) => (
          <button key={k} className={tab === k ? "on" : ""} onClick={() => setParams(k === "people" ? {} : { tab: k }, { replace: true })}>
            <Icon name={k === "people" ? "users" : k === "payroll" ? "wallet" : "calendar"} size={14} /> {t(`hr.tab.${k}`)}
          </button>
        ))}
      </div>

      {tab === "people" && (
        <>
          <div className="hr-toolbar">
            <div className="search-box grow">
              <Icon name="search" size={16} />
              <input className="input" placeholder={t("hr.search")} value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            {departments.length > 1 && (
              <select className="input sm" value={dept} onChange={(e) => setDept(e.target.value)} aria-label={t("hr.department")} style={{ width: "auto" }}>
                <option value="">{t("hr.allDepartments")}</option>
                {departments.map((d) => <option key={d} value={d}>{d}</option>)}
              </select>
            )}
            <label className="check"><input type="checkbox" checked={showLeft} onChange={(e) => setShowLeft(e.target.checked)} /> {t("hr.showLeft")}</label>
          </div>
          {!list.data ? <Spinner /> : shown.length === 0 ? (
            <div className="card hr-empty">
              <span className="hr-empty-ico"><Icon name="briefcase" size={26} /></span>
              <b>{t("hr.emptyTitle")}</b>
              <span className="muted">{t("hr.emptyPeople")}</span>
              {manage && (
                <div className="row" style={{ gap: 8, justifyContent: "center" }}>
                  <button className="btn" onClick={importUsers}><Icon name="users" size={15} /> {t("hr.import")}</button>
                  <button className="btn primary" onClick={() => setAdding(true)}><Icon name="plus" size={15} /> {t("hr.newEmployee")}</button>
                </div>
              )}
            </div>
          ) : (
            <div className="hr-tiles">
              {shown.map((e) => <EmployeeCardTile key={e.id} e={e} row={rowBy.get(e.id)} onOpen={() => setOpenId(e.id)} />)}
              {manage && (
                <button className="hr-tile-add" onClick={() => setAdding(true)}>
                  <span><Icon name="plus" size={22} /></span>{t("hr.newEmployee")}
                </button>
              )}
            </div>
          )}
        </>
      )}
      {tab === "payroll" && <PayrollTab open={setOpenId} />}
      {tab === "absences" && <AbsencesTab employees={people} open={setOpenId} />}

      {adding && <EmployeeForm employee={null} onClose={() => setAdding(false)} onSaved={(e) => { setAdding(false); reload(); setOpenId(e.id); }} />}
      {openId && <EmployeeView id={openId} employees={people} onClose={() => setOpenId(null)} onChanged={reload} />}
    </>
  );
}
