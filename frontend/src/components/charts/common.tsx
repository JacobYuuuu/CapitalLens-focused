"use client";
import { useId, useSyncExternalStore } from "react";

export const SERIES = ["var(--s1)", "var(--s2)", "var(--s3)", "var(--s4)", "var(--s5)", "var(--s6)"];
export const axisProps = { stroke: "var(--border)", tick: { fill: "var(--muted)", fontSize: 11 }, tickLine: false, axisLine: false } as const;
/** Tick style for category (text) axes: Inter instead of the numeric mono face. */
export const textTick = { fill: "var(--fg-2)", fontSize: 12, style: { fontFamily: "var(--font-inter), ui-sans-serif, sans-serif" } } as const;
export const gridProps = { stroke: "var(--grid)", strokeDasharray: "0", vertical: false } as const;
export const tooltipStyle = {
  contentStyle: {
    background: "var(--panel)", border: "1px solid var(--border-strong)", borderRadius: 6, fontSize: 12, color: "var(--fg)",
    padding: "7px 10px", boxShadow: "var(--shadow-pop)", fontFamily: "var(--font-jetbrains), ui-monospace, monospace",
  },
  labelStyle: { color: "var(--muted)", fontWeight: 500, marginBottom: 4, paddingBottom: 4, borderBottom: "1px solid var(--border)", fontFamily: "var(--font-inter), sans-serif", fontSize: 11.5 },
  itemStyle: { color: "var(--fg)", padding: "1px 0" },
  cursor: { stroke: "var(--faint)", strokeWidth: 1, strokeDasharray: "3 3" },
  animationDuration: 120,
} as const;

/** Wrapper for custom tooltip content so every chart's hover card looks the same. */
export function TipCard({ title, children }: { title?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="rounded-md border border-line-strong bg-panel px-2.5 py-2 text-[12px] shadow-pop">
      {title && <div className="mb-1.5 border-b border-line pb-1 text-[11.5px] font-medium text-muted">{title}</div>}
      <div className="num">{children}</div>
    </div>
  );
}

/** Recharts measures the DOM, so render charts only after mount (avoids SSR size warnings). */
const noopSubscribe = () => () => {};
export function useMounted() {
  return useSyncExternalStore(noopSubscribe, () => true, () => false);
}

/** Diverging cell colour: blue (positive) <-> red (negative) through a neutral gray midpoint. */
export function divergingColor(v: number | null, maxAbs: number) {
  if (v === null || !Number.isFinite(v)) return "var(--panel-2)";
  const t = Math.min(1, Math.abs(v) / (maxAbs || 1));
  const pole = v >= 0 ? "var(--div-pos)" : "var(--div-neg)";
  return `color-mix(in oklab, ${pole} ${Math.round(t * 85)}%, var(--div-mid))`;
}

/**
 * Performance colour: emerald for gains, muted red for losses, scaled by magnitude.
 * Intensity runs 8-46% so cell text (always the body ink) keeps at least 4.5:1 contrast in both themes.
 */
export function perfColor(v: number | null, maxAbs: number) {
  if (v === null || !Number.isFinite(v)) return "var(--panel-2)";
  const t = Math.min(1, Math.abs(v) / (maxAbs || 1));
  const pole = v >= 0 ? "var(--up)" : "var(--down)";
  return `color-mix(in oklab, ${pole} ${Math.round(8 + Math.sqrt(t) * 38)}%, var(--panel))`;
}

export function Sparkline({ values, width = 120, height = 32, area = false }: { values: number[]; width?: number; height?: number; area?: boolean }) {
  const id = "spk" + useId().replace(/[^a-zA-Z0-9_-]/g, "");
  if (values.length < 2) return <svg width={width} height={height} aria-hidden="true" />;
  const min = Math.min(...values), max = Math.max(...values);
  const xy = values.map((v, i) => [(i / (values.length - 1)) * width, height - 2 - ((v - min) / (max - min || 1)) * (height - 4)] as const);
  const pts = xy.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const up = values[values.length - 1] >= values[0];
  const color = up ? "var(--up)" : "var(--down)";
  return (
    <svg width={width} height={height} aria-hidden="true" className="block overflow-visible">
      {area && (
        <>
          <defs>
            <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
              <stop offset="0" stopColor={color} stopOpacity={0.18} />
              <stop offset="1" stopColor={color} stopOpacity={0} />
            </linearGradient>
          </defs>
          <polygon points={`0,${height} ${pts} ${width},${height}`} fill={`url(#${id})`} />
        </>
      )}
      <polyline points={pts} fill="none" stroke={color} strokeWidth={1.25} strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

export function LegendDot({ color, label, line }: { color: string; label: React.ReactNode; line?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-[12px] text-fg-2">
      {line ? <span className="h-[2px] w-3.5 rounded-full" style={{ background: color }} /> : <span className="h-2.5 w-2.5 rounded-[2px]" style={{ background: color }} />}
      {label}
    </span>
  );
}

/** Evenly spaced ticks covering every value, with a step from 0.05-0.1-0.25-0.5-1 (×10ⁿ) and zero included. */
export function niceTicks(values: number[], target = 6): number[] {
  const lo = Math.min(0, ...values), hi = Math.max(0, ...values);
  const raw = (hi - lo || 1) / target;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
  const out: number[] = [];
  for (let v = Math.floor(lo / step) * step; v <= hi + step * 0.999; v += step) out.push(Math.round(v / step) * step);
  return out;
}
