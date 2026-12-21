"use client";
import clsx from "clsx";
import { Bot, Calculator, ExternalLink, Scale } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { PriceChart } from "@/components/charts/PriceChart";
import { CompanyLogo } from "@/components/CompanyLogo";
import { axisProps, gridProps, LegendDot, SERIES, tooltipStyle, useMounted } from "@/components/charts/common";
import { Button, Card, DataTable, Delta, ErrorState, Loading, Segmented, Skeleton, SourceTag, Stat, StatGrid, Table, type Column } from "@/components/ui";
import { useLiveApi, useWorkspace } from "@/components/Workspace";
import type { Bar as PriceBar, Num, Research, Source } from "@/lib/api";
import { fin, label, millions, mult, pct, signedPct, usd } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type Stmt = "income_statement" | "balance_sheet" | "cash_flow";
type Tab = "overview" | "statements" | "ratios" | "peers" | "sources";
const SUBTOTALS = new Set(["revenue", "gross_profit", "operating_income", "net_income", "ebitda", "total_current_assets", "total_assets",
  "total_current_liabilities", "total_liabilities", "total_equity", "operating_cash_flow", "free_cash_flow", "net_change_in_cash"]);
const PER_SHARE = new Set(["eps_diluted"]);

function StatementTable({ r, stmt }: { r: Research; stmt: Stmt }) {
  const [view, setView] = useState<"reported" | "common" | "yoy">("reported");
  const f = r.financials;
  const lines = Object.entries(f[stmt]);
  const rev = f.income_statement.revenue;
  const assets = f.balance_sheet.total_assets;
  const cell = (k: string, v: Num, i: number, arr: Num[]) => {
    if (v === null) return "—";
    if (view === "common") {
      const base = stmt === "balance_sheet" ? assets[i] : rev[i];
      return PER_SHARE.has(k) || k === "shares_diluted" || !base ? "" : pct(v / base);
    }
    if (view === "yoy") {
      const p = arr[i - 1];
      return i === 0 || p === null || p === 0 ? "" : signedPct((v - p) / Math.abs(p));
    }
    return PER_SHARE.has(k) ? usd(v) : fin(v, k === "shares_diluted" ? 1 : 0);
  };
  const yoyTone = (v: Num, i: number, arr: Num[]) => {
    const p = arr[i - 1];
    if (view !== "yoy" || i === 0 || v === null || p === null || p === 0) return undefined;
    return (v - p) / Math.abs(p) >= 0 ? "text-pos" : "text-neg";
  };
  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-3 py-2">
        <span className="text-[11px] text-muted">{f.units} · fiscal years ending {f.period_ends[0].slice(5)} · negatives in parentheses</span>
        <Segmented ariaLabel="Statement view" value={view} onChange={setView} options={[{ value: "reported", label: "As reported" }, { value: "common", label: stmt === "balance_sheet" ? "% of assets" : "% of revenue" }, { value: "yoy", label: "YoY" }]} />
      </div>
      <Table head={<tr><th className="w-[38%]">Line item</th>{f.fiscal_years.map((y, i) => <th key={y} className="text-right">FY{y}<div className="font-mono text-[10px] font-normal normal-case tracking-normal text-faint">{f.period_ends[i]}</div></th>)}</tr>}>
        {lines.map(([k, vals]) => (
          <tr key={k} className={clsx(SUBTOTALS.has(k) && "sub sep")}>
            <td className={clsx(!SUBTOTALS.has(k) && "pl-6 text-fg-2")}>
              {label(k)}
              {f.source.derived?.some((d) => d.startsWith(k)) && <span title="Derived from other reported lines" className="ml-1.5 text-[10.5px] text-faint">derived</span>}
            </td>
            {vals.map((v, i) => <td key={i} className={clsx("text-right", yoyTone(v, i, vals))}>{cell(k, v, i, vals)}</td>)}
          </tr>
        ))}
      </Table>
    </div>
  );
}

