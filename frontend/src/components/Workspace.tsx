"use client";
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, type Meta } from "@/lib/api";
import { useApi, useLocalStorage } from "@/lib/hooks";

interface WorkspaceState {
  ticker: string;
  setTicker: (t: string) => void;
  /** Tickers of the active watchlist. */
  watchlist: string[];
  setWatchlist: (w: string[]) => void;
  /** All named watchlists (server-side); null until loaded. */
  watchlists: Watchlist[] | null;
  activeWatchlistId: number | null;
  selectWatchlist: (id: number) => void;
  createWatchlist: (name: string) => Promise<void>;
  renameWatchlist: (id: number, name: string) => Promise<void>;
  deleteWatchlist: (id: number) => Promise<void>;
  watchlistError: string | null;
  /** Most recently opened companies, newest first. */
  recent: string[];
  meta: Meta | null;
  metaError: string | null;
  /** Poll interval for market data: set only with live prices while the US market is open. */
  refreshMs: number | null;
}

export interface Watchlist { id: number; name: string; tickers: string[] }

const Ctx = createContext<WorkspaceState | null>(null);

/** The "active company" flows across Research -> DCF -> Comps -> Assistant -> Reports. */
export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const [livePoll, setLivePoll] = useState(false);
  // Meta carries the market session, so in live mode it is re-read every minute.
  const { data: meta, error: metaError } = useApi<Meta>("/meta", { refreshMs: livePoll ? 60_000 : null });
  if (!!meta?.live_prices_available !== livePoll) setLivePoll(!!meta?.live_prices_available);
  const live = !!meta?.live_prices_available;
  const liveDefaults = meta?.universe.slice(0, 6).map((u) => u.ticker) ?? [];
  const [ticker, setTickerRaw] = useLocalStorage("cl.ticker", live ? meta?.example_live_ticker ?? "NVTK" : "NVTK");
  // Browser-only watchlist from before lists moved to the server: seeds the first server list ("Main").
  const [legacy] = useLocalStorage<string[]>("cl.watchlist", live ? liveDefaults : ["NVTK", "HLXS", "MRDV", "HVLN", "RDGW"]);
  const [lists, setLists] = useState<Watchlist[] | null>(null);
  const [listErr, setListErr] = useState<string | null>(null);
  const [activeId, setActiveId] = useLocalStorage<number | null>("cl.watchlist.active", null);
  const fetched = useRef(false);
  useEffect(() => {
    if (!meta || fetched.current) return;
    fetched.current = true;
    api.get<Watchlist[]>(`/watchlists?seed=${encodeURIComponent(legacy.join(","))}`).then(setLists).catch((e) => setListErr((e as Error).message));
  }, [meta, legacy]);
  const active = lists?.find((w) => w.id === activeId) ?? lists?.[0] ?? null;
  const watchlist = active ? active.tickers : legacy;
  const fail = (e: unknown) => setListErr((e as Error).message);
  // Edits show at once and are saved in the background; a failed save is reported, not silently dropped.
  const setWatchlist = useCallback((tickers: string[]) => {
    if (!active) return;
    setListErr(null);
    setLists((ls) => ls && ls.map((w) => (w.id === active.id ? { ...w, tickers } : w)));
    api.put<Watchlist>(`/watchlists/${active.id}`, { tickers }).catch(fail);
  }, [active]);
  const createWatchlist = async (name: string) => {
    setListErr(null);
    try { const w = await api.post<Watchlist>("/watchlists", { name, tickers: [] }); setLists((ls) => [...(ls ?? []), w]); setActiveId(w.id); } catch (e) { fail(e); }
  };
  const renameWatchlist = async (id: number, name: string) => {
    setListErr(null);
    try { const w = await api.put<Watchlist>(`/watchlists/${id}`, { name }); setLists((ls) => ls && ls.map((x) => (x.id === id ? w : x))); } catch (e) { fail(e); }
  };
  const deleteWatchlist = async (id: number) => {
    setListErr(null);
    try { await api.del(`/watchlists/${id}`); setLists((ls) => ls && ls.filter((x) => x.id !== id)); if (activeId === id) setActiveId(null); } catch (e) { fail(e); }
  };
  const [recent, setRecent] = useLocalStorage<string[]>("cl.recent", []);
  const refreshMs = live && meta?.market.open ? meta.quote_refresh_seconds * 1000 : null;
  const setTicker = (t: string) => {
    const u = t.toUpperCase();
    setTickerRaw(u);
    setRecent((r) => [u, ...r.filter((x) => x !== u)].slice(0, 8));
  };
  return (
    <Ctx.Provider value={{
      ticker, setTicker, watchlist, setWatchlist, watchlists: lists, activeWatchlistId: active?.id ?? null, selectWatchlist: setActiveId,
      createWatchlist, renameWatchlist, deleteWatchlist, watchlistError: listErr, recent: recent.length ? recent : [ticker], meta, metaError, refreshMs,
    }}>
      {children}
    </Ctx.Provider>
  );
}

export function useWorkspace() {
  const c = useContext(Ctx);
  if (!c) throw new Error("useWorkspace must be used inside WorkspaceProvider");
  return c;
}

/** `useApi` for market data: refreshes on the live quote interval while the market is open. */
export function useLiveApi<T>(path: string | null) {
  const { refreshMs } = useWorkspace();
  return useApi<T>(path, { refreshMs });
}
