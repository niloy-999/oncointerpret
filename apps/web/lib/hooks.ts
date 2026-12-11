"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, type Params } from "./api";

export interface ApiState<T> { data: T | null; error: ApiError | null; loading: boolean; reload: () => void }

/** GET hook: keeps previous data while refetching (no table flash); aborts stale requests. Pass path=null to skip. */
export function useApi<T>(path: string | null, params?: Params): ApiState<T> {
  const key = path ? `${path}?${JSON.stringify(params ?? {})}` : null;
  const [state, setState] = useState<{ data: T | null; error: ApiError | null; loading: boolean }>({ data: null, error: null, loading: !!path });
  const [tick, setTick] = useState(0);
  const paramsRef = useRef(params);
  paramsRef.current = params;
  useEffect(() => {
    if (!path) { setState({ data: null, error: null, loading: false }); return; }
    const ctl = new AbortController();
    setState((s) => ({ ...s, loading: true, error: null }));
    api.get<T>(path, paramsRef.current, ctl.signal)
      .then((data) => setState({ data, error: null, loading: false }))
      .catch((e) => { if ((e as Error).name !== "AbortError") setState((s) => ({ data: s.data, error: e instanceof ApiError ? e : new ApiError(0, "ERROR", String(e)), loading: false })); });
    return () => ctl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, tick]);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { ...state, reload };
}

export function useDebounced<T>(value: T, ms = 300): T {
  const [v, setV] = useState(value);
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t); }, [value, ms]);
  return v;
}

export function useTheme(): [string, (t: string) => void] {
  const [theme, setTheme] = useState("dark");
  useEffect(() => {
    let saved: string | null = null;
    try { saved = window.localStorage.getItem("oncointerpret.theme"); } catch { /* ignore */ }
    if (saved === "light" || saved === "dark") setTheme(saved);
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { window.localStorage.setItem("oncointerpret.theme", theme); } catch { /* ignore */ }
  }, [theme]);
  return [theme, setTheme];
}
