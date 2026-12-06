import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { daysUntil, fmtDateTime, RECURRENCE } from "../format";
import { useApi } from "../hooks";
import type { Page, Task } from "../types";
import { Empty, Field, Icon, Modal, Pager, Spinner, useAction } from "./ui";

export function TaskForm({ leadId, customerId, onClose, onSaved }: {
  leadId?: number; customerId?: number; onClose: () => void; onSaved: () => void;
}) {
  const { users, me } = useAuth();
  const [f, setF] = useState({ title: "", description: "", due: "", responsible_id: "", recurrence: "none" });
  const { busy, run } = useAction();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((s) => ({ ...s, [k]: e.target.value }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const ok = await run(
      () =>
        api.post("/tasks", {
          title: f.title,
          description: f.description || null,
          due_at: f.due ? `${f.due}:00+05:00` : null,
          responsible_id: f.responsible_id ? Number(f.responsible_id) : null,
          recurrence: f.recurrence,
          lead_id: leadId ?? null,
          customer_id: customerId ?? null,
        }),
      "Vazifa qo'shildi",
    );
    if (ok) onSaved();
  };

  return (
    <Modal title="Yangi vazifa" onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose}>Bekor qilish</button>
          <button className="btn primary" form="task-form" disabled={busy}>Saqlash</button>
        </>
      }>
      <form id="task-form" className="form-grid" onSubmit={submit}>
        <Field label="Vazifa" required full>
          <input className="input" value={f.title} onChange={set("title")} required autoFocus placeholder="Masalan: Qo'ng'iroq qilish" />
        </Field>
        <Field label="Muddat">
          <input className="input" type="datetime-local" value={f.due} onChange={set("due")} />
        </Field>
        <Field label="Takrorlanish">
          <select className="input" value={f.recurrence} onChange={set("recurrence")}>
            {Object.entries(RECURRENCE).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
        <Field label="Mas'ul" full>
          <select className="input" value={f.responsible_id} onChange={set("responsible_id")}>
            <option value="">Men ({me?.user.full_name})</option>
            {users.filter((u) => u.is_active && u.id !== me?.user.id).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </select>
        </Field>
        <Field label="Izoh" full>
          <textarea className="input" value={f.description} onChange={set("description")} />
        </Field>
      </form>
    </Modal>
  );
}

const LIMIT = 50;

export function TaskList({ leadId, customerId, title, mine, status = "open", responsibleId }: {
  leadId?: number; customerId?: number; title: string; mine?: boolean; status?: string; responsibleId?: string;
}) {
  const { can, userName } = useAuth();
  const [offset, setOffset] = useState(0);
  const [adding, setAdding] = useState(false);
  const { busy, run } = useAction();
  const { data, loading, reload } = useApi<Page<Task>>("/tasks", {
    lead_id: leadId, customer_id: customerId, mine, status, responsible_id: responsibleId, limit: LIMIT, offset,
  });

  const complete = async (t: Task) => {
    const r = await run(() => api.post(`/tasks/${t.id}/complete`), t.recurrence !== "none" ? "Bajarildi, keyingisi yaratildi" : "Bajarildi");
    if (r) reload();
  };

  return (
    <div className="card">
      <div className="card-head">
        <h2 className="grow">{title}</h2>
        {can("tasks.manage") && (
          <button className="btn sm" onClick={() => setAdding(true)}><Icon name="plus" size={14} /> Vazifa</button>
        )}
      </div>
      {loading && !data ? <Spinner /> : data && data.items.length ? (
        <div className="table-wrap">
          <table className="table">
            <tbody>
              {data.items.map((t) => {
                const late = t.status === "open" && t.due_at && daysUntil(t.due_at)! < 0;
                return (
                  <tr key={t.id}>
                    <td style={{ width: 40 }}>
                      {t.status === "open" && can("tasks.manage") ? (
                        <input type="checkbox" disabled={busy} onChange={() => complete(t)} title="Bajarildi" />
                      ) : (
                        <Icon name="check" size={16} />
                      )}
                    </td>
                    <td>
                      <div className="title" style={t.status !== "open" ? { textDecoration: "line-through", color: "var(--muted)" } : undefined}>{t.title}</div>
                      {t.description && <div className="small muted">{t.description}</div>}
                      <div className="small muted">
                        {t.lead_id && !leadId && <Link to={`/leads/${t.lead_id}`}>Lid #{t.lead_id}</Link>}
                        {t.customer_id && !customerId && <Link to={`/installations/${t.customer_id}`}>Ustanovka #{t.customer_id}</Link>}
                        {t.recurrence !== "none" && ` · ${RECURRENCE[t.recurrence]}`}
                      </div>
                    </td>
                    <td className="nowrap" style={late ? { color: "var(--danger)", fontWeight: 600 } : undefined}>{fmtDateTime(t.due_at)}</td>
                    <td className="nowrap">{userName(t.responsible_id)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <Pager total={data.total} limit={LIMIT} offset={offset} onChange={setOffset} />
        </div>
      ) : (
        <Empty>Vazifa yo'q</Empty>
      )}
      {adding && <TaskForm leadId={leadId} customerId={customerId} onClose={() => setAdding(false)} onSaved={() => { setAdding(false); reload(); }} />}
    </div>
  );
}
