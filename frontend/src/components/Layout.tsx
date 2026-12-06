import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { fmtDate, fmtDateTime } from "../format";
import { useApi, useDebounced } from "../hooks";
import { LangSwitch, useI18n } from "../i18n";
import type { Notification, Page } from "../types";
import { Icon } from "./ui";

type NavItem = { to: string; label: string; icon: string; perm?: string | string[]; badge?: number };

export function Layout() {
  const { me, can, logout } = useAuth();
  const { t } = useI18n();
  const [searchOpen, setSearchOpen] = useState(false);
  const location = useLocation();
  const counts = useApi<{ overdue: { total: number } }>(can("customers.view") ? "/reports/dashboard" : null);
  const support = useApi<{ active: number }>(can("support.view") ? "/support/counts" : null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    counts.reload();
    support.reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.pathname]);

  const groups: { title: string; items: NavItem[] }[] = [
    {
      title: t("nav.group.main"),
      items: [
        { to: "/", label: t("nav.dashboard"), icon: "home", perm: "customers.view" },
        { to: "/installations", label: t("nav.installations"), icon: "store", perm: "customers.view" },
        { to: "/payments", label: t("nav.payments"), icon: "card", perm: "payments.view" },
        { to: "/debtors", label: t("nav.debtors"), icon: "alert", perm: "customers.view", badge: counts.data?.overdue.total },
      ],
    },
    {
      title: t("nav.group.sales"),
      items: [
        { to: "/leads", label: t("nav.leads"), icon: "funnel", perm: "leads.view" },
        { to: "/tasks", label: t("nav.tasks"), icon: "check", perm: "tasks.view" },
        { to: "/support", label: t("nav.support"), icon: "lifebuoy", perm: "support.view", badge: support.data?.active },
        { to: "/chats", label: t("nav.chats"), icon: "chat", perm: ["support.view", "leads.view"] },
      ],
    },
    {
      title: t("nav.group.admin"),
      items: [
        { to: "/analytics", label: t("nav.analytics"), icon: "trend", perm: "reports.view" },
        { to: "/reports", label: t("nav.reports"), icon: "chart", perm: "reports.view" },
        { to: "/team", label: t("nav.team"), icon: "users", perm: "users.view" },
        { to: "/roles", label: t("nav.roles"), icon: "shield", perm: "roles.manage" },
        { to: "/settings", label: t("nav.settings"), icon: "gear", perm: "tariffs.manage" },
        { to: "/audit", label: t("nav.audit"), icon: "list", perm: "audit.view" },
      ],
    },
  ];

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <img src="/logo-full-light.png" alt="CORA" />
        </div>
        {groups.map((g) => {
          const items = g.items.filter((i) => !i.perm || (Array.isArray(i.perm) ? i.perm.some(can) : can(i.perm)));
          if (!items.length) return null;
          return (
            <div className="nav-group" key={g.title}>
              <div className="nav-title">{g.title}</div>
              {items.map((i) => (
                <NavLink key={i.to} to={i.to} end={i.to === "/"} className="nav-link">
                  <span className="ico"><Icon name={i.icon} /></span>
                  {i.label}
                  {!!i.badge && <span className="count">{i.badge}</span>}
                </NavLink>
              ))}
            </div>
          );
        })}
        <div className="me">
          <div className="avatar">{(me?.user.full_name ?? "?").trim().slice(0, 1).toUpperCase()}</div>
          <b>{me?.user.full_name}</b>
          <span className="muted small">{me?.user.is_superadmin ? t("user.superadmin") : me?.user.email ?? me?.user.phone}</span>
          <button className="btn sm dark" onClick={logout}><Icon name="logout" size={14} /> {t("auth.logout")}</button>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <button className="search-btn" onClick={() => setSearchOpen(true)}>
            <Icon name="search" size={16} /> {t("search.placeholder")} <kbd>Ctrl K</kbd>
          </button>
          <div className="spacer" />
          <LangSwitch />
          <NotificationsBell />
        </header>
        <main className="content">
          <Outlet />
        </main>
      </div>
      {searchOpen && <SearchPalette onClose={() => setSearchOpen(false)} />}
    </div>
  );
}

type Hit = { id: number; title: string; phone?: string | null; status?: string };
type SearchResult = { leads: Hit[]; customers: Hit[]; users: Hit[] };

