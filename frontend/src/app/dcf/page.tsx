"use client";
import clsx from "clsx";
import { RotateCcw } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, LabelList, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Heatmap } from "@/components/charts/Heatmap";
import { axisProps, gridProps, SERIES, textTick, tooltipStyle, useMounted } from "@/components/charts/common";
import { Button, Card, Delta, ErrorState, Formula, Loading, Notice, NumInput, PageHeader, PctInput, Segmented, SourceTag, Stat, StatGrid, Table } from "@/components/ui";
import { SavedModels } from "@/components/SavedModels";
import { useWorkspace } from "@/components/Workspace";
import type { Source } from "@/lib/api";
import { useApi, useLivePost } from "@/lib/hooks";
import { fin, millions, mult, pct, usd } from "@/lib/format";
import { DCF_IMPORT_KEY, type DcfImport } from "@/lib/model3";

/** A pending hand-off from the three-statement model, if one was sent for this ticker. */
function readImport(ticker: string): DcfImport | null {
  if (typeof window === "undefined") return null;
  try { const raw = sessionStorage.getItem(DCF_IMPORT_KEY(ticker)); return raw ? (JSON.parse(raw) as DcfImport) : null; } catch { return null; }
}

interface Assumptions {
  base_revenue: number; revenue_growth: number[]; ebit_margin: number[]; tax_rate: number; da_pct: number[]; capex_pct: number[];
  nwc_pct: number; wacc: number; terminal_growth: number; exit_multiple: number; net_debt: number; shares_outstanding: number;
  current_price: number | null; terminal_method: "perpetuity" | "exit_multiple"; mid_year: boolean; base_year: number;
}
interface Scenario { name: string; growth_shift: number; margin_shift: number; wacc_shift: number; terminal_growth_shift: number; exit_multiple_shift: number; probability: number }
interface WaccInputs { risk_free_rate: number; beta: number; equity_risk_premium: number; pre_tax_cost_of_debt: number; tax_rate: number; equity_value: number; debt_value: number; size_premium: number }
interface WaccOut { cost_of_equity: number; after_tax_cost_of_debt: number; weight_equity: number; weight_debt: number; wacc: number; formula: Record<string, string>; warnings?: string[] }
interface Defaults { assumptions: Assumptions; rationale: Record<string, string>; wacc_inputs: WaccInputs; wacc: WaccOut; wacc_notes: Record<string, string>; scenarios: Scenario[]; is_demo: boolean; source: Source; fiscal_years: number[] }
interface Projection { year: number; revenue: number; revenue_growth: number; ebit: number; ebit_margin: number; taxes: number; nopat: number; da: number; capex: number; change_nwc: number; ebitda: number; ufcf: number; discount_period: number; discount_factor: number; pv_ufcf: number; formulas: Record<string, string> }
interface Sens { wacc: number[]; second_axis: "terminal_growth" | "exit_multiple"; second_values: number[]; values: (number | null)[][] }
interface Reverse {
  available: boolean; price: number | null; projection_years: number; base_growth_cagr: number; search_range: [number, number]; held_constant: string[];
  reason?: string; implied_growth?: number; gap_vs_base?: number; value_at_implied_growth?: number; final_year_revenue?: number; base_final_year_revenue?: number;
  multiple_solutions?: boolean; formula?: string;
}
interface DcfOut {
  result: { projections: Projection[]; sum_pv_fcf: number; terminal_value: number; terminal_discount_period: number; pv_terminal_value: number; terminal_value_share_of_ev: number; enterprise_value: number; net_debt: number; equity_value: number; value_per_share: number; current_price: number | null; upside: number | null; cross_check: { perpetuity_tv: number | null; exit_multiple_tv: number; implied_exit_multiple: number | null; implied_perpetual_growth: number | null; timing_note: string | null }; warnings: string[]; formulas: Record<string, string | null> };
  sensitivity: Sens; sensitivity_alt: Sens;
  scenarios: { scenarios: (Scenario & { value_per_share: number | null; upside: number | null; error: string | null })[]; probability_weighted_value: number | null; note: string | null };
  reverse: Reverse;
}

