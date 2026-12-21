"use client";
import clsx from "clsx";
import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, ComposedChart, LabelList, Legend, Line, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis } from "recharts";
import { axisProps, gridProps, LegendDot, SERIES, TipCard, useMounted } from "@/components/charts/common";
import { Heatmap } from "@/components/charts/Heatmap";
import { Badge, Card, DataTable, ErrorState, fieldCls, Loading, Notice, PageHeader, Segmented, type Column } from "@/components/ui";
import { useWorkspace } from "@/components/Workspace";
import type { SavedPortfolio } from "@/lib/api";
import { num, pct, signedPct } from "@/lib/format";
import { useApi, useLivePost, useLocalStorage } from "@/lib/hooks";
import { PORTFOLIO_COLORS, type OptAsset, type OptOut, type OptPortfolio, type OptSettings } from "@/lib/optimizer";

const DEFAULTS: OptSettings = { source: "saved", portfolioId: null, tickers: "", lookback: 3, model: "historical", custom: {}, shrinkage: 0.2,
  minWeight: 0, maxWeight: 0.4, allowShort: false, maxShort: 0.2, rf: null, targetReturn: null, targetVol: null, bootstrap: true };

export default function OptimizerPage() {
  const { data: saved, error } = useApi<SavedPortfolio[]>("/portfolios");
  const [st, setSt] = useLocalStorage<OptSettings>("cl.opt", DEFAULTS);
  const set = <K extends keyof OptSettings>(k: K, v: OptSettings[K]) => setSt({ ...st, [k]: v });
  const { meta } = useWorkspace();
  const exampleTickers = (meta?.universe.filter((u) => !u.is_demo).length ? meta.universe.filter((u) => !u.is_demo) : meta?.universe ?? []).slice(0, 4).map((u) => u.ticker).join(", ") || "NVTK, HLXS, MRDV, CRVT";
  const pf = saved?.find((p) => p.id === st.portfolioId) ?? saved?.[0];
  const body = useMemo(() => {
    if (st.source === "saved" && !pf) return null;
    const tickers = st.source === "saved" ? [] : st.tickers.split(/[\s,]+/).map((t) => t.trim().toUpperCase()).filter(Boolean);
    return {
      tickers, holdings: st.source === "saved" ? pf!.holdings : [], benchmark: st.source === "saved" ? pf!.benchmark : null,
      lookback_years: st.lookback, return_model: st.model, expected_returns: st.custom, shrinkage: st.shrinkage,
      min_weight: st.allowShort ? 0 : st.minWeight, max_weight: st.maxWeight, allow_short: st.allowShort, max_short: st.maxShort,
      risk_free_rate: st.rf, target_return: st.targetReturn, target_volatility: st.targetVol, bootstrap: st.bootstrap ? 100 : 0,
    };
  }, [st, pf]);
  const { data, error: runErr, loading } = useLivePost<OptOut>("/optimize", body, 350);

  if (error) return <><PageHeader title="Portfolio optimizer" /><ErrorState message={error} /></>;
  return (
    <>
      <PageHeader title="Portfolio optimizer" meta={data ? (data.is_demo ? <Badge tone="warn">DEMO DATA</Badge> : <Badge tone="accent">Tiingo</Badge>) : undefined}
        description="Modern Portfolio Theory on daily total returns: efficient frontier, minimum variance, maximum Sharpe, risk parity and target portfolios, compared with your holdings. Hypothetical model portfolios, not recommendations." />
      <div className="grid gap-3 xl:grid-cols-[290px_minmax(0,1fr)]">
        <div className="grid content-start gap-3 md:grid-cols-3 xl:grid-cols-1">
          <Card title="Assets" bodyClass="space-y-3 p-3.5">
            <Segmented ariaLabel="Asset source" value={st.source} onChange={(v) => set("source", v)} options={[{ value: "saved", label: "Saved portfolio" }, { value: "custom", label: "Tickers" }]} />
            {st.source === "saved" ? (
              <select aria-label="Portfolio" value={pf?.id ?? ""} onChange={(e) => set("portfolioId", +e.target.value)} className={clsx(fieldCls, "h-8 w-full")}>
                {saved?.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.holdings.length})</option>)}
              </select>
            ) : (
              <textarea aria-label="Tickers" rows={3} placeholder={`e.g. ${exampleTickers}`} value={st.tickers} onChange={(e) => set("tickers", e.target.value)} className={clsx(fieldCls, "num w-full py-1.5 text-[12px]")} />
            )}
            <Lbl label="History">
              <Segmented ariaLabel="Lookback" value={String(st.lookback)} onChange={(v) => set("lookback", +v)} options={[1, 2, 3, 5].map((y) => ({ value: String(y), label: `${y}Y` }))} />
            </Lbl>
          </Card>

          <Card title="Estimates" bodyClass="space-y-3 p-3.5">
            <Lbl label="Expected returns">
              <Segmented ariaLabel="Return model" value={st.model} onChange={(v) => set("model", v)} options={[{ value: "historical", label: "Historical" }, { value: "capm", label: "CAPM" }, { value: "custom", label: "Custom" }]} />
            </Lbl>
            <p className="text-[11.5px] leading-snug text-muted">{st.model === "historical" ? "Annualized mean of daily returns over the window." : st.model === "capm" ? "Risk-free rate + beta × equity risk premium." : "Edit the expected return of each asset in the table below."}</p>
            <Lbl label={`Covariance shrinkage ${Math.round(st.shrinkage * 100)}%`}>
              <input type="range" min={0} max={1} step={0.05} value={st.shrinkage} onChange={(e) => set("shrinkage", +e.target.value)} className="w-full accent-[var(--accent)]" aria-label="Shrinkage" />
            </Lbl>
            <Lbl label="Risk-free rate (%)">
              <input type="number" step={0.1} value={st.rf === null ? (data ? +(data.assumptions.risk_free_rate * 100).toFixed(2) : "") : +(st.rf * 100).toFixed(2)} onChange={(e) => set("rf", e.target.value === "" ? null : +e.target.value / 100)} className={clsx(fieldCls, "num h-7 w-24 text-right")} />
            </Lbl>
          </Card>

          <Card title="Constraints" bodyClass="space-y-3 p-3.5">
            <label className="flex items-center gap-2 text-[12.5px] text-fg-2"><input type="checkbox" checked={!st.allowShort} onChange={(e) => set("allowShort", !e.target.checked)} className="accent-[var(--accent)]" />Long only</label>
            <div className="grid grid-cols-2 gap-2">
              {st.allowShort
                ? <Lbl label="Max short (%)"><PctBox value={st.maxShort} onChange={(v) => set("maxShort", v ?? 0)} /></Lbl>
                : <Lbl label="Min weight (%)"><PctBox value={st.minWeight} onChange={(v) => set("minWeight", v ?? 0)} /></Lbl>}
              <Lbl label="Max weight (%)"><PctBox value={st.maxWeight} onChange={(v) => set("maxWeight", Math.max(0.01, v ?? 1))} /></Lbl>
              <Lbl label="Target return (%)"><PctBox value={st.targetReturn} onChange={(v) => set("targetReturn", v)} placeholder="off" /></Lbl>
              <Lbl label="Target vol (%)"><PctBox value={st.targetVol} onChange={(v) => set("targetVol", v)} placeholder="off" /></Lbl>
            </div>
            <label className="flex items-center gap-2 text-[12.5px] text-fg-2"><input type="checkbox" checked={st.bootstrap} onChange={(e) => set("bootstrap", e.target.checked)} className="accent-[var(--accent)]" />Resampling test (100 draws)</label>
          </Card>
        </div>

        <div className="min-w-0 space-y-3">
          {runErr && <ErrorState message={runErr} />}
          {!data && !runErr && <Loading label="Optimizing…" rows={10} />}
          {data && <Results data={data} st={st} setCustom={(t, v) => set("custom", { ...st.custom, [t]: v })} busy={loading} />}
        </div>
      </div>
    </>
  );
}

