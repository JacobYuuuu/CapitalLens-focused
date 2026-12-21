"use client";
import clsx from "clsx";
import { useEffect, useMemo, useState } from "react";
import { Area, Bar, BarChart, CartesianGrid, Cell, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { LegendDot, axisProps, gridProps, TipCard, tooltipStyle, useMounted } from "@/components/charts/common";
import { Card, ErrorState, fieldCls, Loading, Notice, NumInput, PageHeader, PctInput, Segmented, Stat, StatGrid, Table } from "@/components/ui";
import { api, type SavedPortfolio } from "@/lib/api";
import { compact, pct, usd } from "@/lib/format";
import { useLivePost, useLocalStorage } from "@/lib/hooks";

/** Trading-day axis: ticks on whole months (21 trading days) for longer horizons. */
const dayTicks = (h: number) => {
  if (h < 42) { const step = Math.max(1, Math.ceil(h / 6)); return Array.from({ length: Math.floor(h / step) + 1 }, (_, i) => i * step); }
  const months = h / 21, step = [1, 2, 3, 6, 12].find((m) => months / m <= 8) ?? 12;
  return Array.from({ length: Math.floor(months / step) + 1 }, (_, i) => Math.round(i * step * 21));
};
const dayLabel = (d: number) => (d === 0 ? "Today" : d % 252 === 0 ? `${d / 252}Y` : d % 21 === 0 ? `${d / 21}M` : `${d}d`);
const ordinal = (n: number) => `${n}${n % 10 === 1 && n !== 11 ? "st" : n % 10 === 2 && n !== 12 ? "nd" : n % 10 === 3 && n !== 13 ? "rd" : "th"}`;

interface MC {
  inputs: { method: string; n_sims: number; horizon_days: number; initial_value: number; lookback_days: number; seed: number | null; weights: Record<string, number> };
  assumptions: { historical_annual_return: number; historical_annual_volatility: number; simulated_annual_return: number; simulated_annual_volatility: number };
  terminal: { mean: number; median: number; std: number; min: number; max: number; probability_of_loss: number; percentiles: Record<string, number> };
  risk: { confidence: number; var: number; var_pct: number; cvar: number; cvar_pct: number }[];
  fan_chart: { day: number; p5: number; p25: number; p50: number; p75: number; p95: number }[];
  histogram: { bin_start: number; bin_end: number; count: number }[];
  limitations: string[]; is_demo: boolean;
  /** Set when the public demo ran fewer paths than requested. */
  notice?: string | null;
}
type Method = "normal" | "student_t" | "bootstrap";
const HORIZONS: { value: string; label: string; days: number }[] = [
  { value: "21", label: "1M", days: 21 }, { value: "63", label: "3M", days: 63 }, { value: "126", label: "6M", days: 126 },
  { value: "252", label: "1Y", days: 252 }, { value: "756", label: "3Y", days: 756 }, { value: "1260", label: "5Y", days: 1260 },
];

export default function RiskPage() {
  const mounted = useMounted();
  const [list, setList] = useState<SavedPortfolio[] | null>(null);
  const [listErr, setListErr] = useState<string | null>(null);
  const [activeId, setActiveId] = useLocalStorage<number | null>("cl.portfolio", null);
  const [method, setMethod] = useState<Method>("student_t");
  const [horizon, setHorizon] = useState(252);
  const [nSims, setNSims] = useState(10000);
  const [lookback, setLookback] = useState(3);
  const [override, setOverride] = useState(false);
  const [ret, setRet] = useState(0.07);
  const [vol, setVol] = useState(0.18);
  const [seed, setSeed] = useState(42);
  useEffect(() => { api.get<SavedPortfolio[]>("/portfolios").then(setList).catch((e) => setListErr(e.message)); }, []);
  const pf = list?.find((p) => p.id === activeId) ?? list?.[0];
  const body = useMemo(() => pf ? {
    holdings: pf.holdings, horizon_days: horizon, n_sims: nSims, method, lookback_years: lookback, seed,
    annual_return_override: override ? ret : null, annual_vol_override: override ? vol : null,
  } : null, [pf, horizon, nSims, method, lookback, seed, override, ret, vol]);
  const { data: mc, error, loading } = useLivePost<MC>("/montecarlo", body, 350);

  const v0 = mc?.inputs.initial_value ?? 0;
  const horizonDays = mc?.inputs.horizon_days ?? horizon;
  const fan = mc?.fan_chart.map((f) => ({ day: f.day, outer: [f.p5, f.p95], inner: [f.p25, f.p75], median: f.p50 }));
  const var95 = mc?.risk.find((r) => r.confidence === 0.95);
  return (
    <>
      <PageHeader title="Monte Carlo risk simulation"
        meta={mc && <span className="text-[11.5px] text-muted"><span className="num text-fg-2">{mc.inputs.n_sims.toLocaleString()}</span> paths · <span className="num text-fg-2">{mc.inputs.horizon_days}</span> trading days · start <span className="num text-fg-2">{usd(v0, 0)}</span>{mc.is_demo && <span className="ml-2 text-warn-fg">● Demo data</span>}</span>}
        description="Joint return paths for the portfolio's holdings (correlations preserved) to estimate the distribution of future value, Value at Risk and Conditional VaR.">
        {loading && <span className="text-[11px] text-muted">Simulating…</span>}
        {list && (
          <select aria-label="Portfolio" value={pf?.id ?? ""} onChange={(e) => setActiveId(Number(e.target.value))} className={clsx(fieldCls, "h-7")}>
            {list.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        )}
      </PageHeader>
      {listErr && <ErrorState message={listErr} />}
      <div className="grid gap-3 xl:grid-cols-[320px_minmax(0,1fr)]">
        <Card title="Simulation assumptions" subtitle="Results re-run automatically" className="self-start xl:sticky xl:top-[100px]">
          <div className="space-y-3 text-[12px]">
            <div><div className="mb-1 text-[11px] font-medium uppercase tracking-[0.05em] text-muted">Return model</div>
              <Segmented ariaLabel="Method" value={method} onChange={setMethod} options={[{ value: "normal", label: "Normal" }, { value: "student_t", label: "Student-t" }, { value: "bootstrap", label: "Bootstrap" }]} />
              <p className="mt-1.5 text-[11px] leading-snug text-muted">{method === "normal" ? "Multivariate normal log-returns (Cholesky of historical covariance)." : method === "student_t" ? "Fat-tailed multivariate t (ν = 5), same covariance as history." : "Resamples actual historical days, keeping empirical skew and fat tails."}</p>
            </div>
            <div><div className="mb-1 text-[11px] font-medium uppercase tracking-[0.05em] text-muted">Time horizon</div>
              <Segmented ariaLabel="Horizon" value={String(horizon)} onChange={(v) => setHorizon(Number(v))} options={HORIZONS.map((h) => ({ value: h.value, label: h.label }))} />
              <div className="mt-1.5 grid grid-cols-[1fr_96px] items-center gap-2"><span className="text-fg-2">Custom (trading days)</span><NumInput ariaLabel="Horizon days" value={horizon} min={1} onChange={(v) => setHorizon(Math.max(1, Math.min(2520, Math.round(v))))} /></div>
            </div>
            <div className="grid grid-cols-[1fr_96px] items-center gap-2"><span className="text-fg-2">Simulations</span><NumInput ariaLabel="Simulations" value={nSims} step={1000} onChange={(v) => setNSims(Math.max(100, Math.min(50000, Math.round(v))))} /></div>
            <div className="grid grid-cols-[1fr_96px] items-center gap-2"><span className="text-fg-2">Lookback window (years)</span><NumInput ariaLabel="Lookback" value={lookback} step={0.5} onChange={(v) => setLookback(Math.max(0.5, Math.min(10, v)))} /></div>
            <div className="grid grid-cols-[1fr_96px] items-center gap-2"><span className="text-fg-2">Random seed</span><NumInput ariaLabel="Seed" value={seed} onChange={(v) => setSeed(Math.round(v))} /></div>
            <label className="flex cursor-pointer items-center gap-1.5 border-t border-line pt-3 text-fg-2"><input type="checkbox" checked={override} onChange={(e) => setOverride(e.target.checked)} /> Override historical return / volatility</label>
            {override && (
              <div className="space-y-2 rounded-[5px] border border-line bg-panel-2 p-2">
                <div className="grid grid-cols-[1fr_96px] items-center gap-2"><span className="text-fg-2">Expected annual return</span><PctInput ariaLabel="Annual return" value={ret} onChange={setRet} /></div>
                <div className="grid grid-cols-[1fr_96px] items-center gap-2"><span className="text-fg-2">Annual volatility</span><PctInput ariaLabel="Annual volatility" value={vol} onChange={setVol} /></div>
              </div>
            )}
            {mc && (
              <div className="space-y-1 rounded-[5px] border border-line bg-panel-2 px-2.5 py-2 text-[11.5px]">
                <div className="mb-1 text-[11px] font-medium uppercase tracking-[0.05em] text-muted">Calibration</div>
                <div className="flex justify-between"><span className="text-muted">Historical return (ann.)</span><span className="num">{pct(mc.assumptions.historical_annual_return)}</span></div>
                <div className="flex justify-between"><span className="text-muted">Historical volatility (ann.)</span><span className="num">{pct(mc.assumptions.historical_annual_volatility)}</span></div>
                <div className="flex justify-between"><span className="text-muted">Simulated return / vol</span><span className="num">{pct(mc.assumptions.simulated_annual_return)} / {pct(mc.assumptions.simulated_annual_volatility)}</span></div>
                <div className="flex justify-between"><span className="text-muted">Observations used</span><span className="num">{mc.inputs.lookback_days} days</span></div>
              </div>
            )}
          </div>
        </Card>

        <div className="min-w-0 space-y-3">
          {error && <ErrorState message={error} />}
          {mc?.notice && <Notice tone="warn">{mc.notice}</Notice>}
          {!mc ? <Loading rows={8} label="Simulating 10,000 paths…" /> : (
            <div className={clsx("space-y-3 transition-opacity", loading && "opacity-70")}>
              <StatGrid className="grid-cols-2 md:grid-cols-4 2xl:grid-cols-7">
                <Stat label="Expected value" value={usd(mc.terminal.mean, 0)} sub={`median ${usd(mc.terminal.median, 0)}`} />
                <Stat label="Probability of loss" value={pct(mc.terminal.probability_of_loss)} sub="ends below start" />
                {mc.risk.map((r) => [
                  <Stat key={`v${r.confidence}`} label={`VaR ${pct(r.confidence, 0)}`} value={usd(r.var, 0)} tone="text-neg" sub={`${pct(r.var_pct)} of value`} hint={`Loss not exceeded with ${pct(r.confidence, 0)} confidence over the horizon`} />,
                  <Stat key={`c${r.confidence}`} label={`CVaR ${pct(r.confidence, 0)}`} value={usd(r.cvar, 0)} tone="text-neg" sub={`${pct(r.cvar_pct)} of value`} hint="Average loss in the worst tail beyond VaR (expected shortfall)" />,
                ])}
                <Stat label="5th–95th pct" value={`$${compact(mc.terminal.percentiles.p5)} – $${compact(mc.terminal.percentiles.p95)}`} sub="90% forecast range" className="md:col-span-2 2xl:col-span-1" />
              </StatGrid>
              {mounted && (
                <div className="grid gap-3 2xl:grid-cols-2">
                  <Card title="Forecast range over time" subtitle="Shaded: 5th–95th and 25th–75th percentiles; line: median">
                    <ResponsiveContainer width="100%" height={280}>
                      <ComposedChart data={fan}>
                        <CartesianGrid {...gridProps} /><XAxis dataKey="day" type="number" domain={[0, horizonDays]} {...axisProps} ticks={dayTicks(horizonDays)} tickFormatter={dayLabel} />
                        <YAxis {...axisProps} width={56} tickFormatter={(v) => `$${compact(Number(v))}`} domain={["auto", "auto"]} />
                        <Tooltip cursor={{ stroke: "var(--faint)", strokeDasharray: "3 3" }} content={({ active, payload }) => {
                          const f = payload?.[0]?.payload as { day: number; outer: number[]; inner: number[]; median: number } | undefined;
                          if (!active || !f) return null;
                          return (
                            <TipCard title={`Trading day ${f.day}`}>
                              <div className="grid grid-cols-[auto_auto] gap-x-4">
                                <span className="font-sans text-muted">95th</span><span className="text-right">{usd(f.outer[1], 0)}</span>
                                <span className="font-sans text-muted">75th</span><span className="text-right">{usd(f.inner[1], 0)}</span>
                                <span className="font-sans text-fg">Median</span><span className="text-right font-semibold">{usd(f.median, 0)}</span>
                                <span className="font-sans text-muted">25th</span><span className="text-right">{usd(f.inner[0], 0)}</span>
                                <span className="font-sans text-muted">5th</span><span className="text-right">{usd(f.outer[0], 0)}</span>
                              </div>
                            </TipCard>
                          );
                        }} />
                        <Area dataKey="outer" name="5th–95th" stroke="none" fill="var(--s2)" fillOpacity={0.18} isAnimationActive={false} />
                        <Area dataKey="inner" name="25th–75th" stroke="none" fill="var(--s2)" fillOpacity={0.35} isAnimationActive={false} />
                        <Line dataKey="median" name="Median" stroke="var(--s1)" strokeWidth={2} dot={false} isAnimationActive={false} />
                        <ReferenceLine y={v0} stroke="var(--muted)" strokeDasharray="4 3" />
                      </ComposedChart>
                    </ResponsiveContainer>
                    <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11.5px] text-fg-2">
                      <span className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-4 rounded-sm" style={{ background: "var(--s2)", opacity: 0.18 + 0.35 }} /> 25th–75th percentile</span>
                      <span className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-4 rounded-sm" style={{ background: "var(--s2)", opacity: 0.25 }} /> 5th–95th percentile</span>
                      <span className="flex items-center gap-1.5"><span className="inline-block h-0.5 w-4" style={{ background: "var(--s1)" }} /> Median</span>
                      <span className="flex items-center gap-1.5"><span className="inline-block w-4 border-t-2 border-dashed border-muted" /> Starting value</span>
                    </div>
                  </Card>
                  <Card title="Distribution of terminal portfolio value" subtitle="Number of simulated paths ending in each value range">
                    <ResponsiveContainer width="100%" height={280}>
                      <BarChart data={mc.histogram.map((h) => ({ ...h, mid: (h.bin_start + h.bin_end) / 2 }))} barCategoryGap={1}>
                        <CartesianGrid {...gridProps} /><XAxis dataKey="mid" {...axisProps} tickFormatter={(v) => `$${compact(Number(v))}`} minTickGap={30} />
                        <YAxis {...axisProps} width={44} />
                        <Tooltip {...tooltipStyle} cursor={{ fill: "var(--row-hover)" }} labelFormatter={(_, p) => { const x = p?.[0]?.payload; return x ? `${usd(x.bin_start, 0)} – ${usd(x.bin_end, 0)}` : ""; }} formatter={(v) => [Number(v).toLocaleString(), "Paths"]} />
                        <Bar dataKey="count" isAnimationActive={false}>
                          {mc.histogram.map((h, i) => <Cell key={i} fill={h.bin_end <= v0 - (var95?.var ?? 0) ? "var(--down)" : h.bin_end <= v0 ? "var(--s3)" : "var(--s2)"} />)}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                    <div className="flex flex-wrap gap-x-4 gap-y-1">
                      <LegendDot color="var(--down)" label={`At or below 95% VaR threshold (${usd(v0 - (var95?.var ?? 0), 0)})`} />
                      <LegendDot color="var(--s3)" label="Other losses" />
                      <LegendDot color="var(--s2)" label={`Gains (above ${usd(v0, 0)} start)`} />
                    </div>
                  </Card>
                </div>
              )}
              <div className="grid gap-3 2xl:grid-cols-2">
                <Card title="Percentile table" subtitle="Terminal value and return over the horizon" bodyClass="p-0">
                  <Table head={<tr><th>Percentile</th><th className="text-right">Portfolio value</th><th className="text-right">Return</th><th className="text-right">P&amp;L</th></tr>}>
                    {Object.entries(mc.terminal.percentiles).map(([k, v]) => (
                      <tr key={k} className={clsx(k === "p50" && "sub")}><td>{ordinal(Number(k.slice(1)))}</td><td className="text-right">{usd(v, 0)}</td><td className={clsx("text-right", v >= v0 ? "text-pos" : "text-neg")}>{(v >= v0 ? "+" : "") + pct(v / v0 - 1)}</td><td className="text-right text-fg-2">{(v >= v0 ? "+" : "−") + usd(Math.abs(v - v0), 0)}</td></tr>
                    ))}
                  </Table>
                </Card>
                <Card title="Model limitations" subtitle="Read before relying on any number above">
                  <ul className="space-y-1.5 text-[12px] leading-snug text-fg-2">{mc.limitations.map((l) => <li key={l} className="flex gap-2"><span className="text-faint">•</span><span>{l}</span></li>)}</ul>
                  <div className="num mt-3 border-t border-line pt-2 text-[11px] text-muted">Weights used: {Object.entries(mc.inputs.weights).map(([t, w]) => `${t} ${pct(w)}`).join(" · ")}</div>
                </Card>
              </div>
            </div>
          )}
        </div>
      </div>
    </>
  );
}
