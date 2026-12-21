"use client";
import clsx from "clsx";
import { ChevronDown, Pencil, Play, Plus, Save, Trash2, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, LabelList, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Heatmap } from "@/components/charts/Heatmap";
import { axisProps, gridProps, LegendDot, SERIES, textTick, TipCard, tooltipStyle, useMounted } from "@/components/charts/common";
import { Button, Card, DataTable, Delta, ErrorState, fieldCls, Loading, Notice, PageHeader, Segmented, Stat, StatGrid, Table, type Column } from "@/components/ui";
import { api, type Holding, type Num, type SavedPortfolio } from "@/lib/api";
import { num, pct, signedPct, timeAxis, usd } from "@/lib/format";
import { useLocalStorage } from "@/lib/hooks";

/** "2025-04-30" -> "Apr '25" for compact date ranges. */
const monthYear = (iso: string) => { const d = new Date(`${iso}T00:00:00Z`); return Number.isNaN(d.getTime()) ? iso : `${d.toLocaleString("en-US", { month: "short", timeZone: "UTC" })} '${String(d.getUTCFullYear()).slice(2)}`; };

export interface Analysis {
  summary: Record<string, number | string | null>;
  positions: { ticker: string; sector: string; shares_entered: number; shares_current: number; purchase_price: number; purchase_date: string; cost_basis: number; last_price: number; market_value: number; dividends_received: number; unrealized_pl: number; total_pl: number; total_return: Num; weight: number; contribution_to_return: number }[];
  sector_allocation: { sector: string; weight: number }[];
  correlation: { tickers: string[]; matrix: (number | null)[][] };
  performance: { date: string; portfolio: number; benchmark: number; drawdown: number }[];
  data_quality: { forward_filled: Record<string, number>; first_dates: Record<string, string>; warnings: string[] };
  benchmark: { ticker: string; name: string };
  is_demo: boolean;
}

const blank = (): Holding => ({ ticker: "", shares: 10, purchase_price: 100, purchase_date: "2023-01-03" });
const usd0 = (v: Num) => usd(v, 0);

