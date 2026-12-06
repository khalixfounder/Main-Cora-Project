const BASE = "/api/v1";
const ACCESS = "cora.access";
const REFRESH = "cora.refresh";

const MESSAGES: Record<string, string> = {
  invalid_credentials: "Login yoki parol noto'g'ri",
  user_inactive: "Foydalanuvchi faol emas",
  token_expired: "Sessiya tugadi, qayta kiring",
  invalid_token: "Sessiya tugadi, qayta kiring",
  not_authenticated: "Tizimga kiring",
  permission_denied: "Bu amal uchun huquqingiz yo'q",
  not_found: "Topilmadi",
  customer_not_found: "Mijoz topilmadi",
  lead_not_found: "Lid topilmadi",
  user_exists: "Bu email yoki telefon band",
  role_exists: "Bu kodli rol mavjud",
  role_in_use: "Rol xodimlarga biriktirilgan",
  payment_not_pending: "To'lov kutilayotgan holatda emas",
  payment_cancelled: "To'lov allaqachon bekor qilingan",
  payment_has_later_periods: "Avval keyingi to'lovlarni bekor qiling",
  lead_converted: "Lid allaqachon mijozga aylantirilgan",
  stage_in_use: "Bosqichda lidlar bor, avval ularni ko'chiring",
  no_open_stage: "Voronkada kamida bitta ochiq bosqich bo'lishi kerak",
  attached_required: "Mijozga mas'ul xodim biriktirilishi shart",
  invalid_setting: "Qiymat noto'g'ri",
  self_deactivate: "O'zingizni o'chira olmaysiz",
  invalid_user: "Xodim topilmadi yoki faol emas",
};

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details?: unknown,
  ) {
    super(message);
  }
}

export const tokens = {
  get access() {
    return localStorage.getItem(ACCESS);
  },
  set(access: string, refresh: string) {
    localStorage.setItem(ACCESS, access);
    localStorage.setItem(REFRESH, refresh);
  },
  clear() {
    localStorage.removeItem(ACCESS);
    localStorage.removeItem(REFRESH);
  },
  get refresh() {
    return localStorage.getItem(REFRESH);
  },
};

let refreshing: Promise<boolean> | null = null;

async function tryRefresh(): Promise<boolean> {
  const rt = tokens.refresh;
  if (!rt) return false;
  refreshing ??= fetch(`${BASE}/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: rt }),
  })
    .then(async (r) => {
      if (!r.ok) return false;
      const data = await r.json();
      tokens.set(data.access_token, data.refresh_token);
      return true;
    })
    .catch(() => false)
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

function toError(status: number, body: any): ApiError {
  const err = body?.error;
  if (err) return new ApiError(status, err.code, MESSAGES[err.code] ?? err.message, err.details);
  if (status === 422 && Array.isArray(body?.detail)) {
    const first = body.detail[0];
    const field = first?.loc?.slice(1).join(".");
    return new ApiError(status, "validation", `Maydon noto'g'ri: ${field ?? ""} (${first?.msg ?? ""})`, body.detail);
  }
  return new ApiError(status, "http_error", `Xatolik (${status})`);
}

export type Query = Record<string, string | number | boolean | null | undefined>;

export function qs(params?: Query): string {
  if (!params) return "";
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : "";
}

async function raw(method: string, path: string, body?: unknown, retry = true): Promise<Response> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (tokens.access) headers.Authorization = `Bearer ${tokens.access}`;
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 401 && retry && !path.startsWith("/auth/login")) {
    if (await tryRefresh()) return raw(method, path, body, false);
    tokens.clear();
    window.dispatchEvent(new Event("cora:logout"));
  }
  return res;
}

export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await raw(method, path, body);
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) throw toError(res.status, data);
  return data as T;
}

export const api = {
  get: <T,>(path: string, params?: Query) => request<T>("GET", path + qs(params)),
  post: <T,>(path: string, body: unknown = {}) => request<T>("POST", path, body),
  patch: <T,>(path: string, body: unknown) => request<T>("PATCH", path, body),
  put: <T,>(path: string, body: unknown) => request<T>("PUT", path, body),
  del: <T,>(path: string) => request<T>("DELETE", path),
  /** Download a file (CSV export) with the auth header. */
  async download(path: string, filename: string, params?: Query) {
    const res = await raw("GET", path + qs(params));
    if (!res.ok) throw toError(res.status, await res.json().catch(() => null));
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  },
};
