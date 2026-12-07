import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { ChatCard } from "../components/chat";
import { Avatar } from "../components/installations";
import { ErrorBox, Icon, Pager, Spinner, useAction } from "../components/ui";
import { fmtDateTime, sourceLabel } from "../format";
import { useApi, useDebounced } from "../hooks";
import { useI18n } from "../i18n";
import { ExcelButton } from "../components/excel";
import type { Page, SupportTicket, TicketStatus } from "../types";
import { PhoneActions, PhoneLine } from "../components/phone";

const LIMIT = 50;
const TABS = ["active", "open", "in_progress", "resolved", "closed", ""] as const;
const TONE: Record<TicketStatus, string> = { open: "danger", in_progress: "warning", resolved: "success", closed: "muted" };

export function TicketBadge({ status }: { status: TicketStatus }) {
  const { t } = useI18n();
  return <span className={`badge ${TONE[status] ?? "muted"}`}>{t(`ticket.${status}`)}</span>;
}

/** 1–5 stars the customer gave in the bot, with their comment. */
export function Stars({ n, reason }: { n: number; reason?: string | null }) {
  return (
    <div className="stars-cell">
      <span className="stars" aria-label={`${n}/5`}>{"★".repeat(n)}<span className="off">{"★".repeat(Math.max(0, 5 - n))}</span></span>
      {reason && <div className="small muted">«{reason}»</div>}
    </div>
  );
}

