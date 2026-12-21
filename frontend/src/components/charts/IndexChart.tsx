"use client";
import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Bar as PriceBar, Quote } from "@/lib/api";
import { timeAxis } from "@/lib/format";
import { useLiveApi } from "@/components/Workspace";
import { Delta, Loading, Segmented } from "../ui";
import { axisProps, gridProps, SERIES, TipCard, useMounted } from "./common";

export type Period = "1M" | "3M" | "6M" | "YTD" | "1Y" | "3Y" | "5Y";
const DAYS: Record<Period, number | null> = { "1M": 21, "3M": 63, "6M": 126, YTD: null, "1Y": 252, "3Y": 756, "5Y": 1260 };

function slice(rows: PriceBar[], p: Period) {
  if (p === "YTD") { const y = rows[rows.length - 1]?.date.slice(0, 4); return rows.filter((r) => r.date >= `${y}-01-01`); }
  return rows.slice(-((DAYS[p] as number) + 1));
}

/** Rebased performance of every index over a selectable period. Colour follows the index, not its rank. */
export function IndexChart({ indices, height = 330 }: { indices: Quote[]; height?: number }) {
  const mounted = useMounted();
  const [period, setPeriod] = useState<Period>("1Y");
  const [hidden, setHidden] = useState<string[]>([]);
  const tickers = indices.map((q) => q.ticker);
  const r0 = useLiveApi<{ rows: PriceBar[] }>(tickers[0] ? `/prices/${tickers[0]}` : null);
  const r1 = useLiveApi<{ rows: PriceBar[] }>(tickers[1] ? `/prices/${tickers[1]}` : null);
  const r2 = useLiveApi<{ rows: PriceBar[] }>(tickers[2] ? `/prices/${tickers[2]}` : null);
  const r3 = useLiveApi<{ rows: PriceBar[] }>(tickers[3] ? `/prices/${tickers[3]}` : null);
  const all = [r0, r1, r2, r3].slice(0, tickers.length);
  const ready = all.every((r) => r.data);
  const { data, last } = useMemo(() => {
    if (!ready) return { data: [], last: {} as Record<string, number> };
    const sets = all.map((r) => slice(r.data!.rows, period));
    const byDate = new Map<string, Record<string, number | string>>();
    const lastRet: Record<string, number> = {};
    sets.forEach((rows, i) => {
      const base = rows[0]?.close;
      rows.forEach((r) => {
        const row = byDate.get(r.date) ?? { date: r.date };
        row[tickers[i]] = r.close / base - 1;
        byDate.set(r.date, row);
      });
      if (rows.length) lastRet[tickers[i]] = rows[rows.length - 1].close / base - 1;
    });
    return { data: [...byDate.values()].sort((a, b) => String(a.date).localeCompare(String(b.date))), last: lastRet };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, period, r0.data, r1.data, r2.data, r3.data]);
  const axis = useMemo(() => timeAxis(data.map((d) => String(d.date))), [data]);
  const toggle = (t: string) => setHidden((h) => (h.includes(t) ? h.filter((x) => x !== t) : [...h, t]));
  const err = all.find((r) => r.error)?.error;

  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1" role="group" aria-label="Show or hide indices">
          {indices.map((q, i) => {
            const off = hidden.includes(q.ticker);
            return (
              <button key={q.ticker} onClick={() => toggle(q.ticker)} aria-pressed={!off}
                title={`${q.name} · click to ${off ? "show" : "hide"}`} className={`flex items-center gap-1.5 rounded-[5px] border px-2 py-1 text-left ${off ? "border-dashed border-line opacity-50 hover:opacity-80" : "border-line bg-panel hover:border-line-strong"}`}>
                <span className="h-[3px] w-3.5 rounded-full" style={{ background: off ? "var(--faint)" : SERIES[i] }} />
                <span className="num text-[12px] font-medium text-fg-2">{q.ticker}</span>
                <Delta value={last[q.ticker]} arrow={false} className="text-[11.5px]" />
              </button>
            );
          })}
        </div>
        <Segmented ariaLabel="Period" value={period} onChange={setPeriod} options={(Object.keys(DAYS) as Period[]).map((p) => ({ value: p, label: p }))} />
      </div>
      {err ? <p className="text-[12px] text-neg">{err}</p> : !ready || !mounted ? <div style={{ height }}><Loading rows={6} label="Loading index history…" /></div> : (
        <ResponsiveContainer width="100%" height={height}>
          <LineChart data={data} margin={{ top: 6, right: 4, bottom: 0, left: 0 }}>
            <CartesianGrid {...gridProps} />
            <XAxis dataKey="date" {...axisProps} ticks={axis.ticks} interval="preserveStartEnd" minTickGap={18} tickFormatter={axis.format} />
            <YAxis {...axisProps} orientation="right" width={48} domain={["auto", "auto"]} tickFormatter={(v) => `${(Number(v) * 100).toFixed(0)}%`} />
            <ReferenceLine y={0} stroke="var(--border-strong)" />
            <Tooltip cursor={{ stroke: "var(--faint)", strokeDasharray: "3 3" }} content={({ active, payload, label }) => {
              if (!active || !payload?.length) return null;
              return (
                <TipCard title={String(label)}>
                  {[...payload].sort((a, b) => Number(b.value) - Number(a.value)).map((p) => (
                    <div key={String(p.dataKey)} className="flex items-center justify-between gap-4">
                      <span className="flex items-center gap-1.5 font-sans text-fg-2"><span className="h-2 w-2 rounded-[2px]" style={{ background: p.color }} />{indices.find((q) => q.ticker === p.dataKey)?.name}</span>
                      <Delta value={Number(p.value)} arrow={false} />
                    </div>
                  ))}
                </TipCard>
              );
            }} />
            {indices.map((q, i) => !hidden.includes(q.ticker) && (
              <Line key={q.ticker} dataKey={q.ticker} stroke={SERIES[i]} strokeWidth={1.75} dot={false} activeDot={{ r: 3.5, strokeWidth: 2, stroke: "var(--panel)" }} isAnimationActive={false} />
            ))}
          </LineChart>
        </ResponsiveContainer>
      )}
      <div className="mt-1 flex justify-between text-[11px] text-faint">
        <span>Price return rebased to 0% at the start of the period · daily closes</span>
        <span className="num">{data.length ? `${data[0].date} → ${data[data.length - 1].date}` : ""}</span>
      </div>
    </div>
  );
}

