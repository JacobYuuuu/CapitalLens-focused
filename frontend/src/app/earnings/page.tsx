"use client";
import clsx from "clsx";
import { ExternalLink } from "lucide-react";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { axisProps, gridProps, niceTicks, SERIES, TipCard, useMounted } from "@/components/charts/common";
import { useWorkspace } from "@/components/Workspace";
import { Badge, Card, DataTable, ErrorState, Loading, PageHeader, Segmented, SourceTag, Stat, StatGrid, type Column } from "@/components/ui";
import { annualize, SESSION_LABEL, SESSION_SHORT, type AnnualRow, type CalendarOut, type EarningsOut, type EarningsQuarter } from "@/lib/earnings";
import { millions, pct, signedPct, tone, usd } from "@/lib/format";
import { useApi } from "@/lib/hooks";

export default function EarningsPage() {
  const { ticker } = useWorkspace();
  const { data, error, reload } = useApi<EarningsOut>(`/earnings/${encodeURIComponent(ticker)}`);
  const title = <>Earnings <span className="num text-muted">·</span> <span className="num">{ticker}</span></>;
  return (
    <div className="space-y-3">
      <PageHeader title={title} description={data ? `${data.name} · quarterly results as reported, release-day price reactions and SEC filings` : undefined}
        meta={data ? (data.is_demo ? <Badge tone="warn">DEMO DATA</Badge> : <Badge tone="accent">SEC EDGAR</Badge>) : undefined} />
      <div className="grid gap-3 2xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="min-w-0 space-y-3">
          {error ? <ErrorState message={error} onRetry={reload} /> : !data ? <Loading rows={10} label={`Loading ${ticker} filings…`} /> : <Company d={data} />}
        </div>
        <div className="grid content-start gap-3 md:grid-cols-2 2xl:grid-cols-1">
          <Calendar />
          {data && <Notes d={data} />}
        </div>
      </div>
    </div>
  );
}

