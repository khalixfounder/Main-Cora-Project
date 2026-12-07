import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useAuth } from "../auth";
import { Avatar } from "../components/installations";
import { CompleteModal, isLate, TaskDetail, TaskForm, TaskRow } from "../components/tasks";
import { ErrorBox, Icon, Spinner } from "../components/ui";
import { TZ } from "../format";
import { useApi, useDebounced } from "../hooks";
import { useI18n } from "../i18n";
import { ExcelButton } from "../components/excel";
import type { Page, Task } from "../types";

type Person = { user_id: number; open: number; overdue: number; today: number; done: number; done_week: number; on_time: number; done_due: number };
type Summary = { open: number; overdue: number; today: number; done: number; done_week: number; on_time: number; done_due: number;
  on_time_pct: number | null; people: Person[] };

const TABS = ["open", "today", "overdue", "done", "all"] as const;
type Tab = (typeof TABS)[number];
const DAY = (d: Date) => new Intl.DateTimeFormat("en-CA", { timeZone: TZ }).format(d);

/** Open tasks fall into late / today / tomorrow / later / no date; done ones into the day they were closed. */
function groupOf(task: Task, tab: Tab): string {
  if (task.status === "done" || task.status === "cancelled") {
    if (tab === "all") return task.status === "done" ? "done" : "cancelled";
    const d = DAY(new Date(task.completed_at ?? task.created_at));
    if (d === DAY(new Date())) return "today";
    if (d === DAY(new Date(Date.now() - 86_400_000))) return "yesterday";
    return "earlier";
  }
  if (!task.due_at) return "nodue";
  if (isLate(task)) return "late";
  const d = DAY(new Date(task.due_at));
  if (d === DAY(new Date())) return "today";
  if (d === DAY(new Date(Date.now() + 86_400_000))) return "tomorrow";
  return "later";
}