function FinCharts({ r }: { r: Research }) {
  const mounted = useMounted();
  const f = r.financials, rat = r.ratios;
  const data = f.fiscal_years.map((y, i) => ({
    year: `FY${String(y).slice(2)}`, revenue: (f.income_statement.revenue[i] ?? 0) / 1000, net_income: (f.income_statement.net_income[i] ?? 0) / 1000,
    fcf: (f.cash_flow.free_cash_flow?.[i] ?? 0) / 1000,
    gross: rat.gross_margin[i], operating: rat.operating_margin[i], net: rat.net_margin[i], growth: rat.revenue_growth[i], eps_growth: rat.eps_growth[i],
  }));
  const h = 190;
  const chart = (title: string, sub: string, legend: React.ReactNode, body: React.ReactNode) => (
    <Card title={title} subtitle={sub}>
      <div className="mb-1 flex flex-wrap gap-x-3 gap-y-1">{legend}</div>
      {mounted ? body : <Skeleton className="h-[190px]" />}
    </Card>
  );
  return (
    <div className="grid gap-3 lg:grid-cols-3">
      {chart("Revenue, net income & FCF", "USD billions, fiscal years",
        <><LegendDot color={SERIES[0]} label="Revenue" /><LegendDot color={SERIES[1]} label="Net income" /><LegendDot color={SERIES[2]} label="Free cash flow" /></>,
        <ResponsiveContainer width="100%" height={h}>
          <BarChart data={data} barGap={2} barCategoryGap="22%">
            <CartesianGrid {...gridProps} /><XAxis dataKey="year" {...axisProps} /><YAxis {...axisProps} width={36} />
            <Tooltip {...tooltipStyle} cursor={{ fill: "var(--row-hover)" }} formatter={(v, n) => [`$${Number(v).toFixed(2)}B`, String(n)]} />
            <Bar dataKey="revenue" name="Revenue" fill={SERIES[0]} radius={[2, 2, 0, 0]} isAnimationActive={false} />
            <Bar dataKey="net_income" name="Net income" fill={SERIES[1]} radius={[2, 2, 0, 0]} isAnimationActive={false} />
            <Bar dataKey="fcf" name="Free cash flow" fill={SERIES[2]} radius={[2, 2, 0, 0]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>)}
      {chart("Profit margins", "Gross, operating and net",
        <><LegendDot line color={SERIES[0]} label="Gross" /><LegendDot line color={SERIES[1]} label="Operating" /><LegendDot line color={SERIES[2]} label="Net" /></>,
        <ResponsiveContainer width="100%" height={h}>
          <LineChart data={data}>
            <CartesianGrid {...gridProps} /><XAxis dataKey="year" {...axisProps} /><YAxis {...axisProps} width={40} tickFormatter={(v) => `${(Number(v) * 100).toFixed(0)}%`} />
            <Tooltip {...tooltipStyle} formatter={(v, n) => [pct(Number(v)), String(n)]} />
            <Line dataKey="gross" name="Gross" stroke={SERIES[0]} strokeWidth={2} dot={{ r: 3, strokeWidth: 0, fill: SERIES[0] }} isAnimationActive={false} />
            <Line dataKey="operating" name="Operating" stroke={SERIES[1]} strokeWidth={2} dot={{ r: 3, strokeWidth: 0, fill: SERIES[1] }} isAnimationActive={false} />
            <Line dataKey="net" name="Net" stroke={SERIES[2]} strokeWidth={2} dot={{ r: 3, strokeWidth: 0, fill: SERIES[2] }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>)}
      {chart("Growth", "Year-over-year",
        <><LegendDot color={SERIES[0]} label="Revenue growth" /><LegendDot color={SERIES[1]} label="EPS growth" /></>,
        <ResponsiveContainer width="100%" height={h}>
          <BarChart data={data.slice(1)} barGap={2} barCategoryGap="28%">
            <CartesianGrid {...gridProps} /><XAxis dataKey="year" {...axisProps} /><YAxis {...axisProps} width={40} tickFormatter={(v) => `${(Number(v) * 100).toFixed(0)}%`} />
            <ReferenceLine y={0} stroke="var(--border-strong)" />
            <Tooltip {...tooltipStyle} cursor={{ fill: "var(--row-hover)" }} formatter={(v, n) => [signedPct(Number(v)), String(n)]} />
            <Bar dataKey="growth" name="Revenue growth" fill={SERIES[0]} radius={[2, 2, 0, 0]} isAnimationActive={false} />
            <Bar dataKey="eps_growth" name="EPS growth" fill={SERIES[1]} radius={[2, 2, 0, 0]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>)}
    </div>
  );
}

const RATIO_GROUPS: { title: string; rows: [string, string, "pct" | "mult" | "money"][] }[] = [
  { title: "Profitability", rows: [["gross_margin", "Gross margin", "pct"], ["operating_margin", "Operating margin", "pct"], ["ebitda_margin", "EBITDA margin", "pct"], ["net_margin", "Net margin", "pct"], ["fcf_margin", "FCF margin", "pct"]] },
  { title: "Growth", rows: [["revenue_growth", "Revenue growth", "pct"], ["net_income_growth", "Net income growth", "pct"], ["eps_growth", "Diluted EPS growth", "pct"]] },
  { title: "Returns", rows: [["roe", "Return on equity (ROE)", "pct"], ["roa", "Return on assets (ROA)", "pct"], ["roic", "Return on invested capital (ROIC)", "pct"], ["effective_tax_rate", "Effective tax rate", "pct"]] },
  { title: "Leverage & liquidity", rows: [["debt_to_equity", "Debt / equity", "mult"], ["net_debt", "Net debt (cash)", "money"], ["interest_coverage", "Interest coverage (EBIT / interest)", "mult"], ["current_ratio", "Current ratio", "mult"], ["quick_ratio", "Quick ratio", "mult"]] },
];

/** Inline trend glyph for a ratio row (no axes: the numbers sit beside it). */
function MiniTrend({ values }: { values: Num[] }) {
  const v = values.filter((x): x is number => x !== null && Number.isFinite(x));
  if (v.length < 2) return null;
  const min = Math.min(...v), max = Math.max(...v), w = 54, h = 16;
  const pts = v.map((x, i) => `${(i / (v.length - 1)) * w},${h - 2 - ((x - min) / (max - min || 1)) * (h - 4)}`).join(" ");
  return <svg width={w} height={h} aria-hidden="true" className="inline-block"><polyline points={pts} fill="none" stroke="var(--fg-2)" strokeOpacity={0.55} strokeWidth={1.25} /></svg>;
}

function RatioTable({ r }: { r: Research }) {
  const f = (k: "pct" | "mult" | "money", v: Num) => (k === "pct" ? pct(v) : k === "mult" ? mult(v, 2) : millions(v));
  const n = r.financials.fiscal_years.length;
  return (
    <Table head={<tr><th>Ratio</th><th className="w-16">Trend</th>{r.financials.fiscal_years.map((y) => <th key={y} className="text-right">FY{y}</th>)}</tr>}>
      {RATIO_GROUPS.map((g) => [
        <tr key={g.title} className="group"><td colSpan={n + 2}>{g.title}</td></tr>,
        ...g.rows.map(([k, l, kind]) => (
          <tr key={k}><td className="text-fg-2">{l}</td><td><MiniTrend values={r.ratios[k] ?? []} /></td>{(r.ratios[k] ?? []).map((v, i) => <td key={i} className="text-right">{f(kind, v)}</td>)}</tr>
        )),
      ])}
    </Table>
  );
}

type Peer = Record<string, Num | string>;
function Competitors({ ticker }: { ticker: string }) {
  const { setTicker } = useWorkspace();
  const { data, error, loading } = useApi<{ target: Peer; peers: Peer[] }>(`/company/${ticker}/peers`);
  if (error) return <div className="p-3"><ErrorState message={error} /></div>;
  if (loading || !data) return <div className="p-3"><Loading /></div>;
  if (!data.peers.length) return <p className="p-3 text-[12px] text-muted">No default peer group for this company. Choose peers on the Comparables page.</p>;
  const n = (k: string) => (p: Peer) => p[k] as number | null;
  const cols: Column<Peer>[] = [
    { key: "ticker", label: "Company", sort: (p) => String(p.ticker), render: (p) => <span><span className="num font-semibold text-fg">{String(p.ticker)}</span> <span className="text-[11.5px] text-muted">{String(p.name)}</span></span> },
    ...([["market_cap", "Mkt cap", millions], ["revenue", "Revenue", millions], ["revenue_growth", "Rev growth", pct], ["gross_margin", "Gross mgn", pct], ["operating_margin", "Op mgn", pct], ["roic", "ROIC", pct], ["debt_to_equity", "D/E", (v: Num) => mult(v, 2)], ["pe", "P/E", mult], ["ev_ebitda", "EV/EBITDA", mult], ["ps", "P/S", mult], ["pb", "P/B", mult]] as [string, string, (v: Num) => string][])
      .map(([k, l, fmt]) => ({ key: k, label: l, align: "right" as const, sort: n(k), render: (p: Peer) => fmt(p[k] as Num) })),
  ];
  return (
    <DataTable rows={[data.target, ...data.peers]} columns={cols} rowKey={(p) => String(p.ticker)} ariaLabel="Competitor comparison"
      rowClass={(p) => (p.ticker === ticker ? "hl" : undefined)} onRowClick={(p) => p.ticker !== ticker && setTicker(String(p.ticker))} />
  );
}

function RangeBar({ low, high, value }: { low: number; high: number; value: number }) {
  const t = Math.min(1, Math.max(0, (value - low) / (high - low || 1)));
  return (
    <div className="w-40" title={`52-week range ${usd(low)} – ${usd(high)}`}>
      <div className="relative h-1 rounded-full bg-panel-3">
        <div className="absolute inset-y-0 left-0 rounded-full bg-line-strong" style={{ width: `${t * 100}%` }} />
        <div className="absolute top-1/2 h-2.5 w-[3px] -translate-y-1/2 rounded-sm bg-fg" style={{ left: `calc(${t * 100}% - 1.5px)` }} />
      </div>
      <div className="num mt-1 flex justify-between text-[10.5px] text-muted"><span>{usd(low, 0)}</span><span className="font-sans text-faint">52W</span><span>{usd(high, 0)}</span></div>
    </div>
  );
}

const TABS: { value: Tab; label: string }[] = [
  { value: "overview", label: "Overview" }, { value: "statements", label: "Financial statements" }, { value: "ratios", label: "Ratio analysis" },
  { value: "peers", label: "Competitors" }, { value: "sources", label: "Sources & periods" },
];

export default function ResearchPage() {
  const { ticker, meta } = useWorkspace();
  const intraday = !!meta?.market?.open;
  const router = useRouter();
  const { data: r, error, loading, reload } = useLiveApi<Research>(`/company/${ticker}`);
  const px = useLiveApi<{ rows: PriceBar[]; source: Source; adjustment: string; splits: { date: string; ratio: number }[] }>(`/prices/${ticker}`);
  const [stmt, setStmt] = useState<Stmt>("income_statement");
  const [tab, setTab] = useState<Tab>("overview");
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (loading || !r) return <div className="space-y-3"><Skeleton className="h-14 w-full" /><Skeleton className="h-28 w-full" /><Loading rows={10} label={`Loading ${ticker}…`} /></div>;
  const { profile: p, quote: q, valuation: v, ratios: rat, financials: f } = r;
  const last = f.fiscal_years.length - 1;
  const fy = `FY${f.fiscal_years[last]}`;

  return (
    <div className="space-y-3">
      {/* Identity bar */}
      <div className="flex flex-wrap items-center gap-x-7 gap-y-3 rounded-md border border-line bg-panel px-4 py-3.5">
        <div className="flex min-w-0 items-center gap-3">
          <CompanyLogo ticker={p.ticker} size={40} className="rounded-md" />
          <div className="min-w-0">
            <div className="flex items-baseline gap-2.5">
              <h1 className="truncate text-[19px] font-semibold leading-none tracking-[-0.02em] text-fg">{p.name}</h1>
              <span className="num shrink-0 rounded-[4px] border border-line bg-panel-2 px-1.5 py-px text-[12px] font-semibold text-fg-2">{p.ticker}</span>
            </div>
            <div className="mt-1.5 flex flex-wrap items-center gap-x-2 text-[12px] text-muted">
              <span>{p.exchange}</span><span className="text-faint">·</span><span>{p.sector}</span>
              {p.industry && <><span className="text-faint">·</span><span>{p.industry}</span></>}
              {p.ipo_date && <><span className="text-faint">·</span><span>IPO {p.ipo_date}</span></>}
            </div>
          </div>
        </div>
        <div>
          <div className="flex items-baseline gap-2.5">
            <span className="num text-[24px] font-semibold leading-none tracking-[-0.02em] text-fg">{usd(q.price)}</span>
            <Delta value={q.change_pct} className="text-[14px] font-medium" />
          </div>
          <div className="mt-1.5 text-[11.5px] text-muted">{q.quote_time && intraday ? "Intraday" : "Last close"} · <span className="num">{q.as_of}</span> · <span className="num">{q.change >= 0 ? "+" : "−"}{usd(Math.abs(q.change))}</span> {intraday ? "today" : "on the day"}</div>
        </div>
        <RangeBar low={q.low_52w} high={q.high_52w} value={q.price} />
        <div className="num grid grid-cols-3 gap-x-4 text-[12px]">
          <span className="font-sans text-muted">1M</span><span className="font-sans text-muted">YTD</span><span className="font-sans text-muted">1Y</span>
          <Delta value={q.return_1m} arrow={false} digits={1} /><Delta value={q.return_ytd} arrow={false} digits={1} /><Delta value={q.return_1y} arrow={false} digits={1} />
        </div>
        <div className="ml-auto flex flex-wrap gap-1.5">
          <Link href="/dcf"><Button variant="outline" size="sm"><Calculator size={13} /> Value with DCF</Button></Link>
          <Link href="/comps"><Button variant="outline" size="sm"><Scale size={13} /> Comparables</Button></Link>
          <Link href="/assistant"><Button variant="outline" size="sm"><Bot size={13} /> Ask AI analyst</Button></Link>
        </div>
      </div>

      <StatGrid className="grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 min-[1800px]:grid-cols-12">
        <Stat label="Market cap" value={millions(v.market_cap)} />
        <Stat label="Enterprise value" value={millions(v.enterprise_value)} sub={v.total_debt - v.cash < 0 ? `net cash ${millions(v.cash - v.total_debt)}` : `net debt ${millions(v.total_debt - v.cash)}`} />
        <Stat label={`Revenue ${fy}`} value={millions(f.income_statement.revenue[last])} sub={`${pct(rat.cagr.revenue)} 4-yr CAGR`} />
        <Stat label={`Net income ${fy}`} value={millions(f.income_statement.net_income[last])} sub={`EPS ${usd(f.income_statement.eps_diluted[last])}`} />
        <Stat label="Free cash flow" value={millions(f.cash_flow.free_cash_flow?.[last])} sub={`${pct(v.fcf_yield)} FCF yield`} />
        <Stat label="ROE · ROIC" value={pct(rat.roe[last])} sub={`ROIC ${pct(rat.roic[last])}`} />
        <Stat label="P/E" value={mult(v.pe)} sub={`earnings yield ${pct(v.earnings_yield)}`} hint="Price / diluted EPS (NM if EPS ≤ 0)" />
        <Stat label="EV/EBITDA" value={mult(v.ev_ebitda)} sub={`EBITDA ${millions(v.ebitda)}`} />
        <Stat label="P/S · EV/Rev" value={mult(v.ps)} sub={`EV/Rev ${mult(v.ev_revenue)}`} />
        <Stat label="P/B" value={mult(v.pb)} />
        <Stat label="Debt / equity" value={mult(rat.debt_to_equity[last], 2)} sub={`interest cover ${mult(rat.interest_coverage[last])}`} />
        <Stat label="Current ratio" value={mult(rat.current_ratio[last], 2)} sub={`quick ${mult(rat.quick_ratio[last], 2)}`} />
      </StatGrid>

      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line">
        <div role="tablist" aria-label="Research sections" className="-mb-px flex overflow-x-auto">
          {TABS.map((t) => (
            <button key={t.value} role="tab" aria-selected={tab === t.value} onClick={() => setTab(t.value)}
              className={clsx("whitespace-nowrap border-b-2 px-3.5 py-2.5 text-[13px] font-medium",
                tab === t.value ? "border-accent text-fg" : "border-transparent text-muted hover:text-fg")}>
              {t.label}
            </button>
          ))}
        </div>
        <SourceTag source={f.source} period={`FY${f.fiscal_years[0]}–${fy} · price ${q.as_of}`} />
      </div>

      {tab === "overview" && (
        <div className="space-y-3">
          <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_340px]">
            <Card title="Price & volume" subtitle={<SourceTag source={px.data?.source} period={px.data?.adjustment} />}>
              {px.error ? <ErrorState message={px.error} onRetry={px.reload} /> : !px.data ? <Loading rows={8} /> : <PriceChart rows={px.data.rows} ticker={ticker} height={250} />}
              {px.data?.splits?.length ? <p className="mt-1 text-[11px] text-faint">Split: {px.data.splits.map((s) => `${s.ratio}-for-1 on ${s.date}`).join(", ")} (history adjusted)</p> : null}
            </Card>
            <Card title="Business profile">
              <p className="text-[12.5px] leading-relaxed text-fg-2">{p.description}</p>
              <dl className="mt-3 grid grid-cols-[110px_1fr] gap-y-1.5 border-t border-line pt-3 text-[12px]">
                <dt className="text-muted">Shares (diluted)</dt><dd className="num text-right">{f.income_statement.shares_diluted[last]?.toFixed(1)}m</dd>
                <dt className="text-muted">Total debt</dt><dd className="num text-right">{millions(v.total_debt)}</dd>
                <dt className="text-muted">Cash</dt><dd className="num text-right">{millions(v.cash)}</dd>
                <dt className="text-muted">Gross margin</dt><dd className="num text-right">{pct(rat.gross_margin[last])}</dd>
                <dt className="text-muted">Operating margin</dt><dd className="num text-right">{pct(rat.operating_margin[last])}</dd>
                <dt className="text-muted">EPS CAGR (4y)</dt><dd className="num text-right">{pct(rat.cagr.eps ?? null)}</dd>
                <dt className="text-muted">Avg volume (3M)</dt><dd className="num text-right">{(q.avg_volume_3m / 1e6).toFixed(2)}m</dd>
                <dt className="text-muted">Default peers</dt><dd className="num text-right">{p.default_peers.join(", ") || "—"}</dd>
              </dl>
              <div className="mt-3 flex flex-wrap gap-1.5 border-t border-line pt-3">
                <Button size="sm" onClick={() => router.push("/dcf")}><Calculator size={13} /> Build DCF</Button>
                <Button size="sm" variant="ghost" onClick={() => setTab("statements")}>View statements</Button>
              </div>
            </Card>
          </div>
          <FinCharts r={r} />
        </div>
      )}

      {tab === "statements" && (
        <Card title="Financial statements" bodyClass="p-0"
          actions={<Segmented ariaLabel="Statement" value={stmt} onChange={setStmt} options={[{ value: "income_statement", label: "Income statement" }, { value: "balance_sheet", label: "Balance sheet" }, { value: "cash_flow", label: "Cash flow" }]} />}>
          <StatementTable r={r} stmt={stmt} />
        </Card>
      )}

      {tab === "ratios" && (
        <Card title="Ratio analysis" subtitle="ROE and ROA use average balances · ROIC = NOPAT / average (debt + equity − cash)" bodyClass="p-0"><RatioTable r={r} /></Card>
      )}

      {tab === "peers" && (
        <Card title="Competitor comparison" subtitle="Latest fiscal year, trailing multiples · click a header to sort, a row to switch company" bodyClass="p-0"
          actions={<Link href="/comps"><Button size="sm" variant="ghost"><Scale size={13} /> Full comps analysis</Button></Link>}>
          <Competitors ticker={ticker} />
        </Card>
      )}

      {tab === "sources" && (
        <Card title="Data sources & reporting periods">
          <dl className="grid max-w-4xl grid-cols-[150px_1fr] gap-y-2 text-[12.5px]">
            <dt className="text-muted">Provider</dt><dd>{f.source.name} {f.source.url && <a className="inline-flex items-center gap-0.5 text-accent hover:underline" href={f.source.url} target="_blank" rel="noreferrer">API <ExternalLink size={11} /></a>}</dd>
            <dt className="text-muted">Type</dt><dd>{f.is_demo ? <span className="text-warn-fg">Demonstration data: synthetic statements for a fictional company</span> : <span className="text-accent">Live, as reported to the SEC</span>}</dd>
            <dt className="text-muted">Reporting periods</dt><dd className="num">Annual · {f.period_ends.join(", ")}</dd>
            <dt className="text-muted">Retrieved</dt><dd className="num">{f.source.retrieved_at ?? "—"}</dd>
            <dt className="text-muted">Price source</dt><dd>{q.source.name}, as of <span className="num">{q.as_of}</span></dd>
            {f.source.note && <><dt className="text-muted">Notes</dt><dd className="text-fg-2">{f.source.note}</dd></>}
            {f.source.filings?.length ? <><dt className="text-muted">Filings</dt><dd className="num text-[11.5px]">{f.source.filings.map((x) => `${x.form} filed ${x.filed} (${x.accession})`).join("; ")}</dd></> : null}
            {f.source.derived?.length ? <><dt className="text-muted">Derived lines</dt><dd className="text-fg-2">{f.source.derived.join("; ")}</dd></> : null}
          </dl>
        </Card>
      )}
    </div>
  );
}
