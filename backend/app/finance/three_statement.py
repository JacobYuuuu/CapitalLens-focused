"""Integrated three-statement model (income statement, balance sheet, cash flow).

Every balance-sheet line is either driven by an assumption or held constant, and every change in
a balance flows through the cash-flow statement, so the balance sheet balances by construction.
The check is still computed each year and reported, because it catches errors in the wiring.

Per forecast year t:
    Revenue_t        = Revenue_{t-1} x (1 + g_t)
    COGS_t           = Revenue_t x (1 - gross margin_t)
    Opex_t           = Revenue_t x opex %_t             (operating costs excluding D&A; includes SBC)
    EBITDA_t         = Revenue_t - COGS_t - Opex_t
    D&A_t            = existing PP&E run-off + sum over capex vintages of CapEx_v / useful life
    EBIT_t           = EBITDA_t - D&A_t
    Interest exp._t  = r_debt x Debt + r_revolver x Revolver   (average or opening balances)
    Interest inc._t  = r_cash x Cash                            (average or opening balance)
    Taxes_t          = max(0, pre-tax income) x tax rate        (no loss carry-forwards)
    Net income_t     = EBIT - interest expense + interest income - taxes

Working capital: receivables = Revenue x DSO/365, inventory = COGS x DIO/365, payables = COGS x
DPO/365, accrued liabilities and other current items as % of revenue.

Cash flow: CFO = NI + D&A + SBC - change in NWC; CFI = -CapEx; CFF = debt issued - repaid +
revolver draw - repayment - dividends - buybacks. A revolver draws to keep cash at the minimum
and is repaid from cash above it. With average-balance interest the year is solved iteratively
(interest -> net income -> cash -> average balances -> interest) until it converges.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np

DAYS = 365.0


@dataclass
class BaseBalances:
    """The last reported year, mapped to the model's lines. Unmapped amounts sit in the 'other'
    lines so that the opening balance sheet balances exactly."""
    year: int
    revenue: float
    cogs: float
    cash: float
    receivables: float
    inventory: float
    other_current_assets: float
    ppe: float
    goodwill_intangibles: float
    other_assets: float
    payables: float
    accrued: float
    other_current_liabilities: float
    debt: float
    revolver: float
    other_liabilities: float
    equity: float
    shares: float
    da: float = 0.0


@dataclass
class ModelAssumptions:
    revenue_growth: list[float]
    gross_margin: list[float]
    opex_pct: list[float]
    sbc_pct: list[float]
    capex_pct: list[float]
    debt_change: list[float]                 # $M issued (+) or repaid (-) each year
    tax_rate: float
    dso: float
    dio: float
    dpo: float
    accrued_pct: float
    other_ca_pct: float
    other_cl_pct: float
    useful_life: float                       # years, straight-line, new capex
    existing_ppe_life: float                 # years over which opening net PP&E is depreciated
    debt_rate: float
    revolver_rate: float
    cash_rate: float
    min_cash: float
    dividend_payout: float                   # share of positive net income
    buyback_pct: float                       # share of positive net income
    share_price: float | None = None         # buybacks retire shares at this constant price
    interest_on_average: bool = True
    days_basis: str = "cogs"                 # "cogs" or "revenue" (when a company reports no COGS)
    da_method: str = "pct_revenue"           # "pct_revenue" or "waterfall" (straight-line by capex vintage)
    da_pct: list[float] = field(default_factory=list)   # used by "pct_revenue"

    def validate(self) -> None:
        n = len(self.revenue_growth)
        if not 1 <= n <= 10:
            raise ValueError("The forecast must cover 1-10 years.")
        for k in ("gross_margin", "opex_pct", "sbc_pct", "capex_pct", "debt_change"):
            if len(getattr(self, k)) != n:
                raise ValueError(f"'{k}' needs {n} values, one per forecast year.")
        if any(g <= -1 for g in self.revenue_growth):
            raise ValueError("Revenue growth must be above -100%.")
        if not 0 <= self.tax_rate < 1:
            raise ValueError("The tax rate must be between 0% and 100%.")
        if self.useful_life < 1 or self.existing_ppe_life < 1:
            raise ValueError("Useful lives must be at least one year.")
        for k in ("dso", "dio", "dpo", "min_cash", "debt_rate", "revolver_rate", "cash_rate", "dividend_payout", "buyback_pct"):
            if getattr(self, k) < 0:
                raise ValueError(f"'{k}' cannot be negative.")
        if self.days_basis not in ("cogs", "revenue"):
            raise ValueError("days_basis must be 'cogs' or 'revenue'.")
        if self.da_method not in ("pct_revenue", "waterfall"):
            raise ValueError("da_method must be 'pct_revenue' or 'waterfall'.")
        if self.da_method == "pct_revenue" and len(self.da_pct) != n:
            raise ValueError(f"'da_pct' needs {n} values, one per forecast year.")


FORMULAS = {
    "revenue": "Revenue(t-1) x (1 + growth)",
    "cogs": "Revenue x (1 - gross margin)",
    "gross_profit": "Revenue - COGS",
    "opex": "Revenue x operating expense %",
    "ebitda": "Gross profit - operating expenses",
    "da": "Revenue x D&A % (capped at PP&E available), or by vintage: existing PP&E / remaining life + sum(CapEx vintage / useful life)",
    "ebit": "EBITDA - D&A",
    "interest_expense": "Debt rate x debt + revolver rate x revolver (average or opening balances)",
    "interest_income": "Cash rate x cash (average or opening balance)",
    "pretax_income": "EBIT - interest expense + interest income",
    "taxes": "max(0, pre-tax income) x tax rate",
    "net_income": "Pre-tax income - taxes",
    "eps": "Net income / average diluted shares",
    "receivables": "Revenue x DSO / 365",
    "inventory": "COGS x DIO / 365",
    "payables": "COGS x DPO / 365",
    "accrued": "Revenue x accrued liabilities %",
    "other_current_assets": "Revenue x other current assets %",
    "other_current_liabilities": "Revenue x other current liabilities %",
    "ppe": "PP&E(t-1) + CapEx - D&A",
    "debt": "Debt(t-1) + issuance - repayment",
    "revolver": "max(0, Revolver(t-1) - (cash before revolver - minimum cash))",
    "equity": "Equity(t-1) + net income - dividends - buybacks + SBC",
    "cash": "Cash(t-1) + net change in cash",
    "cfo": "Net income + D&A + SBC - change in NWC",
    "change_nwc": "NWC(t) - NWC(t-1), NWC = receivables + inventory + other CA - payables - accrued - other CL",
    "capex": "Revenue x CapEx %",
    "cfi": "-CapEx",
    "dividends": "max(0, net income) x payout ratio",
    "buybacks": "max(0, net income) x buyback %",
    "cff": "Debt change + revolver change - dividends - buybacks",
    "net_change_cash": "CFO + CFI + CFF",
    "ufcf": "EBIT x (1 - tax rate) + D&A - CapEx - change in NWC",
    "balance_check": "Total assets - total liabilities - equity (must be 0)",
}


def _nwc(r: dict) -> float:
    return (r["receivables"] + r["inventory"] + r["other_current_assets"]
            - r["payables"] - r["accrued"] - r["other_current_liabilities"])


def depreciation_schedule(base: BaseBalances, a: ModelAssumptions, capex: list[float], revenue: list[float]) -> dict:
    """D&A per year and the PP&E roll-forward.

    "pct_revenue": D&A = revenue x D&A %, capped so net PP&E cannot fall below zero.
    "waterfall": opening net PP&E runs off evenly over its remaining life, and each year's capex
    is depreciated evenly over the useful life starting in the year it is spent."""
    n = len(capex)
    if a.da_method == "pct_revenue":
        total, ppe = [], base.ppe
        for t in range(n):
            d = min(revenue[t] * a.da_pct[t], ppe + capex[t])
            total.append(d)
            ppe += capex[t] - d
        return {"method": "pct_revenue", "existing": None, "vintages": None, "total": total}
    existing_annual = base.ppe / a.existing_ppe_life if a.existing_ppe_life > 0 else 0.0
    remaining = base.ppe
    existing, vintages = [], [[0.0] * n for _ in range(n)]
    for t in range(n):
        d = min(existing_annual, max(remaining, 0.0))
        remaining -= d
        existing.append(d)
    for v in range(n):
        annual = capex[v] / a.useful_life
        left = capex[v]
        for t in range(v, n):
            d = min(annual, left)
            vintages[v][t] = d
            left -= d
    total = [existing[t] + sum(vintages[v][t] for v in range(n)) for t in range(n)]
    return {"method": "waterfall", "existing": existing, "vintages": vintages, "total": total}


def run_model(base: BaseBalances, a: ModelAssumptions, max_iter: int = 200, tol: float = 1e-9) -> dict:
    a.validate()
    n = len(a.revenue_growth)
    prev = {
        "revenue": base.revenue, "cogs": base.cogs, "cash": base.cash, "receivables": base.receivables,
        "inventory": base.inventory, "other_current_assets": base.other_current_assets, "ppe": base.ppe,
        "goodwill_intangibles": base.goodwill_intangibles, "other_assets": base.other_assets,
        "payables": base.payables, "accrued": base.accrued, "other_current_liabilities": base.other_current_liabilities,
        "debt": base.debt, "revolver": base.revolver, "other_liabilities": base.other_liabilities,
        "equity": base.equity, "shares": base.shares,
    }
    revenue, cogs, capex = [], [], []
    r_prev = base.revenue
    for t in range(n):
        r = r_prev * (1 + a.revenue_growth[t])
        revenue.append(r)
        cogs.append(r * (1 - a.gross_margin[t]))
        capex.append(r * a.capex_pct[t])
        r_prev = r
    dep = depreciation_schedule(base, a, capex, revenue)

    years, rows, iterations = [], [], []
    for t in range(n):
        y = {"year": base.year + t + 1}
        rev, cg = revenue[t], cogs[t]
        y["revenue"] = rev
        y["revenue_growth"] = a.revenue_growth[t]
        y["cogs"] = cg
        y["gross_profit"] = rev - cg
        y["gross_margin"] = a.gross_margin[t]
        y["opex"] = rev * a.opex_pct[t]
        y["ebitda"] = y["gross_profit"] - y["opex"]
        y["da"] = dep["total"][t]
        y["ebit"] = y["ebitda"] - y["da"]
        y["sbc"] = rev * a.sbc_pct[t]
        basis = cg if a.days_basis == "cogs" else rev
        y["receivables"] = rev * a.dso / DAYS
        y["inventory"] = basis * a.dio / DAYS
        y["payables"] = basis * a.dpo / DAYS
        y["accrued"] = rev * a.accrued_pct
        y["other_current_assets"] = rev * a.other_ca_pct
        y["other_current_liabilities"] = rev * a.other_cl_pct
        y["change_nwc"] = _nwc(y) - _nwc(prev)
        y["capex"] = capex[t]
        y["ppe"] = prev["ppe"] + capex[t] - y["da"]
        y["debt"] = prev["debt"] + a.debt_change[t]
        if y["debt"] < -1e-9:
            raise ValueError(f"Debt repayments in {y['year']} exceed the debt outstanding.")
        y["debt_change"] = a.debt_change[t]

        # Solve the year. With opening-balance interest one pass is exact; with average balances
        # the interest <-> cash loop is a contraction (rates/2 < 1), so fixed-point iteration converges.
        cash_end, rev_end = prev["cash"], prev["revolver"]
        it = 0
        for it in range(1, max_iter + 1):
            if a.interest_on_average:
                avg_debt, avg_rev, avg_cash = (prev["debt"] + y["debt"]) / 2, (prev["revolver"] + rev_end) / 2, (prev["cash"] + cash_end) / 2
            else:
                avg_debt, avg_rev, avg_cash = prev["debt"], prev["revolver"], prev["cash"]
            int_exp = a.debt_rate * avg_debt + a.revolver_rate * avg_rev
            int_inc = a.cash_rate * avg_cash
            pretax = y["ebit"] - int_exp + int_inc
            tax = max(pretax, 0.0) * a.tax_rate
            ni = pretax - tax
            div = max(ni, 0.0) * a.dividend_payout
            bb = max(ni, 0.0) * a.buyback_pct
            cfo = ni + y["da"] + y["sbc"] - y["change_nwc"]
            cash_before = prev["cash"] + cfo - capex[t] + a.debt_change[t] - div - bb
            new_rev = max(0.0, prev["revolver"] - (cash_before - a.min_cash))
            new_cash = cash_before + (new_rev - prev["revolver"])
            done = abs(new_cash - cash_end) < tol and abs(new_rev - rev_end) < tol
            cash_end, rev_end = new_cash, new_rev
            if done or not a.interest_on_average:
                break
        iterations.append(it)
        y.update({
            "interest_expense": int_exp, "interest_income": int_inc, "pretax_income": pretax, "taxes": tax,
            "net_income": ni, "dividends": div, "buybacks": bb, "cfo": cfo, "cfi": -capex[t],
            "revolver": rev_end, "revolver_change": rev_end - prev["revolver"], "cash": cash_end,
        })
        y["cff"] = a.debt_change[t] + y["revolver_change"] - div - bb
        y["net_change_cash"] = y["cfo"] + y["cfi"] + y["cff"]
        y["fcf"] = y["cfo"] - capex[t]
        y["ufcf"] = y["ebit"] * (1 - a.tax_rate) + y["da"] - capex[t] - y["change_nwc"]
        y["goodwill_intangibles"] = prev["goodwill_intangibles"]
        y["other_assets"] = prev["other_assets"]
        y["other_liabilities"] = prev["other_liabilities"]
        y["equity_begin"] = prev["equity"]
        y["equity"] = prev["equity"] + ni - div - bb + y["sbc"]
        retired = bb / a.share_price if a.share_price and a.share_price > 0 else 0.0
        y["shares"] = max(prev["shares"] - retired, 1e-9)
        y["eps"] = ni / ((prev["shares"] + y["shares"]) / 2)
        y["total_current_assets"] = y["cash"] + y["receivables"] + y["inventory"] + y["other_current_assets"]
        y["total_assets"] = y["total_current_assets"] + y["ppe"] + y["goodwill_intangibles"] + y["other_assets"]
        y["total_current_liabilities"] = y["payables"] + y["accrued"] + y["other_current_liabilities"] + y["revolver"]
        y["total_liabilities"] = y["total_current_liabilities"] + y["debt"] + y["other_liabilities"]
        y["balance_check"] = y["total_assets"] - y["total_liabilities"] - y["equity"]
        y["cash_check"] = (prev["cash"] + y["net_change_cash"]) - y["cash"]
        y["nwc"] = _nwc(y)
        # ratios
        y["ebitda_margin"] = y["ebitda"] / rev if rev else None
        y["ebit_margin"] = y["ebit"] / rev if rev else None
        y["net_margin"] = ni / rev if rev else None
        y["net_debt"] = y["debt"] + y["revolver"] - y["cash"]
        y["net_debt_to_ebitda"] = y["net_debt"] / y["ebitda"] if y["ebitda"] > 0 else None
        y["interest_coverage"] = y["ebit"] / int_exp if int_exp > 1e-9 else None
        y["roe"] = ni / ((prev["equity"] + y["equity"]) / 2) if (prev["equity"] + y["equity"]) > 0 else None
        years.append(y)
        prev = {k: y[k] for k in prev}

    checks = {
        "max_balance_error": max(abs(y["balance_check"]) for y in years),
        "max_cash_error": max(abs(y["cash_check"]) for y in years),
        "iterations": iterations,
        "converged": all(i < max_iter for i in iterations),
        "revolver_used": any(y["revolver"] > 1e-6 for y in years),
    }
    checks["balanced"] = checks["max_balance_error"] < 1e-6 and checks["max_cash_error"] < 1e-6
    return {"years": years, "depreciation": dep, "checks": checks, "formulas": FORMULAS,
            "assumptions": asdict(a), "base": asdict(base)}


def to_dcf_inputs(base: BaseBalances, a: ModelAssumptions, out: dict) -> dict:
    """Map the model's projections onto the DCF engine's inputs.

    The DCF takes per-year growth, EBIT margin, D&A % and CapEx %, which transfer exactly. It
    models the change in NWC as one percentage of the change in revenue, so that line is
    transferred as the model's total change in NWC divided by its total change in revenue; the
    resulting per-year differences in unlevered FCF are reported, not hidden."""
    ys = out["years"]
    d_rev = ys[-1]["revenue"] - base.revenue
    d_nwc = sum(y["change_nwc"] for y in ys)
    return {
        "base_revenue": base.revenue,
        "revenue_growth": [y["revenue_growth"] for y in ys],
        "ebit_margin": [y["ebit"] / y["revenue"] for y in ys],
        "da_pct": [y["da"] / y["revenue"] for y in ys],
        "capex_pct": [y["capex"] / y["revenue"] for y in ys],
        "nwc_pct": d_nwc / d_rev if abs(d_rev) > 1e-9 else 0.0,
        "tax_rate": a.tax_rate,
        "net_debt": base.debt + base.revolver - base.cash,
        "shares_outstanding": base.shares,
        "base_year": base.year,
    }


def historical_rows(fin: dict) -> list[dict]:
    """Reported years mapped onto the model's lines (None where a line was not reported)."""
    inc, bal, cf = fin["income_statement"], fin["balance_sheet"], fin["cash_flow"]

    def g(src, k, i):
        v = src.get(k)
        return None if v is None or i >= len(v) else v[i]

    out = []
    for i, yr in enumerate(fin["fiscal_years"]):
        b = map_base(fin, i)
        rev = g(inc, "revenue", i)
        cogs = g(inc, "cost_of_revenue", i)
        oi = g(inc, "operating_income", i)
        da = g(cf, "depreciation_amortization", i) or g(inc, "depreciation_amortization", i)
        ebitda = (oi + da) if (oi is not None and da is not None) else None
        gp = g(inc, "gross_profit", i) if g(inc, "gross_profit", i) is not None else ((rev - cogs) if (rev is not None and cogs is not None) else None)
        capex = g(cf, "capital_expenditures", i)
        row = {
            "year": yr, "revenue": rev, "cogs": cogs, "gross_profit": gp,
            "opex": (gp - ebitda) if (gp is not None and ebitda is not None) else None,
            "ebitda": ebitda, "da": da, "ebit": oi,
            "interest_expense": g(inc, "interest_expense", i), "interest_income": g(inc, "interest_income", i),
            "pretax_income": g(inc, "pretax_income", i), "taxes": g(inc, "income_tax", i),
            "net_income": g(inc, "net_income", i), "eps": g(inc, "eps_diluted", i),
            "sbc": g(cf, "stock_based_compensation", i),
            "cfo": g(cf, "operating_cash_flow", i), "capex": (-capex if capex is not None else None),
            "cfi": None, "dividends": (-g(cf, "dividends_paid", i) if g(cf, "dividends_paid", i) is not None else None),
            "buybacks": (-g(cf, "share_repurchases", i) if g(cf, "share_repurchases", i) is not None else None),
            "net_change_cash": g(cf, "net_change_in_cash", i),
            "change_nwc": (-g(cf, "change_in_working_capital", i) if g(cf, "change_in_working_capital", i) is not None else None),
            "fcf": g(cf, "free_cash_flow", i), "shares": g(inc, "shares_diluted", i),
        }
        if b:
            row.update({k: v for k, v in asdict(b).items() if k not in ("year", "revenue", "cogs", "shares", "da")})
            row["total_current_assets"] = b.cash + b.receivables + b.inventory + b.other_current_assets
            row["total_assets"] = row["total_current_assets"] + b.ppe + b.goodwill_intangibles + b.other_assets
            row["total_current_liabilities"] = b.payables + b.accrued + b.other_current_liabilities + b.revolver
            row["total_liabilities"] = row["total_current_liabilities"] + b.debt + b.other_liabilities
            row["balance_check"] = row["total_assets"] - row["total_liabilities"] - row["equity"]
            row["net_debt"] = b.debt - b.cash
        if rev:
            row["revenue_growth"] = (rev / out[-1]["revenue"] - 1) if out and out[-1].get("revenue") else None
            row["gross_margin"] = gp / rev if gp is not None else None
            row["ebitda_margin"] = ebitda / rev if ebitda is not None else None
            row["ebit_margin"] = oi / rev if oi is not None else None
            row["net_margin"] = row["net_income"] / rev if row["net_income"] is not None else None
        out.append(row)
    return out


