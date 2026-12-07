import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { fmtDateTime, plural, RECURRENCE_KEYS, TZ } from "../format";
import { useI18n } from "../i18n";
import { useApi } from "../hooks";
import type { Page, Task } from "../types";
import { Avatar } from "./installations";
import { ConfirmDelete, Empty, Field, Icon, Modal, Pager, Spinner, useAction, useToast } from "./ui";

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
const QUICK_RESULTS = ["task.q.reached", "task.q.noAnswer", "task.q.agreed", "task.q.callback", "task.q.refused"];

export const isLate = (t: Task) => t.status === "open" && !!t.due_at && new Date(t.due_at).getTime() < Date.now();
const DAY = (d: Date) => new Intl.DateTimeFormat("en-CA", { timeZone: TZ }).format(d);

/** "Bugun 14:00", "Ertaga 09:30", "12.12 10:00". */
export function dueLabel(iso: string | null, tr: (k: string) => string): string {
  if (!iso) return tr("task.noDue");
  const d = new Date(iso);
  const time = new Intl.DateTimeFormat("ru-RU", { timeZone: TZ, hour: "2-digit", minute: "2-digit" }).format(d);
  if (DAY(d) === DAY(new Date())) return `${tr("chat.today")} ${time}`;
  if (DAY(d) === DAY(new Date(Date.now() + 86_400_000))) return `${tr("task.tomorrow")} ${time}`;
  if (DAY(d) === DAY(new Date(Date.now() - 86_400_000))) return `${tr("chat.yesterday")} ${time}`;
  return fmtDateTime(iso);
}

/** How long ago or how late: "2 soat", "3 kun". */
export function span(ms: number, tr: (k: string, v?: Record<string, string | number>) => string): string {
  const m = Math.max(1, Math.round(Math.abs(ms) / 60_000));
  if (m < 60) return tr("task.min", { n: m });
  const h = Math.round(m / 60);
  if (h < 48) return tr("task.hours", { n: h });
  return plural(Math.round(h / 24), "days.n");
}

/** Close a task and say what came of it: the outcome stays on the task and in the lead's history. */
export function CompleteModal({ task, onClose, onDone }: { task: Task; onClose: () => void; onDone: () => void }) {
  const { t } = useI18n();
  const [result, setResult] = useState("");
  const { busy, run } = useAction();
  const submit = async () => {
    const r = await run(() => api.post(`/tasks/${task.id}/complete`, { result: result.trim() || null }),
      task.recurrence !== "none" ? t("task.doneNext") : t("task.done"));
    if (r) onDone();
  };
  return (
    <Modal title={t("task.complete")} onClose={onClose}
      footer={<>
        <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
        <button className="btn primary" onClick={submit} disabled={busy}><Icon name="check" size={15} /> {t("task.done")}</button>
      </>}>
      <div className="tc-task"><span className="tc-ico"><Icon name="check" size={16} /></span><b>{task.title}</b></div>
      <label className="tc-label">{t("task.result")}</label>
      <div className="tc-chips">
        {QUICK_RESULTS.map((k) => (
          <button key={k} type="button" className={`tc-chip${result === t(k) ? " on" : ""}`} onClick={() => setResult(t(k))}>{t(k)}</button>
        ))}
      </div>
      <textarea className="input tc-text" rows={3} autoFocus value={result} onChange={(e) => setResult(e.target.value)}
        placeholder={t("task.result.ph")} onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit(); }} />
      {task.recurrence !== "none" && <div className="tc-note"><Icon name="repeat" size={14} /> {t("task.nextWillCome")}</div>}
    </Modal>
  );
}

