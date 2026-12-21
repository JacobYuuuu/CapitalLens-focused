"use client";
import clsx from "clsx";
import { ArrowUpRight, Plus, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState, useSyncExternalStore } from "react";
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import { Heatmap } from "@/components/charts/Heatmap";
import { IndexChart } from "@/components/charts/IndexChart";
import { PriceChart } from "@/components/charts/PriceChart";
import { perfColor, SERIES, Sparkline, TipCard, useMounted } from "@/components/charts/common";
import { CompanyLogo } from "@/components/CompanyLogo";
import { TickerPicker } from "@/components/TickerPicker";
import { Card, DataTable, Delta, ErrorState, Loading, PageHeader, Segmented, SourceTag, Stat, StatGrid, type Column } from "@/components/ui";
import { useLiveApi, useWorkspace } from "@/components/Workspace";
import type { Bar as PriceBar, Quote, SavedPortfolio, Snapshot, Source } from "@/lib/api";
import { millions, mult, num, pct, signedPct, usd } from "@/lib/format";
import { useApi, useLivePost } from "@/lib/hooks";
import type { Analysis } from "./portfolio/page";

type SectorRow = Record<string, number | string>;
const PERIODS = ["1D", "1W", "1M", "3M", "YTD", "1Y"];

/** Example portfolio snapshot shared by the KPI strip and allocation panel. */
function usePortfolio() {
  const list = useApi<SavedPortfolio[]>("/portfolios");
  const pf = list.data?.[0];
  const body = useMemo(() => (pf ? { name: pf.name, holdings: pf.holdings } : null), [pf]);
  const an = useLivePost<Analysis>("/portfolio/analyze", body, 0);
  return { pf, analysis: an.data, error: list.error ?? an.error, loading: list.loading || an.loading };
}

const median = (xs: number[]) => { const s = [...xs].sort((a, b) => a - b); const m = s.length >> 1; return s.length ? (s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2) : null; };

function KpiStrip({ indices, stocks, sectors, port }: { indices?: Quote[]; stocks?: Snapshot[]; sectors?: SectorRow[]; port: ReturnType<typeof usePortfolio> }) {
  const bm = indices?.[0];
  const adv = stocks?.filter((s) => s.change_pct > 0).length ?? 0;
  const dec = stocks?.filter((s) => s.change_pct < 0).length ?? 0;
  const pes = (stocks ?? []).map((s) => s.pe).filter((x): x is number => x !== null && x > 0 && x < 100);
  const evs = (stocks ?? []).map((s) => s.ev_ebitda).filter((x): x is number => x !== null && x > 0 && x < 100);
  const best = sectors?.length ? [...sectors].sort((a, b) => (b["1M"] as number) - (a["1M"] as number))[0] : null;
  const s = port.analysis?.summary;
  const dash = <span className="text-faint">—</span>;
  return (
    <StatGrid className="grid-cols-2 sm:grid-cols-3 xl:grid-cols-6">
      <Stat size="lg" label={bm ? `${bm.ticker}${bm.is_demo ? " index" : " · last"}` : "Benchmark"} value={bm ? num(bm.price, 2) : dash} sub={bm ? <Delta value={bm.change_pct} /> : undefined} hint={bm ? `${bm.name}, ${bm.quote_time ? "latest intraday quote" : "last close"}` : undefined} />
      <Stat size="lg" label={bm ? `${bm.ticker} YTD` : "YTD"} value={bm ? <Delta value={bm.return_ytd} arrow={false} digits={1} /> : dash}
        sub={bm ? <>1Y <Delta value={bm.return_1y} arrow={false} digits={1} /></> : undefined} />
      <Stat size="lg" label="Breadth (coverage)" value={stocks ? <><span className="text-pos">{adv}</span><span className="px-1 text-faint">/</span><span className="text-neg">{dec}</span></> : dash}
        sub={stocks ? `advancers / decliners of ${stocks.length}` : undefined} />
      <Stat size="lg" label="Median P/E · EV/EBITDA" value={pes.length ? `${mult(median(pes))} · ${mult(median(evs))}` : dash} sub="coverage universe, trailing FY" hint="Excludes negative and >100x multiples" />
      <Stat size="lg" label="Leading sector (1M)" value={best ? <Delta value={best["1M"] as number} arrow={false} digits={1} /> : dash} sub={best ? String(best.sector) : undefined} />
      <Stat size="lg" label={port.analysis?.is_demo ? "Model portfolio · demo" : "Model portfolio"} value={s ? usd(s.total_value as number, 0) : port.loading ? <span className="skeleton inline-block h-4 w-24 rounded-sm" /> : dash}
        sub={s ? <>Total return <Delta value={s.total_return as number} arrow={false} digits={1} /></> : undefined} />
    </StatGrid>
  );
}

