import type { Source } from "@/lib/api";

export type Session = "before_open" | "intraday" | "after_close" | "unknown";
export interface Release { date: string; accepted_et: string | null; session: Session; accession: string | null; url: string | null; index_url: string | null }
export interface Surprise { expected: number; drift: number; n: number; sue: number | null; surprise_pct: number | null }
export interface Reaction { reaction_date: string; ret_1d: number; ret_3d: number | null; bench_1d: number | null; excess_1d: number | null; excess_3d: number | null }

export interface EarningsQuarter {
  label: string; period_end: string; fiscal_year: number; fiscal_quarter: number;
  revenue: number | null; gross_profit: number | null; operating_income: number | null; net_income: number | null; eps_diluted: number | null;
  filed: string | null; form: string | null; filing_url?: string | null; derived: string[];
  gross_margin: number | null; operating_margin: number | null; net_margin: number | null;
  revenue_yoy: number | null; eps_yoy: number | null; net_income_yoy: number | null;
  eps_surprise: Surprise | null; revenue_surprise: Surprise | null; release: Release | null; reaction: Reaction | null;
}

export interface NextRelease { fiscal_year: number; fiscal_quarter: number; date: string | null; session?: Session; status?: "upcoming" | "past_projection"; basis: string }

export interface EarningsOut {
  ticker: string; name: string; fiscal_year_end_month: number; quarters: EarningsQuarter[]; next: NextRelease | null;
  filings: { form: string; filed: string; period: string | null; accession: string; items: string | null; url: string; description: string | null }[];
  benchmark: string | null; as_of: string; is_demo: boolean; source: Source; notes: Record<string, string>;
  summary: { quarters: number; avg_abs_move_1d: number | null; positive_reactions: number; reactions: number; beats_model: number; with_model: number };
}

export interface CalendarOut {
  rows: { ticker: string; name: string; is_demo: boolean; next: NextRelease | null; last_label: string; last_release: string | null; last_reaction: number | null; last_eps_yoy: number | null; last_revenue_yoy: number | null }[];
  skipped: { ticker: string; reason: string }[];
  note: string;
}

export const SESSION_LABEL: Record<Session, string> = { before_open: "Before open", intraday: "During session", after_close: "After close", unknown: "Time unknown" };
export const SESSION_SHORT: Record<Session, string> = { before_open: "BMO", intraday: "Intraday", after_close: "AMC", unknown: "" };

export interface AnnualRow { fiscal_year: number; revenue: number; net_income: number | null; operating_income: number | null; revenue_growth: number | null; net_income_growth: number | null; operating_margin: number | null; net_margin: number | null }

/** Fiscal years with all four quarters reported, summed. */
export function annualize(qs: EarningsQuarter[]): AnnualRow[] {
  const by = new Map<number, EarningsQuarter[]>();
  qs.forEach((q) => by.set(q.fiscal_year, [...(by.get(q.fiscal_year) ?? []), q]));
  const rows: AnnualRow[] = [];
  [...by.entries()].sort((a, b) => a[0] - b[0]).forEach(([fy, list]) => {
    if (list.length !== 4 || list.some((q) => q.revenue === null)) return;
    const sum = (k: "revenue" | "net_income" | "operating_income") => (list.every((q) => q[k] !== null) ? list.reduce((s, q) => s + (q[k] as number), 0) : null);
    const revenue = sum("revenue")!, ni = sum("net_income"), oi = sum("operating_income");
    const prev = rows[rows.length - 1];
    const adj = prev && prev.fiscal_year === fy - 1 ? prev : undefined;
    rows.push({ fiscal_year: fy, revenue, net_income: ni, operating_income: oi,
      revenue_growth: adj && adj.revenue > 0 ? revenue / adj.revenue - 1 : null,
      net_income_growth: adj && ni !== null && adj.net_income && adj.net_income > 0 ? ni / adj.net_income - 1 : null,
      operating_margin: oi !== null ? oi / revenue : null, net_margin: ni !== null ? ni / revenue : null });
  });
  return rows;
}
