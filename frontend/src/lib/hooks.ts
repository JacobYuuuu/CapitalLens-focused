"use client";
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { api, ApiError, sharedGet } from "./api";

export { sharedGet };

interface Result<T> { key: string | null; path?: string | null; data: T | null; error: string | null }

/** Fetch a GET endpoint; refetches when `path` changes. `null` path = skip.
 * `loading` is true only until the first response for the current path arrives; later reloads
 * (manual, or every `refreshMs` while the tab is visible) swap the data in place without a
 * loading state, and a failed refresh keeps the last good data. No state is set synchronously
 * inside an effect. */
export function useApi<T>(path: string | null, opts?: { refreshMs?: number | null }) {
  const refreshMs = opts?.refreshMs ?? null;
  const [nonce, setNonce] = useState(0);
  const [res, setRes] = useState<Result<T>>({ key: null, data: null, error: null });
  const key = path === null ? null : `${nonce}|${path}`;
  useEffect(() => {
    if (!path || key === null) return;
    let alive = true;
    // The first load shares a request with other components mounting now; refreshes and reloads always fetch.
    (nonce === 0 ? sharedGet<T>(path) : api.get<T>(path))
      .then((d) => alive && setRes({ key, path, data: d, error: null }))
      .catch((e: ApiError) => alive && setRes((r) =>
        r.path === path && r.data !== null ? { ...r, key } : { key, path, data: r.data, error: e.message }));
    return () => { alive = false; };
  }, [path, key, nonce]);
  useEffect(() => {
    if (!path || !refreshMs) return;
    const id = setInterval(() => { if (document.visibilityState === "visible") setNonce((n) => n + 1); }, refreshMs);
    return () => clearInterval(id);
  }, [path, refreshMs]);
  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const settled = key !== null && res.key === key;
  const fresh = res.path === path;
  return { data: res.data, error: settled ? res.error : null, loading: key !== null && !settled && !fresh, reload };
}

/** POST that re-runs (debounced) whenever `body` changes - used for live recalculation. */
export function useLivePost<T>(path: string, body: unknown | null, delay = 250) {
  const [res, setRes] = useState<Result<T>>({ key: null, data: null, error: null });
  const seq = useRef(0);
  const key = body === null ? null : JSON.stringify(body);
  useEffect(() => {
    if (key === null) return;
    const id = ++seq.current;
    const t = setTimeout(() => {
      api.post<T>(path, JSON.parse(key))
        .then((d) => { if (id === seq.current) setRes({ key, data: d, error: null }); })
        .catch((e: ApiError) => { if (id === seq.current) setRes((r) => ({ key, data: r.data, error: e.message })); });
    }, delay);
    return () => clearTimeout(t);
  }, [path, key, delay]);
  const settled = key !== null && res.key === key;
  return { data: res.data, error: settled ? res.error : null, loading: key !== null && !settled };
}

// ---------------------------------------------------------------- localStorage store
const listeners = new Set<() => void>();
function subscribe(cb: () => void) {
  listeners.add(cb);
  window.addEventListener("storage", cb);
  return () => { listeners.delete(cb); window.removeEventListener("storage", cb); };
}
export function notifyStorage() { listeners.forEach((l) => l()); }

/** Persistent state backed by localStorage, shared by every component using the same key.
 * The server render (and hydration) uses `initial`; the stored value applies right after. */
export function useLocalStorage<T>(key: string, initial: T) {
  const initialJson = JSON.stringify(initial); // a string, so a stable dependency
  const raw = useSyncExternalStore(subscribe, () => localStorage.getItem(key), () => null);
  const value = useMemo<T>(() => parse(raw, initialJson), [raw, initialJson]);
  const set = useCallback((v: T | ((prev: T) => T)) => {
    const next = typeof v === "function" ? (v as (p: T) => T)(parse(localStorage.getItem(key), initialJson)) : v;
    localStorage.setItem(key, JSON.stringify(next));
    notifyStorage();
  }, [key, initialJson]);
  return [value, set] as const;
}

function parse<T>(raw: string | null, fallbackJson: string): T {
  try { return JSON.parse(raw ?? fallbackJson) as T; } catch { return JSON.parse(fallbackJson) as T; }
}
