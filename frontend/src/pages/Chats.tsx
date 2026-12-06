import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useAuth } from "../auth";
import { ChatCard } from "../components/chat";
import { Avatar } from "../components/installations";
import { ErrorBox, Icon, Spinner } from "../components/ui";
import { fmtDateTime, sourceLabel, stageLabel, TZ } from "../format";
import { useApi, useDebounced } from "../hooks";
import { useI18n } from "../i18n";
import type { ChatItem, Page } from "../types";
import { TicketBadge } from "./Support";
import { PhoneActions, telHref } from "../components/phone";

const KINDS = ["all", "support", "lead"] as const;
const LANG_NAMES: Record<string, string> = { uz: "O'zbek", tj: "Тоҷикӣ", tg: "Тоҷикӣ", ru: "Русский", en: "English" };
const TAG_ICON: Record<string, string> = { photo: "image", video: "image", animation: "image", video_note: "image", voice: "mic",
  audio: "mic", file: "file", document: "file", location: "pin", sticker: "image" };

/** "12:40" today, "05.12" this year, else the full date. */
function when(iso: string): string {
  const d = new Date(iso);
  const day = (x: Date) => new Intl.DateTimeFormat("en-CA", { timeZone: TZ }).format(x);
  if (day(d) === day(new Date())) return new Intl.DateTimeFormat("ru-RU", { timeZone: TZ, hour: "2-digit", minute: "2-digit" }).format(d);
  const sameYear = d.getFullYear() === new Date().getFullYear();
  return new Intl.DateTimeFormat("ru-RU", { timeZone: TZ, day: "2-digit", month: "2-digit", ...(sameYear ? {} : { year: "2-digit" }) }).format(d);
}

function Preview({ c }: { c: ChatItem }) {
  const { t } = useI18n();
  let text = c.last_text.replace(/<[^>]+>/g, "");
  let who = c.last_role === "user" ? "" : "Cora AI: ";
  if (c.last_role !== "user" && text.startsWith("[manager]")) {
    who = `${t("chat.staff")}: `;
    text = text.replace(/^\[manager\]\s*/, "");
  }
  const tag = /^\[(\w+)\]\s*/.exec(text);
  const kind = tag && TAG_ICON[tag[1]] ? tag[1] : null;
  if (kind) text = text.slice(tag![0].length).split("\n")[kind === "location" ? 1 : 0] ?? "";
  return (
    <span className="chat-preview">
      {who && <b>{who}</b>}
      {kind && <span className="pv-kind"><Icon name={TAG_ICON[kind]} size={12} /> {t(`chat.kind.${kind}`)}</span>}
      {kind && text ? " · " : ""}{text}
    </span>
  );
}

function InfoRow({ icon, label, children }: { icon: string; label: string; children: React.ReactNode }) {
  return (
    <div className="info-row">
      <span className="info-ico"><Icon name={icon} size={15} /></span>
      <span className="info-body"><small>{label}</small><span>{children}</span></span>
    </div>
  );
}