function Lbl({ label, children }: { label: string; children: React.ReactNode }) {
  return <div><div className="t-label mb-1">{label}</div>{children}</div>;
}

function PctBox({ value, onChange, placeholder }: { value: number | null; onChange: (v: number | null) => void; placeholder?: string }) {
  return <input type="number" step={1} placeholder={placeholder} value={value === null ? "" : +(value * 100).toFixed(2)}
    onChange={(e) => onChange(e.target.value === "" ? null : +e.target.value / 100)} className={clsx(fieldCls, "num h-7 w-full text-right")} />;
}

function Results({ data, st, setCustom, busy }: { data: OptOut; st: OptSettings; setCustom: (t: string, v: number) => void; busy: boolean }) {
  const mounted = useMounted();
  const ports = data.portfolios;
  const [selId, setSel] = useState("max_sharpe");
  const sel = ports.find((p) => p.id === selId) ?? ports[0];
  const cur = ports.find((p) => p.id === "current");
  const ms = ports.find((p) => p.id === "max_sharpe");
  const rf = data.assumptions.risk_free_rate;
  const colorOf = (id: string) => PORTFOLIO_COLORS[id] ?? "var(--s6)";

  const maxVol = Math.max(...data.frontier.map((f) => f.volatility), ...data.assets.map((a) => a.volatility), ...ports.map((p) => p.volatility));
  const maxRet = Math.max(...data.frontier.map((f) => f.expected_return), ...data.assets.map((a) => a.expected_return), ...ports.map((p) => p.expected_return));
  // stop the capital market line at the top of the plotted data so it doesn't stretch the axis
  const cmlEnd = ms && ms.sharpe ? Math.min(maxVol * 1.05, (maxRet * 1.05 - rf) / ms.sharpe) : 0;
  const cml = ms && ms.sharpe ? [{ volatility: 0, cml: rf }, { volatility: cmlEnd, cml: rf + ms.sharpe * cmlEnd }] : [];
  const dot = (r: number, fill: string) => function Dot(props: { cx?: number; cy?: number }) {
    return <circle cx={props.cx} cy={props.cy} r={r} fill={fill} stroke="var(--panel)" strokeWidth={1.5} />;
  };

  const portCols: Column<OptPortfolio>[] = [
    { key: "name", label: "Portfolio", render: (p) => <span className="flex items-center gap-2"><span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: colorOf(p.id) }} /><span className={clsx(p.id === sel?.id && "font-semibold")}>{p.name}</span></span> },
    { key: "ret", label: "Exp. return", align: "right", sort: (p) => p.expected_return, render: (p) => pct(p.expected_return) },
    { key: "vol", label: "Volatility", align: "right", sort: (p) => p.volatility, render: (p) => pct(p.volatility) },
    { key: "sh", label: "Sharpe", align: "right", sort: (p) => p.sharpe, render: (p) => num(p.sharpe, 2) },
    { key: "n", label: "Eff. N", align: "right", sort: (p) => p.effective_n, title: "1 / Σw²: the number of equal positions with the same concentration", render: (p) => num(p.effective_n, 1) },
    { key: "dr", label: "Div. ratio", align: "right", sort: (p) => p.diversification_ratio, title: "Weighted average asset volatility ÷ portfolio volatility", render: (p) => num(p.diversification_ratio, 2) },
    { key: "mw", label: "Max weight", align: "right", sort: (p) => p.max_weight, render: (p) => pct(p.max_weight) },
  ];

  const weightRows = data.tickers.map((t, i) => ({ t, i }));
  const wCols: Column<{ t: string; i: number }>[] = [
    { key: "t", label: "Ticker", sort: (r) => r.t, render: (r) => <span className="num font-semibold">{r.t}</span> },
    ...ports.map((p): Column<{ t: string; i: number }> => ({
      key: p.id, label: p.id === "current" ? "Current" : p.name.replace("Target return", "Tgt ret").replace("Target volatility", "Tgt vol").replace("Minimum variance", "Min var").replace("Maximum Sharpe", "Max Sharpe"),
      align: "right", sort: (r) => p.weights[r.i], className: p.id === sel?.id ? "bg-accent-soft/60" : undefined,
      render: (r) => <span className={clsx(Math.abs(p.weights[r.i]) < 0.0005 && "text-faint")}>{pct(p.weights[r.i])}</span>,
    })),
    ...(cur && sel && sel.id !== "current" ? [{ key: "diff", label: `Δ vs current`, align: "right" as const, sort: (r: { i: number }) => sel.weights[r.i] - cur.weights[r.i],
      render: (r: { i: number }) => { const d = sel.weights[r.i] - cur.weights[r.i]; return <span className={Math.abs(d) < 0.0005 ? "text-faint" : d > 0 ? "text-pos" : "text-neg"}>{signedPct(d)}</span>; } }] : []),
    ...(data.bootstrap.draws ? [{ key: "boot", label: "Max Sharpe 5–95%", align: "right" as const, title: `Range of maximum-Sharpe weights across ${data.bootstrap.draws} resampled histories`,
      render: (r: { i: number }) => <span className="text-muted">{pct(data.bootstrap.p05![r.i], 0)}–{pct(data.bootstrap.p95![r.i], 0)}</span> }] : []),
  ];

  const assetCols: Column<OptAsset>[] = [
    { key: "t", label: "Ticker", sort: (a) => a.ticker, render: (a) => <span className="num font-semibold">{a.ticker}</span> },
    { key: "er", label: "Expected return", align: "right", sort: (a) => a.expected_return, render: (a) => st.model === "custom" ? (
      <input type="number" step={0.5} aria-label={`${a.ticker} expected return`} className={clsx(fieldCls, "num h-6 w-20 text-right")}
        value={+((st.custom[a.ticker] ?? a.expected_return) * 100).toFixed(2)} onChange={(e) => setCustom(a.ticker, +e.target.value / 100)} />
    ) : pct(a.expected_return) },
    { key: "hr", label: "Historical mean", align: "right", sort: (a) => a.historical_return, render: (a) => pct(a.historical_return) },
    { key: "v", label: "Volatility", align: "right", sort: (a) => a.volatility, render: (a) => pct(a.volatility) },
    { key: "b", label: "Beta", align: "right", sort: (a) => a.beta, render: (a) => (a.beta === null ? "—" : num(a.beta, 2)) },
    { key: "se", label: "±1 s.e. of mean", align: "right", title: "Standard error of the annualized historical mean: volatility ÷ √years", render: (a) => `±${pct(a.volatility / Math.sqrt(data.window.days / 252))}` },
  ];

  const barData = data.tickers.map((t, i) => ({ t, sel: sel?.weights[i] ?? 0, cur: cur?.weights[i] ?? null, rc: sel?.risk_contributions[i] ?? 0 }));

  return (
    <div className={clsx("space-y-3 transition-opacity", busy && "opacity-70")}>
      <Notice tone={data.is_demo ? "warn" : "info"}>
        {data.tickers.length} assets, daily total returns {data.window.start} to {data.window.end} ({num(data.window.days)} days) · {data.source}. Expected returns: {data.assumptions.return_model === "capm" ? `CAPM vs ${data.benchmark} (ERP ${pct(data.assumptions.equity_risk_premium)})` : data.assumptions.return_model}; covariance shrinkage {pct(data.assumptions.shrinkage, 0)}; weights {pct(data.assumptions.lower, 0)} to {pct(data.assumptions.upper, 0)}.
        {data.notes.map((n) => <span key={n} className="block">{n}</span>)}
        {data.errors.map((e) => <span key={e.id} className="block text-warn">{e.name}: {e.error}</span>)}
      </Notice>

      <div className="grid gap-3 2xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <Card title="Risk and return" subtitle="Efficient frontier, capital market line and individual assets · annualized">
          {mounted && (
            <ResponsiveContainer width="100%" height={340}>
              <ComposedChart margin={{ top: 10, right: 16, bottom: 8, left: 0 }}>
                <CartesianGrid {...gridProps} vertical />
                <XAxis type="number" dataKey="volatility" domain={[0, (dataMax: number) => Math.ceil(dataMax * 20) / 20]} {...axisProps} tickFormatter={(v) => `${(v * 100).toFixed(0)}%`}
                  label={{ value: "Volatility", position: "insideBottomRight", offset: -4, fill: "var(--muted)", fontSize: 11 }} />
                <YAxis type="number" dataKey="expected_return" {...axisProps} width={46} domain={["auto", "auto"]} tickFormatter={(v) => `${(v * 100).toFixed(0)}%`} />
                <Tooltip cursor={{ strokeDasharray: "3 3" }} content={({ active, payload }) => {
                  const p = payload?.[0]?.payload as { label?: string; expected_return?: number; volatility: number; cml?: number } | undefined;
                  if (!active || !p || p.expected_return === undefined) return null;
                  return <TipCard title={p.label ?? "Frontier"}><div>Return {pct(p.expected_return)}</div><div>Volatility {pct(p.volatility)}</div><div className="text-muted">Sharpe {num((p.expected_return - rf) / p.volatility, 2)}</div></TipCard>;
                }} />
                <Line data={cml} dataKey="cml" stroke="var(--faint)" strokeDasharray="4 3" dot={false} strokeWidth={1} isAnimationActive={false} legendType="none" />
                <Line data={data.frontier} dataKey="expected_return" stroke={SERIES[0]} strokeWidth={2} dot={false} isAnimationActive={false} legendType="none" />
                <Scatter data={data.assets.map((a) => ({ ...a, label: a.ticker }))} fill="var(--muted)" shape={dot(3.5, "var(--muted)")} isAnimationActive={false}>
                  <LabelList dataKey="label" position="right" fontSize={10} fill="var(--fg-2)" />
                </Scatter>
                {ports.map((p) => (
                  <Scatter key={p.id} data={[{ ...p, label: p.name }]} fill={colorOf(p.id)} shape={dot(p.id === sel?.id ? 7.5 : 6, colorOf(p.id))} isAnimationActive={false} legendType="none"
                    onClick={() => setSel(p.id)} style={{ cursor: "pointer" }} />
                ))}
                <Legend content={() => null} />
              </ComposedChart>
            </ResponsiveContainer>
          )}
          <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
            <LegendDot line color={SERIES[0]} label="Efficient frontier" /><LegendDot line color="var(--faint)" label={`Capital market line (rf ${pct(rf)})`} /><LegendDot color="var(--muted)" label="Assets" />
            {ports.map((p) => <LegendDot key={p.id} color={colorOf(p.id)} label={p.name} />)}
          </div>
        </Card>

        <Card title="Model portfolios" subtitle="Click a row to inspect its weights" bodyClass="p-0">
          <DataTable dense rows={ports} columns={portCols} rowKey={(p) => p.id} onRowClick={(p) => setSel(p.id)} rowClass={(p) => (p.id === sel?.id ? "hl" : undefined)} ariaLabel="Model portfolios" />
          {sel && (
            <div className="border-t border-line p-3.5">
              <div className="t-label mb-1">{sel.name}: weight{cur && sel.id !== "current" ? " vs current" : ""} and share of risk</div>
              {mounted && (
                <ResponsiveContainer width="100%" height={Math.max(140, data.tickers.length * 22 + 30)}>
                  <BarChart data={barData} layout="vertical" margin={{ left: 0, right: 30 }} barGap={1}>
                    <XAxis type="number" hide domain={[Math.min(0, ...barData.map((b) => Math.min(b.sel, b.cur ?? 0))), "dataMax"]} />
                    <YAxis type="category" dataKey="t" {...axisProps} width={46} tick={{ fill: "var(--fg-2)", fontSize: 11 }} />
                    <Tooltip cursor={{ fill: "var(--row-hover)" }} content={({ active, payload }) => {
                      const p = payload?.[0]?.payload as (typeof barData)[number] | undefined;
                      return active && p ? <TipCard title={p.t}><div>Weight {pct(p.sel)}</div>{p.cur !== null && <div>Current {pct(p.cur)}</div>}<div className="text-muted">Risk contribution {pct(p.rc)}</div></TipCard> : null;
                    }} />
                    <Bar dataKey="sel" fill={colorOf(sel.id)} barSize={7} radius={[0, 2, 2, 0]} isAnimationActive={false} />
                    {cur && sel.id !== "current" && <Bar dataKey="cur" fill={colorOf("current")} barSize={7} radius={[0, 2, 2, 0]} isAnimationActive={false} />}
                    <Bar dataKey="rc" fill="var(--faint)" barSize={4} radius={[0, 2, 2, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              )}
              <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1"><LegendDot color={colorOf(sel.id)} label={sel.name} />{cur && sel.id !== "current" && <LegendDot color={colorOf("current")} label="Your portfolio" />}<LegendDot color="var(--faint)" label="Risk contribution" /></div>
            </div>
          )}
        </Card>
      </div>

      <Card title="Weights by portfolio" subtitle={data.bootstrap.draws ? `The last column shows how much maximum-Sharpe weights move when the same history is resampled ${data.bootstrap.draws} times` : "Weights of each model portfolio"} bodyClass="p-0">
        <DataTable dense rows={weightRows} columns={wCols} rowKey={(r) => r.t} ariaLabel="Weights by portfolio" />
      </Card>

      <div className="grid gap-3 2xl:grid-cols-2">
        <Card title="Assets" subtitle="Inputs to the optimizer" bodyClass="p-0">
          <DataTable dense rows={data.assets} columns={assetCols} rowKey={(a) => a.ticker} ariaLabel="Asset inputs" />
        </Card>
        <Card title="Correlation matrix" subtitle={`Daily total returns${data.assumptions.shrinkage > 0 ? `, after ${pct(data.assumptions.shrinkage, 0)} shrinkage` : ""} · blue positive, red negative`}>
          <Heatmap rowLabels={data.tickers} colLabels={data.tickers} values={data.correlation} center={0} format={(v) => (v === null ? "—" : v.toFixed(2))} />
        </Card>
      </div>

      <Card title="Estimation risk and limitations">
        <ul className="space-y-1.5 text-[12px] leading-snug text-fg-2">{data.limitations.map((l) => <li key={l}>• {l}</li>)}</ul>
      </Card>
    </div>
  );
}
