import { findRegion } from "./regions";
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

export const CURRENCIES = ["TJS", "UZS", "USD"] as const;

export function fmtMoney(value: string | number | null | undefined, currency = "TJS"): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = typeof value === "string" ? Number(value) : value;
  const s = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 }).format(n);
  if (currency === "USD") return `$${s}`;
  const key = `cur.${currency}`;
  const label = t(key);
  return `${s} ${label === key ? currency : label}`;
}

/** Tariff price in `currency` (per-currency price, else the base price when it is that currency). */
export function priceIn(
  tariff: { price: string; currency: string; prices?: Record<string, string> } | null | undefined,
  currency: string,
): number | null {
  if (!tariff) return null;
  const own = tariff.prices?.[currency];
  if (own !== undefined && own !== null && own !== "") return Number(own) > 0 ? Number(own) : null;
  return tariff.currency === currency && Number(tariff.price) > 0 ? Number(tariff.price) : null;
}

/** Sum amounts per currency: [{amount, currency}] -> "1 200 somoni · $85". */
export function sumByCurrency(rows: { amount: string | number | null | undefined; currency: string | null | undefined }[]): string {
  const totals: Record<string, number> = {};
  for (const r of rows) {
    if (r.amount === null || r.amount === undefined || r.amount === "" || !r.currency) continue;
    totals[r.currency] = (totals[r.currency] ?? 0) + Number(r.amount);
  }
  const keys = Object.keys(totals);
  return keys.length ? keys.map((c) => fmtMoney(totals[c], c)).join(" · ") : fmtMoney(0);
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
export const GATEWAY_KEYS: string[] = ["payme", "click", "uzum"];
export const PROVIDER_KEYS = ["manual", "card", "payme", "click", "uzum", "bitopay", "atmos"] as const;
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

/* Names seeded on first start are stored in Russian; show them in the chosen language.
   A name someone typed (or renamed) is shown as it is. */
const STAGE_KEYS: Record<string, string> = {
  "Новый лид": "new", "Связались": "contacted", "Демо / встреча": "demo",
  "КП отправлено": "proposal", "Продано": "won", "Отказ": "lost",
};

export function stageLabel(name: string): string {
  const key = STAGE_KEYS[name.trim()];
  return key ? t(`stage.${key}`) : name;
}

export function pipelineLabel(name: string): string {
  return name.trim() === "Продажи" ? t("pipeline.sales") : name;
}

export function tariffLabel(name: string, months: number): string {
  return /^\d+\s*мес\.?$/.test(name.trim()) ? plural(months, "months.n") : name;
}

/** Names the seeded roles were created with; while unchanged they follow the chosen language. */
const SEEDED_ROLE_NAMES: Record<string, string> = {
  admin: "Admin", manager: "Руководитель", sales: "Менеджер продаж", call_operator: "Колл-оператор",
  support: "Поддержка", finance: "Финансист / кассир", viewer: "Наблюдатель",
};

export function roleName(r: { code: string; name: string }): string {
  if (SEEDED_ROLE_NAMES[r.code] === r.name) {
    const key = `role.${r.code}`;
    const v = t(key);
    if (v !== key) return v;
  }
  return r.name;
}

/** Region names are stored as entered in settings (often in Russian); show the known ones in the chosen language.
 * The stored value never changes, so filters and reports keep matching. */
/** A product (what was installed, what a lead wants) in the chosen language; names set in settings stay as typed. */
export function productLabel(p: string | null | undefined): string {
  if (!p) return "—";
  const k = `product.${p.trim().toLowerCase()}`;
  const v = t(k);
  return v === k ? p : v;
}

export function regionLabel(r: string | null | undefined): string {
  if (!r) return "—";
  const found = findRegion(r);
  if (!found) return r;
  const [ru, uz, tg, en] = found.row;
  return ({ uz, tg, ru, en } as Record<string, string>)[currentLang()] ?? ru;
}

// Browsers rarely ship Uzbek and Tajik month and day names, so those two are spelled out here.
const OWN_NAMES: Record<string, { long: string[]; short: string[]; days: string[] }> = {
  uz: {
    long: ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"],
    short: ["Yan", "Fev", "Mar", "Apr", "May", "Iyn", "Iyl", "Avg", "Sen", "Okt", "Noy", "Dek"],
    days: ["yak", "dush", "sesh", "chor", "pay", "jum", "shan"],
  },
  tg: {
    long: ["январ", "феврал", "март", "апрел", "май", "июн", "июл", "август", "сентябр", "октябр", "ноябр", "декабр"],
    short: ["Янв", "Фев", "Мар", "Апр", "Май", "Июн", "Июл", "Авг", "Сен", "Окт", "Ноя", "Дек"],
    days: ["якш", "душ", "сеш", "чор", "пан", "ҷум", "шан"],
  },
};
const INTL_LOCALE: Record<string, string> = { ru: "ru", en: "en" };

/** "2026-12" → "Dek" (short) or "dekabr 2026" (long), in the interface language. */
export function monthLabel(ym: string, lang: string, form: "short" | "long" = "short"): string {
  const [y, m] = ym.split("-").map(Number);
  const own = OWN_NAMES[lang];
  if (own) return form === "short" ? own.short[m - 1] : `${own.long[m - 1]} ${y}`;
  const d = new Date(y, m - 1, 15, 12);
  const s = new Intl.DateTimeFormat(INTL_LOCALE[lang] ?? "ru", form === "short" ? { month: "short" } : { month: "long", year: "numeric" }).format(d);
  return form === "short" ? s.replace(".", "") : s;
}

/** "2026-12-09" → "9 dekabr, chor". */
export function dayLabel(ymd: string, lang: string): string {
  const d = new Date(`${ymd}T12:00:00`);
  const own = OWN_NAMES[lang];
  if (own) return `${d.getDate()} ${own.long[d.getMonth()]}, ${own.days[d.getDay()]}`;
  return new Intl.DateTimeFormat(INTL_LOCALE[lang] ?? "ru", { day: "numeric", month: "long", weekday: "short" }).format(d);
}
