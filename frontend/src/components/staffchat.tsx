import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { fmtDateTime, sourceLabel, stageLabel, TZ } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import { Avatar } from "./installations";
import { AvatarEdit } from "./avatar";
import { PhoneActions, telHref } from "./phone";
import { ErrorBox, Icon, Spinner, useToast } from "./ui";

export type StaffChatItem = {
  user_id: number; name: string; phone: string | null; is_superadmin: boolean; avatar?: string | null;
  last_text: string | null; last_mine: boolean | null; last_at: string | null; unread: number;
};
type StaffMsg = { id: number; sender_id: number; recipient_id: number; text: string; created_at: string; read_at: string | null };
type StaffConv = {
  user: { id: number; name: string; avatar?: string | null; phone: string | null; email: string | null; is_active: boolean; is_superadmin: boolean; region: string | null };
  messages: StaffMsg[];
};
export type Contact = {
  type: "lead" | "customer"; id: number; name: string; avatar?: string | null; contact: string | null; phone: string | null;
  source?: string; stage?: string | null; status: string; responsible_id: number | null; at: string;
};

const TIME = new Intl.DateTimeFormat("ru-RU", { timeZone: TZ, hour: "2-digit", minute: "2-digit" });
const DAY = new Intl.DateTimeFormat("ru-RU", { timeZone: TZ, day: "2-digit", month: "long", year: "numeric" });

/** A conversation with a colleague: plain messages, read once opened, refreshed every few seconds. */
export function StaffChatView({ userId, onBack, onRead }: { userId: number; onBack: () => void; onRead: () => void }) {
  const { t } = useI18n();
  const { me, can } = useAuth();
  const toast = useToast();
  const { data, error, reload } = useApi<StaffConv>(`/chats/staff/${userId}`);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const count = data?.messages.length ?? 0;

  useEffect(() => { onRead(); }, [data, onRead]);
  useEffect(() => {
    const id = setInterval(() => { if (document.visibilityState === "visible") reload(); }, 5000);
    return () => clearInterval(id);
  }, [reload]);
  useEffect(() => { box.current?.scrollTo({ top: box.current.scrollHeight }); }, [count]);

  const send = async () => {
    const body = text.trim();
    if (!body || busy) return;
    setBusy(true);
    try {
      await api.post(`/chats/staff/${userId}`, { text: body });
      setText("");
      reload();
    } catch {
      toast(t("chat.failed"));
    } finally {
      setBusy(false);
    }
  };

  let lastDay = "";
  return (
    <div className="chat-view">
      <div className="chat-main">
        <div className="chat-pane-head">
          <button className="icon-x chats-back" onClick={onBack} aria-label={t("nav.chats")}><Icon name="back" size={16} /></button>
          {error ? <ErrorBox error={error} /> : !data ? <Spinner /> : (
            <div className="chat-head-main">
              <AvatarEdit subject={`user:${data.user.id}`} name={data.user.name} src={data.user.avatar} size={40}
                canEdit={can("users.manage") || data.user.id === me?.user.id} onChange={() => reload()} />
              <span className="chat-head-text">
                <b className="chat-title">{data.user.name}</b>
                <span className="chat-sub">
                  <span className="head-status staff">{data.user.is_superadmin ? t("user.superadmin") : t("chats.colleague")}</span>
                  {data.user.phone && <span>{data.user.phone}</span>}
                </span>
              </span>
            </div>
          )}
          {data?.user.phone && <PhoneActions phone={data.user.phone} />}
        </div>
        <div className="chat-card bare">
          <div className="chat" ref={box}>
            {data && data.messages.length === 0 && <div className="chat-empty-note">{t("chats.staffEmpty")}</div>}
            {data?.messages.map((m) => {
              const day = DAY.format(new Date(m.created_at));
              const newDay = day !== lastDay;
              lastDay = day;
              const mine = m.sender_id === me?.user.id;
              return (
                <div key={m.id} style={{ display: "contents" }}>
                  {newDay && <div className="chat-day"><span>{day}</span></div>}
                  <div className={`bubble ${mine ? "staff" : "client"}`}>
                    <div className="text">{m.text}</div>
                    <div className="at" title={fmtDateTime(m.created_at)}>
                      {TIME.format(new Date(m.created_at))}
                      {mine && <span className={`ticks${m.read_at ? " two" : ""}`}>{m.read_at ? "✓✓" : "✓"}</span>}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
          {data?.user.is_active !== false && (
            <div className="chat-compose">
              <div className="compose-row">
                <textarea className="compose-input" rows={1} maxLength={4000} value={text} placeholder={t("chat.placeholder")}
                  onChange={(e) => setText(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} />
                <button className="send-round" disabled={busy || !text.trim()} onClick={send} title={t("chat.send")} aria-label={t("chat.send")}>
                  <Icon name="send" size={18} />
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

/** A lead or an installed customer with no bot conversation yet: reach them by phone or Telegram, or open the card. */
export function ContactView({ c, onBack, onChanged }: { c: Contact; onBack: () => void; onChanged?: () => void }) {
  const { t } = useI18n();
  const { userName, can } = useAuth();
  const owner = userName(c.responsible_id);
  const path = c.type === "lead" ? `/leads/${c.id}` : `/installations/${c.id}`;
  return (
    <div className="chat-view">
      <div className="chat-main">
        <div className="chat-pane-head">
          <button className="icon-x chats-back" onClick={onBack} aria-label={t("nav.chats")}><Icon name="back" size={16} /></button>
          <div className="chat-head-main">
            <Avatar name={c.name} size={40} src={c.avatar} />
            <span className="chat-head-text">
              <b className="chat-title">{c.name}</b>
              <span className="chat-sub"><span>{c.phone ?? "—"}</span></span>
            </span>
          </div>
          {c.phone && <PhoneActions phone={c.phone} />}
        </div>
        <div className="contact-pane">
          <AvatarEdit subject={`${c.type}:${c.id}`} name={c.name} src={c.avatar} size={84}
            canEdit={can(c.type === "lead" ? "leads.edit" : "customers.edit")} onChange={onChanged} />
          <h3>{c.name}</h3>
          {c.contact && <div className="muted">{c.contact}</div>}
          {c.phone && <a href={telHref(c.phone)} className="chat-info-phone">{c.phone}</a>}
          <div className="contact-tags">
            {c.type === "lead"
              ? <span className="mini-tag lead"><Icon name="funnel" size={11} /> {c.stage ? stageLabel(c.stage) : t("chats.lead")}</span>
              : <span className="mini-tag inst"><Icon name="store" size={11} /> {t(`sub.${c.status}`)}</span>}
            {c.source && <span className="mini-tag plain">{sourceLabel(c.source)}</span>}
            {owner && owner !== "—" && <span className="mini-tag plain">{owner}</span>}
          </div>
          <p className="muted small contact-note">{t("chats.noBotChat")}</p>
          {c.phone && <PhoneActions phone={c.phone} />}
          <Link to={path} className="btn primary">{c.type === "lead" ? t("chats.openLead") : t("chats.openInstallation")}</Link>
          <div className="small muted">{fmtDateTime(c.at)}</div>
        </div>
      </div>
    </div>
  );
}
