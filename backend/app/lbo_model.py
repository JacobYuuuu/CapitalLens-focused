"""LBO workspace: defaults for a listed company, model runs and sensitivities."""
from __future__ import annotations

from dataclasses import asdict

from . import analysis
from .config import get_settings
from .data import service
from .data.live import DataUnavailable
from .finance import lbo

DEFAULT_PREMIUM = 0.25
TLB_SPREAD, NOTES_SPREAD = 0.0375, 0.0525

NOTES = [
    "A simplified, hypothetical take-private: the target is bought at the entry multiple of last fiscal year's EBITDA "
    "and all existing net debt is refinanced (included in the purchase enterprise value).",
    "Interest rates are the risk-free rate plus typical spreads, not quotes. Real financing depends on credit markets, "
    "ratings and covenants.",
    "Fees: transaction fees are paid at close; financing fees are amortized over the holding period (non-cash, tax-deductible).",
    "Taxes are charged only on positive pre-tax income (no loss carry-forwards); interest is fully deductible "
    "(the US 30%-of-EBITDA interest cap is not modelled).",
    "Returns assume one equity investment at close and one exit, with no dividends or recapitalizations in between; "
    "management rollover and options are ignored.",
]


def _company(ticker: str) -> dict:
    t = ticker.upper()
    fin = service.financials(t)
    inc, bal = fin["income_statement"], fin["balance_sheet"]
    rev = inc["revenue"][-1]
    oi = (inc.get("operating_income") or [None])[-1]
    da = (fin["cash_flow"].get("depreciation_amortization") or inc.get("depreciation_amortization") or [None])[-1]
    if rev is None or oi is None:
        raise DataUnavailable(f"{t} has no reported revenue or operating income for its last fiscal year.")
    ebitda = oi + (da or 0.0)
    debt = ((bal.get("short_term_debt") or [0])[-1] or 0.0) + ((bal.get("long_term_debt") or [0])[-1] or 0.0)
    cash = (bal.get("cash_and_equivalents") or [0])[-1] or 0.0
    price = service.current_price(t)
    shares = fin["shares_outstanding"]
    return {"ticker": t, "name": service.profile(t)["name"], "revenue": rev, "ebitda": ebitda, "net_debt": debt - cash,
            "price": price, "shares": shares, "market_cap": price * shares if price else None,
            "fiscal_year": fin["fiscal_years"][-1], "is_demo": fin["is_demo"], "source": fin["source"]}


def offer(company: dict, entry_multiple: float) -> dict:
    """What a given entry multiple means per share for a listed target."""
    ev = entry_multiple * company["ebitda"]
    equity = ev - company["net_debt"]
    per_share = equity / company["shares"] if company["shares"] else None
    prem = (per_share / company["price"] - 1) if (per_share is not None and company["price"]) else None
    current = (company["market_cap"] + company["net_debt"]) / company["ebitda"] if company["market_cap"] and company["ebitda"] > 0 else None
    return {"enterprise_value": ev, "equity_value": equity, "per_share": per_share, "premium": prem, "current_ev_ebitda": current}


def defaults(ticker: str) -> dict:
    c = _company(ticker)
    if c["ebitda"] <= 0:
        raise DataUnavailable(f"{c['ticker']} had negative EBITDA in FY{c['fiscal_year']}; an LBO needs positive EBITDA to support debt.")
    d = analysis.dcf_defaults(c["ticker"])["assumptions"]
    rf = get_settings().risk_free_rate
    price_ev = (c["price"] * (1 + DEFAULT_PREMIUM) * c["shares"] + c["net_debt"]) if c["price"] else None
    entry = round(price_ev / c["ebitda"], 1) if price_ev and price_ev > 0 else 10.0
    margin = [m + d["da_pct"][i] for i, m in enumerate(d["ebit_margin"])]
    a = lbo.LBOAssumptions(
        ltm_revenue=c["revenue"], ltm_ebitda=c["ebitda"], entry_multiple=entry, exit_multiple=entry,
        revenue_growth=d["revenue_growth"], ebitda_margin=margin, da_pct=d["da_pct"][0], capex_pct=d["capex_pct"][0],
        nwc_pct=d["nwc_pct"], tax_rate=d["tax_rate"],
        tranches=[lbo.Tranche("Term loan B", 3.0, round(rf + TLB_SPREAD, 4), 0.01, True),
                  lbo.Tranche("Senior notes", 2.0, round(rf + NOTES_SPREAD, 4), 0.0, False)],
        transaction_fee_pct=0.02, financing_fee_pct=0.025, min_cash=round(0.02 * c["revenue"], 1), sweep_pct=1.0,
        revolver_rate=round(rf + TLB_SPREAD - 0.005, 4),
        interest_on_average=True, base_year=c["fiscal_year"],
    )
    rationale = {
        "entry_multiple": f"A {DEFAULT_PREMIUM:.0%} premium to the current share price, plus net debt, divided by FY{c['fiscal_year']} EBITDA.",
        "exit_multiple": "Set equal to the entry multiple, so returns do not rely on the market paying more at exit.",
        "operations": "Revenue growth, margins, D&A, CapEx, working capital and tax rate are the DCF page's defaults "
                      "(EBITDA margin = EBIT margin + D&A %).",
        "debt": f"5.0x EBITDA in two tranches. Rates are the {rf:.1%} risk-free rate plus {TLB_SPREAD:.2%} (term loan) "
                f"and {NOTES_SPREAD:.2%} (notes), typical spreads for single-B borrowers.",
        "min_cash": "2% of revenue kept on the balance sheet; an undrawn revolver (risk-free + 3.25%) covers any shortfall.",
    }
    return {"company": c, "assumptions": asdict(a), "rationale": rationale, "notes": NOTES,
            "offer": offer(c, entry)}


def run(ticker: str | None, assumptions: dict, target_irr: float = 0.20) -> dict:
    a = lbo.LBOAssumptions(**{k: v for k, v in assumptions.items() if k in lbo.LBOAssumptions.__dataclass_fields__})
    out = lbo.run_lbo(a)
    m = lbo.max_entry_multiple(a, target_irr)
    out["target"] = {"irr": target_irr, "max_entry_multiple": m}
    step = 1.0 if a.entry_multiple >= 8 else 0.5
    out["sensitivity"] = lbo.sensitivity(a, lbo.multiple_axis(a.entry_multiple, step), lbo.multiple_axis(a.exit_multiple, step))
    if ticker:
        c = _company(ticker)
        out["company"] = c
        out["offer"] = offer(c, a.entry_multiple)
        out["target"]["offer"] = offer(c, m) if m is not None else None
    out["notes"] = NOTES
    return out
