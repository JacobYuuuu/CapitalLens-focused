/** Types and pure helpers for the macro dashboard. */
export type Period = "1Y" | "2Y" | "5Y" | "10Y" | "Max";
export const PERIODS: Period[] = ["1Y", "2Y", "5Y", "10Y", "Max"];

export interface MacroSource { name: string; url?: string; series_id?: string; retrieved_at?: string; note?: string }
export interface MacroSeries {
  key: string; title: string; group: string; unit: string; description: string; copyright: string | null;
  obs: [string, number][]; available: boolean; unavailable_reason?: string; source?: MacroSource; target_range?: [number, number];
  release: { name: string; link?: string; last_release: string | null; next_release: string | null } | null;
  stats?: { last_date: string; last: number; prior: number | null; year_ago: number | null; change_1y: number | null };
}
export interface MacroOut {
  series: MacroSeries[]; fred_key_configured: boolean; errors: string[]; generated_at: string;
  curve: { available: boolean; unavailable_reason?: string; tenors: { label: string; years: number }[]; snapshots: { label: string; date: string; yields: Record<string, number | null> }[]; source?: MacroSource };
  recessions: { periods: [string, string][]; source: string; note: string };
}

const YEARS: Record<Period, number> = { "1Y": 1, "2Y": 2, "5Y": 5, "10Y": 10, Max: 500 };

/** Observations within the period, measured back from the series' own last date. */
export function windowObs(obs: [string, number][], p: Period): [string, number][] {
  if (!obs.length) return obs;
  const last = new Date(obs[obs.length - 1][0] + "T00:00:00Z");
  const start = new Date(Date.UTC(last.getUTCFullYear() - YEARS[p], last.getUTCMonth(), last.getUTCDate())).toISOString().slice(0, 10);
  return obs.filter(([d]) => d >= start);
}

/** "4.14%", "+0.37pp", "$72.10", "52.3". Missing -> "—". */
export function fmtMacro(v: number | null | undefined, unit: string, signed = false, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  const sign = signed && v > 0 ? "+" : "";
  if (unit === "%") return `${sign}${v.toFixed(digits)}%`;
  if (unit === "pp") return `${sign}${v.toFixed(digits)}pp`;
  if (unit === "$/bbl") return `${signed && v > 0 ? "+" : v < 0 ? "-" : ""}$${Math.abs(v).toFixed(digits)}`;
  return `${sign}${v.toFixed(1)}`;
}

const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** Calendar-aligned ticks for a numeric (ms) time axis: years for long spans, months for short. */
export function macroTicks(x0: number, x1: number, target = 7): { ticks: number[]; format: (t: number) => string } {
  if (!(x1 > x0)) return { ticks: [], format: () => "" };
  const a = new Date(x0), b = new Date(x1);
  const months = (b.getUTCFullYear() - a.getUTCFullYear()) * 12 + b.getUTCMonth() - a.getUTCMonth();
  if (months > 30) {
    const span = b.getUTCFullYear() - a.getUTCFullYear();
    const step = [1, 2, 5, 10].find((s) => span / s <= target) ?? 20;
    const ticks: number[] = [];
    for (let y = Math.ceil(a.getUTCFullYear() / step) * step; y <= b.getUTCFullYear(); y += step) {
      const t = Date.UTC(y, 0, 1);
      if (t >= x0 && t <= x1) ticks.push(t);
    }
    return { ticks, format: (t) => String(new Date(t).getUTCFullYear()) };
  }
  const step = [1, 2, 3, 6].find((s) => months / s <= target) ?? 12;
  const ticks: number[] = [];
  for (let m = a.getUTCFullYear() * 12 + a.getUTCMonth() + 1; m <= b.getUTCFullYear() * 12 + b.getUTCMonth(); m++) {
    if (m % step === 0) ticks.push(Date.UTC(Math.floor(m / 12), m % 12, 1));
  }
  return { ticks, format: (t) => { const d = new Date(t); return `${MON[d.getUTCMonth()]} '${String(d.getUTCFullYear()).slice(2)}`; } };
}
