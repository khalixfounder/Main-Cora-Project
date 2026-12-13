import { t } from "./i18n";

// Backend origin (e.g. https://main-cora-project.onrender.com). Empty = same origin, via the /api proxy.
export const API_ORIGIN = (import.meta.env.VITE_API_URL || "").replace(/\/+$/, "");
const BASE = `${API_ORIGIN}/api/v1`;
const ACCESS = "cora.access";
const REFRESH = "cora.refresh";

function message(code: string, fallback: string, details?: any): string {
  const key = `err.${code}`;
  const vars: Record<string, string | number> = {};
  if (details && typeof details === "object" && !Array.isArray(details)) {
    for (const [k, v] of Object.entries(details)) if (typeof v === "string" || typeof v === "number") vars[k] = v;
    if (Array.isArray(details.fields)) vars.fields = details.fields.map((f: string) => { const k = `ch.f.${f}`; const v = t(k); return v === k ? f : v; }).join(", ");
    if (typeof details.retry_after === "number") vars.minutes = Math.max(1, Math.ceil(details.retry_after / 60));
  }
  const text = t(key, vars);
  return text === key ? fallback : text;
}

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
  if (err) return new ApiError(status, err.code, message(err.code, err.message, err.details), err.details);
  if (status === 422 && Array.isArray(body?.detail)) {
    const first = body.detail[0];
    const field = first?.loc?.slice(1).join(".");
    return new ApiError(status, "validation", t("err.validation", { field: field ?? "" }), body.detail);
  }
  return new ApiError(status, "http_error", t("err.http", { status }));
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

/** Asks the person for their own password (a modal in the app); null when they give up. */
type PasswordAsk = (wrong: boolean) => Promise<string | null>;
let askPassword: PasswordAsk | null = null;
export function setPasswordPrompt(fn: PasswordAsk | null) { askPassword = fn; }

function b64(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let bin = "";
  bytes.forEach((b) => { bin += String.fromCharCode(b); });
  return btoa(bin);
}

async function raw(method: string, path: string, body?: unknown, retry = true, password?: string): Promise<Response> {
  const headers: Record<string, string> = {};
  if (password !== undefined) headers["X-Confirm-Password"] = `b64:${b64(password)}`;
  const form = body instanceof FormData;
  if (body !== undefined && !form) headers["Content-Type"] = "application/json";
  if (tokens.access) headers.Authorization = `Bearer ${tokens.access}`;
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : form ? (body as FormData) : JSON.stringify(body),
  });
  if (res.status === 401 && retry && !path.startsWith("/auth/login") && !path.startsWith("/auth/google")) {
    if (await tryRefresh()) return raw(method, path, body, false, password);
    tokens.clear();
    window.dispatchEvent(new Event("cora:logout"));
  }
  return res;
}

// One save can be several calls (Settings saves each value): the password typed once covers the next minute.
let grace: { pw: string; until: number } | null = null;
const GRACE_MS = 60_000;

export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res = await raw(method, path, body);
  let data: any = res.status === 204 ? null : await res.json().catch(() => null);
  // Money and settings: the owner's own password; ask, and try again until right or given up.
  while (res.status === 428 && askPassword && (data?.error?.code === "password_required" || data?.error?.code === "bad_password")) {
    let pw: string | null = null;
    if (data.error.code === "password_required" && grace && grace.until > Date.now()) pw = grace.pw;
    else {
      grace = null;
      pw = await askPassword(data.error.code === "bad_password");
    }
    if (pw === null) throw new ApiError(428, "password_cancelled", t("pw.cancelled"));
    res = await raw(method, path, body, true, pw);
    data = res.status === 204 ? null : await res.json().catch(() => null);
    if (res.ok) grace = { pw, until: Date.now() + GRACE_MS };
  }
  // A staff member's change waits for the owner: say so once, the caller sees a quiet error.
  if (res.status === 409 && data?.error?.code === "approval_pending") {
    window.dispatchEvent(new CustomEvent("cora:approval-sent", { detail: data.error.details }));
    throw new ApiError(409, "approval_pending", t("apr.sentShort"), data.error.details);
  }
  if (res.status === 204) return undefined as T;
  if (res.status === 403 && data?.error?.code === "telegram_required") window.dispatchEvent(new Event("cora:telegram-required"));
  if (!res.ok) throw toError(res.status, data);
  return data as T;
}

export const api = {
  get: <T,>(path: string, params?: Query) => request<T>("GET", path + qs(params)),
  post: <T,>(path: string, body: unknown = {}) => request<T>("POST", path, body),
  patch: <T,>(path: string, body: unknown) => request<T>("PATCH", path, body),
  put: <T,>(path: string, body: unknown) => request<T>("PUT", path, body),
  del: <T,>(path: string) => request<T>("DELETE", path),
  /** multipart/form-data (file uploads). */
  upload: <T,>(path: string, form: FormData) => request<T>("POST", path, form),
  /** multipart/form-data, replacing what is there (a profile photo). */
  putForm: <T,>(path: string, form: FormData) => request<T>("PUT", path, form),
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
