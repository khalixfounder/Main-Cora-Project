import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { fmtDateTime } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import type { BotMessage } from "../types";
import { Icon, useAction } from "./ui";

/** Who wrote a line: the customer, the bot, or a person answering through the bot ("[manager] …"). */
function speaker(m: BotMessage): "client" | "bot" | "staff" {
  if (m.role === "user") return "client";
  return m.text.startsWith("[manager]") ? "staff" : "bot";
}

function clean(text: string): string {
  return text.replace(/^\[manager\]\s*/, "");
}

type Pending = { key: number; text: string };

/**
 * The bot conversation behind a lead or a support ticket, live (refreshes every 15 s).
 * With `sendPath`, a box under it sends a message to the customer through the bot.
 */
export function ChatCard({ path, title, sendPath }: { path: string; title?: string; sendPath?: string }) {
  const { t } = useI18n();
  const { data, reload } = useApi<BotMessage[]>(path);
  const box = useRef<HTMLDivElement>(null);
  const [text, setText] = useState("");
  const [pending, setPending] = useState<Pending[]>([]);
  const { busy, run } = useAction();

  useEffect(() => {
    const ms = pending.length ? 5_000 : 15_000;
    const id = setInterval(() => { if (document.visibilityState === "visible") reload(); }, ms);
    return () => clearInterval(id);
  }, [reload, pending.length]);

  // A pending line disappears once the bot has delivered it and it shows up in the conversation.
  useEffect(() => {
    if (!data || !pending.length) return;
    const sent = new Set(data.filter((m) => speaker(m) === "staff").map((m) => clean(m.text).trim()));
    setPending((ps) => ps.filter((p) => !sent.has(p.text.trim())));
  }, [data]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [data?.length, pending.length]);

  const send = async () => {
    const body = text.trim();
    if (!body || !sendPath) return;
    if (await run(() => api.post(sendPath, { text: body }), t("chat.sent"))) {
      setPending((ps) => [...ps, { key: Date.now(), text: body }]);
      setText("");
    }
  };

  if (!data || (data.length === 0 && !sendPath)) return null;
  return (
    <div className="card chat-card">
      <div className="card-head">
        <div className="integration-icon sm"><Icon name="send" size={16} /></div>
        <h2 className="grow">{title ?? t("chat.title")}</h2>
        <span className="pill">{data.length}</span>
      </div>
      {(data.length > 0 || pending.length > 0) && (
        <div className="chat" ref={box}>
          {data.map((m) => {
            const who = speaker(m);
            return (
              <div key={m.id} className={`bubble ${who}`}>
                <div className="who">{who === "client" ? t("chat.client") : who === "staff" ? t("chat.staff") : "Cora AI"}</div>
                <div className="text">{clean(m.text)}</div>
                <div className="at">{fmtDateTime(m.sent_at)}</div>
              </div>
            );
          })}
          {pending.map((p) => (
            <div key={p.key} className="bubble staff pending">
              <div className="who">{t("chat.staff")}</div>
              <div className="text">{p.text}</div>
              <div className="at">{t("chat.pending")}</div>
            </div>
          ))}
        </div>
      )}
      {sendPath && (
        <div className="chat-compose">
          <textarea className="input" rows={2} maxLength={3000} value={text} placeholder={t("chat.placeholder")}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send(); } }} />
          <div className="row" style={{ gap: 10, justifyContent: "space-between" }}>
            <span className="muted small">{t("chat.hint")}</span>
            <button className="btn primary sm" disabled={busy || !text.trim()} onClick={send}>
              <Icon name="send" size={14} /> {t("chat.send")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