function MarketPanel({ indices }: { indices?: Quote[] }) {
  const { ticker } = useWorkspace();
  const [view, setView] = useState<"indices" | "company">("indices");
  const px = useLiveApi<{ rows: PriceBar[]; source: Source; adjustment: string; splits: { date: string; ratio: number }[] }>(view === "company" ? `/prices/${ticker}` : null);
  const q = useLiveApi<Quote>(`/quote/${ticker}`).data;
  return (
    <Card
      title={view === "indices" ? "Market performance" : <span className="flex items-baseline gap-2">{ticker} <span className="num font-normal text-fg-2">{q && usd(q.price)}</span>{q && <Delta value={q.change_pct} className="text-[11.5px] font-normal" />}</span>}
      subtitle={view === "indices" ? <SourceTag source={indices?.[0]?.source} period={indices?.[0] ? `as of ${indices[0].as_of}` : undefined} /> : <SourceTag source={px.data?.source} period={px.data?.adjustment} />}
      actions={<Segmented ariaLabel="Chart" value={view} onChange={setView} options={[{ value: "indices", label: "Indices" }, { value: "company", label: `${ticker} candles` }]} />}>
      {view === "indices"
        ? (indices ? <IndexChart indices={indices} /> : <Loading rows={8} />)
        : px.error ? <ErrorState message={px.error} onRetry={px.reload} /> : !px.data ? <Loading rows={8} /> : (
          <>
            <PriceChart rows={px.data.rows} ticker={ticker} height={262} />
            {px.data.splits?.length ? <p className="mt-1 text-[11px] text-faint">Split: {px.data.splits.map((s) => `${s.ratio}-for-1 on ${s.date}`).join(", ")} (history adjusted)</p> : null}
          </>
        )}
    </Card>
  );
}

function sixMonthsBefore(iso: string) {
  const d = new Date(`${iso}T00:00:00Z`); d.setUTCMonth(d.getUTCMonth() - 6);
  return d.toISOString().slice(0, 10);
}

function WatchRow({ t, s, start, active, onOpen, onRemove }: { t: string; s?: Snapshot; start: string | null; active: boolean; onOpen: () => void; onRemove: () => void }) {
  const px = useLiveApi<{ rows: PriceBar[] }>(start ? `/prices/${t}?start=${start}` : null);
  const spark = useMemo(() => (px.data?.rows ?? []).filter((_, i, a) => i % 2 === 0 || i === a.length - 1).map((r) => r.close), [px.data]);
  return (
    <li className={clsx("group relative grid cursor-pointer grid-cols-[22px_1fr_76px_auto] items-center gap-2.5 border-b border-line px-3.5 py-2 last:border-b-0 hover:bg-row-hover", active && "bg-accent-soft")}
      onClick={onOpen}>
      {active && <span className="absolute inset-y-0 left-0 w-[2px] bg-accent" />}
      <CompanyLogo ticker={t} size={22} />
      <div className="min-w-0">
        <div className="num text-[13px] font-semibold leading-tight text-fg">{t}</div>
        <div className="truncate text-[11.5px] text-muted">{s?.name ?? (px.error ? "Unavailable" : "…")}</div>
      </div>
      <Sparkline values={spark} width={76} height={26} area />
      <div className="relative w-[78px] text-right">
        <div className="num text-[13px] text-fg">{s ? usd(s.price) : "—"}</div>
        <Delta value={s?.change_pct} className="justify-end text-[11.5px]" />
        <button aria-label={`Remove ${t} from watchlist`} onClick={(e) => { e.stopPropagation(); onRemove(); }}
          className="absolute -right-1.5 top-1/2 grid h-6 w-6 -translate-y-1/2 place-items-center rounded-[4px] bg-panel-3 text-muted opacity-0 transition-opacity hover:text-neg focus:opacity-100 group-hover:opacity-100">
          <X size={12} />
        </button>
      </div>
    </li>
  );
}

