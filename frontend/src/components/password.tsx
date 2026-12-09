import { useEffect, useRef, useState, type FormEvent } from "react";
import { setPasswordPrompt } from "../api";
import { useAuth } from "../auth";
import { useI18n } from "../i18n";
import { Icon, Modal } from "./ui";

type Ask = { wrong: boolean; resolve: (pw: string | null) => void };

/** Mounted once: when the server wants the person's own password to undo money, this asks for it. */
export function PasswordGate() {
  const { t } = useI18n();
  const { me } = useAuth();
  const [ask, setAsk] = useState<Ask | null>(null);
  const [pw, setPw] = useState("");
  const [show, setShow] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setPasswordPrompt((wrong) => new Promise((resolve) => { setPw(""); setAsk({ wrong, resolve }); }));
    return () => setPasswordPrompt(null);
  }, []);
  useEffect(() => { if (ask) setTimeout(() => input.current?.focus(), 30); }, [ask]);

  if (!ask) return null;
  const close = (value: string | null) => { ask.resolve(value); setAsk(null); setPw(""); setShow(false); };
  const submit = (e: FormEvent) => { e.preventDefault(); if (pw) close(pw); };
  return (
    <Modal title={t("pw.title")} onClose={() => close(null)}
      footer={<>
        <button className="btn" type="button" onClick={() => close(null)}>{t("common.cancel")}</button>
        <button className="btn danger" form="pw-gate" disabled={!pw}><Icon name="key" size={14} /> {t("pw.confirm")}</button>
      </>}>
      <form id="pw-gate" className="stack pw-gate" onSubmit={submit} autoComplete="off">
        <div className="pw-gate-head">
          <span className="pw-gate-ico"><Icon name="shield" size={20} /></span>
          <div><b>{t("pw.lead")}</b><small>{t("pw.hint", { name: me?.user.full_name ?? "" })}</small></div>
        </div>
        <label className="field">
          <span>{t("pw.label")}</span>
          <div className="pw-gate-input">
            <input ref={input} className={`input${ask.wrong ? " invalid" : ""}`} type={show ? "text" : "password"}
              value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" />
            <button type="button" className="icon-btn" onClick={() => setShow(!show)} aria-label={t("pw.show")}>
              {show ? "🙈" : "👁"}
            </button>
          </div>
          {ask.wrong && <span className="hint err">{t("pw.wrong")}</span>}
        </label>
      </form>
    </Modal>
  );
}