export default function SupportPage() {
  const { t } = useI18n();
  const { users, userName } = useAuth();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const dq = useDebounced(q);
  const status = params.get("status") ?? "active";
  const user = params.get("user") ?? "";
  const offset = Number(params.get("offset") ?? 0);

  const setParam = (key: string, value: string | null) => {
    const next = new URLSearchParams(params);
    if (value !== null) next.set(key, value);
    else next.delete(key);
    if (key !== "offset") next.delete("offset");
    setParams(next, { replace: true });
  };

  const list = useApi<Page<SupportTicket>>("/support", { status, q: dq, responsible_id: user, limit: LIMIT, offset });
  const counts = useApi<Record<string, number>>("/support/counts");

  useEffect(() => {
    const id = setInterval(() => {
      if (document.visibilityState === "visible") { list.reload(); counts.reload(); }
    }, 20_000);
    return () => clearInterval(id);
  }, [list.reload, counts.reload]);

  const total = counts.data ? Object.entries(counts.data).filter(([k]) => k !== "active").reduce((a, [, n]) => a + n, 0) : undefined;

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>{t("nav.support")} {counts.data && <span className="count-pill">{counts.data.active}</span>}</h1>
        </div>
        <ExcelButton entity="support" />
      </div>

      <div className="status-tabs six">
        {TABS.map((k) => (
          <button key={k || "all"} className={`status-tab t-${k || "all"}${status === k ? " on" : ""}`} onClick={() => setParam("status", k)}>
            <span className="dot" />
            <span className="name">{k ? t(`ticket.${k}`) : t("common.all")}</span>
            <span className="n">{k ? counts.data?.[k] ?? "·" : total ?? "·"}</span>
          </button>
        ))}
      </div>

      <div className="card inst-card">
        <div className="filters toolbar">
          <div className="search-box">
            <Icon name="search" size={16} />
            <input className="input" placeholder={t("support.search")} value={q} onChange={(e) => setQ(e.target.value)} />
            {q && <button className="clear-x" onClick={() => setQ("")} aria-label="clear"><Icon name="x" size={14} /></button>}
          </div>
          {users.length > 1 && (
            <select className="input" value={user} onChange={(e) => setParam("user", e.target.value || null)}>
              <option value="">{t("filter.allUsers")}</option>
              {users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
            </select>
          )}
        </div>
        {list.error && <div className="card-pad"><ErrorBox error={list.error} /></div>}
        {list.loading && !list.data ? <Spinner /> : list.data && list.data.items.length ? (
          <>
            <div className="table-wrap">
              <table className="table inst-table">
                <thead>
                  <tr>
                    <th>{t("support.customer")}</th>
                    <th>{t("support.problem")}</th>
                    <th>{t("col.status")}</th>
                    <th>{t("col.responsible")}</th>
                    <th>{t("support.lastActivity")}</th>
                    <th aria-hidden />
                  </tr>
                </thead>
                <tbody>
                  {list.data.items.map((tk) => {
                    const owner = userName(tk.responsible_id);
                    return (
                      <tr key={tk.id} className="link" onClick={() => navigate(`/support/${tk.id}`)}>
                        <td>
                          <div className="biz">
                            <Avatar name={tk.title} />
                            <div className="biz-text">
                              <div className="title">{tk.title}</div>
                              <div className="biz-meta">
                                {tk.phone && <span className="card-phone">{tk.phone}<PhoneActions phone={tk.phone} sm /></span>}
                                {tk.customer_name && <span className="chip">{tk.customer_name}</span>}
                              </div>
                            </div>
                          </div>
                        </td>
                        <td className="problem-cell"><span className="clamp-2">{tk.problem ?? "—"}</span></td>
                        <td><TicketBadge status={tk.status} /></td>
                        <td>{owner && owner !== "—" ? <span className="person"><Avatar name={owner} size={24} />{owner}</span> : <span className="muted">—</span>}</td>
                        <td className="nowrap small">{fmtDateTime(tk.last_message_at ?? tk.updated_at)}</td>
                        <td className="chev"><Icon name="chevron" size={16} /></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <Pager total={list.data.total} limit={LIMIT} offset={offset} onChange={(o) => setParam("offset", String(o))} />
          </>
        ) : (
          <div className="empty-state">
            <div className="empty-ico"><Icon name="lifebuoy" size={28} /></div>
            <h3>{t("support.empty")}</h3>
            <p>{t("support.empty.hint")}</p>
          </div>
        )}
      </div>
    </>
  );
}

export function SupportDetailPage() {
  const { id } = useParams();
  const { t } = useI18n();
  const { can, users, userName, me, settings } = useAuth();
  const ticket = useApi<SupportTicket>(`/support/${id}`);
  const { busy, run } = useAction();

  if (ticket.loading && !ticket.data) return <Spinner />;
  if (ticket.error) return <ErrorBox error={ticket.error} />;
  const tk = ticket.data;
  if (!tk) return null;

  const patch = async (body: Record<string, unknown>, msg: string) => {
    const r = await run(() => api.patch<SupportTicket>(`/support/${tk.id}`, body), msg);
    if (r) ticket.setData(r);
  };
  const manage = can("support.manage");
  const active = tk.status === "open" || tk.status === "in_progress";
  const rating = tk.extra?.bot?.rating ?? null;
  const viaBot = settings?.bot_notify_customer !== false;

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <div className="small"><Link to="/support">← {t("nav.support")}</Link></div>
          <h1>{tk.title}</h1>
          <div className="row" style={{ gap: 8, marginTop: 6 }}>
            <TicketBadge status={tk.status} />
            <span className="muted small">#{tk.conversation_id} · {tk.channel ? sourceLabel(tk.channel) : "Cora AI"}</span>
          </div>
        </div>
        {manage && active && viaBot && <span className="muted small notify-hint"><Icon name="send" size={13} /> {t("chat.notifyHint")}</span>}
        {manage && tk.status === "open" && (
          <button className="btn primary" disabled={busy}
            onClick={() => patch({ status: "in_progress", responsible_id: me?.user.id }, t("ticket.taken"))}>
            <Icon name="check" size={16} /> {t("ticket.take")}
          </button>
        )}
        {manage && active && (
          <button className="btn success" disabled={busy} onClick={() => patch({ status: "resolved" }, t("ticket.resolvedToast"))}>
            {t("ticket.resolve")}
          </button>
        )}
        {manage && active && (
          <button className="btn ghost" disabled={busy} onClick={() => patch({ status: "closed" }, t("ticket.closedToast"))}>
            {t("ticket.close")}
          </button>
        )}
        {manage && !active && (
          <button className="btn" disabled={busy} onClick={() => patch({ status: "open" }, t("ticket.reopenedToast"))}>
            {t("ticket.reopen")}
          </button>
        )}
      </div>

      <div className="detail-grid">
        <div className="stack">
          <div className="card card-pad problem-card">
            <div className="row" style={{ gap: 10, marginBottom: 10 }}>
              <div className="integration-icon sm danger"><Icon name="lifebuoy" size={16} /></div>
              <h2 className="grow">{t("support.problem")}</h2>
            </div>
            <p className="problem-text">{tk.problem ?? "—"}</p>
          </div>
          <ChatCard path={`/support/${tk.id}/messages`} sendPath={manage ? `/support/${tk.id}/send` : undefined} />
        </div>
        <div className="stack">
          <div className="card card-pad">
            <h2 style={{ marginBottom: 14 }}>{t("inst.info")}</h2>
            <dl className="kv">
              <dt>{t("lead.contact")}</dt><dd>{tk.contact_name ?? "—"}</dd>
              <dt>{t("f.phone")}</dt><dd><PhoneLine phone={tk.phone} /></dd>
              <dt>{t("common.installation")}</dt>
              <dd>{tk.customer_id ? <Link to={`/installations/${tk.customer_id}`}>{tk.customer_name ?? `#${tk.customer_id}`}</Link> : <span className="muted">{t("support.noInstallation")}</span>}</dd>
              <dt>{t("col.responsible")}</dt>
              <dd>
                {manage && users.length > 1 ? (
                  <select className="input" value={tk.responsible_id ?? ""} disabled={busy}
                    onChange={(e) => patch({ responsible_id: Number(e.target.value) }, t("common.saved"))}>
                    {tk.responsible_id === null && <option value="">—</option>}
                    {users.filter((u) => u.is_active).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
                  </select>
                ) : userName(tk.responsible_id)}
              </dd>
              <dt>{t("bot.manager")}</dt><dd>{tk.manager_name ?? "—"}</dd>
              <dt>{t("common.createdAt")}</dt><dd>{fmtDateTime(tk.created_at)}</dd>
              {tk.resolved_at && <><dt>{t("ticket.resolvedAt")}</dt><dd>{fmtDateTime(tk.resolved_at)}</dd></>}
              {(rating || tk.status === "resolved") && <>
                <dt>{t("ticket.rating")}</dt>
                <dd>{rating ? <Stars n={rating} reason={tk.extra?.bot?.rating_reason} /> : <span className="muted">{t("ticket.ratingWait")}</span>}</dd>
              </>}
            </dl>
            {tk.conversation_url && (
              <a className="btn sm" style={{ marginTop: 12 }} href={tk.conversation_url} target="_blank" rel="noreferrer">
                <Icon name="external" size={14} /> {t("bot.openChat")}
              </a>
            )}
          </div>
        </div>
      </div>
    </>
  );
}
