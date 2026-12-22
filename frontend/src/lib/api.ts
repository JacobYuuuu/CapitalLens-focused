/** Thin typed client for the CapitalLens FastAPI backend (proxied at /api by Next). */
export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/**
 * When the server runs with accounts or the public demo, personal endpoints answer 401 "session_required" until
 * the browser has a session. The first such answer creates one (a private guest workspace) and the request is
 * retried once. Concurrent first requests share one session request, so only one workspace is created.
 */
let pendingSession: Promise<boolean> | null = null;
export function ensureSession(): Promise<boolean> {
  pendingSession ??= fetch("/api/session", { credentials: "same-origin" })
    .then((r) => r.ok)
    .catch(() => false)
    .finally(() => { setTimeout(() => { pendingSession = null; }, 0); });
  return pendingSession;
}

async function needsSession(res: Response): Promise<boolean> {
  if (res.status !== 401) return false;
  try { return (await res.clone().json()).detail === "session_required"; } catch { return false; }
}

async function send(path: string, init?: RequestInit): Promise<Response> {
  const go = () => fetch(`/api${path}`, {
    ...init,
    credentials: "same-origin",
    headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
  });
  let res: Response;
  try {
    res = await go();
    if (await needsSession(res) && await ensureSession()) res = await go();
  } catch {
    throw new ApiError(0, "Cannot reach the CapitalLens API. On the free public demo the server sleeps when idle and takes up to a minute to wake: try again shortly. Running locally, check that the backend is up.");
  }
  return res;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await send(path, init);
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = body.detail.map((d: { msg: string; loc?: string[] }) => `${d.loc?.slice(1).join(".")}: ${d.msg}`).join("; ");
    } catch {}
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

/**
 * GETs used by components (useApi) share one request per path: while it is in flight, and for two seconds after,
 * so widgets that mount a moment apart (the alert bell and the alerts widget) do not each hit the server. Any
 * write clears the window, so data read after an edit is always fresh.
 */
const SHARE_MS = 2000;
const shared = new Map<string, { p: Promise<unknown>; at: number | null }>();
export function sharedGet<T>(path: string): Promise<T> {
  const hit = shared.get(path);
  if (hit && (hit.at === null || Date.now() - hit.at < SHARE_MS)) return hit.p as Promise<T>;
  const entry: { p: Promise<unknown>; at: number | null } = { p: Promise.resolve(), at: null };
  entry.p = request<T>(path).then(
    (v) => { entry.at = Date.now(); return v; },
    (e) => { shared.delete(path); throw e; });     // a failure is not shared: the next caller retries
  shared.set(path, entry);
  return entry.p as Promise<T>;
}
const write = <T>(path: string, init: RequestInit) => { shared.clear(); return request<T>(path, init); };

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body: unknown) => write<T>(path, { method: "POST", body: JSON.stringify(body) }),
  put: <T>(path: string, body: unknown) => write<T>(path, { method: "PUT", body: JSON.stringify(body) }),
  patch: <T>(path: string, body: unknown) => write<T>(path, { method: "PATCH", body: JSON.stringify(body) }),
  del: (path: string) => write<void>(path, { method: "DELETE" }),
  async download(path: string, body: unknown, fallbackName: string) {
    const res = await send(path, { method: "POST", body: JSON.stringify(body) });
    if (!res.ok) {
      let detail = `Export failed (${res.status})`;
      try { detail = (await res.json()).detail ?? detail; } catch {}
      throw new ApiError(res.status, detail);
    }
    const blob = await res.blob();
    const name = /filename="([^"]+)"/.exec(res.headers.get("content-disposition") ?? "")?.[1] ?? fallbackName;
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = name; a.click();
    URL.revokeObjectURL(url);
  },
};

// ------------------------------------------------------------------ shared types
export type Num = number | null;
export interface Source { name: string; kind: "demo" | "live" | "model"; retrieved_at?: string; quote_time?: string; url?: string; note?: string; filings?: { accession: string; form: string; filed: string }[]; tags_used?: Record<string, string>; derived?: string[] }
export interface MarketSession { open: boolean; now_et: string; timezone: string; session: string }
export interface Meta { demo_as_of: string; live_data_enabled: boolean; live_prices_available: boolean; price_provider?: string | null; sec_user_agent_set: boolean; quote_refresh_seconds: number; market: MarketSession; example_live_ticker: string | null; sessions_enabled?: boolean; accounts_enabled?: boolean; public_demo?: boolean; llm_configured: boolean; llm_model: string | null; risk_free_rate: number; equity_risk_premium: number; universe: { ticker: string; name: string; sector: string; industry: string; is_demo: boolean }[]; example_ticker: string }
export interface Quote { ticker: string; price: number; previous_close: number; change: number; change_pct: number; as_of: string; high_52w: number; low_52w: number; avg_volume_3m: number; return_1m: Num; return_1y: Num; return_ytd: Num; is_demo: boolean; source: Source; quote_time?: string | null; name?: string; sparkline?: number[] }
export interface Bar { date: string; open: number; high: number; low: number; close: number; volume: number; sma50: Num; sma200: Num }
export interface Financials { ticker: string; units: string; fiscal_years: number[]; period_ends: string[]; income_statement: Record<string, Num[]>; balance_sheet: Record<string, Num[]>; cash_flow: Record<string, Num[]>; shares_outstanding: number; source: Source; is_demo: boolean }
export interface Profile { ticker: string; name: string; sector: string; industry: string; description: string; exchange: string; default_peers: string[]; is_demo: boolean; ipo_date?: string | null }
export interface Valuation { price: number; market_cap: number; enterprise_value: number; total_debt: number; cash: number; pe: Num; ev_ebitda: Num; ev_revenue: Num; ps: Num; pb: Num; fcf_yield: Num; earnings_yield: Num; ebitda: number }
export type Ratios = Record<string, Num[]> & { cagr: Record<string, Num> };
export interface Research { profile: Profile; quote: Quote; financials: Financials; ratios: Ratios; valuation: Valuation }
export interface Snapshot { ticker: string; name: string; sector: string; price: number; change_pct: number; return_ytd: Num; market_cap: number; enterprise_value: number; pe: Num; ev_ebitda: Num; ps: Num; pb: Num; revenue_growth: Num; operating_margin: Num; is_demo: boolean }
export interface Holding { ticker: string; shares: number; purchase_price: number; purchase_date: string }
export interface SavedPortfolio { id: number; name: string; benchmark: string; holdings: Holding[]; updated_at: string | null }

export interface SessionUser { id: number; email: string | null; guest: boolean; created_at: string }
export interface SessionInfo { sessions: boolean; accounts: boolean; public_demo: boolean; guest_ttl_days: number; user: SessionUser | null }
