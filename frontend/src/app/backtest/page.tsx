"use client";
import clsx from "clsx";
import { Play, Plus, RotateCcw, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Area, AreaChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { axisProps, gridProps, LegendDot, perfColor, SERIES, TipCard, useMounted } from "@/components/charts/common";
import { Heatmap } from "@/components/charts/Heatmap";
import { Badge, Button, Card, DataTable, ErrorState, fieldCls, Loading, Notice, PageHeader, Segmented, Stat, StatGrid, type Column } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { BT_FIELDS, fmtBt, type BacktestOut, type BtDefaults, type BtRequest, type BtTrade } from "@/lib/backtest";
import { num, pct, signedPct, timeAxis, usd } from "@/lib/format";
import { useApi, useLocalStorage } from "@/lib/hooks";
import type { Filter } from "@/lib/screener";

const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const STRATEGY_HELP: Record<string, string> = {
  buy_hold: "Buys the universe in equal weights on the first day and never trades again; weights drift with prices.",
  equal_weight: "Resets every security to the same weight on each rebalance date.",
  market_cap: "Weights by point-in-time market cap: diluted shares from the latest filed 10-K × that day's price.",
  ma_crossover: "Each security gets an equal 1/N sleeve, held while its fast moving average is above its slow one and in cash otherwise.",
  momentum: "Holds the top N by 12-1 month total return (the last month is skipped to avoid short-term reversal).",
  value: "Holds the top N by earnings yield (filed diluted EPS ÷ price), positive earners only.",
  growth: "Holds the top N by revenue growth between the last two filed 10-Ks.",
  dividend: "Holds the top N by trailing-12-month dividend yield, payers only.",
  screen: "Holds every security that passes all filters on the rebalance date, equally weighted. Uses only data available that day.",
};
const ROLL: { value: "ret" | "vol" | "sharpe" | "beta"; label: string }[] = [
  { value: "ret", label: "12M return" }, { value: "vol", label: "Volatility" }, { value: "sharpe", label: "Sharpe" }, { value: "beta", label: "Beta" }];

export default function BacktestPage() {
  const { data: defs, error, reload } = useApi<BtDefaults>("/backtest/defaults");
  if (error) return <><PageHeader title="Strategy backtester" /><ErrorState message={error} onRetry={reload} /></>;
  if (!defs) return <><PageHeader title="Strategy backtester" /><Loading rows={8} /></>;
  return <Backtester defs={defs} />;
}

function Backtester({ defs }: { defs: BtDefaults }) {
  const initial: BtRequest = { strategy: "momentum", tickers: defs.universe, benchmark: defs.benchmark, start: defs.data_start, end: "",
    initial_capital: 100_000, rebalance: "monthly", cost_bps: 10, max_weight: 0.35, cash_weight: 0, cash_rate: 0, top_n: 5, fast: 50, slow: 200,
    filters: [{ field: "pe", op: "<=", value: 25 }, { field: "momentum_12_1", op: ">=", value: 0 }] };
  const [req, setReq] = useLocalStorage<BtRequest>(`cl.bt.${defs.is_demo ? "demo" : "live"}`, initial);
  const [universeText, setUniverseText] = useState(req.tickers.join(", "));
  const [res, setRes] = useState<{ out: BacktestOut | null; err: string | null; running: boolean; ran: string }>({ out: null, err: null, running: false, ran: "" });
  const set = <K extends keyof BtRequest>(k: K, v: BtRequest[K]) => setReq({ ...req, [k]: v });

  const run = (r: BtRequest = req) => {
    const tickers = universeText.split(/[\s,]+/).map((t) => t.trim().toUpperCase()).filter(Boolean);
    const body = { ...r, tickers, start: r.start || null, end: r.end || null };
    setReq({ ...r, tickers });
    setRes((s) => ({ ...s, running: true, err: null }));
    api.post<BacktestOut>("/backtest", body)
      .then((out) => setRes({ out, err: null, running: false, ran: JSON.stringify(body) }))
      .catch((e: ApiError) => setRes((s) => ({ ...s, err: e.message, running: false })));
  };
  // Run once on first view. The timer callback (not the effect body) sets state.
  useEffect(() => {
    const t = setTimeout(() => run(), 0);
    return () => clearTimeout(t);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const out = res.out;
  const stale = out && res.ran && JSON.stringify({ ...req, tickers: universeText.split(/[\s,]+/).map((t) => t.trim().toUpperCase()).filter(Boolean), start: req.start || null, end: req.end || null }) !== res.ran;

  return (
    <>
      <PageHeader title="Strategy backtester" meta={defs.is_demo ? <Badge tone="warn">DEMO DATA</Badge> : <Badge tone="accent">Tiingo · SEC EDGAR</Badge>}
        description="Signals use only information available at each day's close and trade at the next close. Fundamentals are 10-K values as originally filed, used from their filing date." />
      <div className="grid gap-3 xl:grid-cols-[300px_minmax(0,1fr)]">
        <div className="grid content-start gap-3 md:grid-cols-3 xl:grid-cols-1">
          <Card title="Strategy" subtitle={STRATEGY_HELP[req.strategy]} bodyClass="space-y-3 p-3.5">
            <select aria-label="Strategy" value={req.strategy} onChange={(e) => set("strategy", e.target.value)} className={clsx(fieldCls, "h-8 w-full")}>
              {defs.strategies.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
            {["momentum", "value", "growth", "dividend"].includes(req.strategy) && (
              <Field label="Holdings (top N)"><input type="number" min={1} max={30} value={req.top_n} onChange={(e) => set("top_n", Math.max(1, +e.target.value || 1))} className={clsx(fieldCls, "num h-7 w-20 text-right")} /></Field>
            )}
            {req.strategy === "ma_crossover" && (
              <div className="grid grid-cols-2 gap-2">
                <Field label="Fast SMA (days)"><input type="number" min={2} value={req.fast} onChange={(e) => set("fast", +e.target.value || 2)} className={clsx(fieldCls, "num h-7 w-full text-right")} /></Field>
                <Field label="Slow SMA (days)"><input type="number" min={3} value={req.slow} onChange={(e) => set("slow", +e.target.value || 3)} className={clsx(fieldCls, "num h-7 w-full text-right")} /></Field>
              </div>
            )}
            {req.strategy === "screen" && <ScreenEditor filters={req.filters} onChange={(f) => set("filters", f)} fields={defs.screen_fields} />}
          </Card>

          <Card title="Universe & period" bodyClass="space-y-3 p-3.5">
            <Field label={`Tickers (${universeText.split(/[\s,]+/).filter(Boolean).length}, max ${defs.max_tickers})`}
              action={<button className="inline-flex items-center gap-1 text-[11px] text-muted hover:text-fg" onClick={() => setUniverseText(defs.universe.join(", "))}><RotateCcw size={11} />Default</button>}>
              <textarea aria-label="Tickers" rows={3} value={universeText} onChange={(e) => setUniverseText(e.target.value)} className={clsx(fieldCls, "num w-full py-1.5 text-[12px] leading-snug")} />
            </Field>
            <div className="grid grid-cols-[repeat(auto-fit,minmax(8.5rem,1fr))] gap-2">
              <Field label="Start"><input type="date" min={defs.data_start} value={req.start} onChange={(e) => set("start", e.target.value)} className={clsx(fieldCls, "num h-7 w-full px-1.5 text-[12px]")} /></Field>
              <Field label="End"><input type="date" value={req.end} onChange={(e) => set("end", e.target.value)} className={clsx(fieldCls, "num h-7 w-full px-1.5 text-[12px]")} /></Field>
              <Field label="Benchmark"><input value={req.benchmark} onChange={(e) => set("benchmark", e.target.value.toUpperCase())} className={clsx(fieldCls, "num h-7 w-full uppercase")} /></Field>
              <Field label="Initial capital"><input type="number" min={1} value={req.initial_capital} onChange={(e) => set("initial_capital", +e.target.value || 1)} className={clsx(fieldCls, "num h-7 w-full text-right")} /></Field>
            </div>
          </Card>

          <Card title="Portfolio rules" bodyClass="space-y-3 p-3.5">
            <Field label="Rebalancing">
              <select aria-label="Rebalancing" value={req.rebalance} onChange={(e) => set("rebalance", e.target.value)} disabled={req.strategy === "buy_hold"} className={clsx(fieldCls, "h-7 w-full capitalize")}>
                {defs.frequencies.map((f) => <option key={f} value={f}>{f}</option>)}
              </select>
            </Field>
            <div className="grid grid-cols-2 gap-2">
              <Field label="Costs (bp per trade)"><input type="number" min={0} step={1} value={req.cost_bps} onChange={(e) => set("cost_bps", Math.max(0, +e.target.value))} className={clsx(fieldCls, "num h-7 w-full text-right")} /></Field>
              <Field label="Max position (%)"><input type="number" min={1} max={100} value={Math.round(req.max_weight * 1000) / 10} onChange={(e) => set("max_weight", Math.min(1, Math.max(0.01, +e.target.value / 100)))} className={clsx(fieldCls, "num h-7 w-full text-right")} /></Field>
              <Field label="Cash held (%)"><input type="number" min={0} max={99} value={Math.round(req.cash_weight * 1000) / 10} onChange={(e) => set("cash_weight", Math.min(0.99, Math.max(0, +e.target.value / 100)))} className={clsx(fieldCls, "num h-7 w-full text-right")} /></Field>
              <Field label="Cash yield (%/yr)"><input type="number" min={0} max={20} step={0.25} value={Math.round(req.cash_rate * 10000) / 100} onChange={(e) => set("cash_rate", Math.min(0.2, Math.max(0, +e.target.value / 100)))} className={clsx(fieldCls, "num h-7 w-full text-right")} /></Field>
            </div>
            <Button className="w-full justify-center" onClick={() => run()} disabled={res.running}><Play size={13} />{res.running ? "Running…" : stale ? "Run with new settings" : "Run backtest"}</Button>
          </Card>
        </div>

        <div className="min-w-0 space-y-3">
          {res.err && <ErrorState message={res.err} />}
          {!out && !res.err && <Loading label="Running backtest…" rows={10} />}
          {out && <Results out={out} stale={!!stale} running={res.running} />}
        </div>
      </div>
    </>
  );
}

function Field({ label, children, action }: { label: string; children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <label className="block min-w-0">
      <span className="mb-1 flex items-center justify-between"><span className="t-label">{label}</span>{action}</span>
      {children}
    </label>
  );
}

function ScreenEditor({ filters, onChange, fields }: { filters: Filter[]; onChange: (f: Filter[]) => void; fields: string[] }) {
  return (
    <div className="space-y-1.5">
      <div className="t-label">Filters (all must pass)</div>
      {filters.map((f, i) => {
        const meta = BT_FIELDS[f.field];
        const factor = meta?.pct ? 0.01 : meta?.bn ? 1000 : 1;
        return (
          <div key={i} className="flex items-center gap-1">
            <select aria-label="Metric" value={f.field} onChange={(e) => onChange(filters.map((x, j) => (j === i ? { ...x, field: e.target.value, value: null } : x)))} className={clsx(fieldCls, "h-7 min-w-0 flex-1")}>
              {fields.map((k) => <option key={k} value={k}>{BT_FIELDS[k]?.label ?? k}</option>)}
            </select>
            <select aria-label="Operator" value={f.op} onChange={(e) => onChange(filters.map((x, j) => (j === i ? { ...x, op: e.target.value as Filter["op"] } : x)))} className={clsx(fieldCls, "h-7 w-11 px-1")}>
              {[">=", "<=", ">", "<"].map((o) => <option key={o} value={o}>{o.replace(">=", "≥").replace("<=", "≤")}</option>)}
            </select>
            <span className="relative">
              <input type="number" step="any" aria-label="Threshold" className={clsx(fieldCls, "num h-7 w-[70px] pr-6 text-right")}
                value={f.value === null || f.value === undefined ? "" : +((f.value as number) / factor).toPrecision(8)}
                onChange={(e) => onChange(filters.map((x, j) => (j === i ? { ...x, value: e.target.value === "" ? null : +e.target.value * factor } : x)))} />
              <span className="pointer-events-none absolute right-1.5 top-1/2 -translate-y-1/2 text-[10.5px] text-faint">{meta?.pct ? "%" : meta?.bn ? "bn" : "x"}</span>
            </span>
            <button aria-label="Remove filter" onClick={() => onChange(filters.filter((_, j) => j !== i))} className="text-faint hover:text-neg"><X size={13} /></button>
          </div>
        );
      })}
      <Button size="sm" variant="ghost" onClick={() => onChange([...filters, { field: "pe", op: "<=", value: null }])}><Plus size={12} />Add filter</Button>
    </div>
  );
}

function Results({ out, stale, running }: { out: BacktestOut; stale: boolean; running: boolean }) {
  const mounted = useMounted();
  const [roll, setRoll] = useState<(typeof ROLL)[number]["value"]>("ret");
  const [showTrades, setShowTrades] = useState(50);
  const m = out.metrics;
  const eq = out.equity;
  const axis = timeAxis(eq.map((e) => e.date));
  const raxis = timeAxis(out.rolling.map((e) => e.date));
  const years = [...new Set(out.monthly.map((x) => x.year))];
  const grid = years.map((y) => MON.map((_, i) => out.monthly.find((x) => x.year === y && x.month === i + 1)?.portfolio ?? null));
  const tradeCols: Column<BtTrade>[] = [
    { key: "date", label: "Date", sort: (t) => t.date, render: (t) => <span className="num">{t.date}</span> },
    { key: "ticker", label: "Ticker", sort: (t) => t.ticker, render: (t) => <span className="num font-semibold">{t.ticker}</span> },
    { key: "side", label: "Side", sort: (t) => t.side, render: (t) => <span className={t.side === "BUY" ? "text-pos" : "text-neg"}>{t.side}</span> },
    { key: "value", label: "Amount", align: "right", sort: (t) => t.value, render: (t) => usd(t.value, 0) },
    { key: "price", label: "Close", align: "right", sort: (t) => t.price, render: (t) => usd(t.price) },
    { key: "w", label: "Weight after", align: "right", sort: (t) => t.weight_after, render: (t) => pct(t.weight_after) },
  ];
  return (
    <div className={clsx("space-y-3 transition-opacity", (stale || running) && "opacity-60")}>
      <Notice tone={out.is_demo ? "warn" : "info"}>
        <b>{out.config.strategy_name}</b>, {m.start} to {m.end} ({m.years.toFixed(1)} years), {out.universe.length} securities vs {out.benchmark}. {out.reliability}
        {out.warnings.map((w) => <span key={w} className="block">{w}</span>)}
        {out.skipped.length > 0 && <span className="block">Left out (no data): {out.skipped.map((s) => `${s.ticker} (${s.reason.split(".")[0]})`).join(", ")}.</span>}
        {stale && <span className="block font-medium">Settings changed: run again to update.</span>}
      </Notice>

      <StatGrid className="grid-cols-2 sm:grid-cols-4 2xl:grid-cols-8">
        <Stat size="lg" label="Final value" value={usd(m.final_value, 0)} sub={`${out.benchmark} ${usd(m.benchmark_final_value, 0)}`} />
        <Stat size="lg" label="Cumulative return" value={signedPct(m.cumulative_return)} tone={m.cumulative_return >= 0 ? "text-pos" : "text-neg"} sub={`${out.benchmark} ${signedPct(m.benchmark_cumulative_return)}`} />
        <Stat size="lg" label="Annualized return" value={signedPct(m.annualized_return)} sub={`${out.benchmark} ${signedPct(m.benchmark_annualized_return)}`} />
        <Stat size="lg" label="Ann. volatility" value={pct(m.annualized_volatility)} sub={`${out.benchmark} ${pct(m.benchmark_volatility)}`} />
        <Stat size="lg" label="Sharpe" value={fmtBt(m.sharpe_ratio)} sub={`Sortino ${fmtBt(m.sortino_ratio)}`} hint={`Excess return over a ${pct(m.risk_free_rate)} risk-free rate per unit of volatility`} />
        <Stat size="lg" label="Max drawdown" value={pct(m.max_drawdown)} tone="text-neg" sub={`${out.benchmark} ${pct(m.benchmark_max_drawdown)}`} hint={`Peak ${m.max_drawdown_peak}, trough ${m.max_drawdown_trough}, ${m.max_drawdown_recovery ? `recovered ${m.max_drawdown_recovery}` : "not yet recovered"}`} />
        <Stat size="lg" label="Beta / alpha" value={fmtBt(m.beta)} sub={`α ${signedPct(m.alpha_annualized)} /yr`} hint="OLS beta of daily excess returns; Jensen's alpha annualized" />
        <Stat size="lg" label="Tracking error" value={pct(m.tracking_error)} sub={`IR ${fmtBt(m.information_ratio)}`} />
      </StatGrid>

      <Card title="Equity curve" subtitle={`Growth of ${usd(m.initial_capital, 0)}, total return after costs · drawdown below`} bodyClass="p-3.5 pt-2">
        <div className="mb-1 flex flex-wrap gap-x-4 gap-y-1"><LegendDot line color={SERIES[0]} label="Strategy" /><LegendDot line color={SERIES[1]} label={`${out.benchmark} (buy and hold)`} /></div>
        {mounted && (
          <>
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={eq} syncId="bt" margin={{ top: 4, right: 0, bottom: 0, left: 0 }}>
                <CartesianGrid {...gridProps} />
                <XAxis dataKey="date" {...axisProps} ticks={axis.ticks} tickFormatter={axis.format} />
                <YAxis {...axisProps} width={56} orientation="right" domain={["auto", "auto"]} tickFormatter={(v) => `$${(Number(v) / 1000).toFixed(0)}k`} />
                <Tooltip cursor={{ stroke: "var(--faint)", strokeDasharray: "3 3" }} content={({ active, payload, label }) => {
                  const p = payload?.[0]?.payload as BacktestOut["equity"][number] | undefined;
                  return active && p ? (
                    <TipCard title={String(label)}>
                      <div className="flex justify-between gap-4"><span>Strategy</span><b>{usd(p.portfolio, 0)}</b></div>
                      <div className="flex justify-between gap-4"><span>{out.benchmark}</span><b>{usd(p.benchmark, 0)}</b></div>
                      <div className="flex justify-between gap-4 text-muted"><span>Holdings / cash</span><span>{p.holdings} · {pct(p.cash_weight)}</span></div>
                    </TipCard>
                  ) : null;
                }} />
                <Line dataKey="portfolio" stroke={SERIES[0]} strokeWidth={1.75} dot={false} isAnimationActive={false} />
                <Line dataKey="benchmark" stroke={SERIES[1]} strokeWidth={1.5} dot={false} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
            <ResponsiveContainer width="100%" height={100}>
              <AreaChart data={eq} syncId="bt" margin={{ top: 6, right: 0, bottom: 0, left: 0 }}>
                <XAxis dataKey="date" hide />
                <YAxis {...axisProps} width={56} orientation="right" tickFormatter={(v) => `${(Number(v) * 100).toFixed(0)}%`} />
                <Tooltip content={({ active, payload, label }) => {
                  const p = payload?.[0]?.payload as BacktestOut["equity"][number] | undefined;
                  return active && p ? <TipCard title={String(label)}><div>Strategy {pct(p.drawdown)}</div><div className="text-muted">{out.benchmark} {pct(p.benchmark_drawdown)}</div></TipCard> : null;
                }} />
                <Area dataKey="benchmark_drawdown" stroke={SERIES[1]} fill="none" strokeWidth={1} strokeDasharray="3 2" isAnimationActive={false} />
                <Area dataKey="drawdown" stroke="var(--down)" fill="var(--down)" fillOpacity={0.15} strokeWidth={1.25} isAnimationActive={false} />
              </AreaChart>
            </ResponsiveContainer>
          </>
        )}
      </Card>

      <div className="grid gap-3 2xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <Card title="Monthly returns" subtitle="Strategy total return by calendar month · the year column compares with the benchmark">
          <div className="grid gap-3 2xl:grid-cols-[minmax(0,1fr)_150px]">
            <Heatmap rowLabels={years.map(String)} colLabels={MON} values={grid} color={perfColor} format={(v) => (v === null ? "" : (v * 100).toFixed(1))} />
            <table className="tbl dense self-start">
              <thead><tr><th>Year</th><th className="text-right">Strat.</th><th className="text-right">{out.benchmark}</th></tr></thead>
              <tbody>{out.annual.map((y) => (
                <tr key={y.year} title={y.partial ? "Partial year" : undefined}>
                  <td className="num">{y.year}{y.partial && <span className="text-faint">*</span>}</td>
                  <td className={clsx("text-right", y.portfolio >= y.benchmark ? "text-pos" : "text-neg")}>{signedPct(y.portfolio)}</td>
                  <td className="text-right text-muted">{signedPct(y.benchmark)}</td>
                </tr>))}</tbody>
            </table>
          </div>
          <p className="mt-2 text-[11.5px] text-muted">Positive months {pct(m.positive_months, 0)} · best {signedPct(m.best_month)} · worst {signedPct(m.worst_month)}{out.annual.some((y) => y.partial) ? " · * partial year" : ""}</p>
        </Card>

        <Card title="Rolling 1-year statistics" subtitle="Trailing 252 trading days, sampled weekly"
          actions={<Segmented ariaLabel="Rolling metric" value={roll} onChange={setRoll} options={ROLL} />}>
          {out.rolling.length && mounted ? (
            <>
              <ResponsiveContainer width="100%" height={240}>
                <LineChart data={out.rolling} margin={{ top: 6, right: 0, bottom: 0, left: 0 }}>
                  <CartesianGrid {...gridProps} />
                  <XAxis dataKey="date" {...axisProps} ticks={raxis.ticks} tickFormatter={raxis.format} />
                  <YAxis {...axisProps} width={48} orientation="right" domain={["auto", "auto"]} tickFormatter={(v) => (roll === "ret" || roll === "vol" ? `${(Number(v) * 100).toFixed(0)}%` : Number(v).toFixed(1))} />
                  <ReferenceLine y={roll === "beta" ? 1 : 0} stroke="var(--border-strong)" />
                  <Tooltip cursor={{ stroke: "var(--faint)", strokeDasharray: "3 3" }} content={({ active, payload, label }) => {
                    const p = payload?.[0]?.payload as BacktestOut["rolling"][number] | undefined;
                    if (!active || !p) return null;
                    const f = (v: number) => (roll === "ret" || roll === "vol" ? pct(v) : num(v, 2));
                    return <TipCard title={String(label)}><div>{ROLL.find((r) => r.value === roll)?.label}: <b>{f(p[roll])}</b></div>{roll === "ret" && <div className="text-muted">{out.benchmark}: {pct(p.bench_ret)}</div>}</TipCard>;
                  }} />
                  <Line dataKey={roll} stroke={SERIES[0]} strokeWidth={1.75} dot={false} isAnimationActive={false} />
                  {roll === "ret" && <Line dataKey="bench_ret" stroke={SERIES[1]} strokeWidth={1.25} dot={false} isAnimationActive={false} />}
                </LineChart>
              </ResponsiveContainer>
              <div className="mt-1 flex gap-4"><LegendDot line color={SERIES[0]} label="Strategy" />{roll === "ret" && <LegendDot line color={SERIES[1]} label={out.benchmark} />}</div>
            </>
          ) : <p className="py-12 text-center text-sm text-muted">Needs more than one year of results.</p>}
        </Card>
      </div>

      <StatGrid className="grid-cols-2 sm:grid-cols-3 xl:grid-cols-6">
        <Stat label="Annual turnover" value={pct(m.annual_turnover, 0)} hint="One-way: half the sum of |weight changes| per rebalance, annualized; excludes the initial purchase" />
        <Stat label="Transaction costs" value={usd(m.total_costs, 0)} sub={`${out.config.cost_bps} bp on ${num(m.trades)} trades`} />
        <Stat label="Rebalances" value={num(m.rebalances)} sub={out.config.strategy === "buy_hold" ? "buy and hold" : out.config.rebalance} />
        <Stat label="Average holdings" value={num(m.average_holdings, 1)} sub={`avg cash ${pct(m.average_cash_weight)}`} />
        <Stat label="Calmar" value={fmtBt(m.calmar_ratio)} hint="Annualized return ÷ |max drawdown|" />
        <Stat label="Correlation" value={fmtBt(m.correlation_to_benchmark)} sub={`${num(m.observations)} daily obs.`} />
      </StatGrid>

      <Card title="Transactions" subtitle={`${num(out.trade_count)} trades${out.trade_count > out.trades.length ? `, latest ${out.trades.length} shown` : ""} · filled at the close`} bodyClass="p-0">
        <DataTable dense rows={out.trades.slice(0, showTrades)} columns={tradeCols} rowKey={(t) => `${t.date}${t.ticker}${t.side}`} ariaLabel="Transactions" />
        {out.trades.length > showTrades && <div className="border-t border-line p-2 text-center"><Button size="sm" variant="ghost" onClick={() => setShowTrades((n) => n + 100)}>Show more</Button></div>}
      </Card>

      <Card title="Method, data and limitations">
        <ul className="space-y-1.5 text-[12px] leading-snug text-fg-2">
          {out.limitations.map((l) => <li key={l}>• {l}</li>)}
          {out.sources.map((s) => <li key={s.name} className="text-muted">• Source: {s.name}. {s.note}</li>)}
        </ul>
      </Card>
    </div>
  );
}
