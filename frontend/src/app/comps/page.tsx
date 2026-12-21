"use client";
import clsx from "clsx";
import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, LabelList, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { axisProps, gridProps, LegendDot, textTick, TipCard, tooltipStyle, useMounted } from "@/components/charts/common";
import { CompanyLogo } from "@/components/CompanyLogo";
import { Badge, Card, DataTable, Delta, ErrorState, Formula, Loading, Notice, PageHeader, Segmented, Stat, StatGrid, Table, type Column } from "@/components/ui";
import { TickerPicker } from "@/components/TickerPicker";
import { useWorkspace } from "@/components/Workspace";
import type { Num } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { millions, mult, pct, usd } from "@/lib/format";

type Co = Record<string, Num> & { ticker: string; name: string };
interface Stats { median: Num; mean: Num; p25: Num; p75: Num; min: Num; max: Num; n: number }
interface Implied { multiple: string; label: string; kind: string; target_multiple: Num; peer_median: Num; peer_mean: Num; implied_price_median: Num; implied_price_mean: Num; implied_price_low: Num; implied_price_high: Num; excluded_peers: string[]; formula?: string }
interface CompsOut { target: Co; peers: Co[]; multiple_stats: Record<string, Stats>; operating_stats: Record<string, Stats>; implied_prices: Implied[]; blended_implied_price: Num; blended_upside: Num; is_demo: boolean; skipped?: { ticker: string; reason: string }[] }

const MULTS: [string, string][] = [["pe", "P/E"], ["ev_ebitda", "EV/EBITDA"], ["ev_revenue", "EV/Revenue"], ["ps", "P/S"], ["pb", "P/B"]];
const SHORT: Record<string, string> = { ev_revenue: "EV/Rev", revenue_growth: "Rev growth", gross_margin: "Gross mgn", ebitda_margin: "EBITDA mgn", net_margin: "Net mgn" };
const OPS: [string, string][] = [["revenue_growth", "Revenue growth"], ["gross_margin", "Gross margin"], ["ebitda_margin", "EBITDA margin"], ["net_margin", "Net margin"], ["roe", "ROE"], ["roic", "ROIC"]];

function FootballField({ out }: { out: CompsOut }) {
  const mounted = useMounted();
  const rows = out.implied_prices.filter((r) => r.implied_price_low !== null && r.implied_price_high !== null)
    .map((r) => ({ label: r.label, low: r.implied_price_low as number, span: (r.implied_price_high as number) - (r.implied_price_low as number), median: r.implied_price_median, high: r.implied_price_high }));
  if (!rows.length) return <p className="text-sm text-muted">Not enough valid peer multiples to build a range.</p>;
  const price = out.target.price as number;
  const max = Math.max(price, ...rows.map((r) => (r.high as number))) * 1.1;
  return mounted ? (
    <>
      <ResponsiveContainer width="100%" height={60 + rows.length * 38}>
        <BarChart data={rows} layout="vertical" margin={{ left: 10, right: 70 }}>
          <CartesianGrid {...gridProps} horizontal={false} vertical />
          <XAxis type="number" domain={[0, max]} {...axisProps} tickFormatter={(v) => `$${Number(v).toFixed(0)}`} />
          <YAxis type="category" dataKey="label" {...axisProps} width={80} tick={textTick} />
          <Tooltip {...tooltipStyle} cursor={{ fill: "var(--panel-2)" }} content={({ active, payload }) => {
            const p = payload?.[0]?.payload as (typeof rows)[number] | undefined;
            if (!active || !p) return null;
            return <TipCard title={p.label}><div>25th–75th: {usd(p.low)} – {usd(p.high)}</div><div>Median: {usd(p.median)}</div></TipCard>;
          }} />
          <Bar dataKey="low" stackId="a" fill="transparent" isAnimationActive={false} />
          <Bar dataKey="span" stackId="a" fill="var(--s2)" radius={2} barSize={16} isAnimationActive={false}>
            <LabelList dataKey="high" position="right" formatter={(v: unknown) => usd(Number(v), 0)} fill="var(--muted)" fontSize={11} />
          </Bar>
          <ReferenceLine x={price} stroke="var(--s3)" strokeWidth={2} strokeDasharray="4 3" label={{ value: `price ${usd(price, 0)}`, fill: "var(--fg)", fontSize: 11, position: "top" }} />
          {out.blended_implied_price !== null && <ReferenceLine x={out.blended_implied_price} stroke="var(--s1)" strokeWidth={2} label={{ value: "blended", fill: "var(--fg)", fontSize: 11, position: "insideBottomRight" }} />}
        </BarChart>
      </ResponsiveContainer>
      <div className="flex flex-wrap gap-x-4 gap-y-1"><LegendDot color="var(--s2)" label="Implied price, peer 25th–75th pct. multiple" /><LegendDot line color="var(--s3)" label="Current price" /><LegendDot line color="var(--s1)" label="Blended (median of medians)" /></div>
    </>
  ) : null;
}

