"use client";
import clsx from "clsx";
import { AlertTriangle, ArrowDown, ArrowUp, ChevronDown, ChevronsUpDown, Info, Loader2, RefreshCw } from "lucide-react";
import { useMemo, useState } from "react";
import type { Source } from "@/lib/api";

/* ------------------------------------------------------------------ layout */

/** A flat panel with an optional compact header strip. */
export function Card({ title, subtitle, actions, children, className, bodyClass, id }: {
  title?: React.ReactNode; subtitle?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode; className?: string; bodyClass?: string; id?: string;
}) {
  return (
    <section id={id} className={clsx("min-w-0 rounded-md border border-line bg-panel", className)}>
      {(title || actions) && (
        <header className="flex min-h-11 flex-wrap items-center justify-between gap-x-3 gap-y-1.5 border-b border-line px-3.5 py-2">
          <div className="min-w-0">
            {title && <h2 className="t-section truncate">{title}</h2>}
            {subtitle && <div className="mt-px truncate text-[11.5px] leading-tight text-muted" title={typeof subtitle === "string" ? subtitle : undefined}>{subtitle}</div>}
          </div>
          {actions && <div className="flex min-w-0 max-w-full flex-wrap items-center gap-1.5">{actions}</div>}
        </header>
      )}
      <div className={clsx("p-3.5", bodyClass)}>{children}</div>
    </section>
  );
}

