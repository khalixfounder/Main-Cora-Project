import { useEffect } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { fmtMoney } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import { Field, Icon } from "./ui";

export type Account = {
  id: number; name: string; kind: string; card_number: string | null; holder: string | null; bank: string | null;
  currency: string; opening_balance: string; color: string | null; is_primary: boolean; is_active: boolean; note: string | null;
  balance: Record<string, string>; month_in: Record<string, string>; month_out: Record<string, string>;
};
export type Requisites = Pick<Account, "id" | "name" | "kind" | "card_number" | "holder" | "bank" | "currency" | "color">;

/** The payment network by the first digits: how the card is labelled and painted. */
export function cardBrand(num: string | null | undefined): { name: string; key: string } | null {
  const n = (num ?? "").replace(/\D/g, "");
  if (!n) return null;
  if (n.startsWith("9860")) return { name: "HUMO", key: "humo" };
  if (n.startsWith("8600") || n.startsWith("5614")) return { name: "UZCARD", key: "uzcard" };
  if (n.startsWith("9762")) return { name: "KORTI MILLI", key: "milli" };
  if (/^220[0-4]/.test(n)) return { name: "МИР", key: "mir" };
  if (n.startsWith("4")) return { name: "VISA", key: "visa" };
  if (/^(5[1-5]|2[2-7])/.test(n)) return { name: "Mastercard", key: "mc" };
  return null;
}

/** Balances worth showing: those with money first; a zero only when there is nothing else. */
export function liveBalances(b: Record<string, string>): [string, string][] {
  const all = Object.entries(b);
  const nonzero = all.filter(([, v]) => Number(v) !== 0);
  return (nonzero.length ? nonzero : all.slice(0, 1)).sort((x, y) => Math.abs(Number(y[1])) - Math.abs(Number(x[1])));
}

/** "9860123456789012" → "9860 1234 5678 9012", or "•••• 9012" when masked. */
export function fmtCard(num: string | null | undefined, masked = false): string {
  const n = (num ?? "").replace(/\D/g, "");
  if (!n) return "";
  if (masked) return `•••• ${n.slice(-4)}`;
  return n.replace(/(.{4})/g, "$1 ").trim();
}

/** The message a customer gets: where to send the money. */
export function requisitesText(acc: Requisites, t: (k: string, p?: Record<string, string | number>) => string): string {
  const brand = cardBrand(acc.card_number)?.name ?? acc.bank ?? "";
  return [
    t("acc.msg.title"),
    fmtCard(acc.card_number) || acc.name,
    acc.holder ? `${t("acc.holder")}: ${acc.holder}` : "",
    brand ? `${brand}${acc.bank && brand !== acc.bank ? ` · ${acc.bank}` : ""}` : "",
    t("acc.msg.after"),
  ].filter(Boolean).join("\n");
}

const PALETTES: Record<string, string> = {
  humo: "linear-gradient(135deg, #0b2a5b 0%, #1d4fa8 55%, #2ec5f0 120%)",
  uzcard: "linear-gradient(135deg, #0b3b2e 0%, #11806a 60%, #57d6b0 120%)",
  milli: "linear-gradient(135deg, #3b0b2e 0%, #a1124e 60%, #f472b6 120%)",
  visa: "linear-gradient(135deg, #10172e 0%, #1a2b6b 55%, #5b7bea 120%)",
  mc: "linear-gradient(135deg, #1a1a1a 0%, #3a2a20 55%, #f47230 130%)",
  mir: "linear-gradient(135deg, #0c3b23 0%, #1f8a4c 60%, #7bd88f 120%)",
  cash: "linear-gradient(135deg, #064e3b 0%, #059669 60%, #6ee7b7 125%)",
  bank: "linear-gradient(135deg, #1e1b4b 0%, #4338ca 60%, #a5b4fc 125%)",
  wallet: "linear-gradient(135deg, #4a1d05 0%, #c2410c 60%, #fdba74 125%)",
  card: "linear-gradient(135deg, #0c1f3d 0%, #24467e 55%, #6aa8ff 125%)",
};

export function cardBackground(acc: Pick<Account, "kind" | "card_number" | "color">): string {
  if (acc.color) return `linear-gradient(135deg, ${acc.color} 0%, ${acc.color}cc 55%, ${acc.color}88 120%)`;
  if (acc.kind !== "card") return PALETTES[acc.kind] ?? PALETTES.card;
  return PALETTES[cardBrand(acc.card_number)?.key ?? "card"] ?? PALETTES.card;
}

const KIND_ICON: Record<string, string> = { cash: "wallet", bank: "store", wallet: "card", card: "card" };

