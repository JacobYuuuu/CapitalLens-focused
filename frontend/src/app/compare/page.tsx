"use client";
/** Company comparison: two to five companies side by side - metrics, five-year history, price performance and
 *  DCF value against price. Metrics come from the same calculation as the screener. */
import clsx from "clsx";
import { Calculator, LineChart as LineIcon, X } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CompanyLogo } from "@/components/CompanyLogo";
import { axisProps, gridProps, SERIES, TipCard, useMounted } from "@/components/charts/common";
import { TickerPicker } from "@/components/TickerPicker";
import { useWorkspace } from "@/components/Workspace";
import { Badge, Card, Delta, ErrorState, Loading, Notice, PageHeader, Segmented, SourceTag } from "@/components/ui";
import type { Num, Source } from "@/lib/api";
import { compact, mult, pct, signedPct, timeAxis, usd } from "@/lib/format";
import { useApi, useLocalStorage } from "@/lib/hooks";

type Row = Record<string, Num | string | boolean | undefined> & { ticker: string; name: string; sector?: string; is_demo: boolean; source?: Source; period_end?: string; fiscal_year: number; as_of: string };
type Hist = { fiscal_years: number[]; period_ends?: string[] } & Record<string, (number | null)[]>;
interface Out {
  companies: Row[]; history: Record<string, Hist>; series: { key: string; label: string }[];
  performance: { period: string; start: string; end: string; rows: Record<string, number | string>[]; total_return: Record<string, number>; benchmark: string | null; truncated_note: string | null };
  skipped: { ticker: string; reason: string }[]; fiscal_year_note: string | null; is_demo: boolean; mixed_data: boolean;
}

type Fmt = "pct" | "mult" | "usd" | "cap" | "num";
// better: which direction is "best in group"; omitted = no ranking (size, beta and price are not better or worse).
const METRICS: { group: string; rows: { key: string; label: string; fmt: Fmt; better?: "high" | "low"; title?: string }[] }[] = [
  { group: "Size & price", rows: [
    { key: "price", label: "Share price", fmt: "usd" }, { key: "market_cap", label: "Market cap", fmt: "cap" },
    { key: "enterprise_value", label: "Enterprise value", fmt: "cap" },
  ] },
  { group: "Valuation", rows: [
    { key: "pe", label: "P/E", fmt: "mult", better: "low" }, { key: "ev_ebitda", label: "EV/EBITDA", fmt: "mult", better: "low" },
    { key: "ps", label: "P/S", fmt: "mult", better: "low" }, { key: "pb", label: "P/B", fmt: "mult", better: "low" },
    { key: "fcf_yield", label: "FCF yield", fmt: "pct", better: "high" }, { key: "dividend_yield", label: "Dividend yield", fmt: "pct", title: "Trailing twelve months of dividends / price" },
  ] },
  { group: "Growth (latest FY)", rows: [
    { key: "revenue_growth", label: "Revenue growth", fmt: "pct", better: "high" }, { key: "eps_growth", label: "EPS growth", fmt: "pct", better: "high" },
  ] },
  { group: "Profitability", rows: [
    { key: "gross_margin", label: "Gross margin", fmt: "pct", better: "high" }, { key: "operating_margin", label: "Operating margin", fmt: "pct", better: "high" },
    { key: "net_margin", label: "Net margin", fmt: "pct", better: "high" }, { key: "roe", label: "ROE", fmt: "pct", better: "high" },
    { key: "roa", label: "ROA", fmt: "pct", better: "high" }, { key: "roic", label: "ROIC", fmt: "pct", better: "high" },
  ] },
  { group: "Balance sheet", rows: [
    { key: "debt_to_equity", label: "Debt / equity", fmt: "num", better: "low" }, { key: "current_ratio", label: "Current ratio", fmt: "num", better: "high" },
  ] },
  { group: "Risk & return", rows: [
    { key: "beta", label: "Beta (2y)", fmt: "num" }, { key: "volatility", label: "Volatility (1y, ann.)", fmt: "pct", better: "low" },
    { key: "return_6m", label: "Return 6M", fmt: "pct", better: "high" }, { key: "return_1y", label: "Return 1Y", fmt: "pct", better: "high" },
  ] },
  { group: "DCF (default model)", rows: [
    { key: "dcf_value", label: "DCF value / share", fmt: "usd" }, { key: "dcf_upside", label: "Upside vs price", fmt: "pct", better: "high" },
  ] },
];
const fmtVal = (v: unknown, f: Fmt) => {
  const x = typeof v === "number" && Number.isFinite(v) ? v : null;
  if (f === "pct") return pct(x, 1);
  if (f === "mult") return mult(x, 1);
  if (f === "usd") return usd(x);
  if (f === "cap") return x === null ? "—" : `$${compact(x * 1e6)}`;
  return x === null ? "—" : x.toFixed(2);
};
const median = (xs: number[]) => { if (!xs.length) return null; const s = [...xs].sort((a, b) => a - b); const m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };

