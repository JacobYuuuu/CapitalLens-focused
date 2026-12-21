"use client";
import clsx from "clsx";
import { ExternalLink } from "lucide-react";
import { useMemo, useState } from "react";
import { Area, AreaChart, CartesianGrid, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { axisProps, gridProps, LegendDot, SERIES, TipCard, useMounted } from "@/components/charts/common";
import { Badge, Card, DataTable, ErrorState, Loading, Notice, PageHeader, Segmented, Stat, StatGrid, type Column } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { fmtMacro, macroTicks, PERIODS, windowObs, type MacroOut, type MacroSeries, type Period } from "@/lib/macro";

const DAY = 86_400_000;
const ts = (d: string) => Date.parse(d + "T00:00:00Z");
const fmtDate = (t: number) => new Date(t).toISOString().slice(0, 10);
const SHORT: Record<string, string> = { fed_funds: "Fed funds", cpi_yoy: "CPI YoY", core_cpi_yoy: "Core CPI YoY", unemployment: "Unemployment",
  gdp_growth: "Real GDP q/q ann.", ust_10y: "10Y Treasury", spread_10y_2y: "10Y – 2Y", wti: "WTI crude" };
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "Dec 18" for daily data, "Nov 2026" for monthly or quarterly. */
const shortDate = (d: string | undefined, monthly: boolean) => !d ? "" : monthly ? `${MON[+d.slice(5, 7) - 1]} ${d.slice(0, 4)}` : `${MON[+d.slice(5, 7) - 1]} ${+d.slice(8, 10)}`;
const MONTHLY = new Set(["cpi_yoy", "core_cpi_yoy", "unemployment", "gdp_growth", "sentiment"]);

export default function MacroPage() {
  const { data, error, loading, reload } = useApi<MacroOut>("/macro");
  if (error) return <><PageHeader title="Macro dashboard" /><ErrorState message={error} onRetry={reload} /></>;
  if (loading || !data) return <><PageHeader title="Macro dashboard" /><Loading label="Loading Treasury, Federal Reserve and BLS data…" rows={8} /></>;
  return <Macro data={data} />;
}

function SourceLine({ s }: { s: MacroSeries }) {
  if (!s.source) return null;
  return (
    <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-0.5">
      <a href={s.source.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 hover:text-fg">
        {s.source.name}{s.source.series_id ? ` · ${s.source.series_id}` : ""}<ExternalLink size={10} />
      </a>
      {s.source.note && <span>· {s.source.note}</span>}
      {s.source.retrieved_at && <span>· retrieved {s.source.retrieved_at.slice(0, 16).replace("T", " ")} UTC</span>}
    </span>
  );
}

function Macro({ data }: { data: MacroOut }) {
  const mounted = useMounted();
  const byKey = useMemo(() => Object.fromEntries(data.series.map((s) => [s.key, s])), [data.series]);
  const avail = data.series.filter((s) => s.available);
  const [sel, setSel] = useState(avail.find((s) => s.key === "cpi_yoy")?.key ?? avail[0]?.key ?? "");
  const [period, setPeriod] = useState<Period>("5Y");
  const series = byKey[sel] as MacroSeries | undefined;
  const missing = data.series.filter((s) => !s.available);

  const obs = series ? windowObs(series.obs, period) : [];
  const pts = obs.map(([d, v]) => ({ t: ts(d), v }));
  const x0 = pts[0]?.t ?? 0, x1 = pts.at(-1)?.t ?? 0;
  const shade = data.recessions.periods.map(([a, b]) => [ts(a), ts(b) + DAY] as const).filter(([a, b]) => b > x0 && a < x1);
  const ticks = macroTicks(x0, x1);

  const spread = byKey.spread_10y_2y as MacroSeries | undefined;
  const spreadPts = spread?.available ? windowObs(spread.obs, period).map(([d, v]) => ({ t: ts(d), v })) : [];
  const sx0 = spreadPts[0]?.t ?? 0, sx1 = spreadPts.at(-1)?.t ?? 0;
  const spreadTicks = macroTicks(sx0, sx1);
  const spreadMin = Math.min(0, ...spreadPts.map((p) => p.v)), spreadMax = Math.max(0, ...spreadPts.map((p) => p.v));
  const zeroAt = spreadMax === spreadMin ? 0 : spreadMax / (spreadMax - spreadMin);

  const curve = data.curve;
  const curveVals = curve.available ? curve.snapshots.flatMap((s) => Object.values(s.yields)).filter((v): v is number => v !== null) : [];
  const cLo = Math.floor(Math.min(...curveVals, 99) * 2) / 2, cHi = Math.ceil(Math.max(...curveVals, -99) * 2) / 2;
  const curveTicks = curveVals.length ? Array.from({ length: Math.round((cHi - cLo) / 0.5) + 1 }, (_, i) => cLo + i * 0.5) : [];
  const curveRows = curve.available ? curve.tenors.map((t) => ({ tenor: t.label, ...Object.fromEntries(curve.snapshots.map((s) => [s.label, s.yields[t.label]])) })) : [];

  const kpis = ["fed_funds", "cpi_yoy", "core_cpi_yoy", "unemployment", "gdp_growth", "ust_10y", "spread_10y_2y", "wti"].map((k) => byKey[k]).filter(Boolean) as MacroSeries[];

  const cols: Column<MacroSeries>[] = [
    { key: "title", label: "Indicator", sort: (s) => s.title, render: (s) => (
      <button className={clsx("text-left", s.available ? "text-fg hover:text-accent" : "cursor-default text-muted")} disabled={!s.available} onClick={() => setSel(s.key)} title={s.description}>
        <span className="font-medium">{s.title}</span><span className="ml-1.5 text-[11px] text-faint">{s.group}</span>
      </button>) },
    { key: "last", label: "Latest", align: "right", sort: (s) => s.stats?.last ?? null, render: (s) => s.available ? fmtMacro(s.stats?.last, s.unit) : <span className="text-faint">—</span> },
    { key: "date", label: "As of", align: "right", sort: (s) => s.stats?.last_date ?? null, render: (s) => <span className="text-muted">{s.stats?.last_date ?? "—"}</span> },
    { key: "chg", label: "1Y change", align: "right", sort: (s) => s.stats?.change_1y ?? null,
      render: (s) => s.stats?.change_1y === null || s.stats?.change_1y === undefined ? <span className="text-faint">—</span> : fmtMacro(s.stats.change_1y, s.unit === "%" ? "pp" : s.unit, true) },
    { key: "rel", label: "Last / next release", align: "right", render: (s) => s.release ? <span className="text-muted" title={s.release.name}>{s.release.last_release ?? "—"} / <span className="text-fg">{s.release.next_release ?? "—"}</span></span> : <span className="text-faint" title="Release calendars come from the FRED API">—</span> },
    { key: "src", label: "Source", render: (s) => s.available ? (
      <a href={s.source?.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-[11.5px] text-muted hover:text-fg">{s.source?.series_id ?? s.source?.name.split(",")[0]}<ExternalLink size={10} /></a>
    ) : <span className="text-[11.5px] text-warn" title={s.unavailable_reason}>{s.unavailable_reason?.startsWith("Distributed through FRED") ? "Needs FRED key" : "Unavailable"}</span> },
  ];

  return (
    <>
      <PageHeader title="Macro dashboard" meta={<Badge tone="accent">{data.fred_key_configured ? "FRED" : "Treasury · NY Fed · BLS"}</Badge>}
        description="Official historical data from the original publishers. Each figure carries its own observation date; nothing here is estimated or simulated." />
      {!data.fred_key_configured && missing.length > 0 && (
        <div className="mb-3"><Notice>
          {missing.map((s) => s.title).join(", ")} are distributed through FRED only. Add a free FRED_API_KEY to the backend settings to load them, plus NBER recession dates and release calendars. Until then they are shown as unavailable, never estimated.
        </Notice></div>
      )}
      {data.errors.length > 0 && <div className="mb-3"><Notice tone="warn">Some sources could not be reached: {data.errors.join("; ")}</Notice></div>}

      <StatGrid className="mb-3 grid-cols-2 sm:grid-cols-4 2xl:grid-cols-8">
        {kpis.map((s) => (
          <Stat key={s.key} size="lg" label={SHORT[s.key] ?? s.title} hint={`${s.title}: ${s.description}${s.stats ? ` Latest observation ${s.stats.last_date}.` : ""}`}
            value={s.available ? fmtMacro(s.stats?.last, s.unit) : <span className="text-faint">—</span>}
            sub={s.available ? <>{s.stats?.change_1y !== null && s.stats?.change_1y !== undefined && <span className="text-fg-2">{fmtMacro(s.stats.change_1y, s.unit === "%" ? "pp" : s.unit, true)} 1Y · </span>}{shortDate(s.stats?.last_date, MONTHLY.has(s.key))}</>
              : (s.unavailable_reason?.startsWith("Distributed") ? "needs FRED key" : "unavailable")} />
        ))}
      </StatGrid>

      <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_400px]">
        <Card title={series?.title ?? "Indicator"} subtitle={series?.description}
          actions={<>
            <select aria-label="Indicator" value={sel} onChange={(e) => setSel(e.target.value)} className="h-7 rounded-[5px] border border-line bg-panel-2 px-2 text-[12.5px] text-fg outline-none focus:border-accent">
              {[...new Set(avail.map((s) => s.group))].map((g) => <optgroup key={g} label={g}>{avail.filter((s) => s.group === g).map((s) => <option key={s.key} value={s.key}>{s.title}</option>)}</optgroup>)}
            </select>
            <Segmented ariaLabel="Period" value={period} onChange={setPeriod} options={PERIODS.map((p) => ({ value: p, label: p }))} />
          </>}>
          {mounted && series && pts.length > 1 ? (
            <ResponsiveContainer width="100%" height={320}>
              <LineChart data={pts} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                <CartesianGrid {...gridProps} />
                {shade.map(([a, b]) => <ReferenceArea key={a} x1={Math.max(a, x0)} x2={Math.min(b, x1)} fill="var(--muted)" fillOpacity={0.12} strokeOpacity={0} ifOverflow="hidden" />)}
                <XAxis dataKey="t" type="number" scale="time" domain={[x0, x1]} ticks={ticks.ticks} tickFormatter={ticks.format} {...axisProps} />
                <YAxis {...axisProps} width={46} domain={["auto", "auto"]} tickFormatter={(v) => fmtMacro(Number(v), series.unit, false, 1)} />
                {series.unit !== "index" && series.unit !== "$/bbl" && <ReferenceLine y={0} stroke="var(--border-strong)" />}
                <Tooltip cursor={{ stroke: "var(--faint)", strokeDasharray: "3 3" }} content={({ active, payload }) => {
                  const p = payload?.[0]?.payload as { t: number; v: number } | undefined;
                  if (!active || !p) return null;
                  const inRec = data.recessions.periods.some(([a, b]) => p.t >= ts(a) && p.t <= ts(b));
                  return <TipCard title={fmtDate(p.t)}><div>{series.title}: <b>{fmtMacro(p.v, series.unit)}</b></div>{inRec && <div className="text-muted">NBER recession</div>}</TipCard>;
                }} />
                <Line dataKey="v" stroke={SERIES[0]} strokeWidth={2} dot={false} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          ) : <p className="py-16 text-center text-sm text-muted">No observations in this period.</p>}
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11.5px] text-muted">
            <span className="flex flex-wrap items-center gap-x-4 gap-y-1"><LegendDot line color={SERIES[0]} label={series?.title ?? ""} /><LegendDot color="color-mix(in oklab, var(--muted) 30%, transparent)" label={`Recession (${data.recessions.source})`} /></span>
            {series?.release && <span>Release: {series.release.name} · last {series.release.last_release ?? "—"} · next <b className="text-fg">{series.release.next_release ?? "not scheduled"}</b></span>}
          </div>
          <div className="mt-1.5 text-[11.5px] text-muted">{series && <SourceLine s={series} />}{series?.copyright && <div className="mt-0.5">{series.copyright}</div>}</div>
        </Card>

        <Card title="Treasury yield curve" subtitle={curve.available ? `Par yields, ${curve.snapshots[0]?.date}` : "Unavailable"}>
          {curve.available && mounted ? (
            <>
              <ResponsiveContainer width="100%" height={250}>
                <LineChart data={curveRows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                  <CartesianGrid {...gridProps} />
                  <XAxis dataKey="tenor" {...axisProps} interval={0} tick={{ ...axisProps.tick, fontSize: 10.5 }} />
                  <YAxis {...axisProps} width={40} domain={[cLo, cHi]} ticks={curveTicks} tickFormatter={(v) => `${Number(v).toFixed(1)}%`} />
                  <Tooltip content={({ active, payload, label }) => active && payload?.length ? (
                    <TipCard title={`${label} Treasury`}>{payload.map((p) => <div key={String(p.dataKey)} className="flex justify-between gap-4"><span>{String(p.dataKey)}</span><b>{fmtMacro(Number(p.value), "%")}</b></div>)}</TipCard>
                  ) : null} />
                  {curve.snapshots.map((s, i) => <Line key={s.label} dataKey={s.label} stroke={SERIES[i]} strokeWidth={i === 0 ? 2.25 : 1.5} strokeDasharray={i === 0 ? undefined : i === 1 ? "4 3" : "1 3"} dot={{ r: i === 0 ? 2.5 : 0 }} connectNulls isAnimationActive={false} />)}
                </LineChart>
              </ResponsiveContainer>
              <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">{curve.snapshots.map((s, i) => <LegendDot key={s.label} line color={SERIES[i]} label={`${s.label} (${s.date})`} />)}</div>
              <p className="mt-1.5 text-[11.5px] text-muted"><a className="inline-flex items-center gap-1 hover:text-fg" href={curve.source?.url} target="_blank" rel="noreferrer">{curve.source?.name}<ExternalLink size={10} /></a></p>
            </>
          ) : <p className="py-10 text-center text-sm text-muted">{curve.unavailable_reason ?? "Loading…"}</p>}
        </Card>
      </div>

      {spread && spread.available && mounted && spreadPts.length > 1 && (
        <Card className="mt-3" title="10Y – 2Y Treasury spread" subtitle={`Below zero = inverted curve · ${period} · latest ${fmtMacro(spread.stats?.last, "pp")} on ${spread.stats?.last_date}`}>
          <ResponsiveContainer width="100%" height={180}>
            <AreaChart data={spreadPts} margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
              <defs>
                <linearGradient id="spreadSplit" x1="0" y1="0" x2="0" y2="1">
                  <stop offset={zeroAt} stopColor="var(--up)" stopOpacity={0.35} /><stop offset={zeroAt} stopColor="var(--down)" stopOpacity={0.35} />
                </linearGradient>
                <linearGradient id="spreadLine" x1="0" y1="0" x2="0" y2="1">
                  <stop offset={zeroAt} stopColor="var(--up)" /><stop offset={zeroAt} stopColor="var(--down)" />
                </linearGradient>
              </defs>
              <CartesianGrid {...gridProps} />
              {data.recessions.periods.map(([a, b]) => [ts(a), ts(b) + DAY] as const).filter(([a, b]) => b > sx0 && a < sx1)
                .map(([a, b]) => <ReferenceArea key={a} x1={Math.max(a, sx0)} x2={Math.min(b, sx1)} fill="var(--muted)" fillOpacity={0.12} strokeOpacity={0} />)}
              <XAxis dataKey="t" type="number" scale="time" domain={[sx0, sx1]} ticks={spreadTicks.ticks} tickFormatter={spreadTicks.format} {...axisProps} />
              <YAxis {...axisProps} width={46} tickFormatter={(v) => `${Number(v).toFixed(1)}`} />
              <ReferenceLine y={0} stroke="var(--border-strong)" />
              <Tooltip cursor={{ stroke: "var(--faint)", strokeDasharray: "3 3" }} content={({ active, payload }) => {
                const p = payload?.[0]?.payload as { t: number; v: number } | undefined;
                return active && p ? <TipCard title={fmtDate(p.t)}>{fmtMacro(p.v, "pp")}{p.v < 0 ? " (inverted)" : ""}</TipCard> : null;
              }} />
              <Area dataKey="v" stroke="url(#spreadLine)" strokeWidth={1.5} fill="url(#spreadSplit)" baseValue={0} isAnimationActive={false} />
            </AreaChart>
          </ResponsiveContainer>
          <div className="mt-1.5 text-[11.5px] text-muted"><SourceLine s={spread} /></div>
        </Card>
      )}

      <Card className="mt-3" title="All indicators" subtitle="Click an indicator to chart it" bodyClass="p-0">
        <DataTable dense rows={data.series} columns={cols} rowKey={(s) => s.key} ariaLabel="Macro indicators" rowClass={(s) => (s.key === sel ? "hl" : undefined)} />
        <p className="border-t border-line px-3.5 py-2.5 text-[11.5px] leading-snug text-muted">
          Inflation is the 12-month % change of the seasonally adjusted index. Daily series are shown daily for the last two years and weekly (last observation of each week) before that. Recession shading: {data.recessions.note} Retrieved data is cached for 12 hours.
        </p>
      </Card>
    </>
  );
}