function Watchlist() {
  const { watchlist, setWatchlist, setTicker, ticker, meta } = useWorkspace();
  const snaps = useLiveApi<Snapshot[]>(watchlist.length ? `/market/overview?tickers=${watchlist.join(",")}` : null);
  const asOf = meta ? (meta.live_data_enabled ? new Date().toISOString().slice(0, 10) : meta.demo_as_of) : null;
  const start = asOf ? sixMonthsBefore(asOf) : null;
  return (
    <Card title="Watchlist" subtitle="6-month trend · saved in this browser" bodyClass="p-0"
      actions={<TickerPicker compact className="w-36" placeholder="Add ticker" onSelect={(t) => !watchlist.includes(t) && setWatchlist([...watchlist, t])} />}>
      {snaps.error ? <div className="p-3"><ErrorState message={snaps.error} onRetry={snaps.reload} /></div> : watchlist.length === 0 ? <p className="p-3 text-[12px] text-muted">Your watchlist is empty. Add a ticker above.</p> : (
        <ul>
          {watchlist.map((t) => <WatchRow key={t} t={t} s={snaps.data?.find((x) => x.ticker === t)} start={start} active={t === ticker}
            onOpen={() => setTicker(t)} onRemove={() => setWatchlist(watchlist.filter((w) => w !== t))} />)}
        </ul>
      )}
    </Card>
  );
}

function SectorHeatmap({ data }: { data?: { sectors: SectorRow[]; source: Source; as_of: string }; }) {
  const [sortBy, setSortBy] = useState("1M");
  if (!data) return <Card title="Sector performance"><Loading rows={8} /></Card>;
  const rows = [...data.sectors].sort((a, b) => (b[sortBy] as number) - (a[sortBy] as number));
  return (
    <Card title="Sector performance" subtitle={<SourceTag source={data.source} period={`as of ${data.as_of}`} />}
      actions={<Segmented ariaLabel="Sort sectors by" value={sortBy} onChange={setSortBy} options={PERIODS.map((p) => ({ value: p, label: p }))} />}>
      <Heatmap rowHeader="Sector" rowLabels={rows.map((r) => String(r.sector))} colLabels={PERIODS}
        values={rows.map((r) => PERIODS.map((p) => r[p] as number))} color={perfColor} monoRows={false} scale="column"
        format={(v) => (v === null ? "—" : `${v >= 0 ? "+" : ""}${(v * 100).toFixed(1)}`)} />
      <p className="mt-2 text-[11px] text-faint">Equal-weighted price return of each sector&apos;s constituents, %. Colour intensity is scaled within each period, so 1D and 1Y moves are comparable at a glance. Sorted by {sortBy}.</p>
    </Card>
  );
}