const PERIODS = ["6M", "1Y", "3Y", "5Y"] as const;
const HIST_FMT: Record<string, "pct" | "money"> = { revenue: "money" };

export default function ComparePage() {
  const { ticker, setTicker } = useWorkspace();
  const mounted = useMounted();
  const [saved, setSaved] = useLocalStorage<string[] | null>("cl.compare", null);
  const [period, setPeriod] = useLocalStorage<(typeof PERIODS)[number]>("cl.compare.period", "1Y");
  const [hist, setHist] = useState("operating_margin");
  const [logScale, setLogScale] = useLocalStorage("cl.compare.log", false);
  // First visit: the active company and its first default peers.
  const { data: co } = useApi<{ profile: { default_peers: string[] } }>(saved ? null : `/company/${ticker}`);
  const list = useMemo(() => saved ?? (co ? [ticker, ...co.profile.default_peers.filter((p) => p !== ticker)].slice(0, 4) : null), [saved, co, ticker]);
  const { data, error, loading, reload } = useApi<Out>(list && list.length >= 2 ? `/compare?tickers=${list.join(",")}&period=${period}` : null);

  const add = (t: string) => { const v = t.toUpperCase(); if (!list || list.includes(v) || list.length >= 5) return; setSaved([...list, v]); };
  const remove = (t: string) => list && setSaved(list.filter((x) => x !== t));
  const color = (t: string) => SERIES[Math.max(0, (list ?? []).indexOf(t)) % SERIES.length];

  const perf = data?.performance;
  const perfKeys = data ? [...data.companies.map((c) => c.ticker), ...(perf?.benchmark ? [perf.benchmark] : [])] : [];
  const axis = useMemo(() => timeAxis((perf?.rows ?? []).map((r) => String(r.date))), [perf]);
  const histRows = useMemo(() => {
    if (!data) return [];
    const years = [...new Set(Object.values(data.history).flatMap((h) => h.fiscal_years))].sort();
    return years.map((y) => {
      const row: Record<string, number | null | string> = { year: `FY${y}` };
      for (const [t, h] of Object.entries(data.history)) { const i = h.fiscal_years.indexOf(y); row[t] = i >= 0 ? h[hist]?.[i] ?? null : null; }
      return row;
    });
  }, [data, hist]);
  const histIsMoney = HIST_FMT[hist] === "money";

  const picker = (
    <div className="flex flex-wrap items-center gap-1.5">
      {(list ?? []).map((t) => (
        <span key={t} className="inline-flex h-[28px] items-center gap-1.5 rounded-[5px] border border-line bg-panel pl-1.5 pr-1 text-[12.5px]">
          <span className="h-[3px] w-3 rounded-full" style={{ background: color(t) }} />
          <button className="num font-medium hover:text-accent" onClick={() => setTicker(t)} title={`Make ${t} the active company`}>{t}</button>
          <button aria-label={`Remove ${t}`} onClick={() => remove(t)} disabled={(list?.length ?? 0) <= 2} className="rounded p-0.5 text-faint transition-colors hover:text-neg disabled:opacity-30 disabled:hover:text-faint"><X size={12} /></button>
        </span>
      ))}
      {(list?.length ?? 0) < 5 && <TickerPicker compact onSelect={add} placeholder="Add company" className="w-[170px]" />}
    </div>
  );

  return (
    <>
      <PageHeader title="Company comparison" meta={data && <span className="flex items-center gap-1.5">{data.is_demo && <Badge tone="warn">Demo data</Badge>}{data.mixed_data && <Badge tone="warn" title="Some companies are fictional demo companies and some are real">Demo + live mixed</Badge>}</span>}
        description="Two to five companies side by side. Metrics use the same definitions as the screener; the best value in each ranked row is marked.">
        {picker}
      </PageHeader>

      {!list ? <Loading rows={8} label="Choosing peers…" /> : list.length < 2 ? <Notice>Add at least two companies to compare.</Notice>
        : error ? <ErrorState message={error} onRetry={reload} />
        : !data ? <Loading rows={10} label={`Loading ${list.join(", ")}…`} /> : (
        <div className={clsx("space-y-3 transition-opacity", loading && "opacity-60")}>
          {(data.skipped.length > 0 || data.fiscal_year_note) && (
            <div className="space-y-1.5">
              {data.skipped.length > 0 && <Notice tone="warn">Not compared: {data.skipped.map((s) => `${s.ticker} (${s.reason})`).join("; ")}</Notice>}
              {data.fiscal_year_note && <Notice>{data.fiscal_year_note}</Notice>}
            </div>
          )}

          <div className="grid gap-3 xl:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
            <Card title="Total-return performance" subtitle={`Rebased to 100 on ${perf?.start} · dividends reinvested, split-adjusted`}
              actions={<div className="flex items-center gap-2.5">
                <label className="flex cursor-pointer items-center gap-1 text-[12px] text-fg-2"><input type="checkbox" checked={logScale} onChange={(e) => setLogScale(e.target.checked)} className="accent-[var(--accent)]" /> Log scale</label>
                <Segmented size="sm" ariaLabel="Period" value={period} onChange={setPeriod} options={PERIODS.map((p) => ({ value: p, label: p }))} />
              </div>}>
              <div className="mb-2 flex flex-wrap gap-x-4 gap-y-1">
                {perfKeys.map((t) => (
                  <span key={t} className="flex items-center gap-1.5 text-[12px]">
                    <span className={clsx("h-[3px] w-3.5 rounded-full", t === perf?.benchmark && "opacity-70")} style={{ background: t === perf?.benchmark ? "var(--faint)" : color(t) }} />
                    <span className="num font-medium text-fg-2">{t}</span>{t === perf?.benchmark && <span className="text-muted">benchmark</span>}
                    <Delta value={perf?.total_return[t]} arrow={false} className="text-[11.5px]" />
                  </span>
                ))}
              </div>
              {mounted && perf && (
                <ResponsiveContainer width="100%" height={280}>
                  <LineChart data={perf.rows} margin={{ top: 6, right: 4, bottom: 0, left: 0 }}>
                    <CartesianGrid {...gridProps} />
                    <XAxis dataKey="date" {...axisProps} ticks={axis.ticks} interval="preserveStartEnd" minTickGap={18} tickFormatter={axis.format} />
                    <YAxis {...axisProps} orientation="right" width={44} scale={logScale ? "log" : "auto"} domain={["auto", "auto"]} allowDataOverflow={false} tickFormatter={(v) => Number(v).toFixed(0)} />
                    <ReferenceLine y={100} stroke="var(--border-strong)" />
                    <Tooltip cursor={{ stroke: "var(--faint)", strokeDasharray: "3 3" }} content={({ active, payload, label }) => {
                      if (!active || !payload?.length) return null;
                      return (
                        <TipCard title={String(label)}>
                          {[...payload].sort((a, b) => Number(b.value) - Number(a.value)).map((p) => (
                            <div key={String(p.dataKey)} className="flex items-center justify-between gap-4">
                              <span className="flex items-center gap-1.5 font-sans text-fg-2"><span className="h-2 w-2 rounded-[2px]" style={{ background: p.color }} />{String(p.dataKey)}</span>
                              <span className="num">{Number(p.value).toFixed(1)} <span className="text-muted">({signedPct(Number(p.value) / 100 - 1)})</span></span>
                            </div>
                          ))}
                        </TipCard>
                      );
                    }} />
                    {perfKeys.map((t) => (
                      <Line key={t} dataKey={t} stroke={t === perf.benchmark ? "var(--faint)" : color(t)} strokeDasharray={t === perf.benchmark ? "4 3" : undefined}
                        strokeWidth={t === perf.benchmark ? 1.5 : 1.75} dot={false} activeDot={{ r: 3.5, strokeWidth: 2, stroke: "var(--panel)" }} isAnimationActive={false} />
                    ))}
                  </LineChart>
                </ResponsiveContainer>
              )}
              <div className="mt-1 flex justify-between gap-2 text-[11px] text-faint">
                <span>{perf?.truncated_note ?? (perf?.benchmark ? `Dashed: ${perf.benchmark}` : "No common benchmark: demo and real companies are mixed")}</span>
                <span className="num">{perf?.start} → {perf?.end}</span>
              </div>
            </Card>

            <Card title="Five-year history" subtitle="From each company's annual statements, by fiscal year"
              actions={<select aria-label="History series" value={hist} onChange={(e) => setHist(e.target.value)}
                className="h-[26px] rounded-[4px] border border-line bg-panel-2 px-1.5 text-[12px] outline-none focus:border-accent focus:ring-2 focus:ring-accent/20">
                {data.series.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
              </select>}>
              {mounted && (
                <ResponsiveContainer width="100%" height={300}>
                  <LineChart data={histRows} margin={{ top: 10, right: 6, bottom: 0, left: 18 }}>
                    <CartesianGrid {...gridProps} />
                    <XAxis dataKey="year" {...axisProps} interval={0} padding={{ left: 12, right: 12 }} />
                    <YAxis {...axisProps} orientation="right" width={52} tickFormatter={(v) => (histIsMoney ? `$${compact(Number(v) * 1e6)}` : `${(Number(v) * 100).toFixed(0)}%`)} />
                    {!histIsMoney && <ReferenceLine y={0} stroke="var(--border-strong)" />}
                    <Tooltip cursor={{ stroke: "var(--faint)", strokeDasharray: "3 3" }} content={({ active, payload, label }) => {
                      if (!active || !payload?.length) return null;
                      return (
                        <TipCard title={`${label} · ${data.series.find((s) => s.key === hist)?.label}`}>
                          {[...payload].sort((a, b) => Number(b.value) - Number(a.value)).map((p) => (
                            <div key={String(p.dataKey)} className="flex items-center justify-between gap-4">
                              <span className="flex items-center gap-1.5 font-sans text-fg-2"><span className="h-2 w-2 rounded-[2px]" style={{ background: p.color }} />{String(p.dataKey)}</span>
                              <span className="num">{histIsMoney ? `$${compact(Number(p.value) * 1e6)}` : pct(Number(p.value), 1)}</span>
                            </div>
                          ))}
                        </TipCard>
                      );
                    }} />
                    {data.companies.map((c) => (
                      <Line key={c.ticker} dataKey={c.ticker} stroke={color(c.ticker)} strokeWidth={1.75} connectNulls={false}
                        dot={{ r: 2.5, strokeWidth: 0, fill: color(c.ticker) }} activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--panel)" }} isAnimationActive={false} />
                    ))}
                  </LineChart>
                </ResponsiveContainer>
              )}
              <p className="mt-1 text-[11px] text-faint">Gaps mean the figure is not available for that year (e.g. growth in the first year), not zero.</p>
            </Card>
          </div>

          <Card title="Side-by-side metrics" subtitle="Latest fiscal year for fundamentals; prices as of the date under each ticker" bodyClass="p-0">
            <div className="overflow-x-auto">
              <table className="tbl dense min-w-[640px]">
                <thead>
                  <tr>
                    <th className="w-[190px] text-left">Metric</th>
                    {data.companies.map((c) => (
                      <th key={c.ticker} className="text-right align-bottom">
                        <div className="flex items-center justify-end gap-1.5">
                          <CompanyLogo ticker={c.ticker} size={16} />
                          <span className="num">{c.ticker}</span>
                          <span className="h-[3px] w-3 rounded-full" style={{ background: color(c.ticker) }} />
                        </div>
                        <div className="truncate text-[10.5px] font-normal normal-case tracking-normal text-muted" title={c.name}>{c.name}</div>
                        <div className="num text-[10.5px] font-normal normal-case tracking-normal text-faint">FY{c.fiscal_year} · {c.as_of}</div>
                      </th>
                    ))}
                    <th className="text-right text-muted">Median</th>
                  </tr>
                </thead>
                <tbody>
                  {METRICS.map((g) => (
                    <MetricGroup key={g.group} group={g} companies={data.companies} />
                  ))}
                  <tr className="sep">
                    <td className="text-muted">Open</td>
                    {data.companies.map((c) => (
                      <td key={c.ticker} className="text-right">
                        <span className="inline-flex gap-2 text-[11.5px]">
                          <Link href="/research" onClick={() => setTicker(c.ticker)} className="inline-flex items-center gap-0.5 text-fg-2 hover:text-accent"><LineIcon size={11} /> Research</Link>
                          <Link href="/dcf" onClick={() => setTicker(c.ticker)} className="inline-flex items-center gap-0.5 text-fg-2 hover:text-accent"><Calculator size={11} /> DCF</Link>
                        </span>
                      </td>
                    ))}
                    <td />
                  </tr>
                </tbody>
              </table>
            </div>
          </Card>

          <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted">
            {data.companies.map((c) => c.source && <span key={c.ticker}><span className="num font-medium text-fg-2">{c.ticker}</span> <SourceTag source={c.source} period={`FY${c.fiscal_year}`} /></span>)}
          </div>
          <p className="text-[11px] text-faint">
            DCF value uses each company&apos;s default assumptions, not a model you edited. Forward P/E is not shown: it needs analyst estimates, which are not available from a free, redistributable source.
            &ldquo;NM&rdquo; = not meaningful (negative or zero denominator); &ldquo;—&rdquo; = not available.
          </p>
        </div>
      )}
    </>
  );
}

