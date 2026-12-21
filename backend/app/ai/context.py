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
    out = {"research": r, "ids": ids}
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
                              "scenarios": sc})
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
                                    "blended_implied_price": c["blended_implied_price"]})
            out["comps"] = c
    return out