/** Everything about the customer, opened from the chat header like a Telegram profile. */
function ChatInfo({ data, onClose }: { data: ChatItem; onClose: () => void }) {
  const { t } = useI18n();
  const { userName } = useAuth();
  const owner = userName(data.responsible_id);
  const problems = data.problems ?? [];
  const open = problems.filter((p) => p.status !== "resolved" && p.status !== "closed").length;
  return (
    <aside className="chat-info">
      <div className="chat-info-head">
        <b>{t("chat.info")}</b>
        <button className="icon-x" onClick={onClose} aria-label={t("common.close")}><Icon name="x" size={15} /></button>
      </div>
      {problems.length > 0 && (
        <div className="info-problems">
          <div className="info-sec-title">
            <Icon name="alert" size={14} /> {t("chats.problems")}
            <span className={`prob-count${open ? " hot" : ""}`}>{problems.length}</span>
          </div>
          {problems.map((p) => (
            <Link key={p.id} to={`/support/${p.id}`} className={`prob-item t-${p.status}`}>
              <span className="prob-dot" />
              <span className="prob-body">
                <span className="prob-top"><b>#{p.id}</b><TicketBadge status={p.status} /></span>
                <span className="prob-text">{p.problem || p.title}</span>
                <small>{fmtDateTime(p.created_at)}{p.same_chat ? ` · ${t("chats.thisChat")}` : ""}</small>
              </span>
              <Icon name="chevron" size={14} />
            </Link>
          ))}
        </div>
      )}
      <div className="chat-info-hero">
        <Avatar name={data.name} size={76} />
        <h3>{data.name}</h3>
        {data.phone && <a href={telHref(data.phone)} className="chat-info-phone">{data.phone}</a>}
        {data.phone && <PhoneActions phone={data.phone} />}
      </div>
      <div className="chat-info-links">
        {data.ticket && !problems.length && (
          <Link to={`/support/${data.ticket.id}`} className="chat-link">
            <Icon name="lifebuoy" size={14} /> {t("chats.ticket")} #{data.ticket.id} <TicketBadge status={data.ticket.status} />
          </Link>
        )}
        {data.lead && (
          <Link to={`/leads/${data.lead.id}`} className="chat-link">
            <Icon name="funnel" size={14} /> {t("chats.lead")} #{data.lead.id}
            {data.lead.stage && <span className="badge info">{stageLabel(data.lead.stage)}</span>}
          </Link>
        )}
      </div>
      <div className="info-list">
        <InfoRow icon="send" label={t("chats.channel")}>{data.channel ? sourceLabel(data.channel) : "Telegram"}</InfoRow>
        {data.language && <InfoRow icon="globe" label={t("chats.language")}>{LANG_NAMES[data.language] ?? data.language}</InfoRow>}
        <InfoRow icon="chat" label={t("chats.messagesTitle")}>{data.count}{data.media ? ` · ${data.media} ${t("an.media")}` : ""}</InfoRow>
        <InfoRow icon="clock" label={t("chats.since")}>{fmtDateTime(data.first_at)}</InfoRow>
        {owner && owner !== "—" && <InfoRow icon="users" label={t("col.responsible")}>{owner}</InfoRow>}
        {data.staff.length > 0 && <InfoRow icon="check" label={t("chats.operators")}>{data.staff.join(", ")}</InfoRow>}
        {data.rating ? <InfoRow icon="spark" label={t("an.rating")}><span className="an-stars">{"★".repeat(data.rating)}</span></InfoRow> : null}
      </div>
    </aside>
  );
}

/** One conversation: a slim header (tap it for the profile), the messages and the composer. */
function ChatView({ conv, onBack }: { conv: string; onBack: () => void }) {
  const { t } = useI18n();
  const { data, error } = useApi<ChatItem>(`/chats/${conv}`);
  const [info, setInfo] = useState(() => window.innerWidth >= 1500);
  // Only unsolved problems count: the badge disappears once every problem is resolved.
  const nProb = (data?.problems ?? []).filter((p) => p.status !== "resolved" && p.status !== "closed").length;
  const status = data?.ticket ? t(`ticket.${data.ticket.status}`) : data?.lead?.stage ? stageLabel(data.lead.stage) : null;
  return (
    <div className={`chat-view${info && data ? " with-info" : ""}`}>
      <div className="chat-main">
        <div className="chat-pane-head">
          <button className="icon-x chats-back" onClick={onBack} aria-label={t("nav.chats")}><Icon name="back" size={16} /></button>
          {error ? <ErrorBox error={error} /> : !data ? <Spinner /> : (
            <button className="chat-head-main" onClick={() => setInfo((v) => !v)} title={t("chat.info")}>
              <Avatar name={data.name} size={40} />
              <span className="chat-head-text">
                <b className="chat-title">{data.name}</b>
                <span className="chat-sub">
                  {status && <span className={`head-status${data.ticket ? ` t-${data.ticket.status}` : " lead"}`}>{status}</span>}
                  <span>{data.phone ?? (data.channel ? sourceLabel(data.channel) : "Telegram")}</span>
                </span>
              </span>
            </button>
          )}
          {data?.phone && <PhoneActions phone={data.phone} />}
          {data && (
            <button className={`icon-x info-toggle${info ? " on" : ""}`} onClick={() => setInfo((v) => !v)} title={nProb ? `${t("chats.problems")}: ${nProb}` : t("chat.info")} aria-label={t("chat.info")}>
              <Icon name="info" size={16} />
              {nProb > 0 && <span className="info-badge hot">{nProb}</span>}
            </button>
          )}
        </div>
        <ChatCard bare path={`/chats/${conv}/messages`} sendPath={data?.can_write ? `/chats/${conv}/send` : undefined} />
      </div>
      {info && data && <ChatInfo data={data} onClose={() => setInfo(false)} />}
    </div>
  );
}

