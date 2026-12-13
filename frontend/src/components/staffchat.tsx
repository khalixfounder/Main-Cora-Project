import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth";
import { fmtDateTime, sourceLabel, stageLabel } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import { Avatar } from "./installations";
import { ChatCard } from "./chat";
import { AvatarEdit } from "./avatar";
import { PhoneActions, telHref } from "./phone";
import { ErrorBox, Icon, Spinner } from "./ui";

export type StaffChatItem = {
  user_id: number; name: string; phone: string | null; is_superadmin: boolean; avatar?: string | null;
  last_text: string | null; last_mine: boolean | null; last_at: string | null; unread: number;
};
type StaffMsg = { id: number; sender_id: number; recipient_id: number; text: string; created_at: string; read_at: string | null };
type StaffConv = {
  user: {
    id: number; name: string; avatar?: string | null; phone: string | null; email: string | null; is_active: boolean; is_superadmin: boolean;
    region: string | null; tg_linked?: boolean; last_login_at?: string | null; position?: string | null; department?: string | null;
  };
  messages: StaffMsg[];
};
export type Contact = {
  type: "lead" | "customer"; id: number; name: string; avatar?: string | null; contact: string | null; phone: string | null;
  source?: string; stage?: string | null; status: string; responsible_id: number | null; at: string;
};


/** A conversation with a colleague: text, photos, videos, voice, files and map pins; tap the name for their card. */
export function StaffChatView({ userId, onBack, onRead }: { userId: number; onBack: () => void; onRead: () => void }) {
  const { t } = useI18n();
  const { me, can } = useAuth();
  const { data, error, reload } = useApi<StaffConv>(`/chats/staff/${userId}`);
  const [info, setInfo] = useState(() => window.innerWidth >= 1500);

  // opening the lines marks them read: let the list's unread counters follow
  useEffect(() => {
    onRead();
    const id = setInterval(() => { if (document.visibilityState === "visible") onRead(); }, 6000);
    return () => clearInterval(id);
  }, [onRead]);

  const u = data?.user;
  return (
    <div className={`chat-view${info && u ? " with-info" : ""}`}>
      <div className="chat-main">
        <div className="chat-pane-head">
          <button className="icon-x chats-back" onClick={onBack} aria-label={t("nav.chats")}><Icon name="back" size={16} /></button>
          {error ? <ErrorBox error={error} /> : !u ? <Spinner /> : (
            <button className="chat-head-main" onClick={() => setInfo((v) => !v)} title={t("chat.info")}>
              <Avatar name={u.name} size={40} src={u.avatar} />
              <span className="chat-head-text">
                <b className="chat-title">{u.name}</b>
                <span className="chat-sub">
                  <span className="head-status staff">{u.is_superadmin ? t("user.superadmin") : u.position || t("chats.colleague")}</span>
                  {u.phone && <span>{u.phone}</span>}
                </span>
              </span>
            </button>
          )}
          {u?.phone && <PhoneActions phone={u.phone} />}
          {u && (
            <button className={`icon-x info-toggle${info ? " on" : ""}`} onClick={() => setInfo((v) => !v)} title={t("chat.info")} aria-label={t("chat.info")}>
              <Icon name="info" size={16} />
            </button>
          )}
        </div>
        <ChatCard bare direct path={`/chats/staff/${userId}/messages`}
          sendPath={u && u.is_active !== false ? `/chats/staff/${userId}/send` : undefined} />
      </div>
      {info && u && (
        <aside className="chat-info">
          <div className="chat-info-head">
            <b>{t("chat.info")}</b>
            <button className="icon-x" onClick={() => setInfo(false)} aria-label={t("common.close")}><Icon name="x" size={15} /></button>
          </div>
          <div className="chat-info-hero">
            <AvatarEdit subject={`user:${u.id}`} name={u.name} src={u.avatar} size={76}
              canEdit={can("users.manage") || u.id === me?.user.id} onChange={() => reload()} />
            <h3>{u.name}</h3>
            <span className="head-status staff">{u.is_superadmin ? t("user.superadmin") : t("chats.colleague")}</span>
            {u.phone && <a href={telHref(u.phone)} className="chat-info-phone">{u.phone}</a>}
            {u.phone && <PhoneActions phone={u.phone} />}
          </div>
          <div className="info-list">
            {u.position && <Row icon="briefcase" label={t("hr.position")}>{u.position}</Row>}
            {u.department && <Row icon="users" label={t("hr.department")}>{u.department}</Row>}
            {u.email && <Row icon="send" label="Email"><a href={`mailto:${u.email}`}>{u.email}</a></Row>}
            {u.region && <Row icon="pin" label={t("f.region")}>{u.region}</Row>}
            <Row icon="send" label="Telegram">{u.tg_linked ? t("chats.tgLinked") : t("chats.tgNotLinked")}</Row>
            <Row icon="clock" label={t("chats.lastSeen")}>{u.last_login_at ? fmtDateTime(u.last_login_at) : "—"}</Row>
            {!u.is_active && <Row icon="alert" label={t("col.status")}>{t("chats.blocked")}</Row>}
          </div>
        </aside>
      )}
    </div>
  );
}

function Row({ icon, label, children }: { icon: string; label: string; children: React.ReactNode }) {
  return (
    <div className="info-row">
      <span className="info-ico"><Icon name={icon} size={15} /></span>
      <span className="info-body"><small>{label}</small><span>{children}</span></span>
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
