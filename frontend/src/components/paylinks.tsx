import qrcode from "qrcode-generator";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth";
import { fmtMoney } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import { BankCard, fmtCard, requisitesText, type Requisites } from "./paycard";
import { ErrorBox, Icon, Modal, PaymentBadge, Spinner, useToast } from "./ui";

type PayLink = { provider: "payme" | "click" | "uzum"; url: string | null; error?: string };
type PayLinks = {
  payment_id: number; amount: string; currency: string; status: "pending" | "confirmed" | "cancelled";
  customer: string; links: PayLink[]; card: Requisites | null; uzs_only: boolean;
};

export const GATEWAY_LOOK: Record<string, { name: string; color: string; ink: string }> = {
  payme: { name: "Payme", color: "#00CCCC", ink: "#04363a" },
  click: { name: "Click", color: "#0081F1", ink: "#ffffff" },
  uzum: { name: "Uzum Bank", color: "#7000FF", ink: "#ffffff" },
};

function qrSvg(text: string): string {
  const qr = qrcode(0, "M");
  qr.addData(text);
  qr.make();
  return qr.createSvgTag({ cellSize: 5, margin: 2, scalable: true });
}

async function copyText(text: string, toast: (s: string, e?: boolean) => void, done: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast(done);
  } catch {
    window.prompt("", text);
  }
}

function GatewayTile({ link, amount, currency, customer }: { link: PayLink; amount: string; currency: string; customer: string }) {
  const { t } = useI18n();
  const toast = useToast();
  const look = GATEWAY_LOOK[link.provider];
  const svg = useMemo(() => (link.url ? qrSvg(link.url) : ""), [link.url]);
  const message = link.url ? t("pl.msgOne", { name: customer, amount: fmtMoney(amount, currency), bank: look.name, url: link.url }) : "";
  return (
    <div className="pl-tile" style={{ ["--gw" as string]: look.color, ["--gw-ink" as string]: look.ink }}>
      <div className="pl-tile-head">
        <span className="pl-logo">{look.name}</span>
        <small>{t("pl.opensApp")}</small>
      </div>
      {link.url ? (
        <>
          <div className="pl-qr" dangerouslySetInnerHTML={{ __html: svg }} aria-label={`QR ${look.name}`} />
          <div className="pl-url" title={link.url}>{link.url.replace(/^https:\/\//, "")}</div>
          <div className="pl-actions">
            <button type="button" className="btn sm primary" onClick={() => copyText(link.url!, toast, t("pl.copied"))}>
              <Icon name="copy" size={14} /> {t("pl.copy")}
            </button>
            <a className="btn sm" href={link.url} target="_blank" rel="noreferrer"><Icon name="external" size={14} /> {t("pl.open")}</a>
          </div>
          <div className="pl-share">
            <a href={`https://t.me/share/url?url=${encodeURIComponent(link.url)}&text=${encodeURIComponent(message.replace(link.url, "").trim())}`}
              target="_blank" rel="noreferrer"><Icon name="send" size={13} /> Telegram</a>
            <a href={`https://wa.me/?text=${encodeURIComponent(message)}`} target="_blank" rel="noreferrer"><Icon name="chat" size={13} /> WhatsApp</a>
            <button type="button" className="link-btn" onClick={() => copyText(message, toast, t("pl.msgCopied"))}><Icon name="file" size={13} /> {t("pl.copyMsg")}</button>
          </div>
        </>
      ) : (
        <div className="pl-error"><Icon name="alert" size={15} /> {link.error || t("pl.noLink")}</div>
      )}
    </div>
  );
}

/** Everything the customer needs to pay one payment: Payme / Click / Uzum links with QR, and the card. */
export function PayLinksModal({ paymentId, onClose }: { paymentId: number; onClose: () => void }) {
  const { t } = useI18n();
  const toast = useToast();
  const { can } = useAuth();
  const data = useApi<PayLinks>(`/payments/${paymentId}/pay-links`);
  const [showCard, setShowCard] = useState(false);
  const d = data.data;
  const ready = d?.links.filter((l) => l.url) ?? [];
  const all = d && ready.length
    ? [t("pl.msgHead", { name: d.customer, amount: fmtMoney(d.amount, d.currency) }),
      ...ready.map((l) => `${GATEWAY_LOOK[l.provider].name}: ${l.url}`)].join("\n")
    : "";

  return (
    <Modal wide title={t("pl.title")} onClose={onClose}
      footer={<>
        {all && <button className="btn" onClick={() => copyText(all, toast, t("pl.msgCopied"))}><Icon name="copy" size={14} /> {t("pl.copyAll")}</button>}
        <button className="btn primary" onClick={onClose}>{t("common.close")}</button>
      </>}>
      {data.error ? <ErrorBox error={data.error} /> : !d ? <Spinner /> : (
        <div className="stack">
          <div className="pl-head">
            <div className="grow">
              <small>{d.customer} · #{d.payment_id}</small>
              <b>{fmtMoney(d.amount, d.currency)}</b>
            </div>
            <PaymentBadge status={d.status} />
          </div>

          {d.status === "confirmed" && <div className="pl-note ok"><Icon name="check" size={15} /> {t("pl.paid")}</div>}
          {d.status === "cancelled" && <div className="pl-note"><Icon name="alert" size={15} /> {t("pl.cancelled")}</div>}

          {d.status === "pending" && (
            d.uzs_only ? (
              <div className="pl-note warn"><Icon name="alert" size={15} /> {t("pl.uzsOnly")}</div>
            ) : d.links.length ? (
              <>
                <div className="pl-note"><Icon name="info" size={15} /> {t("pl.auto")}</div>
                <div className="pl-grid">
                  {d.links.map((l) => <GatewayTile key={l.provider} link={l} amount={d.amount} currency={d.currency} customer={d.customer} />)}
                </div>
              </>
            ) : (
              <div className="pl-empty">
                <Icon name="card" size={22} />
                <div>
                  <b>{t("pl.noneTitle")}</b>
                  <small>{t("pl.noneHint")}</small>
                  {can("settings.manage") && <Link className="btn sm" to="/settings#gateways" onClick={onClose}>{t("pl.setup")}</Link>}
                </div>
              </div>
            )
          )}

          {d.card && d.status === "pending" && (
            <div className="pl-card">
              <div className="pl-card-head">
                <b>{t("pl.orCard")}</b>
                <button type="button" className="link-btn" onClick={() => setShowCard(!showCard)}>{showCard ? t("pl.hideCard") : t("pl.showCard")}</button>
              </div>
              {showCard && (
                <div className="pl-card-body">
                  <BankCard acc={d.card} masked={false} showBalance={false} />
                  <div className="pl-actions">
                    <button type="button" className="btn sm" onClick={() => copyText((d.card!.card_number ?? "").replace(/\D/g, ""), toast, t("pl.copied"))}>
                      <Icon name="copy" size={14} /> {fmtCard(d.card.card_number)}
                    </button>
                    <button type="button" className="btn sm" onClick={() => copyText(requisitesText(d.card!, t), toast, t("pl.msgCopied"))}>
                      <Icon name="file" size={14} /> {t("pl.copyReq")}
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}