function Allocation({ port }: { port: ReturnType<typeof usePortfolio> }) {
  const mounted = useMounted();
  const [by, setBy] = useState<"sector" | "holding">("sector");
  const a = port.analysis;
  const rows = useMemo(() => {
    if (!a) return [];
    const raw = by === "sector" ? a.sector_allocation.map((s) => ({ name: s.sector, w: s.weight })) : [...a.positions].sort((x, y) => y.weight - x.weight).map((p) => ({ name: p.ticker, w: p.weight }));
    if (raw.length <= 6) return raw;
    return [...raw.slice(0, 5), { name: "Other", w: raw.slice(5).reduce((s, x) => s + x.w, 0) }];
  }, [a, by]);
  return (
    <Card title="Portfolio allocation" subtitle={port.pf ? port.pf.name : "Model portfolio"}
      actions={<><Segmented ariaLabel="Allocate by" value={by} onChange={setBy} options={[{ value: "sector", label: "Sector" }, { value: "holding", label: "Holding" }]} />
        <Link href="/portfolio" className="grid h-6 w-6 place-items-center rounded-[4px] text-muted hover:bg-panel-2 hover:text-fg" aria-label="Open portfolio analytics" title="Open portfolio analytics"><ArrowUpRight size={14} /></Link></>}>
      {port.error ? <ErrorState message={port.error} /> : !a ? <Loading rows={6} label="Analyzing portfolio…" /> : (
        <div className="grid grid-cols-[150px_1fr] items-center gap-4">
          <div className="relative h-[150px]">
            {mounted && (
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie data={rows} dataKey="w" nameKey="name" innerRadius={50} outerRadius={72} paddingAngle={1.5} stroke="var(--panel)" strokeWidth={2} isAnimationActive={false}>
                    {rows.map((r, i) => <Cell key={r.name} fill={r.name === "Other" ? "var(--faint)" : SERIES[i]} />)}
                  </Pie>
                  <Tooltip content={({ active, payload }) => active && payload?.[0] ? <TipCard title={String(payload[0].name)}>{pct(Number(payload[0].value))} of value</TipCard> : null} />
                </PieChart>
              </ResponsiveContainer>
            )}
            <div className="pointer-events-none absolute inset-0 grid place-items-center text-center">
              <div><div className="num text-[14px] font-semibold text-fg">{usd(a.summary.total_value as number, 0)}</div><div className="text-[11px] text-muted">{a.positions.length} positions</div></div>
            </div>
          </div>
          <ul className="space-y-1.5">
            {rows.map((r, i) => (
              <li key={r.name} className="grid grid-cols-[10px_1fr_auto] items-center gap-2 text-[12.5px]">
                <span className="h-2 w-2 rounded-[2px]" style={{ background: r.name === "Other" ? "var(--faint)" : SERIES[i] }} />
                <span className="truncate text-fg-2">{r.name}</span>
                <span className="num text-fg">{pct(r.w)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}

interface SavedVal { value: number; price: number | null; upside: number | null; wacc: number; at: string }
const valListeners = new Set<() => void>();
function readVals(tickers: string[]) {
  return JSON.stringify(Object.fromEntries(tickers.map((t) => [t, localStorage.getItem(`cl.val.${t}`)])));
}

function RecentResearch({ stocks }: { stocks?: Snapshot[] }) {
  const { recent: opened, watchlist, setTicker } = useWorkspace();
  const recent = useMemo(() => [...new Set([...opened, ...watchlist])].slice(0, 6), [opened, watchlist]);
  const router = useRouter();
  const raw = useSyncExternalStore((cb) => { valListeners.add(cb); window.addEventListener("storage", cb); return () => { valListeners.delete(cb); window.removeEventListener("storage", cb); }; },
    () => readVals(recent), () => "{}");
  const vals = useMemo(() => {
    const o = JSON.parse(raw) as Record<string, string | null>;
    return Object.fromEntries(Object.entries(o).map(([k, v]) => [k, v ? (JSON.parse(v) as SavedVal) : null]));
  }, [raw]);
  const rows = recent.map((t) => ({ t, s: stocks?.find((x) => x.ticker === t), v: vals[t] ?? null }));
  const open = (t: string, href: string) => { setTicker(t); router.push(href); };
  return (
    <Card title="Recent research & valuations" subtitle="Recently opened and watched companies · DCF value from your last model run" bodyClass="p-0">
      {!stocks ? <div className="p-3"><Loading rows={5} /></div> : (
        <div className="overflow-x-auto"><table className="tbl dense">
          <thead><tr><th>Company</th><th className="text-right">Price</th><th className="text-right">DCF value</th><th className="text-right">vs price</th><th /></tr></thead>
          <tbody>
            {rows.map(({ t, s, v }) => (
              <tr key={t} className="cursor-pointer" onClick={() => open(t, "/research")}>
                <td><div className="flex items-center gap-2.5"><CompanyLogo ticker={t} size={20} /><div className="min-w-0"><div className="num font-semibold leading-tight text-fg">{t}</div><div className="max-w-[140px] truncate text-[11.5px] text-muted">{s?.name ?? "—"}</div></div></div></td>
                <td className="text-right">{s ? usd(s.price) : "—"}</td>
                <td className="text-right">{v ? <span title={`WACC ${pct(v.wacc, 2)} · ${v.at.slice(0, 16).replace("T", " ")}`}>{usd(v.value)}</span> : (
                  <button onClick={(e) => { e.stopPropagation(); open(t, "/dcf"); }} className="font-sans text-[12px] font-medium text-accent hover:underline">Run DCF</button>
                )}</td>
                <td className="text-right">{v && s ? <span className={v.value >= s.price ? "text-fg" : "text-muted"}>{signedPct(v.value / s.price - 1)}</span> : <span className="text-faint">—</span>}</td>
                <td className="w-8 pr-2 text-right"><ArrowUpRight size={13} className="inline text-faint" /></td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </Card>
  );
}

function Screener({ stocks, error, reload }: { stocks?: Snapshot[]; error: string | null; reload: () => void }) {
  const { setTicker, ticker, watchlist, setWatchlist } = useWorkspace();
  const router = useRouter();
  const cols: Column<Snapshot>[] = [
    { key: "ticker", label: "Company", sort: (s) => s.ticker, render: (s) => <div className="flex items-center gap-2.5"><CompanyLogo ticker={s.ticker} size={18} /><span className="num w-12 font-semibold text-fg">{s.ticker}</span><span className="max-w-[180px] truncate text-fg-2">{s.name}</span></div> },
    { key: "sector", label: "Sector", sort: (s) => s.sector, render: (s) => <span className="text-muted">{s.sector}</span>, className: "hidden xl:table-cell" },
    { key: "price", label: "Price", align: "right", sort: (s) => s.price, render: (s) => usd(s.price) },
    { key: "chg", label: "1D", align: "right", sort: (s) => s.change_pct, render: (s) => <Delta value={s.change_pct} arrow={false} className="justify-end" /> },
    { key: "ytd", label: "YTD", align: "right", sort: (s) => s.return_ytd, render: (s) => <Delta value={s.return_ytd} arrow={false} digits={1} className="justify-end" /> },
    { key: "mcap", label: "Mkt cap", align: "right", sort: (s) => s.market_cap, render: (s) => millions(s.market_cap) },
    { key: "ev", label: "EV", align: "right", sort: (s) => s.enterprise_value, render: (s) => millions(s.enterprise_value), className: "hidden 2xl:table-cell" },
    { key: "pe", label: "P/E", align: "right", sort: (s) => s.pe, render: (s) => mult(s.pe) },
    { key: "evebitda", label: "EV/EBITDA", align: "right", sort: (s) => s.ev_ebitda, render: (s) => mult(s.ev_ebitda) },
    { key: "ps", label: "P/S", align: "right", sort: (s) => s.ps, render: (s) => mult(s.ps) },
    { key: "pb", label: "P/B", align: "right", sort: (s) => s.pb, render: (s) => mult(s.pb) },
    { key: "g", label: "Rev growth", align: "right", sort: (s) => s.revenue_growth, render: (s) => pct(s.revenue_growth) },
    { key: "om", label: "Op margin", align: "right", sort: (s) => s.operating_margin, render: (s) => pct(s.operating_margin) },
    { key: "w", label: "", render: (s) => watchlist.includes(s.ticker) ? null : (
      <button aria-label={`Add ${s.ticker} to watchlist`} title="Add to watchlist" onClick={(e) => { e.stopPropagation(); setWatchlist([...watchlist, s.ticker]); }}
        className="grid h-5 w-5 place-items-center rounded-[4px] text-faint hover:bg-panel-3 hover:text-accent"><Plus size={13} /></button>) },
  ];
  return (
    <Card title="Coverage universe" subtitle="Market capitalization and trailing valuation · click a header to sort, a row to open research" bodyClass="p-0">
      {error ? <div className="p-3"><ErrorState message={error} onRetry={reload} /></div> : !stocks ? <div className="p-3"><Loading rows={8} /></div> : (
        <DataTable rows={stocks} columns={cols} rowKey={(s) => s.ticker} initialSort={{ key: "mcap", dir: -1 }} ariaLabel="Coverage universe"
          onRowClick={(s) => { setTicker(s.ticker); router.push("/research"); }} rowClass={(s) => (s.ticker === ticker ? "hl" : undefined)} />
      )}
    </Card>
  );
}

export default function Dashboard() {
  const idx = useLiveApi<Quote[]>("/market/indices");
  const ov = useLiveApi<Snapshot[]>("/market/overview");
  const sec = useLiveApi<{ sectors: SectorRow[]; source: Source; as_of: string }>("/market/sectors");
  const port = usePortfolio();
  const bm = idx.data?.[0];
  return (
    <div className="space-y-3">
      <PageHeader title="Market Overview"
        meta={bm ? <span className="text-[12px] text-muted">{bm.is_demo ? "Demonstration market" : "US equities"} · prices as of <span className="num text-fg-2">{bm.as_of}</span></span> : null} />
      {idx.error && <ErrorState message={idx.error} onRetry={idx.reload} />}
      <KpiStrip indices={idx.data ?? undefined} stocks={ov.data ?? undefined} sectors={sec.data?.sectors} port={port} />
      <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_340px]">
        <MarketPanel indices={idx.data ?? undefined} />
        <Watchlist />
      </div>
      <div className="grid items-start gap-3 lg:grid-cols-2">
        <SectorHeatmap data={sec.data ?? undefined} />
        <div className="min-w-0 space-y-3">
          <Allocation port={port} />
          <RecentResearch stocks={ov.data ?? undefined} />
        </div>
      </div>
      <Screener stocks={ov.data ?? undefined} error={ov.error} reload={ov.reload} />
    </div>
  );
}
