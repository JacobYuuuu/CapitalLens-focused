"use client";
import clsx from "clsx";
import { Columns3, Download, FileSpreadsheet, Plus, Save, Trash2, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { CompanyLogo } from "@/components/CompanyLogo";
import { Badge, Button, Card, DataTable, ErrorState, fieldCls, Loading, Notice, PageHeader, type Column } from "@/components/ui";
import { useWorkspace } from "@/components/Workspace";
import { api } from "@/lib/api";
import { useApi, useLocalStorage } from "@/lib/hooks";
import { applyScreen, csvFor, fmtField, inputScale, type Filter, type ScreenField, type ScreenRow } from "@/lib/screener";
import { usd } from "@/lib/format";

interface Preset { id: string; name: string; description: string; filters: Filter[]; sort: { field: string; dir: "asc" | "desc" } }
interface Strategy { name: string; filters: Filter[]; sort: { field: string; dir: "asc" | "desc" } }
interface ScreenerOut {
  rows: ScreenRow[]; skipped: { ticker: string; reason: string }[]; benchmark: string; is_demo: boolean; price_source?: string | null;
  universe: { name: string; tickers: string[]; description: string; survivorship_note: string };
  fields: ScreenField[]; presets: Preset[]; unavailable: Record<string, string>; generated_at: string;
}

const DEFAULT_COLS = ["market_cap", "pe", "ev_ebitda", "fcf_yield", "dividend_yield", "revenue_growth", "operating_margin", "roic", "debt_to_equity", "momentum_12_1", "dcf_upside"];
const OP_OPTS = [">=", "<=", ">", "<"] as const;

export default function ScreenerPage() {
  const { data, error, loading, reload } = useApi<ScreenerOut>("/screener");
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (loading || !data) return <><PageHeader title="Stock screener" /><Loading label="Computing metrics for the coverage universe…" rows={8} /></>;
  return <Screener data={data} />;
}

function Screener({ data }: { data: ScreenerOut }) {
  const router = useRouter();
  const { setTicker } = useWorkspace();
  const fields = data.fields;
  const byKey = useMemo(() => Object.fromEntries(fields.map((f) => [f.key, f])), [fields]);
  const numeric = fields.filter((f) => f.fmt !== "text");

  const [filters, setFilters] = useLocalStorage<Filter[]>("cl.screen.filters", []);
  const [sort, setSort] = useLocalStorage<Strategy["sort"]>("cl.screen.sort", { field: "market_cap", dir: "desc" });
  const [cols, setCols] = useLocalStorage<string[]>("cl.screen.cols", DEFAULT_COLS);
  const [saved, setSaved] = useLocalStorage<Strategy[]>("cl.screen.saved", []);
  const [active, setActive] = useLocalStorage<string>("cl.screen.active", "");
  const [showCols, setShowCols] = useState(false);
  const [name, setName] = useState("");
  const [exportErr, setExportErr] = useState<string | null>(null);

  const sectors = useMemo(() => [...new Set(data.rows.map((r) => r.sector).filter(Boolean) as string[])].sort(), [data.rows]);
  const sectorFilter = filters.find((f) => f.field === "sector");
  const chosenSectors = (sectorFilter?.value as string[] | undefined) ?? [];
  const numFilters = filters.filter((f) => f.field !== "sector");
  const { kept, missing } = useMemo(() => applyScreen(data.rows, filters, byKey), [data.rows, filters, byKey]);

  const load = (s: { filters: Filter[]; sort: Strategy["sort"] }, id: string) => { setFilters(s.filters); setSort(s.sort); setActive(id); };
  const edit = (next: Filter[]) => { setFilters(next); setActive(""); };
  const toggleSector = (s: string) => {
    const next = chosenSectors.includes(s) ? chosenSectors.filter((x) => x !== s) : [...chosenSectors, s];
    edit([...numFilters, ...(next.length ? [{ field: "sector", value: next }] : [])]);
  };
  const setNum = (i: number, f: Filter) => edit([...numFilters.map((x, j) => (j === i ? f : x)), ...(sectorFilter ? [sectorFilter] : [])]);
  const removeNum = (i: number) => edit([...numFilters.filter((_, j) => j !== i), ...(sectorFilter ? [sectorFilter] : [])]);
  const addNum = () => edit([...numFilters, { field: "pe", op: "<=", value: null }, ...(sectorFilter ? [sectorFilter] : [])]);

  const visible = cols.filter((k) => byKey[k]);
  const columns: Column<ScreenRow>[] = [
    { key: "ticker", label: "Company", sort: (r) => r.ticker, render: (r) => (
      <span className="flex min-w-0 items-center gap-2">
        <CompanyLogo ticker={r.ticker} size={18} />
        <span className="min-w-0 leading-tight"><span className="block font-semibold text-fg">{r.ticker}</span><span className="block max-w-[170px] truncate text-[11px] text-muted" title={r.name}>{r.name}</span></span>
      </span>) },
    { key: "price", label: "Price", align: "right", sort: (r) => r.price, render: (r) => usd(r.price) },
    ...visible.map((k): Column<ScreenRow> => {
      const f = byKey[k];
      return { key: k, label: f.label, title: f.description, align: f.fmt === "text" ? "left" : "right", sort: (r) => r[k] as number | string | null,
        render: (r) => <span className={clsx(r[k] === null && "text-faint")} title={r[k] === null ? (data.unavailable[k] ?? (k === "dcf_upside" && r.dcf_error) ?? "Not available for this company") || undefined : undefined}>{fmtField(f, r[k])}</span> };
    }),
    { key: "go", label: "", render: (r) => (
      <span className="flex justify-end gap-1 whitespace-nowrap">
        <button className="rounded px-1.5 py-0.5 text-[11px] text-muted hover:bg-panel-2 hover:text-fg" onClick={(e) => { e.stopPropagation(); setTicker(r.ticker); router.push("/research"); }}>Research</button>
        <button className="rounded px-1.5 py-0.5 text-[11px] text-muted hover:bg-panel-2 hover:text-fg" onClick={(e) => { e.stopPropagation(); setTicker(r.ticker); router.push("/dcf"); }}>DCF</button>
      </span>) },
  ];

  const exportCols = [{ key: "ticker", label: "Ticker" }, { key: "name", label: "Company" }, { key: "price", label: "Price", fmt: "money" },
    ...visible.map((k) => ({ key: k, label: byKey[k].label, fmt: byKey[k].fmt }))];
  const note = `${data.universe.name}; ${kept.length} of ${data.rows.length} companies pass. Generated ${data.generated_at}. ${data.is_demo ? "DEMO DATA - fictional companies." : `Sources: SEC EDGAR, ${data.price_source ?? "live prices"}.`} Blank = not available.`;
  const csv = () => {
    const blob = new Blob([csvFor(exportCols, kept)], { type: "text/csv" });
    const url = URL.createObjectURL(blob); const a = document.createElement("a");
    a.href = url; a.download = `CapitalLens_screen_${data.generated_at.slice(0, 10)}.csv`; a.click(); URL.revokeObjectURL(url);
  };
  const xlsx = () => { setExportErr(null); api.download("/screener/export", { columns: exportCols, rows: kept, title: "CapitalLens stock screen", note }, "screen.xlsx").catch((e) => setExportErr(e.message)); };

  const presetOpts = [{ value: "", label: "Custom" }, ...data.presets.map((p) => ({ value: p.id, label: p.name }))];
  const activePreset = data.presets.find((p) => p.id === active);

  return (
    <>
      <PageHeader title="Stock screener" meta={data.is_demo ? <Badge tone="warn">DEMO DATA</Badge> : <Badge tone="accent">SEC EDGAR · {data.price_source ?? "Live"}</Badge>}
        description={`${data.universe.name}: ${data.universe.description}`}>
        <Button variant="outline" size="sm" onClick={csv}><Download size={13} />CSV</Button>
        <Button variant="outline" size="sm" onClick={xlsx}><FileSpreadsheet size={13} />Excel</Button>
      </PageHeader>
      {exportErr && <div className="mb-3"><Notice tone="warn">{exportErr}</Notice></div>}

      <div className="grid gap-3 xl:grid-cols-[288px_minmax(0,1fr)]">
        <div className="grid content-start gap-3 md:grid-cols-2 xl:grid-cols-1">
          <Card title="Strategy" subtitle={activePreset?.description ?? (active.startsWith("saved:") ? "Saved strategy" : "Your own filters")}>
            <div role="group" aria-label="Preset strategy" className="flex flex-wrap gap-1">
              {presetOpts.map((o) => {
                const on = (active.startsWith("saved:") ? "" : active) === o.value;
                return (
                  <button key={o.value} aria-pressed={on} onClick={() => { const p = data.presets.find((x) => x.id === o.value); if (p) load(p, o.value); else setActive(""); }}
                    className={clsx("rounded border px-2 py-1 text-[12px] transition-colors", on ? "border-accent bg-accent-soft font-medium text-fg" : "border-line text-muted hover:border-line-strong hover:text-fg")}>{o.label}</button>
                );
              })}
            </div>
            {saved.length > 0 && (
              <ul className="mt-3 space-y-1 border-t border-line pt-2.5">
                {saved.map((s) => (
                  <li key={s.name} className={clsx("flex items-center justify-between rounded px-1.5 py-1 text-[12.5px]", active === `saved:${s.name}` && "bg-accent-soft")}>
                    <button className="truncate text-left text-fg hover:text-accent" onClick={() => load(s, `saved:${s.name}`)}>{s.name}</button>
                    <button aria-label={`Delete ${s.name}`} className="text-faint hover:text-neg" onClick={() => { setSaved(saved.filter((x) => x.name !== s.name)); if (active === `saved:${s.name}`) setActive(""); }}><Trash2 size={12} /></button>
                  </li>
                ))}
              </ul>
            )}
            <form className="mt-3 flex gap-1.5" onSubmit={(e) => { e.preventDefault(); const n = name.trim(); if (!n) return;
              setSaved([...saved.filter((x) => x.name !== n), { name: n, filters, sort }]); setActive(`saved:${n}`); setName(""); }}>
              <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Save current filters as…" aria-label="Strategy name" className={clsx(fieldCls, "h-7 min-w-0 flex-1")} maxLength={40} />
              <Button size="sm" variant="outline" disabled={!name.trim()}><Save size={12} />Save</Button>
            </form>
          </Card>

          <Card title="Filters" subtitle={`${kept.length} of ${data.rows.length} companies pass`} actions={filters.length > 0 && <Button size="sm" variant="ghost" onClick={() => edit([])}>Clear</Button>}>
            <div className="t-label mb-1.5">Sector</div>
            <div className="mb-3 flex flex-wrap gap-1">
              {sectors.map((s) => (
                <button key={s} onClick={() => toggleSector(s)} aria-pressed={chosenSectors.includes(s)}
                  className={clsx("rounded border px-1.5 py-0.5 text-[11.5px] transition-colors", chosenSectors.includes(s) ? "border-accent bg-accent-soft text-fg" : "border-line text-muted hover:border-line-strong hover:text-fg")}>{s}</button>
              ))}
            </div>
            <div className="space-y-1.5">
              {numFilters.map((f, i) => {
                const fd = byKey[f.field]; const sc = inputScale(fd);
                return (
                  <div key={i} className="flex items-center gap-1">
                    <select aria-label="Metric" value={f.field} onChange={(e) => setNum(i, { ...f, field: e.target.value, value: null })} className={clsx(fieldCls, "h-7 min-w-0 flex-1")}>
                      {[...new Set(numeric.map((x) => x.group))].map((g) => (
                        <optgroup key={g} label={g}>{numeric.filter((x) => x.group === g && x.key !== "forward_pe").map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}</optgroup>
                      ))}
                    </select>
                    <select aria-label="Operator" value={f.op} onChange={(e) => setNum(i, { ...f, op: e.target.value as Filter["op"] })} className={clsx(fieldCls, "h-7 w-11 px-1")}>
                      {OP_OPTS.map((o) => <option key={o} value={o}>{o.replace(">=", "≥").replace("<=", "≤")}</option>)}
                    </select>
                    <span className="relative">
                      <input type="number" aria-label={`${fd?.label} threshold`} step="any" className={clsx(fieldCls, "num h-7 w-[74px] pr-6 text-right")}
                        value={f.value === null || f.value === undefined ? "" : +((f.value as number) / sc.factor).toPrecision(8)}
                        onChange={(e) => setNum(i, { ...f, value: e.target.value === "" ? null : Number(e.target.value) * sc.factor })} />
                      <span className="pointer-events-none absolute right-1.5 top-1/2 -translate-y-1/2 text-[10.5px] text-faint">{sc.unit}</span>
                    </span>
                    <button aria-label="Remove filter" onClick={() => removeNum(i)} className="text-faint hover:text-neg"><X size={13} /></button>
                  </div>
                );
              })}
            </div>
            <Button size="sm" variant="ghost" className="mt-2" onClick={addNum}><Plus size={12} />Add filter</Button>
            {Object.keys(missing).length > 0 && (
              <p className="mt-3 border-t border-line pt-2 text-[11.5px] leading-snug text-muted">
                Excluded because the metric is unavailable: {Object.entries(missing).map(([k, n]) => `${byKey[k]?.label} (${n})`).join(", ")}. Missing data never passes a filter.
              </p>
            )}
          </Card>
        </div>

        <Card title="Results" subtitle={`${kept.length} companies · sorted by ${byKey[sort.field]?.label ?? sort.field} · hover a header for its definition`}
          bodyClass="p-0" actions={
            <div className="relative">
              <Button size="sm" variant="outline" onClick={() => setShowCols((v) => !v)} aria-expanded={showCols}><Columns3 size={13} />Columns ({visible.length})</Button>
              {showCols && (
                <div className="absolute right-0 top-8 z-20 w-[440px] max-w-[85vw] rounded-md border border-line bg-panel p-3 shadow-lg">
                  <div className="mb-2 flex items-center justify-between"><span className="t-label">Visible columns</span>
                    <span className="flex gap-2 text-[11.5px]"><button className="text-muted hover:text-fg" onClick={() => setCols(DEFAULT_COLS)}>Reset</button><button className="text-muted hover:text-fg" onClick={() => setShowCols(false)}>Done</button></span></div>
                  <div className="grid grid-cols-2 gap-x-4 gap-y-0.5 sm:grid-cols-3">
                    {fields.filter((f) => f.key !== "price").map((f) => (
                      <label key={f.key} className="flex items-center gap-1.5 py-0.5 text-[12px] text-fg-2" title={f.description}>
                        <input type="checkbox" className="accent-[var(--accent)]" checked={cols.includes(f.key)}
                          onChange={() => setCols(cols.includes(f.key) ? cols.filter((c) => c !== f.key) : fields.map((x) => x.key).filter((k) => k === f.key || cols.includes(k)))} />
                        {f.label}
                      </label>
                    ))}
                  </div>
                </div>
              )}
            </div>}>
          {kept.length === 0 ? (
            <p className="p-6 text-center text-[13px] text-muted">No company in the universe passes every filter. Loosen a threshold or remove a filter.</p>
          ) : (
            <DataTable key={`${sort.field}:${sort.dir}`} dense rows={kept} columns={columns} rowKey={(r) => r.ticker} ariaLabel="Screen results"
              initialSort={{ key: sort.field, dir: sort.dir === "asc" ? 1 : -1 }} onRowClick={(r) => { setTicker(r.ticker); router.push("/research"); }} />
          )}
          <div className="space-y-1 border-t border-line px-3.5 py-2.5 text-[11.5px] leading-snug text-muted">
            <p>Fundamentals are each company&apos;s latest fiscal year{data.is_demo ? "" : " from SEC 10-K filings"}; prices, dividends, beta and volatility use daily data to {data.rows[0]?.as_of} against {data.benchmark}. “—” means the metric cannot be computed; it is never shown as zero.</p>
            <p>{Object.values(data.unavailable).map((v) => `Forward P/E: ${v}`).join(" ")} {data.universe.survivorship_note} DCF upside is the platform&apos;s default model output, not a price target.</p>
            {data.skipped.length > 0 && <p className="text-warn">Not screened (data unavailable): {data.skipped.map((s) => `${s.ticker} — ${s.reason.split(".")[0]}`).join("; ")}.</p>}
          </div>
        </Card>
      </div>
    </>
  );
}
