/** Types and helpers for the strategy backtester page. */
import type { Filter } from "./screener";

export interface BtDefaults { is_demo: boolean; universe: string[]; benchmark: string; strategies: { id: string; name: string }[]; screen_fields: string[]; frequencies: string[]; data_start: string; risk_free_rate: number; max_tickers: number }
export interface BtRequest { strategy: string; tickers: string[]; benchmark: string; start: string; end: string; initial_capital: number; rebalance: string; cost_bps: number; max_weight: number; cash_weight: number; cash_rate: number; top_n: number; fast: number; slow: number; filters: Filter[] }
export interface BtTrade { date: string; ticker: string; side: "BUY" | "SELL"; value: number; price: number; weight_after: number }
type N = number | null;
export interface BacktestOut {
  config: BtRequest & { strategy_name: string }; benchmark: string; universe: string[]; skipped: { ticker: string; reason: string }[];
  is_demo: boolean; reliability: string; warnings: string[]; limitations: string[]; sources: { name: string; note: string }[];
  metrics: {
    start: string; end: string; years: number; initial_capital: number; final_value: number; benchmark_final_value: number;
    cumulative_return: number; benchmark_cumulative_return: number; annualized_return: number; benchmark_annualized_return: number;
    annualized_volatility: number; benchmark_volatility: number; sharpe_ratio: N; sortino_ratio: N; beta: N; alpha_annualized: number;
    tracking_error: number; information_ratio: N; correlation_to_benchmark: N; observations: number; risk_free_rate: number;
    max_drawdown: number; benchmark_max_drawdown: number; max_drawdown_peak: string; max_drawdown_trough: string; max_drawdown_recovery: string | null;
    calmar_ratio: N; annual_turnover: number; rebalances: number; trades: number; total_costs: number; average_holdings: number;
    average_cash_weight: number; positive_months: N; best_month: N; worst_month: N;
  };
  equity: { date: string; portfolio: number; benchmark: number; drawdown: number; benchmark_drawdown: number; cash_weight: number; holdings: number }[];
  rolling: { date: string; ret: number; bench_ret: number; vol: number; sharpe: number; beta: number }[];
  monthly: { year: number; month: number; portfolio: number; benchmark: N }[];
  annual: { year: number; portfolio: number; benchmark: number; partial: boolean }[];
  trades: BtTrade[]; trade_count: number;
}

/** Labels for the point-in-time screen fields; pct = entered in %, bn = entered in $ billions. */
export const BT_FIELDS: Record<string, { label: string; pct?: boolean; bn?: boolean }> = {
  market_cap: { label: "Market cap", bn: true }, pe: { label: "P/E" }, ps: { label: "P/S" }, pb: { label: "P/B" },
  fcf_yield: { label: "FCF yield", pct: true }, dividend_yield: { label: "Div. yield", pct: true },
  revenue_growth: { label: "Rev growth", pct: true }, eps_growth: { label: "EPS growth", pct: true },
  operating_margin: { label: "Op margin", pct: true }, net_margin: { label: "Net margin", pct: true }, roe: { label: "ROE", pct: true },
  debt_to_equity: { label: "Debt/Equity" }, beta: { label: "Beta" }, volatility: { label: "Volatility", pct: true },
  momentum_12_1: { label: "Mom 12-1", pct: true }, return_6m: { label: "6M return", pct: true }, return_1y: { label: "1Y return", pct: true },
};

export const fmtBt = (v: N | undefined, d = 2) => (v === null || v === undefined || !Number.isFinite(v) ? "—" : v.toFixed(d));