/** Everything about one task as a timeline: who set it, for whom, when it was due, who did it, and the outcome. */
export function TaskDetail({ task, onClose, onChanged, onComplete }: {
  task: Task; onClose: () => void; onChanged: () => void; onComplete: () => void;
}) {
  const { t } = useI18n();
  const { userName, can, me } = useAuth();
  const { busy, run } = useAction();
  const late = isLate(task);
  const doneLate = task.status === "done" && task.due_at && task.completed_at && task.completed_at > task.due_at;
  const cancel = async () => {
    if (await run(() => api.patch(`/tasks/${task.id}`, { status: "cancelled" }), t("task.cancelled"))) onChanged();
  };
  const reopen = async () => {
    if (await run(() => api.patch(`/tasks/${task.id}`, { status: "open" }), t("task.reopened"))) onChanged();
  };
  const who = (id?: number | null) => (id ? userName(id) : "Cora");
  const [del, setDel] = useState(false);
  const toast = useToast();
  // with "own" rights only the author may delete (the server checks the same)
  const mayDelete = can("tasks.manage") && (me?.user.is_superadmin || !(me?.permissions["tasks.manage"] ?? []).every((x) => x === "own")
    || task.created_by_id === me?.user.id);
  const deleteBtn = mayDelete
    ? <button className="icon-btn del" title={t("common.delete")} aria-label={t("common.delete")} onClick={() => setDel(true)}><Icon name="trash" size={17} /></button>
    : null;
  if (del) {
    return <ConfirmDelete title={t("task.delete")} name={task.title} text={t("task.deleteText")}
      onConfirm={async () => { await api.del(`/tasks/${task.id}`); toast(t("common.deleted")); onChanged(); onClose(); }}
      onClose={() => setDel(false)} />;
  }
  return (
    <Modal title={t("task.card")} onClose={onClose} footer={
      can("tasks.manage") ? (
        task.status === "open" ? <>
          {deleteBtn}<span className="grow" />
          <button className="btn ghost danger-text" onClick={cancel} disabled={busy}>{t("task.cancel")}</button>
          <button className="btn primary" onClick={onComplete}><Icon name="check" size={15} /> {t("task.complete")}</button>
        </> : <>{deleteBtn}<span className="grow" />
          {task.status === "cancelled" && <button className="btn" onClick={reopen} disabled={busy}>{t("task.reopen")}</button>}</>
      ) : undefined}>
      <div className={`td-head s-${late ? "late" : task.status}`}>
        <span className="td-status">{late ? t("task.s.late") : t(`task.s.${task.status}`)}</span>
        <h3>{task.title}</h3>
        {task.description && <p>{task.description}</p>}
        <div className="td-links">
          {task.lead_id && <Link to={`/leads/${task.lead_id}`} className="task-chip link" onClick={onClose}><Icon name="funnel" size={12} /> {task.lead_title ?? `${t("common.lead")} #${task.lead_id}`}</Link>}
          {task.customer_id && <Link to={`/installations/${task.customer_id}`} className="task-chip link" onClick={onClose}><Icon name="store" size={12} /> {task.customer_name ?? `#${task.customer_id}`}</Link>}
          {task.recurrence !== "none" && <span className="task-chip"><Icon name="repeat" size={12} /> {t(`rec.${task.recurrence}`)}</span>}
        </div>
      </div>
      <ol className="td-line">
        <li className="c-blue">
          <span className="td-dot"><Icon name="plus" size={13} /></span>
          <div><b>{t("task.tl.created")}</b><span>{who(task.created_by_id)} · {fmtDateTime(task.created_at)}</span></div>
        </li>
        <li className="c-violet">
          <span className="td-dot"><Icon name="users" size={13} /></span>
          <div><b>{t("col.responsible")}</b><span className="td-person"><Avatar name={userName(task.responsible_id)} size={22} /> {userName(task.responsible_id)}</span></div>
        </li>
        <li className={late ? "c-red" : "c-amber"}>
          <span className="td-dot"><Icon name="clock" size={13} /></span>
          <div><b>{t("task.due")}</b>
            <span>{task.due_at ? fmtDateTime(task.due_at) : t("task.noDue")}
              {late && <em className="td-late"> · {t("task.lateBy", { s: span(Date.now() - new Date(task.due_at!).getTime(), t) })}</em>}</span>
          </div>
        </li>
        {task.status === "done" ? (
          <li className="c-green">
            <span className="td-dot"><Icon name="check" size={13} /></span>
            <div><b>{t("task.tl.done")}</b>
              <span className="td-person"><Avatar name={who(task.completed_by_id)} size={22} /> {who(task.completed_by_id)} · {fmtDateTime(task.completed_at)}</span>
              {task.due_at && <span className={`td-ontime${doneLate ? " late" : ""}`}>{doneLate
                ? t("task.doneLate", { s: span(new Date(task.completed_at!).getTime() - new Date(task.due_at).getTime(), t) })
                : t("task.onTime")}</span>}
            </div>
          </li>
        ) : task.status === "cancelled" ? (
          <li className="c-gray"><span className="td-dot"><Icon name="x" size={13} /></span><div><b>{t("task.s.cancelled")}</b></div></li>
        ) : (
          <li className="c-gray pending"><span className="td-dot" /><div><b>{t("task.tl.waiting")}</b></div></li>
        )}
      </ol>
      {task.status === "done" && (
        <div className={`td-result${task.result ? "" : " empty"}`}>
          <small>{t("task.result")}</small>
          <p>{task.result || t("task.noResult")}</p>
        </div>
      )}
    </Modal>
  );
}

