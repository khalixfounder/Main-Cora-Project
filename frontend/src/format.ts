import { currentLang, t } from "./i18n";

export const TZ = "Asia/Dushanbe";

export function fmtDate(value: string | null | undefined): string {
  if (!value) return "—";
  return new Intl.DateTimeFormat("ru-RU", { timeZone: TZ, day: "2-digit", month: "2-digit", year: "numeric" }).format(
    new Date(value),
  );
}

export function fmtDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  return new Intl.DateTimeFormat("ru-RU", {
    timeZone: TZ,
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

export function fmtMoney(value: string | number | null | undefined, currency = "TJS"): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = typeof value === "string" ? Number(value) : value;
  const s = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 }).format(n);
  const key = `cur.${currency}`;
  const label = t(key);
  return `${s} ${label === key ? currency : label}`;
}

export function fmtMoneyMap(map: Record<string, string> | undefined, fallbackCurrency = "TJS"): string {
  if (!map || Object.keys(map).length === 0) return fmtMoney(0, fallbackCurrency);
  return Object.entries(map)
    .map(([cur, v]) => fmtMoney(v, cur))
    .join(" · ");
}

/** Whole days from now until `value` (negative when past). */
export function daysUntil(value: string | null | undefined): number | null {
  if (!value) return null;
  return Math.ceil((new Date(value).getTime() - Date.now()) / 86_400_000);
}

const PLURAL_LOCALE: Record<string, string> = { uz: "uz", tg: "tg", ru: "ru", en: "en" };

/** "3 days" in the current language, with the right plural form. */
export function plural(n: number, base: string): string {
  const rule = new Intl.PluralRules(PLURAL_LOCALE[currentLang()] ?? "en").select(n);
  const specific = `${base}.${rule}`;
  const text = t(specific);
  return (text === specific ? t(`${base}.other`) : text).replace("{n}", String(n));
}

export function daysLabel(value: string | null | undefined): string {
  const d = daysUntil(value);
  if (d === null) return "—";
  if (d > 0) return plural(d, "days.left");
  if (d === 0) return t("days.today");
  return plural(-d, "days.ago");
}

/** yyyy-mm-dd for <input type="date"> in local business time. */
export function toDateInput(value: string | null | undefined): string {
  if (!value) return "";
  return new Intl.DateTimeFormat("sv-SE", { timeZone: TZ }).format(new Date(value));
}

/** <input type="date"> value -> ISO at local noon (+05:00, Dushanbe / Tashkent). */
export function fromDateInput(value: string): string | null {
  return value ? `${value}T12:00:00+05:00` : null;
}

export const SUB_TONE: Record<string, string> = { trial: "info", active: "success", overdue: "danger", blocked: "muted" };
export const PAYMENT_TONE: Record<string, string> = { pending: "warning", confirmed: "success", cancelled: "muted" };
export const SUB_STATUSES = ["trial", "active", "overdue", "blocked"] as const;
export const PAYMENT_STATUSES = ["pending", "confirmed", "cancelled"] as const;
export const PROVIDER_KEYS = ["manual", "bitopay", "atmos"] as const;
export const SCOPE_KEYS = ["own", "team", "region", "all"] as const;
export const RECURRENCE_KEYS = ["none", "daily", "weekly", "monthly"] as const;

/** Label for a lead source; unknown custom sources are shown as typed. */
export function sourceLabel(source: string): string {
  const key = `source.${source}`;
  const label = t(key);
  return label === key ? source : label;
}

/** Human label for an audit action; unknown actions are shown as-is. */
export function auditLabel(action: string): string {
  const key = `audit.${action}`;
  const label = t(key);
  return label === key ? action : label;
}
