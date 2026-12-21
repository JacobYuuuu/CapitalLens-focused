export type Rating = "buy" | "hold" | "sell" | "none";
export interface Scenario { name: string; target: number | null; probability: number; narrative: string }

export interface DcfSnapshot {
  kind: "dcf"; ticker: string; imported_at: string; origin: string; is_demo: boolean; source: string | null;
  value_per_share: number; current_price: number | null; upside: number | null; enterprise_value: number; equity_value: number; terminal_value_share: number;
  assumptions: { wacc: number; terminal_method: string; terminal_growth: number; exit_multiple: number; revenue_growth: number[]; ebit_margin: number[]; tax_rate: number; base_year: number };
  scenarios: { name: string; value_per_share: number | null; probability: number | null }[];
  probability_weighted_value: number | null;
}

export interface CompsSnapshot {
  kind: "comps"; ticker: string; imported_at: string; is_demo: boolean; peers: string[]; skipped: string[]; current_price: number | null;
  blended_implied_price: number | null; blended_upside: number | null;
  implied: { label: string; peer_median: number | null; target_multiple: number | null; implied_price_median: number | null; low: number | null; high: number | null }[];
}

export interface ThesisContent {
  rating: Rating; horizon_months: number; sections: Record<string, string>; scenarios: Scenario[];
  imports: { dcf: DcfSnapshot | null; comps: CompsSnapshot | null };
}

export interface ThesisSummary { id: number; ticker: string; title: string; rating: Rating; version: number; weighted_target: number | null; horizon_months: number; updated_at: string; is_demo: boolean }

export interface ThesisDetail extends ThesisSummary {
  content: ThesisContent; created_at: string; current_price: number | null;
  weighted: { value: number | null; probability_sum: number; issue: string | null }; upside: number | null;
  history: { version: number; note: string; created_at: string; rating: Rating; weighted_target: number | null; price_at_save: number | null }[];
  sections_meta: { key: string; label: string; prompt: string }[];
  changed?: boolean;
}

export interface Revision { version: number; note: string; created_at: string; price_at_save: number | null; content: ThesisContent; weighted: ThesisDetail["weighted"] }

export const RATING_LABEL: Record<Rating, string> = { buy: "Buy", hold: "Hold", sell: "Sell", none: "Not rated" };

/** Client-side mirror of the server rule: defined only with every target set and probabilities summing to 100%. */
export function weighted(scenarios: Scenario[]): { value: number | null; sum: number; issue: string | null } {
  const sum = scenarios.reduce((s, x) => s + x.probability, 0);
  const missing = scenarios.filter((s) => s.target === null).map((s) => s.name);
  if (missing.length) return { value: null, sum, issue: `No target for ${missing.join(", ")}.` };
  if (Math.abs(sum - 1) > 1e-6) return { value: null, sum, issue: `Probabilities add up to ${Math.round(sum * 100)}%, not 100%.` };
  return { value: scenarios.reduce((s, x) => s + (x.target as number) * x.probability, 0), sum, issue: null };
}
