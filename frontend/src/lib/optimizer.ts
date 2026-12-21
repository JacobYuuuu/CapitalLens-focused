/** Types for the portfolio optimizer page. */
export interface OptSettings {
  source: "saved" | "custom"; portfolioId: number | null; tickers: string; lookback: number; model: "historical" | "capm" | "custom";
  custom: Record<string, number>; shrinkage: number; minWeight: number; maxWeight: number; allowShort: boolean; maxShort: number;
  rf: number | null; targetReturn: number | null; targetVol: number | null; bootstrap: boolean;
}
export interface OptPortfolio {
  id: string; name: string; note: string; weights: number[]; expected_return: number; volatility: number; sharpe: number | null;
  risk_contributions: number[]; effective_n: number; diversification_ratio: number | null; max_weight: number;
}
export interface OptAsset { ticker: string; expected_return: number; historical_return: number; volatility: number; beta: number | null; first_date: string }
export interface OptOut {
  tickers: string[]; is_demo: boolean; benchmark: string; window: { start: string; end: string; days: number };
  assets: OptAsset[]; correlation: (number | null)[][]; portfolios: OptPortfolio[]; errors: { id: string; name: string; error: string }[];
  frontier: { expected_return: number; volatility: number; weights: number[] }[];
  bootstrap: { draws: number; mean?: number[]; p05?: number[]; p95?: number[]; zero_share?: number[] };
  assumptions: { risk_free_rate: number; return_model: string; shrinkage: number; lower: number; upper: number; equity_risk_premium: number; lookback_years: number };
  notes: string[]; limitations: string[]; source: string;
}

/** Fixed colour per portfolio (identity follows the portfolio, never its rank). */
export const PORTFOLIO_COLORS: Record<string, string> = {
  max_sharpe: "var(--s1)", min_variance: "var(--s2)", risk_parity: "var(--s3)", equal_weight: "var(--s4)",
  current: "var(--s5)", target_return: "var(--s6)", target_volatility: "var(--s6)",
};
