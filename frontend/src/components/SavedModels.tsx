"use client";
/** Save, load and version a valuation model (DCF, three-statement, LBO, M&A). The server recomputes each version's
 *  headline results and records which inputs changed, so the history shows what moved the answer. */
import clsx from "clsx";
import { ChevronLeft, FolderOpen, History, Save, Trash2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { mult, pct, signedPct, usd } from "@/lib/format";
import { useApi } from "@/lib/hooks";

export type ModelKind = "dcf" | "model3" | "lbo" | "merger";
type Headline = Record<string, number | string | boolean | null>;
interface Rev { version: number; note: string; headline: Headline; changes: { path: string; old: unknown; new: unknown }[]; created_at: string; content?: unknown }
interface Summary { id: number; kind: ModelKind; ticker: string; name: string; version: number; created_at: string; updated_at: string; headline: Headline | null }
interface Detail extends Summary { content: unknown; revisions: Rev[]; unchanged?: boolean }

const KIND_LABEL: Record<ModelKind, string> = { dcf: "DCF", model3: "Three-statement", lbo: "LBO", merger: "M&A" };
const num = (v: unknown) => (typeof v === "number" ? v : null);

export function headlineText(kind: ModelKind, h: Headline | null | undefined): string {
  if (!h) return "";
  if (kind === "dcf") return `${usd(num(h.value_per_share))} / share · ${signedPct(num(h.upside), 1)} vs ${usd(num(h.price_at_save))} · WACC ${pct(num(h.wacc), 2)}`;
  if (kind === "model3") return `${usd(num(h.value_per_share))} / share via DCF · FY${h.final_year} EPS ${usd(num(h.eps_final))}${h.balanced ? "" : " · does not balance"}`;
  if (kind === "lbo") return `IRR ${pct(num(h.irr), 1)} · MOIC ${num(h.moic)?.toFixed(2) ?? "—"}x · entry ${mult(num(h.entry_multiple), 1)}`;
  return `vs ${h.target} · offer ${usd(num(h.offer_price))} · year-1 ${signedPct(num(h.accretion_y1), 1)}`;
}

const PCT_RE = /(growth|margin|pct|rate|tax|premium|churn|yield|irr|stock|wacc|attrition|probability|sweep|shift)/i;
export function changeLabel(path: string) {
  return path.replace(/^assumptions\./, "").replace(/\[(\d+)\]/g, (_, i) => ` [${Number(i) + 1}]`).replace(/[._]/g, " ");
}
export function changeValue(path: string, v: unknown) {
  if (v === null || v === undefined) return "—";
  if (typeof v === "number") return PCT_RE.test(path) && Math.abs(v) <= 5 ? pct(v, 2) : Math.abs(v) >= 1000 ? v.toLocaleString("en-US", { maximumFractionDigits: 0 }) : String(Math.round(v * 1e4) / 1e4);
  if (typeof v === "boolean") return v ? "on" : "off";
  return String(v);
}
const when = (iso: string) => new Date(iso).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const inputCls = "h-[28px] min-w-0 flex-1 rounded-[4px] border border-line bg-panel-2 px-2 text-[12.5px] outline-none transition-colors focus:border-accent focus:ring-2 focus:ring-accent/20";

export function SavedModels<T>({ kind, ticker, content, onLoad }: { kind: ModelKind; ticker: string; content: T | null; onLoad: (c: T) => void }) {
  const [open, setOpen] = useState(false);
  const [loaded, setLoaded] = useState<{ id: number; name: string; version: number; latest: number; json: string } | null>(null);
  const [history, setHistory] = useState<Detail | null>(null);
  const [name, setName] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "ok" | "err"; text: string } | null>(null);
  const { data: list, reload } = useApi<Summary[]>(`/models?kind=${kind}&ticker=${encodeURIComponent(ticker)}`);
  const box = useRef<HTMLDivElement>(null);
  const json = content === null ? null : JSON.stringify(content);
  const dirty = loaded !== null && json !== loaded.json;

  useEffect(() => {
    if (!open) return;
    const click = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", click);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", click); document.removeEventListener("keydown", key); };
  }, [open]);

  const run = async (f: () => Promise<void>) => {
    setBusy(true); setMsg(null);
    try { await f(); } catch (e) { setMsg({ tone: "err", text: (e as Error).message }); } finally { setBusy(false); }
  };
  const load = (m: { id: number; name: string; version: number }, c: T, version = m.version) => {
    onLoad(c);
    setLoaded({ id: m.id, name: m.name, version, latest: m.version, json: JSON.stringify(c) });
  };
  const saveNew = () => run(async () => {
    if (content === null) return;
    const d = await api.post<Detail>("/models", { kind, ticker, name: name.trim() || `${KIND_LABEL[kind]} ${ticker}, ${new Date().toLocaleDateString("en-US")}`, content, note });
    setLoaded({ id: d.id, name: d.name, version: d.version, latest: d.version, json: JSON.stringify(content) });
    setName(""); setNote(""); setMsg({ tone: "ok", text: `Saved "${d.name}" as version 1.` }); reload();
  });
  const saveVersion = () => run(async () => {
    if (!loaded || content === null) return;
    const d = await api.put<Detail>(`/models/${loaded.id}`, { content, note });
    setLoaded({ id: d.id, name: d.name, version: d.version, latest: d.version, json: JSON.stringify(content) });
    setNote(""); setMsg({ tone: "ok", text: d.unchanged ? "Nothing changed since the last version, so no new version was made." : `Saved version ${d.version}.` });
    reload(); if (history?.id === d.id) setHistory(d);
  });
  const openHistory = (id: number) => run(async () => setHistory(await api.get<Detail>(`/models/${id}`)));
  const loadLatest = (id: number) => run(async () => { const d = await api.get<Detail>(`/models/${id}`); load(d, d.content as T); setOpen(false); });
  const loadVersion = (d: Detail, v: number) => run(async () => {
    const r = await api.get<Rev>(`/models/${d.id}/versions/${v}`);
    load({ id: d.id, name: d.name, version: d.version }, r.content as T, v);
    setMsg({ tone: "ok", text: `Loaded version ${v}. Saving makes it version ${d.version + 1}.` });
  });
  const restore = (d: Detail, v: number) => run(async () => {
    const out = await api.post<Detail>(`/models/${d.id}/restore/${v}`, {});
    load(out, out.content as T); setHistory(out); reload();
    setMsg({ tone: "ok", text: out.unchanged ? `Version ${v} is already the latest content.` : `Restored version ${v} as version ${out.version}.` });
  });
  const remove = (m: Summary) => run(async () => {
    if (!window.confirm(`Delete "${m.name}" and all ${m.version} version(s)? This cannot be undone.`)) return;
    await api.del(`/models/${m.id}`);
    if (loaded?.id === m.id) setLoaded(null);
    if (history?.id === m.id) setHistory(null);
    reload();
  });

  return (
    <div className="relative" ref={box}>
      <Button variant="outline" size="sm" onClick={() => setOpen((o) => !o)} aria-expanded={open} disabled={content === null}>
        <FolderOpen size={13} /> {loaded ? <span className="max-w-[160px] truncate">{loaded.name} · v{loaded.version}{dirty && <span className="text-warn"> · edited</span>}</span> : `Saved models${list?.length ? ` (${list.length})` : ""}`}
      </Button>
      {open && (
        <div role="dialog" aria-label="Saved models" className="absolute right-0 top-full z-40 mt-1.5 w-[440px] max-w-[calc(100vw-24px)] rounded-md border border-line-strong bg-panel shadow-pop">
          <div className="flex items-center justify-between border-b border-line px-3 py-2">
            {history ? (
              <button onClick={() => setHistory(null)} className="inline-flex items-center gap-1 text-[12.5px] font-medium text-fg-2 hover:text-fg"><ChevronLeft size={14} /> {history.name}: history</button>
            ) : <span className="text-[12.5px] font-medium">Saved {KIND_LABEL[kind]} models · <span className="num">{ticker}</span></span>}
            <button aria-label="Close" onClick={() => setOpen(false)} className="text-faint hover:text-fg"><X size={14} /></button>
          </div>

          {!history ? (
            <>
              <div className="space-y-1.5 border-b border-line px-3 py-2.5">
                {loaded && (
                  <div className="flex items-center gap-1.5">
                    <input aria-label="Version note" placeholder="What changed? (optional)" value={note} onChange={(e) => setNote(e.target.value)} className={inputCls} />
                    <Button size="sm" disabled={busy || !dirty} onClick={saveVersion} title={dirty ? undefined : "No changes since this version"}><Save size={12} /> Save v{loaded.latest + 1}</Button>
                  </div>
                )}
                <div className="flex items-center gap-1.5">
                  <input aria-label="New model name" placeholder={loaded ? "Save as a new model: name" : "Name, e.g. Base case"} value={name} onChange={(e) => setName(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter") saveNew(); }} className={inputCls} />
                  <Button size="sm" variant={loaded ? "outline" : "primary"} disabled={busy} onClick={saveNew}><Save size={12} /> {loaded ? "Save as new" : "Save"}</Button>
                </div>
                <p className="text-[11px] text-muted">Saves every input on this page. Share price and balance-sheet figures are kept as of the save, so a loaded model shows the market as it was then.</p>
              </div>
              <div className="max-h-[320px] overflow-y-auto">
                {!list ? <p className="px-3 py-3 text-[12px] text-muted">Loading…</p> : list.length === 0 ? <p className="px-3 py-3 text-[12px] text-muted">No saved {KIND_LABEL[kind]} models for {ticker} yet.</p> : list.map((m) => (
                  <div key={m.id} className={clsx("border-b border-line px-3 py-2 last:border-0", loaded?.id === m.id && "bg-accent-soft")}>
                    <div className="flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="truncate text-[12.5px] font-medium">{m.name} <span className="font-normal text-muted">· v{m.version} · {when(m.updated_at)}</span></div>
                        <div className="num truncate text-[11.5px] text-fg-2">{headlineText(kind, m.headline)}</div>
                      </div>
                      <div className="flex shrink-0 items-center gap-0.5">
                        <Button size="sm" variant="ghost" disabled={busy} onClick={() => loadLatest(m.id)}>Load</Button>
                        <button aria-label={`History of ${m.name}`} title="History" onClick={() => openHistory(m.id)} className="rounded p-1 text-faint transition-colors hover:text-fg"><History size={13} /></button>
                        <button aria-label={`Delete ${m.name}`} title="Delete" onClick={() => remove(m)} className="rounded p-1 text-faint transition-colors hover:text-neg"><Trash2 size={13} /></button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="max-h-[420px] overflow-y-auto">
              {history.revisions.map((r) => (
                <div key={r.version} className="border-b border-line px-3 py-2 last:border-0">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="text-[12.5px] font-medium">Version {r.version} <span className="font-normal text-muted">· {when(r.created_at)}{r.version === history.version && " · latest"}</span></div>
                      {r.note && <div className="text-[12px] text-fg-2">{r.note}</div>}
                      <div className="num text-[11.5px] text-fg-2">{headlineText(kind, r.headline)}</div>
                    </div>
                    <div className="flex shrink-0 gap-0.5">
                      <Button size="sm" variant="ghost" disabled={busy} onClick={() => loadVersion(history, r.version)}>Load</Button>
                      {r.version !== history.version && <Button size="sm" variant="ghost" disabled={busy} onClick={() => restore(history, r.version)}>Restore</Button>}
                    </div>
                  </div>
                  {r.changes.length > 0 && (
                    <details className="mt-1 text-[11.5px]">
                      <summary className="cursor-pointer text-muted hover:text-fg">{r.changes.length} input{r.changes.length === 1 ? "" : "s"} changed from v{r.version - 1}</summary>
                      <ul className="mt-1 space-y-0.5">
                        {r.changes.map((c) => <li key={c.path} className="flex justify-between gap-2"><span className="truncate text-fg-2">{changeLabel(c.path)}</span><span className="num shrink-0">{changeValue(c.path, c.old)} → {changeValue(c.path, c.new)}</span></li>)}
                      </ul>
                    </details>
                  )}
                </div>
              ))}
            </div>
          )}
          {msg && <div className="border-t border-line px-3 py-2">{msg.tone === "err" ? <Notice tone="warn">{msg.text}</Notice> : <p className="text-[12px] text-pos">{msg.text}</p>}</div>}
        </div>
      )}
    </div>
  );
}
