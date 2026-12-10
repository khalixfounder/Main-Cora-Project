import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { fmtDate, fmtDateTime } from "../format";
import { useApi, useDebounced } from "../hooks";
import { LangSelect, LangSwitch, useI18n } from "../i18n";
import { ExcelButton } from "./excel";
import type { Notification, Page } from "../types";
import { PhoneActions } from "./phone";
import { Icon } from "./ui";

type NavItem = { to: string; label: string; icon: string; perm?: string | string[]; badge?: number };

export function Layout() {
  const [tgHidden, setTgHidden] = useState(() => sessionStorage.getItem("cora.tgBanner") === "1");
  const { me, can, logout } = useAuth();
  const { t } = useI18n();
  const [searchOpen, setSearchOpen] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  const location = useLocation();
  const mainRef = useRef<HTMLDivElement>(null);
  const counts = useApi<{ overdue: { total: number } }>(can("customers.view") ? "/reports/dashboard" : null);
  const support = useApi<{ active: number }>(can("support.view") ? "/support/counts" : null);
  const teamUnread = useApi<{ count: number }>("/chats/staff/unread");
  const approvals = useApi<{ pending: number; owner: boolean }>("/approvals/count");
  useEffect(() => {
    const id = setInterval(() => { if (document.visibilityState === "visible") { teamUnread.reload(); approvals.reload(); } }, 30_000);
    return () => clearInterval(id);
  }, [teamUnread.reload, approvals.reload]);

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

  // A new page: close the phone menu and start at the top.
  useEffect(() => {
    setNavOpen(false);
    mainRef.current?.scrollTo({ top: 0 });
  }, [location.pathname]);

  useEffect(() => {
    if (!navOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setNavOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navOpen]);

  useEffect(() => {
    counts.reload();
    support.reload();
    teamUnread.reload();
    approvals.reload();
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
        { to: "/chats", label: t("nav.chats"), icon: "chat", badge: teamUnread.data?.count },
      ],
    },
    {
      title: t("nav.group.finance"),
      items: [
        { to: "/accounts", label: t("nav.accounts"), icon: "card", perm: "accounts.view" },
        { to: "/expenses", label: t("nav.expenses"), icon: "wallet", perm: "expenses.view" },
        { to: "/hr", label: t("nav.hr"), icon: "briefcase", perm: "hr.view" },
      ],
    },
    {
      title: t("nav.group.admin"),
      items: [
        { to: "/approvals", label: t("nav.approvals"), icon: "shield", badge: approvals.data?.pending || undefined },
        { to: "/analytics", label: t("nav.analytics"), icon: "trend", perm: "reports.view" },
        { to: "/reports", label: t("nav.reports"), icon: "chart", perm: "reports.view" },
        { to: "/team", label: t("nav.team"), icon: "users", perm: "users.view" },
        { to: "/roles", label: t("nav.roles"), icon: "shield", perm: "roles.manage" },
        { to: "/settings", label: t("nav.settings"), icon: "gear", perm: "tariffs.manage" },
        { to: "/audit", label: t("nav.audit"), icon: "list", perm: "audit.view" },
        { to: "/security", label: t("nav.security"), icon: "key" },
      ],
    },
  ];

  return (
    <div className={`app${navOpen ? " nav-open" : ""}`}>
      <div className="nav-backdrop" onClick={() => setNavOpen(false)} aria-hidden />
      <aside className="sidebar" aria-label="Menu">
        <div className="brand">
          <img src="/logo-full-light.png" alt="CORA" />
          <button className="nav-close" onClick={() => setNavOpen(false)} aria-label={t("common.close")}><Icon name="x" size={18} /></button>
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
      <div className="main" ref={mainRef}>
        <header className="topbar">
          <button className="menu-btn" onClick={() => setNavOpen(true)} aria-label="Menu" aria-expanded={navOpen}>
            <Icon name="menu" size={20} />
          </button>
          <span className="topbar-brand"><img className="topbar-mark" src="/logo-mark.png" alt="" /><b>CORA</b></span>
          <button className="search-btn" onClick={() => setSearchOpen(true)} aria-label={t("search.placeholder")}>
            <Icon name="search" size={16} /> <span className="search-label">{t("search.placeholder")}</span> <kbd>Ctrl K</kbd>
          </button>
          <LangSwitch />
          <LangSelect />
          <ExcelButton entity="all" compact />
          <NotificationsBell />
        </header>
        <main className="content">
          {me && !me.user.tg_id && !tgHidden && (
            <div className="sec-banner">
              <Link to="/security"><Icon name="send" size={16} /> {t("sec.banner.tg")}</Link>
              <button className="sec-banner-x" aria-label="×"
                onClick={() => { sessionStorage.setItem("cora.tgBanner", "1"); setTgHidden(true); }}>×</button>
            </div>
          )}
          <Outlet />
        </main>
      </div>
      {searchOpen && <SearchPalette onClose={() => setSearchOpen(false)} />}
    </div>
  );
}

type Hit = { id: number; title: string; phone?: string | null; status?: string };
type SearchResult = { leads: Hit[]; customers: Hit[]; tickets?: Hit[]; users: Hit[] };
type Row = { key: string; title: string; phone?: string | null; status?: string; badge?: string; icon: string; tone: string; path: string };

