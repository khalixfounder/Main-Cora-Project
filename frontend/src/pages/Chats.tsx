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
  let text = c.last_text;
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

function ChatHeader({ conv }: { conv: string }) {
  const { t } = useI18n();
  const { userName } = useAuth();
  const { data, error } = useApi<ChatItem>(`/chats/${conv}`);
  if (error) return <div className="card-pad"><ErrorBox error={error} /></div>;
  if (!data) return <div className="chat-pane-head"><Spinner /></div>;
  const owner = userName(data.responsible_id);
  return (
    <div className="chat-pane-head">
      <div className="row" style={{ gap: 12, alignItems: "center" }}>
        <Avatar name={data.name} size={44} />
        <div className="grow" style={{ minWidth: 0 }}>
          <h2 className="chat-title">{data.name}</h2>
          <div className="chat-sub">
            {data.phone && <a href={`tel:${data.phone}`}><Icon name="phone" size={12} /> {data.phone}</a>}
            <span>{data.channel ? sourceLabel(data.channel) : "Telegram"}</span>
            {data.language && <span>{LANG_NAMES[data.language] ?? data.language}</span>}
            <span>{data.count} {t("chats.messagesShort")}{data.media ? ` · ${data.media} ${t("an.media")}` : ""}</span>
            <span>{t("chats.since")} {fmtDateTime(data.first_at)}</span>
          </div>
        </div>
      </div>
      <div className="chat-links">
        {data.ticket && (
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
        {owner && owner !== "—" && <span className="chat-link plain"><Icon name="users" size={14} /> {t("col.responsible")}: <b>{owner}</b></span>}
        {data.staff.length > 0 && <span className="chat-link plain"><Icon name="check" size={14} /> {t("chats.operators")}: <b>{data.staff.join(", ")}</b></span>}
        {data.rating ? <span className="chat-link plain"><span className="an-stars">{"★".repeat(data.rating)}</span></span> : null}
      </div>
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
          <div className="sub">{t("chats.sub")}</div>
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
            <>
              <button className="btn ghost sm chats-back" onClick={() => set({ c: null })}>← {t("nav.chats")}</button>
              <ChatHeader key={selected} conv={selected} />
              <ChatPane key={`p-${selected}`} conv={selected} />
            </>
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

function ChatPane({ conv }: { conv: string }) {
  const { data } = useApi<ChatItem>(`/chats/${conv}`);
  return <ChatCard bare path={`/chats/${conv}/messages`} sendPath={data?.can_write ? `/chats/${conv}/send` : undefined} />;
}