function HoldingsEditor({ rows, onChange }: { rows: Holding[]; onChange: (r: Holding[]) => void }) {
  const upd = (i: number, patch: Partial<Holding>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  return (
    <div>
      <Table dense head={<tr><th>Ticker</th><th className="text-right">Shares</th><th className="text-right">Purchase price ($)</th><th>Purchase date</th><th /></tr>}>
        {rows.map((h, i) => (
          <tr key={i}>
            <td><input aria-label={`Ticker row ${i + 1}`} value={h.ticker} onChange={(e) => upd(i, { ticker: e.target.value.toUpperCase() })} className={clsx(fieldCls, "num h-7 w-24 uppercase")} /></td>
            <td className="px-1"><input aria-label={`Shares row ${i + 1}`} type="number" min={0} value={h.shares} onChange={(e) => upd(i, { shares: Number(e.target.value) })} className={clsx(fieldCls, "num h-7 w-24 text-right")} /></td>
            <td className="px-1"><input aria-label={`Purchase price row ${i + 1}`} type="number" min={0} step={0.01} value={h.purchase_price} onChange={(e) => upd(i, { purchase_price: Number(e.target.value) })} className={clsx(fieldCls, "num h-7 w-28 text-right")} /></td>
            <td className="px-1"><input aria-label={`Purchase date row ${i + 1}`} type="date" value={h.purchase_date} onChange={(e) => upd(i, { purchase_date: e.target.value })} className={clsx(fieldCls, "num h-7")} /></td>
            <td className="px-1 text-right"><button aria-label={`Remove row ${i + 1}`} onClick={() => onChange(rows.filter((_, j) => j !== i))} className="rounded p-1 text-muted hover:text-neg"><X size={14} /></button></td>
          </tr>
        ))}
      </Table>
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
        <Button variant="ghost" size="sm" onClick={() => onChange([...rows, blank()])}><Plus size={13} /> Add holding</Button>
        <p className="text-[11px] text-muted">Enter quantity and price as traded on the purchase date; later stock splits are applied automatically.</p>
      </div>
    </div>
  );
}

export default function PortfolioPage() {
  const mounted = useMounted();
  const [list, setList] = useState<SavedPortfolio[] | null>(null);
  const [activeId, setActiveId] = useLocalStorage<number | null>("cl.portfolio", null);
  const [name, setName] = useState("");
  const [rows, setRows] = useState<Holding[]>([]);
  const [res, setRes] = useState<Analysis | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const run = async (h: Holding[] = rows, nm: string = name) => {
    setBusy(true); setErr(null);
    try { setRes(await api.post<Analysis>("/portfolio/analyze", { name: nm || "Portfolio", holdings: h.filter((x) => x.ticker) })); }
    catch (e) { setErr((e as Error).message); }
    finally { setBusy(false); }
  };

  const apply = (l: SavedPortfolio[], select?: number | null) => {
    setList(l);
    const p = l.find((x) => x.id === select) ?? l[0];
    if (p) { setActiveId(p.id); setName(p.name); setRows(p.holdings); run(p.holdings, p.name); }
  };
  const load = async (select?: number) => {
    try { apply(await api.get<SavedPortfolio[]>("/portfolios"), select ?? activeId); }
    catch (e) { setErr((e as Error).message); }
  };
  // Initial load: state is only set from the promise callbacks.
  useEffect(() => {
    let alive = true;
    api.get<SavedPortfolio[]>("/portfolios")
      .then((l) => { if (alive) apply(l, JSON.parse(localStorage.getItem("cl.portfolio") ?? "null")); })
      .catch((e: Error) => { if (alive) setErr(e.message); });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const save = async (asNew: boolean) => {
    setMsg(null); setErr(null);
    try {
      const body = { name: name || "My portfolio", holdings: rows.filter((x) => x.ticker) };
      const p = asNew || !activeId ? await api.post<SavedPortfolio>("/portfolios", body) : await api.put<SavedPortfolio>(`/portfolios/${activeId}`, body);
      setMsg(`Saved "${p.name}"`); await load(p.id);
    } catch (e) { setErr((e as Error).message); }
  };
  const remove = async () => {
    if (!activeId || !confirm(`Delete portfolio "${name}"? This cannot be undone.`)) return;
    await api.del(`/portfolios/${activeId}`); setActiveId(null); setRes(null); await load(-1);
  };

  const s = res?.summary;
  const [period, setPeriod] = useState<"1Y" | "3Y" | "ALL">("ALL");
  const [editOpen, setEditOpen] = useState<boolean | null>(null);
  const showEditor = editOpen ?? !res;
  // Rebase the growth-of-100 series and recompute drawdown over the selected window.
  const perf = useMemo(() => {
    if (!res) return [];
    let p = res.performance;
    if (period !== "ALL") { const n = period === "1Y" ? 252 : 756; p = p.slice(-(n + 1)); }
    if (p.length > 800) p = p.filter((_, i, a) => i % 2 === 0 || i === a.length - 1);
    const b0 = p[0]?.portfolio ?? 1, m0 = p[0]?.benchmark ?? 1;
    let peak = -Infinity;
    return p.map((x) => {
      const port = (x.portfolio / b0) * 100; peak = Math.max(peak, port);
      return { date: x.date, portfolio: port, benchmark: (x.benchmark / m0) * 100, drawdown: port / peak - 1 };
    });
  }, [res, period]);
  const axis = useMemo(() => timeAxis(perf.map((p) => p.date)), [perf]);
  const lastP = perf[perf.length - 1];
  const contribSorted = res ? [...res.positions].sort((a, b) => b.contribution_to_return - a.contribution_to_return) : [];
  type Pos = Analysis["positions"][number];
  const posCols: Column<Pos>[] = [
    { key: "t", label: "Ticker", sort: (p) => p.ticker, render: (p) => <span className="num font-semibold text-fg">{p.ticker}</span> },
    { key: "sector", label: "Sector", sort: (p) => p.sector, render: (p) => <span className="text-muted">{p.sector}</span>, className: "hidden lg:table-cell" },
    { key: "sh", label: "Shares", align: "right", sort: (p) => p.shares_current, render: (p) => <>{num(p.shares_current)}{p.shares_current !== p.shares_entered && <span className="ml-1 text-[10.5px] text-faint" title="Split-adjusted">({num(p.shares_entered)} entered)</span>}</> },
    { key: "cost", label: "Cost", align: "right", sort: (p) => p.cost_basis, render: (p) => usd0(p.cost_basis) },
    { key: "px", label: "Price", align: "right", sort: (p) => p.last_price, render: (p) => usd(p.last_price) },
    { key: "mv", label: "Market value", align: "right", sort: (p) => p.market_value, render: (p) => usd0(p.market_value) },
    { key: "div", label: "Dividends", align: "right", sort: (p) => p.dividends_received, render: (p) => usd0(p.dividends_received) },
    { key: "pl", label: "Total P&L", align: "right", sort: (p) => p.total_pl, render: (p) => <span className={p.total_pl >= 0 ? "text-pos" : "text-neg"}>{usd0(p.total_pl)}</span> },
    { key: "ret", label: "Return", align: "right", sort: (p) => p.total_return, render: (p) => <Delta value={p.total_return} digits={1} arrow={false} className="justify-end" /> },
    { key: "w", label: "Weight", align: "right", sort: (p) => p.weight, render: (p) => (
      <span className="inline-flex items-center gap-2"><span className="hidden h-1 w-12 overflow-hidden rounded-full bg-panel-3 sm:inline-block"><span className="block h-full bg-accent/70" style={{ width: `${Math.min(100, p.weight * 100 / Math.max(...res!.positions.map((x) => x.weight)))}%` }} /></span>{pct(p.weight)}</span>) },
  ];
  const ttDate = (l: unknown) => String(l);
  return (
    <>
      <PageHeader title="Portfolio analytics"
        description="Time-weighted returns against a benchmark. Splits adjust share counts, dividends accumulate as cash, and short data gaps are forward-filled (disclosed below).">
        {list && (
          <select aria-label="Saved portfolios" value={activeId ?? ""} onChange={(e) => { const p = list.find((x) => x.id === Number(e.target.value)); if (p) { setActiveId(p.id); setName(p.name); setRows(p.holdings); run(p.holdings); } }}
            className={clsx(fieldCls, "h-7")}>
            {activeId === null && <option value="">Unsaved portfolio</option>}
            {list.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        )}
        <Button variant="outline" size="sm" onClick={() => setEditOpen(!showEditor)} aria-expanded={showEditor}><Pencil size={12} /> {showEditor ? "Hide holdings" : "Edit holdings"}</Button>
        <Button variant="outline" size="sm" onClick={() => { setActiveId(null); setName("New portfolio"); setRows([blank()]); setRes(null); setEditOpen(true); }}><Plus size={13} /> New</Button>
      </PageHeader>

      {showEditor && (
        <Card title={<span className="flex items-center gap-2">Holdings <ChevronDown size={13} className="text-muted" /></span>} className="mb-3" bodyClass="p-0"
          actions={<>
            <input aria-label="Portfolio name" value={name} onChange={(e) => setName(e.target.value)} className={clsx(fieldCls, "h-7 w-52")} />
            <Button size="sm" onClick={() => run()} disabled={busy}><Play size={12} /> {busy ? "Analyzing…" : "Run analysis"}</Button>
            <Button variant="outline" size="sm" onClick={() => save(false)}><Save size={13} /> {activeId ? "Save" : "Save portfolio"}</Button>
            {activeId && <Button variant="outline" size="sm" onClick={() => save(true)}>Save as new</Button>}
            {activeId && <Button variant="ghost" size="sm" onClick={remove} className="text-neg hover:text-neg"><Trash2 size={13} /> Delete</Button>}
          </>}>
          <HoldingsEditor rows={rows} onChange={setRows} />
          {(msg || err) && <div className="border-t border-line px-3 py-2">{msg && <p className="text-[12px] text-pos">{msg}</p>}{err && <ErrorState message={err} />}</div>}
        </Card>
      )}
      {!showEditor && err && <div className="mb-3"><ErrorState message={err} /></div>}

      {!res ? (busy ? <Loading rows={6} label="Running analytics…" /> : <Notice>Add holdings and run the analysis.</Notice>) : (
        <div className={clsx("space-y-3 transition-opacity", busy && "opacity-60")}>
          <StatGrid className="grid-cols-2 sm:grid-cols-4 xl:grid-cols-7">
            <Stat label="Total value" value={usd0(s!.total_value as number)} sub={`incl. ${usd0(s!.cash_from_dividends as number)} dividends`} className="border-l-2 border-l-accent" />
            <Stat label="Total P&L" value={<span className={(s!.total_pl as number) >= 0 ? "text-pos" : "text-neg"}>{usd0(s!.total_pl as number)}</span>} sub={`cost basis ${usd0(s!.cost_basis as number)}`} />
            <Stat label="Total return" value={<Delta value={s!.total_return as number} digits={1} />} hint="(market value + dividends − cost) / cost" sub="on cost basis" />
            <Stat label="TWR" value={<Delta value={s!.time_weighted_return as number} digits={1} arrow={false} />} sub={<>bmk <Delta value={s!.benchmark_return as number} digits={1} arrow={false} /></>} hint="Time-weighted return removes the effect of purchase timing" />
            <Stat label="Ann. return" hint="Annualized (geometric) return" value={pct(s!.annualized_return as number)} sub={`bmk ${pct(s!.benchmark_annualized_return as number)}`} />
            <Stat label="Ann. volatility" hint="Annualized standard deviation of daily returns" value={pct(s!.annualized_volatility as number)} sub={`bmk ${pct(s!.benchmark_volatility as number)}`} />
            <Stat label="Max drawdown" value={<span className="text-neg">{pct(s!.max_drawdown as number)}</span>} sub={`${monthYear(String(s!.max_drawdown_peak))} → ${monthYear(String(s!.max_drawdown_trough))}`} hint={`Peak ${s!.max_drawdown_peak} → trough ${s!.max_drawdown_trough}`} />
            <Stat label="Sharpe ratio" value={num(s!.sharpe_ratio as number, 2)} hint="Annualized excess return / volatility" sub={`rf ${pct(s?.risk_free_rate as number)}`} />
            <Stat label="Sortino ratio" value={num(s!.sortino_ratio as number, 2)} sub="downside deviation" />
            <Stat label="Beta" value={num(s!.beta as number, 2)} hint="OLS slope of daily excess returns vs benchmark" sub={`vs ${res.benchmark.ticker}`} />
            <Stat label="Alpha (Jensen)" value={<Delta value={s!.alpha_annualized as number} digits={1} arrow={false} />} hint="Annualized regression intercept" sub="annualized" />
            <Stat label="Tracking error" value={pct(s!.tracking_error as number)} sub="annualized" />
            <Stat label="Information ratio" value={num(s!.information_ratio as number, 2)} sub="active return / TE" />
            <Stat label="Correlation to bmk" value={num(s!.correlation_to_benchmark as number, 2)} sub={`${s!.observations} daily obs.`} />
          </StatGrid>

          {mounted && (
            <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_380px]">
              <Card title="Performance vs benchmark" subtitle={`Growth of 100, time-weighted, dividends included · ${res.is_demo ? "demo data · " : ""}${s?.start_date} → ${s?.end_date}`}
                actions={<Segmented ariaLabel="Period" value={period} onChange={setPeriod} options={[{ value: "1Y", label: "1Y" }, { value: "3Y", label: "3Y" }, { value: "ALL", label: "Since inception" }]} />}>
                <div className="mb-1 flex flex-wrap gap-x-4 gap-y-1">
                  <LegendDot line color={SERIES[0]} label={<>Portfolio <span className="num text-fg">{lastP ? num(lastP.portfolio, 1) : ""}</span></>} />
                  <LegendDot line color={SERIES[1]} label={<>{res.benchmark.name} <span className="num text-fg">{lastP ? num(lastP.benchmark, 1) : ""}</span></>} />
                </div>
                <ResponsiveContainer width="100%" height={230}>
                  <LineChart data={perf} syncId="pf">
                    <CartesianGrid {...gridProps} /><XAxis dataKey="date" {...axisProps} ticks={axis.ticks} interval="preserveStartEnd" minTickGap={18} tickFormatter={axis.format} />
                    <YAxis {...axisProps} width={40} orientation="right" domain={["auto", "auto"]} />
                    <ReferenceLine y={100} stroke="var(--border-strong)" />
                    <Tooltip {...tooltipStyle} labelFormatter={ttDate} formatter={(v, n) => [num(Number(v), 1), String(n)]} />
                    <Line dataKey="portfolio" name="Portfolio" stroke={SERIES[0]} strokeWidth={1.75} dot={false} isAnimationActive={false} />
                    <Line dataKey="benchmark" name={res.benchmark.name} stroke={SERIES[1]} strokeWidth={1.75} dot={false} isAnimationActive={false} />
                  </LineChart>
                </ResponsiveContainer>
                <div className="mt-2 text-[11px] font-medium uppercase tracking-[0.05em] text-muted">Drawdown from running peak</div>
                <ResponsiveContainer width="100%" height={90}>
                  <AreaChart data={perf} syncId="pf">
                    <XAxis dataKey="date" hide /><YAxis {...axisProps} width={40} orientation="right" tickFormatter={(v) => `${(Number(v) * 100).toFixed(0)}%`} />
                    <Tooltip {...tooltipStyle} labelFormatter={ttDate} formatter={(v) => [pct(Number(v)), "Drawdown"]} />
                    <Area dataKey="drawdown" stroke="var(--down)" fill="var(--down)" fillOpacity={0.15} strokeWidth={1.25} isAnimationActive={false} />
                  </AreaChart>
                </ResponsiveContainer>
              </Card>
              <div className="space-y-3">
                <Card title="Sector allocation" subtitle="By current market value">
                  <ResponsiveContainer width="100%" height={Math.max(120, res.sector_allocation.length * 26)}>
                    <BarChart data={res.sector_allocation} layout="vertical" margin={{ right: 44, left: 0 }}>
                      <XAxis type="number" hide domain={[0, "dataMax"]} /><YAxis type="category" dataKey="sector" {...axisProps} width={150} tick={textTick} />
                      <Tooltip {...tooltipStyle} cursor={{ fill: "var(--row-hover)" }} formatter={(v) => [pct(Number(v)), "Weight"]} />
                      <Bar dataKey="weight" fill={SERIES[0]} radius={[0, 2, 2, 0]} barSize={12} isAnimationActive={false}>
                        <LabelList dataKey="weight" position="right" formatter={(v: unknown) => pct(Number(v))} fill="var(--fg-2)" fontSize={11} />
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </Card>
                <Card title="Contribution to total return" subtitle="Position P&L incl. dividends ÷ total cost basis">
                  <ResponsiveContainer width="100%" height={Math.max(120, res.positions.length * 22)}>
                    <BarChart data={contribSorted} layout="vertical" margin={{ right: 50 }}>
                      <XAxis type="number" hide /><YAxis type="category" dataKey="ticker" {...axisProps} width={46} tick={{ fill: "var(--fg-2)", fontSize: 11 }} />
                      <ReferenceLine x={0} stroke="var(--border-strong)" />
                      <Tooltip cursor={{ fill: "var(--row-hover)" }} content={({ active, payload }) => {
                        const p = payload?.[0]?.payload as Pos | undefined;
                        return active && p ? <TipCard title={p.ticker}><div>Contribution {signedPct(p.contribution_to_return)}</div><div>P&L {usd0(p.total_pl)}</div></TipCard> : null;
                      }} />
                      <Bar dataKey="contribution_to_return" radius={2} barSize={11} isAnimationActive={false}>
                        {contribSorted.map((p) => <Cell key={p.ticker} fill={p.contribution_to_return >= 0 ? "var(--up)" : "var(--down)"} />)}
                        <LabelList dataKey="contribution_to_return" position="right" formatter={(v: unknown) => signedPct(Number(v))} fill="var(--fg-2)" fontSize={10.5} />
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </Card>
              </div>
            </div>
          )}

          <Card title="Positions" subtitle="Click a header to sort" bodyClass="p-0">
            <DataTable rows={res.positions} columns={posCols} rowKey={(p) => p.ticker + p.purchase_date} initialSort={{ key: "mv", dir: -1 }} ariaLabel="Positions" />
          </Card>

          <div className="grid gap-3 xl:grid-cols-2">
            <Card title="Asset correlation matrix" subtitle="Daily total returns, pairwise over overlapping history (min 60 days) · blue positive, red negative">
              <Heatmap rowLabels={res.correlation.tickers} colLabels={res.correlation.tickers} values={res.correlation.matrix} center={0} format={(v) => (v === null ? "—" : v.toFixed(2))} />
            </Card>
            <Card title="Data handling & quality">
              <ul className="space-y-1.5 text-[12px] text-fg-2">
                {res.data_quality.warnings.map((w) => <li key={w} className="text-warn-fg">• {w}</li>)}
                {Object.entries(res.data_quality.forward_filled).filter(([, n]) => n > 0).map(([t, n]) => <li key={t}>• <span className="num">{t}</span>: {n} missing trading day(s) forward-filled (max 5-day gap)</li>)}
                {Object.entries(res.data_quality.first_dates).map(([t, d]) => <li key={t} className="text-muted">• <span className="num">{t}</span>: price history starts <span className="num">{d}</span></li>)}
                <li className="text-muted">• Benchmark total-return series aligned to the portfolio&apos;s trading dates; holdings enter on their purchase date (time-weighted).</li>
              </ul>
            </Card>
          </div>
        </div>
      )}
    </>
  );
}
