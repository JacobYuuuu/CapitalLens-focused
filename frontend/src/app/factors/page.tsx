"use client";
import clsx from "clsx";
import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ErrorBar, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { axisProps, gridProps, LegendDot, SERIES, textTick, TipCard, useMounted } from "@/components/charts/common";
import { Heatmap } from "@/components/charts/Heatmap";
import { useWorkspace } from "@/components/Workspace";
import { Badge, Card, ErrorState, fieldCls, Formula, Loading, PageHeader, Segmented, SourceTag, Stat, StatGrid } from "@/components/ui";
import type { SavedPortfolio } from "@/lib/api";
import { pct, signedPct, timeAxis } from "@/lib/format";
import { stars, type FactorKey, type FactorModel, type FactorOut, type FactorSettings } from "@/lib/factors";
import { useApi, useLivePost, useLocalStorage } from "@/lib/hooks";

const MODELS: { value: FactorModel; label: string }[] = [
  { value: "capm", label: "CAPM" }, { value: "ff3", label: "FF3" }, { value: "carhart", label: "Carhart" }, { value: "ff5", label: "FF5" }, { value: "ff6", label: "FF5 + Mom" }];
const DEFAULTS: FactorSettings = { source: "company", portfolioId: null, model: "ff5", frequency: "daily", lookback: 3 };
const FCOLOR: Record<FactorKey, string> = { MKT: SERIES[0], SMB: SERIES[1], HML: SERIES[2], RMW: SERIES[3], CMA: SERIES[4], MOM: SERIES[5] };

/** Evenly spaced ticks covering every value, with a step from 0.05-0.1-0.25-0.5-1 (×10ⁿ) and zero included. */
function niceTicks(values: number[], target = 6): number[] {
  const lo = Math.min(0, ...values), hi = Math.max(0, ...values);
  const raw = (hi - lo || 1) / target;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
  const out: number[] = [];
  for (let v = Math.floor(lo / step) * step; v <= hi + step * 0.999; v += step) out.push(Math.round(v / step) * step);
  return out;
}