function MetricBars({ out, keys, title, subtitle, fmt }: { out: CompsOut; keys: [string, string][]; title: string; subtitle: string; fmt: (v: Num) => string }) {
  const mounted = useMounted();
  const [k, setK] = useState(keys[0][0]);
  const stats = out.multiple_stats[k] ?? out.operating_stats[k];
  const isMult = k in out.multiple_stats;
  // Same rule as the peer statistics: negative or >100x multiples are not meaningful (NM).
  const rows = [out.target, ...out.peers].map((c) => {
    const raw = c[k];
    const nm = raw === null || (isMult && (raw <= 0 || raw > 100));
    return { t: nm ? `${c.ticker} (NM)` : c.ticker, v: nm ? null : raw, isTgt: c.ticker === out.target.ticker };
  });
  return (
    <Card title={title} subtitle={subtitle} actions={<Segmented ariaLabel="Metric" value={k} onChange={setK} options={keys.map(([v, l]) => ({ value: v, label: l }))} />}>
      {mounted && (
        <ResponsiveContainer width="100%" height={230}>
          <BarChart data={rows.map((r) => ({ ...r, v: r.v ?? 0, nm: r.v === null, lbl: r.v === null ? "NM" : fmt(r.v) }))} margin={{ top: 18 }}>
            <CartesianGrid {...gridProps} /><XAxis dataKey="t" {...axisProps} /><YAxis {...axisProps} width={48} tickFormatter={(v) => fmt(Number(v))} />
            <Tooltip {...tooltipStyle} cursor={{ fill: "var(--panel-2)" }} formatter={(v, _n, p) => [p?.payload?.nm ? "NM" : fmt(Number(v)), keys.find((x) => x[0] === k)?.[1] ?? k]} />
            {stats?.median !== null && stats?.median !== undefined && <ReferenceLine y={stats.median} stroke="var(--muted)" strokeDasharray="4 3" />}
            <Bar dataKey="v" radius={[2, 2, 0, 0]} barSize={28} isAnimationActive={false}>
              {rows.map((r) => <Cell key={r.t} fill={r.isTgt ? "var(--s1)" : "var(--s2)"} />)}
              <LabelList dataKey="lbl" position="top" fill="var(--fg)" fontSize={10} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      )}
      <div className="flex flex-wrap gap-x-4 gap-y-1"><LegendDot color="var(--s1)" label={`${out.target.ticker} (target)`} /><LegendDot color="var(--s2)" label="Peers" />{stats?.median != null && <span className="flex items-center gap-1.5 text-[11.5px] text-fg-2"><span className="inline-block w-4 border-t-2 border-dashed border-muted" /> Peer median <span className="num">{fmt(stats.median)}</span></span>}</div>
    </Card>
  );
}