function MetricGroup({ group, companies }: { group: (typeof METRICS)[number]; companies: Row[] }) {
  return (
    <>
      <tr className="sub"><td colSpan={companies.length + 2} className="pt-2.5 text-[11px] font-semibold uppercase tracking-wide text-muted">{group.group}</td></tr>
      {group.rows.map((m) => {
        const vals = companies.map((c) => (typeof c[m.key] === "number" && Number.isFinite(c[m.key] as number) ? (c[m.key] as number) : null));
        // Multiples with non-positive values are not meaningful, so they never win "lowest".
        const rankable = vals.map((v) => (v === null || (m.fmt === "mult" && v <= 0) ? null : v));
        const present = rankable.filter((v): v is number => v !== null);
        const best = m.better && present.length >= 2 ? (m.better === "high" ? Math.max(...present) : Math.min(...present)) : null;
        const med = median(present.length ? present : vals.filter((v): v is number => v !== null));
        return (
          <tr key={m.key}>
            <td title={m.title}>{m.label}{m.better && <span className="ml-1 text-[10px] text-faint" title={m.better === "high" ? "Higher is better" : "Lower is better"}>{m.better === "high" ? "↑" : "↓"}</span>}</td>
            {vals.map((v, i) => {
              const isBest = best !== null && rankable[i] === best;
              return (
                <td key={companies[i].ticker} className={clsx("num text-right", isBest && "font-semibold text-accent")} title={isBest ? "Best in this group" : undefined}>
                  {m.key === "dcf_upside" ? <span className={clsx(v !== null && (v >= 0 ? "text-pos" : "text-neg"), isBest && "font-semibold")}>{signedPct(v, 1)}</span> : fmtVal(v, m.fmt)}
                  {isBest && <span className="sr-only"> (best)</span>}
                </td>
              );
            })}
            <td className="num text-right text-muted">{m.key === "dcf_upside" ? signedPct(med, 1) : fmtVal(med, m.fmt)}</td>
          </tr>
        );
      })}
    </>
  );
}
