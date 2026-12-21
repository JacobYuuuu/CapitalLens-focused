"""Leveraged buyout model.

Transaction (at close, end of the base year):
    Entry EV           = entry EV/EBITDA x LTM EBITDA
    Uses               = entry EV + transaction fees (% of EV) + financing fees (% of new debt) + minimum cash
    Sources            = each debt tranche (x LTM EBITDA) + sponsor equity (the balancing item)

Each holding year t:
    EBITDA_t           = Revenue_t x EBITDA margin_t
    EBIT_t             = EBITDA_t - D&A_t
    Cash interest_t    = sum(rate_i x balance_i)          (opening or average balances)
    Fee amortization_t = financing fees / holding years   (non-cash, tax-deductible)
    Net income_t       = (EBIT - cash interest - fee amortization) x (1 - tax), no tax if negative
    FCF_t              = net income + D&A + fee amortization - CapEx - change in NWC
    Mandatory repay    = amortization % x original principal (capped at the balance)
    Revolver           = drawn when cash would fall below the minimum; repaid first from any excess
    Cash sweep         = sweep % x cash above the minimum after mandatory repayment and revolver
                         repayment, applied to prepayable tranches in order of seniority

Exit (end of the final year):
    Exit EV            = exit multiple x EBITDA_N
    Exit equity        = exit EV - debt_N - revolver_N + cash_N
    MOIC               = exit equity / sponsor equity;  IRR = MOIC^(1/N) - 1 (one investment, one exit)

Value creation (adds up exactly to exit equity - sponsor equity):
    EBITDA growth x entry multiple + (exit - entry multiple) x EBITDA_N + debt repaid + cash built - fees
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class Tranche:
    name: str
    multiple: float               # x LTM EBITDA
    rate: float                   # cash interest rate
    amortization: float = 0.0     # mandatory repayment per year, % of original principal
    sweep: bool = False           # can be prepaid from excess cash


@dataclass
class LBOAssumptions:
    ltm_revenue: float
    ltm_ebitda: float
    entry_multiple: float
    exit_multiple: float
    revenue_growth: list[float]
    ebitda_margin: list[float]
    da_pct: float
    capex_pct: float
    nwc_pct: float                       # change in NWC as % of change in revenue
    tax_rate: float
    tranches: list[Tranche] = field(default_factory=list)
    transaction_fee_pct: float = 0.02    # of entry EV
    financing_fee_pct: float = 0.025     # of new debt
    min_cash: float = 0.0
    sweep_pct: float = 1.0
    revolver_rate: float = 0.075
    interest_on_average: bool = False
    base_year: int = 2025

    def __post_init__(self):
        self.tranches = [t if isinstance(t, Tranche) else Tranche(**t) for t in self.tranches]

    @property
    def years(self) -> int:
        return len(self.revenue_growth)

    def validate(self) -> None:
        if not 1 <= self.years <= 10:
            raise ValueError("The holding period must be 1-10 years.")
        if len(self.ebitda_margin) != self.years:
            raise ValueError("Give one EBITDA margin per holding year.")
        if self.ltm_ebitda <= 0:
            raise ValueError("An LBO needs positive LTM EBITDA to size debt and price the deal.")
        if self.entry_multiple <= 0 or self.exit_multiple <= 0:
            raise ValueError("Entry and exit multiples must be positive.")
        if not 0 <= self.tax_rate < 1:
            raise ValueError("The tax rate must be between 0% and 100%.")
        if not 0 <= self.sweep_pct <= 1:
            raise ValueError("The cash sweep must be between 0% and 100%.")
        for t in self.tranches:
            if t.multiple < 0 or t.rate < 0 or not 0 <= t.amortization <= 1:
                raise ValueError(f"Tranche '{t.name}': leverage and rate must be positive, amortization 0-100%.")


def sources_and_uses(a: LBOAssumptions) -> dict:
    ev = a.entry_multiple * a.ltm_ebitda
    debt = [t.multiple * a.ltm_ebitda for t in a.tranches]
    total_debt = sum(debt)
    tx_fees = a.transaction_fee_pct * ev
    fin_fees = a.financing_fee_pct * total_debt
    uses = {"Purchase enterprise value": ev, "Transaction fees": tx_fees, "Financing fees": fin_fees, "Cash to balance sheet": a.min_cash}
    total_uses = sum(uses.values())
    equity = total_uses - total_debt
    sources = {t.name: d for t, d in zip(a.tranches, debt)}
    sources["Sponsor equity"] = equity
    return {"uses": uses, "sources": sources, "total_uses": total_uses, "total_sources": sum(sources.values()),
            "entry_ev": ev, "total_debt": total_debt, "sponsor_equity": equity, "transaction_fees": tx_fees,
            "financing_fees": fin_fees, "debt_by_tranche": debt}


def irr(cash_flows: list[float], lo: float = -0.99, hi: float = 10.0) -> float | None:
    """IRR by bisection on NPV (cash flows at t = 0, 1, ...). None if NPV does not change sign."""
    def npv(r):
        return sum(cf / (1 + r) ** i for i, cf in enumerate(cash_flows))
    f_lo, f_hi = npv(lo), npv(hi)
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = npv(mid)
        if abs(f_mid) < 1e-12:
            return mid
        if f_lo * f_mid < 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2


def run_lbo(a: LBOAssumptions, max_iter: int = 200, tol: float = 1e-9) -> dict:
    a.validate()
    su = sources_and_uses(a)
    n = a.years
    fee_amort = su["financing_fees"] / n
    bal = list(su["debt_by_tranche"])
    original = list(su["debt_by_tranche"])
    cash = a.min_cash
    revolver = 0.0
    rev_prev = a.ltm_revenue
    rows, iterations = [], []
    for t in range(n):
        rev = rev_prev * (1 + a.revenue_growth[t])
        ebitda = rev * a.ebitda_margin[t]
        da = rev * a.da_pct
        ebit = ebitda - da
        capex = rev * a.capex_pct
        d_nwc = (rev - rev_prev) * a.nwc_pct
        opening = list(bal)
        mand = [min(original[i] * tr.amortization, opening[i]) for i, tr in enumerate(a.tranches)]

        # Average-balance interest depends on the sweep, which depends on interest: iterate.
        closing = [opening[i] - mand[i] for i in range(len(opening))]
        rev_close = revolver
        it = 0
        for it in range(1, max_iter + 1):
            avg = a.interest_on_average
            basis = [(o + c) / 2 for o, c in zip(opening, closing)] if avg else opening
            interest = [tr.rate * b for tr, b in zip(a.tranches, basis)]
            rev_interest = a.revolver_rate * ((revolver + rev_close) / 2 if avg else revolver)
            pretax = ebit - sum(interest) - rev_interest - fee_amort
            tax = max(pretax, 0.0) * a.tax_rate
            ni = pretax - tax
            fcf = ni + da + fee_amort - capex - d_nwc
            excess = cash + fcf - sum(mand) - a.min_cash
            if excess < 0:                       # draw the revolver to keep minimum cash
                new_rev, sweep_pool = revolver - excess, 0.0
            else:                                # repay the revolver first, then sweep
                repay = min(revolver, excess)
                new_rev, sweep_pool = revolver - repay, (excess - repay) * a.sweep_pct
            sweep = [0.0] * len(opening)
            for i, tr in enumerate(a.tranches):
                if tr.sweep and sweep_pool > 0:
                    pay = min(sweep_pool, opening[i] - mand[i])
                    sweep[i] = pay
                    sweep_pool -= pay
            new_closing = [opening[i] - mand[i] - sweep[i] for i in range(len(opening))]
            done = (max((abs(x - y) for x, y in zip(new_closing, closing)), default=0.0) < tol
                    and abs(new_rev - rev_close) < tol)
            closing, rev_close = new_closing, new_rev
            if done or not avg:
                break
        iterations.append(it)
        cash_end = cash + fcf - sum(mand) - sum(sweep) + (rev_close - revolver)
        rows.append({
            "year": a.base_year + t + 1, "revenue": rev, "revenue_growth": a.revenue_growth[t], "ebitda": ebitda,
            "ebitda_margin": a.ebitda_margin[t], "da": da, "ebit": ebit, "interest": sum(interest),
            "interest_by_tranche": interest, "fee_amortization": fee_amort, "pretax_income": pretax, "taxes": tax,
            "revolver_interest": rev_interest,
            "net_income": ni, "capex": capex, "change_nwc": d_nwc, "fcf": fcf,
            "mandatory": mand, "sweep": sweep, "repaid": sum(mand) + sum(sweep),
            "opening_debt": opening, "closing_debt": closing, "revolver_opening": revolver, "revolver": rev_close,
            "revolver_change": rev_close - revolver, "total_debt": sum(closing) + rev_close, "cash": cash_end,
            "net_debt": sum(closing) + rev_close - cash_end,
            "leverage": (sum(closing) + rev_close - cash_end) / ebitda if ebitda > 0 else None,
            "interest_coverage": ebitda / (sum(interest) + rev_interest) if (sum(interest) + rev_interest) > 1e-9 else None,
        })
        rows[-1]["interest"] += rev_interest
        bal, cash, rev_prev, revolver = closing, cash_end, rev, rev_close

    last = rows[-1]
    exit_ev = a.exit_multiple * last["ebitda"]
    exit_equity = exit_ev - last["total_debt"] + last["cash"]
    eq0 = su["sponsor_equity"]
    moic = exit_equity / eq0 if eq0 > 0 else None
    flows = [-eq0] + [0.0] * (n - 1) + [exit_equity]
    irr_v = irr(flows) if eq0 > 0 and exit_equity > 0 else None
    bridge = {
        "EBITDA growth": (last["ebitda"] - a.ltm_ebitda) * a.entry_multiple,
        "Multiple expansion": (a.exit_multiple - a.entry_multiple) * last["ebitda"],
        "Debt repaid": su["total_debt"] - last["total_debt"],
        "Cash built": last["cash"] - a.min_cash,
        "Fees": -(su["transaction_fees"] + su["financing_fees"]),
    }
    entry_lev = su["total_debt"] / a.ltm_ebitda
    checks = {
        "sources_equal_uses": abs(su["total_sources"] - su["total_uses"]) < 1e-6,
        "debt_non_negative": all(b >= -1e-9 for r in rows for b in r["closing_debt"]),
        "revolver_years": [r["year"] for r in rows if r["revolver"] > 1e-6],
        "peak_revolver": max(r["revolver"] for r in rows),
        "min_cash_kept": all(r["cash"] >= a.min_cash - 1e-6 for r in rows),
        "bridge_ties": abs(sum(bridge.values()) - (exit_equity - eq0)) < 1e-6,
        "iterations": iterations,
        "warnings": [],
    }
    w = checks["warnings"]
    if eq0 <= 0:
        w.append("Debt and fees cover the whole price: sponsor equity is zero or negative, so returns are undefined.")
    elif eq0 / su["total_uses"] < 0.25:
        w.append(f"Sponsor equity is {eq0 / su['total_uses']:.0%} of the capital structure; lenders usually require 30-50%.")
    elif eq0 / su["total_uses"] > 0.8:
        w.append(f"Sponsor equity is {eq0 / su['total_uses']:.0%} of the capital structure: little leverage, so this is close to an all-equity purchase.")
    if entry_lev > 7:
        w.append(f"Opening leverage of {entry_lev:.1f}x EBITDA is above the ~6-7x that leveraged-loan markets usually allow.")
    cov = rows[0]["interest_coverage"]
    if cov is not None and cov < 2:
        w.append(f"Year-1 interest coverage is {cov:.1f}x EBITDA; below about 2x the debt would be hard to service.")
    if checks["revolver_years"]:
        w.append(f"Free cash flow does not cover interest and mandatory repayments: the revolver is drawn in "
                 f"{', '.join(map(str, checks['revolver_years']))} (peak ${checks['peak_revolver']:,.0f}m).")
    if a.exit_multiple > 20:
        w.append(f"An exit at {a.exit_multiple:.1f}x EBITDA assumes buyers still pay a high-growth multiple; "
                 "returns are very sensitive to it (see the sensitivity tables).")
    if exit_equity <= 0:
        w.append("Exit equity is zero or negative: the sponsor loses its whole investment.")
    return {
        "sources_uses": su, "years": rows, "tranches": [asdict(t) for t in a.tranches],
        "exit": {"ebitda": last["ebitda"], "multiple": a.exit_multiple, "enterprise_value": exit_ev, "debt": last["total_debt"],
                 "cash": last["cash"], "equity_value": exit_equity, "moic": moic, "irr": irr_v, "cash_flows": flows},
        "bridge": bridge, "entry_leverage": entry_lev, "checks": checks,
    }


def sensitivity(a: LBOAssumptions, entry: list[float], exit_: list[float]) -> dict:
    """IRR and MOIC across entry x exit multiples (everything else unchanged; debt stays sized on EBITDA,
    so a higher entry multiple means a larger equity cheque)."""
    irr_grid, moic_grid = [], []
    for e in entry:
        ir, mo = [], []
        for x in exit_:
            try:
                r = run_lbo(LBOAssumptions(**{**asdict(a), "entry_multiple": e, "exit_multiple": x}))
                ir.append(r["exit"]["irr"])
                mo.append(r["exit"]["moic"])
            except ValueError:
                ir.append(None)
                mo.append(None)
        irr_grid.append(ir)
        moic_grid.append(mo)
    return {"entry": entry, "exit": exit_, "irr": irr_grid, "moic": moic_grid}


def multiple_axis(center: float, step: float = 1.0, k: int = 2) -> list[float]:
    return [round(center + step * i, 2) for i in range(-k, k + 1) if center + step * i > 0]


def max_entry_multiple(a: LBOAssumptions, target_irr: float, lo: float = 0.5, hi: float = 100.0) -> float | None:
    """Highest entry multiple that still earns the target IRR, holding the exit multiple and debt sizing
    fixed. IRR falls as the entry multiple rises (a bigger equity cheque for the same exit), so bisection
    applies. None if even the lowest multiple misses the target or the highest still beats it."""
    def irr_at(m: float) -> float:
        try:
            r = run_lbo(LBOAssumptions(**{**asdict(a), "entry_multiple": m}))["exit"]["irr"]
        except ValueError:
            return -1.0
        return -1.0 if r is None else r
    # Below the multiple where debt covers the whole price, sponsor equity is not positive and IRR is
    # undefined; start the search just above it (where IRR is very high).
    su = sources_and_uses(a)
    floor = (su["total_debt"] - su["financing_fees"] - a.min_cash) / (a.ltm_ebitda * (1 + a.transaction_fee_pct))
    lo = max(lo, floor * 1.0001 + 1e-6)
    if irr_at(lo) < target_irr or irr_at(hi) > target_irr:
        return None
    for _ in range(60):
        mid = (lo + hi) / 2
        if irr_at(mid) >= target_irr:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2
