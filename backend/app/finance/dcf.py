"""Unlevered free-cash-flow DCF model.

Per projection year t (t = 1..N):
    Revenue_t  = Revenue_{t-1} x (1 + g_t)
    EBIT_t     = Revenue_t x EBIT margin_t
    NOPAT_t    = EBIT_t x (1 - tax rate)
    D&A_t      = Revenue_t x D&A %_t
    CapEx_t    = Revenue_t x CapEx %_t
    dNWC_t     = (Revenue_t - Revenue_{t-1}) x NWC % of incremental revenue
    UFCF_t     = NOPAT_t + D&A_t - CapEx_t - dNWC_t
    PV_t       = UFCF_t / (1 + WACC)^(t - 0.5 if mid-year else t)

Terminal value:
    Perpetuity growth: TV = UFCF_N x (1 + g) / (WACC - g)          (requires WACC > g)
    Exit multiple:     TV = EBITDA_N x EV/EBITDA multiple
    PV(TV) = TV / (1 + WACC)^T, where T = N, except T = N - 0.5 for the perpetuity method under the
    mid-year convention.

Why the two methods are discounted differently under the mid-year convention: the Gordon formula
values a stream that keeps arriving in the middle of each year (N + 0.5, N + 1.5, ...), so the value
it produces sits at N - 0.5. An exit multiple prices the business at a point in time, the end of
year N, so it is discounted the full N years. (Wall Street Prep, Breaking Into Wall Street and FE
Training all teach this; a minority of models also discount the exit value at N - 0.5, which is
why it is listed as a convention in docs/walkthrough.md.) Without the mid-year convention both use N.

Enterprise value = sum(PV_t) + PV(TV)
Equity value     = Enterprise value - net debt     (net debt = total debt - cash)
Value per share  = Equity value / diluted shares outstanding
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace

import numpy as np


@dataclass
class DCFAssumptions:
    base_revenue: float
    revenue_growth: list[float]
    ebit_margin: list[float]
    tax_rate: float
    da_pct: list[float]
    capex_pct: list[float]
    nwc_pct: float
    wacc: float
    terminal_growth: float
    exit_multiple: float
    net_debt: float
    shares_outstanding: float
    current_price: float | None = None
    terminal_method: str = "perpetuity"          # "perpetuity" | "exit_multiple"
    mid_year: bool = False
    base_year: int = 2025

    def validate(self) -> None:
        n = len(self.revenue_growth)
        if n == 0 or n > 10:
            raise ValueError("Projection period must be 1-10 years.")
        for name in ("ebit_margin", "da_pct", "capex_pct"):
            if len(getattr(self, name)) != n:
                raise ValueError(f"'{name}' must have {n} values (one per projection year).")
        if self.base_revenue <= 0:
            raise ValueError("Base revenue must be positive.")
        if self.shares_outstanding <= 0:
            raise ValueError("Shares outstanding must be positive.")
        if not 0 <= self.tax_rate < 1:
            raise ValueError("Tax rate must be between 0% and 100%.")
        if self.wacc <= 0:
            raise ValueError("WACC must be positive.")
        if self.terminal_method not in ("perpetuity", "exit_multiple"):
            raise ValueError("terminal_method must be 'perpetuity' or 'exit_multiple'.")
        if self.wacc >= 1:
            raise ValueError("WACC must be below 100%.")
        if any(g <= -1 for g in self.revenue_growth):
            raise ValueError("Revenue growth must be above -100% in every year.")
        if any(not -1 < m < 1 for m in self.ebit_margin):
            raise ValueError("EBIT margin must be between -100% and 100%.")
        if any(x < 0 for x in self.da_pct + self.capex_pct):
            raise ValueError("D&A and CapEx percentages cannot be negative.")
        if not -1 < self.nwc_pct < 1:
            raise ValueError("Working capital must be between -100% and 100% of incremental revenue.")
        if self.terminal_method == "perpetuity" and self.terminal_growth >= self.wacc:
            raise ValueError("Terminal growth must be below WACC for the perpetuity-growth method "
                             "(otherwise the Gordon growth formula diverges).")
        if self.terminal_method == "exit_multiple" and self.exit_multiple <= 0:
            raise ValueError("The exit multiple must be positive.")


@dataclass
class ScenarioShift:
    name: str
    growth_shift: float = 0.0          # added to every year's revenue growth
    margin_shift: float = 0.0          # added to every year's EBIT margin
    wacc_shift: float = 0.0
    terminal_growth_shift: float = 0.0
    exit_multiple_shift: float = 0.0
    probability: float = 0.0


DEFAULT_SCENARIOS = [
    ScenarioShift("Bear", -0.04, -0.03, 0.01, -0.005, -3.0, 0.25),
    ScenarioShift("Base", 0.0, 0.0, 0.0, 0.0, 0.0, 0.50),
    ScenarioShift("Bull", 0.03, 0.02, -0.005, 0.005, 2.0, 0.25),
]
# The margin shifts above (-3 / +2 percentage points) are sized for a business earning about 15%: a 20% cut
# in the bear case. Below that margin they shrink in proportion, so the bear case stays a 20% cut instead of
# wiping out a thin margin (-3 pp would take a 3.8% retailer to 0.8%, far outside anything it has reported).
MARGIN_SHIFT_REFERENCE = 0.15


def margin_shift_scale(ebit_margin: list[float]) -> float:
    """Factor applied to the default scenario margin shifts, from the final projected (steady-state) margin:
    1 at or above MARGIN_SHIFT_REFERENCE, margin / reference below it. A projection that never turns a
    profit keeps the full shifts, because there is no positive margin to protect."""
    m = ebit_margin[-1]
    return 1.0 if m <= 0 or m >= MARGIN_SHIFT_REFERENCE else m / MARGIN_SHIFT_REFERENCE


def default_scenarios(a: "DCFAssumptions") -> list[ScenarioShift]:
    """The bear / base / bull shifts for this company: DEFAULT_SCENARIOS with margin shifts scaled to its margin."""
    k = margin_shift_scale(a.ebit_margin)
    return [replace(s, margin_shift=round(s.margin_shift * k, 6)) for s in DEFAULT_SCENARIOS]


def scenario_rationale(a: "DCFAssumptions") -> str:
    m, k = a.ebit_margin[-1], margin_shift_scale(a.ebit_margin)
    if k == 1.0:
        return "Margin shifts of -3 / +2 percentage points, sized for a margin of 15% or more."
    bear, bull = (s.margin_shift for s in default_scenarios(a) if s.name in ("Bear", "Bull"))
    return (f"Margin shifts scaled to the {m:.1%} margin: {bear * 100:+.2f} / {bull * 100:+.2f} percentage points "
            f"(the -3 / +2 points used at 15% or more, x {k:.2f}), so the bear case is a 20% cut, not a wipe-out.")


def discount_factor(wacc: float, t: float) -> float:
    return 1 / (1 + wacc) ** t


def gordon_terminal_value(fcf_n: float, wacc: float, g: float) -> float:
    if g >= wacc:
        raise ValueError("Terminal growth must be below WACC.")
    return fcf_n * (1 + g) / (wacc - g)


def implied_perpetual_growth(tv: float, fcf_n: float, wacc: float) -> float | None:
    """Solve TV = FCF(1+g)/(WACC-g) for g:  g = (TV x WACC - FCF) / (TV + FCF)."""
    denom = tv + fcf_n
    return None if denom == 0 else (tv * wacc - fcf_n) / denom


def tv_discount_period(a: "DCFAssumptions") -> float:
    """Years over which the terminal value is discounted (see the module docstring)."""
    n = len(a.revenue_growth)
    return n - 0.5 if a.mid_year and a.terminal_method == "perpetuity" else float(n)


TV_SHARE_WARNING = 0.85        # terminal value above this share of EV
LONG_RUN_GROWTH_CAP = 0.04     # terminal growth above long-run nominal GDP growth


def _warnings(a: "DCFAssumptions", last: dict, tv: float, ev: float, equity: float, implied_g: float | None) -> list[str]:
    """Plain-language flags for results that are valid arithmetic but deserve a second look."""
    out = []
    if last["ufcf"] <= 0 and a.terminal_method == "perpetuity":
        out.append(f"Final-year free cash flow is {last['ufcf']:,.1f}, so the perpetuity terminal value is "
                   f"{'negative' if last['ufcf'] < 0 else 'zero'}: the model assumes the company never turns cash positive. "
                   "Raise the final-year margin, or use the exit-multiple method.")
    if a.terminal_method == "exit_multiple" and last["ebitda"] <= 0:
        out.append("Final-year EBITDA is not positive, so an EV/EBITDA exit multiple is not meaningful.")
    if ev > 0 and tv * discount_factor(a.wacc, tv_discount_period(a)) / ev > TV_SHARE_WARNING:
        out.append(f"More than {TV_SHARE_WARNING:.0%} of enterprise value comes from the terminal value; "
                   "the result depends mostly on WACC and the terminal assumptions (see the sensitivity grids).")
    if a.terminal_method == "perpetuity" and a.terminal_growth > LONG_RUN_GROWTH_CAP:
        out.append(f"Terminal growth of {a.terminal_growth:.1%} is above long-run nominal GDP growth (about 2-4%); "
                   "no company can outgrow the economy forever.")
    if a.terminal_method == "exit_multiple" and implied_g is not None and implied_g > LONG_RUN_GROWTH_CAP:
        out.append(f"The exit multiple implies perpetual growth of {implied_g:.1%}, above long-run nominal GDP growth; "
                   "the multiple may be optimistic for a mature company.")
    if equity <= 0:
        out.append("Net debt exceeds enterprise value, so the modelled equity value is not positive; "
                   "a negative value per share is not a price target.")
    return out


def run_dcf(a: DCFAssumptions) -> dict:
    a.validate()
    n = len(a.revenue_growth)
    rows = []
    prev_rev = a.base_revenue
    sum_pv = 0.0
    for i in range(n):
        t = i + 1
        rev = prev_rev * (1 + a.revenue_growth[i])
        ebit = rev * a.ebit_margin[i]
        nopat = ebit * (1 - a.tax_rate)
        da = rev * a.da_pct[i]
        capex = rev * a.capex_pct[i]
        d_nwc = (rev - prev_rev) * a.nwc_pct
        fcf = nopat + da - capex - d_nwc
        period = t - 0.5 if a.mid_year else t
        df = discount_factor(a.wacc, period)
        pv = fcf * df
        sum_pv += pv
        rows.append({
            "year": a.base_year + t, "t": t, "discount_period": period,
            "revenue": rev, "revenue_growth": a.revenue_growth[i], "ebit": ebit,
            "ebit_margin": a.ebit_margin[i], "taxes": ebit * a.tax_rate, "nopat": nopat,
            "da": da, "capex": capex, "change_nwc": d_nwc, "ebitda": ebit + da,
            "ufcf": fcf, "discount_factor": df, "pv_ufcf": pv,
            "formulas": {
                "revenue": f"{prev_rev:,.1f} x (1 + {a.revenue_growth[i]:.2%}) = {rev:,.1f}",
                "ebit": f"{rev:,.1f} x {a.ebit_margin[i]:.2%} = {ebit:,.1f}",
                "nopat": f"{ebit:,.1f} x (1 - {a.tax_rate:.2%}) = {nopat:,.1f}",
                "da": f"{rev:,.1f} x {a.da_pct[i]:.2%} = {da:,.1f}",
                "capex": f"{rev:,.1f} x {a.capex_pct[i]:.2%} = {capex:,.1f}",
                "change_nwc": f"({rev:,.1f} - {prev_rev:,.1f}) x {a.nwc_pct:.2%} = {d_nwc:,.1f}",
                "ufcf": f"{nopat:,.1f} + {da:,.1f} - {capex:,.1f} - {d_nwc:,.1f} = {fcf:,.1f}",
                "discount_factor": f"1 / (1 + {a.wacc:.2%})^{period:g} = {df:.4f}",
                "pv_ufcf": f"{fcf:,.1f} x {df:.4f} = {pv:,.1f}",
            },
        })
        prev_rev = rev

    last = rows[-1]
    # Both terminal methods are always computed so they can cross-check each other.
    tv_perp = gordon_terminal_value(last["ufcf"], a.wacc, a.terminal_growth) if a.terminal_growth < a.wacc else None
    tv_exit = last["ebitda"] * a.exit_multiple
    tv = tv_perp if a.terminal_method == "perpetuity" else tv_exit
    t_tv = tv_discount_period(a)
    df_tv = discount_factor(a.wacc, t_tv)
    pv_tv = tv * df_tv
    ev = sum_pv + pv_tv
    equity = ev - a.net_debt
    per_share = equity / a.shares_outstanding
    price = a.current_price if a.current_price and a.current_price > 0 else None
    upside = None if price is None else per_share / price - 1

    # Cross-check on one timing basis. Under the mid-year convention the Gordon value sits at N - 0.5 and
    # the exit value at N, so each is rolled half a year before it is compared with the other.
    half = (1 + a.wacc) ** 0.5 if a.mid_year else 1.0
    implied_mult = (tv_perp * half / last["ebitda"]) if tv_perp is not None and last["ebitda"] > 0 else None
    implied_g = implied_perpetual_growth(tv_exit / half, last["ufcf"], a.wacc)

    if a.terminal_method == "perpetuity":
        tv_formula = (f"{last['ufcf']:,.1f} x (1 + {a.terminal_growth:.2%}) / "
                      f"({a.wacc:.2%} - {a.terminal_growth:.2%}) = {tv:,.1f}")
    else:
        tv_formula = f"{last['ebitda']:,.1f} x {a.exit_multiple:.2f}x = {tv:,.1f}"

    return {
        "assumptions": asdict(a),
        "projections": rows,
        "sum_pv_fcf": sum_pv,
        "terminal_value": tv,
        "terminal_discount_period": t_tv,
        "pv_terminal_value": pv_tv,
        "terminal_value_share_of_ev": pv_tv / ev if ev else None,
        "enterprise_value": ev,
        "net_debt": a.net_debt,
        "equity_value": equity,
        "value_per_share": per_share,
        "current_price": price,
        "upside": upside,
        "cross_check": {
            "perpetuity_tv": tv_perp,
            "exit_multiple_tv": tv_exit,
            "implied_exit_multiple": implied_mult,
            "implied_perpetual_growth": implied_g,
            "timing_note": ("Mid-year convention: the perpetuity value (at year N - 0.5) is rolled forward half a year "
                            "before it is compared with the exit-multiple value (at year N).") if a.mid_year else None,
        },
        "warnings": _warnings(a, last, tv, ev, equity, implied_g),
        "formulas": {
            "terminal_value": tv_formula,
            "pv_terminal_value": f"{tv:,.1f} / (1 + {a.wacc:.2%})^{t_tv:g} = {pv_tv:,.1f}",
            "enterprise_value": f"{sum_pv:,.1f} + {pv_tv:,.1f} = {ev:,.1f}",
            "equity_value": f"{ev:,.1f} - {a.net_debt:,.1f} (net debt) = {equity:,.1f}",
            "value_per_share": f"{equity:,.1f} / {a.shares_outstanding:,.2f} = {per_share:,.2f}",
            "upside": (f"{per_share:,.2f} / {price:,.2f} - 1 = {upside:.2%}" if upside is not None else None),
            "implied_exit_multiple": (f"{tv_perp:,.1f}" + (f" x (1 + {a.wacc:.2%})^0.5" if a.mid_year else "")
                                      + f" / {last['ebitda']:,.1f} = {implied_mult:.2f}x") if implied_mult is not None else None,
            "implied_perpetual_growth": (f"({tv_exit / half:,.1f} x {a.wacc:.2%} - {last['ufcf']:,.1f}) / "
                                         f"({tv_exit / half:,.1f} + {last['ufcf']:,.1f}) = {implied_g:.2%}") if implied_g is not None else None,
        },
    }


def _value(a: DCFAssumptions) -> float | None:
    try:
        return run_dcf(a)["value_per_share"]
    except ValueError:
        return None


def sensitivity(a: DCFAssumptions, wacc_step: float = 0.005, second_step: float | None = None, size: int = 5) -> dict:
    """Value per share across a WACC x (terminal growth | exit multiple) grid."""
    half = size // 2
    waccs = [round(a.wacc + (i - half) * wacc_step, 6) for i in range(size)]
    if a.terminal_method == "perpetuity":
        step = second_step or 0.005
        seconds = [round(a.terminal_growth + (j - half) * step, 6) for j in range(size)]
        key = "terminal_growth"
    else:
        step = second_step or 1.0
        seconds = [round(a.exit_multiple + (j - half) * step, 6) for j in range(size)]
        key = "exit_multiple"
    grid = [[_value(replace(a, wacc=w, **{key: s})) for s in seconds] for w in waccs]
    return {"wacc": waccs, "second_axis": key, "second_values": seconds, "values": grid}


def apply_scenario(a: DCFAssumptions, s: ScenarioShift) -> DCFAssumptions:
    return replace(
        a,
        revenue_growth=[g + s.growth_shift for g in a.revenue_growth],
        ebit_margin=[m + s.margin_shift for m in a.ebit_margin],
        wacc=a.wacc + s.wacc_shift,
        terminal_growth=a.terminal_growth + s.terminal_growth_shift,
        exit_multiple=max(0.0, a.exit_multiple + s.exit_multiple_shift),
    )


def scenarios(a: DCFAssumptions, shifts: list[ScenarioShift] | None = None) -> dict:
    shifts = shifts or default_scenarios(a)
    out = []
    for s in shifts:
        sa = apply_scenario(a, s)
        try:
            r = run_dcf(sa)
            out.append({**asdict(s), "value_per_share": r["value_per_share"], "enterprise_value": r["enterprise_value"],
                        "upside": r["upside"], "error": None})
        except ValueError as e:
            out.append({**asdict(s), "value_per_share": None, "enterprise_value": None, "upside": None, "error": str(e)})
    probs = [s["probability"] for s in out if s["value_per_share"] is not None]
    weighted = None
    if probs and abs(sum(probs) - 1) < 1e-6:
        weighted = sum(s["probability"] * s["value_per_share"] for s in out if s["value_per_share"] is not None)
    return {"scenarios": out, "probability_weighted_value": weighted,
            "note": None if weighted is not None else "Scenario probabilities must sum to 100% for a weighted value."}


# --------------------------------------------------------------- reverse DCF
REVERSE_GROWTH_RANGE = (-0.30, 0.60)


def implied_growth(a: DCFAssumptions, price: float | None = None, lo: float = REVERSE_GROWTH_RANGE[0],
                   hi: float = REVERSE_GROWTH_RANGE[1], tol: float = 1e-7) -> dict:
    """Reverse DCF: the constant annual revenue growth over the projection period at which the model's
    value per share equals the market price, with every other input (margins, reinvestment, WACC,
    terminal assumptions) held as entered.

    Value per share is not guaranteed to rise with growth: when each extra dollar of revenue needs more
    capex and working capital than it earns, faster growth destroys value. So the solver scans the range
    on a grid for a sign change of V(g) - price, then bisects inside the first bracket it finds."""
    price = price if price is not None else a.current_price
    n = len(a.revenue_growth)
    base_cagr = float(np.prod([1 + g for g in a.revenue_growth]) ** (1 / n) - 1)
    out = {"available": False, "price": price, "projection_years": n, "base_growth_cagr": base_cagr,
           "search_range": [lo, hi], "held_constant": ["EBIT margin path", "D&A and CapEx % of revenue", "working capital %",
                                                       "tax rate", "WACC", "terminal assumptions", "net debt", "shares"]}
    if not price or price <= 0:
        return {**out, "reason": "A positive market price is needed to solve for implied growth."}

    def f(g: float) -> float | None:
        v = _value(replace(a, revenue_growth=[g] * n))
        return None if v is None else v - price

    grid = [lo + (hi - lo) * k / 90 for k in range(91)]
    vals = [f(g) for g in grid]
    bracket = None
    for (g0, v0), (g1, v1) in zip(zip(grid, vals), zip(grid[1:], vals[1:])):
        if v0 is None or v1 is None:
            continue
        if v0 == 0:
            bracket = (g0, g0)
            break
        if v0 * v1 < 0:
            bracket = (g0, g1)
            break
    if bracket is None:
        finite = [(g, v) for g, v in zip(grid, vals) if v is not None]
        if not finite:
            return {**out, "reason": "The model is invalid across the whole growth range (check the terminal inputs)."}
        v_lo, v_hi = finite[0][1] + price, finite[-1][1] + price
        side = "above" if min(v_lo, v_hi) > price else "below"
        return {**out, "reason": (f"No constant growth rate between {lo:.0%} and {hi:.0%} reaches the price of ${price:,.2f}: "
                                  f"the model value runs from ${v_lo:,.2f} to ${v_hi:,.2f}, always {side} it.")}
    a0, b0 = bracket
    fa = f(a0)
    for _ in range(200):
        if b0 - a0 < tol:
            break
        mid = (a0 + b0) / 2
        fm = f(mid)
        if fm is None:
            break
        if (fm < 0) == (fa < 0):
            a0, fa = mid, fm
        else:
            b0 = mid
    g = (a0 + b0) / 2
    solved = run_dcf(replace(a, revenue_growth=[g] * n))
    sign_changes = sum(1 for v0, v1 in zip(vals, vals[1:]) if v0 is not None and v1 is not None and v0 * v1 < 0)
    return {**out, "available": True, "implied_growth": g, "gap_vs_base": g - base_cagr,
            "value_at_implied_growth": solved["value_per_share"],
            "final_year_revenue": solved["projections"][-1]["revenue"],
            "base_final_year_revenue": run_dcf(a)["projections"][-1]["revenue"],
            "multiple_solutions": sign_changes > 1,
            "formula": (f"Solve V(g) = ${price:,.2f} for a constant growth g: V({g:.2%}) = ${solved['value_per_share']:,.2f}; "
                        f"revenue {a.base_revenue:,.1f} x (1 + {g:.2%})^{n} = {solved['projections'][-1]['revenue']:,.1f}")}


# --------------------------------------------------------------- default assumptions
def _clip(x: float, lo: float, hi: float) -> float:
    return float(min(hi, max(lo, x)))


def _ratios(nums, dens, sign: float = 1.0) -> list[float]:
    """sign * n / d for each year where both values were reported and d != 0 (missing years skipped)."""
    return [sign * n / d for n, d in zip(nums, dens) if n is not None and d]


HISTORICAL_GROWTH_BOUNDS = (-0.05, 0.35)   # starting growth is the 3-year average, clipped to this range


NWC_ITEMS = "receivables + inventory - payables - accrued liabilities"


def _operating_nwc_ratios(bal: dict, rev: list, n_years: int = 3) -> list[float]:
    """Operating working capital as a share of revenue for each of the last n_years, from the balance sheet.

    Operating NWC = receivables + inventory - accounts payable - accrued liabilities. Cash, marketable
    securities and debt are left out: they are financing items, valued through net debt. The cash-flow
    statement's working-capital line is not used, because year-to-year changes are volatile and, in live
    mode, that line is derived as a residual that also carries deferred taxes and one-off items."""
    def item(k: str, i: int) -> float | None:
        v = bal.get(k)
        return v[i] if v and i < len(v) else None
    out = []
    for i in range(max(0, len(rev) - n_years), len(rev)):
        ar, ap = item("receivables", i), item("accounts_payable", i)
        if not rev[i] or rev[i] <= 0 or (ar is None and ap is None):
            continue           # a year without revenue or without either core item says nothing
        nwc = (ar or 0) + (item("inventory", i) or 0) - (ap or 0) - (item("accrued_liabilities", i) or 0)
        out.append(nwc / rev[i])
    return out


def _nwc_rationale(avg: float | None, pct: float, n: int) -> str:
    if avg is None:
        return "Receivables and payables are not reported in the filings; 5.0% of revenue assumed - review this input."
    base = (f"Operating working capital ({NWC_ITEMS}) averaged {avg:.1%} of revenue over the last {n} year{'s' if n != 1 else ''}, "
            f"so each $1 of new revenue ties up {pct * 100:.1f} cents.")
    if avg < 0:
        return (f"Operating working capital ({NWC_ITEMS}) averaged {avg:.1%} of revenue over the last {n} year{'s' if n != 1 else ''}. "
                "Set to 0% rather than assuming growth releases cash indefinitely (Damodaran's convention); "
                "enter a negative value to model it.")
    if pct < avg:
        return base.replace(f"ties up {pct * 100:.1f} cents.", f"would tie up {avg * 100:.1f} cents; bounded to {pct:.0%}.")
    return base


def default_assumptions(fin: dict, price: float, shares: float, wacc: float, years: int = 5,
                        terminal_growth: float = 0.025) -> tuple[DCFAssumptions, dict]:
    """Derive starting assumptions from reported history. Every default is computed from the
    company's own statements and returned with the rationale shown in the UI."""
    inc, bal, cf = fin["income_statement"], fin["balance_sheet"], fin["cash_flow"]
    rev = inc["revenue"]
    last3 = slice(-3, None)
    growth_hist = [rev[i] / rev[i - 1] - 1 for i in range(1, len(rev)) if rev[i - 1] and rev[i] is not None]
    g0 = _clip(float(np.mean(growth_hist[-3:])) if growth_hist else 0.05, *HISTORICAL_GROWTH_BOUNDS)
    # linear fade from recent growth toward a mature rate (2x terminal growth) by the final year
    g_end = max(terminal_growth * 2, min(g0, 0.06))
    growth = [g0 + (g_end - g0) * i / max(1, years - 1) for i in range(years)]

    margins = _ratios(inc["operating_income"][last3], rev[last3])
    m = float(np.mean(margins)) if margins else 0.1
    # loss-making companies: assume margins improve linearly toward 10% (documented assumption)
    margin = [m] * years if m > 0.02 else [m + (0.10 - m) * (i + 1) / years for i in range(years)]

    da = cf.get("depreciation_amortization") or inc.get("depreciation_amortization") or [0] * len(rev)
    da_hist = _ratios(da[last3], rev[last3])
    da_pct = _clip(float(np.mean(da_hist)), 0.0, 0.3) if da_hist else 0.03
    capex = cf.get("capital_expenditures") or [0] * len(rev)
    capex_hist = _ratios(capex[last3], rev[last3], -1.0)
    capex_pct = _clip(float(np.mean(capex_hist)), 0.0, 0.4) if capex_hist else 0.04

    nwc_hist = _operating_nwc_ratios(bal, rev)
    nwc_avg = float(np.mean(nwc_hist)) if nwc_hist else None
    # Negative working capital (customers pay before suppliers are paid) would make every extra dollar
    # of revenue release cash forever; following Damodaran, the default floors it at zero.
    nwc_pct = _clip(nwc_avg, 0.0, 0.4) if nwc_avg is not None else 0.05

    taxes = [t / p for t, p in zip(inc.get("income_tax", [])[last3], inc.get("pretax_income", [])[last3]) if t is not None and p and p > 0]
    tax = _clip(float(np.mean(taxes)) if taxes else 0.21, 0.10, 0.30)

    debt = (bal.get("short_term_debt", [0])[-1] or 0) + (bal.get("long_term_debt", [0])[-1] or 0)
    cash = bal.get("cash_and_equivalents", [0])[-1] or 0
    # Current trading EV / EBITDA, from the latest reported year (not from projected margins).
    op_now = inc["operating_income"][-1]
    da_now = da[-1] if da[-1] is not None else rev[-1] * da_pct
    ebitda_now = op_now + da_now if op_now is not None else None
    ev_now = price * shares + debt - cash
    raw_mult = ev_now / ebitda_now if ebitda_now and ebitda_now > 0 else None
    exit_mult = _clip(raw_mult, 6.0, 30.0) if raw_mult is not None else 15.0

    a = DCFAssumptions(
        base_revenue=rev[-1], revenue_growth=growth, ebit_margin=margin, tax_rate=tax,
        da_pct=[da_pct] * years, capex_pct=[capex_pct] * years, nwc_pct=nwc_pct, wacc=wacc,
        terminal_growth=terminal_growth, exit_multiple=round(exit_mult, 1), net_debt=debt - cash,
        shares_outstanding=shares, current_price=price, base_year=fin["fiscal_years"][-1],
    )
    rationale = {
        "revenue_growth": f"Starts at the 3-year average historical growth ({g0:.1%}, capped to [{HISTORICAL_GROWTH_BOUNDS[0]:.0%}, {HISTORICAL_GROWTH_BOUNDS[1]:.0%}]) and fades linearly to {g_end:.1%}.",
        "ebit_margin": f"3-year average operating margin ({m:.1%})" + ("" if m > 0.02 else ", improving linearly to 10% (loss-making today)."),
        "tax_rate": f"3-year average effective tax rate, bounded to [10%, 30%] ({tax:.1%}).",
        "da_pct": (f"3-year average D&A / revenue ({da_pct:.1%})." + (f" Averaged over the {len(da_hist)} year(s) the filer reported." if 0 < len(da_hist) < 3 else "")
                   if da_hist else "D&A is not reported in the filings; 3.0% of revenue assumed - review this input."),
        "capex_pct": (f"3-year average capital expenditures / revenue ({capex_pct:.1%})." if capex_hist
                      else "Capital expenditures are not reported in the filings; 4.0% of revenue assumed - review this input."),
        "nwc_pct": _nwc_rationale(nwc_avg, nwc_pct, len(nwc_hist)),
        "exit_multiple": (f"Current trading EV/EBITDA: EV {ev_now:,.0f} / FY{fin['fiscal_years'][-1]} EBITDA {ebitda_now:,.0f} = {raw_mult:.1f}x"
                          + (f", bounded to [6x, 30x] ({exit_mult:.1f}x)." if exit_mult != raw_mult else ".")
                          if raw_mult is not None else "EBITDA is not positive, so the current multiple is not meaningful; 15.0x assumed - review this input."),
        "terminal_growth": f"{terminal_growth:.1%}: a long-run nominal GDP-like rate; should not exceed long-term economic growth.",
        "net_debt": f"Total debt {debt:,.0f} less cash {cash:,.0f} from the latest balance sheet.",
    }
    return a, rationale