export default function CompsPage() {
  const { ticker, meta } = useWorkspace();
  const prof = useApi<{ profile: { ticker: string; default_peers: string[]; name: string } }>(`/company/${ticker}`);
  // The user's peer selection applies to the ticker it was made for; otherwise use the default peer set.
  const [sel, setSel] = useState<{ ticker: string; peers: string[] } | null>(null);
  const defaults = prof.data?.profile.ticker === ticker ? prof.data.profile.default_peers : null;
  const peers = sel?.ticker === ticker ? sel.peers : defaults;
  const setPeers = (f: (p: string[] | null) => string[]) => setSel({ ticker, peers: f(peers) });
  const path = peers === null ? null : `/company/${ticker}/peers?peers=${peers.join(",")}`;
  const { data: out, error, loading } = useApi<CompsOut>(peers && peers.length ? path : null);
  // Share the peer selection with the thesis builder (session-scoped, per ticker), as the DCF page does.
  useEffect(() => { if (peers) sessionStorage.setItem(`cl.comps.${ticker}`, JSON.stringify(peers)); }, [peers, ticker]);
  const universe = useMemo(() => (meta?.universe ?? []).filter((u) => u.ticker !== ticker), [meta, ticker]);
  const toggle = (t: string) => setPeers((p) => (p ?? []).includes(t) ? (p ?? []).filter((x) => x !== t) : [...(p ?? []), t]);

  const all = out ? [out.target, ...out.peers] : [];
  const nmCls = (c: Co, k: string) => (c.ticker !== ticker && (c[k] === null || (c[k] as number) <= 0 || (c[k] as number) > 100) ? "text-faint" : undefined);
  const cols: Column<Co>[] = [
    { key: "t", label: "Company", sort: (c) => c.ticker, render: (c) => <span className="flex items-center gap-2"><CompanyLogo ticker={c.ticker} size={18} /><span className="min-w-0"><span className="num block font-semibold leading-tight text-fg">{c.ticker}</span><span className="block max-w-[130px] truncate text-[11px] font-normal leading-tight text-muted">{c.name}</span></span></span> },
    { key: "market_cap", label: "Mkt cap", align: "right", sort: (c) => c.market_cap, render: (c) => millions(c.market_cap) },
    { key: "enterprise_value", label: "EV", align: "right", sort: (c) => c.enterprise_value, render: (c) => millions(c.enterprise_value) },
    ...MULTS.map(([k, l]) => ({ key: k, label: SHORT[k] ?? l, align: "right" as const, sort: (c: Co) => c[k], render: (c: Co) => <span className={nmCls(c, k)}>{mult(c[k])}</span> })),
    ...OPS.map(([k, l]) => ({ key: k, label: SHORT[k] ?? l, title: l, align: "right" as const, sort: (c: Co) => c[k], render: (c: Co) => pct(c[k]) })),
  ];

  return (
    <>
      <PageHeader title={<>Comparable companies <span className="num text-muted">·</span> <span className="num">{ticker}</span></>}
        description="Relative valuation from trailing multiples. Peer statistics exclude negative and >100x multiples (NM). Implied prices apply peer multiples to the target's own metrics." />
      <Card title="Peer group" subtitle={`${(peers ?? []).length} selected · results update instantly`} className="mb-3"
        actions={meta?.live_data_enabled ? <TickerPicker compact placeholder="Add any ticker" onSelect={(t) => t !== ticker && !(peers ?? []).includes(t) && setPeers((p) => [...(p ?? []), t])} /> : null}>
        {prof.error ? <ErrorState message={prof.error} /> : (
          <div className="flex flex-wrap gap-1.5">
            {universe.map((u) => {
              const on = (peers ?? []).includes(u.ticker);
              return (
                <button key={u.ticker} onClick={() => toggle(u.ticker)} aria-pressed={on} title={`${u.name} · ${u.sector}`}
                  className={clsx("flex items-center gap-1.5 rounded-[4px] border px-2 py-1 text-[12px]",
                    on ? "border-accent/60 bg-accent-soft text-fg" : "border-line text-muted hover:border-line-strong hover:text-fg")}>
                  <span className={clsx("h-1.5 w-1.5 rounded-full", on ? "bg-accent" : "bg-line-strong")} />
                  <b className="num font-semibold">{u.ticker}</b> <span className="hidden text-[11.5px] sm:inline">{u.name}</span>
                </button>
              );
            })}
            {(peers ?? []).filter((p) => !universe.some((u) => u.ticker === p)).map((p) => <Badge key={p} tone="accent">{p} <button aria-label={`Remove ${p}`} onClick={() => toggle(p)}>×</button></Badge>)}
          </div>
        )}
      </Card>

      {peers !== null && peers.length === 0 ? <Notice>{defaults && defaults.length === 0
          ? <>CapitalLens has no default peer group for {ticker}. Pick companies above, or add any ticker with the search box, to run the analysis.</>
          : "Select at least one peer to run the analysis."}</Notice> : error ? <ErrorState message={error} /> : loading || !out ? <Loading rows={8} /> : (
        <div className="space-y-3">
          {out.skipped?.length ? (
            <Notice tone="warn">Left out of the peer group because their data can&apos;t be used: {out.skipped.map((x) => <span key={x.ticker} title={x.reason}><b className="num">{x.ticker}</b> ({x.reason.split(";")[0].replace(/\.$/, "").replace(new RegExp(`^${x.ticker} `), "")})</span>).reduce<React.ReactNode[]>((acc, el, i) => (i ? [...acc, "; ", el] : [el]), [])}.</Notice>
          ) : null}
          <StatGrid className="grid-cols-2 md:grid-cols-4">
            <Stat size="lg" label="Current price" value={usd(out.target.price)} sub={`${ticker} · ${out.is_demo ? "demo price" : "last close"}`} />
            <Stat size="lg" label="Blended implied price" value={usd(out.blended_implied_price)} sub="median of the five median-multiple prices" className="border-l-[3px] border-l-accent bg-accent-soft" />
            <Stat size="lg" label="Implied upside" value={<Delta value={out.blended_upside} digits={1} />} sub={out.blended_upside !== null && out.blended_upside >= 0 ? "trades below peer-implied value" : "trades above peer-implied value"} />
            <Stat size="lg" label="Peers used" value={out.peers.length} sub={out.peers.map((p) => p.ticker).join(", ")} />
          </StatGrid>

          <Card title="Trading multiples & operating metrics" subtitle="Latest fiscal year · target highlighted · click a header to sort · grey = NM" bodyClass="p-0">
            <DataTable dense rows={all} columns={cols} rowKey={(c) => c.ticker} rowClass={(c) => (c.ticker === ticker ? "hl sub" : undefined)} ariaLabel="Comparable companies"
              footer={(["median", "mean"] as const).map((st, i) => (
                <tr key={st} className={clsx("sub", i === 0 && "sep")}>
                  <td className="capitalize">Peer {st}</td><td /><td />
                  {MULTS.map(([k]) => <td key={k} className="text-right">{mult(out.multiple_stats[k][st])}</td>)}
                  {OPS.map(([k]) => <td key={k} className="text-right">{pct(out.operating_stats[k][st])}</td>)}
                </tr>
              ))} />
          </Card>

          <div className="grid gap-3 xl:grid-cols-2">
            <Card title="Implied share price by multiple" bodyClass="p-0" subtitle="Equity multiples: M × metric ÷ shares · EV multiples: (M × metric − net debt) ÷ shares">
              <Table head={<tr><th className="min-w-[160px]">Multiple</th><th className="text-right">Target</th><th className="text-right">Peer median</th><th className="text-right">Implied price</th><th className="hidden text-right 2xl:table-cell">Implied (mean)</th><th className="text-right">vs price</th></tr>}>
                {out.implied_prices.map((r) => (
                  <tr key={r.multiple}>
                    <td className="whitespace-normal">{r.label}{r.excluded_peers.length > 0 && <span className="ml-1.5 text-[11px] text-faint">excl. {r.excluded_peers.join(", ")} (NM)</span>}{r.formula && <Formula label="formula">{r.formula}</Formula>}</td>
                    <td className="text-right align-top">{mult(r.target_multiple)}</td>
                    <td className="text-right align-top">{mult(r.peer_median)}</td>
                    <td className="text-right align-top font-semibold text-fg">{usd(r.implied_price_median)}</td>
                    <td className="hidden text-right align-top 2xl:table-cell">{usd(r.implied_price_mean)}</td>
                    <td className="text-right align-top">{r.implied_price_median !== null ? <Delta value={r.implied_price_median / (out.target.price as number) - 1} digits={1} arrow={false} className="justify-end" /> : "NM"}</td>
                  </tr>
                ))}
              </Table>
            </Card>
            <Card title="Valuation range (football field)" subtitle="Implied price at the peer 25th–75th percentile multiple"><FootballField out={out} /></Card>
          </div>

          <div className="grid gap-3 xl:grid-cols-2">
            <MetricBars out={out} keys={MULTS} title="Valuation differences" subtitle="Dashed line = peer median · NM = negative or >100x, not meaningful" fmt={(v) => mult(v)} />
            <MetricBars out={out} keys={OPS} title="Operating performance" subtitle="Does the multiple gap reflect better fundamentals?" fmt={(v) => pct(v, 0)} />
          </div>
          <Notice>Interpretation: a premium multiple is justified only by superior growth, margins or returns on capital. Small peer groups make the median sensitive to each company; trailing multiples ignore expected growth (forward estimates are not available from the free data sources used).</Notice>
        </div>
      )}
    </>
  );
}
