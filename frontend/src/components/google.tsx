import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useI18n } from "../i18n";

type GsiButton = { theme?: string; size?: string; width?: number; text?: string; shape?: string; locale?: string };
declare global {
  interface Window {
    google?: { accounts: { id: {
      initialize: (o: { client_id: string; callback: (r: { credential: string }) => void; ux_mode?: string }) => void;
      renderButton: (el: HTMLElement, o: GsiButton) => void;
    } } };
  }
}

let script: Promise<void> | null = null;
function loadGsi(): Promise<void> {
  if (window.google?.accounts?.id) return Promise.resolve();
  script ??= new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "https://accounts.google.com/gsi/client";
    s.async = true;
    s.onload = () => resolve();
    s.onerror = () => { script = null; reject(new Error("gsi")); };
    document.head.appendChild(s);
  });
  return script;
}

/** "Sign in with Google": shown only when the owner set a Client ID in Security settings. */
export function GoogleButton({ onCredential }: { onCredential: (credential: string) => void }) {
  const { t, lang } = useI18n();
  const box = useRef<HTMLDivElement>(null);
  const [clientId, setClientId] = useState<string | null>(null);
  const cb = useRef(onCredential);
  cb.current = onCredential;

  useEffect(() => {
    api.get<{ google_client_id: string | null }>("/auth/options")
      .then((o) => setClientId(o.google_client_id))
      .catch(() => setClientId(null));
  }, []);
  useEffect(() => {
    if (!clientId || !box.current) return;
    let alive = true;
    loadGsi().then(() => {
      if (!alive || !box.current || !window.google) return;
      window.google.accounts.id.initialize({ client_id: clientId, callback: (r) => cb.current(r.credential) });
      box.current.innerHTML = "";
      window.google.accounts.id.renderButton(box.current, {
        theme: "outline", size: "large", text: "signin_with", shape: "pill",
        width: Math.min(360, box.current.offsetWidth || 320), locale: lang === "tg" ? "ru" : lang,
      });
    }).catch(() => undefined);
    return () => { alive = false; };
  }, [clientId, lang]);

  if (!clientId) return null;
  return (
    <div className="google-login">
      <div className="google-or"><span>{t("login.or")}</span></div>
      <div ref={box} className="google-btn" />
    </div>
  );
}
