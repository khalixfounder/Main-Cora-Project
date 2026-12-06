import { useEffect, useRef } from "react";
import { fmtDateTime } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import type { BotMessage } from "../types";
import { Icon } from "./ui";

/** Who wrote a line: the customer, the bot, or a person answering through the bot ("[manager] …"). */
function speaker(m: BotMessage): "client" | "bot" | "staff" {
  if (m.role === "user") return "client";
  return m.text.startsWith("[manager]") ? "staff" : "bot";
}

function clean(text: string): string {
  return text.replace(/^\[manager\]\s*/, "");
}

/** The bot conversation behind a lead or a support ticket, live (refreshes every 15 s). */
export function ChatCard({ path, title }: { path: string; title?: string }) {
  const { t } = useI18n();
  const { data, reload } = useApi<BotMessage[]>(path);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const id = setInterval(() => { if (document.visibilityState === "visible") reload(); }, 15_000);
    return () => clearInterval(id);
  }, [reload]);

  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [data?.length]);

  if (!data || data.length === 0) return null;
  return (
    <div className="card chat-card">
      <div className="card-head">
        <div className="integration-icon sm"><Icon name="send" size={16} /></div>
        <h2 className="grow">{title ?? t("chat.title")}</h2>
        <span className="pill">{data.length}</span>
      </div>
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
      </div>
    </div>
  );
}
