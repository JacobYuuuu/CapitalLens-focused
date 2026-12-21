"use client";
import clsx from "clsx";
import { Search } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { api } from "@/lib/api";

interface Hit { ticker: string; name: string; sector?: string; is_demo: boolean }

/** Ticker search with keyboard navigation. Searches the demo universe (and SEC EDGAR when live data is on).
 * With `shortcut`, ⌘K / Ctrl+K or "/" focuses it from anywhere on the page. */
export function TickerPicker({ value, onSelect, placeholder = "Search ticker or company", compact, shortcut, className }: {
  value?: string; onSelect: (t: string) => void; placeholder?: string; compact?: boolean; shortcut?: boolean; className?: string;
}) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Hit[]>([]);
  const [open, setOpen] = useState(false);
  const [idx, setIdx] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (!open) return;
    const t = setTimeout(() => api.get<Hit[]>(`/search?q=${encodeURIComponent(q)}`).then(setHits).catch(() => setHits([])), 120);
    return () => clearTimeout(t);
  }, [q, open]);
  useEffect(() => {
    const close = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  useEffect(() => {
    if (!shortcut) return;
    const key = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLElement && (e.target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName));
      if ((e.key === "k" && (e.metaKey || e.ctrlKey)) || (e.key === "/" && !typing)) { e.preventDefault(); input.current?.focus(); }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [shortcut]);
  const listId = useId();
  const choose = (t: string) => { onSelect(t); setQ(""); setOpen(false); input.current?.blur(); };
  return (
    <div ref={box} className={clsx("relative", className ?? (compact ? "w-full sm:w-52" : "w-full sm:w-72"))}>
      <Search size={13} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-faint" />
      <input
        ref={input}
        role="combobox" aria-expanded={open} aria-controls={listId} aria-autocomplete="list" aria-label="Search companies" value={q}
        placeholder={value ? `${value} · ${placeholder}` : placeholder}
        onFocus={() => setOpen(true)}
        onChange={(e) => { setQ(e.target.value); setIdx(0); setOpen(true); }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setIdx((i) => Math.min(i + 1, hits.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setIdx((i) => Math.max(i - 1, 0)); }
          if (e.key === "Enter") { if (hits[idx]) choose(hits[idx].ticker); else if (q.trim()) choose(q.trim().toUpperCase()); }
          if (e.key === "Escape") { setOpen(false); input.current?.blur(); }
        }}
        className={clsx("w-full rounded-[5px] border border-line bg-panel-2 pl-8 text-[13px] text-fg outline-none placeholder:text-faint hover:border-line-strong focus:border-accent focus:bg-panel focus:shadow-[0_0_0_3px_var(--accent-soft)]",
          compact ? "h-7" : "h-8", shortcut ? "pr-12" : "pr-2")}
      />
      {shortcut && !open && (
        <kbd className="pointer-events-none absolute right-2 top-1/2 hidden -translate-y-1/2 rounded-[3px] border border-line px-1 font-mono text-[10.5px] text-faint sm:block">⌘K</kbd>
      )}
      {open && hits.length > 0 && (
        <ul id={listId} role="listbox" className="absolute z-50 mt-1 max-h-80 w-full min-w-64 overflow-auto rounded-[5px] border border-line-strong bg-panel py-1 shadow-pop">
          {hits.map((h, i) => (
            <li key={h.ticker} role="option" aria-selected={i === idx}
              onMouseDown={(e) => { e.preventDefault(); choose(h.ticker); }} onMouseEnter={() => setIdx(i)}
              className={clsx("flex cursor-pointer items-center gap-2.5 px-2.5 py-1.5 text-[12.5px]", i === idx && "bg-panel-3")}>
              <span className="num w-12 shrink-0 font-semibold text-fg">{h.ticker}</span>
              <span className="min-w-0 flex-1 truncate text-fg-2">{h.name}</span>
              {h.sector && <span className="hidden shrink-0 text-[11px] text-faint sm:inline">{h.sector}</span>}
              {h.is_demo && <span className="shrink-0 text-[10px] font-semibold uppercase tracking-wider text-warn-fg">Demo</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
