"use client";
import clsx from "clsx";
import { ArrowLeftRight, RotateCcw } from "lucide-react";
import { useMemo, useState } from "react";
import { Heatmap } from "@/components/charts/Heatmap";
import { SavedModels } from "@/components/SavedModels";
import { useWorkspace } from "@/components/Workspace";
import { Badge, Button, Card, ErrorState, Formula, Loading, Notice, NumInput, PageHeader, PctInput, SourceTag, Stat, StatGrid } from "@/components/ui";
import type { Source } from "@/lib/api";
import { fin, mult, pct, signedPct, usd } from "@/lib/format";
import { useApi, useLivePost } from "@/lib/hooks";

interface Party { ticker: string; name: string; price: number; shares: number; net_income: number[]; revenue: number; ebitda: number; cash: number; debt: number; book_equity: number }
interface MA {
  acquirer: Party; target: Party; premium: number; pct_stock: number; cash_available: number; debt_rate: number; cash_yield: number;
  advisory_fee_pct: number; financing_fee_pct: number; financing_fee_years: number; synergies: number; synergy_phase: number[];
  integration_costs: number[]; intangibles_pct: number; intangibles_life: number; tax_rate: number;
}
interface PartyMeta { is_demo: boolean; source: Source; fiscal_year: number; tax_rate: number; growth: number[]; ni_base: number }
interface Defaults { assumptions: MA; rationale: Record<string, string>; notes: string[]; meta: { acquirer: PartyMeta; target: PartyMeta }; is_demo: boolean }
interface Year {
  year: number; acquirer_ni: number; target_ni: number; synergies: number; synergies_after_tax: number; interest_new_debt: number; interest_after_tax: number;
  forgone_interest: number; forgone_after_tax: number; fee_amortization: number; fee_amortization_after_tax: number; intangible_amortization: number;
  amortization_after_tax: number; pro_forma_ni: number; integration_costs: number; integration_after_tax: number; pro_forma_ni_reported: number;
  acquirer_shares: number; new_shares: number; pro_forma_shares: number; standalone_eps: number; pro_forma_eps: number; accretion: number | null;
  accretion_dollars: number; pro_forma_eps_reported: number; accretion_reported: number | null; breakeven_synergies: number | null;
}
interface Split { acquirer: number; target: number; acquirer_pct: number | null; target_pct: number | null }
interface Sens { rows: number[]; cols: number[]; values: (number | null)[][] }
interface Out {
  transaction: {
    offer_price: number; equity_value: number; enterprise_value: number; target_net_debt: number; stock_consideration: number; cash_consideration: number;
    advisory_fees: number; financing_fees: number; cash_used: number; new_debt: number; new_shares: number; sources: Record<string, number>; uses: Record<string, number>;
    total_sources: number; total_uses: number; ev_ebitda: number | null; offer_pe: number | null; acquirer_pe: number | null;
    ppa: { book_equity: number; excess: number; intangibles: number; goodwill: number; annual_amortization: number };
  };
  years: Year[]; contribution: Record<"revenue" | "ebitda" | "net_income" | "equity_value", Split>; ownership: { acquirer: number; target: number };
  pro_forma: { debt: number; cash: number; net_debt: number; ebitda: number; leverage: number | null; acquirer_leverage: number | null };
  checks: { sources_equal_uses: boolean; ownership_sums: boolean; cash_within_available: boolean; warnings: string[] };
  sensitivity_mix: Sens; sensitivity_synergies: Sens; notes: string[];
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="grid grid-cols-[1fr_100px] items-center gap-2 text-[12.5px]" title={hint}>
      <span className={clsx("text-fg-2", hint && "cursor-help underline decoration-line-strong decoration-dotted underline-offset-2")}>{label}</span>{children}
    </label>
  );
}

const accTone = (x: number | null | undefined) => (x === null || x === undefined ? undefined : x >= 0 ? "text-pos" : "text-neg");