export default function ChatsPage() {
  const { t } = useI18n();
  const { users, userName } = useAuth();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const dq = useDebounced(q);
  const kind = (params.get("kind") as (typeof KINDS)[number]) ?? "all";
  const user = params.get("user") ?? "";
  const selected = params.get("c");
  const [limit, setLimit] = useState(40);

  const set = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    setParams(next, { replace: true });
  };

  const list = useApi<Page<ChatItem>>("/chats", { q: dq, kind, responsible_id: user, limit });

  useEffect(() => {
    const id = setInterval(() => { if (document.visibilityState === "visible") list.reload(); }, 20_000);
    return () => clearInterval(id);
  }, [list.reload]);

  const items = list.data?.items ?? [];

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>{t("nav.chats")} {list.data && <span className="count-pill">{list.data.total}</span>}</h1>
        </div>
      </div>

      <div className={`chats-layout card${selected ? " has-chat" : ""}`}>
        <aside className="chats-list">
          <div className="chats-tools">
            <div className="search-box">
              <Icon name="search" size={16} />
              <input className="input" placeholder={t("chats.search")} value={q} onChange={(e) => setQ(e.target.value)} />
              {q && <button className="clear-x" onClick={() => setQ("")} aria-label="clear"><Icon name="x" size={14} /></button>}
            </div>
            <div className="row" style={{ gap: 8 }}>
              <div className="seg grow">
                {KINDS.map((k) => (
                  <button key={k} className={kind === k ? "on" : ""} onClick={() => set({ kind: k === "all" ? null : k })}>{t(`chats.kind.${k}`)}</button>
                ))}
              </div>
              {users.length > 1 && (
                <select className="input sm" value={user} onChange={(e) => set({ user: e.target.value || null })} aria-label={t("col.responsible")}>
                  <option value="">{t("filter.allUsers")}</option>
                  {users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
                </select>
              )}
            </div>
          </div>
          <div className="chats-items">
            {list.error && <div className="card-pad"><ErrorBox error={list.error} /></div>}
            {list.loading && !list.data ? <Spinner /> : items.length ? (
              <>
                {items.map((c) => {
                  const owner = userName(c.responsible_id);
                  return (
                    <button key={c.conversation_id} className={`chat-item${selected === c.conversation_id ? " on" : ""}`}
                      onClick={() => set({ c: c.conversation_id })}>
                      <Avatar name={c.name} size={40} />
                      <span className="chat-item-body">
                        <span className="chat-item-top">
                          <b className="chat-item-name">{c.name}</b>
                          <span className="chat-item-time">{when(c.last_at)}</span>
                        </span>
                        <Preview c={c} />
                        <span className="chat-item-tags">
                          {c.ticket && <span className={`mini-tag t-${c.ticket.status}`}><Icon name="lifebuoy" size={11} /> {t(`ticket.${c.ticket.status}`)}</span>}
                          {c.lead && <span className="mini-tag lead"><Icon name="funnel" size={11} /> {c.lead.stage ? stageLabel(c.lead.stage) : t("chats.lead")}</span>}
                          {owner && owner !== "—" && <span className="mini-tag plain">{owner}</span>}
                          <span className="mini-count">{c.count}</span>
                        </span>
                      </span>
                    </button>
                  );
                })}
                {list.data && list.data.total > items.length && (
                  <button className="btn ghost sm chats-more" onClick={() => setLimit((l) => Math.min(100, l + 40))} disabled={limit >= 100}>
                    {t("chats.more")}
                  </button>
                )}
              </>
            ) : (
              <div className="empty-state sm">
                <div className="empty-ico"><Icon name="chat" size={24} /></div>
                <h3>{t("chats.empty")}</h3>
                <p>{q || kind !== "all" || user ? t("inst.empty.filtered") : t("chats.empty.hint")}</p>
              </div>
            )}
          </div>
        </aside>

        <section className="chats-pane">
          {selected ? (
            <ChatView key={selected} conv={selected} onBack={() => set({ c: null })} />
          ) : (
            <div className="chats-placeholder">
              <div className="empty-ico"><Icon name="chat" size={30} /></div>
              <h3>{t("chats.pick")}</h3>
              <p>{t("chats.pick.hint")}</p>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
