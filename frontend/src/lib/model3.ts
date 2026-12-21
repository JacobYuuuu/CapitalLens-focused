import type { Num, Source } from "./api";

export interface Model3Assumptions {
  revenue_growth: number[]; gross_margin: number[]; opex_pct: number[]; sbc_pct: number[]; capex_pct: number[]; debt_change: number[];
  tax_rate: number; dso: number; dio: number; dpo: number; accrued_pct: number; other_ca_pct: number; other_cl_pct: number;
  useful_life: number; existing_ppe_life: number; debt_rate: number; revolver_rate: number; cash_rate: number; min_cash: number;
  dividend_payout: number; buyback_pct: number; share_price: number | null; interest_on_average: boolean;
  days_basis: "cogs" | "revenue"; da_method: "pct_revenue" | "waterfall"; da_pct: number[];
}

export interface Base { year: number; revenue: number; cogs: number; cash: number; ppe: number; debt: number; equity: number; shares: number; da: number }

export interface Model3Defaults {
  ticker: string; assumptions: Model3Assumptions; base: Base; rationale: Record<string, string>; wacc: number;
  terminal_growth: number; exit_multiple: number; current_price: number | null; is_demo: boolean; source: Source; notes: string[];
}

export type Row = Record<string, Num> & { year: number };

export interface DcfTransfer {
  base_revenue: number; revenue_growth: number[]; ebit_margin: number[]; da_pct: number[]; capex_pct: number[];
  nwc_pct: number; tax_rate: number; net_debt: number; shares_outstanding: number; base_year: number;
}

export interface Model3Out {
  ticker: string; historical: Row[]; years: Row[];
  depreciation: { method: "pct_revenue" | "waterfall"; existing: number[] | null; vintages: number[][] | null; total: number[] };
  checks: { max_balance_error: number; max_cash_error: number; iterations: number[]; converged: boolean; revolver_used: boolean; balanced: boolean };
  formulas: Record<string, string>; dcf_transfer: DcfTransfer;
  transfer_check: { dcf_ufcf?: number[]; model_ufcf?: number[]; differences?: number[]; max_abs_difference?: number; max_relative_difference?: number; value_per_share?: number; error: string | null };
  is_demo: boolean; source: Source; notes: string[];
}

/** One-time hand-off from the three-statement model to the DCF page (sessionStorage, per ticker). */
export const DCF_IMPORT_KEY = (t: string) => `cl.dcf.import.${t}`;
export interface DcfImport { at: string; from: string; inputs: DcfTransfer }
