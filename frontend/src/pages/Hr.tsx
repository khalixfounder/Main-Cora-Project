import { useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Avatar, CurrencySwitch } from "../components/installations";
import { PhoneActions, PhoneInput } from "../components/phone";
import { Badge, ConfirmDelete, Empty, Field, Icon, Modal, Spinner, useAction, useToast } from "../components/ui";
import { fmtDate, fmtMoney, toDateInput } from "../format";
import { useApi, useDebounced } from "../hooks";
import { useI18n } from "../i18n";
import type { User } from "../types";

type Employee = {
  id: number; full_name: string; user_id: number | null; phone: string | null; position: string | null; department: string | null;
  employment: string; status: string; hired_on: string | null; left_on: string | null; birth_date: string | null;
  salary: string; currency: string; pay_day: number | null; passport: string | null; tax_id: string | null; card: string | null;
  address: string | null; emergency_contact: string | null; notes: string | null; away: { kind: string; until: string } | null;
};
type Entry = { id: number; employee_id: number; period: string; kind: string; amount: string; currency: string; paid_on: string; method: string; note: string | null; created_by_id: number | null };
type AbsenceRow = { id: number; employee_id: number; kind: string; starts_on: string; ends_on: string; note: string | null; days: number };
type EmployeeCard = Employee & { entries: Entry[]; absences: AbsenceRow[] };
type SheetRow = { employee_id: number; full_name: string; position: string | null; currency: string; salary: string; bonus: string; deduction: string; advance: string; paid: string; due: string; days_away: number; pay_day: number | null; status: string };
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
  const { t } = useI18n();
  const { settings } = useAuth();
  const users = useApi<{ items: User[] }>("/users", { limit: 500 });
  const e = employee;
  const [f, setF] = useState({
    full_name: e?.full_name ?? "", user_id: e?.user_id ? String(e.user_id) : "", phone: e?.phone ?? "",
    position: e?.position ?? "", department: e?.department ?? "", employment: e?.employment ?? "full",
    status: e?.status ?? "working", hired_on: e?.hired_on ?? "", left_on: e?.left_on ?? "", birth_date: e?.birth_date ?? "",
    salary: e?.salary ?? "", currency: e?.currency ?? settings?.default_currency ?? "TJS", pay_day: e?.pay_day ? String(e.pay_day) : "",
    passport: e?.passport ?? "", tax_id: e?.tax_id ?? "", card: e?.card ?? "", address: e?.address ?? "",
    emergency_contact: e?.emergency_contact ?? "", notes: e?.notes ?? "",
  });
  const { busy, run } = useAction();
  const set = (k: keyof typeof f) => (ev: { target: { value: string } }) => setF((s) => ({ ...s, [k]: ev.target.value }));
  const submit = async (ev: FormEvent) => {
    ev.preventDefault();
    const n = (v: string) => (v.trim() ? v.trim() : null);
    const body = {
      ...f, user_id: f.user_id ? Number(f.user_id) : null, phone: n(f.phone), position: n(f.position), department: n(f.department),
      hired_on: n(f.hired_on), left_on: n(f.left_on), birth_date: n(f.birth_date), salary: f.salary || "0",
      pay_day: f.pay_day ? Number(f.pay_day) : null, passport: n(f.passport), tax_id: n(f.tax_id), card: n(f.card),
      address: n(f.address), emergency_contact: n(f.emergency_contact), notes: n(f.notes),
    };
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
          <input className="input" type="number" min={0} step="any" inputMode="decimal" value={f.salary} onChange={set("salary")} />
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
            {(users.data?.items ?? []).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </select>
        </Field>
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
  const [f, setF] = useState({ kind, period, amount: "", paid_on: today(), method: "cash", note: "" });
  const { busy, run } = useAction();
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const ok = await run(() => api.post(`/hr/employees/${employee.id}/entries`, { ...f, note: f.note || null }), t("common.saved"));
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
          <input className="input" type="number" min={0.01} step="any" inputMode="decimal" value={f.amount} autoFocus
            onChange={(e) => setF({ ...f, amount: e.target.value })} required />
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
  const { t } = useI18n();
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
          <div className="hr-head">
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
                      <td>{x.period}</td>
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

function PayrollTab({ employees, open }: { employees: Employee[]; open: (id: number) => void }) {
  const { t } = useI18n();
  const { can } = useAuth();
  const [period, setPeriod] = useState(thisMonth());
  const sheet = useApi<Sheet>("/hr/payroll", { period });
  const { run } = useAction();
  const [entry, setEntry] = useState<{ row: SheetRow; kind: string } | null>(null);
  const manage = can("hr.manage");
  const pay = async (r: SheetRow) => {
    if (await run(() => api.post("/hr/payroll/pay", { employee_id: r.employee_id, period }), t("hr.paidToast", { name: r.full_name }))) sheet.reload();
  };
  return (
    <>
      <div className="row" style={{ gap: 10, marginBottom: 12, flexWrap: "wrap" }}>
        <input className="input sm" type="month" value={period} onChange={(e) => e.target.value && setPeriod(e.target.value)} style={{ width: 170 }} />
        <span className="muted small grow">{t("hr.payrollHint")}</span>
      </div>
      {sheet.data && Object.keys(sheet.data.totals).length > 0 && (
        <div className="grid grid-3" style={{ marginBottom: 12 }}>
          {Object.entries(sheet.data.totals).map(([cur, x]) => (
            <div key={cur} className="card stat">
              <div className="label">{t("hr.toPay")} · {cur}</div>
              <div className="value" style={{ fontSize: 22 }}>{fmtMoney(x.due, cur)}</div>
              <div className="hint">{t("hr.fund")}: {fmtMoney(x.salary, cur)} · {t("hr.paidOut")}: {fmtMoney(Number(x.paid) + Number(x.advance), cur)}</div>
            </div>
          ))}
        </div>
      )}
      <div className="card">
        {!sheet.data ? <Spinner /> : sheet.data.rows.length === 0 ? <Empty>{t("hr.emptyPeople")}</Empty> : (
          <div className="table-wrap"><table className="table hr-sheet">
            <thead><tr>
              <th>{t("hr.employee")}</th><th className="right">{t("hr.salary")}</th><th className="right">+ {t("hr.kind.bonus")}</th>
              <th className="right">− {t("hr.kind.deduction")}</th><th className="right">− {t("hr.kind.advance")}</th>
              <th className="right">− {t("hr.paid")}</th><th className="right">{t("hr.due")}</th><th />
            </tr></thead>
            <tbody>
              {sheet.data.rows.map((r) => {
                const due = Number(r.due);
                return (
                  <tr key={r.employee_id}>
                    <td>
                      <button className="link-btn nowrap" onClick={() => open(r.employee_id)}><b>{r.full_name}</b></button>
                      <div className="small muted">{r.position ?? ""}{r.days_away ? ` · ${t("hr.awayDays", { n: r.days_away })}` : ""}</div>
                    </td>
                    <td className="right nowrap">{fmtMoney(r.salary, r.currency)}</td>
                    <td className="right nowrap pos">{Number(r.bonus) ? fmtMoney(r.bonus, r.currency) : "—"}</td>
                    <td className="right nowrap neg">{Number(r.deduction) ? fmtMoney(r.deduction, r.currency) : "—"}</td>
                    <td className="right nowrap">{Number(r.advance) ? fmtMoney(r.advance, r.currency) : "—"}</td>
                    <td className="right nowrap">{Number(r.paid) ? fmtMoney(r.paid, r.currency) : "—"}</td>
                    <td className="right nowrap"><b className={due > 0 ? "" : "ok"}>{due > 0 ? fmtMoney(r.due, r.currency) : t("hr.settled")}</b></td>
                    <td className="right nowrap">
                      {manage && (
                        <>
                          <button className="btn sm ghost" title={t("hr.addEntry")} onClick={() => setEntry({ row: r, kind: "advance" })}><Icon name="plus" size={14} /></button>{" "}
                          {due > 0 && <button className="btn sm primary" onClick={() => pay(r)}>{t("hr.pay")}</button>}
                        </>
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
      {employees.length === 0 && null}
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
  return (
    <>
      {can("hr.manage") && (
        <div className="row" style={{ marginBottom: 12 }}>
          <button className="btn primary" onClick={() => setAdding(true)}><Icon name="plus" size={15} /> {t("hr.addAbsence")}</button>
        </div>
      )}
      <div className="card">
        {!list.data ? <Spinner /> : list.data.items.length === 0 ? <Empty>{t("hr.noAbsences")}</Empty> : (
          <div className="table-wrap"><table className="table">
            <thead><tr><th>{t("hr.employee")}</th><th>{t("hr.absenceKind")}</th><th>{t("hr.from")}</th><th>{t("hr.to")}</th><th>{t("hr.daysCol")}</th></tr></thead>
            <tbody>
              {list.data.items.map((a) => (
                <tr key={a.id} className={a.starts_on <= now && a.ends_on >= now ? "row-now" : ""}>
                  <td><button className="link-btn" onClick={() => open(a.employee_id)}>{name(a.employee_id)}</button></td>
                  <td><span className={`hr-kind a-${a.kind}`}>{t(`hr.abs.${a.kind}`)}</span>{a.note && <div className="small muted">{a.note}</div>}</td>
                  <td>{fmtDate(a.starts_on)}</td><td>{fmtDate(a.ends_on)}</td><td>{a.days}</td>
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

export default function HrPage() {
  const { t } = useI18n();
  const { can } = useAuth();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as (typeof TABS)[number]) ?? "people";
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const [showLeft, setShowLeft] = useState(false);
  const list = useApi<{ items: Employee[]; payroll: Record<string, string> }>("/hr/employees", { q: dq, include_left: showLeft });
  const [adding, setAdding] = useState(false);
  const [openId, setOpenId] = useState<number | null>(null);
  const manage = can("hr.manage");
  const people = list.data?.items ?? [];
  const importUsers = async () => {
    const r = await api.post<{ added: number }>("/hr/employees/import-users", {});
    toast(t("hr.imported", { n: r.added }));
    list.reload();
  };

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>HR</h1>
          <div className="muted small">{t("hr.sub")}</div>
        </div>
        {manage && tab === "people" && <button className="btn" onClick={importUsers}><Icon name="users" size={15} /> {t("hr.import")}</button>}
        {manage && tab === "people" && <button className="btn primary" onClick={() => setAdding(true)}><Icon name="plus" size={16} /> {t("hr.newEmployee")}</button>}
      </div>
      <div className="seg" style={{ marginBottom: 14 }}>
        {TABS.map((k) => (
          <button key={k} className={tab === k ? "on" : ""} onClick={() => setParams(k === "people" ? {} : { tab: k }, { replace: true })}>{t(`hr.tab.${k}`)}</button>
        ))}
      </div>

      {tab === "people" && (
        <>
          <div className="row" style={{ gap: 10, marginBottom: 12, flexWrap: "wrap" }}>
            <div className="search-box grow">
              <Icon name="search" size={16} />
              <input className="input" placeholder={t("hr.search")} value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <label className="check"><input type="checkbox" checked={showLeft} onChange={(e) => setShowLeft(e.target.checked)} /> {t("hr.showLeft")}</label>
          </div>
          {list.data && Object.keys(list.data.payroll).length > 0 && (
            <div className="grid grid-3" style={{ marginBottom: 12 }}>
              {Object.entries(list.data.payroll).map(([cur, v]) => (
                <div key={cur} className="card stat"><div className="label">{t("hr.fund")} · {cur}</div><div className="value" style={{ fontSize: 22 }}>{fmtMoney(v, cur)}</div></div>
              ))}
              <div className="card stat"><div className="label">{t("hr.headcount")}</div><div className="value">{people.filter((p) => p.status !== "left").length}</div></div>
            </div>
          )}
          <div className="card">
            {!list.data ? <Spinner /> : people.length === 0 ? <Empty>{t("hr.emptyPeople")}</Empty> : (
              <div className="table-wrap"><table className="table">
                <thead><tr><th>{t("hr.employee")}</th><th className="hide-md">{t("hr.department")}</th><th>{t("col.status")}</th><th className="right">{t("hr.salary")}</th><th className="hide-md">{t("hr.hiredOn")}</th></tr></thead>
                <tbody>
                  {people.map((e) => (
                    <tr key={e.id} className="clickable" onClick={() => setOpenId(e.id)}>
                      <td><div className="biz"><Avatar name={e.full_name} size={36} /><div><div className="title">{e.full_name}</div><div className="small muted">{e.position ?? "—"}</div></div></div></td>
                      <td className="hide-md">{e.department ?? "—"}</td>
                      <td><Badge tone={statusTone(e.away ? (e.away.kind === "sick" ? "sick" : "vacation") : e.status)}>{e.away ? t(`hr.abs.${e.away.kind}`) : t(`hr.status.${e.status}`)}</Badge></td>
                      <td className="right nowrap"><b>{Number(e.salary) ? fmtMoney(e.salary, e.currency) : "—"}</b></td>
                      <td className="hide-md">{fmtDate(e.hired_on)}</td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
            )}
          </div>
        </>
      )}
      {tab === "payroll" && <PayrollTab employees={people} open={setOpenId} />}
      {tab === "absences" && <AbsencesTab employees={people} open={setOpenId} />}

      {adding && <EmployeeForm employee={null} onClose={() => setAdding(false)} onSaved={(e) => { setAdding(false); list.reload(); setOpenId(e.id); }} />}
      {openId && <EmployeeView id={openId} employees={people} onClose={() => setOpenId(null)} onChanged={list.reload} />}
    </>
  );
}
