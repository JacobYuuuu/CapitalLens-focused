import type { Num } from "./api";

const isNum = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);

export const pct = (x: Num | undefined, d = 1) => (isNum(x) ? `${(x * 100).toFixed(d)}%` : "—");
export const signedPct = (x: Num | undefined, d = 1) => (isNum(x) ? `${x >= 0 ? "+" : ""}${(x * 100).toFixed(d)}%` : "—");
export const mult = (x: Num | undefined, d = 1) => (isNum(x) ? `${x.toFixed(d)}x` : "NM");
export const usd = (x: Num | undefined, d = 2) => (isNum(x) ? `${x < 0 ? "-" : ""}$${Math.abs(x).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d })}` : "—");
export const num = (x: Num | undefined, d = 0) => (isNum(x) ? x.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }) : "—");
/** Amount in USD millions -> compact $ string */
export const millions = (m: Num | undefined) => {
  if (!isNum(m)) return "—";
  const a = Math.abs(m), s = m < 0 ? "-" : "";
  if (a >= 1e6) return `${s}$${(a / 1e6).toFixed(2)}T`;
  if (a >= 1e3) return `${s}$${(a / 1e3).toFixed(1)}B`;
  return `${s}$${a.toFixed(0)}M`;
};
/** Financial-statement style: thousands separators, negatives in parentheses */
export const fin = (x: Num | undefined, d = 0) => (isNum(x) ? (x < 0 ? `(${num(-x, d)})` : num(x, d)) : "—");
export const compact = (x: Num | undefined) => (isNum(x) ? Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(x) : "—");
export const tone = (x: Num | undefined) => (!isNum(x) ? "text-muted" : x > 0 ? "text-pos" : x < 0 ? "text-neg" : "text-fg");
export const label = (k: string) => {
  const special: Record<string, string> = { roe: "ROE", roa: "ROA", roic: "ROIC", ebitda: "EBITDA", eps_diluted: "Diluted EPS ($)", ppe_net: "PP&E, net", selling_general_admin: "SG&A", research_development: "R&D", da: "D&A", nopat: "NOPAT", ufcf: "Unlevered FCF",
    depreciation_amortization: "Depreciation & amortization", pretax_income: "Pre-tax income", shares_diluted: "Diluted shares (m)",
    capital_expenditures: "Capital expenditures", change_in_working_capital: "Change in working capital", stock_based_compensation: "Stock-based compensation" };
  return special[k] ?? k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
};

const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** Time-axis ticks for ISO dates: month starts on calendar-aligned steps (1/2/3/6/12/24 months)
 * labelled "Aug '26", or evenly spaced days labelled "Aug 12" for short ranges. */
export function timeAxis(dates: string[], target = 7): { ticks: string[]; format: (d: string) => string } {
  if (dates.length < 70) {
    const step = Math.max(1, Math.ceil(dates.length / target));
    return { ticks: dates.filter((_, i) => i % step === 0), format: (d) => `${MON[+d.slice(5, 7) - 1]} ${+d.slice(8, 10)}` };
  }
  const starts = dates.filter((d, i) => i > 0 && d.slice(0, 7) !== dates[i - 1].slice(0, 7));
  const step = [1, 2, 3, 6, 12, 24].find((s) => starts.length / s <= target) ?? 48;
  const ticks = starts.filter((d) => ((+d.slice(0, 4)) * 12 + (+d.slice(5, 7) - 1)) % step === 0);
  return { ticks, format: (d) => `${MON[+d.slice(5, 7) - 1]} '${d.slice(2, 4)}` };
}
