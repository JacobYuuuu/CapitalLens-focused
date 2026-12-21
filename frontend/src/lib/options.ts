import type { Source } from "@/lib/api";

export type LegKind = "call" | "put" | "stock";
export interface OptLeg { kind: LegKind; qty: number; strike: number | null; premium: number | null }
export interface Greeks { delta: number; gamma: number; theta: number; vega: number; rho: number }

export interface OptDefaults {
  risk_free_rate: number;
  multiplier: number;
  templates: Record<string, { name: string; view: string }>;
  assumptions: string[];
  underlying: null | {
    ticker: string; spot: number; as_of: string; hist_vol: number | null; dividend_yield: number | null;
    is_demo: boolean; source: Source; strike_step: number;
  };
}

export interface OptInputs { spot: number; days: number; vol: number; rate: number; div_yield: number }

export interface OptState extends OptInputs {
  forTicker: string | null;
  template: string;
  legs: OptLeg[];
}

export interface OptLegOut {
  kind: LegKind; qty: number; strike: number | null; units: number; model_price: number; price_used: number;
  premium_overridden: boolean; cash_flow: number; greeks: Greeks; position_greeks: Greeks; moneyness: number | null;
}

export interface OptOut {
  net_cost: number; is_debit: boolean; legs: OptLegOut[]; greeks: Greeks; breakevens: number[];
  max_profit: number | null; max_loss: number | null; profit_unbounded: boolean; loss_unbounded: boolean;
  prob_profit: number | null;
  payoff: { price: number; expiry: number; today?: number; half?: number }[];
  decay: { days: number; pnl: number; theta: number }[];
  range: [number, number];
  inputs: OptInputs & { years: number };
  assumptions: string[];
}

export interface IvOut { implied_vol: number; check_price: number; greeks: Greeks }

export const GREEKS: { key: keyof Greeks; label: string; hint: string; digits: number }[] = [
  { key: "delta", label: "Delta", hint: "Change in value for a $1 rise in the underlying.", digits: 2 },
  { key: "gamma", label: "Gamma", hint: "Change in delta for a $1 rise in the underlying.", digits: 3 },
  { key: "theta", label: "Theta /day", hint: "Change in value after one calendar day, all else equal.", digits: 2 },
  { key: "vega", label: "Vega /vol pt", hint: "Change in value for a 1 percentage-point rise in volatility.", digits: 2 },
  { key: "rho", label: "Rho /1%", hint: "Change in value for a 1 percentage-point rise in the risk-free rate.", digits: 2 },
];

/** Short description of a leg, e.g. "Sell 1 × 105 call" or "Buy 100 shares". */
export function legLabel(l: Pick<OptLeg, "kind" | "qty" | "strike">): string {
  const side = l.qty >= 0 ? "Buy" : "Sell";
  const n = Math.abs(l.qty);
  if (l.kind === "stock") return `${side} ${n} share${n === 1 ? "" : "s"}`;
  return `${side} ${n} × ${l.strike ?? "?"} ${l.kind}`;
}

/** Signed dollar amount with an explicit sign, used for P&L. */
export function signedUsd(x: number | null | undefined, d = 0): string {
  if (x === null || x === undefined || !Number.isFinite(x)) return "—";
  const s = Math.abs(x).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
  return `${x > 0 ? "+" : x < 0 ? "−" : ""}$${s}`;
}
