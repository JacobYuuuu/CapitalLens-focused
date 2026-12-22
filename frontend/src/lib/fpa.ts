/** Types and helpers for the FP&A workspace (backend: app/finance/fpa.py, app/fpa_workspace.py). */
import { fin, pct } from "./format";

export interface Dataset { id: string; name: string; units: string; is_demo: boolean; note: string; filename: string | null; rows: number; created_at: string | null }
export interface VarRow {
  key: string; label: string; kind: "revenue" | "cogs" | "opex" | "subtotal"; better: "higher" | "lower"; level: number;
  actual: number; budget: number; variance: number; variance_pct: number | null; profit_impact: number; favorable: boolean | null; material: boolean;
}
export interface Waterfall { start: number; end: number; steps: { key: string; label: string; kind: string; value: number }[]; ties: boolean }
export interface Kpi { key: string; label: string; unit: "money" | "money_small" | "pct" | "count"; better: "higher" | "lower" | "none"; actual: (number | null)[]; budget: (number | null)[] }
export interface Dept {
  department: string; actual: number; budget: number; variance: number; variance_pct: number | null; favorable: boolean | null;
  items: { line_item: string; actual: number; budget: number; variance: number; variance_pct: number | null; personnel: boolean }[];
  headcount_actual: number | null; headcount_budget: number | null; cost_per_fte: number | null;
  monthly_actual: (number | null)[]; monthly_budget: (number | null)[];
}
export interface VrSplit {
  actual_qty: number; budget_qty: number; actual_rate: number; budget_rate: number; actual: number; budget: number; variance: number;
  volume_effect: number; rate_effect: number; volume_profit_impact: number; rate_profit_impact: number; ties: boolean;
}
export interface VolumeRate {
  convention: string; months: string[];
  revenue: (VrSplit & { line: string; quantity: string; rate: string }) | null; revenue_note: string | null;
  personnel: { quantity: string; rate: string; total: VrSplit & { blended_volume_effect: number; blended_rate_effect: number; mix_effect: number }; departments: (VrSplit & { department: string })[]; lines: string[] } | null; personnel_note: string | null;
}
export interface StatementLine { key: string; label: string; kind: string; better: string; level: number; actual: (number | null)[]; budget: (number | null)[] }
export interface Overview {
  dataset: Dataset; months: string[]; actual_months: string[]; last_actual: string; month: string; period: "month" | "quarter" | "ytd"; period_months: string[];
  variance: { months: string[]; rows: VarRow[]; revenue_budget: number }; volume_rate: VolumeRate; material_threshold: number; waterfall: Waterfall; commentary: string[]; departments: Dept[];
  headcount: { available: boolean; months: string[]; departments: { department: string; actual: (number | null)[]; budget: (number | null)[] }[] };
  kpis: { months: string[]; series: Kpi[] }; statement: { months: string[]; last_actual: string; lines: StatementLine[] }; material_rule: string;
}
export interface ForecastLine { key: string; label: string; kind: string; level: number; forecast: number[]; ytd_actual: number; rest_of_year: number | null; full_year_outlook: number | null; full_year_budget: number; outlook_vs_budget: number | null }
export interface Forecast {
  method: string; description: string; horizon: number; lookback: number; months: string[]; history_months: string[];
  history: Record<"total_revenue" | "total_opex" | "operating_profit", number[]>; budget_path: Record<"total_revenue" | "operating_profit", (number | null)[]>;
  lines: ForecastLine[]; fiscal_year: { months: string[]; closed: string[]; remaining: string[] };
  accuracy: { method: string; months: string[]; revenue_mape: number | null; opex_mape: number | null; operating_profit_error_pct_revenue: number | null }[];
}
export interface DeptPlan { name: string; start_headcount: number; hires_per_month: number; attrition_annual: number; cost_per_fte: number; non_personnel_monthly: number; non_personnel_growth: number }
export interface DriverA {
  start_month: string; months: number; revenue_mode: "customers" | "growth"; start_customers: number; new_customers_per_month: number; churn_monthly: number;
  arpu_monthly: number; arpu_growth_annual: number; other_revenue_pct: number; start_revenue_monthly: number; revenue_growth_monthly: number; cogs_pct: number;
  departments: DeptPlan[];
}
export interface Levers { new_customers: number; churn: number; arpu_growth: number; revenue_growth: number; hiring: number }
export interface DriverDefaults { assumptions: DriverA; rationale: Record<string, string>; scenarios: Record<"upside" | "downside", Levers>; units: string; is_demo: boolean }
export interface PlanSummary { revenue: number; cogs: number; gross_profit: number; opex: number; operating_profit: number; gross_margin: number | null; operating_margin: number | null; ending_headcount: number | null; ending_customers: number | null; exit_arr: number; revenue_per_fte: number | null }
export interface Plan {
  months: string[]; customers: (number | null)[]; recurring_revenue: (number | null)[]; other_revenue: (number | null)[]; revenue: number[]; cogs: number[]; gross_profit: number[];
  departments: { name: string; headcount: number[]; personnel: number[]; non_personnel: number[]; total: number[] }[]; opex: number[]; operating_profit: number[]; headcount: number[] | null; summary: PlanSummary;
}
export interface DriverOut { plan: Plan; scenarios: Record<string, { levers: Partial<Levers>; summary: PlanSummary; revenue: number[]; operating_profit: number[] }> }

export const METHOD_LABELS: Record<string, string> = { run_rate: "Run-rate", trend: "Trend", attainment: "Budget × attainment", budget: "Budget" };

export const monthLabel = (m: string) => {
  const [y, mm] = m.split("-").map(Number);
  return `${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][mm - 1]} ${String(y).slice(2)}`;
};

export const fmtKpi = (k: Pick<Kpi, "unit">, v: number | null | undefined) =>
  v === null || v === undefined ? "—" : k.unit === "pct" ? pct(v, 1) : k.unit === "money_small" ? v.toFixed(2) : fin(v, 0);

/** Is the actual better than budget? null when either is missing or the KPI has no direction. */
export const kpiGood = (k: Kpi, a: number | null, b: number | null) =>
  a === null || b === null || k.better === "none" || Math.abs(a - b) < 1e-9 ? null : k.better === "higher" ? a > b : a < b;

export const toBase64 = (file: File) =>
  new Promise<string>((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(",", 2)[1] ?? "");
    r.onerror = () => reject(new Error("Could not read the file."));
    r.readAsDataURL(file);
  });
