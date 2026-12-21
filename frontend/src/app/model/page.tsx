"use client";
import clsx from "clsx";
import { ArrowRight, Check, RotateCcw, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { Fragment, useEffect, useMemo, useState } from "react";
import { SavedModels } from "@/components/SavedModels";
import { useWorkspace } from "@/components/Workspace";
import { Button, Card, ErrorState, Loading, Notice, NumInput, PageHeader, PctInput, Segmented, SourceTag, Stat, StatGrid } from "@/components/ui";
import type { Num } from "@/lib/api";
import { fin, mult, pct, usd } from "@/lib/format";
import { useApi, useLivePost } from "@/lib/hooks";
import { DCF_IMPORT_KEY, type DcfImport, type Model3Assumptions, type Model3Defaults, type Model3Out, type Row } from "@/lib/model3";

type Kind = "money" | "pct" | "eps" | "num" | "check" | "days" | "x";
interface Line { key?: string; label: string; kind?: Kind; sign?: 1 | -1; cls?: "sub" | "total" | "group" | "sep"; h?: (r: Row) => Num | undefined; f?: (r: Row, i: number) => Num | undefined; formula?: string; indent?: boolean }

const IS: Line[] = [
  { key: "revenue", label: "Revenue", formula: "revenue" },
  { key: "revenue_growth", label: "growth", kind: "pct", indent: true },
  { key: "cogs", label: "Cost of revenue", sign: -1, formula: "cogs" },
  { key: "gross_profit", label: "Gross profit", cls: "sub", formula: "gross_profit" },
  { key: "gross_margin", label: "gross margin", kind: "pct", indent: true },
  { key: "opex", label: "Operating expenses (ex D&A)", sign: -1, formula: "opex" },
  { key: "ebitda", label: "EBITDA", cls: "sub", formula: "ebitda" },
  { key: "ebitda_margin", label: "EBITDA margin", kind: "pct", indent: true },
  { key: "da", label: "Depreciation & amortization", sign: -1, formula: "da" },
  { key: "ebit", label: "EBIT (operating income)", cls: "sub", formula: "ebit" },
  { key: "ebit_margin", label: "EBIT margin", kind: "pct", indent: true },
  { key: "interest_expense", label: "Interest expense", sign: -1, formula: "interest_expense" },
  { key: "interest_income", label: "Interest income", formula: "interest_income" },
  { key: "pretax_income", label: "Pre-tax income", cls: "sub", formula: "pretax_income" },
  { key: "taxes", label: "Income taxes", sign: -1, formula: "taxes" },
  { key: "net_income", label: "Net income", cls: "total", formula: "net_income" },
  { key: "net_margin", label: "net margin", kind: "pct", indent: true },
  { key: "shares", label: "Diluted shares (m)", kind: "num" },
  { key: "eps", label: "Diluted EPS ($)", kind: "eps", formula: "eps" },
];

const BS: Line[] = [
  { label: "Assets", cls: "group" },
  { key: "cash", label: "Cash and equivalents", formula: "cash" },
  { key: "receivables", label: "Accounts receivable", formula: "receivables" },
  { key: "inventory", label: "Inventory", formula: "inventory" },
  { key: "other_current_assets", label: "Other current assets", formula: "other_current_assets" },
  { key: "total_current_assets", label: "Total current assets", cls: "sub" },
  { key: "ppe", label: "PP&E, net", formula: "ppe" },
  { key: "goodwill_intangibles", label: "Goodwill and intangibles" },
  { key: "other_assets", label: "Other non-current assets" },
  { key: "total_assets", label: "Total assets", cls: "total" },
  { label: "Liabilities and equity", cls: "group" },
  { key: "payables", label: "Accounts payable", formula: "payables" },
  { key: "accrued", label: "Accrued liabilities", formula: "accrued" },
  { key: "other_current_liabilities", label: "Other current liabilities", formula: "other_current_liabilities" },
  { key: "revolver", label: "Revolving credit facility", formula: "revolver" },
  { key: "total_current_liabilities", label: "Total current liabilities", cls: "sub" },
  { key: "debt", label: "Debt (short and long term)", formula: "debt" },
  { key: "other_liabilities", label: "Other non-current liabilities" },
  { key: "total_liabilities", label: "Total liabilities", cls: "sub" },
  { key: "equity", label: "Shareholders' equity", formula: "equity" },
  { label: "Total liabilities and equity", cls: "total", h: (r) => add(r.total_liabilities, r.equity), f: (r) => add(r.total_liabilities, r.equity) },
  { key: "balance_check", label: "Balance check (assets − liabilities − equity)", kind: "check", formula: "balance_check" },
];

const CF: Line[] = [
  { key: "net_income", label: "Net income" },
  { key: "da", label: "+ Depreciation & amortization" },
  { key: "sbc", label: "+ Stock-based compensation" },
  { key: "change_nwc", label: "− Increase in net working capital", sign: -1, formula: "change_nwc" },
  { key: "cfo", label: "Cash from operations", cls: "sub", formula: "cfo" },
  { key: "capex", label: "Capital expenditures", sign: -1, formula: "capex" },
  { key: "cfi", label: "Cash from investing", cls: "sub", formula: "cfi", h: () => null },
  { key: "debt_change", label: "Debt issued / (repaid)", h: () => null },
  { key: "revolver_change", label: "Revolver drawn / (repaid)", h: () => null, formula: "revolver" },
  { key: "dividends", label: "Dividends", sign: -1, formula: "dividends" },
  { key: "buybacks", label: "Share repurchases", sign: -1, formula: "buybacks" },
  { key: "cff", label: "Cash from financing", cls: "sub", formula: "cff", h: () => null },
  { key: "net_change_cash", label: "Net change in cash", cls: "total", formula: "net_change_cash" },
  { key: "fcf", label: "Free cash flow (CFO − CapEx)", cls: "sep" },
  { key: "ufcf", label: "Unlevered free cash flow", formula: "ufcf", h: () => null },
];

function add(a: Num | undefined, b: Num | undefined) { return a === null || a === undefined || b === null || b === undefined ? null : a + b; }
function ratio(a: Num | undefined, b: Num | undefined) { return a === null || a === undefined || !b ? null : a / b; }

function fmt(x: Num | undefined, kind: Kind = "money") {
  if (x === null || x === undefined || !Number.isFinite(x)) return "—";
  // Rounding noise (e.g. -1e-13) must not print as "-0" or "(0)".
  if (kind === "money" && Math.abs(x) < 0.5) return "0";
  if (Math.abs(x) < 1e-9) x = 0;
  switch (kind) {
    case "pct": return pct(x, 1);
    case "eps": return x < 0 ? `(${Math.abs(x).toFixed(2)})` : x.toFixed(2);
    case "num": return fin(x, 1);
    case "days": return x.toFixed(1);
    case "x": return mult(x, 2);
    case "check": return Math.abs(x) < 0.005 ? "0.00" : fin(x, 2);
    default: return fin(x, 0);
  }
}

function StatementTable({ lines, hist, fc, formulas, firstYear }: { lines: Line[]; hist: Row[]; fc: Row[]; formulas: Record<string, string>; firstYear: number }) {
  const [open, setOpen] = useState<string | null>(null);
  const cols = hist.length + fc.length;
  return (
    <div className="overflow-x-auto">
      <table className="tbl dense min-w-[860px]">
        <thead><tr>
          <th className="min-w-[220px]">$ millions · FY</th>
          {hist.map((h) => <th key={h.year} className="text-right">{h.year}A</th>)}
          {fc.map((y) => <th key={y.year} className={clsx("text-right", y.year === firstYear && "border-l border-line-strong")}>{y.year}E</th>)}
        </tr></thead>
        <tbody>
          {lines.map((l, li) => {
            if (l.cls === "group") return <tr key={li} className="group"><td colSpan={cols + 1}>{l.label}</td></tr>;
            const kind = l.kind ?? "money";
            const hv = (r: Row) => { const x = l.h ? l.h(r) : l.key ? r[l.key] : null; return x === null || x === undefined ? null : (l.sign ?? 1) * x; };
            const fv = (r: Row, i: number) => { const x = l.f ? l.f(r, i) : l.key ? r[l.key] : null; return x === null || x === undefined ? null : (l.sign ?? 1) * x; };
            const f = l.formula ? formulas[l.formula] : undefined;
            const isOpen = open === (l.key ?? l.label);
            return (
              <Fragment key={li}>
                <tr className={clsx(l.cls, kind === "pct" && "text-muted")}>
                  <td className={clsx(l.indent && "pl-5 text-[12px] italic", f && "cursor-pointer")} onClick={() => f && setOpen(isOpen ? null : (l.key ?? l.label))} title={f}>
                    {l.label}{f && <span className="ml-1 font-mono text-[10.5px] text-accent">ƒ</span>}
                  </td>
                  {hist.map((h) => <td key={h.year} className={clsx("num text-right text-fg-2", kind === "pct" && "text-[12px] text-muted")}>{fmt(hv(h), kind)}</td>)}
                  {fc.map((y, i) => {
                    const x = fv(y, i);
                    return <td key={y.year} className={clsx("num text-right", y.year === firstYear && "border-l border-line-strong", kind === "pct" && "text-[12px] text-muted",
                      kind === "check" && (x !== null && Math.abs(x) < 0.005 ? "text-pos" : "font-semibold text-neg"))}>{fmt(x, kind)}</td>;
                  })}
                </tr>
                {isOpen && f && <tr><td colSpan={cols + 1} className="!whitespace-normal bg-panel-2 font-mono text-[11.5px] text-fg-2"><span className="text-accent">ƒ</span> {f}</td></tr>}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function YearRow({ label, values, onChange, hint, money }: { label: string; values: number[]; onChange: (v: number[]) => void; hint?: string; money?: boolean }) {
  return (
    <tr>
      <td className={clsx("whitespace-nowrap py-1 pr-2 text-[12.5px] text-fg-2", hint && "cursor-help underline decoration-line-strong decoration-dotted underline-offset-2")} title={hint}>{label}</td>
      {values.map((x, i) => (
        <td key={i} className="px-[2px] py-[3px]">
          {money ? <NumInput ariaLabel={`${label} year ${i + 1}`} value={x} step={50} onChange={(n) => onChange(values.map((y, j) => (j === i ? n : y)))} />
            : <PctInput compact ariaLabel={`${label} year ${i + 1}`} value={x} onChange={(n) => onChange(values.map((y, j) => (j === i ? n : y)))} />}
        </td>
      ))}
    </tr>
  );
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="grid grid-cols-[1fr_100px] items-center gap-2 text-[12.5px]" title={hint}>
      <span className={clsx("text-fg-2", hint && "cursor-help underline decoration-line-strong decoration-dotted underline-offset-2")}>{label}</span>{children}
    </label>
  );
}

const STORE = (t: string) => `cl.model3.${t}`;

function restore(t: string, d: Model3Defaults): Model3Assumptions {
  try {
    const raw = sessionStorage.getItem(STORE(t));
    if (raw) {
      const s = JSON.parse(raw) as Model3Assumptions;
      const n = d.assumptions.revenue_growth.length;
      if (Object.keys(d.assumptions).every((k) => k in s) && s.revenue_growth.length === n && s.da_pct.length === n) return s;
    }
  } catch { /* fall through to defaults */ }
  return d.assumptions;
}

export default function ModelPage() {
  const { ticker } = useWorkspace();
  const router = useRouter();
  const { data: d, error: dErr, reload } = useApi<Model3Defaults>(`/model3/${ticker}/defaults`);
  const [a, setA] = useState<Model3Assumptions | null>(null);
  const [tab, setTab] = useState<"is" | "bs" | "cf" | "sch" | "dcf">("is");
  const [loadedFrom, setLoadedFrom] = useState<Model3Defaults | null>(null);
  // A loaded saved model keeps the discount rate it was saved with; null = the current default WACC.
  const [savedWacc, setSavedWacc] = useState<Model3Defaults["wacc"] | null>(null);
  if (d !== loadedFrom) { setLoadedFrom(d); setSavedWacc(null); setA(d ? (typeof window !== "undefined" ? restore(ticker, d) : d.assumptions) : null); }

  useEffect(() => { if (a && d) sessionStorage.setItem(STORE(ticker), JSON.stringify(a)); }, [a, d, ticker]);
  const body = useMemo(() => (a && d ? { ticker, assumptions: a, wacc: savedWacc ?? d.wacc } : null), [a, d, ticker, savedWacc]);
  const { data: out, error, loading } = useLivePost<Model3Out>("/model3", body, 250);

  if (dErr) return <><PageHeader title={`Three-statement model · ${ticker}`} /><ErrorState message={dErr} onRetry={reload} /></>;
  if (!d || !a) return <><PageHeader title={`Three-statement model · ${ticker}`} /><Loading rows={10} label={`Building the model for ${ticker}…`} /></>;
  const set = <K extends keyof Model3Assumptions>(k: K, val: Model3Assumptions[K]) => setA({ ...a, [k]: val });
  const years = a.revenue_growth.map((_, i) => `${d.base.year + i + 1}E`);
  const ys = out?.years ?? [];
  const last = ys[ys.length - 1];
  const n = ys.length;
  const cagr = (x: Num | undefined, y0: number) => (x && y0 > 0 && x > 0 ? (x / y0) ** (1 / n) - 1 : null);
  const histLast = out?.historical[out.historical.length - 1];
  const r = d.rationale;

  const sendToDcf = () => {
    if (!out) return;
    const payload: DcfImport = { at: new Date().toISOString(), from: "three-statement model", inputs: out.dcf_transfer };
    sessionStorage.setItem(DCF_IMPORT_KEY(ticker), JSON.stringify(payload));
    router.push("/dcf");
  };

  return (
    <>
      <PageHeader title={<>Three-statement model <span className="num text-muted">·</span> <span className="num">{ticker}</span></>}
        meta={<SourceTag source={d.source} period={`opening balance sheet FY${d.base.year}`} />}
        description="Linked income statement, balance sheet and cash flow with working-capital, depreciation, debt and equity schedules. Every change recalculates all three statements.">
        {loading && <span className="text-[11px] text-muted">Recalculating…</span>}
        <SavedModels kind="model3" ticker={ticker} content={{ assumptions: a, wacc: savedWacc ?? d.wacc }}
          onLoad={(c: { assumptions: Model3Assumptions; wacc: Model3Defaults["wacc"] }) => { setA(c.assumptions); setSavedWacc(c.wacc); }} />
        <Button variant="outline" size="sm" onClick={() => { setA(d.assumptions); setSavedWacc(null); }}><RotateCcw size={13} /> Reset to defaults</Button>
        <Button size="sm" onClick={sendToDcf} disabled={!out || !!error}>Send cash flows to DCF <ArrowRight size={13} /></Button>
      </PageHeader>

      {out && (
        <div className="mb-3 flex flex-wrap items-center gap-x-5 gap-y-1.5 rounded-md border border-line bg-panel px-3 py-2 text-[12px]">
          <CheckItem ok={out.checks.balanced} label={out.checks.balanced ? "Balance sheet balances every year" : `Balance sheet out by ${fin(out.checks.max_balance_error, 2)}`} />
          <CheckItem ok={out.checks.max_cash_error < 1e-6} label="Cash flow ties to balance-sheet cash" />
          <CheckItem ok={out.checks.converged} label={a.interest_on_average ? `Interest on average balances solved in ${Math.max(...out.checks.iterations)} iterations` : "Interest on opening balances (no circularity)"} />
          <span className={clsx("inline-flex items-center gap-1", out.checks.revolver_used ? "text-warn-fg" : "text-muted")}>
            {out.checks.revolver_used ? "Revolver drawn to keep minimum cash" : "Revolver not needed"}
          </span>
        </div>
      )}
      {error && <div className="mb-3"><ErrorState message={error} /></div>}

      <div className="grid gap-3 xl:grid-cols-[440px_minmax(0,1fr)]">
        <div className="min-w-0 space-y-3">
          <Card title="Operating assumptions" subtitle="Hover an underlined label for how its default was derived">
            <div className="-mx-1 overflow-x-auto px-1"><table className="w-full min-w-[370px]">
              <thead><tr><th />{years.map((y) => <th key={y} className="num pb-1 text-right text-[10.5px] font-medium text-muted">{y}</th>)}</tr></thead>
              <tbody>
                <YearRow label="Revenue growth" hint={r.revenue_growth} values={a.revenue_growth} onChange={(x) => set("revenue_growth", x)} />
                <YearRow label="Gross margin" hint={r.gross_margin} values={a.gross_margin} onChange={(x) => set("gross_margin", x)} />
                <YearRow label="Opex % rev" hint={r.opex_pct} values={a.opex_pct} onChange={(x) => set("opex_pct", x)} />
                <YearRow label="SBC % rev" hint={r.sbc_pct} values={a.sbc_pct} onChange={(x) => set("sbc_pct", x)} />
                {a.da_method === "pct_revenue" && <YearRow label="D&A % rev" hint={r.da} values={a.da_pct} onChange={(x) => set("da_pct", x)} />}
                <YearRow label="CapEx % rev" hint={r.capex_pct} values={a.capex_pct} onChange={(x) => set("capex_pct", x)} />
              </tbody>
            </table></div>
            <div className="mt-2.5 space-y-1.5 border-t border-line pt-2.5">
              <Field label="Tax rate"><PctInput ariaLabel="Tax rate" value={a.tax_rate} min={0} max={0.6} onChange={(x) => set("tax_rate", x)} /></Field>
            </div>
          </Card>

          <Card title="Working capital" subtitle={`Defaults are FY${d.base.year} levels · ${a.days_basis === "cogs" ? "inventory and payable days on COGS" : "no COGS reported: days on revenue"}`}>
            <div className="space-y-1.5" title={r.working_capital}>
              <Field label="Receivable days (DSO)"><NumInput ariaLabel="DSO" value={a.dso} step={1} suffix="d" onChange={(x) => set("dso", Math.max(0, x))} /></Field>
              <Field label="Inventory days (DIO)"><NumInput ariaLabel="DIO" value={a.dio} step={1} suffix="d" onChange={(x) => set("dio", Math.max(0, x))} /></Field>
              <Field label="Payable days (DPO)"><NumInput ariaLabel="DPO" value={a.dpo} step={1} suffix="d" onChange={(x) => set("dpo", Math.max(0, x))} /></Field>
              <Field label="Accrued liabilities % rev"><PctInput ariaLabel="Accrued" value={a.accrued_pct} step={0.25} onChange={(x) => set("accrued_pct", x)} /></Field>
              <Field label="Other current assets % rev"><PctInput ariaLabel="Other current assets" value={a.other_ca_pct} step={0.25} onChange={(x) => set("other_ca_pct", x)} /></Field>
              <Field label="Other current liabilities % rev"><PctInput ariaLabel="Other current liabilities" value={a.other_cl_pct} step={0.25} onChange={(x) => set("other_cl_pct", x)} /></Field>
            </div>
          </Card>

          <Card title="Depreciation" subtitle="PP&E(t) = PP&E(t−1) + CapEx − D&A">
            <div className="mb-2"><Segmented ariaLabel="Depreciation method" value={a.da_method} onChange={(x) => set("da_method", x)}
              options={[{ value: "pct_revenue", label: "% of revenue" }, { value: "waterfall", label: "Straight-line by vintage" }]} /></div>
            {a.da_method === "waterfall" ? (
              <div className="space-y-1.5">
                <Field label="Useful life of new CapEx" hint={r.useful_life}><NumInput ariaLabel="Useful life" value={a.useful_life} step={1} suffix="y" onChange={(x) => set("useful_life", Math.max(1, x))} /></Field>
                <Field label="Remaining life of opening PP&E" hint={r.existing_ppe_life}><NumInput ariaLabel="Existing life" value={a.existing_ppe_life} step={0.5} suffix="y" onChange={(x) => set("existing_ppe_life", Math.max(1, x))} /></Field>
              </div>
            ) : <p className="text-[12px] text-muted">{r.da}</p>}
          </Card>

          <Card title="Financing and capital returns">
            <div className="-mx-1 mb-2 overflow-x-auto px-1"><table className="w-full min-w-[370px]">
              <thead><tr><th />{years.map((y) => <th key={y} className="num pb-1 text-right text-[10.5px] font-medium text-muted">{y}</th>)}</tr></thead>
              <tbody><YearRow money label="Debt issued / (repaid) $m" hint={r.debt_change} values={a.debt_change} onChange={(x) => set("debt_change", x)} /></tbody>
            </table></div>
            <div className="space-y-1.5">
              <Field label="Interest rate on debt" hint={r.debt_rate}><PctInput ariaLabel="Debt rate" value={a.debt_rate} step={0.25} onChange={(x) => set("debt_rate", Math.max(0, x))} /></Field>
              <Field label="Revolver rate"><PctInput ariaLabel="Revolver rate" value={a.revolver_rate} step={0.25} onChange={(x) => set("revolver_rate", Math.max(0, x))} /></Field>
              <Field label="Interest earned on cash" hint={r.cash_rate}><PctInput ariaLabel="Cash rate" value={a.cash_rate} step={0.25} onChange={(x) => set("cash_rate", Math.max(0, x))} /></Field>
              <Field label="Minimum cash ($m)" hint={r.min_cash}><NumInput ariaLabel="Minimum cash" value={a.min_cash} step={50} onChange={(x) => set("min_cash", Math.max(0, x))} /></Field>
              <Field label="Dividend payout" hint={r.payout}><PctInput ariaLabel="Dividend payout" value={a.dividend_payout} step={5} onChange={(x) => set("dividend_payout", Math.max(0, x))} /></Field>
              <Field label="Buybacks % of net income" hint={r.payout}><PctInput ariaLabel="Buybacks" value={a.buyback_pct} step={5} onChange={(x) => set("buyback_pct", Math.max(0, x))} /></Field>
              <div className="flex items-center justify-between gap-2 pt-1 text-[12.5px]">
                <span className="text-fg-2">Interest calculated on</span>
                <Segmented ariaLabel="Interest basis" value={a.interest_on_average ? "avg" : "open"} onChange={(x) => set("interest_on_average", x === "avg")}
                  options={[{ value: "avg", label: "Average balances" }, { value: "open", label: "Opening balances" }]} />
              </div>
            </div>
          </Card>
        </div>

        <div className="min-w-0 space-y-3">
          {out && last && histLast ? (
            <>
              <StatGrid className="grid-cols-2 md:grid-cols-3 2xl:grid-cols-6">
                <Stat label={`Revenue ${years[n - 1]}`} value={`$${fin(last.revenue, 0)}m`} sub={`${pct(cagr(last.revenue, d.base.revenue), 1)} CAGR`} />
                <Stat label="EBITDA margin" value={pct(last.ebitda_margin, 1)} sub={`FY${d.base.year}A ${pct(histLast.ebitda_margin, 1)}`} />
                <Stat label={`EPS ${years[n - 1]}`} value={usd(last.eps)} sub={`${pct(cagr(last.eps, histLast.eps ?? 0), 1)} CAGR`} />
                {last.net_debt !== null && last.net_debt < 0
                  ? <Stat label={`Net cash ${years[n - 1]}`} value={`$${fin(-last.net_debt, 0)}m`} sub="cash exceeds debt" />
                  : <Stat label="Net debt / EBITDA" value={mult(last.net_debt_to_ebitda, 1)} sub={`net debt $${fin(last.net_debt, 0)}m`} />}
                <Stat label="Cumulative FCF" value={`$${fin(ys.reduce((s, y) => s + (y.fcf ?? 0), 0), 0)}m`} sub={`${n} years, CFO − CapEx`} />
                <Stat label="Value via DCF" value={out.transfer_check.value_per_share !== undefined ? usd(out.transfer_check.value_per_share) : "—"} sub={`at ${pct(d.wacc, 2)} WACC, default terminal`} />
              </StatGrid>
              <Card bodyClass="p-0" title={<Segmented ariaLabel="Statement" value={tab} onChange={setTab} options={[
                { value: "is", label: "Income statement" }, { value: "bs", label: "Balance sheet" }, { value: "cf", label: "Cash flow" },
                { value: "sch", label: "Schedules" }, { value: "dcf", label: "DCF hand-off" }]} />}
                subtitle="Click a line marked ƒ for its formula">
                {tab === "is" && <StatementTable lines={IS} hist={out.historical} fc={ys} formulas={out.formulas} firstYear={ys[0].year} />}
                {tab === "bs" && <StatementTable lines={BS} hist={out.historical} fc={ys} formulas={out.formulas} firstYear={ys[0].year} />}
                {tab === "cf" && <StatementTable lines={CF} hist={out.historical} fc={ys} formulas={out.formulas} firstYear={ys[0].year} />}
                {tab === "sch" && <Schedules out={out} a={a} />}
                {tab === "dcf" && <Handoff out={out} onSend={sendToDcf} />}
              </Card>
              <Notice>
                <ul className="list-disc space-y-0.5 pl-4">{out.notes.map((x) => <li key={x}>{x}</li>)}</ul>
              </Notice>
            </>
          ) : !error && <Loading rows={12} />}
        </div>
      </div>
    </>
  );
}

function CheckItem({ ok, label }: { ok: boolean; label: string }) {
  return <span className={clsx("inline-flex items-center gap-1", ok ? "text-pos" : "font-semibold text-neg")}>{ok ? <Check size={13} /> : <X size={13} />}{label}</span>;
}

function Schedules({ out, a }: { out: Model3Out; a: Model3Assumptions }) {
  const hist = out.historical;
  const ys = out.years;
  const prev = (i: number, k: string) => (i === 0 ? hist[hist.length - 1][k] : ys[i - 1][k]);
  const basis = (r: Row) => (a.days_basis === "cogs" ? r.cogs : r.revenue);
  const wc: Line[] = [
    { label: "Working capital", cls: "group" },
    { key: "receivables", label: "Accounts receivable" }, { key: "inventory", label: "Inventory" }, { key: "other_current_assets", label: "Other current assets" },
    { key: "payables", label: "Accounts payable", sign: -1 }, { key: "accrued", label: "Accrued liabilities", sign: -1 }, { key: "other_current_liabilities", label: "Other current liabilities", sign: -1 },
    { label: "Net working capital", cls: "sub", h: (r) => nwc(r), f: (r) => nwc(r) },
    { key: "change_nwc", label: "Change in NWC (cash outflow if positive)", formula: "change_nwc", h: () => null },
    { label: "Receivable days", kind: "days", indent: true, h: (r) => days(r.receivables, r.revenue), f: (r) => days(r.receivables, r.revenue) },
    { label: "Inventory days", kind: "days", indent: true, h: (r) => days(r.inventory, basis(r)), f: (r) => days(r.inventory, basis(r)) },
    { label: "Payable days", kind: "days", indent: true, h: (r) => days(r.payables, basis(r)), f: (r) => days(r.payables, basis(r)) },
  ];
  const ppe: Line[] = [
    { label: "PP&E and depreciation", cls: "group" },
    { label: "Opening PP&E, net", h: () => null, f: (_, i) => prev(i, "ppe") },
    { key: "capex", label: "+ Capital expenditures" },
    { key: "da", label: "− Depreciation & amortization", sign: -1, formula: "da" },
    { key: "ppe", label: "Closing PP&E, net", cls: "sub", formula: "ppe" },
    ...(out.depreciation.method === "waterfall" && out.depreciation.existing && out.depreciation.vintages ? [
      { label: "  of which opening PP&E run-off", indent: true, h: () => null, f: (_: Row, i: number) => out.depreciation.existing![i] } as Line,
      ...out.depreciation.vintages.map((vint, v) => ({ label: `  of which ${ys[v].year} CapEx vintage`, indent: true, h: () => null, f: (_: Row, i: number) => (i >= v ? vint[i] : null) }) as Line),
    ] : [{ label: "D&A % of revenue", kind: "pct" as Kind, indent: true, h: (r: Row) => ratio(r.da, r.revenue), f: (r: Row) => ratio(r.da, r.revenue) }]),
    { label: "CapEx / D&A", kind: "x", indent: true, h: (r) => ratio(r.capex, r.da), f: (r) => ratio(r.capex, r.da) },
  ];
  const debt: Line[] = [
    { label: "Debt and interest", cls: "group" },
    { label: "Opening debt", h: () => null, f: (_, i) => prev(i, "debt") },
    { key: "debt_change", label: "Issued / (repaid)", h: () => null },
    { key: "debt", label: "Closing debt", cls: "sub" },
    { label: "Opening revolver", h: () => null, f: (_, i) => prev(i, "revolver") },
    { key: "revolver_change", label: "Drawn / (repaid)", h: () => null, formula: "revolver" },
    { key: "revolver", label: "Closing revolver", cls: "sub" },
    { key: "interest_expense", label: "Interest expense", formula: "interest_expense" },
    { key: "interest_income", label: "Interest income", formula: "interest_income" },
    { key: "net_debt", label: "Net debt (debt + revolver − cash)" },
    { label: "Net debt / EBITDA (— when net cash)", kind: "x", indent: true, h: (r) => lev(r), f: (r) => lev(r) },
    { key: "interest_coverage", label: "Interest coverage (EBIT / interest)", kind: "x", indent: true, h: (r) => ratio(r.ebit, r.interest_expense) },
  ];
  const eq: Line[] = [
    { label: "Equity roll-forward", cls: "group" },
    { key: "equity_begin", label: "Opening equity", h: () => null },
    { key: "net_income", label: "+ Net income" },
    { key: "dividends", label: "− Dividends", sign: -1 },
    { label: "Change in retained earnings", cls: "sub", h: () => null, f: (r) => add(r.net_income, r.dividends === null ? null : -(r.dividends as number)) },
    { key: "buybacks", label: "− Share repurchases", sign: -1, h: () => null },
    { key: "sbc", label: "+ Stock-based compensation", h: () => null },
    { key: "equity", label: "Closing equity", cls: "total", formula: "equity" },
    { key: "roe", label: "Return on average equity", kind: "pct", indent: true, h: () => null },
  ];
  return (
    <div className="divide-y divide-line">
      {[wc, ppe, debt, eq].map((lines, k) => <StatementTable key={k} lines={lines} hist={hist} fc={ys} formulas={out.formulas} firstYear={ys[0].year} />)}
    </div>
  );
}

function nwc(r: Row) {
  const ks = ["receivables", "inventory", "other_current_assets", "payables", "accrued", "other_current_liabilities"];
  if (ks.some((k) => r[k] === null || r[k] === undefined)) return null;
  return (r.receivables! + r.inventory! + r.other_current_assets!) - (r.payables! + r.accrued! + r.other_current_liabilities!);
}
function lev(r: Row) { return r.net_debt === null || r.net_debt === undefined || r.net_debt <= 0 || !r.ebitda || r.ebitda <= 0 ? null : r.net_debt / r.ebitda; }
function days(x: Num | undefined, b: Num | undefined) { return x === null || x === undefined || !b ? null : (x / b) * 365; }

function Handoff({ out, onSend }: { out: Model3Out; onSend: () => void }) {
  const t = out.dcf_transfer;
  const c = out.transfer_check;
  const ys = out.years;
  return (
    <div className="space-y-3 p-3.5">
      <p className="text-[12.5px] text-fg-2">
        The DCF takes revenue growth, EBIT margin, D&A % and CapEx % per year, which transfer exactly, and the change in working capital as one
        percentage of the change in revenue. That percentage is this model&apos;s total change in NWC divided by its total change in revenue
        ({pct(t.nwc_pct, 2)}), so yearly cash flows can differ slightly when working-capital assumptions change over time. The differences are shown below.
      </p>
      {c.error ? <Notice tone="warn">{c.error}</Notice> : (
        <div className="overflow-x-auto">
          <table className="tbl dense min-w-[640px]">
            <thead><tr><th>Transferred to the DCF</th>{ys.map((y) => <th key={y.year} className="text-right">{y.year}E</th>)}</tr></thead>
            <tbody>
              <tr><td>Revenue growth</td>{t.revenue_growth.map((x, i) => <td key={i} className="num text-right">{pct(x, 2)}</td>)}</tr>
              <tr><td>EBIT margin</td>{t.ebit_margin.map((x, i) => <td key={i} className="num text-right">{pct(x, 2)}</td>)}</tr>
              <tr><td>D&A % revenue</td>{t.da_pct.map((x, i) => <td key={i} className="num text-right">{pct(x, 2)}</td>)}</tr>
              <tr><td>CapEx % revenue</td>{t.capex_pct.map((x, i) => <td key={i} className="num text-right">{pct(x, 2)}</td>)}</tr>
              <tr className="sep"><td>UFCF in this model</td>{c.model_ufcf!.map((x, i) => <td key={i} className="num text-right">{fin(x, 1)}</td>)}</tr>
              <tr><td>UFCF in the DCF</td>{c.dcf_ufcf!.map((x, i) => <td key={i} className="num text-right">{fin(x, 1)}</td>)}</tr>
              <tr className="sub"><td>Difference</td>{c.differences!.map((x, i) => <td key={i} className="num text-right">{fin(x, 1)}</td>)}</tr>
            </tbody>
          </table>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-3 text-[12.5px]">
        {!c.error && <span className="text-muted">Largest difference {fin(c.max_abs_difference, 1)} ({pct(c.max_relative_difference, 2)} of UFCF) · tax rate {pct(t.tax_rate, 1)} · net debt ${fin(t.net_debt, 0)}m · {fin(t.shares_outstanding, 1)}m shares</span>}
        <Button size="sm" onClick={onSend}>Open these cash flows in the DCF <ArrowRight size={13} /></Button>
      </div>
    </div>
  );
}
