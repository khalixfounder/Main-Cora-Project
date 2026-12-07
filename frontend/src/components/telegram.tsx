import { useEffect, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { LangSwitch, useI18n } from "../i18n";
import { ErrorBox, Icon } from "./ui";

type Link = { url: string; bot: string; expires_at: string };

/** One-time t.me link: opening it in Telegram and pressing Start ties that Telegram to this account. */
export function TelegramLinkCard({ onLinked }: { onLinked: () => void }) {
  const { t } = useI18n();
  const [link, setLink] = useState<Link | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [left, setLeft] = useState(0);

  const start = async () => {
    setBusy(true);
    setError(null);
    try {
      const l = await api.post<Link>("/auth/telegram/link");
      setLink(l);
      window.open(l.url, "_blank", "noopener,noreferrer");
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  // wait for the bot to confirm; the link lives 15 minutes
  useEffect(() => {
    if (!link) return;
    const tick = () => {
      const s = Math.max(0, Math.round((new Date(link.expires_at).getTime() - Date.now()) / 1000));
      setLeft(s);
      if (s === 0) setLink(null);
    };
    tick();
    const clock = setInterval(tick, 1000);
    const poll = setInterval(async () => {
      try {
        const r = await api.get<{ linked: boolean }>("/auth/telegram/link/status");
        if (r.linked) { setLink(null); onLinked(); }
      } catch { /* keep waiting */ }
    }, 2500);
    return () => { clearInterval(clock); clearInterval(poll); };
  }, [link, onLinked]);

  return (
    <div className="tg-link">
      {!link ? (
        <button className="btn primary tg-btn" disabled={busy} onClick={start}>
          <Icon name="send" size={16} /> {t("tglink.button")}
        </button>
      ) : (
        <div className="tg-wait">
          <a className="btn primary tg-btn" href={link.url} target="_blank" rel="noopener noreferrer">
            <Icon name="send" size={16} /> {t("tglink.open", { bot: "@" + link.bot })}
          </a>
          <div className="tg-status"><span className="tg-dot" /> {t("tglink.waiting")}
            <span className="muted"> · {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")}</span></div>
          <small className="muted">{t("tglink.hint")}</small>
        </div>
      )}
      <ErrorBox error={error} />
    </div>
  );
}

/** The company asks for a Telegram code at sign-in and this account has no Telegram yet:
 * nothing else opens until it is linked. */
export function TelegramGate() {
  const { t } = useI18n();
  const { me, logout, reloadMe } = useAuth();
  return (
    <div className="login-page">
      <div className="login-art">
        <img src="/logo-full-light.png" alt="CORA" style={{ width: 170 }} />
        <div>
          <h2>{t("tglink.artTitle")}</h2>
          <p>{t("tglink.artText")}</p>
        </div>
        <span className="small" style={{ color: "#7f95c4" }}>© {new Date().getFullYear()} Cora</span>
      </div>
      <div className="login-form">
        <div className="code-step tg-gate">
          <div style={{ display: "flex", justifyContent: "flex-end", alignSelf: "stretch" }}><LangSwitch /></div>
          <span className="code-ico"><Icon name="shield" size={22} /></span>
          <h2>{t("tglink.title")}</h2>
          <p className="muted">{t("tglink.text", { name: me?.user.full_name ?? "" })}</p>
          <ol className="tg-steps">
            <li>{t("tglink.s1")}</li>
            <li>{t("tglink.s2")}</li>
            <li>{t("tglink.s3")}</li>
          </ol>
          <TelegramLinkCard onLinked={reloadMe} />
          <button className="link-btn" onClick={logout}>{t("auth.logout")}</button>
        </div>
      </div>
    </div>
  );
}
