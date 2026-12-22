"""Merger model: purchase price, funding, purchase price allocation and accretion/dilution.

Purchase:
    Offer price        = target price x (1 + premium)
    Equity value       = offer price x target diluted shares
    Stock consideration= equity value x % stock      -> new acquirer shares = stock / acquirer price
    Cash needed        = equity value x (1 - % stock) + advisory fees
    Cash used          = min(cash needed, acquirer cash available)
    New debt           = (cash needed - cash used) / (1 - financing fee %)   (fees paid from proceeds)

Purchase price allocation (simplified):
    Excess over book   = equity value - target book equity
    Intangibles        = excess x % allocated to identifiable intangibles; amortized straight-line
    Goodwill           = excess - intangibles (not amortized)

Pro forma net income, year t (adjusted = before one-time integration costs):
    Acquirer NI + target NI
      + (synergies_t - interest on new debt - interest forgone on cash used
         - financing-fee amortization - intangible amortization) x (1 - tax)
Pro forma EPS = pro forma NI / (acquirer shares + new shares); accretion = PF EPS / standalone EPS - 1.
Break-even synergies: the pre-tax synergies that make pro forma EPS equal to standalone EPS.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class Party:
    ticker: str
    name: str
    price: float
    shares: float
    net_income: list[float]          # standalone forecast, one per year
    revenue: float = 0.0
    ebitda: float = 0.0
    cash: float = 0.0
    debt: float = 0.0
    book_equity: float = 0.0


@dataclass
class MergerAssumptions:
    acquirer: Party
    target: Party
    premium: float = 0.30
    pct_stock: float = 0.5
    cash_available: float = 0.0
    debt_rate: float = 0.06
    cash_yield: float = 0.04
    advisory_fee_pct: float = 0.01
    financing_fee_pct: float = 0.015
    financing_fee_years: float = 5
    synergies: float = 0.0                       # run-rate, pre-tax, $m
    synergy_phase: list[float] = field(default_factory=lambda: [0.5, 1.0, 1.0])
    integration_costs: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    intangibles_pct: float = 0.25
    intangibles_life: float = 10.0
    tax_rate: float = 0.21

    def __post_init__(self):
        if isinstance(self.acquirer, dict):
            self.acquirer = Party(**self.acquirer)
        if isinstance(self.target, dict):
            self.target = Party(**self.target)

    @property
    def years(self) -> int:
        return len(self.acquirer.net_income)

    def validate(self) -> None:
        n = self.years
        if not 1 <= n <= 5:
            raise ValueError("Model 1-5 years.")
        for k, v in (("target net income", self.target.net_income), ("synergy phase-in", self.synergy_phase),
                     ("integration costs", self.integration_costs)):
            if len(v) != n:
                raise ValueError(f"Give one {k} value per year ({n}).")
        if self.acquirer.price <= 0 or self.target.price <= 0 or self.acquirer.shares <= 0 or self.target.shares <= 0:
            raise ValueError("Both companies need a positive share price and share count.")
        if self.acquirer.ticker.upper() == self.target.ticker.upper():
            raise ValueError("The acquirer and the target must be different companies.")
        if not 0 <= self.pct_stock <= 1:
            raise ValueError("The stock share of consideration must be between 0% and 100%.")
        if self.premium <= -1:
            raise ValueError("The premium must be above -100%.")
        if not 0 <= self.financing_fee_pct < 1 or not 0 <= self.tax_rate < 1:
            raise ValueError("Fees and the tax rate must be between 0% and 100%.")
        if self.intangibles_life <= 0 or self.financing_fee_years <= 0:
            raise ValueError("Amortization periods must be positive.")
        if not 0 <= self.intangibles_pct <= 1:
            raise ValueError("The share allocated to intangibles must be between 0% and 100%.")


def transaction(a: MergerAssumptions) -> dict:
    t, acq = a.target, a.acquirer
    offer = t.price * (1 + a.premium)
    equity = offer * t.shares
    stock = equity * a.pct_stock
    cash_cons = equity - stock
    advisory = a.advisory_fee_pct * equity
    need = cash_cons + advisory
    cash_used = min(need, max(a.cash_available, 0.0))
    new_debt = (need - cash_used) / (1 - a.financing_fee_pct)
    fin_fees = new_debt * a.financing_fee_pct
    new_shares = stock / acq.price
    target_net_debt = t.debt - t.cash
    sources = {"Acquirer cash": cash_used, "New debt": new_debt, "Acquirer shares issued": stock}
    uses = {"Purchase of target equity": equity, "Advisory fees": advisory, "Financing fees": fin_fees}
    excess = equity - t.book_equity
    intangibles = max(excess, 0.0) * a.intangibles_pct
    return {
        "offer_price": offer, "equity_value": equity, "enterprise_value": equity + target_net_debt, "target_net_debt": target_net_debt,
        "stock_consideration": stock, "cash_consideration": cash_cons, "advisory_fees": advisory, "financing_fees": fin_fees,
        "cash_used": cash_used, "new_debt": new_debt, "new_shares": new_shares, "sources": sources, "uses": uses,
        "total_sources": sum(sources.values()), "total_uses": sum(uses.values()),
        "ev_ebitda": (equity + target_net_debt) / t.ebitda if t.ebitda > 0 else None,
        "offer_pe": equity / t.net_income[0] if t.net_income[0] > 0 else None,
        "acquirer_pe": acq.price * acq.shares / acq.net_income[0] if acq.net_income[0] > 0 else None,
        "ppa": {"book_equity": t.book_equity, "excess": excess, "intangibles": intangibles, "goodwill": excess - intangibles,
                "annual_amortization": intangibles / a.intangibles_life},
    }


def _straight_line(total: float, life: float, year: int) -> float:
    """Charge for year `year` (0-based) of straight-line amortization over `life` years. A fractional life
    charges the remaining fraction in its last year, so the charges add up to `total` exactly."""
    return total / life * min(1.0, max(0.0, life - year))


def run_merger(a: MergerAssumptions) -> dict:
    a.validate()
    tx = transaction(a)
    acq, tgt = a.acquirer, a.target
    t = a.tax_rate
    pf_shares = acq.shares + tx["new_shares"]
    rows = []
    for y in range(a.years):
        syn = a.synergies * a.synergy_phase[y]
        interest = tx["new_debt"] * a.debt_rate
        forgone = tx["cash_used"] * a.cash_yield
        fee_amort = _straight_line(tx["financing_fees"], a.financing_fee_years, y)
        amort = _straight_line(tx["ppa"]["intangibles"], a.intangibles_life, y)
        other = interest + forgone + fee_amort + amort
        adj = acq.net_income[y] + tgt.net_income[y] + (syn - other) * (1 - t)
        integ = a.integration_costs[y] * (1 - t)
        standalone = acq.net_income[y] / acq.shares
        pf_eps = adj / pf_shares
        pf_eps_all = (adj - integ) / pf_shares
        breakeven = (standalone * pf_shares - acq.net_income[y] - tgt.net_income[y]) / (1 - t) + other if t < 1 else None
        rows.append({
            "year": y + 1, "acquirer_ni": acq.net_income[y], "target_ni": tgt.net_income[y],
            "synergies": syn, "synergies_after_tax": syn * (1 - t), "interest_new_debt": interest, "interest_after_tax": interest * (1 - t),
            "forgone_interest": forgone, "forgone_after_tax": forgone * (1 - t), "fee_amortization": fee_amort,
            "fee_amortization_after_tax": fee_amort * (1 - t), "intangible_amortization": amort, "amortization_after_tax": amort * (1 - t),
            "pro_forma_ni": adj, "integration_costs": a.integration_costs[y], "integration_after_tax": integ,
            "pro_forma_ni_reported": adj - integ, "acquirer_shares": acq.shares, "new_shares": tx["new_shares"],
            "pro_forma_shares": pf_shares, "standalone_eps": standalone, "pro_forma_eps": pf_eps,
            "accretion": pf_eps / standalone - 1 if standalone > 0 else None,
            "accretion_dollars": pf_eps - standalone,
            "pro_forma_eps_reported": pf_eps_all, "accretion_reported": pf_eps_all / standalone - 1 if standalone > 0 else None,
            "breakeven_synergies": breakeven,
        })
    pf_debt = acq.debt + tgt.debt + tx["new_debt"]
    pf_cash = acq.cash - tx["cash_used"] + tgt.cash
    pf_ebitda = acq.ebitda + tgt.ebitda + a.synergies
    own_acq = acq.shares / pf_shares
    contribution = {
        "revenue": _split(acq.revenue, tgt.revenue), "ebitda": _split(acq.ebitda, tgt.ebitda),
        "net_income": _split(acq.net_income[0], tgt.net_income[0]),
        "equity_value": _split(acq.price * acq.shares, tx["equity_value"]),
    }
    checks = {
        "sources_equal_uses": abs(tx["total_sources"] - tx["total_uses"]) < 1e-6 * max(1.0, tx["total_uses"]),
        "ownership_sums": abs(own_acq + tx["new_shares"] / pf_shares - 1) < 1e-12,
        "cash_within_available": tx["cash_used"] <= max(a.cash_available, 0.0) + 1e-9,
        "warnings": [],
    }
    w = checks["warnings"]
    if tx["ppa"]["excess"] < 0:
        w.append("The price is below the target's book equity: a bargain purchase. The gain and any asset write-downs are not modelled.")
    if acq.net_income[0] <= 0:
        w.append("The acquirer's standalone EPS is not positive, so accretion percentages are not meaningful.")
    if tgt.net_income[0] <= 0:
        w.append("The target is loss-making: its earnings reduce pro forma EPS regardless of financing.")
    acq_cap = acq.price * acq.shares
    if tx["equity_value"] > acq_cap:
        w.append(f"The target's purchase price is {tx['equity_value'] / acq_cap:.1f}x the acquirer's market value: in practice the "
                 "smaller company rarely buys the larger, and a deal this size would be structured differently.")
    if any(r["pro_forma_eps"] < 0 for r in rows):
        w.append("Pro forma EPS turns negative in at least one year (accretion below -100%): financing costs exceed the combined earnings.")
    lev = (pf_debt - pf_cash) / pf_ebitda if pf_ebitda > 0 else None
    if lev is not None and lev > 3.5:
        w.append(f"Pro forma net debt is {lev:.1f}x EBITDA, above the ~3x where investment-grade ratings come under pressure.")
    return {
        "transaction": tx, "years": rows, "contribution": contribution,
        "ownership": {"acquirer": own_acq, "target": 1 - own_acq},
        "pro_forma": {"debt": pf_debt, "cash": pf_cash, "net_debt": pf_debt - pf_cash, "ebitda": pf_ebitda, "leverage": lev,
                      "acquirer_leverage": (acq.debt - acq.cash) / acq.ebitda if acq.ebitda > 0 else None},
        "checks": checks, "assumptions": asdict(a),
    }


def _split(a: float, b: float) -> dict:
    tot = a + b
    return {"acquirer": a, "target": b, "acquirer_pct": a / tot if tot else None, "target_pct": b / tot if tot else None}


def sensitivity(a: MergerAssumptions, rows: list[float], cols: list[float], row_key: str, col_key: str, year: int = 0) -> dict:
    """Year-(year+1) adjusted accretion across two assumptions."""
    grid = []
    for r in rows:
        line = []
        for c in cols:
            d = asdict(a)
            d[row_key], d[col_key] = r, c
            try:
                line.append(run_merger(MergerAssumptions(**d))["years"][year]["accretion"])
            except ValueError:
                line.append(None)
        grid.append(line)
    return {"rows": rows, "cols": cols, "row_key": row_key, "col_key": col_key, "values": grid}