/** One task line: a round check, the title with its links and deadline, who owns it, and for done ones who did it and how it went. */
export function TaskRow({ task, onOpen, onComplete, hideLinks }: {
  task: Task; onOpen: () => void; onComplete: () => void; hideLinks?: boolean;
}) {
  const { t } = useI18n();
  const { userName, can } = useAuth();
  const late = isLate(task);
  const today = task.status === "open" && !late && task.due_at && DAY(new Date(task.due_at)) === DAY(new Date());
  const done = task.status === "done";
  return (
    <div className={`task-row s-${late ? "late" : task.status}${today ? " today" : ""}`} onClick={onOpen} role="button" tabIndex={0}
      onKeyDown={(e) => e.key === "Enter" && onOpen()}>
      <button className="task-check" disabled={task.status !== "open" || !can("tasks.manage")} title={t("task.complete")}
        onClick={(e) => { e.stopPropagation(); onComplete(); }} aria-label={t("task.complete")}>
        {task.status === "cancelled" ? <Icon name="x" size={13} /> : <Icon name="check" size={14} />}
      </button>
      <div className="task-main">
        <div className="task-title">{task.title}</div>
        {task.description && <div className="task-desc">{task.description}</div>}
        <div className="task-meta">
          {task.status === "open" && (
            <span className={`task-chip due${late ? " late" : today ? " today" : ""}`}><Icon name="clock" size={12} />
              {late ? `${t("task.s.late")} · ${span(Date.now() - new Date(task.due_at!).getTime(), t)}` : dueLabel(task.due_at, t)}</span>
          )}
          {!hideLinks && task.lead_id && <Link to={`/leads/${task.lead_id}`} className="task-chip link" onClick={(e) => e.stopPropagation()}><Icon name="funnel" size={12} /> {task.lead_title ?? `#${task.lead_id}`}</Link>}
          {!hideLinks && task.customer_id && <Link to={`/installations/${task.customer_id}`} className="task-chip link" onClick={(e) => e.stopPropagation()}><Icon name="store" size={12} /> {task.customer_name ?? `#${task.customer_id}`}</Link>}
          {task.recurrence !== "none" && <span className="task-chip"><Icon name="repeat" size={12} /> {t(`rec.${task.recurrence}`)}</span>}
        </div>
        {done && (
          <div className="task-done-line">
            <Icon name="check" size={12} /> <b>{task.completed_by_id ? userName(task.completed_by_id) : "—"}</b>
            <span>{dueLabel(task.completed_at, t)}</span>
            {task.due_at && task.completed_at && task.completed_at > task.due_at && <span className="late-tag">{t("task.late")}</span>}
          </div>
        )}
        {done && task.result && <div className="task-result">{task.result}</div>}
      </div>
      <div className="task-owner" title={userName(task.responsible_id)}>
        <Avatar name={userName(task.responsible_id)} size={30} />
        <span>{userName(task.responsible_id)}</span>
      </div>
    </div>
  );
}

/** Tasks of one lead or installation (and the old compact list), with the same rows as the task board. */
export function TaskList({ leadId, customerId, title, mine, status = "open", responsibleId }: {
  leadId?: number; customerId?: number; title: string; mine?: boolean; status?: string; responsibleId?: string;
}) {
  const { can } = useAuth();
  const { t: tr } = useI18n();
  const [offset, setOffset] = useState(0);
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<Task | null>(null);
  const [closing, setClosing] = useState<Task | null>(null);
  const { data, loading, reload } = useApi<Page<Task>>("/tasks", {
    lead_id: leadId, customer_id: customerId, mine, status: leadId || customerId ? "all" : status, responsible_id: responsibleId, limit: LIMIT, offset,
  });

  return (
    <div className="card">
      <div className="card-head">
        <h2 className="grow">{title}</h2>
        {can("tasks.manage") && (
          <button className="btn sm" onClick={() => setAdding(true)}><Icon name="plus" size={14} /> {tr("task.add")}</button>
        )}
      </div>
      {loading && !data ? <Spinner /> : data && data.items.length ? (
        <div className="task-rows compact">
          {data.items.map((t) => (
            <TaskRow key={t.id} task={t} hideLinks={!!(leadId || customerId)} onOpen={() => setOpen(t)} onComplete={() => setClosing(t)} />
          ))}
          <Pager total={data.total} limit={LIMIT} offset={offset} onChange={setOffset} />
        </div>
      ) : (
        <Empty>{tr("task.empty")}</Empty>
      )}
      {adding && <TaskForm leadId={leadId} customerId={customerId} onClose={() => setAdding(false)} onSaved={() => { setAdding(false); reload(); }} />}
      {open && <TaskDetail task={open} onClose={() => setOpen(null)} onChanged={() => { setOpen(null); reload(); }}
        onComplete={() => { setClosing(open); setOpen(null); }} />}
      {closing && <CompleteModal task={closing} onClose={() => setClosing(null)} onDone={() => { setClosing(null); reload(); }} />}
    </div>
  );
}
