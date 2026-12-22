"""Retrieval step for the research assistant: gathers the data a response may rely on and labels
each piece with a citation id ([S1], [S2], ...) plus provenance (provider, period, timestamp)."""
from __future__ import annotations

from dataclasses import asdict

from .. import analysis
from ..finance import dcf


def fmt_money(m: float | None) -> str:
    """Format a USD-millions amount."""
    if m is None:
        return "n/a"
    sign = "-" if m < 0 else ""
    m = abs(m)
    return f"{sign}${m / 1000:,.1f}B" if m >= 1000 else f"{sign}${m:,.0f}M"


def pct(x: float | None, digits: int = 1) -> str:
    return "n/a" if x is None else f"{x * 100:.{digits}f}%"


def mult(x: float | None) -> str:
    return "NM" if x is None else f"{x:.1f}x"


# Thresholds the rule-based analyst screens for risks. They are judgment calls, not facts, so they are
# published as a source the response cites rather than hidden in code.
SCREENS = {
    "debt_to_equity_above": 1.5,
    "interest_coverage_below": 5.0,
    "current_ratio_below": 1.0,
    "net_margin_below": 0.03,
    "operating_margin_change_3y_below": -0.02,
    "growth_slowdown_more_than": 0.03,
    "terminal_value_share_above": 0.75,
    "price_above_dcf_by_more_than": 0.20,
    "ev_ebitda_premium_to_peers_above": 0.30,
}


def _ratio(a: float | None, b: float | None) -> float | None:
    return a / b if a is not None and b not in (None, 0) else None


def calculations(r: dict) -> dict:
    """Numbers the analyst derives from the statements, so each one has a source it can cite."""
    inc, bal, cf = (r["financials"][k] for k in ("income_statement", "balance_sheet", "cash_flow"))
    rat = r["ratios"]
    om = rat["operating_margin"]
    ni, fcf = inc["net_income"][-1], cf.get("free_cash_flow", [None])[-1]
    return {
        "fiscal_year": r["financials"]["fiscal_years"][-1],
        "total_debt": (bal["short_term_debt"][-1] or 0) + (bal["long_term_debt"][-1] or 0),
        "fcf_conversion": _ratio(fcf, ni) if ni and ni > 0 else None,
        "roe_to_roa": _ratio(rat["roe"][-1], rat["roa"][-1]),
        "operating_margin_change_whole_period": (om[-1] - om[0]) if None not in (om[-1], om[0]) else None,
        "operating_margin_change_3y": (om[-1] - om[-4]) if len(om) >= 4 and None not in (om[-1], om[-4]) else None,
        "formulas": {
            "fcf_conversion": "free cash flow / net income",
            "roe_to_roa": "ROE / ROA = average assets / average equity (the equity multiplier)",
            "operating_margin_change": "latest operating margin minus the earlier one, in percentage points",
        },
        "screening_thresholds": SCREENS,
    }


class Context:
    def __init__(self) -> None:
        self.sources: list[dict] = []

    def add(self, label: str, provider: dict, period: str, data: dict) -> str:
        sid = f"S{len(self.sources) + 1}"
        self.sources.append({"id": sid, "label": label, "provider": provider.get("name"),
                             "kind": provider.get("kind"), "retrieved_at": provider.get("retrieved_at"),
                             "url": provider.get("url"), "period": period, "data": data})
        return sid


def company_context(ctx: Context, ticker: str, with_valuation: bool = True) -> dict:
    r = analysis.research(ticker)
    fin, prof, q = r["financials"], r["profile"], r["quote"]
    src = fin["source"]
    fy = fin["fiscal_years"]
    period = f"FY{fy[0]}-FY{fy[-1]} (period ends {fin['period_ends'][0]} to {fin['period_ends'][-1]})"
    ids = {
        "profile": ctx.add(f"{prof['name']} company profile", prof.get("source", src), "current",
                           {k: prof[k] for k in ("ticker", "name", "sector", "industry", "description")}),
        "income": ctx.add(f"{ticker} income statement", src, period, {"fiscal_years": fy, **fin["income_statement"]}),
        "balance": ctx.add(f"{ticker} balance sheet", src, period, {"fiscal_years": fy, **fin["balance_sheet"]}),
        "cash_flow": ctx.add(f"{ticker} cash-flow statement", src, period, {"fiscal_years": fy, **fin["cash_flow"]}),
        "ratios": ctx.add(f"{ticker} computed ratios (CapitalLens, from the statements above)", src, period,
                          {"fiscal_years": fy, **{k: v for k, v in r["ratios"].items()}}),
        "market": ctx.add(f"{ticker} market data and trailing multiples", q["source"], f"as of {q['as_of']}",
                          {"quote": {k: q[k] for k in ("price", "change_pct", "return_1y", "return_ytd", "high_52w", "low_52w")},
                           "multiples": r["valuation"]}),
    }
    out = {"research": r, "ids": ids, "calc": calculations(r)}
    ids["calc"] = ctx.add(f"{ticker} analyst calculations and screening rules (CapitalLens, derived from the sources above)",
                          {"name": "CapitalLens rule-based analyst", "kind": "model"}, f"FY{fy[-1]}", out["calc"])
    if with_valuation:
        d = analysis.dcf_defaults(ticker)
        a = dcf.DCFAssumptions(**d["assumptions"])
        res = dcf.run_dcf(a)
        sc = dcf.scenarios(a)
        ids["dcf"] = ctx.add(f"{ticker} DCF model output (CapitalLens default assumptions - model estimate, not a fact)",
                             {"name": "CapitalLens DCF model", "kind": "model"}, f"projection FY{fy[-1] + 1}-FY{fy[-1] + 5}",
                             {"assumptions": asdict(a), "rationale": d["rationale"], "wacc": d["wacc"]["wacc"],
                              "value_per_share": res["value_per_share"], "upside": res["upside"],
                              "enterprise_value": res["enterprise_value"], "terminal_value_share_of_ev": res["terminal_value_share_of_ev"],
                              "scenarios": sc,
                              "default_rules": {"historical_growth_bounds": list(dcf.HISTORICAL_GROWTH_BOUNDS)}})
        out["dcf"] = res
        out["dcf_assumptions"] = a
        out["dcf_rationale"] = d["rationale"]
        out["wacc"] = d["wacc"]
        out["scenarios"] = sc
        if prof.get("default_peers"):
            c = analysis.comps_for(ticker)
            ids["comps"] = ctx.add(f"{ticker} comparable-company analysis vs {', '.join(prof['default_peers'])}",
                                   {"name": "CapitalLens comps model", "kind": "model"}, f"trailing FY{fy[-1]}",
                                   {"target": c["target"], "peers": c["peers"], "implied_prices": c["implied_prices"],
                                    "multiple_stats": c["multiple_stats"], "blended_implied_price": c["blended_implied_price"],
                                    "blended_upside": c["blended_upside"]})
            out["comps"] = c
            med, own = c["multiple_stats"]["ev_ebitda"]["median"], r["valuation"]["ev_ebitda"]
            out["calc"]["ev_ebitda_premium_to_peers"] = own / med - 1 if own and med else None
            out["calc"]["formulas"]["ev_ebitda_premium_to_peers"] = "own EV/EBITDA / peer median EV/EBITDA - 1"
    return out
