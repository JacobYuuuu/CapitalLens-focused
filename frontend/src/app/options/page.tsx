"use client";
import clsx from "clsx";
import { Plus, RotateCcw, X } from "lucide-react";
import { useEffect, useState } from "react";
import { CartesianGrid, ComposedChart, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { axisProps, gridProps, LegendDot, SERIES, TipCard, useMounted } from "@/components/charts/common";
import { useWorkspace } from "@/components/Workspace";
import { Badge, Button, Card, ErrorState, fieldCls, Loading, NumInput, PageHeader, PctInput, SourceTag, Stat, StatGrid } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { pct, usd } from "@/lib/format";
import { useApi, useLivePost, useLocalStorage } from "@/lib/hooks";
import { GREEKS, legLabel, signedUsd, type IvOut, type OptDefaults, type OptLeg, type OptOut, type OptState } from "@/lib/options";

const ORDER = ["long_call", "long_put", "covered_call", "protective_put", "bull_call_spread", "bear_put_spread",
  "bull_put_spread", "bear_call_spread", "long_straddle", "long_strangle", "short_straddle", "collar", "iron_condor"];

export default function OptionsPage() {
  const { ticker } = useWorkspace();
  const { data: defs, error, reload } = useApi<OptDefaults>(`/options/defaults?ticker=${encodeURIComponent(ticker)}`);
  if (error) return <><PageHeader title="Options analytics" /><ErrorState message={error} onRetry={reload} /></>;
  if (!defs?.underlying) return <><PageHeader title="Options analytics" /><Loading rows={8} label={`Loading ${ticker}…`} /></>;
  return <Workspace defs={defs} />;
}

const blank: OptState = { forTicker: null, template: "long_call", legs: [], spot: 100, days: 30, vol: 0.3, rate: 0.04, div_yield: 0 };

function Workspace({ defs }: { defs: OptDefaults }) {
  const u = defs.underlying!;
  const [st, setSt] = useLocalStorage<OptState>("cl.options", blank);
  const [legErr, setLegErr] = useState<string | null>(null);
  const set = <K extends keyof OptState>(k: K, v: OptState[K]) => setSt({ ...st, [k]: v });

  const marketFromTicker = () => ({ spot: Math.round(u.spot * 100) / 100, vol: u.hist_vol ?? 0.3, div_yield: u.dividend_yield ?? 0, rate: defs.risk_free_rate });
  const applyTemplate = (name: string, base: Partial<OptState> = {}) => {
    const spot = base.spot ?? st.spot;
    api.get<OptLeg[]>(`/options/template?name=${name}&spot=${spot}`)
      .then((legs) => { setSt({ ...st, ...base, template: name, legs }); setLegErr(null); })
      .catch((e: ApiError) => setLegErr(e.message));
  };

  // A new active company resets the market inputs and re-strikes the current template around its price.
  const stale = st.forTicker !== u.ticker;
  const { template } = st;
  useEffect(() => {
    if (!stale) return;
    let alive = true;
    api.get<OptLeg[]>(`/options/template?name=${template}&spot=${u.spot}`)
      .then((legs) => alive && setSt((s) => ({ ...s, forTicker: u.ticker, template, legs, days: s.days || 30, spot: Math.round(u.spot * 100) / 100,
        vol: u.hist_vol ?? 0.3, div_yield: u.dividend_yield ?? 0, rate: defs.risk_free_rate })))
      .catch((e: ApiError) => alive && setLegErr(e.message));
    return () => { alive = false; };
  }, [stale, template, u.ticker, u.spot, u.hist_vol, u.dividend_yield, defs.risk_free_rate, setSt]);

  const body = stale || !st.legs.length ? null : { spot: st.spot, days: st.days, vol: st.vol, rate: st.rate, div_yield: st.div_yield, legs: st.legs };
  const { data, error, loading } = useLivePost<OptOut>("/options/analyze", body, 200);
  const updateLeg = (i: number, patch: Partial<OptLeg>) => set("legs", st.legs.map((l, j) => (j === i ? { ...l, ...patch } : l)));
  const step = u.strike_step;

  return (
    <div className="space-y-3">
      <PageHeader title="Options analytics" description="Black-Scholes-Merton pricing, Greeks and payoff analysis for single options and multi-leg strategies."
        meta={<><Badge tone="neutral" title="No option quotes are used; every price is a model value.">Theoretical</Badge>{u.is_demo && <Badge tone="warn">DEMO DATA</Badge>}</>} />

      <div className="grid gap-3 xl:grid-cols-[400px_minmax(0,1fr)]">
        <div className="grid content-start gap-3 md:grid-cols-2 xl:grid-cols-1">
          <Card title={<>Underlying <span className="num">· {u.ticker}</span></>} subtitle={`Last close ${usd(u.spot)} on ${u.as_of}`}
            actions={<button className="inline-flex items-center gap-1 text-[11px] text-muted hover:text-fg" onClick={() => setSt({ ...st, ...marketFromTicker() })}><RotateCcw size={11} />Reset</button>}
            bodyClass="grid grid-cols-2 gap-2.5 p-3.5">
            <Field label="Spot price"><NumInput ariaLabel="Spot price" value={st.spot} step={step} min={0.01} onChange={(v) => v > 0 && set("spot", v)} /></Field>
            <Field label="Days to expiry"><NumInput ariaLabel="Days to expiry" value={st.days} step={1} min={0} onChange={(v) => set("days", Math.max(0, Math.min(1095, Math.round(v))))} /></Field>
            <Field label="Volatility" hint={u.hist_vol !== null ? `1Y historical ${pct(u.hist_vol)}` : "No price history for a default"}>
              <PctInput ariaLabel="Volatility" value={st.vol} min={0.01} max={5} step={1} onChange={(v) => v > 0 && set("vol", v)} />
            </Field>
            <Field label="Risk-free rate"><PctInput ariaLabel="Risk-free rate" value={st.rate} step={0.25} onChange={(v) => set("rate", v)} /></Field>
            <Field label="Dividend yield" hint={u.dividend_yield !== null ? `Trailing 12M ${pct(u.dividend_yield, 2)}` : undefined}>
              <PctInput ariaLabel="Dividend yield" value={st.div_yield} step={0.25} min={0} onChange={(v) => set("div_yield", Math.max(0, v))} />
            </Field>
            <div className="col-span-2 text-[11px] leading-snug text-muted"><SourceTag source={u.source} /></div>
          </Card>

          <Card title="Strategy" bodyClass="p-3.5">
            <div className="flex flex-wrap gap-1.5">
              {ORDER.map((k) => (
                <button key={k} onClick={() => applyTemplate(k)}
                  className={clsx("rounded-[5px] border px-2 py-1 text-[12px] transition-colors",
                    st.template === k ? "border-accent bg-accent-soft text-fg" : "border-line text-fg-2 hover:border-line-strong hover:text-fg")}>
                  {defs.templates[k].name}
                </button>
              ))}
            </div>
            <p className="mt-2.5 text-[12px] leading-relaxed text-fg-2">{defs.templates[st.template]?.view}</p>
          </Card>

          <Card title="Legs" subtitle="Leave the premium blank to use the model price." className="md:col-span-2 xl:col-span-1" bodyClass="p-0">
            <table className="w-full table-fixed text-[12px]">
              <colgroup><col className="w-[76px]" /><col className="w-[74px]" /><col className="w-[60px]" /><col className="w-[82px]" /><col className="w-[82px]" /><col className="hidden md:table-column xl:hidden" /><col className="w-[30px]" /></colgroup>
              <thead><tr className="border-b border-line text-left text-[11px] text-muted">
                <th className="py-1.5 pl-3 font-medium">Side</th><th className="font-medium">Type</th><th className="text-right font-medium">Qty</th>
                <th className="text-right font-medium">Strike</th><th className="pr-1 text-right font-medium">Premium</th><th className="hidden pl-3 font-medium md:table-cell xl:hidden">Position</th><th />
              </tr></thead>
              <tbody>
                {st.legs.map((l, i) => {
                  const model = data?.legs[i]?.model_price;
                  return (
                    <tr key={i} className="border-b border-line last:border-0">
                      <td className="py-1 pl-3">
                        <select aria-label={`Leg ${i + 1} side`} value={l.qty >= 0 ? "buy" : "sell"} onChange={(e) => updateLeg(i, { qty: Math.abs(l.qty) * (e.target.value === "buy" ? 1 : -1) })} className={clsx(fieldCls, "h-7 w-full px-1 text-[12px]")}>
                          <option value="buy">Buy</option><option value="sell">Sell</option>
                        </select>
                      </td>
                      <td className="pl-1">
                        <select aria-label={`Leg ${i + 1} type`} value={l.kind} onChange={(e) => {
                          const kind = e.target.value as OptLeg["kind"];
                          updateLeg(i, kind === "stock" ? { kind, strike: null, premium: null, qty: Math.sign(l.qty || 1) * 100 } : { kind, strike: l.strike ?? Math.round(st.spot / step) * step, qty: l.kind === "stock" ? Math.sign(l.qty || 1) : l.qty });
                        }} className={clsx(fieldCls, "h-7 w-full px-1 text-[12px]")}>
                          <option value="call">Call</option><option value="put">Put</option><option value="stock">Stock</option>
                        </select>
                      </td>
                      <td className="pl-1"><NumInput ariaLabel={`Leg ${i + 1} quantity`} value={Math.abs(l.qty)} min={1} step={l.kind === "stock" ? 100 : 1}
                        onChange={(v) => { const n = Math.round(Math.abs(v)); if (n >= 1) updateLeg(i, { qty: n * (l.qty < 0 ? -1 : 1) }); }} /></td>
                      <td className="pl-1">{l.kind === "stock" ? <span className="block pr-1.5 text-right text-muted">—</span>
                        : <NumInput ariaLabel={`Leg ${i + 1} strike`} value={l.strike ?? 0} step={step} min={0.01} onChange={(v) => v > 0 && updateLeg(i, { strike: v })} />}</td>
                      <td className="pl-1 pr-1">{l.kind === "stock" ? <span className="num block pr-1.5 text-right text-muted">{usd(st.spot)}</span> :
                        <input aria-label={`Leg ${i + 1} premium`} type="number" min={0} step={0.05} value={l.premium ?? ""} placeholder={model !== undefined ? model.toFixed(2) : ""}
                          onChange={(e) => { const v = e.target.value === "" ? null : parseFloat(e.target.value); updateLeg(i, { premium: v === null || (Number.isFinite(v) && v >= 0) ? v : l.premium }); }}
                          className={clsx(fieldCls, "num h-7 w-full px-1.5 text-right text-[12px] placeholder:text-faint")} />}</td>
                      <td className="hidden truncate pl-3 text-fg-2 md:table-cell xl:hidden">{legLabel(l)}</td>
                      <td className="pr-1.5 text-right">
                        <button aria-label={`Remove leg ${i + 1}`} disabled={st.legs.length === 1} onClick={() => set("legs", st.legs.filter((_, j) => j !== i))}
                          className="rounded p-1 text-faint hover:bg-row-hover hover:text-neg disabled:opacity-30 disabled:hover:bg-transparent disabled:hover:text-faint"><X size={13} /></button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <div className="flex flex-wrap items-center gap-1.5 border-t border-line px-3 py-2">
              {(["call", "put", "stock"] as const).map((k) => (
                <Button key={k} variant="outline" size="sm" disabled={st.legs.length >= 8}
                  onClick={() => set("legs", [...st.legs, k === "stock" ? { kind: k, qty: 100, strike: null, premium: null } : { kind: k, qty: 1, strike: Math.round(st.spot / step) * step, premium: null }])}>
                  <Plus size={12} />{k === "stock" ? "Stock" : k === "call" ? "Call" : "Put"}
                </Button>
              ))}
              <span className="ml-auto text-[11px] text-muted">1 contract = {defs.multiplier} shares</span>
            </div>
            {legErr && <div className="px-3 pb-2 text-[12px] text-neg">{legErr}</div>}
          </Card>
        </div>

        <div className="min-w-0 space-y-3">
          {error && <ErrorState message={error} />}
          {!data ? <Loading rows={8} label="Pricing…" /> : <Results data={data} spot={st.spot} loading={loading} />}
          <IvCalculator spot={st.spot} days={st.days} rate={st.rate} div={st.div_yield} step={step} />
          <Card title="Model assumptions and limits" bodyClass="p-3.5">
            <ul className="list-disc space-y-1 pl-4 text-[12px] leading-relaxed text-fg-2">{defs.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
          </Card>
        </div>
      </div>
    </div>
  );
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="block min-w-0">
      <span className="t-label mb-1 block">{label}</span>
      {children}
      {hint && <span className="mt-0.5 block text-[10.5px] text-muted">{hint}</span>}
    </label>
  );
}

function Results({ data, spot, loading }: { data: OptOut; spot: number; loading: boolean }) {
  const mounted = useMounted();
  const be = data.breakevens;
  const lines = [{ key: "expiry", label: "At expiry", color: SERIES[0] }, { key: "today", label: "Today", color: SERIES[1] }, { key: "half", label: `In ${Math.round(data.inputs.days / 2)} days`, color: SERIES[2] }]
    .filter((l) => data.payoff[0]?.[l.key as "expiry"] !== undefined);
  const decayTicks = data.decay.length > 1 ? undefined : [0];
  return (
    <div className={clsx("space-y-3 transition-opacity", loading && "opacity-70")}>
      <StatGrid className="grid-cols-2 sm:grid-cols-3 2xl:grid-cols-6">
        <Stat label={data.is_debit ? "Net debit" : "Net credit"} value={usd(Math.abs(data.net_cost), 0)} sub={data.is_debit ? "paid to open" : "received to open"} />
        <Stat label="Max profit" value={data.profit_unbounded ? "Unlimited" : signedUsd(data.max_profit)} tone={data.profit_unbounded || (data.max_profit ?? 0) > 0 ? "text-pos" : undefined} sub="at expiry" />
        <Stat label="Max loss" value={data.loss_unbounded ? "Unlimited" : signedUsd(data.max_loss)} tone="text-neg" sub="at expiry" />
        <Stat label={be.length > 1 ? "Break-evens" : "Break-even"} value={be.length ? be.map((b) => usd(b)).join(" · ") : "None"} sub={be.length === 1 ? `${((be[0] / spot - 1) * 100).toFixed(1)}% from spot` : "at expiry"} />
        <Stat label="Prob. of profit" value={data.prob_profit === null ? "—" : pct(data.prob_profit)} hint="Risk-neutral lognormal probability that the expiry P&L is above zero. A model output, not a forecast." sub="risk-neutral" />
        <Stat label="Position delta" value={data.greeks.delta.toFixed(1)} sub="share-equivalents" hint="Shares of the underlying with the same $1 sensitivity." />
      </StatGrid>

      <Card title="Profit and loss" subtitle="Position P&L across underlying prices, at expiry and before it (model values)"
        actions={<div className="flex flex-wrap gap-3">{lines.map((l) => <LegendDot key={l.key} color={l.color} label={l.label} line />)}</div>} bodyClass="p-3">
        <div className="h-[300px]">
          {mounted && (
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={data.payoff} margin={{ top: 8, right: 12, bottom: 0, left: 4 }}>
                <CartesianGrid {...gridProps} />
                <XAxis {...axisProps} dataKey="price" type="number" domain={data.range} tickFormatter={(v) => `$${Number(v).toFixed(0)}`} tickCount={8} />
                <YAxis {...axisProps} width={64} tickFormatter={(v) => signedUsd(v)} />
                <ReferenceLine y={0} stroke="var(--border-strong)" />
                <ReferenceLine x={spot} stroke="var(--faint)" strokeDasharray="3 3" label={{ value: "Spot", position: "insideTopRight", fill: "var(--muted)", fontSize: 11 }} />
                {be.filter((b) => b >= data.range[0] && b <= data.range[1]).map((b) => <ReferenceLine key={b} x={b} stroke="var(--border-strong)" strokeDasharray="2 4" />)}
                <Tooltip cursor={{ stroke: "var(--faint)", strokeDasharray: "3 3" }} content={({ active, payload, label }) => {
                  if (!active || !payload?.length) return null;
                  return (
                    <TipCard title={<>Underlying at <span className="num">{usd(Number(label))}</span> ({((Number(label) / spot - 1) * 100).toFixed(1)}%)</>}>
                      {lines.map((l) => { const v = payload[0].payload[l.key] as number | undefined; return v === undefined ? null : (
                        <div key={l.key} className="flex justify-between gap-4"><span className="font-sans text-muted">{l.label}</span><span className={v >= 0 ? "text-pos" : "text-neg"}>{signedUsd(v)}</span></div>); })}
                    </TipCard>
                  );
                }} />
                {lines.map((l, i) => <Line key={l.key} dataKey={l.key} stroke={l.color} strokeWidth={2} strokeDasharray={i === 0 ? undefined : i === 1 ? "6 3" : "2 3"} dot={false} isAnimationActive={false} />)}
              </ComposedChart>
            </ResponsiveContainer>
          )}
        </div>
      </Card>

      <div className="grid gap-3 2xl:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
        <Card title="Greeks" subtitle="Per leg and for the whole position, in dollars per the unit shown" bodyClass="overflow-x-auto p-0">
          <table className="w-full min-w-[560px] text-[12px]">
            <thead><tr className="border-b border-line text-[11px] text-muted">
              <th className="py-1.5 pl-3 text-left font-medium">Leg</th><th className="text-right font-medium">Price</th><th className="text-right font-medium">Cash flow</th>
              {GREEKS.map((g) => <th key={g.key} className="pr-3 text-right font-medium" title={g.hint}>{g.label}</th>)}
            </tr></thead>
            <tbody className="num">
              {data.legs.map((l, i) => (
                <tr key={i} className="border-b border-line hover:bg-row-hover">
                  <td className="py-1.5 pl-3 font-sans">{legLabel(l)}{l.premium_overridden && <span className="ml-1 text-[10.5px] text-muted" title={`Model price ${usd(l.model_price)}`}>(your premium)</span>}</td>
                  <td className="text-right">{usd(l.price_used)}</td>
                  <td className={clsx("text-right", l.cash_flow >= 0 ? "text-pos" : "text-neg")}>{signedUsd(l.cash_flow)}</td>
                  {GREEKS.map((g) => <td key={g.key} className="pr-3 text-right">{l.position_greeks[g.key].toFixed(g.digits)}</td>)}
                </tr>
              ))}
              <tr className="bg-panel-2 font-medium">
                <td className="py-1.5 pl-3 font-sans">Position</td><td />
                <td className={clsx("text-right", -data.net_cost >= 0 ? "text-pos" : "text-neg")}>{signedUsd(-data.net_cost)}</td>
                {GREEKS.map((g) => <td key={g.key} className="pr-3 text-right">{data.greeks[g.key].toFixed(g.digits)}</td>)}
              </tr>
            </tbody>
          </table>
        </Card>

        <Card title="Time decay" subtitle={`P&L at today's spot as expiry approaches, with volatility held at ${pct(data.inputs.vol)}`} bodyClass="p-3">
          <div className="h-[220px]">
            {mounted && (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data.decay} margin={{ top: 8, right: 12, bottom: 0, left: 4 }}>
                  <CartesianGrid {...gridProps} />
                  <XAxis {...axisProps} dataKey="days" type="number" reversed domain={[0, "dataMax"]} ticks={decayTicks} tickFormatter={(v) => `${v}d`} />
                  <YAxis {...axisProps} width={64} tickFormatter={(v) => signedUsd(v)} />
                  <ReferenceLine y={0} stroke="var(--border-strong)" />
                  <Tooltip cursor={{ stroke: "var(--faint)", strokeDasharray: "3 3" }} content={({ active, payload }) => {
                    if (!active || !payload?.length) return null;
                    const p = payload[0].payload as OptOut["decay"][number];
                    return (
                      <TipCard title={`${p.days} day${p.days === 1 ? "" : "s"} to expiry`}>
                        <div className="flex justify-between gap-4"><span className="font-sans text-muted">P&L</span><span className={p.pnl >= 0 ? "text-pos" : "text-neg"}>{signedUsd(p.pnl)}</span></div>
                        <div className="flex justify-between gap-4"><span className="font-sans text-muted">Theta /day</span><span>{signedUsd(p.theta, 2)}</span></div>
                      </TipCard>
                    );
                  }} />
                  <Line dataKey="pnl" stroke={SERIES[0]} strokeWidth={2} dot={false} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}

function IvCalculator({ spot, days, rate, div, step }: { spot: number; days: number; rate: number; div: number; step: number }) {
  const [f, setF] = useLocalStorage("cl.options.iv", { kind: "call" as "call" | "put", strike: 0, price: 0 });
  const strike = f.strike > 0 ? f.strike : Math.round(spot / step) * step;
  const body = f.price > 0 && days >= 1 ? { kind: f.kind, price: f.price, spot, strike, days, rate, div_yield: div } : null;
  const { data, error } = useLivePost<IvOut>("/options/implied-vol", body, 300);
  return (
    <Card title="Implied volatility" subtitle="The volatility at which the model reproduces a quoted option price. Uses the spot, expiry, rate and yield above." bodyClass="flex flex-wrap items-end gap-3 p-3.5">
      <Field label="Type">
        <select aria-label="Option type" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as "call" | "put" })} className={clsx(fieldCls, "h-7 w-24 px-1.5 text-[12px]")}>
          <option value="call">Call</option><option value="put">Put</option>
        </select>
      </Field>
      <Field label="Strike"><NumInput ariaLabel="IV strike" className="w-24" value={strike} step={step} min={0.01} onChange={(v) => v > 0 && setF({ ...f, strike: v })} /></Field>
      <Field label="Option price"><NumInput ariaLabel="Quoted option price" className="w-24" value={f.price} step={0.05} min={0} onChange={(v) => setF({ ...f, price: Math.max(0, v) })} /></Field>
      <div className="min-w-[200px] flex-1 pb-1 text-[12.5px]">
        {!body ? <span className="text-muted">{days < 1 ? "Needs at least 1 day to expiry." : "Enter a quoted price to solve for volatility."}</span>
          : error ? <span className="text-neg">{error}</span>
          : data ? <span>Implied volatility <span className="num text-[15px] font-semibold">{pct(data.implied_vol, 2)}</span>
              <span className="ml-2 text-muted">delta <span className="num">{data.greeks.delta.toFixed(2)}</span> · vega <span className="num">{data.greeks.vega.toFixed(3)}</span>/pt</span></span>
          : <span className="text-muted">Solving…</span>}
      </div>
    </Card>
  );
}