export default function TasksPage() {
  const { users, userName, me, can } = useAuth();
  const { t } = useI18n();
  const [params, setParams] = useSearchParams();
  const tab = (TABS as readonly string[]).includes(params.get("tab") ?? "") ? (params.get("tab") as Tab) : "open";
  const who = params.get("who") ?? "";
  const [q, setQ] = useState(params.get("q") ?? "");
  const dq = useDebounced(q);
  const [limit, setLimit] = useState(60);
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<Task | null>(null);
  const [closing, setClosing] = useState<Task | null>(null);

  const set = (changes: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    setParams(next, { replace: true });
  };
  useEffect(() => {
    if ((params.get("q") ?? "") !== dq) set({ q: dq });
  }, [dq]); // eslint-disable-line react-hooks/exhaustive-deps

  const scope = { mine: who === "mine" || undefined, responsible_id: who && who !== "mine" ? who : undefined };
  const summary = useApi<Summary>("/tasks/summary", scope);
  const list = useApi<Page<Task>>("/tasks", { ...scope, status: tab, q: dq, limit });
  const reload = () => { list.reload(); summary.reload(); };

  const s = summary.data;
  const counts: Record<Tab, number | undefined> = {
    open: s?.open, today: s?.today, overdue: s?.overdue, done: s?.done, all: s ? s.open + s.done : undefined,
  };
  const items = list.data?.items ?? [];
  const groups = useMemo(() => {
    const out: { key: string; items: Task[] }[] = [];
    for (const task of items) {
      const key = groupOf(task, tab);
      const g = out.find((x) => x.key === key);
      if (g) g.items.push(task);
      else out.push({ key, items: [task] });
    }
    return out;
  }, [items, tab]);
  const maxPerson = Math.max(1, ...(s?.people ?? []).map((p) => p.done + p.open));

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>{t("nav.tasks")} {s && <span className="count-pill">{s.open}</span>}</h1>
        </div>
        <ExcelButton entity="tasks" />
        {can("tasks.manage") && (
          <button className="btn primary" onClick={() => setAdding(true)}><Icon name="plus" size={16} /> {t("task.new")}</button>
        )}
      </div>

      <div className="task-kpis">
        <button className={`task-kpi k-open${tab === "open" ? " on" : ""}`} onClick={() => set({ tab: "" })}>
          <span className="tk-ico"><Icon name="list" size={18} /></span>
          <span className="tk-label">{t("tasks.k.open")}</span>
          <b className="tk-value">{s?.open ?? "·"}</b>
          <span className="tk-foot">{s ? t("tasks.k.open.foot", { n: s.today }) : " "}</span>
        </button>
        <button className={`task-kpi k-late${tab === "overdue" ? " on" : ""}`} onClick={() => set({ tab: "overdue" })}>
          <span className="tk-ico"><Icon name="alert" size={18} /></span>
          <span className="tk-label">{t("tasks.k.late")}</span>
          <b className="tk-value">{s?.overdue ?? "·"}</b>
          <span className="tk-foot">{s && s.overdue ? t("tasks.k.late.foot") : t("tasks.k.late.none")}</span>
        </button>
        <button className={`task-kpi k-done${tab === "done" ? " on" : ""}`} onClick={() => set({ tab: "done" })}>
          <span className="tk-ico"><Icon name="check" size={18} /></span>
          <span className="tk-label">{t("tasks.k.week")}</span>
          <b className="tk-value">{s?.done_week ?? "·"}</b>
          <span className="tk-foot">{s ? t("tasks.k.week.foot", { n: s.done }) : " "}</span>
        </button>
        <div className="task-kpi k-rate">
          <span className="tk-ico"><Icon name="clock" size={18} /></span>
          <span className="tk-label">{t("tasks.k.onTime")}</span>
          <b className="tk-value">{s?.on_time_pct == null ? "—" : `${s.on_time_pct}%`}</b>
          <span className="tk-ring"><span style={{ width: `${s?.on_time_pct ?? 0}%` }} /></span>
          <span className="tk-foot">{s && s.done_due ? t("tasks.k.onTime.foot", { a: s.on_time, b: s.done_due }) : t("tasks.k.onTime.none")}</span>
        </div>
      </div>

      <div className="status-tabs task-tabs">
        {TABS.map((k) => (
          <button key={k} className={`status-tab tt-${k}${tab === k ? " on" : ""}`} onClick={() => set({ tab: k === "open" ? "" : k })}>
            <span className="dot" />
            <span className="name">{t(`tasks.tab.${k}`)}</span>
            <span className="n">{counts[k] ?? "·"}</span>
          </button>
        ))}
      </div>

      <div className="debt-layout task-layout">
        <div className="card task-board">
          <div className="filters toolbar">
            <div className="search-box">
              <Icon name="search" size={16} />
              <input className="input" placeholder={t("tasks.search")} value={q} onChange={(e) => setQ(e.target.value)} />
              {q && <button className="clear-x" onClick={() => setQ("")} aria-label="clear"><Icon name="x" size={14} /></button>}
            </div>
            <select className="input" value={who} onChange={(e) => set({ who: e.target.value })}>
              <option value="">{t("tasks.allVisible")}</option>
              <option value="mine">{t("tasks.mine")}</option>
              {users.filter((u) => u.id !== me?.user.id).map((u) => <option key={u.id} value={String(u.id)}>{u.full_name}</option>)}
            </select>
          </div>
          {list.error && <div className="card-pad"><ErrorBox error={list.error} /></div>}
          {list.loading && !list.data ? <Spinner /> : items.length ? (
            <div className="task-rows">
              {groups.map((g) => (
                <section key={g.key} className={`task-group g-${g.key}`}>
                  <div className="task-group-head"><span>{t(`tasks.g.${g.key}`)}</span><i>{g.items.length}</i></div>
                  {g.items.map((task) => (
                    <TaskRow key={task.id} task={task} onOpen={() => setOpen(task)} onComplete={() => setClosing(task)} />
                  ))}
                </section>
              ))}
              {list.data && list.data.total > items.length && (
                <button className="btn ghost sm task-more" onClick={() => setLimit((l) => Math.min(200, l + 60))} disabled={limit >= 200}>
                  {t("chats.more")}
                </button>
              )}
            </div>
          ) : (
            <div className="empty-state">
              <div className="empty-ico"><Icon name={tab === "overdue" ? "check" : "list"} size={26} /></div>
              <h3>{tab === "overdue" ? t("tasks.empty.late") : t("task.empty")}</h3>
              <p>{q ? t("inst.empty.filtered") : t("tasks.empty.hint")}</p>
              {can("tasks.manage") && !q && <button className="btn primary sm" onClick={() => setAdding(true)}><Icon name="plus" size={14} /> {t("task.new")}</button>}
            </div>
          )}
        </div>

        <aside className="card an-panel debt-side task-side">
          <div className="an-panel-head">
            <h2>{t("tasks.team")}</h2>
            <div className="muted small">{t("tasks.team.sub")}</div>
          </div>
          {s && s.people.length ? (
            <div className="owner-list">
              {s.people.map((p) => {
                const name = userName(p.user_id);
                const on = who === String(p.user_id) || (who === "mine" && p.user_id === me?.user.id);
                return (
                  <button key={p.user_id} className={`owner-row person-row${on ? " on" : ""}`}
                    onClick={() => set({ who: on ? "" : String(p.user_id) })}>
                    <Avatar name={name} size={34} />
                    <span className="owner-body">
                      <span className="owner-top"><b>{name}</b><span className="pr-week" title={t("tasks.k.week")}>+{p.done_week}</span></span>
                      <span className="pr-stats">
                        <span className="pr-done"><Icon name="check" size={11} /> {p.done}</span>
                        <span className="pr-open"><Icon name="list" size={11} /> {p.open}</span>
                        {p.overdue > 0 && <span className="pr-late"><Icon name="alert" size={11} /> {p.overdue}</span>}
                      </span>
                      <span className="pr-bar">
                        <span className="b-done" style={{ width: `${(p.done / maxPerson) * 100}%` }} />
                        <span className="b-open" style={{ width: `${((p.open - p.overdue) / maxPerson) * 100}%` }} />
                        <span className="b-late" style={{ width: `${(p.overdue / maxPerson) * 100}%` }} />
                      </span>
                    </span>
                  </button>
                );
              })}
            </div>
          ) : <div className="muted small viz-empty">{t("task.empty")}</div>}
        </aside>
      </div>

      {adding && <TaskForm onClose={() => setAdding(false)} onSaved={() => { setAdding(false); reload(); }} />}
      {open && <TaskDetail task={open} onClose={() => setOpen(null)} onChanged={() => { setOpen(null); reload(); }}
        onComplete={() => { setClosing(open); setOpen(null); }} />}
      {closing && <CompleteModal task={closing} onClose={() => setClosing(null)} onDone={() => { setClosing(null); reload(); }} />}
    </>
  );
}
