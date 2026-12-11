"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, ApiError, DEMO_STATIC, tokenStore } from "./api";
import type { LoginResponse, SystemInfo, User } from "./types";

interface AuthCtx { user: User | null; ready: boolean; info: SystemInfo | null; login: (email: string, password: string) => Promise<void>; logout: () => void; can: (perm: string) => boolean }
const Ctx = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [info, setInfo] = useState<SystemInfo | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let alive = true;
    (async () => {
      try { const i = await api.get<SystemInfo>("/system/info"); if (alive) setInfo(i); } catch { /* API down: login page shows the error */ }
      if (DEMO_STATIC || tokenStore.get()) {
        try { const me = await api.get<User>("/auth/me"); if (alive) setUser(me); } catch (e) { if (e instanceof ApiError && e.status === 401) tokenStore.clear(); }
      }
      if (alive) setReady(true);
    })();
    const onUnauthorized = () => { tokenStore.clear(); setUser(null); };
    window.addEventListener("oncointerpret:unauthorized", onUnauthorized);
    return () => { alive = false; window.removeEventListener("oncointerpret:unauthorized", onUnauthorized); };
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const r = await api.post<LoginResponse>("/auth/login", { email, password });
    tokenStore.set(r.access_token);
    setUser(r.user);
  }, []);
  const logout = useCallback(() => { tokenStore.clear(); setUser(null); }, []);
  const can = useCallback((p: string) => !!user && (user.permissions.includes(p) || user.permissions.includes("*")), [user]);
  const value = useMemo(() => ({ user, ready, info, login, logout, can }), [user, ready, info, login, logout, can]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthCtx {
  const c = useContext(Ctx);
  if (!c) throw new Error("useAuth must be used inside <AuthProvider>");
  return c;
}
