/** Client-side screen evaluation. Mirrors backend `finance/screener.py`: a missing value
 * never passes a numeric filter, and an empty threshold is not a filter. */
import type { Num } from "./api";
import { millions, mult, num, pct, usd } from "./format";

export interface ScreenField { key: string; label: string; group: string; fmt: "money" | "pct" | "mult" | "num" | "text"; description: string; higher_is_better: boolean | null; pit: boolean }
export interface Filter { field: string; op?: ">=" | "<=" | ">" | "<"; value: number | string[] | null }
export type ScreenRow = { ticker: string; name: string; sector: string | null; industry: string | null; price: number; as_of: string; is_demo: boolean; dcf_error?: string } & Record<string, Num | string | boolean | undefined | null>;

const isNum = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const CMP = { ">=": (a: number, b: number) => a >= b, "<=": (a: number, b: number) => a <= b, ">": (a: number, b: number) => a > b, "<": (a: number, b: number) => a < b };

export function passes(row: ScreenRow, filters: Filter[], fields: Record<string, ScreenField>): boolean {
  return filters.every((f) => {
    const v = row[f.field];
    if (fields[f.field]?.fmt === "text") {
      const allowed = Array.isArray(f.value) ? f.value : [];
      return !allowed.length || (typeof v === "string" && allowed.map((a) => a.toLowerCase()).includes(v.toLowerCase()));
    }
    if (!isNum(f.value)) return true;
    return isNum(v) && CMP[f.op ?? ">="](v, f.value);
  });
}

export function applyScreen(rows: ScreenRow[], filters: Filter[], fields: Record<string, ScreenField>) {
  const kept = rows.filter((r) => passes(r, filters, fields));
  const missing: Record<string, number> = {};
  for (const f of filters) {
    if (fields[f.field]?.fmt === "text" || !isNum(f.value)) continue;
    const n = rows.filter((r) => !isNum(r[f.field])).length;
    if (n) missing[f.field] = n;
  }
  return { kept, missing };
}

/** How a threshold is typed: percentages in %, market values in $bn, multiples as-is. */
export function inputScale(f: ScreenField | undefined): { factor: number; unit: string } {
  if (!f) return { factor: 1, unit: "" };
  if (f.fmt === "pct") return { factor: 0.01, unit: "%" };
  if (f.key === "market_cap" || f.key === "enterprise_value") return { factor: 1000, unit: "bn" };
  if (f.fmt === "money") return { factor: 1, unit: "$" };
  if (f.fmt === "mult") return { factor: 1, unit: "x" };
  return { factor: 1, unit: "" };
}

export function fmtField(f: ScreenField, v: unknown): string {
  if (f.fmt === "text") return typeof v === "string" && v ? v : "—";
  if (!isNum(v)) return "—";
  if (f.key === "market_cap" || f.key === "enterprise_value") return millions(v);
  if (f.fmt === "pct") return pct(v);
  if (f.fmt === "mult") return mult(v);
  if (f.fmt === "money") return usd(v);
  return num(v, 2);
}

/** CSV with raw values (fractions for percentages, USD millions for market values); blank = unavailable. */
export function csvFor(cols: { key: string; label: string }[], rows: ScreenRow[]): string {
  const esc = (x: unknown) => {
    if (x === null || x === undefined || (typeof x === "number" && !Number.isFinite(x))) return "";
    const s = String(x);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [cols.map((c) => esc(c.label)).join(","), ...rows.map((r) => cols.map((c) => esc(r[c.key])).join(","))].join("\n");
}