function SearchPalette({ onClose }: { onClose: () => void }) {
  const { t } = useI18n();
  const [q, setQ] = useState("");
  const dq = useDebounced(q.trim(), 200);
  const [res, setRes] = useState<SearchResult | null>(null);
  const navigate = useNavigate();

  useEffect(() => {
    if (dq.length < 2) {
      setRes(null);
      return;
    }
    let live = true;
    api.get<SearchResult>("/search", { q: dq }).then((r) => live && setRes(r)).catch(() => undefined);
    return () => {
      live = false;
    };
  }, [dq]);

  const go = (path: string) => {
    onClose();
    navigate(path);
  };
  const groups: [string, Hit[], (h: Hit) => string][] = res
    ? [
        [t("nav.installations"), res.customers, (h) => `/installations/${h.id}`],
        [t("nav.leads"), res.leads, (h) => `/leads/${h.id}`],
        [t("nav.team"), res.users, () => `/team`],
      ]
    : [];
  const empty = res && groups.every(([, hits]) => hits.length === 0);

  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal palette">
        <input autoFocus placeholder={t("search.input")} value={q} onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => e.key === "Escape" && onClose()} />
        {groups.map(([title, hits, path]) =>
          hits.length ? (
            <div className="group" key={title}>
              <div className="group-title">{title}</div>
              {hits.map((h) => (
                <div className="hit" key={h.id} onClick={() => go(path(h))}>
                  <b>{h.title}</b>
                  <span className="muted">{h.phone}</span>
                </div>
              ))}
            </div>
          ) : null,
        )}
        {empty && <div className="empty">{t("search.nothing")}</div>}
        {!res && <div className="empty small">{t("search.min")}</div>}
      </div>
    </div>
  );
}

/** Render a notification in the current language from its type and params. */
function notifText(n: Notification, t: (k: string, p?: Record<string, string | number | null | undefined>) => string) {
  if (!n.params) return { title: n.title, body: n.body };
  const p = n.params;
  const params = { ...p, date: p.date ? fmtDate(String(p.date)) : "" };
  const key = `notif.${n.type}`;
  const title = t(key, params);
  if (title === key) return { title: n.title, body: n.body };
  const bodyKey = `${key}.body`;
  const body = t(bodyKey, params);
  return { title, body: body === bodyKey ? null : body };
}

function NotificationsBell() {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [count, setCount] = useState(0);
  const [items, setItems] = useState<Notification[]>([]);
  const ref = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();

  const refreshCount = () =>
    api.get<{ count: number }>("/notifications/unread-count").then((r) => setCount(r.count)).catch(() => undefined);

  useEffect(() => {
    refreshCount();
    const id = setInterval(refreshCount, 30_000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    if (!open) return;
    api.get<Page<Notification>>("/notifications", { limit: 30 }).then((p) => setItems(p.items)).catch(() => undefined);
    const close = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  const openItem = async (n: Notification) => {
    if (!n.read_at) await api.post(`/notifications/${n.id}/read`).catch(() => undefined);
    setOpen(false);
    refreshCount();
    if (n.entity_type === "customer" && n.entity_id) navigate(`/installations/${n.entity_id}`);
    else if (n.entity_type === "lead" && n.entity_id) navigate(`/leads/${n.entity_id}`);
    else if (n.entity_type === "task") navigate(`/tasks`);
    else if (n.entity_type === "support" && n.entity_id) navigate(`/support/${n.entity_id}`);
  };

  const readAll = async () => {
    await api.post("/notifications/read-all").catch(() => undefined);
    setItems((xs) => xs.map((x) => ({ ...x, read_at: x.read_at ?? new Date().toISOString() })));
    setCount(0);
  };

  return (
    <div className="bell" ref={ref} style={{ position: "relative" }}>
      <button className="btn ghost" onClick={() => setOpen((o) => !o)} aria-label={t("notif.title")}>
        <Icon name="bell" />
        {count > 0 && <span className="dot">{count > 99 ? "99+" : count}</span>}
      </button>
      {open && (
        <div className="dropdown">
          <div className="card-head">
            <b className="grow">{t("notif.title")}</b>
            {count > 0 && <button className="btn sm ghost" onClick={readAll}>{t("notif.readAll")}</button>}
          </div>
          {items.length === 0 && <div className="empty">{t("notif.empty")}</div>}
          {items.map((n) => {
            const text = notifText(n, t);
            return (
              <div key={n.id} className={`item${n.read_at ? "" : " unread"}`} onClick={() => openItem(n)}>
                <div style={{ fontWeight: n.read_at ? 500 : 650 }}>{text.title}</div>
                {text.body && <div className="small muted">{text.body}</div>}
                <div className="small muted">{fmtDateTime(n.created_at)}</div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
