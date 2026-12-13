import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, tokens } from "./api";
import { LANGS, useI18n, type Lang } from "./i18n";
import type { Me, Settings, User } from "./types";

export type TwoFA = { challenge: string; via: "telegram"; hint: string; expires_at: string };

type AuthState = {
  me: Me | null;
  ready: boolean;
  settings: Settings | null;
  users: User[];
  login: (login: string, password: string) => Promise<TwoFA | null>;
  loginGoogle: (credential: string) => Promise<TwoFA | null>;
  verifyCode: (challenge: string, code: string) => Promise<void>;
  logout: () => void;
  can: (permission: string) => boolean;
  userName: (id: number | null | undefined) => string;
  reloadSettings: () => Promise<void>;
  reloadUsers: () => Promise<void>;
  reloadMe: () => Promise<void>;
};

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [users, setUsers] = useState<User[]>([]);
  const { lang, setLang } = useI18n();

  const reloadSettings = useCallback(async () => {
    setSettings(await api.get<Settings>("/settings"));
  }, []);

  const reloadUsers = useCallback(async () => {
    try {
      const page = await api.get<{ items: User[] }>("/users", { limit: 500 });
      setUsers(page.items);
    } catch {
      setUsers([]);
    }
  }, []);

  const loadMe = useCallback(async (fromLogin = false) => {
    if (!tokens.access) {
      setMe(null);
      setReady(true);
      return;
    }
    try {
      const data = await api.get<Me>("/auth/me");
      const saved = data.user.language as Lang;
      if (!fromLogin && LANGS.some((l) => l.code === saved)) setLang(saved);
      setMe(data);
      if (data.security_warning === "link_telegram") return; // nothing else opens until Telegram is linked
      await Promise.all([reloadSettings(), data.permissions["users.view"] ? reloadUsers() : Promise.resolve()]);
    } catch {
      setMe(null);
    } finally {
      setReady(true);
    }
  }, [reloadSettings, reloadUsers, setLang]);

  // Keep the profile's language in step with the switcher.
  useEffect(() => {
    if (me && me.user.language !== lang) {
      api.patch("/auth/me", { language: lang }).catch(() => undefined);
      setMe({ ...me, user: { ...me.user, language: lang } });
    }
  }, [lang, me]);

  useEffect(() => {
    loadMe();
    const onLogout = () => setMe(null);
    const onRelink = () => { loadMe(true); };
    window.addEventListener("cora:logout", onLogout);
    window.addEventListener("cora:telegram-required", onRelink);
    return () => {
      window.removeEventListener("cora:logout", onLogout);
      window.removeEventListener("cora:telegram-required", onRelink);
    };
  }, [loadMe]);

  type LoginOut = { access_token: string | null; refresh_token: string | null; twofa: TwoFA | null };
  const login = useCallback(
    async (login: string, password: string) => {
      const t = await api.post<LoginOut>("/auth/login", { login, password });
      if (t.twofa || !t.access_token || !t.refresh_token) return t.twofa;
      tokens.set(t.access_token, t.refresh_token);
      await loadMe(true);
      return null;
    },
    [loadMe],
  );
  const loginGoogle = useCallback(
    async (credential: string) => {
      const t = await api.post<LoginOut>("/auth/google", { credential });
      if (t.twofa || !t.access_token || !t.refresh_token) return t.twofa;
      tokens.set(t.access_token, t.refresh_token);
      await loadMe(true);
      return null;
    },
    [loadMe],
  );
  const verifyCode = useCallback(
    async (challenge: string, code: string) => {
      const t = await api.post<LoginOut>("/auth/login/2fa", { challenge, code });
      tokens.set(t.access_token!, t.refresh_token!);
      await loadMe(true);
    },
    [loadMe],
  );

  const logout = useCallback(() => {
    const rt = tokens.refresh;
    if (rt) api.post("/auth/logout", { refresh_token: rt }).catch(() => undefined);
    tokens.clear();
    setMe(null);
  }, []);

  const value = useMemo<AuthState>(
    () => ({
      me,
      ready,
      settings,
      users,
      login,
      loginGoogle,
      verifyCode,
      logout,
      can: (p) => !!me && (me.user.is_superadmin || p in me.permissions),
      userName: (id) => {
        if (id == null) return "—";
        if (me && id === me.user.id) return me.user.full_name;
        return users.find((u) => u.id === id)?.full_name ?? `#${id}`;
      },
      reloadSettings,
      reloadUsers,
      reloadMe: () => loadMe(true),
    }),
    [me, ready, settings, users, login, loginGoogle, verifyCode, logout, reloadSettings, reloadUsers, loadMe],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