const QUICK: { to: string; label: string; icon: string; perm: string | string[] }[] = [
  { to: "/installations", label: "nav.installations", icon: "store", perm: "customers.view" },
  { to: "/leads", label: "nav.leads", icon: "funnel", perm: "leads.view" },
  { to: "/support", label: "nav.support", icon: "lifebuoy", perm: "support.view" },
  { to: "/chats", label: "nav.chats", icon: "chat", perm: [] },
  { to: "/payments", label: "nav.payments", icon: "card", perm: "payments.view" },
  { to: "/debtors", label: "nav.debtors", icon: "alert", perm: "customers.view" },
  { to: "/tasks", label: "nav.tasks", icon: "check", perm: "tasks.view" },
  { to: "/analytics", label: "nav.analytics", icon: "trend", perm: "reports.view" },
  { to: "/accounts", label: "nav.accounts", icon: "card", perm: "accounts.view" },
  { to: "/expenses", label: "nav.expenses", icon: "wallet", perm: "expenses.view" },
  { to: "/hr", label: "nav.hr", icon: "briefcase", perm: "hr.view" },
];

/** Ctrl/Cmd+K: find an installation, lead, ticket or person; arrows move, Enter opens. */
function SearchPalette({ onClose }: { onClose: () => void }) {
  const { t } = useI18n();
  const { can } = useAuth();
  const [q, setQ] = useState("");
  const dq = useDebounced(q.trim(), 200);
  const [res, setRes] = useState<SearchResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [sel, setSel] = useState(0);
  const list = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();

  useEffect(() => {
    if (dq.length < 2) {
      setRes(null);
      setLoading(false);
      return;
    }
    let live = true;
    setLoading(true);
    api.get<SearchResult>("/search", { q: dq })
      .then((r) => { if (live) { setRes(r); setSel(0); } })
      .catch(() => undefined)
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [dq]);

  const go = (path: string) => {
    onClose();
    navigate(path);
  };

  const groups: { title: string; rows: Row[] }[] = res
    ? [
        { title: t("nav.installations"), rows: res.customers.map((h) => ({ key: `c${h.id}`, title: h.title, phone: h.phone, badge: h.status ? t(`sub.${h.status}`) : undefined, status: h.status, icon: "store", tone: "blue", path: `/installations/${h.id}` })) },
        { title: t("nav.leads"), rows: res.leads.map((h) => ({ key: `l${h.id}`, title: h.title, phone: h.phone, badge: h.status ? t(`leadStatus.${h.status}`) : undefined, status: h.status, icon: "funnel", tone: "violet", path: `/leads/${h.id}` })) },
        { title: t("nav.support"), rows: (res.tickets ?? []).map((h) => ({ key: `t${h.id}`, title: h.title, phone: h.phone, badge: h.status ? t(`ticket.${h.status}`) : undefined, status: h.status, icon: "lifebuoy", tone: "rose", path: `/support/${h.id}` })) },
        { title: t("nav.team"), rows: res.users.map((h) => ({ key: `u${h.id}`, title: h.title, phone: h.phone, icon: "users", tone: "green", path: "/team" })) },
      ].filter((g) => g.rows.length)
    : [
        { title: t("search.quick"), rows: QUICK.filter((x) => (Array.isArray(x.perm) ? !x.perm.length || x.perm.some(can) : can(x.perm)))
            .map((x) => ({ key: x.to, title: t(x.label), icon: x.icon, tone: "plain", path: x.to })) },
      ];
  const flat = groups.flatMap((g) => g.rows);
  const empty = res && flat.length === 0;

  useEffect(() => {
    list.current?.querySelector(".pal-row.sel")?.scrollIntoView({ block: "nearest" });
  }, [sel]);

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") onClose();
    else if (e.key === "ArrowDown") { e.preventDefault(); setSel((i) => Math.min(flat.length - 1, i + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setSel((i) => Math.max(0, i - 1)); }
    else if (e.key === "Enter" && flat[sel]) { e.preventDefault(); go(flat[sel].path); }
  };

  let index = -1;
  return (
    <div className="overlay pal-overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="palette2" role="dialog" aria-modal="true" aria-label={t("search.placeholder")}>
        <div className="pal-input">
          <Icon name="search" size={18} />
          <input autoFocus placeholder={t("search.input")} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey} />
          {loading ? <span className="spinner sm" /> : q ? (
            <button className="pal-clear" onClick={() => setQ("")} aria-label="clear"><Icon name="x" size={14} /></button>
          ) : <kbd>Esc</kbd>}
        </div>
        <div className="pal-body" ref={list}>
          {groups.map((g) => (
            <div className="pal-group" key={g.title}>
              <div className="pal-group-title">{g.title}</div>
              {g.rows.map((r) => {
                index += 1;
                const i = index;
                return (
                  <div key={r.key} className={`pal-row${sel === i ? " sel" : ""}`} onMouseMove={() => setSel(i)} onClick={() => go(r.path)} role="option" aria-selected={sel === i}>
                    <span className={`pal-ico t-${r.tone}`}><Icon name={r.icon} size={15} /></span>
                    <span className="pal-text">
                      <b>{r.title}</b>
                      {r.phone && <small>{r.phone}</small>}
                    </span>
                    {r.badge && <span className={`pal-badge s-${r.status}`}>{r.badge}</span>}
                    {r.phone && <PhoneActions phone={r.phone} sm />}
                    <Icon name="chevron" size={14} />
                  </div>
                );
              })}
            </div>
          ))}
          {empty && (
            <div className="pal-empty">
              <Icon name="search" size={22} />
              <b>{t("search.nothing")}</b>
              <span>{t("search.nothing.hint")}</span>
            </div>
          )}
          {!res && q.trim().length === 1 && <div className="pal-hint">{t("search.min")}</div>}
        </div>
        <div className="pal-foot">
          <span><kbd>↑</kbd><kbd>↓</kbd> {t("search.move")}</span>
          <span><kbd>Enter</kbd> {t("search.open")}</span>
          <span><kbd>Esc</kbd> {t("common.close")}</span>
        </div>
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
