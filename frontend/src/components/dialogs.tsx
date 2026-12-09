import { useEffect, useRef, useState, type FormEvent } from "react";
import { useI18n } from "../i18n";
import { Icon, Modal } from "./ui";

type Ask = {
  title?: string; text: string; input?: boolean; placeholder?: string; danger?: boolean; ok?: string;
  resolve: (v: string | null) => void;
};
let open: ((a: Ask) => void) | null = null;

/** A styled confirm: resolves true when accepted. */
export function confirmDialog(text: string, opts: { title?: string; danger?: boolean; ok?: string } = {}): Promise<boolean> {
  return new Promise((resolve) => {
    if (!open) return resolve(window.confirm(text));
    open({ ...opts, text, resolve: (v) => resolve(v !== null) });
  });
}

/** A styled prompt: the typed text, or null when cancelled. */
export function promptDialog(text: string, opts: { title?: string; placeholder?: string; danger?: boolean; ok?: string } = {}): Promise<string | null> {
  return new Promise((resolve) => {
    if (!open) return resolve(window.prompt(text));
    open({ ...opts, text, input: true, resolve });
  });
}

/** Mounted once next to the routes. */
export function DialogHost() {
  const { t } = useI18n();
  const [ask, setAsk] = useState<Ask | null>(null);
  const [value, setValue] = useState("");
  const field = useRef<HTMLTextAreaElement>(null);
  const okBtn = useRef<HTMLButtonElement>(null);
  useEffect(() => { open = (a) => { setValue(""); setAsk(a); }; return () => { open = null; }; }, []);
  useEffect(() => { if (ask) setTimeout(() => (ask.input ? field.current : okBtn.current)?.focus(), 30); }, [ask]);
  if (!ask) return null;
  const close = (v: string | null) => { ask.resolve(v); setAsk(null); };
  const submit = (e: FormEvent) => { e.preventDefault(); close(ask.input ? value.trim() : "ok"); };
  return (
    <Modal title={ask.title ?? (ask.danger ? t("dlg.sure") : t("dlg.confirm"))} onClose={() => close(null)}
      footer={<>
        <button className="btn" type="button" onClick={() => close(null)}>{t("common.cancel")}</button>
        <button ref={okBtn} className={`btn ${ask.danger ? "danger" : "primary"}`} form="dlg-form">{ask.ok ?? t("dlg.ok")}</button>
      </>}>
      <form id="dlg-form" className="stack dlg" onSubmit={submit}>
        <div className={`dlg-text${ask.danger ? " danger" : ""}`}>
          <span className="dlg-ico"><Icon name={ask.danger ? "alert" : "info"} size={18} /></span>
          <p>{ask.text}</p>
        </div>
        {ask.input && (
          <textarea ref={field} className="input" rows={3} value={value} placeholder={ask.placeholder}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); close(value.trim()); } }} />
        )}
      </form>
    </Modal>
  );
}