/** Reverse DCF: the constant revenue growth at which the model value equals the market price. */
function ReverseDcf({ rv, years }: { rv: Reverse; years: string[] }) {
  const span = `${years[0]}–${years[years.length - 1]}`;
  return (
    <Card title="Reverse DCF: growth implied by the price" subtitle={`Constant annual revenue growth over ${span} that makes the model value equal the market price · everything else held as entered`}>
      {!rv.available ? <Notice tone="warn">{rv.reason}</Notice> : (
        <div className="space-y-2.5">
          <div className="grid grid-cols-3 gap-2 text-[12.5px]">
            <div><div className="t-label">Market-implied</div><div className="num text-[20px] font-semibold text-accent">{pct(rv.implied_growth!, 1)}</div><div className="text-[11px] text-muted">a year, {rv.projection_years} years</div></div>
            <div><div className="t-label">Your base case</div><div className="num text-[20px] font-semibold">{pct(rv.base_growth_cagr, 1)}</div><div className="text-[11px] text-muted">compound annual</div></div>
            <div><div className="t-label">Gap</div><div className={clsx("num text-[20px] font-semibold", rv.gap_vs_base! > 0 ? "text-warn-fg" : "text-pos")}>{rv.gap_vs_base! > 0 ? "+" : ""}{(rv.gap_vs_base! * 100).toFixed(1)} pts</div><div className="text-[11px] text-muted">implied − base</div></div>
          </div>
          <p className="text-[12.5px] leading-relaxed text-fg-2">
            At {usd(rv.price)} the market is pricing revenue growth of {pct(rv.implied_growth!, 1)} a year, reaching {millions(rv.final_year_revenue!)} by {years[years.length - 1]} versus {millions(rv.base_final_year_revenue!)} in your base case.{" "}
            {rv.gap_vs_base! > 0.005 ? "The price needs faster growth than you assume, which is why the model shows downside." : rv.gap_vs_base! < -0.005 ? "The price needs slower growth than you assume, which is why the model shows upside." : "The price is consistent with your growth assumption."}
          </p>
          {rv.multiple_solutions && <Notice tone="warn">More than one growth rate gives this price, because faster growth needs more reinvestment than it earns at these margins; the lowest is shown.</Notice>}
          <Formula label="Show the solve">{rv.formula}<div className="mt-1 text-muted">Held constant: {rv.held_constant.join(", ")}. Solved by scanning {pct(rv.search_range[0], 0)} to {pct(rv.search_range[1], 0)} for a sign change, then bisection.</div></Formula>
        </div>
      )}
    </Card>
  );
}

const ROWS: [keyof Projection, string, "money" | "pct" | "df"][] = [
  ["revenue", "Revenue", "money"], ["revenue_growth", "  growth", "pct"], ["ebit", "EBIT", "money"], ["ebit_margin", "  EBIT margin", "pct"],
  ["taxes", "− Taxes on EBIT", "money"], ["nopat", "NOPAT", "money"], ["da", "+ Depreciation & amortization", "money"], ["capex", "− Capital expenditures", "money"],
  ["change_nwc", "− Change in net working capital", "money"], ["ufcf", "Unlevered free cash flow", "money"], ["discount_factor", "× Discount factor", "df"], ["pv_ufcf", "Present value of UFCF", "money"],
];

function YearRow({ label, values, onChange, hint, min, max }: { label: string; values: number[]; onChange: (v: number[]) => void; hint?: string; min?: number; max?: number }) {
  return (
    <tr>
      <td className={clsx("whitespace-nowrap py-1 pr-2 text-[12.5px] text-fg-2", hint && "cursor-help underline decoration-line-strong decoration-dotted underline-offset-2")} title={hint}>{label}</td>
      {values.map((v, i) => (
        <td key={i} className="px-[2px] py-[3px]"><PctInput compact ariaLabel={`${label} year ${i + 1}`} value={v} min={min} max={max} onChange={(x) => onChange(values.map((y, j) => (j === i ? x : y)))} /></td>
      ))}
    </tr>
  );
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="grid grid-cols-[1fr_108px] items-center gap-2 text-[12.5px]" title={hint}>
      <span className={clsx("text-fg-2", hint && "cursor-help underline decoration-line-strong decoration-dotted underline-offset-2")}>{label}</span>{children}
    </label>
  );
}