function Company({ d }: { d: EarningsOut }) {
  const mounted = useMounted();
  const [view, setView] = useState<"quarterly" | "annual">("quarterly");
  const q = d.quarters;
  const last = q[q.length - 1];
  const chart = q.slice(-12).map((r) => ({ ...r, ret: r.reaction?.ret_1d ?? null }));
  const sue = last.eps_surprise?.sue ?? null;
  const n = d.next;

  return (
    <>
      <div className="text-[12px] text-muted"><SourceTag source={d.source} /></div>
      <StatGrid className="grid-cols-2 sm:grid-cols-3 2xl:grid-cols-6">
        <Stat size="lg" label="Latest quarter" value={last.label} sub={last.release ? `released ${last.release.date}` : `period ended ${last.period_end}`} />
        <Stat size="lg" label="Revenue" value={millions(last.revenue)} sub={last.revenue_yoy !== null ? `${signedPct(last.revenue_yoy)} YoY` : "YoY n/a"} />
        <Stat size="lg" label="Diluted EPS" value={last.eps_diluted !== null ? usd(last.eps_diluted) : "—"} sub={last.eps_yoy !== null ? `${signedPct(last.eps_yoy)} YoY` : "YoY n/a"}
          hint={last.derived.includes("eps_diluted") ? "Derived: fiscal year less nine months (approximate for EPS)." : undefined} />
        <Stat size="lg" label="EPS surprise (model)" value={sue !== null ? `${sue >= 0 ? "+" : ""}${sue.toFixed(2)}σ` : "—"} tone={sue !== null ? tone(sue) : undefined}
          sub="vs seasonal random walk" hint="Standardized unexpected earnings against a seasonal random walk with drift. Not versus analyst consensus." />
        <Stat size="lg" label="Price reaction" value={last.reaction ? signedPct(last.reaction.ret_1d) : "—"} tone={last.reaction ? tone(last.reaction.ret_1d) : undefined}
          sub={last.reaction?.excess_1d !== null && last.reaction ? `${signedPct(last.reaction.excess_1d)} vs ${d.benchmark}` : "1-day"} />
        <Stat size="lg" label="Next report" value={n?.date ?? "—"} sub={n?.date ? `projected · Q${n.fiscal_quarter} FY${n.fiscal_year}` : "no basis to project"} hint={n?.basis} />
      </StatGrid>

      <div className="grid gap-3 xl:grid-cols-3">
        <MiniBars title="Quarterly revenue" sub="Last 12 quarters, USD" data={chart} k="revenue" fmt={(v) => millions(v)} color={SERIES[0]} growth="revenue_yoy" mounted={mounted} />
        <MiniBars title="Diluted EPS" sub="Last 12 quarters" data={chart} k="eps_diluted" fmt={(v) => usd(v)} color={SERIES[1]} growth="eps_yoy" mounted={mounted} />
        <Card title="Release-day reaction" subtitle={`1-day total return on the first session after each release`} bodyClass="p-3">
          <div className="h-[180px]">
            {mounted && (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chart} margin={{ top: 6, right: 6, bottom: 0, left: 0 }}>
                  <CartesianGrid {...gridProps} />
                  <XAxis {...axisProps} dataKey="label" interval={2} tickFormatter={(l: string) => l.replace(" FY", " '").replace(/'(\d{2})(\d{2})/, "'$2")} />
                  <YAxis {...axisProps} width={44} tickFormatter={(v) => pct(Number(v), 0)} />
                  <ReferenceLine y={0} stroke="var(--border-strong)" />
                  <Tooltip cursor={{ fill: "var(--row-hover)" }} content={({ active, payload }) => {
                    if (!active || !payload?.length) return null;
                    const r = payload[0].payload as EarningsQuarter;
                    return (
                      <TipCard title={`${r.label} · ${r.release ? `${r.release.date} ${SESSION_LABEL[r.release.session].toLowerCase()}` : "no release found"}`}>
                        {r.reaction ? <>
                          <Row l="1-day" v={signedPct(r.reaction.ret_1d)} />
                          <Row l={`vs ${d.benchmark}`} v={signedPct(r.reaction.excess_1d)} />
                          <Row l="3-day excess" v={signedPct(r.reaction.excess_3d)} />
                        </> : <div className="text-muted">No price data</div>}
                        <Row l="EPS surprise" v={r.eps_surprise?.sue !== null && r.eps_surprise ? `${r.eps_surprise.sue!.toFixed(2)}σ` : "—"} />
                      </TipCard>
                    );
                  }} />
                  <Bar dataKey="ret" isAnimationActive={false}>{chart.map((r) => <Cell key={r.period_end} fill={(r.ret ?? 0) >= 0 ? "var(--pos)" : "var(--neg)"} />)}</Bar>
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
          <div className="mt-1 text-[11px] text-muted">
            Average absolute move {pct(d.summary.avg_abs_move_1d)} · {d.summary.positive_reactions} of {d.summary.reactions} positive · {d.summary.beats_model} of {d.summary.with_model} above model
          </div>
        </Card>
      </div>

      <Card title="Results history" subtitle={view === "quarterly" ? "As first reported. ‡ = derived (fiscal year less nine months). Consensus estimates are not available from a free licensed source." : "Fiscal years with four reported quarters, summed"}
        actions={<Segmented ariaLabel="Period" value={view} onChange={setView} options={[{ value: "quarterly", label: "Quarterly" }, { value: "annual", label: "Annual" }]} />} bodyClass="p-0">
        {view === "quarterly" ? <QuarterTable d={d} /> : <AnnualTable rows={annualize(q)} />}
      </Card>

      {d.filings.length > 0 && (
        <Card title="SEC filings" subtitle="Annual and quarterly reports and results releases (8-K Item 2.02)" bodyClass="p-0">
          <div className="max-h-[320px] overflow-y-auto">
            <table className="tbl dense">
              <thead><tr><th>Form</th><th>Filed</th><th>Period</th><th>Document</th><th /></tr></thead>
              <tbody>
                {d.filings.map((f) => (
                  <tr key={f.accession}>
                    <td className="num font-medium">{f.form}</td><td className="num">{f.filed}</td><td className="num text-muted">{f.period ?? "—"}</td>
                    <td className="text-fg-2">{f.form === "8-K" ? "Results of operations (press release in Exhibit 99.1)" : f.form === "10-K" ? "Annual report" : "Quarterly report"}</td>
                    <td className="text-right"><a href={f.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-[11.5px] text-accent hover:underline">EDGAR<ExternalLink size={11} /></a></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </>
  );
}

function Row({ l, v }: { l: string; v: string }) {
  return <div className="flex justify-between gap-4"><span className="font-sans text-muted">{l}</span><span>{v}</span></div>;
}

function MiniBars({ title, sub, data, k, fmt, color, growth, mounted }: {
  title: string; sub: string; data: EarningsQuarter[]; k: "revenue" | "eps_diluted"; fmt: (v: number) => string; color: string; growth: "revenue_yoy" | "eps_yoy"; mounted: boolean;
}) {
  const ticks = niceTicks(data.map((r) => r[k]).filter((v): v is number => v !== null), 4);
  return (
    <Card title={title} subtitle={sub} bodyClass="p-3">
      <div className="h-[180px]">
        {mounted && (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 6, right: 6, bottom: 0, left: 0 }}>
              <CartesianGrid {...gridProps} />
              <XAxis {...axisProps} dataKey="label" interval={2} tickFormatter={(l: string) => l.replace(" FY", " '").replace(/'(\d{2})(\d{2})/, "'$2")} />
              <YAxis {...axisProps} width={52} ticks={ticks} domain={[ticks[0], ticks[ticks.length - 1]]} tickFormatter={(v) => (Number(v) === 0 ? "0" : fmt(Number(v)))} />
              <ReferenceLine y={0} stroke="var(--border-strong)" />
              <Tooltip cursor={{ fill: "var(--row-hover)" }} content={({ active, payload }) => {
                if (!active || !payload?.length) return null;
                const r = payload[0].payload as EarningsQuarter;
                return (
                  <TipCard title={`${r.label} · ended ${r.period_end}`}>
                    <Row l={title} v={r[k] !== null ? fmt(r[k] as number) : "—"} />
                    <Row l="YoY" v={signedPct(r[growth])} />
                    {r.derived.includes(k) && <div className="mt-1 font-sans text-[11px] text-muted">Derived from the 10-K less nine months</div>}
                  </TipCard>
                );
              }} />
              <Bar dataKey={k} fill={color} isAnimationActive={false} radius={[2, 2, 0, 0]}>
                {data.map((r) => <Cell key={r.period_end} fillOpacity={r.derived.includes(k) ? 0.6 : 1} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        )}
      </div>
    </Card>
  );
}

function QuarterTable({ d }: { d: EarningsOut }) {
  const dag = (r: EarningsQuarter, k: string) => (r.derived.includes(k) ? <span className="ml-0.5 text-muted" title="Derived: fiscal year less nine months">‡</span> : null);
  const cols: Column<EarningsQuarter>[] = [
    { key: "q", label: "Quarter", sort: (r) => r.period_end, render: (r) => <span className="font-medium">{r.label}</span> },
    { key: "end", label: "Period end", sort: (r) => r.period_end, render: (r) => <span className="num text-fg-2">{r.period_end}</span> },
    { key: "rel", label: "Released", sort: (r) => r.release?.date ?? null, title: "EDGAR acceptance time of the Item 2.02 8-K. BMO = before market open, AMC = after market close.",
      render: (r) => r.release ? <span className="num">{r.release.url ? <a className="hover:text-accent hover:underline" href={r.release.url} target="_blank" rel="noreferrer">{r.release.date}</a> : r.release.date}<span className="ml-1 text-[10.5px] text-muted">{SESSION_SHORT[r.release.session]}</span></span> : <span className="text-muted">—</span> },
    { key: "rev", label: "Revenue", align: "right", sort: (r) => r.revenue, render: (r) => <span className="num">{millions(r.revenue)}{dag(r, "revenue")}</span> },
    { key: "revg", label: "YoY", align: "right", sort: (r) => r.revenue_yoy, render: (r) => <span className={clsx("num", tone(r.revenue_yoy))}>{signedPct(r.revenue_yoy)}</span> },
    { key: "eps", label: "EPS", align: "right", sort: (r) => r.eps_diluted, render: (r) => <span className="num">{r.eps_diluted !== null ? usd(r.eps_diluted) : "—"}{dag(r, "eps_diluted")}</span> },
    { key: "epsg", label: "YoY", align: "right", sort: (r) => r.eps_yoy, render: (r) => <span className={clsx("num", tone(r.eps_yoy))}>{signedPct(r.eps_yoy)}</span> },
    { key: "om", label: "Op. margin", align: "right", sort: (r) => r.operating_margin, render: (r) => <span className="num">{pct(r.operating_margin)}</span> },
    { key: "est", label: "Consensus", align: "right", title: "Analyst consensus estimates are licensed data with no free source, so they are not shown.", render: () => <span className="text-faint">n/a</span> },
    { key: "sue", label: "Model surprise", align: "right", sort: (r) => r.eps_surprise?.sue ?? null, title: "EPS standardized unexpected earnings vs a seasonal random walk with drift (σ units). Needs four earlier year-over-year changes.",
      render: (r) => r.eps_surprise?.sue != null ? <span className={clsx("num", tone(r.eps_surprise.sue))}>{r.eps_surprise.sue >= 0 ? "+" : ""}{r.eps_surprise.sue.toFixed(2)}σ</span> : <span className="text-faint">—</span> },
    { key: "r1", label: "1-day", align: "right", sort: (r) => r.reaction?.ret_1d ?? null, render: (r) => <span className={clsx("num", tone(r.reaction?.ret_1d))}>{signedPct(r.reaction?.ret_1d)}</span> },
    { key: "x1", label: `vs ${d.benchmark ?? "index"}`, align: "right", sort: (r) => r.reaction?.excess_1d ?? null, render: (r) => <span className={clsx("num", tone(r.reaction?.excess_1d))}>{signedPct(r.reaction?.excess_1d)}</span> },
    { key: "doc", label: "Filing", render: (r) => r.filing_url ? <a href={r.filing_url} target="_blank" rel="noreferrer" className="num inline-flex items-center gap-0.5 text-[11.5px] text-accent hover:underline">{r.form}<ExternalLink size={10} /></a> : <span className="num text-muted">{r.form ?? "—"}</span> },
  ];
  return <DataTable dense rows={[...d.quarters].reverse()} columns={cols} rowKey={(r) => r.period_end} ariaLabel="Quarterly results" />;
}

function AnnualTable({ rows }: { rows: AnnualRow[] }) {
  if (!rows.length) return <div className="p-4 text-[12.5px] text-muted">No fiscal year has all four quarters in the reported data.</div>;
  const cols: Column<AnnualRow>[] = [
    { key: "fy", label: "Fiscal year", sort: (r) => r.fiscal_year, render: (r) => <span className="num font-medium">FY{r.fiscal_year}</span> },
    { key: "rev", label: "Revenue", align: "right", sort: (r) => r.revenue, render: (r) => <span className="num">{millions(r.revenue)}</span> },
    { key: "rg", label: "Growth", align: "right", sort: (r) => r.revenue_growth, render: (r) => <span className={clsx("num", tone(r.revenue_growth))}>{signedPct(r.revenue_growth)}</span> },
    { key: "oi", label: "Operating income", align: "right", sort: (r) => r.operating_income, render: (r) => <span className="num">{millions(r.operating_income)}</span> },
    { key: "om", label: "Op. margin", align: "right", sort: (r) => r.operating_margin, render: (r) => <span className="num">{pct(r.operating_margin)}</span> },
    { key: "ni", label: "Net income", align: "right", sort: (r) => r.net_income, render: (r) => <span className="num">{millions(r.net_income)}</span> },
    { key: "ng", label: "Growth", align: "right", sort: (r) => r.net_income_growth, render: (r) => <span className={clsx("num", tone(r.net_income_growth))}>{signedPct(r.net_income_growth)}</span> },
    { key: "nm", label: "Net margin", align: "right", sort: (r) => r.net_margin, render: (r) => <span className="num">{pct(r.net_margin)}</span> },
  ];
  return <DataTable dense rows={[...rows].reverse()} columns={cols} rowKey={(r) => String(r.fiscal_year)} ariaLabel="Annual results" />;
}

function Calendar() {
  const { data, error } = useApi<CalendarOut>("/earnings/calendar");
  const { setTicker, ticker } = useWorkspace();
  return (
    <Card title="Earnings calendar" subtitle="Projected next releases for the coverage universe" bodyClass="p-0">
      {error ? <div className="p-3 text-[12px] text-neg">{error}</div> : !data ? <div className="p-3"><Loading rows={5} /></div> : (
        <>
          <table className="tbl dense">
            <thead><tr><th>Company</th><th>Next (projected)</th><th className="text-right">Last move</th></tr></thead>
            <tbody>
              {data.rows.map((r) => (
                <tr key={r.ticker} onClick={() => setTicker(r.ticker)} className={clsx("cursor-pointer", r.ticker === ticker && "bg-accent-soft/60")}>
                  <td><span className="num font-medium">{r.ticker}</span><span className="ml-1.5 text-[11px] text-muted">{r.last_label}</span></td>
                  <td className="num">{r.next?.date ?? "—"}<span className="ml-1 text-[10.5px] text-muted">{r.next?.session ? SESSION_SHORT[r.next.session] : ""}</span></td>
                  <td className={clsx("num text-right", tone(r.last_reaction))}>{signedPct(r.last_reaction)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="border-t border-line px-3 py-2 text-[11px] leading-snug text-muted">{data.note}{data.skipped.length > 0 && ` Skipped: ${data.skipped.map((s) => s.ticker).join(", ")}.`}</p>
        </>
      )}
    </Card>
  );
}

function Notes({ d }: { d: EarningsOut }) {
  const labels: Record<string, string> = { reported: "Reported results", estimates: "Analyst estimates", guidance: "Company guidance", transcripts: "Call transcripts", dates: "Dates" };
  return (
    <Card title="What this page shows" bodyClass="space-y-2 p-3.5">
      {Object.entries(d.notes).map(([k, v]) => (
        <div key={k}><div className="t-label mb-0.5">{labels[k] ?? k}</div><p className="text-[12px] leading-relaxed text-fg-2">{v}</p></div>
      ))}
    </Card>
  );
}