export default function MergerPage() {
  const { ticker, setTicker, meta } = useWorkspace();
  const [tgtChoice, setTgtChoice] = useState<string | null>(null);
  const [draft, setDraft] = useState<string | null>(null);
  const tgt = tgtChoice && tgtChoice !== ticker ? tgtChoice : null;
  const path = `/merger/defaults?acquirer=${encodeURIComponent(ticker)}${tgt ? `&target=${encodeURIComponent(tgt)}` : ""}`;
  const { data: d, error: dErr, reload } = useApi<Defaults>(path);
  const [a, setA] = useState<MA | null>(null);
  const [loadedFrom, setLoadedFrom] = useState<Defaults | null>(null);
  if (d !== loadedFrom) { setLoadedFrom(d); setA(d ? d.assumptions : null); }
  const body = useMemo(() => (a ? { assumptions: a } : null), [a]);
  const { data: out, error, loading } = useLivePost<Out>("/merger", body, 250);

  const targetTicker = a?.target.ticker ?? tgt ?? "";
  const pick = (t: string) => { const v = t.trim().toUpperCase(); setDraft(null); if (v && v !== targetTicker) setTgtChoice(v); };
  const swap = () => { if (!a) return; const old = ticker; setTicker(a.target.ticker); setTgtChoice(old); };

  const picker = (
    <div className="flex items-center gap-1.5 text-[12.5px]">
      <span className="text-muted">Target</span>
      <input aria-label="Target ticker" list="ma-universe" value={draft ?? targetTicker} onChange={(e) => setDraft(e.target.value.toUpperCase())}
        onKeyDown={(e) => { if (e.key === "Enter") pick(e.currentTarget.value); if (e.key === "Escape") setDraft(null); }}
        onBlur={(e) => { if (draft !== null) pick(e.currentTarget.value); }}
        className="num h-[28px] w-[84px] rounded-[4px] border border-line bg-panel-2 px-1.5 text-[12.5px] uppercase outline-none transition-colors focus:border-accent focus:ring-2 focus:ring-accent/20" />
      <datalist id="ma-universe">{meta?.universe.filter((u) => u.ticker !== ticker).map((u) => <option key={u.ticker} value={u.ticker}>{u.name}</option>)}</datalist>
      <Button variant="ghost" size="sm" onClick={swap} disabled={!a} aria-label="Swap acquirer and target"><ArrowLeftRight size={13} /> Swap</Button>
    </div>
  );
  const title = <>M&amp;A model <span className="num text-muted">·</span> <span className="num">{ticker}</span>{targetTicker && <> <span className="text-muted">acquires</span> <span className="num">{targetTicker}</span></>}</>;

  if (dErr) return <><PageHeader title={title}>{picker}</PageHeader><ErrorState message={dErr} onRetry={() => { setTgtChoice(null); reload(); }} /></>;
  if (!d || !a) return <><PageHeader title={title}>{picker}</PageHeader><Loading rows={10} label={`Combining ${ticker} with ${tgt ?? "its closest peer"}…`} /></>;

  const set = <K extends keyof MA>(k: K, v: MA[K]) => setA({ ...a, [k]: v });
  const setParty = (who: "acquirer" | "target", p: Partial<Party>) => setA({ ...a, [who]: { ...a[who], ...p } });
  const n = a.acquirer.net_income.length;
  const fy = d.meta.acquirer.fiscal_year;
  const yrs = Array.from({ length: n }, (_, i) => `FY${fy + i + 1}E`);
  const tx = out?.transaction;
  const y1 = out?.years[0];
  const yN = out?.years[n - 1];
  const synYear = Math.min(2, n);

  return (
    <>
      <PageHeader title={title}
        meta={<SourceTag source={d.meta.acquirer.source} period={`FY${fy} net income · prices ${usd(a.acquirer.price)} / ${usd(a.target.price)}`} />}
        description="A hypothetical acquisition: purchase price and funding, a simplified purchase price allocation, and pro forma EPS accretion or dilution with break-even synergies.">
        {loading && <span className="text-[11px] text-muted">Recalculating…</span>}
        {picker}
        <SavedModels kind="merger" ticker={ticker} content={{ assumptions: a }} onLoad={(c: { assumptions: MA }) => setA(c.assumptions)} />
        <Button variant="outline" size="sm" onClick={() => setA(d.assumptions)}><RotateCcw size={13} /> Reset to defaults</Button>
      </PageHeader>

      {out && out.checks.warnings.length > 0 && (
        <div className="mb-3"><Notice tone="warn"><ul className="list-disc space-y-0.5 pl-4">{out.checks.warnings.map((w) => <li key={w}>{w}</li>)}</ul></Notice></div>
      )}
      {error && <div className="mb-3"><ErrorState message={error} /></div>}

      {out && tx && y1 && yN && (
        <StatGrid className="mb-3 grid-cols-2 md:grid-cols-3 2xl:grid-cols-6">
          <Stat label="Offer per share" value={usd(tx.offer_price)} sub={`${signedPct(a.premium, 0)} vs ${usd(a.target.price)}`} />
          <Stat label="Equity purchase price" value={`$${fin(tx.equity_value, 0)}m`} sub={`EV ${mult(tx.ev_ebitda, 1)} EBITDA · ${tx.offer_pe ? `${mult(tx.offer_pe, 1)} P/E` : "P/E n/m"}`} />
          <Stat label={`Accretion / dilution ${yrs[0]}`} value={signedPct(y1.accretion, 1)} tone={accTone(y1.accretion)} sub={`${usd(y1.pro_forma_eps)} vs ${usd(y1.standalone_eps)} standalone`} />
          <Stat label={`Accretion / dilution ${yrs[n - 1]}`} value={signedPct(yN.accretion, 1)} tone={accTone(yN.accretion)} sub={`reported ${signedPct(yN.accretion_reported, 1)} incl. integration`} />
          <Stat label={`Break-even synergies ${yrs[0]}`} value={y1.breakeven_synergies === null ? "n/a" : y1.breakeven_synergies <= 0 ? "none needed" : `$${fin(y1.breakeven_synergies, 0)}m`}
            sub={`modelled $${fin(y1.synergies, 0)}m pre-tax`} />
          <Stat label="Target holders own" value={pct(out.ownership.target, 1)} sub={`PF net debt ${out.pro_forma.leverage === null ? "n/m" : mult(out.pro_forma.leverage, 1)} EBITDA`} />
        </StatGrid>
      )}

      <div className="grid gap-3 xl:grid-cols-[420px_minmax(0,1fr)]">
        <div className="min-w-0 space-y-3">
          <Card title="Purchase price and funding" subtitle={`${a.target.name} · ${fin(a.target.shares, 1)}m shares`}>
            <div className="space-y-1.5">
              <Field label="Premium to current price" hint={d.rationale.premium}><PctInput ariaLabel="Premium" value={a.premium} step={5} onChange={(v) => set("premium", Math.max(-0.9, v))} /></Field>
              <Field label="Paid in acquirer stock"><PctInput ariaLabel="Stock share of consideration" value={a.pct_stock} step={10} onChange={(v) => set("pct_stock", Math.min(1, Math.max(0, v)))} /></Field>
              <Field label="Acquirer cash available ($m)" hint={d.rationale.cash_available}><NumInput ariaLabel="Cash available" value={a.cash_available} step={100} onChange={(v) => set("cash_available", Math.max(0, v))} /></Field>
              <Field label="Rate on new debt" hint={d.rationale.debt_rate}><PctInput ariaLabel="Debt rate" value={a.debt_rate} step={0.25} onChange={(v) => set("debt_rate", Math.max(0, v))} /></Field>
              <Field label="Yield forgone on cash" hint={d.rationale.cash_yield}><PctInput ariaLabel="Cash yield" value={a.cash_yield} step={0.25} onChange={(v) => set("cash_yield", Math.max(0, v))} /></Field>
              <Field label="Advisory fees, % of equity"><PctInput ariaLabel="Advisory fees" value={a.advisory_fee_pct} step={0.25} onChange={(v) => set("advisory_fee_pct", Math.max(0, v))} /></Field>
              <Field label="Financing fees, % of debt"><PctInput ariaLabel="Financing fees" value={a.financing_fee_pct} step={0.25} onChange={(v) => set("financing_fee_pct", Math.min(0.5, Math.max(0, v)))} /></Field>
              <Field label="Financing fees amortized over"><NumInput ariaLabel="Financing fee years" value={a.financing_fee_years} step={1} suffix="yrs" onChange={(v) => set("financing_fee_years", Math.max(1, Math.round(v)))} /></Field>
            </div>
          </Card>

          <Card title="Synergies and accounting" subtitle="$ millions, pre-tax · hover a label for how it was set">
            <div className="space-y-1.5">
              <Field label="Run-rate cost synergies ($m)" hint={d.rationale.synergies}><NumInput ariaLabel="Run-rate synergies" value={a.synergies} step={25} onChange={(v) => set("synergies", Math.max(0, v))} /></Field>
            </div>
            <div className="-mx-1 mt-2 overflow-x-auto px-1"><table className="w-full min-w-[340px]">
              <thead><tr><th />{yrs.map((y) => <th key={y} className="num pb-1 text-right text-[10.5px] font-medium text-muted">{y}</th>)}</tr></thead>
              <tbody>
                <tr>
                  <td className="whitespace-nowrap py-1 pr-2 text-[12.5px] text-fg-2">Synergies achieved</td>
                  {a.synergy_phase.map((x, i) => <td key={i} className="px-[2px] py-[3px]"><PctInput compact ariaLabel={`Synergy phase-in year ${i + 1}`} value={x} step={10} onChange={(v) => set("synergy_phase", a.synergy_phase.map((y, j) => (j === i ? Math.min(2, Math.max(0, v)) : y)))} /></td>)}
                </tr>
                <tr title={d.rationale.integration_costs}>
                  <td className="whitespace-nowrap py-1 pr-2 text-[12.5px] text-fg-2">Integration costs ($m)</td>
                  {a.integration_costs.map((x, i) => <td key={i} className="px-[2px] py-[3px]"><NumInput ariaLabel={`Integration costs year ${i + 1}`} value={x} step={10} onChange={(v) => set("integration_costs", a.integration_costs.map((y, j) => (j === i ? Math.max(0, v) : y)))} /></td>)}
                </tr>
              </tbody>
            </table></div>
            <div className="mt-2 space-y-1.5 border-t border-line pt-2">
              <Field label="Premium over book to intangibles" hint={d.rationale.intangibles}><PctInput ariaLabel="Intangibles share" value={a.intangibles_pct} step={5} onChange={(v) => set("intangibles_pct", Math.min(1, Math.max(0, v)))} /></Field>
              <Field label="Intangibles amortized over"><NumInput ariaLabel="Intangibles life" value={a.intangibles_life} step={1} suffix="yrs" onChange={(v) => set("intangibles_life", Math.max(1, v))} /></Field>
              <Field label="Tax rate"><PctInput ariaLabel="Tax rate" value={a.tax_rate} step={0.5} onChange={(v) => set("tax_rate", Math.min(0.6, Math.max(0, v)))} /></Field>
            </div>
          </Card>

          <Card title="Standalone forecasts" subtitle={d.rationale.net_income}>
            <div className="-mx-1 overflow-x-auto px-1"><table className="w-full min-w-[340px]">
              <thead><tr><th />{yrs.map((y) => <th key={y} className="num pb-1 text-right text-[10.5px] font-medium text-muted">{y}</th>)}</tr></thead>
              <tbody>
                {(["acquirer", "target"] as const).map((who) => (
                  <tr key={who}>
                    <td className="whitespace-nowrap py-1 pr-2 text-[12.5px] text-fg-2"><span className="num">{a[who].ticker}</span> net income ($m)</td>
                    {a[who].net_income.map((x, i) => <td key={i} className="px-[2px] py-[3px]"><NumInput ariaLabel={`${a[who].ticker} net income year ${i + 1}`} value={Math.round(x * 10) / 10} step={10} onChange={(v) => setParty(who, { net_income: a[who].net_income.map((y, j) => (j === i ? v : y)) })} /></td>)}
                  </tr>
                ))}
              </tbody>
            </table></div>
            <div className="mt-2 space-y-1.5 border-t border-line pt-2">
              <Field label={`${a.acquirer.ticker} share price`}><NumInput ariaLabel="Acquirer share price" value={a.acquirer.price} step={1} onChange={(v) => setParty("acquirer", { price: Math.max(0.01, v) })} /></Field>
              <Field label={`${a.target.ticker} share price (unaffected)`}><NumInput ariaLabel="Target share price" value={a.target.price} step={1} onChange={(v) => setParty("target", { price: Math.max(0.01, v) })} /></Field>
            </div>
            <p className="mt-2 text-[11.5px] text-muted">
              FY{fy} reported net income: {a.acquirer.ticker} ${fin(d.meta.acquirer.ni_base, 0)}m, {a.target.ticker} ${fin(d.meta.target.ni_base, 0)}m (FY{d.meta.target.fiscal_year}).
              {d.meta.target.fiscal_year !== fy && " The two fiscal years differ; forecasts are aligned by year number."}
            </p>
          </Card>
        </div>

        <div className="min-w-0 space-y-3">
          {!out || !tx ? (!error && <Loading rows={12} />) : (
            <>
              <div className="grid gap-3 lg:grid-cols-2 xl:grid-cols-1 2xl:grid-cols-2">
                <Card title="Sources and uses" subtitle={out.checks.sources_equal_uses ? "Sources equal uses ✓" : "Sources do not equal uses"} bodyClass="p-0">
                  <table className="tbl dense">
                    <thead><tr><th>Sources</th><th className="text-right">$m</th><th className="text-right">%</th></tr></thead>
                    <tbody>
                      {Object.entries(tx.sources).map(([k, x]) => <tr key={k}><td>{k}</td><td className="num text-right">{fin(x, 0)}</td><td className="num text-right text-muted">{pct(x / tx.total_sources, 1)}</td></tr>)}
                      <tr className="total"><td>Total sources</td><td className="num text-right">{fin(tx.total_sources, 0)}</td><td className="num text-right">100%</td></tr>
                    </tbody>
                  </table>
                  <table className="tbl dense border-t border-line">
                    <thead><tr><th>Uses</th><th className="text-right">$m</th><th className="text-right">%</th></tr></thead>
                    <tbody>
                      {Object.entries(tx.uses).map(([k, x]) => <tr key={k}><td>{k}</td><td className="num text-right">{fin(x, 0)}</td><td className="num text-right text-muted">{pct(x / tx.total_uses, 1)}</td></tr>)}
                      <tr className="total"><td>Total uses</td><td className="num text-right">{fin(tx.total_uses, 0)}</td><td className="num text-right">100%</td></tr>
                    </tbody>
                  </table>
                  <div className="space-y-0.5 px-3 py-2 text-[11.5px] text-muted">
                    <div>Equity {fin(tx.equity_value, 0)} = {usd(tx.offer_price)} × {fin(a.target.shares, 1)}m shares; {fin(tx.new_shares, 1)}m new {a.acquirer.ticker} shares at {usd(a.acquirer.price)}.</div>
                    <div>Enterprise value {fin(tx.enterprise_value, 0)} = equity {tx.target_net_debt >= 0 ? `+ ${a.target.ticker}'s net debt of ${fin(tx.target_net_debt, 0)}, assumed, not refinanced` : `− ${a.target.ticker}'s net cash of ${fin(-tx.target_net_debt, 0)}`}.</div>
                  </div>
                </Card>

                <Card title="Purchase price allocation" subtitle="Simplified: no asset write-ups or deferred taxes" bodyClass="p-0">
                  <table className="tbl dense">
                    <tbody>
                      <tr><td>Equity purchase price</td><td className="num text-right">{fin(tx.equity_value, 0)}</td></tr>
                      <tr><td>− {a.target.ticker} book equity</td><td className="num text-right">{fin(tx.ppa.book_equity, 0)}</td></tr>
                      <tr className="sub"><td>Excess purchase price</td><td className="num text-right">{fin(tx.ppa.excess, 0)}</td></tr>
                      <tr><td>Identifiable intangibles ({pct(a.intangibles_pct, 0)})</td><td className="num text-right">{fin(tx.ppa.intangibles, 0)}</td></tr>
                      <tr><td>Goodwill (not amortized)</td><td className="num text-right">{fin(tx.ppa.goodwill, 0)}</td></tr>
                      <tr className="sep"><td>Annual intangible amortization</td><td className="num text-right">{fin(tx.ppa.annual_amortization, 0)}</td></tr>
                      <tr><td>Advisory fees (expensed at close)</td><td className="num text-right">{fin(tx.advisory_fees, 0)}</td></tr>
                      <tr><td>Financing fees, amortized per year</td><td className="num text-right">{fin(tx.financing_fees / a.financing_fee_years, 0)}</td></tr>
                    </tbody>
                  </table>
                  <div className="px-3 py-2">
                    <Formula label="How the allocation works">
                      Excess = price − book equity. Intangibles = excess × {pct(a.intangibles_pct, 0)}, amortized straight-line over {a.intangibles_life} years, which lowers pro forma earnings.
                      Goodwill = the remainder; it is tested for impairment, not amortized, so it does not affect EPS.
                    </Formula>
                  </div>
                </Card>
              </div>

              <Card title="Accretion / dilution" subtitle="$ millions except per share · adjustments shown after tax at the acquirer's rate" bodyClass="p-0">
                <div className="overflow-x-auto">
                  <table className="tbl dense min-w-[620px]">
                    <thead><tr><th />{out.years.map((y, i) => <th key={y.year} className="text-right">{yrs[i]}</th>)}</tr></thead>
                    <tbody>
                      <R label={`${a.acquirer.ticker} standalone net income`} vals={out.years.map((y) => y.acquirer_ni)} />
                      <R label={`+ ${a.target.ticker} standalone net income`} vals={out.years.map((y) => y.target_ni)} />
                      <R label="+ Synergies" vals={out.years.map((y) => y.synergies_after_tax)} tip={out.years.map((y) => `${fin(y.synergies, 1)} pre-tax`)} />
                      <R label="− Interest on new debt" vals={out.years.map((y) => -y.interest_after_tax)} tip={out.years.map((y) => `${fin(tx.new_debt, 0)} × ${pct(a.debt_rate, 2)} = ${fin(y.interest_new_debt, 1)} pre-tax`)} />
                      <R label="− Interest forgone on cash used" vals={out.years.map((y) => -y.forgone_after_tax)} tip={out.years.map((y) => `${fin(tx.cash_used, 0)} × ${pct(a.cash_yield, 2)} = ${fin(y.forgone_interest, 1)} pre-tax`)} />
                      <R label="− Financing fee amortization" vals={out.years.map((y) => -y.fee_amortization_after_tax)} />
                      <R label="− Intangible amortization" vals={out.years.map((y) => -y.amortization_after_tax)} />
                      <R label="Pro forma net income (adjusted)" vals={out.years.map((y) => y.pro_forma_ni)} cls="sub" />
                      <R label={`${a.acquirer.ticker} shares (m)`} vals={out.years.map((y) => y.acquirer_shares)} d={1} cls="sep" />
                      <R label="+ New shares issued (m)" vals={out.years.map((y) => y.new_shares)} d={1} />
                      <R label="Pro forma shares (m)" vals={out.years.map((y) => y.pro_forma_shares)} d={1} cls="sub" />
                      <R label="Standalone EPS" vals={out.years.map((y) => y.standalone_eps)} kind="eps" cls="sep" />
                      <R label="Pro forma EPS (adjusted)" vals={out.years.map((y) => y.pro_forma_eps)} kind="eps" />
                      <tr className="total">
                        <td>Accretion / (dilution)</td>
                        {out.years.map((y) => <td key={y.year} className={clsx("num text-right", accTone(y.accretion))}>{signedPct(y.accretion, 1)} <span className="text-muted">({y.accretion_dollars >= 0 ? "+" : "−"}${Math.abs(y.accretion_dollars).toFixed(2)})</span></td>)}
                      </tr>
                      <R label="− Integration costs, after tax" vals={out.years.map((y) => -y.integration_after_tax)} cls="sep" />
                      <R label="Pro forma EPS (reported)" vals={out.years.map((y) => y.pro_forma_eps_reported)} kind="eps" />
                      <tr><td>Accretion / (dilution), reported</td>{out.years.map((y) => <td key={y.year} className={clsx("num text-right", accTone(y.accretion_reported))}>{signedPct(y.accretion_reported, 1)}</td>)}</tr>
                      <R label="Break-even pre-tax synergies" vals={out.years.map((y) => y.breakeven_synergies)} cls="sep" />
                    </tbody>
                  </table>
                </div>
                <div className="px-3 py-2">
                  <Formula label="Formulas">
                    Pro forma NI = acquirer NI + target NI + (synergies − interest on new debt − interest forgone on cash − financing fee amortization − intangible amortization) × (1 − {pct(a.tax_rate, 1)} tax).
                    Pro forma EPS = pro forma NI ÷ (acquirer shares + stock consideration ÷ acquirer price). Accretion = pro forma EPS ÷ standalone EPS − 1.
                    Break-even synergies = (standalone EPS × pro forma shares − acquirer NI − target NI) ÷ (1 − tax) + pre-tax financing and amortization costs.
                    {tx.offer_pe !== null && tx.acquirer_pe !== null && <> Rule of thumb: the stock-funded part is accretive when the offer P/E ({mult(tx.offer_pe, 1)}) is below the acquirer&apos;s P/E ({mult(tx.acquirer_pe, 1)}); the debt-funded part when the target&apos;s earnings yield ({pct(1 / tx.offer_pe, 1)}) exceeds the after-tax cost of debt ({pct(a.debt_rate * (1 - a.tax_rate), 1)}).</>}
                  </Formula>
                </div>
              </Card>

              <div className="grid gap-3 2xl:grid-cols-2">
                <Card title="Contribution vs ownership" subtitle={`What each side brings vs the ${pct(out.ownership.target, 1)} of the combined company ${a.target.ticker} holders receive`} bodyClass="p-0">
                  <table className="tbl dense">
                    <thead><tr><th /><th className="text-right">{a.acquirer.ticker}</th><th className="text-right">{a.target.ticker}</th><th className="min-w-[150px]">{a.target.ticker} share</th></tr></thead>
                    <tbody>
                      {([["revenue", `Revenue FY${fy}`], ["ebitda", `EBITDA FY${fy}`], ["net_income", `Net income ${yrs[0]}`], ["equity_value", "Equity value (target at offer)"]] as const).map(([k, l]) => {
                        const s = out.contribution[k];
                        return (
                          <tr key={k}>
                            <td>{l}</td><td className="num text-right">{fin(s.acquirer, 0)}</td><td className="num text-right">{fin(s.target, 0)}</td>
                            <td><ShareBar v={s.target_pct} /></td>
                          </tr>
                        );
                      })}
                      <tr className="total"><td>Pro forma ownership</td><td className="num text-right">{pct(out.ownership.acquirer, 1)}</td><td className="num text-right">{pct(out.ownership.target, 1)}</td><td><ShareBar v={out.ownership.target} /></td></tr>
                    </tbody>
                  </table>
                  <p className="px-3 py-2 text-[11.5px] text-muted">If the target&apos;s holders receive more of the company than they contribute in earnings, the deal dilutes the acquirer before synergies.</p>
                </Card>

                <Card title="Pro forma balance sheet" subtitle="At close, $ millions" bodyClass="p-0">
                  <table className="tbl dense">
                    <tbody>
                      <tr><td>{a.acquirer.ticker} debt + {a.target.ticker} debt</td><td className="num text-right">{fin(a.acquirer.debt + a.target.debt, 0)}</td></tr>
                      <tr><td>+ New acquisition debt</td><td className="num text-right">{fin(tx.new_debt, 0)}</td></tr>
                      <tr className="sub"><td>Pro forma debt</td><td className="num text-right">{fin(out.pro_forma.debt, 0)}</td></tr>
                      <tr><td>− Pro forma cash</td><td className="num text-right">{fin(-out.pro_forma.cash, 0)}</td></tr>
                      <tr className="sub"><td>Pro forma net debt</td><td className="num text-right">{fin(out.pro_forma.net_debt, 0)}</td></tr>
                      <tr className="sep"><td>EBITDA incl. run-rate synergies</td><td className="num text-right">{fin(out.pro_forma.ebitda, 0)}</td></tr>
                      <tr className="total"><td>Net debt / EBITDA, pro forma</td><td className="num text-right">{out.pro_forma.leverage === null ? "n/m" : mult(out.pro_forma.leverage, 1)}</td></tr>
                      <tr><td>Net debt / EBITDA, {a.acquirer.ticker} today</td><td className="num text-right text-muted">{out.pro_forma.acquirer_leverage === null ? "n/m" : out.pro_forma.acquirer_leverage < 0 ? "net cash" : mult(out.pro_forma.acquirer_leverage, 1)}</td></tr>
                    </tbody>
                  </table>
                </Card>
              </div>

              <div className="grid gap-3 2xl:grid-cols-2">
                <Card title={`${yrs[0]} accretion: premium × stock mix`} subtitle="Rows: premium · columns: share paid in stock · green accretive, red dilutive · outlined = current">
                  <Heatmap rowHeader="Premium" rowLabels={out.sensitivity_mix.rows.map((x) => pct(x, 0))} colLabels={out.sensitivity_mix.cols.map((x) => pct(x, 0))}
                    values={out.sensitivity_mix.values} center={0}
                    highlight={[out.sensitivity_mix.rows.indexOf(Math.round(a.premium * 1e4) / 1e4), out.sensitivity_mix.cols.indexOf(a.pct_stock)]}
                    format={(v) => signedPct(v, 1)} />
                </Card>
                <Card title={`${yrs[synYear - 1]} accretion: synergies × premium`} subtitle="Rows: run-rate pre-tax synergies, $m · columns: premium · outlined = current">
                  <Heatmap rowHeader="Synergies" rowLabels={out.sensitivity_synergies.rows.map((x) => fin(x, 0))} colLabels={out.sensitivity_synergies.cols.map((x) => pct(x, 0))}
                    values={out.sensitivity_synergies.values} center={0}
                    highlight={[out.sensitivity_synergies.rows.indexOf(Math.round(a.synergies * 10) / 10), out.sensitivity_synergies.cols.indexOf(Math.round(a.premium * 1e4) / 1e4)]}
                    format={(v) => signedPct(v, 1)} />
                </Card>
              </div>

              <Notice>
                <div className="mb-1 flex items-center gap-2">{d.is_demo && <Badge tone="warn">DEMO DATA</Badge>}<span>Hypothetical transaction, not a forecast or recommendation.</span></div>
                <ul className="list-disc space-y-0.5 pl-4">{out.notes.map((x) => <li key={x}>{x}</li>)}</ul>
              </Notice>
            </>
          )}
        </div>
      </div>
    </>
  );
}

function R({ label, vals, cls, kind = "money", d = 0, tip }: { label: string; vals: (number | null)[]; cls?: string; kind?: "money" | "eps"; d?: number; tip?: string[] }) {
  const f = (x: number | null) => (x === null ? "—" : kind === "eps" ? usd(x) : Math.abs(x) < 0.5 && d === 0 ? "0" : fin(x, d));
  return <tr className={cls}><td>{label}</td>{vals.map((x, i) => <td key={i} className="num text-right" title={tip?.[i]}>{f(x)}</td>)}</tr>;
}

function ShareBar({ v }: { v: number | null }) {
  if (v === null) return <span className="text-muted">—</span>;
  return (
    <div className="flex items-center gap-2">
      <div className="h-[6px] flex-1 overflow-hidden rounded-[2px] bg-panel-2"><div className="h-full rounded-[2px] bg-accent/70" style={{ width: `${Math.max(0, Math.min(1, v)) * 100}%` }} /></div>
      <span className="num w-[42px] text-right text-[11.5px] text-fg-2">{pct(v, 1)}</span>
    </div>
  );
}
