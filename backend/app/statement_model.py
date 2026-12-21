"""Three-statement model: defaults from reported statements, runs, and the hand-off to the DCF."""
from __future__ import annotations

from dataclasses import asdict

from . import analysis
from .data import service
from .data.live import DataUnavailable
from .finance import dcf
from .finance import three_statement as ts

NOTES = [
    "The opening balance sheet is the last reported 10-K mapped onto the model's lines. Amounts not "
    "named separately sit in 'other' lines, which are held constant (or grow with revenue for current items).",
    "Equity is rolled forward in total: reported equity is not split consistently into retained earnings, "
    "paid-in capital and treasury stock across filers. The equity schedule shows the retained-earnings "
    "change (net income less dividends) separately.",
    "Taxes are charged only on positive pre-tax income; loss carry-forwards and deferred taxes are not modelled.",
    "Goodwill, intangibles and other non-current items are held flat (no impairments, acquisitions or amortization beyond reported D&A).",
    "Debt is a single tranche at one rate; the revolver is drawn automatically to keep cash at the minimum.",
]


def _base(ticker: str) -> tuple[dict, ts.BaseBalances]:
    fin = service.financials(ticker)
    base = ts.map_base(fin)
    if base is None:
        raise DataUnavailable(f"{ticker.upper()} has no usable balance sheet (total assets and liabilities are needed).")
    return fin, base


def defaults(ticker: str) -> dict:
    t = ticker.upper()
    fin, base = _base(t)
    d = analysis.dcf_defaults(t)
    da = d["assumptions"]
    price = service.current_price(t)
    a, rationale = ts.default_assumptions(fin, base, da["revenue_growth"], da["capex_pct"][0], da["tax_rate"], price, da["da_pct"][0], da["ebit_margin"])
    return {"ticker": t, "assumptions": asdict(a), "base": asdict(base), "rationale": rationale,
            "wacc": d["wacc"]["wacc"], "terminal_growth": da["terminal_growth"], "exit_multiple": da["exit_multiple"],
            "current_price": price, "is_demo": fin["is_demo"], "source": fin["source"], "notes": NOTES}


def run(ticker: str, assumptions: dict, wacc: float | None = None) -> dict:
    t = ticker.upper()
    fin, base = _base(t)
    a = ts.ModelAssumptions(**{k: v for k, v in assumptions.items() if k in ts.ModelAssumptions.__dataclass_fields__})
    out = ts.run_model(base, a)
    hist = ts.historical_rows(fin)

    # Hand-off to the DCF: run the DCF engine on the transferred inputs and compare cash flows.
    d = analysis.dcf_defaults(t)
    transfer = ts.to_dcf_inputs(base, a, out)
    dcf_a = dcf.DCFAssumptions(**{**d["assumptions"], **transfer, "wacc": wacc or d["wacc"]["wacc"],
                                  "current_price": service.current_price(t)})
    try:
        dres = dcf.run_dcf(dcf_a)
        diffs = [p["ufcf"] - y["ufcf"] for p, y in zip(dres["projections"], out["years"])]
        scale = max(abs(y["ufcf"]) for y in out["years"]) or 1.0
        transfer_check = {
            "dcf_ufcf": [p["ufcf"] for p in dres["projections"]], "model_ufcf": [y["ufcf"] for y in out["years"]],
            "differences": diffs, "max_abs_difference": max(abs(x) for x in diffs),
            "max_relative_difference": max(abs(x) for x in diffs) / scale,
            "value_per_share": dres["value_per_share"], "error": None,
        }
    except ValueError as e:
        transfer_check = {"error": str(e)}
    return {"ticker": t, "historical": hist, **out, "dcf_transfer": transfer, "transfer_check": transfer_check,
            "is_demo": fin["is_demo"], "source": fin["source"], "notes": NOTES}