def map_base(fin: dict, i: int = -1) -> BaseBalances | None:
    """Map one reported year onto BaseBalances. 'Other' lines absorb whatever the named lines
    leave unexplained, so the mapped balance sheet always balances; equity is total assets minus
    total liabilities (so it includes any non-controlling interest)."""
    inc, bal, cf = fin["income_statement"], fin["balance_sheet"], fin["cash_flow"]
    yrs = fin["fiscal_years"]
    i = i if i >= 0 else len(yrs) + i

    def g(src, k, default=None):
        v = src.get(k)
        x = None if v is None or i >= len(v) else v[i]
        return default if x is None else x

    ta = g(bal, "total_assets")
    rev = g(inc, "revenue")
    if ta is None or rev is None:
        return None
    eq = g(bal, "total_equity")
    tl = g(bal, "total_liabilities")
    if tl is None:
        if eq is None:
            return None
        tl = ta - eq
    cash, ar, inv = g(bal, "cash_and_equivalents", 0.0), g(bal, "receivables", 0.0), g(bal, "inventory", 0.0)
    tca = g(bal, "total_current_assets", cash + ar + inv)
    ppe, gw = g(bal, "ppe_net", 0.0), g(bal, "goodwill_intangibles", 0.0)
    ap, acc = g(bal, "accounts_payable", 0.0), g(bal, "accrued_liabilities", 0.0)
    std, ltd = g(bal, "short_term_debt", 0.0), g(bal, "long_term_debt", 0.0)
    tcl = g(bal, "total_current_liabilities", ap + acc + std)
    cogs = g(inc, "cost_of_revenue")
    if cogs is None and g(inc, "gross_profit") is not None:
        cogs = rev - g(inc, "gross_profit")
    da = g(cf, "depreciation_amortization") or g(inc, "depreciation_amortization") or 0.0
    return BaseBalances(
        year=yrs[i], revenue=rev, cogs=cogs if cogs is not None else 0.0, cash=cash, receivables=ar, inventory=inv,
        other_current_assets=tca - cash - ar - inv, ppe=ppe, goodwill_intangibles=gw,
        other_assets=ta - tca - ppe - gw, payables=ap, accrued=acc,
        other_current_liabilities=tcl - ap - acc - std, debt=std + ltd, revolver=0.0,
        other_liabilities=tl - tcl - ltd, equity=ta - tl,
        shares=fin.get("shares_outstanding") or g(inc, "shares_diluted", 0.0), da=da,
    )


