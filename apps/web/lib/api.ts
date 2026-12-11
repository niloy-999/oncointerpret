import type { Page } from "./types";

export const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1").replace(/\/$/, "");
export const DEMO_STATIC = process.env.NEXT_PUBLIC_DEMO_MODE === "static";
const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH ?? "";
const TOKEN_KEY = "oncointerpret.token";

export const tokenStore = {
  get(): string | null { try { return typeof window === "undefined" ? null : window.sessionStorage.getItem(TOKEN_KEY); } catch { return null; } },
  set(t: string): void { try { window.sessionStorage.setItem(TOKEN_KEY, t); } catch { /* storage unavailable */ } },
  clear(): void { try { window.sessionStorage.removeItem(TOKEN_KEY); } catch { /* ignore */ } },
};

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public requestId?: string, public details?: unknown) {
    super(message);
    this.name = "ApiError";
  }
}

export type Params = Record<string, string | number | boolean | null | undefined>;

export function toQuery(params?: Params): string {
  if (!params) return "";
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") u.set(k, String(v));
  const s = u.toString();
  return s ? `?${s}` : "";
}

/** Normalises FastAPI/our error envelope `{error:{code,message,request_id}}` and validation errors into ApiError. */
export function parseError(status: number, body: any): ApiError {
  const e = body?.error;
  if (e) return new ApiError(status, e.code ?? "ERROR", e.message ?? "Request failed", e.request_id, e.details);
  if (Array.isArray(body?.detail)) return new ApiError(status, "VALIDATION_ERROR", body.detail.map((d: any) => d.msg).join("; "), undefined, body.detail);
  if (typeof body?.detail === "string") return new ApiError(status, "ERROR", body.detail);
  return new ApiError(status, "HTTP_" + status, status === 0 ? "Cannot reach the API. Is the backend running?" : `Request failed (${status})`);
}

/** Client-side list handling used ONLY by the static demo transport (the real API does this server-side). */
export function applyListQuery<T extends Record<string, any>>(items: T[], params: Params = {}): Page<T> {
  const { q, sort, order, page = 1, page_size = 25, ...rest } = params;
  let rows = items.slice();
  if (q) {
    const needle = String(q).toLowerCase();
    rows = rows.filter((r) => JSON.stringify(Object.values(r).filter((v) => typeof v !== "object")).toLowerCase().includes(needle));
  }
  for (const [k, v] of Object.entries(rest)) {
    if (v === undefined || v === null || v === "") continue;
    if (items.length && !(k in items[0])) continue;
    rows = rows.filter((r) => String(r[k]) === String(v));
  }
  if (sort) {
    const dir = order === "desc" ? -1 : 1;
    rows.sort((a, b) => {
      const x = a[String(sort)], y = b[String(sort)];
      if (x === y) return 0;
      if (x === null || x === undefined) return 1;
      if (y === null || y === undefined) return -1;
      return (x < y ? -1 : 1) * dir;
    });
  }
  const p = Math.max(1, Number(page)), ps = Math.max(1, Number(page_size));
  return { items: rows.slice((p - 1) * ps, p * ps), total: rows.length, page: p, page_size: ps };
}

async function staticGet<T>(path: string, params?: Params, signal?: AbortSignal): Promise<T> {
  const res = await fetch(`${BASE_PATH}/demo-data${path}.json`, { signal });
  if (!res.ok) throw new ApiError(res.status, "DEMO_NOT_FOUND", "This view is not part of the static demo data.");
  const data = await res.json();
  if (path === "/search" && params?.q) {
    const q = String(params.q).toLowerCase();
    return { genes: data.genes.filter((g: any) => g.gene.toLowerCase().includes(q)), variants: data.variants.filter((v: any) => JSON.stringify([v.gene_symbol, v.hgvs_c, v.hgvs_p, v.case_code]).toLowerCase().includes(q)),
             cases: data.cases.filter((c: any) => JSON.stringify([c.case_code, c.tumor_type]).toLowerCase().includes(q)) } as unknown as T;
  }
  return data && Array.isArray(data.items) && "total" in data && params ? (applyListQuery(data.items, params) as unknown as T) : (data as T);
}

async function request<T>(method: string, path: string, opts: { params?: Params; body?: unknown; form?: FormData; signal?: AbortSignal } = {}): Promise<T> {
  if (DEMO_STATIC) {
    if (method !== "GET") throw new ApiError(403, "DEMO_READ_ONLY", "Static demo mode is read-only. Start the API (docker compose up) to create or change data.");
    return staticGet<T>(path, opts.params, opts.signal);
  }
  const headers: Record<string, string> = { Accept: "application/json" };
  const tok = tokenStore.get();
  if (tok) headers.Authorization = `Bearer ${tok}`;
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(opts.body); }
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}${toQuery(opts.params)}`, { method, headers, body, signal: opts.signal });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw parseError(0, null);
  }
  if (res.status === 204) return undefined as T;
  let json: any = null;
  try { json = await res.json(); } catch { /* non-JSON */ }
  if (!res.ok) {
    if (res.status === 401 && typeof window !== "undefined") window.dispatchEvent(new Event("oncointerpret:unauthorized"));
    throw parseError(res.status, json);
  }
  return json as T;
}

export const api = {
  get: <T,>(path: string, params?: Params, signal?: AbortSignal) => request<T>("GET", path, { params, signal }),
  post: <T,>(path: string, body?: unknown) => request<T>("POST", path, { body }),
  patch: <T,>(path: string, body?: unknown) => request<T>("PATCH", path, { body }),
  upload: <T,>(path: string, form: FormData) => request<T>("POST", path, { form }),
  async text(path: string): Promise<string> {
    if (DEMO_STATIC) throw new ApiError(403, "DEMO_READ_ONLY", "Report preview is not available in static demo mode.");
    const tok = tokenStore.get();
    const res = await fetch(`${API_BASE}${path}`, { headers: tok ? { Authorization: `Bearer ${tok}` } : {} });
    if (!res.ok) throw parseError(res.status, await res.json().catch(() => null));
    return res.text();
  },
  async download(path: string, filename: string): Promise<void> {
    if (DEMO_STATIC) throw new ApiError(403, "DEMO_READ_ONLY", "Downloads are not available in static demo mode.");
    const tok = tokenStore.get();
    const res = await fetch(`${API_BASE}${path}`, { headers: tok ? { Authorization: `Bearer ${tok}` } : {} });
    if (!res.ok) throw parseError(res.status, await res.json().catch(() => null));
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  },
};