export default function DcfPage() {
  const { ticker } = useWorkspace();
  const mounted = useMounted();
  const { data: d, error: dErr, loading: dLoading, reload } = useApi<Defaults>(`/dcf/${ticker}/defaults`);
  const [a, setA] = useState<Assumptions | null>(null);
  const [w, setW] = useState<WaccInputs | null>(null);
  const [useCalcWacc, setUseCalcWacc] = useState(true);
  const [scen, setScen] = useState<Scenario[]>([]);
  const [openRow, setOpenRow] = useState<string | null>(null);

  const [imported, setImported] = useState<DcfImport | null>(null);
  const reset = (src: Defaults | null = d, imp: DcfImport | null = null) => { if (src) { setA(imp ? { ...src.assumptions, ...imp.inputs } : src.assumptions); setImported(imp); setW({ ...src.wacc_inputs, size_premium: src.wacc_inputs.size_premium ?? 0 }); setScen(src.scenarios); setUseCalcWacc(true); } };
  // New defaults (another ticker, or a reload) replace the editable model - adjusted during render, not in an effect.
  const [loadedFrom, setLoadedFrom] = useState<Defaults | null>(null);
  if (d !== loadedFrom) { setLoadedFrom(d); reset(d, d ? readImport(ticker) : null); }
  // The hand-off is used once: clear it after it has been applied.
  useEffect(() => { if (imported) sessionStorage.removeItem(DCF_IMPORT_KEY(ticker)); }, [imported, ticker]);

  const { data: wOut, error: wErr } = useLivePost<WaccOut>("/wacc", w, 150);
  const effectiveWacc = useCalcWacc && wOut ? Math.round(wOut.wacc * 1e6) / 1e6 : a?.wacc ?? 0;
  const body = useMemo(() => (a ? { ...a, wacc: effectiveWacc, scenarios: scen } : null), [a, effectiveWacc, scen]);
  const { data: out, error, loading } = useLivePost<DcfOut>("/dcf", body);
  // Share the edited model with the report generator (session-scoped, per ticker).
  useEffect(() => { if (body && d) sessionStorage.setItem(`cl.dcf.${ticker}`, JSON.stringify(body)); }, [body, d, ticker]);
  // Remember the latest modelled value so the dashboard can list recent valuations.
  const vps = out?.result.value_per_share;
  useEffect(() => {
    if (!out || vps === undefined || !Number.isFinite(vps)) return;
    localStorage.setItem(`cl.val.${ticker}`, JSON.stringify({ value: vps, price: out.result.current_price, upside: out.result.upside, wacc: effectiveWacc, at: new Date().toISOString() }));
  }, [out, vps, ticker, effectiveWacc]);

  if (dErr) return <><PageHeader title={`DCF valuation · ${ticker}`} /><ErrorState message={dErr} onRetry={reload} /></>;
  if (dLoading || !d || !a || !w) return <><PageHeader title={`DCF valuation · ${ticker}`} /><Loading rows={10} label={`Building default model for ${ticker}…`} /></>;
  const set = <K extends keyof Assumptions>(k: K, v: Assumptions[K]) => setA({ ...a, [k]: v });
  const r = out?.result;
  const years = a.revenue_growth.map((_, i) => `FY${a.base_year + i + 1}E`);
  const probSum = scen.reduce((s, x) => s + x.probability, 0);

  return (
    <>
      <PageHeader title={<>DCF valuation <span className="num text-muted">·</span> <span className="num">{ticker}</span></>}
        meta={<SourceTag source={d.source} period={`base year FY${a.base_year}`} />}
        description="Unlevered free cash flow, CAPM-based WACC. Outputs recalculate as you edit; click any projection row or ƒ link for the arithmetic.">
        {loading && <span className="text-[11px] text-muted">Recalculating…</span>}
        <SavedModels kind="dcf" ticker={ticker} content={{ assumptions: a, wacc_inputs: w, use_calc_wacc: useCalcWacc, scenarios: scen }}
          onLoad={(c: { assumptions: Assumptions; wacc_inputs: WaccInputs; use_calc_wacc: boolean; scenarios: Scenario[] }) => { setA(c.assumptions); setW(c.wacc_inputs); setUseCalcWacc(c.use_calc_wacc); setScen(c.scenarios); setImported(null); }} />
        <Button variant="outline" size="sm" onClick={() => reset()}><RotateCcw size={13} /> Reset to defaults</Button>
      </PageHeader>

      {imported && (
        <div className="mb-3"><Notice>
          Growth, EBIT margin, D&amp;A, CapEx, working capital, tax rate, net debt and shares were imported from the {imported.from} at{" "}
          {new Date(imported.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}. WACC and the terminal value are this page&apos;s own. Reset to defaults to discard them.
        </Notice></div>
      )}
      {r && (
        // On phones the strip stays under the sticky header, so the value is in view while inputs are edited.
        <div className="sticky top-14 z-20 mb-3 rounded-md bg-panel shadow-sm md:static md:bg-transparent md:shadow-none xl:hidden">
        <a href="#dcf-outputs" className="grid grid-cols-3 gap-2 rounded-md border border-line border-l-[3px] border-l-accent bg-accent-soft px-3 py-2" aria-label="Jump to the valuation results">
          <span><span className="t-label block">Value / share</span><span className="num text-[17px] font-semibold text-accent">{usd(r.value_per_share)}</span></span>
          <span><span className="t-label block">Price</span><span className="num text-[17px] font-semibold">{usd(r.current_price)}</span></span>
          <span><span className="t-label block">Upside</span><span className="num text-[17px] font-semibold"><Delta value={r.upside} digits={1} /></span></span>
        </a>
        </div>
      )}
      <div className="grid gap-3 xl:grid-cols-[460px_minmax(0,1fr)]">
        {/* ------------------------------------------------ assumptions */}
        <div className="min-w-0 space-y-3">
          <Card title="Operating assumptions" subtitle="Defaults derived from reported history · hover an underlined label for the rationale">
            <div className="-mx-1 overflow-x-auto px-1"><table className="w-full min-w-[380px]">
              <thead><tr><th />{years.map((y) => <th key={y} className="num pb-1 text-right text-[10.5px] font-medium text-muted">{y}</th>)}</tr></thead>
              <tbody>
                <YearRow label="Revenue growth" hint={d.rationale.revenue_growth} values={a.revenue_growth} min={-0.5} max={1} onChange={(v) => set("revenue_growth", v)} />
                <YearRow label="EBIT margin" hint={d.rationale.ebit_margin} values={a.ebit_margin} min={-0.5} max={0.8} onChange={(v) => set("ebit_margin", v)} />
                <YearRow label="D&A % rev" hint={d.rationale.da_pct} values={a.da_pct} min={0} max={0.5} onChange={(v) => set("da_pct", v)} />
                <YearRow label="CapEx % rev" hint={d.rationale.capex_pct} values={a.capex_pct} min={0} max={0.6} onChange={(v) => set("capex_pct", v)} />
              </tbody>
            </table></div>
            <div className="mt-2.5 space-y-1.5 border-t border-line pt-2.5">
              <Field label="Tax rate" hint={d.rationale.tax_rate}><PctInput ariaLabel="Tax rate" value={a.tax_rate} min={0} max={0.6} onChange={(v) => set("tax_rate", v)} /></Field>
              <Field label="ΔNWC, % of incremental revenue" hint={d.rationale.nwc_pct}><PctInput ariaLabel="NWC" value={a.nwc_pct} onChange={(v) => set("nwc_pct", v)} /></Field>
              <Field label="Base revenue (FY actual, $m)"><NumInput ariaLabel="Base revenue" value={a.base_revenue} step={100} onChange={(v) => set("base_revenue", v)} /></Field>
              <Field label="Net debt ($m)" hint={d.rationale.net_debt}><NumInput ariaLabel="Net debt" value={a.net_debt} step={100} onChange={(v) => set("net_debt", v)} /></Field>
              <Field label="Diluted shares (m)"><NumInput ariaLabel="Shares" value={a.shares_outstanding} step={1} onChange={(v) => set("shares_outstanding", v)} /></Field>
            </div>
          </Card>

          <Card title="Terminal value" subtitle="Both methods are always computed as a cross-check">
            <div className="mb-2.5 flex flex-wrap items-center gap-3">
              <Segmented ariaLabel="Terminal method" value={a.terminal_method} onChange={(v) => set("terminal_method", v)} options={[{ value: "perpetuity", label: "Perpetuity growth" }, { value: "exit_multiple", label: "Exit multiple" }]} />
              <label className="flex cursor-pointer items-center gap-1.5 text-[11.5px] text-muted hover:text-fg"><input type="checkbox" checked={a.mid_year} onChange={(e) => set("mid_year", e.target.checked)} /> Mid-year convention</label>
            </div>
            <div className="space-y-1.5">
              <Field label="Terminal growth (g)" hint={d.rationale.terminal_growth}><PctInput ariaLabel="Terminal growth" value={a.terminal_growth} step={0.25} onChange={(v) => set("terminal_growth", v)} /></Field>
              <Field label="Exit EV/EBITDA multiple" hint={d.rationale.exit_multiple}><NumInput ariaLabel="Exit multiple" value={a.exit_multiple} step={0.5} suffix="x" onChange={(v) => set("exit_multiple", v)} /></Field>
            </div>
          </Card>

          <Card title="WACC calculator (CAPM)" subtitle="kₑ = r_f + β × ERP + size premium · WACC = E/V·kₑ + D/V·k_d(1−t)">
            <div className="space-y-1.5">
              <Field label="Risk-free rate" hint={d.wacc_notes.risk_free_rate}><PctInput ariaLabel="Risk-free" value={w.risk_free_rate} step={0.1} onChange={(v) => setW({ ...w, risk_free_rate: v })} /></Field>
              <Field label="Beta (β)" hint={d.wacc_notes.beta}><NumInput ariaLabel="Beta" value={w.beta} step={0.05} onChange={(v) => setW({ ...w, beta: v })} /></Field>
              <Field label="Equity risk premium" hint={d.wacc_notes.equity_risk_premium}><PctInput ariaLabel="ERP" value={w.equity_risk_premium} step={0.25} onChange={(v) => setW({ ...w, equity_risk_premium: v })} /></Field>
              <Field label="Size / specific premium"><PctInput ariaLabel="Size premium" value={w.size_premium} step={0.25} onChange={(v) => setW({ ...w, size_premium: v })} /></Field>
              <Field label="Pre-tax cost of debt" hint={d.wacc_notes.pre_tax_cost_of_debt}><PctInput ariaLabel="Cost of debt" value={w.pre_tax_cost_of_debt} step={0.1} onChange={(v) => setW({ ...w, pre_tax_cost_of_debt: v })} /></Field>
              <Field label="Tax rate (interest shield)" hint={d.wacc_notes.tax_rate}><PctInput ariaLabel="WACC tax" value={w.tax_rate} onChange={(v) => setW({ ...w, tax_rate: v })} /></Field>
              <Field label="Equity value, market ($m)" hint={d.wacc_notes.weights}><NumInput ariaLabel="Equity value" value={w.equity_value} step={1000} onChange={(v) => setW({ ...w, equity_value: v })} /></Field>
              <Field label="Debt value ($m)"><NumInput ariaLabel="Debt value" value={w.debt_value} step={100} onChange={(v) => setW({ ...w, debt_value: v })} /></Field>
            </div>
            {wErr && <div className="mt-2"><ErrorState message={wErr} /></div>}
            {wOut && (
              <div className="mt-2.5 space-y-1.5 rounded-[5px] border border-line bg-panel-2 px-3 py-2 text-[12px]">
                <div className="grid grid-cols-2 gap-y-1">
                  <span className="text-muted">Cost of equity</span><span className="num text-right">{pct(wOut.cost_of_equity, 2)}</span>
                  <span className="text-muted">After-tax cost of debt</span><span className="num text-right">{pct(wOut.after_tax_cost_of_debt, 2)}</span>
                  <span className="text-muted">Weights E / D</span><span className="num text-right">{pct(wOut.weight_equity)} / {pct(wOut.weight_debt)}</span>
                  <span className="border-t border-line pt-1 font-semibold">WACC</span><span className="num border-t border-line pt-1 text-right font-semibold text-accent">{pct(wOut.wacc, 2)}</span>
                </div>
                <Formula label="Show WACC formulas">{Object.entries(wOut.formula).map(([k, f]) => <div key={k}>{k.replaceAll("_", " ")}: {f}</div>)}</Formula>
                {wOut.warnings?.map((x) => <div key={x} className="text-[11.5px] text-warn-fg">{x}</div>)}
              </div>
            )}
            <div className="mt-2.5 space-y-1.5">
              <label className="flex cursor-pointer items-center gap-1.5 text-[12px] text-fg-2"><input type="checkbox" checked={useCalcWacc} onChange={(e) => { setUseCalcWacc(e.target.checked); if (!e.target.checked && wOut) set("wacc", wOut.wacc); }} /> Use calculated WACC</label>
              {!useCalcWacc && <Field label="WACC override"><PctInput ariaLabel="WACC override" value={a.wacc} step={0.1} onChange={(v) => set("wacc", v)} /></Field>}
            </div>
          </Card>
        </div>

        {/* ------------------------------------------------ outputs */}
        <div id="dcf-outputs" className="min-w-0 scroll-mt-40 space-y-3">
          {error && (r
            ? <div role="alert"><Notice tone="warn"><b>These inputs can&apos;t be valued:</b> {error} The outputs below are from the last valid inputs.</Notice></div>
            : <ErrorState message={error} />)}
          {!r ? (!error && <Loading rows={6} label="Calculating…" />) : (
            <div className={clsx("space-y-3 transition-opacity", loading && "opacity-80", error && "opacity-50")} aria-busy={loading}>
              <StatGrid className="grid-cols-2 md:grid-cols-3 2xl:grid-cols-6">
                <Stat size="lg" label="Value per share" value={<span className="text-[24px] text-accent" data-testid="dcf-value-per-share">{usd(r.value_per_share)}</span>} sub={`WACC ${pct(effectiveWacc, 2)} · ${a.terminal_method === "perpetuity" ? `g ${pct(a.terminal_growth, 1)}` : `${a.exit_multiple.toFixed(1)}x exit`}`} className="border-l-[3px] border-l-accent bg-accent-soft" />
                <Stat size="lg" label="Current price" value={<span className="text-[24px]">{usd(r.current_price)}</span>} sub={d.is_demo ? "demo price" : "last close"} />
                <Stat size="lg" label="Upside / (downside)" value={<span className="text-[24px]"><Delta value={r.upside} digits={1} /></span>} sub={r.upside !== null ? (r.upside >= 0 ? "model value above price" : "model value below price") : ""} />
                <Stat size="lg" label="Enterprise value" value={millions(r.enterprise_value)} />
                <Stat size="lg" label="Equity value" value={millions(r.equity_value)} sub={r.net_debt < 0 ? `incl. net cash ${millions(-r.net_debt)}` : `after net debt ${millions(r.net_debt)}`} />
                <Stat size="lg" label="Terminal value % EV" value={pct(r.terminal_value_share_of_ev)} tone={r.terminal_value_share_of_ev > 0.8 ? "text-warn-fg" : undefined} sub={r.terminal_value_share_of_ev > 0.8 ? "high: check terminal inputs" : "share of EV from TV"} />
              </StatGrid>
              {(r.warnings?.length ?? 0) > 0 && (
                <Notice tone="warn"><div className="font-medium">Check these before relying on the value</div>
                  <ul className="mt-1 list-disc space-y-0.5 pl-4">{r.warnings?.map((x) => <li key={x}>{x}</li>)}</ul></Notice>
              )}

              <Card title="Free cash flow projection" subtitle="USD millions · click a row to expand its formulas" bodyClass="p-0">
                <Table dense head={<tr><th>USD m</th>{r.projections.map((p) => <th key={p.year} className="text-right">FY{p.year}E</th>)}</tr>}>
                  {ROWS.map(([k, l, kind]) => (
                    [<tr key={k} onClick={() => setOpenRow(openRow === k ? null : k)} aria-expanded={r.projections[0].formulas[k as string] ? openRow === k : undefined}
                      className={clsx("cursor-pointer", k === "ufcf" ? "total" : (k === "pv_ufcf" || k === "nopat" || k === "revenue" || k === "ebit") && "sub", k === "nopat" && "sep", kind === "pct" && "text-muted")}>
                      <td className="min-w-[150px] whitespace-pre-wrap">{l} <span className="font-mono text-[10.5px] text-accent">{r.projections[0].formulas[k as string] ? (openRow === k ? "▾" : "ƒ") : ""}</span></td>
                      {r.projections.map((p) => <td key={p.year} className="text-right">{kind === "pct" ? pct(p[k] as number) : kind === "df" ? (p[k] as number).toFixed(4) : fin(p[k] as number)}</td>)}
                    </tr>,
                    openRow === k && r.projections[0].formulas[k as string] ? (
                      <tr key={`${k}-f`}><td colSpan={6} className="whitespace-normal bg-panel-2">
                        <div className="fade-in grid gap-1 py-1 font-mono text-[11.5px] text-fg-2 md:grid-cols-2">{r.projections.map((p) => <div key={p.year}><span className="text-muted">FY{p.year}E:</span> {p.formulas[k as string]}</div>)}</div>
                      </td></tr>) : null]
                  ))}
                </Table>
                <div className="grid gap-1 border-t border-line px-3 py-2 md:grid-cols-3">
                  <Formula label="Terminal value">{r.formulas.terminal_value}</Formula>
                  <Formula label="PV of terminal value">{r.formulas.pv_terminal_value}{a.mid_year && <div className="mt-1 text-muted">{a.terminal_method === "perpetuity" ? "Mid-year convention: a perpetuity of mid-year cash flows is worth this value at year N − 0.5, so it is discounted half a year less." : "Mid-year convention: an exit multiple values the business at the end of year N, so it is discounted the full N years."}</div>}</Formula>
                  <Formula label="Enterprise value">{r.formulas.enterprise_value}</Formula>
                  <Formula label="Equity value">{r.formulas.equity_value}</Formula>
                  <Formula label="Value per share">{r.formulas.value_per_share}</Formula>
                  {r.formulas.upside && <Formula label="Upside vs market price">{r.formulas.upside}</Formula>}
                </div>
              </Card>

              {out?.reverse && <ReverseDcf rv={out.reverse} years={years} />}

              <div className="grid gap-3 lg:grid-cols-2">
                <Card title="Enterprise value build" subtitle="USD millions">
                  {mounted && (
                    <ResponsiveContainer width="100%" height={220}>
                      <BarChart data={[{ n: "PV of FCF", v: r.sum_pv_fcf }, { n: "PV of terminal value", v: r.pv_terminal_value }, { n: "Enterprise value", v: r.enterprise_value }, { n: r.net_debt < 0 ? "Plus net cash" : "Less net debt", v: -r.net_debt }, { n: "Equity value", v: r.equity_value }]} layout="vertical" margin={{ left: 20, right: 60 }}>
                        <CartesianGrid {...gridProps} horizontal={false} vertical /><XAxis type="number" {...axisProps} tickFormatter={(v) => millions(Number(v))} />
                        <YAxis type="category" dataKey="n" {...axisProps} width={130} tick={textTick} />
                        <Tooltip {...tooltipStyle} cursor={{ fill: "var(--panel-2)" }} formatter={(v) => [millions(Number(v)), "Value"]} />
                        <Bar dataKey="v" radius={[0, 4, 4, 0]} barSize={16} isAnimationActive={false}>
                          {[0, 1, 2, 3, 4].map((i) => <Cell key={i} fill={i === 3 ? "var(--s3)" : i === 2 || i === 4 ? "var(--s1)" : "var(--s2)"} />)}
                          <LabelList dataKey="v" position="right" formatter={(v: unknown) => millions(Number(v))} fill="var(--muted)" fontSize={11} />
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  )}
                </Card>
                <Card title="Terminal value cross-check" subtitle="Do the two methods tell a consistent story?">
                  <div className="grid grid-cols-[1fr_auto] gap-y-1.5 text-[12.5px]">
                    <span className="text-fg-2">TV, perpetuity growth</span><span className="num text-right">{millions(r.cross_check.perpetuity_tv)}</span>
                    <span className="text-fg-2">TV, exit multiple</span><span className="num text-right">{millions(r.cross_check.exit_multiple_tv)}</span>
                    <span className="border-t border-line pt-1.5 text-fg-2">Implied exit multiple (from g)</span><span className="num border-t border-line pt-1.5 text-right">{mult(r.cross_check.implied_exit_multiple)}</span>
                    <span className="text-fg-2">Implied perpetual growth (from multiple)</span><span className="num text-right">{pct(r.cross_check.implied_perpetual_growth, 2)}</span>
                  </div>
                  <div className="mt-2 space-y-1">
                    {r.formulas.implied_exit_multiple && <Formula label="Implied exit multiple">{r.formulas.implied_exit_multiple}</Formula>}
                    {r.formulas.implied_perpetual_growth && <Formula label="Implied perpetual growth">{r.formulas.implied_perpetual_growth}</Formula>}
                  </div>
                  {r.cross_check.timing_note && <p className="mt-2 text-[11.5px] text-muted">{r.cross_check.timing_note}</p>}
                  <div className="mt-2.5"><Notice>If the implied perpetual growth from the exit multiple exceeds long-run nominal GDP growth (~2–4%), the multiple embeds optimistic assumptions. Conversely, a very low implied multiple suggests the perpetuity inputs are conservative.</Notice></div>
                </Card>
              </div>

            </div>
          )}
        </div>
      </div>
      {/* ------------------------------------------------ full-width: sensitivity, scenarios */}
      {r && out && (
        <div className={clsx("mt-3 space-y-3 transition-opacity", loading && "opacity-80")}>
              <div className="grid gap-3 lg:grid-cols-2">
                {[out!.sensitivity, out!.sensitivity_alt].map((s) => {
                  const isG = s.second_axis === "terminal_growth";
                  const hi: [number, number] = [2, 2];
                  return (
                    <Card key={s.second_axis} title={`Sensitivity: WACC × ${isG ? "terminal growth" : "exit multiple"}`} subtitle={`Value per share · outlined cell = current inputs${s === out!.sensitivity ? "" : " (alternative method)"} · blue above / red below current price`}>
                      <Heatmap rowHeader="WACC ↓" rowLabels={s.wacc.map((x) => pct(x, 2))} colLabels={s.second_values.map((x) => (isG ? pct(x, 2) : `${x.toFixed(1)}x`))}
                        values={s.values} center={r.current_price ?? undefined} highlight={s === out!.sensitivity ? hi : undefined} format={(v) => (v === null ? "n/a" : usd(v, 0))} />
                    </Card>
                  );
                })}
              </div>

              <Card title="Bull / base / bear scenarios" subtitle="Each scenario shifts the base assumptions; edit shifts and probabilities (must sum to 100%)">
                <div className="grid gap-4 2xl:grid-cols-[minmax(0,1fr)_400px]">
                  <div>
                  <Table head={<tr><th>Scenario</th><th className="text-right">Growth Δ</th><th className="text-right">Margin Δ</th><th className="text-right">WACC Δ</th><th className="text-right">g Δ</th><th className="text-right">Multiple Δ</th><th className="text-right">Prob.</th><th className="text-right">Value</th><th className="text-right">Upside</th></tr>}>
                    {scen.map((s, i) => {
                      const res = out!.scenarios.scenarios[i];
                      const upd = (k: keyof Scenario, v: number) => setScen(scen.map((x, j) => (j === i ? { ...x, [k]: v } : x)));
                      return (
                        <tr key={s.name}>
                          <td className="font-medium">{s.name}</td>
                          {(["growth_shift", "margin_shift", "wacc_shift", "terminal_growth_shift"] as const).map((k) => <td key={k} className="px-0.5 py-1"><PctInput className="w-16" ariaLabel={`${s.name} ${k}`} value={s[k]} step={0.5} onChange={(v) => upd(k, v)} /></td>)}
                          <td className="px-0.5"><NumInput className="w-16" ariaLabel={`${s.name} multiple shift`} value={s.exit_multiple_shift} step={0.5} onChange={(v) => upd("exit_multiple_shift", v)} /></td>
                          <td className="px-0.5"><PctInput className="w-16" ariaLabel={`${s.name} probability`} value={s.probability} step={5} min={0} max={1} onChange={(v) => upd("probability", v)} /></td>
                          <td className="text-right font-semibold">{res?.error ? <span className="text-xs text-neg" title={res.error}>invalid</span> : usd(res?.value_per_share)}</td>
                          <td className="text-right"><Delta value={res?.upside} digits={1} arrow={false} className="justify-end" /></td>
                        </tr>
                      );
                    })}
                  </Table>
                  {d?.rationale.scenarios && <p className="mt-2 text-[11.5px] text-muted">Default shifts: {d.rationale.scenarios}</p>}
                  </div>
                  <div>
                    {mounted && (
                      <ResponsiveContainer width="100%" height={170}>
                        <BarChart data={out!.scenarios.scenarios.map((s) => ({ name: s.name, v: s.value_per_share }))} margin={{ top: 16 }}>
                          <CartesianGrid {...gridProps} /><XAxis dataKey="name" {...axisProps} /><YAxis {...axisProps} width={50} domain={[0, (max: number) => Math.max(max, (r.current_price ?? 0) * 1.1)]} tickFormatter={(v) => `$${Number(v).toFixed(0)}`} />
                          <Tooltip {...tooltipStyle} cursor={{ fill: "var(--panel-2)" }} formatter={(v) => [usd(Number(v)), "Value / share"]} />
                          {r.current_price && <ReferenceLine y={r.current_price} stroke="var(--muted)" strokeDasharray="4 3" label={{ value: "price", fill: "var(--muted)", fontSize: 10, position: "insideTopRight" }} />}
                          <Bar dataKey="v" radius={[4, 4, 0, 0]} barSize={36} isAnimationActive={false}>
                            {out!.scenarios.scenarios.map((s, i) => <Cell key={s.name} fill={SERIES[[2, 0, 1][i % 3]]} />)}
                            <LabelList dataKey="v" position="top" formatter={(v: unknown) => usd(Number(v), 0)} fill="var(--fg)" fontSize={11} />
                          </Bar>
                        </BarChart>
                      </ResponsiveContainer>
                    )}
                    <div className="mt-1 flex justify-center gap-3 text-[11.5px] text-fg-2"><span className="flex items-center gap-1.5"><span className="inline-block w-4 border-t-2 border-dashed border-muted" /> Current price</span></div>
                    <div className="mt-2 text-center text-[12.5px] text-fg-2">
                      Probability-weighted value <b className="num ml-1 text-fg">{usd(out!.scenarios.probability_weighted_value)}</b>
                      <div className={clsx("num text-[11px]", Math.abs(probSum - 1) > 1e-6 ? "text-neg" : "text-muted")}>Probabilities sum to {pct(probSum, 0)}</div>
                    </div>
                  </div>
                </div>
              </Card>
              <Notice>Model limitations: results are only as good as the assumptions. Stock-based compensation is treated as a real economic cost (it stays inside EBIT and is not added back), the model uses book debt as a proxy for market value, and holds WACC constant over time. Terminal value often drives most of enterprise value — use the sensitivity tables.</Notice>
        </div>
      )}
    </>
  );
}
