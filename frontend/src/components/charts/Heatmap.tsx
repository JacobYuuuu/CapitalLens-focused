"use client";
import clsx from "clsx";
import { divergingColor } from "./common";

/** Accessible HTML heatmap (a real table, so values are readable without colour). */
export function Heatmap({ rowLabels, colLabels, values, format, center, highlight, caption, rowHeader, color = divergingColor, onCellClick, monoRows = true }: {
  rowLabels: string[]; colLabels: string[]; values: (number | null)[][]; format: (v: number | null) => string;
  center?: number; highlight?: [number, number]; caption?: string; rowHeader?: string;
  color?: (v: number | null, maxAbs: number) => string; onCellClick?: (i: number, j: number) => void; monoRows?: boolean;
}) {
  const c = center ?? 0;
  const flat = values.flat().filter((v): v is number => v !== null && Number.isFinite(v));
  const maxAbs = Math.max(...flat.map((v) => Math.abs(v - c)), 1e-9);
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-separate border-spacing-[2px] text-[11.5px]">
        {caption && <caption className="mb-1 text-left text-[11px] text-muted">{caption}</caption>}
        <thead>
          <tr>
            <th className="px-1.5 py-1 text-left text-[10.5px] font-medium uppercase tracking-[0.05em] text-muted">{rowHeader}</th>
            {colLabels.map((l) => <th key={l} className="num px-1.5 py-1 text-center text-[10.5px] font-medium text-muted">{l}</th>)}
          </tr>
        </thead>
        <tbody>
          {values.map((row, i) => (
            <tr key={rowLabels[i]}>
              <th className={clsx("whitespace-nowrap px-1.5 py-1 text-left font-medium", monoRows ? "num text-[10.5px] text-muted" : "text-[11.5px] text-fg-2")}>{rowLabels[i]}</th>
              {row.map((v, j) => {
                const isHi = highlight && highlight[0] === i && highlight[1] === j;
                return (
                  <td key={j} onClick={onCellClick ? () => onCellClick(i, j) : undefined}
                    className={clsx("num rounded-[3px] px-1.5 py-[5px] text-center text-fg transition-[filter] hover:brightness-110", isHi && "font-semibold", onCellClick && "cursor-pointer")}
                    style={{ background: color(v === null ? null : v - c, maxAbs), boxShadow: isHi ? "inset 0 0 0 1.5px var(--fg)" : undefined }}>
                    {format(v)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
