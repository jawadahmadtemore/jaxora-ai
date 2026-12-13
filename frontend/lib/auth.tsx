"use client";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, clearTokens, getRefreshToken, setSessionLostHandler, storeTokens } from "./api";
import type { Language, Tokens, User } from "./types";
import { useI18n } from "./i18n";

interface AuthCtx {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<User>;
  register: (email: string, password: string, displayName: string,
             language: Language) => Promise<User>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}
const Ctx = createContext<AuthCtx>({
  user: null, loading: true,
  login: async () => { throw new Error("not ready"); },
  register: async () => { throw new Error("not ready"); },
  logout: async () => {}, refreshUser: async () => {},
});
export const useAuth = () => useContext(Ctx);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const { setLang } = useI18n();

  useEffect(() => {
    setSessionLostHandler(() => setUser(null));
    (async () => {
      if (getRefreshToken()) {
        try {
          // api() has no access token yet: force one refresh round-trip by
          // calling /auth/me — the 401 handler refreshes and retries.
          const me = await api<User>("/auth/me");
          setUser(me);
          if (me.language) setLang(me.language);
        } catch { clearTokens(); }
      }
      setLoading(false);
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const tokens = await api<Tokens>("/auth/login", {
      method: "POST", body: { email, password }, auth: false,
    });
    storeTokens(tokens);
    setUser(tokens.user);
    if (tokens.user.language) setLang(tokens.user.language);
    return tokens.user;
  }, [setLang]);

  const register = useCallback(async (
    email: string, password: string, displayName: string, language: Language,
  ) => {
    const tokens = await api<Tokens>("/auth/register", {
      method: "POST", auth: false,
      body: { email, password, display_name: displayName || null, language },
    });
    storeTokens(tokens);
    setUser(tokens.user);
    return tokens.user;
  }, []);

  const logout = useCallback(async () => {
    const refresh = getRefreshToken();
    try {
      if (refresh)
        await api("/auth/logout", { method: "POST", body: { refresh_token: refresh } });
    } catch { /* local logout regardless */ }
    clearTokens();
    setUser(null);
  }, []);

  const refreshUser = useCallback(async () => {
    const me = await api<User>("/auth/me");
    setUser(me);
  }, []);

  return (
    <Ctx.Provider value={{ user, loading, login, register, logout, refreshUser }}>
      {children}
    </Ctx.Provider>
  );
}
