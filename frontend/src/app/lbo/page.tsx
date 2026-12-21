"use client";
import clsx from "clsx";
import { Plus, RotateCcw, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, LabelList, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Heatmap } from "@/components/charts/Heatmap";
import { axisProps, gridProps, textTick, TipCard, useMounted } from "@/components/charts/common";
import { SavedModels } from "@/components/SavedModels";
import { useWorkspace } from "@/components/Workspace";
import { Button, Card, ErrorState, Formula, Loading, Notice, NumInput, PageHeader, PctInput, Segmented, SourceTag, Stat, StatGrid } from "@/components/ui";
import type { Source } from "@/lib/api";
import { fin, mult, pct, usd } from "@/lib/format";
import { useApi, useLivePost } from "@/lib/hooks";

interface Tranche { name: string; multiple: number; rate: number; amortization: number; sweep: boolean }
interface LboA {
  ltm_revenue: number; ltm_ebitda: number; entry_multiple: number; exit_multiple: number; revenue_growth: number[]; ebitda_margin: number[];
  da_pct: number; capex_pct: number; nwc_pct: number; tax_rate: number; tranches: Tranche[]; transaction_fee_pct: number; financing_fee_pct: number;
  min_cash: number; sweep_pct: number; revolver_rate: number; interest_on_average: boolean; base_year: number;
}
interface Company { ticker: string; name: string; revenue: number; ebitda: number; net_debt: number; price: number | null; shares: number; market_cap: number | null; fiscal_year: number; is_demo: boolean; source: Source }
interface Offer { enterprise_value: number; equity_value: number; per_share: number | null; premium: number | null; current_ev_ebitda: number | null }
interface Defaults { company: Company; assumptions: LboA; rationale: Record<string, string>; notes: string[]; offer: Offer }
interface Year {
  year: number; revenue: number; revenue_growth: number; ebitda: number; ebitda_margin: number; da: number; ebit: number; interest: number;
  interest_by_tranche: number[]; revolver_interest: number; fee_amortization: number; pretax_income: number; taxes: number; net_income: number;
  capex: number; change_nwc: number; fcf: number; mandatory: number[]; sweep: number[]; opening_debt: number[]; closing_debt: number[];
  revolver: number; revolver_change: number; total_debt: number; cash: number; net_debt: number; leverage: number | null; interest_coverage: number | null;
}
interface Out {
  sources_uses: { uses: Record<string, number>; sources: Record<string, number>; total_uses: number; total_sources: number; entry_ev: number; total_debt: number; sponsor_equity: number; transaction_fees: number; financing_fees: number };
  years: Year[]; tranches: Tranche[];
  exit: { ebitda: number; multiple: number; enterprise_value: number; debt: number; cash: number; equity_value: number; moic: number | null; irr: number | null; cash_flows: number[] };
  bridge: Record<string, number>; entry_leverage: number;
  checks: { sources_equal_uses: boolean; debt_non_negative: boolean; bridge_ties: boolean; min_cash_kept: boolean; revolver_years: number[]; peak_revolver: number; iterations: number[]; warnings: string[] };
  sensitivity: { entry: number[]; exit: number[]; irr: (number | null)[][]; moic: (number | null)[][] };
  target: { irr: number; max_entry_multiple: number | null; offer?: Offer | null };
  company?: Company; offer?: Offer; notes: string[];
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="grid grid-cols-[1fr_100px] items-center gap-2 text-[12.5px]" title={hint}>
      <span className={clsx("text-fg-2", hint && "cursor-help underline decoration-line-strong decoration-dotted underline-offset-2")}>{label}</span>{children}
    </label>
  );
}

const resize = (xs: number[], n: number) => (xs.length >= n ? xs.slice(0, n) : [...xs, ...Array(n - xs.length).fill(xs[xs.length - 1] ?? 0)]);

