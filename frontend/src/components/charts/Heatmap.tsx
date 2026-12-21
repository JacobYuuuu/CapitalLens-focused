"use client";
import clsx from "clsx";
import { divergingColor } from "./common";

/** Accessible HTML heatmap (a real table, so values are readable without colour). */
export function Heatmap({ rowLabels, colLabels, values, format, center, highlight, caption, rowHeader, color = divergingColor, onCellClick, monoRows = true, scale = "table" }: {
  rowLabels: string[]; colLabels: string[]; values: (number | null)[][]; format: (v: number | null) => string;
  center?: number; highlight?: [number, number]; caption?: string; rowHeader?: string;
  color?: (v: number | null, maxAbs: number) => string; onCellClick?: (i: number, j: number) => void; monoRows?: boolean;
  /** "table": one colour scale for every cell; "column": each column scaled to its own largest move. */
  scale?: "table" | "column";
}) {
  const c = center ?? 0;
  const absMax = (xs: (number | null)[]) => Math.max(...xs.filter((v): v is number => v !== null && Number.isFinite(v)).map((v) => Math.abs(v - c)), 1e-9);
  const tableMax = absMax(values.flat());
  const colMax = colLabels.map((_, j) => absMax(values.map((r) => r[j])));
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-separate border-spacing-[2px] text-[12px]">
        {caption && <caption className="mb-1 text-left text-[11px] text-muted">{caption}</caption>}
        <thead>
          <tr>
            <th className="px-1.5 py-1 text-left text-[11px] font-medium uppercase tracking-[0.05em] text-muted">{rowHeader}</th>
            {colLabels.map((l) => <th key={l} className="num px-1.5 py-1 text-center text-[11px] font-medium text-muted">{l}</th>)}
          </tr>
        </thead>
        <tbody>
          {values.map((row, i) => (
            <tr key={rowLabels[i]}>
              <th className={clsx("whitespace-nowrap px-1.5 py-1 text-left font-medium", monoRows ? "num text-[11px] text-muted" : "text-[12px] text-fg-2")}>{rowLabels[i]}</th>
              {row.map((v, j) => {
                const isHi = highlight && highlight[0] === i && highlight[1] === j;
                return (
                  <td key={j} onClick={onCellClick ? () => onCellClick(i, j) : undefined}
                    title={`${rowLabels[i]} · ${colLabels[j]}: ${format(v)}`}
                    className={clsx("num rounded-[3px] px-1.5 py-[6px] text-center font-medium text-fg transition-shadow hover:shadow-[inset_0_0_0_1px_var(--fg-2)]", isHi && "font-semibold", onCellClick && "cursor-pointer")}
                    style={{ background: color(v === null ? null : v - c, scale === "column" ? colMax[j] : tableMax), boxShadow: isHi ? "inset 0 0 0 1.5px var(--fg)" : undefined }}>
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
