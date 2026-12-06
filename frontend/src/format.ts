import type { CustStatus, SubStatus } from "./types";

const TZ = "Asia/Tashkent";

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

export function fmtMoney(value: string | number | null | undefined, currency = "UZS"): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = typeof value === "string" ? Number(value) : value;
  const s = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 }).format(n);
  return currency === "UZS" ? `${s} so'm` : `${s} ${currency}`;
}

export function fmtMoneyMap(map: Record<string, string> | undefined): string {
  if (!map || Object.keys(map).length === 0) return fmtMoney(0);
  return Object.entries(map)
    .map(([cur, v]) => fmtMoney(v, cur))
    .join(" · ");
}

/** Whole days from now until `value` (negative when past). */
export function daysUntil(value: string | null | undefined): number | null {
  if (!value) return null;
  return Math.ceil((new Date(value).getTime() - Date.now()) / 86_400_000);
}

export function daysLabel(value: string | null | undefined): string {
  const d = daysUntil(value);
  if (d === null) return "—";
  if (d > 0) return `${d} kun qoldi`;
  if (d === 0) return "bugun";
  return `${-d} kun o'tdi`;
}

/** yyyy-mm-dd for <input type="date"> in Tashkent time. */
export function toDateInput(value: string | null | undefined): string {
  if (!value) return "";
  return new Intl.DateTimeFormat("sv-SE", { timeZone: TZ }).format(new Date(value));
}

/** <input type="date"> value -> ISO at local noon in Tashkent (+05:00). */
export function fromDateInput(value: string): string | null {
  return value ? `${value}T12:00:00+05:00` : null;
}

export const SUB_STATUS: Record<SubStatus, { label: string; tone: string }> = {
  trial: { label: "Sinov", tone: "info" },
  active: { label: "Faol", tone: "success" },
  overdue: { label: "Muddati o'tgan", tone: "danger" },
  blocked: { label: "Bloklangan", tone: "muted" },
};

export const CUST_STATUS: Record<CustStatus, string> = {
  new: "Yangi",
  active: "Faol",
  suspended: "To'xtatilgan",
  blocked: "Bloklangan",
};

export const PAYMENT_STATUS: Record<string, { label: string; tone: string }> = {
  pending: { label: "Kutilmoqda", tone: "warning" },
  confirmed: { label: "Tasdiqlangan", tone: "success" },
  cancelled: { label: "Bekor qilingan", tone: "muted" },
};

export const PROVIDERS: Record<string, string> = {
  manual: "Naqd / qo'lda",
  bitopay: "Bito Pay",
  atmos: "ATMOS",
};

export const SOURCES: Record<string, string> = {
  manual: "Qo'lda",
  call: "Qo'ng'iroq",
  instagram: "Instagram",
  telegram: "Telegram",
  import: "Import",
  website: "Sayt",
  referral: "Tavsiya",
};

export const SCOPES: Record<string, string> = {
  own: "O'ziniki",
  team: "Jamoasi",
  region: "Viloyati",
  all: "Hammasi",
};

export const RECURRENCE: Record<string, string> = {
  none: "Bir martalik",
  daily: "Har kuni",
  weekly: "Har hafta",
  monthly: "Har oy",
};

export const EVENT_LABELS: Record<string, string> = {
  created: "Lid yaratildi",
  updated: "Ma'lumot o'zgartirildi",
  stage_changed: "Bosqich o'zgardi",
  responsible_changed: "Mas'ul almashdi",
  note: "Izoh",
  converted: "Mijozga aylantirildi",
  archived: "Arxivlandi",
  task_created: "Vazifa qo'shildi",
  task_done: "Vazifa bajarildi",
};

export const AUDIT_ACTIONS: Record<string, string> = {
  "customer.create": "Ustanovka kiritildi",
  "customer.update": "Ma'lumot o'zgartirildi",
  "customer.billing": "Obuna muddati yangilandi",
  "customer.overdue": "Muddati o'tdi",
  "customer.block": "Bloklandi",
  "customer.unblock": "Blokdan chiqarildi",
  "customer.archive": "Arxivlandi",
  "customer.unarchive": "Arxivdan chiqarildi",
  "payment.create": "To'lov kiritildi",
  "payment.confirm": "To'lov tasdiqlandi",
  "payment.cancel": "To'lov bekor qilindi",
};