export default function LboPage() {
  const { ticker } = useWorkspace();
  const mounted = useMounted();
  const { data: d, error: dErr, reload } = useApi<Defaults>(`/lbo/${ticker}/defaults`);
  const [a, setA] = useState<LboA | null>(null);
  const [target, setTarget] = useState(0.2);
  const [loadedFrom, setLoadedFrom] = useState<Defaults | null>(null);
  if (d !== loadedFrom) { setLoadedFrom(d); setA(d ? d.assumptions : null); }
  const body = useMemo(() => (a ? { ticker, assumptions: a, target_irr: target } : null), [a, ticker, target]);
  const { data: out, error, loading } = useLivePost<Out>("/lbo", body, 250);

  if (dErr) return <><PageHeader title={`LBO model · ${ticker}`} /><ErrorState message={dErr} onRetry={reload} /></>;
  if (!d || !a) return <><PageHeader title={`LBO model · ${ticker}`} /><Loading rows={10} label={`Structuring a buyout of ${ticker}…`} /></>;
  const set = <K extends keyof LboA>(k: K, v: LboA[K]) => setA({ ...a, [k]: v });
  const setTr = (i: number, p: Partial<Tranche>) => set("tranches", a.tranches.map((t, j) => (j === i ? { ...t, ...p } : t)));
  const n = a.revenue_growth.length;
  const yrs = a.revenue_growth.map((_, i) => `${a.base_year + i + 1}`);
  const totalLev = a.tranches.reduce((s, t) => s + t.multiple, 0);
  const c = d.company;
  const o = out?.offer ?? d.offer;
  const su = out?.sources_uses;
  const ex = out?.exit;

  return (
    <>
      <PageHeader title={<>LBO model <span className="num text-muted">·</span> <span className="num">{ticker}</span></>}
        meta={<SourceTag source={c.source} period={`FY${c.fiscal_year} EBITDA ${fin(c.ebitda, 0)}m`} />}
        description="A hypothetical take-private: sources and uses, debt schedule with mandatory amortization, a cash sweep and a revolver, and sponsor returns with entry × exit sensitivities.">
        {loading && <span className="text-[11px] text-muted">Recalculating…</span>}
        <SavedModels kind="lbo" ticker={ticker} content={{ assumptions: a, target_irr: target }}
          onLoad={(c: { assumptions: LboA; target_irr: number }) => { setA(c.assumptions); setTarget(c.target_irr); }} />
        <Button variant="outline" size="sm" onClick={() => setA(d.assumptions)}><RotateCcw size={13} /> Reset to defaults</Button>
      </PageHeader>

      {out && out.checks.warnings.length > 0 && (
        <div className="mb-3"><Notice tone="warn"><ul className="list-disc space-y-0.5 pl-4">{out.checks.warnings.map((w) => <li key={w}>{w}</li>)}</ul></Notice></div>
      )}
      {error && <div className="mb-3"><ErrorState message={error} /></div>}

      {out && su && ex && (
        <StatGrid className="mb-3 grid-cols-2 md:grid-cols-3 2xl:grid-cols-6">
          <Stat label="Entry enterprise value" value={`$${fin(su.entry_ev, 0)}m`} sub={`${mult(a.entry_multiple, 1)} FY${c.fiscal_year} EBITDA`} />
          <Stat label="Offer per share" value={usd(o.per_share)} sub={o.premium !== null ? `${o.premium >= 0 ? "+" : ""}${pct(o.premium, 1)} vs ${usd(c.price)}` : "no market price"} />
          <Stat label="Sponsor equity" value={`$${fin(su.sponsor_equity, 0)}m`} sub={`${pct(su.sponsor_equity / su.total_uses, 0)} of sources`} />
          <Stat label="Exit equity value" value={`$${fin(ex.equity_value, 0)}m`} sub={`${mult(ex.multiple, 1)} × ${a.base_year + n} EBITDA`} />
          <Stat label="IRR" value={ex.irr !== null ? pct(ex.irr, 1) : "n/a"} tone={ex.irr === null ? undefined : ex.irr >= target ? "text-pos" : "text-neg"} sub={`${n}-year hold · target ${pct(target, 0)}`} />
          <Stat label="MOIC" value={ex.moic !== null ? `${ex.moic.toFixed(2)}x` : "n/a"} sub={out.target.max_entry_multiple ? `max ${mult(out.target.max_entry_multiple, 1)} for ${pct(target, 0)}` : `${pct(target, 0)} not reachable`} />
        </StatGrid>
      )}

      <div className="grid gap-3 xl:grid-cols-[420px_minmax(0,1fr)]">
        <div className="min-w-0 space-y-3">
          <Card title="Transaction" subtitle={`${c.name} · FY${c.fiscal_year} revenue $${fin(c.revenue, 0)}m, EBITDA $${fin(c.ebitda, 0)}m`}>
            <div className="space-y-1.5">
              <Field label="Entry EV / EBITDA" hint={d.rationale.entry_multiple}><NumInput ariaLabel="Entry multiple" value={a.entry_multiple} step={0.5} suffix="x" onChange={(v) => set("entry_multiple", v)} /></Field>
              <Field label="Exit EV / EBITDA" hint={d.rationale.exit_multiple}><NumInput ariaLabel="Exit multiple" value={a.exit_multiple} step={0.5} suffix="x" onChange={(v) => set("exit_multiple", v)} /></Field>
              <Field label="Holding period">
                <select aria-label="Holding period" value={n} className="num h-[30px] rounded-[4px] border border-line bg-panel-2 px-1.5 text-right text-[13px] outline-none focus:border-accent"
                  onChange={(e) => { const k = Number(e.target.value); setA({ ...a, revenue_growth: resize(a.revenue_growth, k), ebitda_margin: resize(a.ebitda_margin, k) }); }}>
                  {[3, 4, 5, 6, 7].map((k) => <option key={k} value={k}>{k} years</option>)}
                </select>
              </Field>
              <Field label="Target IRR"><PctInput ariaLabel="Target IRR" value={target} step={1} onChange={(v) => setTarget(v)} /></Field>
              <Field label="Transaction fees, % of EV"><PctInput ariaLabel="Transaction fees" value={a.transaction_fee_pct} step={0.25} onChange={(v) => set("transaction_fee_pct", Math.max(0, v))} /></Field>
              <Field label="Financing fees, % of debt"><PctInput ariaLabel="Financing fees" value={a.financing_fee_pct} step={0.25} onChange={(v) => set("financing_fee_pct", Math.max(0, v))} /></Field>
              <Field label="Minimum cash ($m)" hint={d.rationale.min_cash}><NumInput ariaLabel="Minimum cash" value={a.min_cash} step={10} onChange={(v) => set("min_cash", Math.max(0, v))} /></Field>
            </div>
            {o.current_ev_ebitda !== null && <p className="mt-2 text-[11.5px] text-muted">The market values {c.ticker} at {mult(o.current_ev_ebitda, 1)} EBITDA today; the entry multiple implies {usd(o.per_share)} a share.</p>}
          </Card>

          <Card title="Debt financing" subtitle={`${mult(totalLev, 1)} EBITDA total · hover for how rates were set`}
            actions={<Button size="sm" variant="ghost" disabled={a.tranches.length >= 4} onClick={() => set("tranches", [...a.tranches, { name: `Tranche ${a.tranches.length + 1}`, multiple: 0.5, rate: 0.11, amortization: 0, sweep: false }])}><Plus size={12} /> Tranche</Button>}>
            <div className="-mx-1 overflow-x-auto px-1" title={d.rationale.debt}>
              <table className="w-full min-w-[360px] text-[12px]">
                <thead><tr className="text-[10.5px] text-muted"><th className="pb-1 text-left font-medium">Tranche</th><th className="pb-1 text-right font-medium">x EBITDA</th><th className="pb-1 text-right font-medium">Rate</th><th className="pb-1 text-right font-medium">Amort./yr</th><th className="pb-1 text-center font-medium">Sweep</th><th /></tr></thead>
                <tbody>
                  {a.tranches.map((t, i) => (
                    <tr key={i}>
                      <td className="py-[3px] pr-1"><input aria-label={`Tranche ${i + 1} name`} value={t.name} onChange={(e) => setTr(i, { name: e.target.value })} className="h-[28px] w-full rounded-[4px] border border-line bg-panel-2 px-1.5 text-[12px] outline-none focus:border-accent" /></td>
                      <td className="w-[64px] px-[2px]"><NumInput ariaLabel={`${t.name} leverage`} value={t.multiple} step={0.25} onChange={(v) => setTr(i, { multiple: Math.max(0, v) })} /></td>
                      <td className="w-[62px] px-[2px]"><PctInput compact ariaLabel={`${t.name} rate`} value={t.rate} step={0.25} onChange={(v) => setTr(i, { rate: Math.max(0, v) })} /></td>
                      <td className="w-[58px] px-[2px]"><PctInput compact ariaLabel={`${t.name} amortization`} value={t.amortization} step={1} onChange={(v) => setTr(i, { amortization: Math.min(1, Math.max(0, v)) })} /></td>
                      <td className="w-[44px] text-center"><input type="checkbox" aria-label={`${t.name} cash sweep`} checked={t.sweep} onChange={(e) => setTr(i, { sweep: e.target.checked })} /></td>
                      <td className="w-[24px] text-right"><button aria-label={`Remove ${t.name}`} disabled={a.tranches.length <= 1} onClick={() => set("tranches", a.tranches.filter((_, j) => j !== i))} className="text-faint hover:text-neg disabled:opacity-30"><Trash2 size={12} /></button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-2 space-y-1.5 border-t border-line pt-2">
              <Field label="Cash sweep, % of excess cash"><PctInput ariaLabel="Sweep" value={a.sweep_pct} step={5} onChange={(v) => set("sweep_pct", Math.min(1, Math.max(0, v)))} /></Field>
              <Field label="Revolver rate (drawn if cash runs short)"><PctInput ariaLabel="Revolver rate" value={a.revolver_rate} step={0.25} onChange={(v) => set("revolver_rate", Math.max(0, v))} /></Field>
              <div className="flex items-center justify-between gap-2 pt-1 text-[12.5px]">
                <span className="text-fg-2">Interest on</span>
                <Segmented ariaLabel="Interest basis" value={a.interest_on_average ? "avg" : "open"} onChange={(x) => set("interest_on_average", x === "avg")}
                  options={[{ value: "avg", label: "Average balances" }, { value: "open", label: "Opening balances" }]} />
              </div>
            </div>
          </Card>

          <Card title="Operating plan" subtitle={d.rationale.operations}>
            <div className="-mx-1 overflow-x-auto px-1"><table className="w-full min-w-[340px]">
              <thead><tr><th />{yrs.map((y) => <th key={y} className="num pb-1 text-right text-[10.5px] font-medium text-muted">{y}E</th>)}</tr></thead>
              <tbody>
                {(["revenue_growth", "ebitda_margin"] as const).map((k) => (
                  <tr key={k}>
                    <td className="whitespace-nowrap py-1 pr-2 text-[12.5px] text-fg-2">{k === "revenue_growth" ? "Revenue growth" : "EBITDA margin"}</td>
                    {a[k].map((x, i) => <td key={i} className="px-[2px] py-[3px]"><PctInput compact ariaLabel={`${k} year ${i + 1}`} value={x} onChange={(v) => set(k, a[k].map((y, j) => (j === i ? v : y)))} /></td>)}
                  </tr>
                ))}
              </tbody>
            </table></div>
            <div className="mt-2 space-y-1.5 border-t border-line pt-2">
              <Field label="D&A % revenue"><PctInput ariaLabel="D&A" value={a.da_pct} step={0.25} onChange={(v) => set("da_pct", v)} /></Field>
              <Field label="CapEx % revenue"><PctInput ariaLabel="CapEx" value={a.capex_pct} step={0.25} onChange={(v) => set("capex_pct", v)} /></Field>
              <Field label="ΔNWC % of Δrevenue"><PctInput ariaLabel="NWC" value={a.nwc_pct} step={0.5} onChange={(v) => set("nwc_pct", v)} /></Field>
              <Field label="Tax rate"><PctInput ariaLabel="Tax rate" value={a.tax_rate} step={0.5} onChange={(v) => set("tax_rate", v)} /></Field>
            </div>
          </Card>
        </div>

        <div className="min-w-0 space-y-3">
          {!out ? (!error && <Loading rows={12} />) : (
            <>
              <div className="grid gap-3 lg:grid-cols-2 xl:grid-cols-1 2xl:grid-cols-2">
                <Card title="Sources and uses" subtitle={out.checks.sources_equal_uses ? "Sources equal uses ✓" : "Sources do not equal uses"} bodyClass="p-0">
                  <table className="tbl dense">
                    <thead><tr><th>Sources</th><th className="text-right">$m</th><th className="text-right">x EBITDA</th><th className="text-right">%</th></tr></thead>
                    <tbody>
                      {Object.entries(out.sources_uses.sources).map(([k, x]) => (
                        <tr key={k}><td>{k}</td><td className="num text-right">{fin(x, 0)}</td><td className="num text-right text-muted">{mult(x / a.ltm_ebitda, 1)}</td><td className="num text-right text-muted">{pct(x / su!.total_sources, 0)}</td></tr>
                      ))}
                      <tr className="total"><td>Total sources</td><td className="num text-right">{fin(su!.total_sources, 0)}</td><td className="num text-right">{mult(su!.total_sources / a.ltm_ebitda, 1)}</td><td className="num text-right">100%</td></tr>
                    </tbody>
                  </table>
                  <table className="tbl dense border-t border-line">
                    <thead><tr><th>Uses</th><th className="text-right">$m</th><th className="text-right">%</th></tr></thead>
                    <tbody>
                      {Object.entries(out.sources_uses.uses).map(([k, x]) => (
                        <tr key={k}><td>{k}</td><td className="num text-right">{fin(x, 0)}</td><td className="num text-right text-muted">{pct(x / su!.total_uses, 0)}</td></tr>
                      ))}
                      <tr className="total"><td>Total uses</td><td className="num text-right">{fin(su!.total_uses, 0)}</td><td className="num text-right">100%</td></tr>
                    </tbody>
                  </table>
                  <div className="px-3 py-2 text-[11.5px] text-muted">
                    Purchase EV {fin(su!.entry_ev, 0)} = equity {fin(o.equity_value, 0)} ({usd(o.per_share)} × {fin(c.shares, 1)}m shares) + net debt refinanced {fin(c.net_debt, 0)}.
                  </div>
                </Card>

                <Card title="Value creation" subtitle={`Exit equity − sponsor equity = $${fin(ex!.equity_value - su!.sponsor_equity, 0)}m${out.checks.bridge_ties ? " ✓" : ""}`}>
                  {mounted && (
                    <div className="h-[210px]">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={Object.entries(out.bridge).map(([k, v]) => ({ k, v }))} layout="vertical" margin={{ left: 8, right: 56, top: 4, bottom: 4 }}>
                          <CartesianGrid {...gridProps} horizontal={false} />
                          <XAxis type="number" {...axisProps} tickFormatter={(x) => fin(x, 0)} />
                          <YAxis type="category" dataKey="k" {...axisProps} width={128} tick={textTick} interval={0} />
                          <ReferenceLine x={0} stroke="var(--border-strong)" />
                          <Tooltip cursor={{ fill: "var(--row-hover)" }} content={({ active, payload }) => active && payload?.[0] ? <TipCard title={String(payload[0].payload.k)}>${fin(payload[0].payload.v as number, 0)}m</TipCard> : null} />
                          <Bar dataKey="v" barSize={16} isAnimationActive={false}>
                            {Object.values(out.bridge).map((v, i) => <Cell key={i} fill={v >= 0 ? "var(--pos)" : "var(--neg)"} />)}
                            <LabelList dataKey="v" content={(p) => {
                              // Place the value just past the bar's right edge (for a negative bar that edge is the zero line).
                              const x = Number(p.x), w = Number(p.width), y = Number(p.y), h = Number(p.height);
                              return <text x={Math.max(x, x + w) + 4} y={y + h / 2} dominantBaseline="central" className="num" style={{ fontSize: 11, fill: "var(--fg-2)" }}>{fin(Number(p.value), 0)}</text>;
                            }} />
                          </Bar>
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                  <Formula label="How the bridge adds up">
                    EBITDA growth × entry multiple + (exit − entry multiple) × exit EBITDA + debt repaid + cash built − fees = exit equity − sponsor equity.
                    Exit equity {fin(ex!.equity_value, 0)} = exit EV {fin(ex!.enterprise_value, 0)} − debt {fin(ex!.debt, 0)} + cash {fin(ex!.cash, 0)}.
                  </Formula>
                </Card>
              </div>

              <Card title="Debt schedule and free cash flow" subtitle="$ millions · repayments come from free cash flow after mandatory amortization" bodyClass="p-0">
                <div className="overflow-x-auto">
                  <table className="tbl dense min-w-[720px]">
                    <thead><tr><th>FY</th><th className="text-right">Close</th>{out.years.map((y) => <th key={y.year} className="text-right">{y.year}E</th>)}</tr></thead>
                    <tbody>
                      <Row label="Revenue" vals={out.years.map((y) => y.revenue)} first={a.ltm_revenue} />
                      <Row label="EBITDA" vals={out.years.map((y) => y.ebitda)} first={a.ltm_ebitda} cls="sub" />
                      <Row label="− Cash interest" vals={out.years.map((y) => -y.interest)} />
                      <Row label="− Fee amortization (non-cash)" vals={out.years.map((y) => -y.fee_amortization)} />
                      <Row label="− Taxes" vals={out.years.map((y) => -y.taxes)} />
                      <Row label="Net income" vals={out.years.map((y) => y.net_income)} cls="sub" />
                      <Row label="− CapEx and ΔNWC, + D&A and fee amortization" vals={out.years.map((y) => y.fcf - y.net_income)} />
                      <Row label="Free cash flow for debt repayment" vals={out.years.map((y) => y.fcf)} cls="sub" />
                      {out.tranches.map((t, i) => (
                        <Row key={t.name + i} label={`${t.name} balance`} vals={out.years.map((y) => y.closing_debt[i])} first={out.sources_uses.sources[t.name]} cls={i === 0 ? "sep" : undefined}
                          sub={out.years.map((y) => (y.mandatory[i] + y.sweep[i] > 0.0005 ? `−${fin(y.mandatory[i], 0)} mand. −${fin(y.sweep[i], 0)} sweep` : ""))} />
                      ))}
                      <Row label="Revolver" vals={out.years.map((y) => y.revolver)} first={0} />
                      <Row label="Cash" vals={out.years.map((y) => y.cash)} first={a.min_cash} />
                      <Row label="Net debt / EBITDA" vals={out.years.map((y) => y.leverage)} first={out.entry_leverage - a.min_cash / a.ltm_ebitda} kind="x" cls="sep" />
                      <Row label="EBITDA / cash interest" vals={out.years.map((y) => y.interest_coverage)} kind="x" />
                    </tbody>
                  </table>
                </div>
              </Card>

              <div className="grid gap-3 lg:grid-cols-2 xl:grid-cols-1 2xl:grid-cols-2">
                {(["irr", "moic"] as const).map((k) => (
                  <Card key={k} title={k === "irr" ? "IRR: entry × exit multiple" : "MOIC: entry × exit multiple"}
                    subtitle={k === "irr" ? `Green above the ${pct(target, 0)} target, red below · outlined = current` : "Multiple of invested equity · outlined = current"}>
                    <Heatmap rowHeader="Entry ↓ / Exit →" rowLabels={out.sensitivity.entry.map((x) => mult(x, 1))} colLabels={out.sensitivity.exit.map((x) => mult(x, 1))}
                      values={out.sensitivity[k]} center={k === "irr" ? target : 2.0}
                      highlight={[out.sensitivity.entry.indexOf(Math.round(a.entry_multiple * 100) / 100), out.sensitivity.exit.indexOf(Math.round(a.exit_multiple * 100) / 100)]}
                      format={(v) => (v === null ? "n/a" : k === "irr" ? pct(v, 1) : `${v.toFixed(2)}x`)} />
                  </Card>
                ))}
              </div>

              {out.target.max_entry_multiple !== null && out.target.offer && (
                <Notice>
                  To earn {pct(target, 0)} with this financing and a {mult(a.exit_multiple, 1)} exit, a sponsor could pay up to {mult(out.target.max_entry_multiple, 1)} EBITDA:
                  {" "}{usd(out.target.offer.per_share)} a share{out.target.offer.premium !== null && <> ({out.target.offer.premium >= 0 ? "+" : ""}{pct(out.target.offer.premium, 1)} vs today&apos;s price)</>}.
                  This is the &quot;LBO floor&quot; valuation: what a financial buyer could afford, not what the company is worth to a strategic buyer.
                </Notice>
              )}
              <Notice><ul className="list-disc space-y-0.5 pl-4">{out.notes.map((x) => <li key={x}>{x}</li>)}</ul></Notice>
            </>
          )}
        </div>
      </div>
    </>
  );
}

function Row({ label, vals, first, cls, kind = "money", sub }: { label: string; vals: (number | null)[]; first?: number; cls?: string; kind?: "money" | "x"; sub?: string[] }) {
  const f = (x: number | null | undefined) => (x === null || x === undefined ? "—" : kind === "x" ? mult(x, 1) : Math.abs(x) < 0.5 ? "0" : fin(x, 0));
  return (
    <tr className={cls}>
      <td>{label}</td>
      <td className="num text-right text-muted">{first === undefined ? "" : f(first)}</td>
      {vals.map((x, i) => <td key={i} className="num text-right" title={sub?.[i] || undefined}>{f(x)}</td>)}
    </tr>
  );
}
