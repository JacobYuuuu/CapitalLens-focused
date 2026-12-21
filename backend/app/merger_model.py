"""M&A workspace: defaults for two listed companies, model runs and sensitivities."""
from __future__ import annotations

from dataclasses import asdict

from . import analysis
from .config import get_settings
from .data import service
from .data.live import DataUnavailable
from .finance import merger

YEARS = 3
NOTES = [
    "Standalone net income is last fiscal year's, grown with each company's default revenue growth from the DCF page "
    "(net margin held constant). These are model assumptions, not analyst consensus estimates; edit them.",
    "The purchase price allocation is simplified: a share of the price above book equity is assigned to identifiable "
    "intangibles and amortized; the rest is goodwill. Asset write-ups, deferred taxes and fair-value adjustments to the "
    "target's debt are not modelled.",
    "New debt is assumed to stay outstanding for the whole forecast at a fixed rate; cash used earns the forgone yield.",
    "Adjusted EPS excludes one-time integration costs, as companies and analysts usually present it; reported EPS includes them.",
    "Advisory fees are paid at close and do not affect recurring EPS; financing fees are amortized.",
]


def _party(ticker: str) -> tuple[merger.Party, dict]:
    t = ticker.upper()
    fin = service.financials(t)
    inc, bal = fin["income_statement"], fin["balance_sheet"]
    price = service.current_price(t)
    if not price:
        raise DataUnavailable(f"{t} has no current share price.")
    ni0 = (inc.get("net_income") or [None])[-1]
    rev = (inc.get("revenue") or [None])[-1]
    if ni0 is None or rev is None:
        raise DataUnavailable(f"{t} has no reported net income or revenue for its last fiscal year.")
    oi = (inc.get("operating_income") or [None])[-1] or 0.0
    da = (fin["cash_flow"].get("depreciation_amortization") or inc.get("depreciation_amortization") or [None])[-1] or 0.0
    growth = analysis.dcf_defaults(t)["assumptions"]["revenue_growth"]
    ni, x = [], ni0
    for g in growth[:YEARS]:
        x *= 1 + g
        ni.append(x)
    last = lambda k: ((bal.get(k) or [None])[-1] or 0.0)  # noqa: E731
    p = merger.Party(
        ticker=t, name=service.profile(t)["name"], price=round(price, 2), shares=fin["shares_outstanding"], net_income=ni,
        revenue=rev, ebitda=oi + da, cash=last("cash_and_equivalents"), debt=last("short_term_debt") + last("long_term_debt"),
        book_equity=last("total_equity"),
    )
    return p, {"is_demo": fin["is_demo"], "source": fin["source"], "fiscal_year": fin["fiscal_years"][-1],
               "tax_rate": analysis.dcf_defaults(t)["assumptions"]["tax_rate"], "growth": growth[:YEARS], "ni_base": ni0}


def default_target(acquirer: str) -> str | None:
    peers = [p for p in service.profile(acquirer).get("default_peers", []) if p.upper() != acquirer.upper()]
    return peers[0] if peers else None


def defaults(acquirer: str, target: str | None = None) -> dict:
    acq_t = acquirer.upper()
    tgt_t = (target or default_target(acq_t) or "").upper()
    if not tgt_t:
        raise DataUnavailable(f"No default target for {acq_t}: choose one.")
    acq, am = _party(acq_t)
    tgt, tm = _party(tgt_t)
    rf = get_settings().risk_free_rate
    min_cash = 0.02 * acq.revenue
    a = merger.MergerAssumptions(
        acquirer=acq, target=tgt, premium=0.30, pct_stock=0.5, cash_available=float(round(max(acq.cash - min_cash, 0.0))),
        debt_rate=round(rf + 0.02, 4), cash_yield=rf, advisory_fee_pct=0.01, financing_fee_pct=0.015, financing_fee_years=5,
        synergies=round(0.025 * tgt.revenue, 1), synergy_phase=[0.5, 1.0, 1.0],
        integration_costs=[round(0.025 * tgt.revenue * 0.6, 1), round(0.025 * tgt.revenue * 0.4, 1), 0.0],
        intangibles_pct=0.25, intangibles_life=10.0, tax_rate=am["tax_rate"],
    )
    rationale = {
        "premium": "30%, near the long-run median control premium for US public targets.",
        "cash_available": f"{acq_t}'s cash less 2% of its revenue kept for operations.",
        "debt_rate": f"Risk-free rate ({rf:.1%}) + 2.0%, a typical investment-grade acquisition loan.",
        "cash_yield": "Cash used would otherwise earn about the risk-free rate.",
        "synergies": f"Illustrative: 2.5% of {tgt_t}'s revenue in run-rate cost savings, half achieved in year 1.",
        "integration_costs": "One-time costs equal to one year of run-rate synergies, spent 60% / 40% over two years.",
        "intangibles": "25% of the price above book equity assigned to customer relationships and technology, amortized over 10 years.",
        "net_income": "Last fiscal year's net income grown with the DCF page's default revenue growth (constant net margin).",
    }
    return {"assumptions": asdict(a), "rationale": rationale, "notes": NOTES,
            "meta": {"acquirer": am, "target": tm}, "is_demo": am["is_demo"] or tm["is_demo"]}


def run(assumptions: dict) -> dict:
    a = merger.MergerAssumptions(**{k: v for k, v in assumptions.items() if k in merger.MergerAssumptions.__dataclass_fields__})
    out = merger.run_merger(a)
    p = a.premium
    prem_axis = sorted({round(max(0.0, p + d), 4) for d in (-0.2, -0.1, 0.0, 0.1, 0.2)})
    out["sensitivity_mix"] = merger.sensitivity(a, prem_axis, [0.0, 0.25, 0.5, 0.75, 1.0], "premium", "pct_stock")
    s = a.synergies
    syn_axis = [round(s * k, 1) for k in (0.0, 0.5, 1.0, 1.5, 2.0)] if s > 0 else [0.0, 50.0, 100.0, 200.0, 400.0]
    out["sensitivity_synergies"] = merger.sensitivity(a, syn_axis, prem_axis, "synergies", "premium", year=min(1, a.years - 1))
    out["notes"] = NOTES
    return out
