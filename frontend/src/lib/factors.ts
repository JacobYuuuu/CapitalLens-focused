import type { Source } from "@/lib/api";

export type FactorModel = "capm" | "ff3" | "carhart" | "ff5" | "ff6";
export type FactorKey = "MKT" | "SMB" | "HML" | "RMW" | "CMA" | "MOM";

export interface FactorCoef {
  term: "alpha" | FactorKey; label: string; description?: string; coef: number; se: number; t: number; p: number;
  annualized: boolean; factor_mean_annual?: number; factor_vol_annual?: number;
}

export interface FactorOut {
  subject: { label: string; tickers: string[]; weights: Record<string, number> };
  model: FactorModel; model_name: string; frequency: "daily" | "monthly"; periods_per_year: number;
  start: string; end: string; observations: number; hac_lags: number;
  coefficients: FactorCoef[];
  r2: number; adj_r2: number; residual_vol: number; total_vol: number; avg_excess_return: number; avg_rf: number;
  contributions: Record<string, number>;
  variance_share: Record<string, number | null>;
  cumulative: { date: string; actual: number; factors: number; alpha_resid: number }[];
  rolling?: ({ date: string; alpha: number; r2: number } & Partial<Record<FactorKey, number>>)[];
  rolling_window?: number;
  comparison: { model: FactorModel; name: string; r2: number; adj_r2: number; alpha: number; alpha_t: number; alpha_p: number; residual_vol: number }[];
  holdings: { ticker: string; weight: number; r2: number; alpha: number; betas: Partial<Record<FactorKey, number>>; t: Partial<Record<FactorKey, number>> }[];
  factor_info: Record<FactorKey, { label: string; description: string }>;
  models: Record<FactorModel, string>;
  is_demo: boolean; source: Source; factor_data_end: string; limitations: string[];
}

export interface FactorSettings {
  source: "company" | "portfolio"; portfolioId: number | null; model: FactorModel; frequency: "daily" | "monthly"; lookback: number;
}

/** Conventional significance stars: *** p<0.01, ** p<0.05, * p<0.10. */
export function stars(p: number): string {
  return p < 0.01 ? "***" : p < 0.05 ? "**" : p < 0.1 ? "*" : "";
}