/** A bank card drawn like the real thing: chip, number, holder, network, balances. */
export function BankCard({ acc, masked = true, selected, onClick, showBalance = true }: {
  acc: Account | Requisites; masked?: boolean; selected?: boolean; onClick?: () => void; showBalance?: boolean;
}) {
  const { t } = useI18n();
  const brand = cardBrand(acc.card_number);
  const full = "balance" in acc ? acc : null;
  const balances = full ? liveBalances(full.balance) : [];
  const Tag = onClick ? "button" : "div";
  return (
    <Tag className={`bank-card k-${acc.kind}${selected ? " selected" : ""}${full && !full.is_active ? " closed" : ""}`}
      style={{ background: cardBackground(acc) }} onClick={onClick} type={onClick ? "button" : undefined}>
      <span className="bc-shine" />
      <span className="bc-top">
        <span className="bc-name">{acc.name}</span>
        {full?.is_primary && <span className="bc-primary"><Icon name="spark" size={12} /> {t("acc.primary")}</span>}
      </span>
      <span className="bc-mid">
        {acc.kind === "card" ? <span className="bc-chip" /> : <span className="bc-kind"><Icon name={KIND_ICON[acc.kind] ?? "card"} size={22} /></span>}
        <span className="bc-number">{acc.card_number ? fmtCard(acc.card_number, masked) : t(`acc.kind.${acc.kind}`)}</span>
      </span>
      <span className="bc-bottom">
        <span className="bc-holder">
          {showBalance && full ? (
            <>
              <small>{t("acc.balance")}</small>
              <b>{balances.length ? fmtMoney(balances[0][1], balances[0][0]) : "—"}</b>
              {balances.length > 1 && <em>{balances.slice(1).map(([c, v]) => fmtMoney(v, c)).join(" · ")}</em>}
            </>
          ) : (
            <>
              <small>{t("acc.holder")}</small>
              <b>{acc.holder || "—"}</b>
            </>
          )}
        </span>
        <span className={`bc-brand b-${brand?.key ?? acc.kind}`}>{brand?.name ?? acc.bank ?? ""}</span>
      </span>
    </Tag>
  );
}

/** Which kinds of account fit a payment method: cash goes to a cash desk, a card payment to a card. */
export function kindsFor(method: string | undefined): string[] | null {
  if (method === "manual" || method === "cash") return ["cash"];
  if (method === "card") return ["card", "bank", "wallet"];
  if (method === "transfer") return ["bank", "card", "wallet"];
  return null;
}

/** "Which card or cash desk": shown only to those who see the accounts. With a method, only the
 *  accounts that fit it are offered and the best one is picked; the chosen account is shown below. */
export function AccountSelect({ value, onChange, full, method, preview = true }: {
  value: string; onChange: (v: string) => void; full?: boolean; method?: string; preview?: boolean;
}) {
  const { t } = useI18n();
  const { can, settings } = useAuth();
  const list = useApi<{ items: Account[] }>(can("accounts.view") ? "/accounts" : null);
  const all = (list.data?.items ?? []).filter((a) => a.is_active);
  const kinds = kindsFor(method);
  const fitting = kinds ? all.filter((a) => kinds.includes(a.kind)) : all;
  const items = (fitting.length ? fitting : all).slice().sort((a, b) => Number(b.is_primary) - Number(a.is_primary));
  const best = items[0];
  const chosen = items.find((a) => String(a.id) === value);
  useEffect(() => {
    if (best && !chosen) onChange(String(best.id));
  }, [best?.id, chosen?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!items.length) return null;
  const shown = chosen ?? best;
  return (
    <Field label={t("acc.where")} full={full}>
      <select className="input" value={shown ? String(shown.id) : ""} onChange={(e) => onChange(e.target.value)}>
        {items.map((a) => (
          <option key={a.id} value={a.id}>{a.is_primary ? "★ " : ""}{a.name}{a.card_number ? ` · ${fmtCard(a.card_number, true)}` : ""}</option>
        ))}
      </select>
      {kinds && !fitting.length && (
        <span className="acc-missing">
          <Icon name="alert" size={14} />
          <span className="grow">{t(kinds.includes("cash") ? "acc.noCashDesk" : "acc.noCard")}</span>
          {kinds.includes("cash") && can("accounts.manage") && (
            <button type="button" className="btn sm" onClick={async (e) => {
              e.preventDefault();
              const made = await api.post<Account>("/accounts", { name: t("acc.cashName"), kind: "cash", currency: settings?.default_currency || "TJS" })
                .catch(() => null);
              if (made) { await list.reload(); onChange(String(made.id)); }
            }}><Icon name="plus" size={13} /> {t("acc.makeCash")}</button>
          )}
        </span>
      )}
      {preview && shown && <AccountChip acc={shown} />}
    </Field>
  );
}

/** One line under the picker: which card or desk the money lands on. */
export function AccountChip({ acc }: { acc: Account | Requisites }) {
  const { t } = useI18n();
  const brand = cardBrand(acc.card_number);
  return (
    <span className="acc-chip">
      <span className="acc-chip-card" style={{ background: cardBackground(acc) }}>
        {acc.kind === "card" ? <span className="bc-chip" /> : <Icon name={KIND_ICON[acc.kind] ?? "card"} size={14} />}
      </span>
      <span className="acc-chip-text">
        <b>{acc.card_number ? fmtCard(acc.card_number, true) : t(`acc.kind.${acc.kind}`)}</b>
        <small>{[brand?.name ?? acc.bank, acc.holder || acc.name].filter(Boolean).join(" · ")}</small>
      </span>
    </span>
  );
}

/** id → "Main card · •••• 1234", for showing where each payment landed. */
export function useAccountNames(): (id: number | null | undefined) => string {
  const { can } = useAuth();
  const list = useApi<{ items: Account[] }>(can("accounts.view") ? "/accounts" : null);
  return (id) => {
    const a = id ? (list.data?.items ?? []).find((x) => x.id === id) : undefined;
    return a ? `${a.name}${a.card_number ? ` · ${fmtCard(a.card_number, true)}` : ""}` : "";
  };
}
