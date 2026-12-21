"use client";
import { useMemo, useState } from "react";
import { Bar, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Bar as PriceBar } from "@/lib/api";
import { compact, timeAxis, usd } from "@/lib/format";
import { Segmented } from "../ui";
import { axisProps, gridProps, LegendDot, TipCard, tooltipStyle, useMounted } from "./common";

type Range = "1M" | "3M" | "6M" | "YTD" | "1Y" | "3Y" | "MAX";
const DAYS: Record<Range, number | null> = { "1M": 21, "3M": 63, "6M": 126, YTD: null, "1Y": 252, "3Y": 756, MAX: 100000 };

interface Row extends PriceBar { range: [number, number]; up: boolean }

/** Weekly OHLCV aggregation keeps long ranges legible as candles. */
function weekly(rows: PriceBar[]): PriceBar[] {
  const out: PriceBar[] = [];
  let cur: PriceBar | null = null, key = "";
  for (const r of rows) {
    const d = new Date(r.date + "T00:00:00Z");
    const monday = new Date(d); monday.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
    const k = monday.toISOString().slice(0, 10);
    if (k !== key) { if (cur) out.push(cur); key = k; cur = { ...r }; }
    else if (cur) { const c: PriceBar = cur; cur = { ...c, high: Math.max(c.high, r.high), low: Math.min(c.low, r.low), close: r.close, volume: c.volume + r.volume, date: r.date, sma50: r.sma50, sma200: r.sma200 }; }
  }
  if (cur) out.push(cur);
  return out;
}

// Custom candle: Recharts gives the pixel box spanning [low, high]; open/close are placed proportionally.
function Candle(props: { x?: number; y?: number; width?: number; height?: number; payload?: Row }) {
  const { x = 0, y = 0, width = 0, height = 0, payload } = props;
  if (!payload) return null;
  const { open, close, high, low } = payload;
  const scale = height / Math.max(high - low, 1e-9);
  const yOf = (v: number) => y + (high - v) * scale;
  const color = close >= open ? "var(--up)" : "var(--down)";
  const top = yOf(Math.max(open, close)), bottom = yOf(Math.min(open, close));
  const cx = x + width / 2, bw = Math.max(1, width * 0.7);
  return (
    <g>
      <line x1={cx} x2={cx} y1={y} y2={y + height} stroke={color} strokeWidth={1} />
      <rect x={cx - bw / 2} y={top} width={bw} height={Math.max(1, bottom - top)} fill={color} />
    </g>
  );
}

