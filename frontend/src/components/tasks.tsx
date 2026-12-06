import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { daysUntil, fmtDateTime, RECURRENCE_KEYS } from "../format";
import { useI18n } from "../i18n";
import { useApi } from "../hooks";
import type { Page, Task } from "../types";
import { Empty, Field, Icon, Modal, Pager, Spinner, useAction } from "./ui";

export function TaskForm({ leadId, customerId, onClose, onSaved }: {
  leadId?: number; customerId?: number; onClose: () => void; onSaved: () => void;
}) {
  const { users, me } = useAuth();
  const { t } = useI18n();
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
      t("task.added"),
    );
    if (ok) onSaved();
  };

  return (
    <Modal title={t("task.new")} onClose={onClose}
      footer={
        <>
          <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn primary" form="task-form" disabled={busy}>{t("common.save")}</button>
        </>
      }>
      <form id="task-form" className="form-grid" onSubmit={submit}>
        <Field label={t("task.title")} required full>
          <input className="input" value={f.title} onChange={set("title")} required autoFocus placeholder={t("task.title.ph")} />
        </Field>
        <Field label={t("task.due")}>
          <input className="input" type="datetime-local" value={f.due} onChange={set("due")} />
        </Field>
        <Field label={t("task.recurrence")}>
          <select className="input" value={f.recurrence} onChange={set("recurrence")}>
            {RECURRENCE_KEYS.map((k) => <option key={k} value={k}>{t(`rec.${k}`)}</option>)}
          </select>
        </Field>
        <Field label={t("col.responsible")} full>
          <select className="input" value={f.responsible_id} onChange={set("responsible_id")}>
            <option value="">{t("common.me")} ({me?.user.full_name})</option>
            {users.filter((u) => u.is_active && u.id !== me?.user.id).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </select>
        </Field>
        <Field label={t("f.notes")} full>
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
  const { t: tr } = useI18n();
  const [offset, setOffset] = useState(0);
  const [adding, setAdding] = useState(false);
  const { busy, run } = useAction();
  const { data, loading, reload } = useApi<Page<Task>>("/tasks", {
    lead_id: leadId, customer_id: customerId, mine, status, responsible_id: responsibleId, limit: LIMIT, offset,
  });

  const complete = async (task: Task) => {
    const r = await run(() => api.post(`/tasks/${task.id}/complete`), task.recurrence !== "none" ? tr("task.doneNext") : tr("task.done"));
    if (r) reload();
  };

  return (
    <div className="card">
      <div className="card-head">
        <h2 className="grow">{title}</h2>
        {can("tasks.manage") && (
          <button className="btn sm" onClick={() => setAdding(true)}><Icon name="plus" size={14} /> {tr("task.add")}</button>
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
                        <input type="checkbox" disabled={busy} onChange={() => complete(t)} title={tr("task.done")} />
                      ) : (
                        <Icon name="check" size={16} />
                      )}
                    </td>
                    <td>
                      <div className="title" style={t.status !== "open" ? { textDecoration: "line-through", color: "var(--muted)" } : undefined}>{t.title}</div>
                      {t.description && <div className="small muted">{t.description}</div>}
                      <div className="small muted">
                        {t.lead_id && !leadId && <Link to={`/leads/${t.lead_id}`}>{tr("common.lead")} #{t.lead_id}</Link>}
                        {t.customer_id && !customerId && <Link to={`/installations/${t.customer_id}`}>{tr("common.installation")} #{t.customer_id}</Link>}
                        {t.recurrence !== "none" && ` · ${tr(`rec.${t.recurrence}`)}`}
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
        <Empty>{tr("task.empty")}</Empty>
      )}
      {adding && <TaskForm leadId={leadId} customerId={customerId} onClose={() => setAdding(false)} onSaved={() => { setAdding(false); reload(); }} />}
    </div>
  );
}