/** Slim page toolbar: title, one-line context and actions. No hero headings. */
export function PageHeader({ title, description, meta, children }: { title: React.ReactNode; description?: string; meta?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="mb-3 flex flex-wrap items-end justify-between gap-x-4 gap-y-2">
      <div className="min-w-0">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
          <h1 className="t-page">{title}</h1>
          {meta}
        </div>
        {description && <p className="mt-1 max-w-4xl text-[12px] leading-snug text-muted">{description}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-1.5">{children}</div>}
    </div>
  );
}

/** A KPI cell. Place several inside <StatGrid> to get a single ruled strip. */
export function Stat({ label, value, sub, tone, hint, className, size = "md" }: { label: string; value: React.ReactNode; sub?: React.ReactNode; tone?: string; hint?: string; className?: string; size?: "md" | "lg" }) {
  return (
    <div className={clsx("min-w-0 bg-panel px-3.5", size === "lg" ? "py-2.5" : "py-2", className)} title={hint}>
      <div className="t-label truncate">{label}</div>
      <div className={clsx("num truncate font-semibold leading-tight tracking-[-0.02em] text-fg", size === "lg" ? "mt-1 text-[20px]" : "mt-0.5 text-[16px]", tone)}>{value}</div>
      {sub !== undefined && sub !== "" && <div className="mt-0.5 truncate text-[11.5px] tabular-nums text-muted">{sub}</div>}
    </div>
  );
}

export function StatGrid({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={clsx("grid gap-px overflow-hidden rounded-md border border-line bg-line", className)}>{children}</div>;
}

/* ------------------------------------------------------------------ labels */

export function Badge({ children, tone = "neutral", title }: { children: React.ReactNode; tone?: "neutral" | "accent" | "warn" | "neg"; title?: string }) {
  const cls = {
    neutral: "text-muted border-line",
    accent: "text-accent border-accent/30",
    warn: "text-warn-fg border-warn/30",
    neg: "text-neg border-neg/30",
  }[tone];
  return <span title={title} className={clsx("inline-flex items-center gap-1 rounded-sm border px-1.5 py-px text-[11px] font-medium leading-4", cls)}>{children}</span>;
}

/** Signed change with arrow, coloured emerald / muted red. */
export function Delta({ value, digits = 2, className, arrow = true }: { value: number | null | undefined; digits?: number; className?: string; arrow?: boolean }) {
  if (value === null || value === undefined || !Number.isFinite(value)) return <span className={clsx("num text-muted", className)}>—</span>;
  const up = value > 0, flat = value === 0;
  return (
    <span className={clsx("num inline-flex items-center gap-0.5", flat ? "text-muted" : up ? "text-pos" : "text-neg", className)}>
      {arrow && !flat && (up ? <ArrowUp size={11} strokeWidth={2.5} /> : <ArrowDown size={11} strokeWidth={2.5} />)}
      {`${up ? "+" : ""}${(value * 100).toFixed(digits)}%`}
    </span>
  );
}

/** Data provenance: provider, demo/live, period and timestamp. */
export function SourceTag({ source, period }: { source?: Source | null; period?: string }) {
  if (!source) return null;
  const demo = source.kind === "demo";
  const ts = source.retrieved_at ? source.retrieved_at.slice(0, 10) : null;
  return (
    <span className="inline-flex flex-wrap items-center gap-x-1.5 text-[11.5px] text-muted" title={source.note}>
      <span className={clsx("inline-flex items-center gap-1 font-medium", demo ? "text-warn-fg" : "text-accent")}>
        <span className={clsx("h-1.5 w-1.5 rounded-full", demo ? "bg-warn" : "bg-accent")} />
        {demo ? "Demo data" : source.kind === "model" ? "Model" : "Live"}
      </span>
      <span>· {source.name}</span>
      {period && <span>· {period}</span>}
      {ts && !period?.includes(ts) && <span>· {period?.includes("as of") ? "retrieved" : "as of"} {ts}</span>}
    </span>
  );
}

/* ------------------------------------------------------------------ states */

export function Skeleton({ className }: { className?: string }) {
  return <div className={clsx("skeleton rounded-sm", className)} />;
}

export function Loading({ label = "Loading…", rows = 3 }: { label?: string; rows?: number }) {
  return (
    <div aria-busy="true" className="space-y-1.5">
      <div className="flex items-center gap-2 text-[12px] text-muted"><Loader2 size={13} className="animate-spin text-accent" /> {label}</div>
      {Array.from({ length: rows }).map((_, i) => <Skeleton key={i} className="h-5 w-full" />)}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex items-start gap-2.5 rounded-md border border-neg/30 bg-neg-soft px-3.5 py-2.5 text-[13px]">
      <AlertTriangle size={15} className="mt-0.5 shrink-0 text-neg" />
      <div className="min-w-0 flex-1"><div className="font-medium text-neg">Couldn&apos;t load this data</div><div className="mt-0.5 break-words text-fg-2">{message}</div></div>
      {onRetry && <Button variant="ghost" size="sm" onClick={onRetry}><RefreshCw size={13} /> Retry</Button>}
    </div>
  );
}

export function Notice({ children, tone = "info" }: { children: React.ReactNode; tone?: "info" | "warn" }) {
  return (
    <div className={clsx("flex items-start gap-2 rounded-md border px-3 py-2 text-[12px] leading-relaxed",
      tone === "warn" ? "border-warn/25 bg-warn-bg text-warn-fg" : "border-line bg-panel-2 text-muted")}>
      <Info size={13} className="mt-0.5 shrink-0" /><div>{children}</div>
    </div>
  );
}

/* ------------------------------------------------------------------ controls */

export function Button({ children, variant = "primary", size = "md", className, ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "ghost" | "outline"; size?: "sm" | "md" }) {
  const cls = {
    primary: "bg-accent text-accent-fg hover:bg-accent-2 border border-transparent shadow-[0_1px_0_rgba(0,0,0,0.06)]",
    outline: "border border-line-strong bg-panel text-fg-2 hover:border-faint hover:bg-panel-2 hover:text-fg",
    ghost: "border border-transparent text-fg-2 hover:bg-panel-2 hover:text-fg",
  }[variant];
  return (
    <button {...p} className={clsx("inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-[5px] font-medium active:translate-y-px disabled:pointer-events-none disabled:opacity-50",
      size === "sm" ? "h-7 px-2.5 text-[12.5px]" : "h-8 px-3 text-[13px]", cls, className)}>{children}</button>
  );
}

export function Segmented<T extends string>({ value, options, onChange, ariaLabel, size = "sm" }: { value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; ariaLabel?: string; size?: "sm" | "md" }) {
  return (
    <div role="radiogroup" aria-label={ariaLabel} className="inline-flex max-w-full overflow-x-auto rounded-[5px] border border-line bg-panel-2 p-px">
      {options.map((o) => (
        <button key={o.value} role="radio" aria-checked={value === o.value} onClick={() => onChange(o.value)}
          className={clsx("whitespace-nowrap rounded-[4px] font-medium", size === "sm" ? "px-2 py-[3px] text-[12px]" : "px-3 py-1 text-[13px]",
            value === o.value ? "bg-panel text-fg shadow-[0_1px_2px_rgba(15,23,42,0.08),inset_0_0_0_1px_var(--border-strong)] dark:bg-panel-3" : "text-muted hover:bg-panel hover:text-fg dark:hover:bg-panel-3/60")}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

const inputCls = "num w-full rounded-[4px] border border-line bg-panel-2 py-1 text-right text-[13px] text-fg outline-none hover:border-line-strong focus:border-accent focus:bg-panel focus:shadow-[0_0_0_3px_var(--accent-soft)]";

/** Numeric input that edits a fraction as a percentage (e.g. 0.12 <-> "12.0"). */
export function PctInput({ value, onChange, step = 0.5, min, max, ariaLabel, className, compact }: { value: number; onChange: (v: number) => void; step?: number; min?: number; max?: number; ariaLabel?: string; className?: string; compact?: boolean }) {
  const [draft, setDraft] = useState<string | null>(null);
  // Drop a half-typed draft when the value is changed from outside (reset, load, restore).
  const [seen, setSeen] = useState(value);
  if (value !== seen) { setSeen(value); if (draft !== null && parseFloat(draft) / 100 !== value) setDraft(null); }
  const shown = draft ?? (value * 100).toFixed(2).replace(/\.?0+$/, "");
  return (
    <div className={clsx("relative", className)}>
      <input aria-label={ariaLabel} type="number" inputMode="decimal" step={step} min={min !== undefined ? min * 100 : undefined} max={max !== undefined ? max * 100 : undefined}
        value={shown}
        onChange={(e) => { setDraft(e.target.value); const v = parseFloat(e.target.value); if (Number.isFinite(v)) onChange(v / 100); }}
        onBlur={() => setDraft(null)}
        className={clsx(inputCls, compact ? "pl-0.5 pr-[15px] !text-[12px] tracking-[-0.03em]" : "pl-1 pr-5")} />
      <span className={clsx("pointer-events-none absolute top-1/2 -translate-y-1/2 text-faint", compact ? "right-1 text-[10px]" : "right-1.5 text-[11px]")}>%</span>
    </div>
  );
}

export function NumInput({ value, onChange, step = 1, suffix, ariaLabel, className, min }: { value: number; onChange: (v: number) => void; step?: number; suffix?: string; ariaLabel?: string; className?: string; min?: number }) {
  const [draft, setDraft] = useState<string | null>(null);
  const [seen, setSeen] = useState(value);
  if (value !== seen) { setSeen(value); if (draft !== null && parseFloat(draft) !== value) setDraft(null); }
  return (
    <div className={clsx("relative", className)}>
      <input aria-label={ariaLabel} type="number" step={step} min={min} value={draft ?? String(Math.round(value * 1e4) / 1e4)}
        onChange={(e) => { setDraft(e.target.value); const v = parseFloat(e.target.value); if (Number.isFinite(v)) onChange(v); }}
        onBlur={() => setDraft(null)}
        className={clsx(inputCls, "px-1.5", suffix && "pr-5")} />
      {suffix && <span className="pointer-events-none absolute right-1.5 top-1/2 -translate-y-1/2 text-[11px] text-faint">{suffix}</span>}
    </div>
  );
}

export const fieldCls = "rounded-[5px] border border-line bg-panel-2 px-2 text-[13px] text-fg outline-none hover:border-line-strong focus:border-accent focus:bg-panel focus:shadow-[0_0_0_3px_var(--accent-soft)]";

/** Expandable "show the math" disclosure used throughout the valuation modules. */
export function Formula({ label, children }: { label: string; children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="text-[12px]">
      <button onClick={() => setOpen(!open)} aria-expanded={open} className="inline-flex items-center gap-1 text-muted hover:text-accent">
        <ChevronDown size={12} className={clsx("transition-transform", open ? "rotate-0" : "-rotate-90")} />
        <span className="font-mono text-[11px] text-accent">ƒ</span> {label}
      </button>
      {open && <div className="num fade-in mt-1 rounded-sm border-l-2 border-accent/50 bg-panel-2 px-2.5 py-1.5 text-[11.5px] leading-relaxed text-fg-2">{children}</div>}
    </div>
  );
}

/* ------------------------------------------------------------------ tables */

/** Static table shell (statements, projections). Numeric cells use className "text-right". */
export function Table({ head, children, className, dense }: { head: React.ReactNode; children: React.ReactNode; className?: string; dense?: boolean }) {
  return (
    <div className={clsx("overflow-x-auto", className)}>
      <table className={clsx("tbl", dense && "dense")}>
        <thead>{head}</thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export interface Column<T> {
  key: string;
  label: React.ReactNode;
  /** Value used for sorting; omit to make the column unsortable. */
  sort?: (row: T) => number | string | null | undefined;
  render: (row: T) => React.ReactNode;
  align?: "left" | "right";
  className?: string;
  title?: string;
}

/** Sortable data table: click a header to sort, again to reverse. Nulls always sort last. */
export function DataTable<T>({ rows, columns, rowKey, initialSort, onRowClick, rowClass, className, dense, footer, ariaLabel }: {
  rows: T[]; columns: Column<T>[]; rowKey: (r: T) => string; initialSort?: { key: string; dir: 1 | -1 };
  onRowClick?: (r: T) => void; rowClass?: (r: T) => string | undefined; className?: string; dense?: boolean; footer?: React.ReactNode; ariaLabel?: string;
}) {
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 } | null>(initialSort ?? null);
  const sorted = useMemo(() => {
    const col = sort && columns.find((c) => c.key === sort.key);
    if (!col?.sort || !sort) return rows;
    const f = col.sort;
    return [...rows].sort((a, b) => {
      const x = f(a), y = f(b);
      const xn = x === null || x === undefined || (typeof x === "number" && !Number.isFinite(x));
      const yn = y === null || y === undefined || (typeof y === "number" && !Number.isFinite(y));
      if (xn && yn) return 0; if (xn) return 1; if (yn) return -1;
      return ((x as number | string) > (y as number | string) ? 1 : (x as number | string) < (y as number | string) ? -1 : 0) * sort.dir;
    });
  }, [rows, columns, sort]);
  return (
    <div className={clsx("overflow-x-auto", className)}>
      <table className={clsx("tbl", dense && "dense")} aria-label={ariaLabel}>
        <thead>
          <tr>
            {columns.map((c) => {
              const active = sort?.key === c.key;
              const right = c.align === "right";
              return (
                <th key={c.key} className={clsx(right && "text-right", c.className)} title={c.title}
                  aria-sort={c.sort ? (active ? (sort!.dir === 1 ? "ascending" : "descending") : "none") : undefined}>
                  {c.sort ? (
                    <button onClick={() => setSort((s) => ({ key: c.key, dir: s?.key === c.key ? (-s.dir as 1 | -1) : right ? -1 : 1 }))}
                      className={clsx("group inline-flex items-center gap-0.5 uppercase tracking-[0.05em] transition-colors hover:text-fg", active && "text-fg", right && "flex-row-reverse")}>
                      {c.label}
                      {active ? (sort!.dir === 1 ? <ArrowUp size={10} /> : <ArrowDown size={10} />) : <ChevronsUpDown size={10} className="opacity-0 transition-opacity group-hover:opacity-60" />}
                    </button>
                  ) : c.label}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {sorted.map((r) => (
            <tr key={rowKey(r)} onClick={onRowClick ? () => onRowClick(r) : undefined} className={clsx(onRowClick && "cursor-pointer", rowClass?.(r))}>
              {columns.map((c) => <td key={c.key} className={clsx(c.align === "right" && "text-right", c.className)}>{c.render(r)}</td>)}
            </tr>
          ))}
          {footer}
        </tbody>
      </table>
    </div>
  );
}