def _avg(xs: list) -> float | None:
    v = [x for x in xs if x is not None and np.isfinite(x)]
    return float(np.mean(v)) if v else None


def _clip(x: float, lo: float, hi: float) -> float:
    return float(min(max(x, lo), hi))


def default_assumptions(fin: dict, base: BaseBalances, growth: list[float], capex_pct: float, tax_rate: float,
                        price: float | None, da_pct: float | None = None,
                        ebit_margin: list[float] | None = None) -> tuple[ModelAssumptions, dict]:
    """Starting assumptions from the company's own history (last three years unless noted).
    Revenue growth, CapEx % and the tax rate are the DCF page's defaults, so both models start
    from the same view."""
    inc, bal, cf = fin["income_statement"], fin["balance_sheet"], fin["cash_flow"]
    n = len(growth)
    hist = historical_rows(fin)[-3:]
    has_cogs = base.cogs > 0
    gm = _avg([h["gross_margin"] for h in hist]) if has_cogs else 1.0
    gm = _clip(gm if gm is not None else 1.0, 0.0, 1.0)
    opex = _avg([h["opex"] / h["revenue"] for h in hist if h.get("opex") is not None and h.get("revenue")])
    if opex is None:
        em = _avg([h["ebitda_margin"] for h in hist]) or 0.15
        opex = gm - em
    da_default = da_pct if da_pct is not None else (base.da / base.revenue)
    if ebit_margin is not None:
        # Operating expenses are set so EBIT margin follows the DCF page's margin path exactly.
        opex_path = [gm - m - da_default for m in ebit_margin]
    else:
        opex_path = [opex] * n
    sbc = _avg([h["sbc"] / h["revenue"] for h in hist if h.get("sbc") is not None and h.get("revenue")]) or 0.0
    rev0 = base.revenue
    basis = base.cogs if has_cogs else rev0
    da0 = base.da
    life = _clip(round(2 * base.ppe / da0), 3, 20) if da0 > 0 and base.ppe > 0 else 10.0
    existing_life = _clip(round(base.ppe / da0, 1), 1, 20) if da0 > 0 and base.ppe > 0 else 10.0

    def avg_bal(key_list: list[str]) -> list[float]:
        out = []
        for j in (-1, -2):
            s = 0.0
            for k in key_list:
                v = bal.get(k)
                s += (v[j] if v and len(v) >= -j and v[j] is not None else 0.0)
            out.append(s)
        return out

    debts = avg_bal(["short_term_debt", "long_term_debt"])
    ie = (inc.get("interest_expense") or [None])[-1]
    debt_rate = _clip(ie / np.mean(debts), 0.02, 0.12) if ie and np.mean(debts) > 0 else 0.06
    cashes = avg_bal(["cash_and_equivalents"])
    ii = (inc.get("interest_income") or [None])[-1]
    cash_rate = _clip(ii / np.mean(cashes), 0.0, 0.06) if ii and np.mean(cashes) > 0 else 0.03
    ni3 = [h["net_income"] for h in hist]
    div3 = [h["dividends"] for h in hist]
    bb3 = [h["buybacks"] for h in hist]
    payout = _clip(_avg([d / x for d, x in zip(div3, ni3) if d is not None and x and x > 0]) or 0.0, 0.0, 1.0)
    buyback = _clip(_avg([b / x for b, x in zip(bb3, ni3) if b is not None and x and x > 0]) or 0.0, 0.0, 1.0 - payout)

    a = ModelAssumptions(
        revenue_growth=list(growth), gross_margin=[gm] * n, opex_pct=opex_path, sbc_pct=[sbc] * n,
        capex_pct=[capex_pct] * n, debt_change=[0.0] * n, tax_rate=tax_rate,
        dso=base.receivables / rev0 * DAYS, dio=base.inventory / basis * DAYS if basis else 0.0,
        dpo=base.payables / basis * DAYS if basis else 0.0, accrued_pct=base.accrued / rev0,
        other_ca_pct=base.other_current_assets / rev0, other_cl_pct=base.other_current_liabilities / rev0,
        useful_life=float(life), existing_ppe_life=float(existing_life),
        debt_rate=float(debt_rate), revolver_rate=float(debt_rate) + 0.01, cash_rate=float(cash_rate),
        min_cash=round(min(base.cash, 0.02 * rev0), 1), dividend_payout=payout, buyback_pct=buyback,
        share_price=price, interest_on_average=True, days_basis="cogs" if has_cogs else "revenue",
        da_method="pct_revenue", da_pct=[da_default] * n,
    )
    for k in ("dso", "dio", "dpo", "accrued_pct", "other_ca_pct", "other_cl_pct"):
        v = getattr(a, k)
        setattr(a, k, 0.0 if abs(v) < 1e-9 else v)
    rationale = {
        "revenue_growth": "Same as the DCF page: the 3-year average growth, fading to a mature rate.",
        "gross_margin": "3-year average gross margin." if has_cogs else "No cost of revenue is reported, so all costs sit in operating expenses (gross margin 100%).",
        "opex_pct": ("Set so that EBIT margin (gross margin - opex % - D&A %) follows the DCF page's default margin path: "
                     f"the 3-year average, or for a loss-maker a linear improvement toward 10%. Historical average: {opex:.1%}.")
                    if ebit_margin is not None else "3-year average of operating costs excluding D&A (gross profit - EBITDA) / revenue.",
        "sbc_pct": "3-year average stock-based compensation / revenue: a non-cash cost added back in operating cash flow and credited to equity.",
        "capex_pct": "Same as the DCF page: 3-year average CapEx / revenue.",
        "debt_change": "Debt held flat: maturities are assumed to be refinanced.",
        "working_capital": f"Days and percentages from FY{base.year}, so year 1 starts from the reported balances."
                           + ("" if has_cogs else " Inventory and payable days use revenue because no COGS is reported."),
        "da": "Same as the DCF page: 3-year average D&A / revenue. Switch to the vintage schedule to depreciate CapEx straight-line instead.",
        "useful_life": "New CapEx life = 2 x net PP&E / D&A (net PP&E is roughly half of gross for straight-line assets), capped 3-20 years.",
        "existing_ppe_life": "Opening net PP&E / last D&A: the years until today's assets are fully depreciated at the current rate.",
        "debt_rate": "Last interest expense / average total debt, capped 2-12%. The revolver is 1 point higher.",
        "cash_rate": "Last interest income / average cash, capped 0-6%.",
        "min_cash": "The lower of today's cash and 2% of revenue; the revolver draws below it.",
        "payout": "3-year average dividends and buybacks as a share of net income, together capped at 100%.",
        "share_price": "Buybacks retire shares at today's price, held constant.",
    }
    return a, rationale
