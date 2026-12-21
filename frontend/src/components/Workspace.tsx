"use client";
import { createContext, useContext, useState } from "react";
import type { Meta } from "@/lib/api";
import { useApi, useLocalStorage } from "@/lib/hooks";

interface WorkspaceState {
  ticker: string;
  setTicker: (t: string) => void;
  watchlist: string[];
  setWatchlist: (w: string[]) => void;
  /** Most recently opened companies, newest first. */
  recent: string[];
  meta: Meta | null;
  metaError: string | null;
  /** Poll interval for market data: set only with live prices while the US market is open. */
  refreshMs: number | null;
}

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
  const [watchlist, setWatchlist] = useLocalStorage<string[]>("cl.watchlist", live ? liveDefaults : ["NVTK", "HLXS", "MRDV", "HVLN", "RDGW"]);
  const [recent, setRecent] = useLocalStorage<string[]>("cl.recent", []);
  const refreshMs = live && meta?.market.open ? meta.quote_refresh_seconds * 1000 : null;
  const setTicker = (t: string) => {
    const u = t.toUpperCase();
    setTickerRaw(u);
    setRecent((r) => [u, ...r.filter((x) => x !== u)].slice(0, 8));
  };
  return (
    <Ctx.Provider value={{ ticker, setTicker, watchlist, setWatchlist, recent: recent.length ? recent : [ticker], meta, metaError, refreshMs }}>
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
