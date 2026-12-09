import { useRef } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { useI18n } from "../i18n";
import type { Payment } from "../types";
import { Icon, useAction } from "./ui";

/** In a payment row: open its receipt, or attach one (photo / PDF up to 10 MB). */
export function ReceiptCell({ p, onChanged }: { p: Payment; onChanged: () => void }) {
  const { t } = useI18n();
  const { can } = useAuth();
  const input = useRef<HTMLInputElement>(null);
  const { busy, run } = useAction();
  if (p.receipt) {
    return <a className="rc-link" href={p.receipt} target="_blank" rel="noreferrer" title={t("pay.receiptOpen")}><Icon name="file" size={13} /> {t("pay.receiptShort")}</a>;
  }
  if (!can("payments.create") || p.status === "cancelled") return null;
  const upload = async (f: File | undefined) => {
    if (!f) return;
    const form = new FormData();
    form.append("file", f);
    if (await run(() => api.putForm(`/payments/${p.id}/receipt`, form), t("pay.receiptSaved"))) onChanged();
  };
  return (
    <>
      <input ref={input} type="file" accept="image/*,application/pdf" hidden onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} />
      <button type="button" className="rc-add" disabled={busy} onClick={() => input.current?.click()} title={t("pay.receiptAdd")}>
        <Icon name="clip" size={12} /> {t("pay.receiptAdd")}
      </button>
    </>
  );
}