export default function FactorsPage() {
  const { ticker } = useWorkspace();
  const { data: saved } = useApi<SavedPortfolio[]>("/portfolios");
  const [st, setSt] = useLocalStorage<FactorSettings>("cl.factors", DEFAULTS);
  const set = <K extends keyof FactorSettings>(k: K, v: FactorSettings[K]) => setSt({ ...st, [k]: v });
  const pf = saved?.find((p) => p.id === st.portfolioId) ?? saved?.[0];
  const body = useMemo(() => {
    const base = { model: st.model, frequency: st.frequency, lookback_years: st.lookback };
    if (st.source === "portfolio") return pf ? { ...base, holdings: pf.holdings, label: pf.name } : null;
    return { ...base, tickers: [ticker] };
  }, [st, pf, ticker]);
  const { data, error, loading } = useLivePost<FactorOut>("/factors", body, 150);

  return (
    <div className="space-y-3">
      <PageHeader title="Factor analysis" description="Regresses excess returns on market, size, value, profitability, investment and momentum factors to measure what drives a stock's or portfolio's returns."
        meta={data ? (data.is_demo ? <Badge tone="warn">DEMO DATA</Badge> : <Badge tone="accent">Fama-French</Badge>) : undefined} />

      <Card bodyClass="flex flex-wrap items-end gap-x-5 gap-y-3 p-3.5">
        <Ctl label="Subject">
          <div className="flex items-center gap-2">
            <Segmented ariaLabel="Subject" value={st.source} onChange={(v) => set("source", v)} options={[{ value: "company", label: `Company · ${ticker}` }, { value: "portfolio", label: "Saved portfolio" }]} />
            {st.source === "portfolio" && (
              <select aria-label="Portfolio" value={pf?.id ?? ""} onChange={(e) => set("portfolioId", Number(e.target.value))} className={clsx(fieldCls, "h-7 max-w-[200px] text-[12px]")}>
                {(saved ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            )}
          </div>
        </Ctl>
        <Ctl label="Model"><Segmented ariaLabel="Model" value={st.model} onChange={(v) => set("model", v)} options={MODELS} /></Ctl>
        <Ctl label="Frequency"><Segmented ariaLabel="Frequency" value={st.frequency} onChange={(v) => set("frequency", v)} options={[{ value: "daily", label: "Daily" }, { value: "monthly", label: "Monthly" }]} /></Ctl>
        <Ctl label="Window"><Segmented ariaLabel="Window" value={String(st.lookback)} onChange={(v) => set("lookback", Number(v))} options={[1, 2, 3, 5].map((y) => ({ value: String(y), label: `${y}Y` }))} /></Ctl>
      </Card>

      {error && <ErrorState message={error} />}
      {!data ? (!error && <Loading rows={8} label="Running regression…" />) : <Results d={data} loading={loading} />}
    </div>
  );
}

function Ctl({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="min-w-0"><div className="t-label mb-1">{label}</div>{children}</div>;
}

function Results({ d, loading }: { d: FactorOut; loading: boolean }) {
  const mounted = useMounted();
  const alpha = d.coefficients[0];
  const facs = d.coefficients.slice(1);
  const mkt = facs.find((c) => c.term === "MKT")!;
  const [rollKey, setRollKey] = useState<"betas" | "alpha" | "r2">("betas");
  const exposure = facs.map((c) => ({ name: c.label, term: c.term, coef: c.coef, err: 1.96 * c.se, p: c.p, t: c.t }));
  const expTicks = niceTicks(exposure.flatMap((e) => [e.coef - e.err, e.coef + e.err]));
  const attrib = [{ name: "Alpha", key: "alpha", v: d.contributions.alpha }, ...facs.map((c) => ({ name: c.label, key: c.term, v: d.contributions[c.term] }))];
  const attTicks = niceTicks(attrib.map((a) => a.v));
  const cumAxis = timeAxis(d.cumulative.map((r) => r.date), 6);
  const roll = d.rolling ?? [];
  const rollAxis = timeAxis(roll.map((r) => r.date), 6);
  const unit = d.frequency === "daily" ? "trading days" : "months";

  return (
    <div className={clsx("space-y-3 transition-opacity", loading && "opacity-70")}>
      <div className="text-[12px] text-muted">
        <span className="font-medium text-fg">{d.subject.label}</span> · {d.model_name} · {d.frequency} returns {d.start} to {d.end} ({d.observations} obs.) · <SourceTag source={d.source} />
      </div>
      <StatGrid className="grid-cols-2 sm:grid-cols-3 2xl:grid-cols-6">
        <Stat size="lg" label="Alpha (annual)" value={<>{signedPct(alpha.coef, 2)}<span className="ml-1 text-[12px] text-muted">{stars(alpha.p)}</span></>}
          tone={alpha.p < 0.05 ? (alpha.coef >= 0 ? "text-pos" : "text-neg") : undefined} sub={`t = ${alpha.t.toFixed(2)} · p = ${alpha.p.toFixed(3)}`} hint="Average annual return not explained by the factors." />
        <Stat size="lg" label="Market beta" value={mkt.coef.toFixed(2)} sub={`±${(1.96 * mkt.se).toFixed(2)} (95% CI)`} />
        <Stat size="lg" label="R²" value={pct(d.r2)} sub={`adjusted ${pct(d.adj_r2)}`} hint="Share of return variance explained by the factors." />
        <Stat size="lg" label="Residual volatility" value={pct(d.residual_vol)} sub={`of ${pct(d.total_vol)} total`} hint="Annualized volatility the factors do not explain (idiosyncratic risk)." />
        <Stat size="lg" label="Avg excess return" value={signedPct(d.avg_excess_return)} sub={`over risk-free ${pct(d.avg_rf)}`} />
        <Stat size="lg" label="Observations" value={d.observations.toLocaleString()} sub={`Newey-West lags ${d.hac_lags}`} />
      </StatGrid>

      <div className="grid gap-3 xl:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <Card title="Regression results" subtitle="Coefficients with Newey-West standard errors. *** p<0.01, ** p<0.05, * p<0.10" bodyClass="overflow-x-auto p-0">
          <table className="w-full min-w-[620px] text-[12px]">
            <thead><tr className="border-b border-line text-[11px] text-muted">
              <th className="py-1.5 pl-3 text-left font-medium">Term</th><th className="text-right font-medium">Coefficient</th><th className="text-right font-medium">Std. error</th>
              <th className="text-right font-medium">t-stat</th><th className="text-right font-medium">p-value</th><th className="text-right font-medium" title="Annualized mean factor return over the window">Factor return</th>
              <th className="pr-3 text-right font-medium" title="Beta × average factor return, annualized">Contribution</th>
            </tr></thead>
            <tbody className="num">
              {d.coefficients.map((c) => (
                <tr key={c.term} className="border-b border-line last:border-0 hover:bg-row-hover">
                  <td className="py-1.5 pl-3 font-sans" title={c.description}>
                    <span className="font-medium">{c.label}</span><span className="ml-1.5 text-[11px] text-muted">{c.term === "alpha" ? "annualized" : c.term}</span>
                  </td>
                  <td className={clsx("text-right", c.p < 0.05 && "font-semibold")}>{c.annualized ? signedPct(c.coef, 2) : c.coef.toFixed(3)}<span className="inline-block w-6 text-left text-muted">{stars(c.p)}</span></td>
                  <td className="text-right text-fg-2">{c.annualized ? pct(c.se, 2) : c.se.toFixed(3)}</td>
                  <td className="text-right">{c.t.toFixed(2)}</td>
                  <td className="text-right">{c.p < 0.001 ? "<0.001" : c.p.toFixed(3)}</td>
                  <td className="text-right text-fg-2">{c.factor_mean_annual !== undefined ? signedPct(c.factor_mean_annual) : "—"}</td>
                  <td className="pr-3 text-right">{signedPct(d.contributions[c.term], 2)}</td>
                </tr>
              ))}
              <tr className="bg-panel-2 font-medium">
                <td className="py-1.5 pl-3 font-sans">Average excess return</td><td colSpan={5} /><td className="pr-3 text-right">{signedPct(d.avg_excess_return, 2)}</td>
              </tr>
            </tbody>
          </table>
          <div className="border-t border-line px-3 py-2">
            <Formula label="Show the regression">
              <div>r<sub>t</sub> − rf<sub>t</sub> = α + Σ β<sub>k</sub> f<sub>k,t</sub> + ε<sub>t</sub>, estimated by OLS on {d.observations} {unit}.</div>
              <div>Standard errors: Newey-West with Bartlett weights and {d.hac_lags} lags (⌊4(T/100)<sup>2/9</sup>⌋).</div>
              <div>Alpha and contributions are annualized ×{d.periods_per_year}; residual volatility ×√{d.periods_per_year}.</div>
              <div>Contribution<sub>k</sub> = β<sub>k</sub> × mean(f<sub>k</sub>); alpha + contributions = average excess return exactly.</div>
            </Formula>
          </div>
        </Card>

        <Card title="Factor exposures" subtitle="Betas with 95% confidence intervals" bodyClass="p-3">
          <div style={{ height: Math.max(160, 44 * exposure.length + 30) }}>
            {mounted && (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={exposure} layout="vertical" margin={{ top: 4, right: 16, bottom: 0, left: 8 }}>
                  <CartesianGrid {...gridProps} horizontal={false} vertical />
                  <XAxis {...axisProps} type="number" ticks={expTicks} domain={[expTicks[0], expTicks[expTicks.length - 1]]} tickFormatter={(v) => Number(v).toFixed(Number.isInteger(Math.round((expTicks[1] - expTicks[0]) * 1e6) / 1e6 * 2) ? 1 : 2)} />
                  <YAxis {...axisProps} type="category" dataKey="name" width={92} tick={textTick} />
                  <ReferenceLine x={0} stroke="var(--border-strong)" />
                  <Tooltip cursor={{ fill: "var(--row-hover)" }} content={({ active, payload }) => {
                    if (!active || !payload?.length) return null;
                    const p = payload[0].payload as (typeof exposure)[number];
                    return (
                      <TipCard title={p.name}>
                        <div>β {p.coef.toFixed(3)} {stars(p.p)}</div>
                        <div className="text-muted">95% CI {(p.coef - p.err).toFixed(2)} to {(p.coef + p.err).toFixed(2)}</div>
                        <div className="text-muted">t {p.t.toFixed(2)} · p {p.p.toFixed(3)}</div>
                      </TipCard>
                    );
                  }} />
                  <Bar dataKey="coef" barSize={14} isAnimationActive={false}>
                    {exposure.map((e) => <Cell key={e.term} fill={FCOLOR[e.term as FactorKey]} fillOpacity={e.p < 0.05 ? 1 : 0.45} />)}
                    <ErrorBar dataKey="err" width={6} strokeWidth={1.5} stroke="var(--fg-2)" direction="x" />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
          <p className="mt-1 text-[11px] text-muted">Faded bars are not significant at the 5% level.</p>
        </Card>
      </div>

      <div className="grid gap-3 xl:grid-cols-2">
        <Card title="Return attribution" subtitle="Annualized average excess return split into alpha and each factor's contribution" bodyClass="p-3">
          <div style={{ height: Math.max(160, 36 * attrib.length + 30) }}>
            {mounted && (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={attrib} layout="vertical" margin={{ top: 4, right: 16, bottom: 0, left: 8 }}>
                  <CartesianGrid {...gridProps} horizontal={false} vertical />
                  <XAxis {...axisProps} type="number" ticks={attTicks} domain={[attTicks[0], attTicks[attTicks.length - 1]]} tickFormatter={(v) => (Number(v) === 0 ? "0%" : signedPct(Number(v), attTicks[1] - attTicks[0] < 0.01 ? 1 : 0))} />
                  <YAxis {...axisProps} type="category" dataKey="name" width={92} tick={textTick} />
                  <ReferenceLine x={0} stroke="var(--border-strong)" />
                  <Tooltip cursor={{ fill: "var(--row-hover)" }} content={({ active, payload }) => active && payload?.length ? (
                    <TipCard title={payload[0].payload.name}>{signedPct(payload[0].payload.v, 2)} a year</TipCard>) : null} />
                  <Bar dataKey="v" barSize={14} isAnimationActive={false}>
                    {attrib.map((a) => <Cell key={a.key} fill={a.v >= 0 ? "var(--pos)" : "var(--neg)"} />)}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </Card>

        <Card title="Cumulative excess return" subtitle="Sum of period excess returns, split into the factor-explained part and alpha plus residual"
          actions={<div className="flex gap-3"><LegendDot color={SERIES[0]} label="Actual" line /><LegendDot color={SERIES[1]} label="Factors" line /><LegendDot color={SERIES[2]} label="Alpha + residual" line /></div>} bodyClass="p-3">
          <div className="h-[240px]">
            {mounted && (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={d.cumulative} margin={{ top: 8, right: 12, bottom: 0, left: 4 }}>
                  <CartesianGrid {...gridProps} />
                  <XAxis {...axisProps} dataKey="date" ticks={cumAxis.ticks} tickFormatter={cumAxis.format} />
                  <YAxis {...axisProps} width={52} tickFormatter={(v) => pct(Number(v), 0)} />
                  <ReferenceLine y={0} stroke="var(--border-strong)" />
                  <Tooltip content={({ active, payload, label }) => active && payload?.length ? (
                    <TipCard title={String(label)}>
                      {[["Actual", "actual"], ["Factors", "factors"], ["Alpha + residual", "alpha_resid"]].map(([l, k]) => (
                        <div key={k} className="flex justify-between gap-4"><span className="font-sans text-muted">{l}</span><span>{signedPct(payload[0].payload[k], 1)}</span></div>))}
                    </TipCard>) : null} />
                  <Line dataKey="actual" stroke={SERIES[0]} strokeWidth={2} dot={false} isAnimationActive={false} />
                  <Line dataKey="factors" stroke={SERIES[1]} strokeWidth={2} strokeDasharray="6 3" dot={false} isAnimationActive={false} />
                  <Line dataKey="alpha_resid" stroke={SERIES[2]} strokeWidth={2} strokeDasharray="2 3" dot={false} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            )}
          </div>
        </Card>
      </div>

      {roll.length > 0 && (
        <Card title="Rolling estimates" subtitle={`${d.rolling_window}-${d.frequency === "daily" ? "day" : "month"} rolling OLS window`}
          actions={<Segmented ariaLabel="Rolling series" value={rollKey} onChange={setRollKey} options={[{ value: "betas", label: "Betas" }, { value: "alpha", label: "Alpha" }, { value: "r2", label: "R²" }]} />} bodyClass="p-3">
          {rollKey === "betas" && <div className="mb-1 flex flex-wrap gap-3">{facs.map((c) => <LegendDot key={c.term} color={FCOLOR[c.term as FactorKey]} label={c.label} line />)}</div>}
          <div className="h-[240px]">
            {mounted && (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={roll} margin={{ top: 8, right: 12, bottom: 0, left: 4 }}>
                  <CartesianGrid {...gridProps} />
                  <XAxis {...axisProps} dataKey="date" ticks={rollAxis.ticks} tickFormatter={rollAxis.format} />
                  <YAxis {...axisProps} width={52} tickFormatter={(v) => (rollKey === "betas" ? Number(v).toFixed(1) : pct(Number(v), 0))} />
                  <ReferenceLine y={0} stroke="var(--border-strong)" />
                  <Tooltip content={({ active, payload, label }) => active && payload?.length ? (
                    <TipCard title={String(label)}>
                      {payload.map((p) => <div key={String(p.dataKey)} className="flex justify-between gap-4"><span className="font-sans text-muted">{rollKey === "betas" ? d.factor_info[p.dataKey as FactorKey]?.label : rollKey === "alpha" ? "Alpha" : "R²"}</span>
                        <span>{rollKey === "betas" ? Number(p.value).toFixed(2) : rollKey === "alpha" ? signedPct(Number(p.value), 1) : pct(Number(p.value))}</span></div>)}
                    </TipCard>) : null} />
                  {rollKey === "betas" ? facs.map((c) => <Line key={c.term} dataKey={c.term} stroke={FCOLOR[c.term as FactorKey]} strokeWidth={c.term === "MKT" ? 2 : 1.5} dot={false} isAnimationActive={false} />)
                    : <Line dataKey={rollKey} stroke={SERIES[0]} strokeWidth={2} dot={false} isAnimationActive={false} />}
                </LineChart>
              </ResponsiveContainer>
            )}
          </div>
        </Card>
      )}

      <div className={clsx("grid gap-3", d.holdings.length > 0 && "xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]")}>
        <Card title="Model comparison" subtitle="Same returns and window under each model" bodyClass="overflow-x-auto p-0">
          <table className="w-full min-w-[480px] text-[12px]">
            <thead><tr className="border-b border-line text-[11px] text-muted">
              <th className="py-1.5 pl-3 text-left font-medium">Model</th><th className="text-right font-medium">R²</th><th className="text-right font-medium">Adj. R²</th>
              <th className="text-right font-medium">Alpha</th><th className="text-right font-medium">t</th><th className="pr-3 text-right font-medium">Resid. vol</th>
            </tr></thead>
            <tbody className="num">
              {d.comparison.map((m) => (
                <tr key={m.model} className={clsx("border-b border-line last:border-0", m.model === d.model ? "bg-accent-soft/60" : "hover:bg-row-hover")}>
                  <td className="py-1.5 pl-3 font-sans">{m.name}</td><td className="text-right">{pct(m.r2)}</td><td className="text-right">{pct(m.adj_r2)}</td>
                  <td className="text-right">{signedPct(m.alpha, 2)}<span className="inline-block w-6 text-left text-muted">{stars(m.alpha_p)}</span></td>
                  <td className="text-right">{m.alpha_t.toFixed(2)}</td><td className="pr-3 text-right">{pct(m.residual_vol)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
        {d.holdings.length > 0 && (
          <Card title="Exposures by holding" subtitle={`${d.model_name} betas for each position, weights at current market value`} bodyClass="p-3">
            <Heatmap rowLabels={d.holdings.map((h) => `${h.ticker} · ${pct(h.weight, 0)}`)} colLabels={facs.map((c) => c.label)}
              values={d.holdings.map((h) => facs.map((c) => h.betas[c.term as FactorKey] ?? null))}
              format={(v) => (v === null ? "—" : v.toFixed(2))} scale="column" rowHeader="Holding" />
          </Card>
        )}
      </div>

      <Card title="Method and limitations" bodyClass="p-3.5">
        <ul className="list-disc space-y-1 pl-4 text-[12px] leading-relaxed text-fg-2">
          {d.source.note && <li>{d.source.note}</li>}
          {d.limitations.map((l) => <li key={l}>{l}</li>)}
        </ul>
      </Card>
    </div>
  );
}