export function PriceChart({ rows, ticker, height = 320 }: { rows: PriceBar[]; ticker: string; height?: number }) {
  const mounted = useMounted();
  const [range, setRange] = useState<Range>("6M");
  const [mode, setMode] = useState<"candle" | "line">("candle");
  const [showMA, setShowMA] = useState(true);
  const data: Row[] = useMemo(() => {
    let r = rows;
    if (range === "YTD") { const y = rows[rows.length - 1]?.date.slice(0, 4); r = rows.filter((x) => x.date >= `${y}-01-01`); }
    else r = rows.slice(-(DAYS[range] as number));
    if (r.length > 300) r = weekly(r);
    return r.map((x) => ({ ...x, range: [x.low, x.high], up: x.close >= x.open }));
  }, [rows, range]);
  const axis = useMemo(() => timeAxis(data.map((d) => d.date)), [data]);
  const first = data[0]?.close, last = data[data.length - 1]?.close;
  const chg = first && last ? last / first - 1 : null;
  const weeklyBars = data.length > 0 && rows.length > 300 && (range === "3Y" || range === "MAX");
  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <Segmented ariaLabel="Time range" value={range} onChange={setRange} options={(Object.keys(DAYS) as Range[]).map((r) => ({ value: r, label: r }))} />
        <Segmented ariaLabel="Chart type" value={mode} onChange={setMode} options={[{ value: "candle", label: "Candles" }, { value: "line", label: "Line" }]} />
        <label className="flex cursor-pointer items-center gap-1.5 text-[11.5px] text-muted hover:text-fg"><input type="checkbox" checked={showMA} onChange={(e) => setShowMA(e.target.checked)} /> SMA 50/200</label>
        <span className={`num ml-auto text-[12px] font-medium ${chg !== null && chg >= 0 ? "text-pos" : "text-neg"}`}>{chg !== null ? `${chg >= 0 ? "+" : ""}${(chg * 100).toFixed(2)}%` : ""}<span className="ml-1 font-sans font-normal text-muted">{range}</span></span>
      </div>
      <div className="mb-1 flex flex-wrap gap-x-4 gap-y-1">
        <LegendDot color="var(--up)" label="Up" /><LegendDot color="var(--down)" label="Down" />
        {showMA && <><LegendDot line color="var(--s2)" label="SMA 50" /><LegendDot line color="var(--s4)" label="SMA 200" /></>}
        {weeklyBars && <span className="text-[11px] text-muted">Weekly bars</span>}
      </div>
      {mounted && (
        <>
          <ResponsiveContainer width="100%" height={height}>
            <ComposedChart data={data} syncId={`px-${ticker}`} margin={{ top: 5, right: 8, bottom: 0, left: 0 }}>
              <CartesianGrid {...gridProps} />
              <XAxis dataKey="date" {...axisProps} hide />
              <YAxis {...axisProps} domain={["auto", "auto"]} width={58} tickFormatter={(v) => `$${Number(v).toFixed(0)}`} orientation="right" />
              <Tooltip {...tooltipStyle} formatter={(v, n) => (n === "range" ? null : [usd(Number(v)), String(n)])}
                content={({ active, payload }) => {
                  const p = payload?.[0]?.payload as Row | undefined;
                  if (!active || !p) return null;
                  return (
                    <TipCard title={p.date}>
                      <div className="grid grid-cols-[auto_auto] gap-x-4">
                        <span className="font-sans text-muted">Open</span><span className="text-right">{usd(p.open)}</span>
                        <span className="font-sans text-muted">High</span><span className="text-right">{usd(p.high)}</span>
                        <span className="font-sans text-muted">Low</span><span className="text-right">{usd(p.low)}</span>
                        <span className="font-sans text-muted">Close</span><span className={`text-right ${p.up ? "text-pos" : "text-neg"}`}>{usd(p.close)}</span>
                        <span className="font-sans text-muted">Volume</span><span className="text-right">{compact(p.volume)}</span>
                        {p.sma50 !== null && <><span className="font-sans text-muted">SMA 50</span><span className="text-right">{usd(p.sma50)}</span></>}
                        {p.sma200 !== null && <><span className="font-sans text-muted">SMA 200</span><span className="text-right">{usd(p.sma200)}</span></>}
                      </div>
                    </TipCard>
                  );
                }} />
              {mode === "candle"
                ? <Bar dataKey="range" shape={<Candle />} isAnimationActive={false} />
                : <Line dataKey="close" stroke="var(--s1)" strokeWidth={2} dot={false} isAnimationActive={false} />}
              {showMA && <Line dataKey="sma50" stroke="var(--s2)" strokeWidth={1.5} dot={false} isAnimationActive={false} />}
              {showMA && <Line dataKey="sma200" stroke="var(--s4)" strokeWidth={1.5} dot={false} isAnimationActive={false} />}
            </ComposedChart>
          </ResponsiveContainer>
          <ResponsiveContainer width="100%" height={90}>
            <ComposedChart data={data} syncId={`px-${ticker}`} margin={{ top: 0, right: 8, bottom: 0, left: 0 }}>
              <XAxis dataKey="date" {...axisProps} ticks={axis.ticks} interval="preserveStartEnd" minTickGap={18} tickFormatter={axis.format} />
              <YAxis {...axisProps} width={58} orientation="right" tickFormatter={(v) => compact(Number(v))} />
              <Tooltip content={() => null} cursor={{ fill: "var(--panel-2)" }} />
              <Bar dataKey="volume" isAnimationActive={false} shape={(p: { x?: number; y?: number; width?: number; height?: number; payload?: Row }) => (
                <rect x={p.x} y={p.y} width={Math.max(1, (p.width ?? 1) * 0.8)} height={p.height} fill={p.payload?.up ? "var(--up)" : "var(--down)"} opacity={0.45} />
              )} />
            </ComposedChart>
          </ResponsiveContainer>
          <div className="text-[10.5px] text-faint">Volume · prices split-adjusted</div>
        </>
      )}
    </div>
  );
}
