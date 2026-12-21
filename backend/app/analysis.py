"""Use-case layer shared by the API, the AI assistant and the report generator."""
from __future__ import annotations

from dataclasses import asdict

import pandas as pd

from .config import get_settings
from .data import demo, service
from .data.live import DataUnavailable
from .finance import comps, dcf, montecarlo, portfolio
from .finance.ratios import compute_ratios, total_debt, valuation_multiples
from .finance.wacc import WaccInputs, compute_wacc


def research(ticker: str) -> dict:
    prof = service.profile(ticker)
    fin = service.financials(ticker)
    q = service.quote(ticker)
    return {
        "profile": prof, "quote": q, "financials": fin, "ratios": compute_ratios(fin),
        "valuation": valuation_multiples(fin, q["price"], fin["shares_outstanding"]),
    }


def wacc_defaults(ticker: str) -> tuple[WaccInputs, dict]:
    s = get_settings()
    fin = service.financials(ticker)
    price = service.current_price(ticker)
    inc, bal = fin["income_statement"], fin["balance_sheet"]
    i = len(fin["fiscal_years"]) - 1
    debt = total_debt(bal, i)
    debt_prev = total_debt(bal, i - 1) if i > 0 else debt
    avg_debt = (debt + debt_prev) / 2
    interest = inc.get("interest_expense", [None])[-1]
    kd = interest / avg_debt if interest and avg_debt > 0 else s.risk_free_rate + 0.015
    kd = min(0.12, max(0.03, kd))
    taxes = [t / p for t, p in zip(inc.get("income_tax", [])[-3:], inc.get("pretax_income", [])[-3:]) if p and p > 0 and t is not None]
    tax = min(0.30, max(0.10, sum(taxes) / len(taxes))) if taxes else 0.21
    beta = service.beta_estimate(ticker)
    inputs = WaccInputs(risk_free_rate=s.risk_free_rate, beta=round(beta["adjusted_beta"], 3),
                        equity_risk_premium=s.equity_risk_premium, pre_tax_cost_of_debt=round(kd, 4),
                        tax_rate=round(tax, 4), equity_value=price * fin["shares_outstanding"], debt_value=debt)
    notes = {
        "risk_free_rate": "Configurable (RISK_FREE_RATE); proxy for the 10-year US Treasury yield.",
        "equity_risk_premium": "Configurable (EQUITY_RISK_PREMIUM); long-run US implied ERP range is roughly 4-6%.",
        "beta": f"{beta['method']}; {beta['observations']} daily observations vs {beta['benchmark']} "
                f"(raw {beta['raw_beta']:.2f}).",
        "pre_tax_cost_of_debt": "Latest interest expense / average total debt, bounded to [3%, 12%].",
        "tax_rate": "3-year average effective tax rate, bounded to [10%, 30%].",
        "weights": "Equity at market value (price x shares); debt at book value as a market-value proxy.",
    }
    return inputs, {"notes": notes, "beta_estimate": beta}


def dcf_defaults(ticker: str) -> dict:
    fin = service.financials(ticker)
    price = service.current_price(ticker)
    w_inputs, w_meta = wacc_defaults(ticker)
    w = compute_wacc(w_inputs)
    a, rationale = dcf.default_assumptions(fin, price, fin["shares_outstanding"], w["wacc"])
    return {"assumptions": asdict(a), "rationale": rationale, "wacc_inputs": asdict(w_inputs), "wacc": w,
            "wacc_notes": w_meta["notes"], "beta_estimate": w_meta["beta_estimate"],
            "scenarios": [asdict(s) for s in dcf.DEFAULT_SCENARIOS],
            "is_demo": fin["is_demo"], "source": fin["source"], "fiscal_years": fin["fiscal_years"]}


def full_dcf(a: dcf.DCFAssumptions, shifts: list[dcf.ScenarioShift] | None = None) -> dict:
    return {"result": dcf.run_dcf(a), "sensitivity": dcf.sensitivity(a),
            "sensitivity_alt": dcf.sensitivity(
                dcf.DCFAssumptions(**{**asdict(a), "terminal_method":
                                      "exit_multiple" if a.terminal_method == "perpetuity" else "perpetuity"})),
            "scenarios": dcf.scenarios(a, shifts)}


def comps_for(ticker: str, peers: list[str] | None = None) -> dict:
    prof = service.profile(ticker)
    peers = [p.upper() for p in (peers if peers is not None else prof.get("default_peers", [])) if p.upper() != ticker.upper()]
    def snap(t: str) -> dict:
        p = service.profile(t)
        f = service.financials(t)
        return comps.company_snapshot(t, p["name"], f, service.current_price(t), f["shares_outstanding"])
    target = snap(ticker)
    # A peer whose data cannot be used (missing filings, unknown ticker) is left out with a reason,
    # rather than failing the whole analysis; at least one usable peer is still required.
    snaps, skipped = [], []
    for p in peers:
        try:
            snaps.append(snap(p))
        except DataUnavailable as e:
            skipped.append({"ticker": p, "reason": str(e)})
    if peers and not snaps:
        raise DataUnavailable("None of the selected peers has usable data: "
                              + "; ".join(f"{s['ticker']}: {s['reason']}" for s in skipped))
    out = comps.run_comps(target, snaps)
    out["is_demo"] = prof["is_demo"]
    out["skipped"] = skipped
    return out


# ------------------------------------------------------------------------- portfolios
EXAMPLE_PORTFOLIO = [
    ("NVTK", 120, "2021-03-01"), ("HLXS", 150, "2022-01-10"), ("QNTV", 250, "2022-06-01"),
    ("MRDV", 90, "2021-02-01"), ("HVLN", 300, "2021-01-04"), ("RDGW", 80, "2021-07-06"),
    ("PNHR", 120, "2021-05-03"), ("VNTR", 140, "2023-02-01"), ("SLVN", 400, "2023-09-05"),
]


def example_holdings() -> list[dict]:
    """The recruiter-ready simulated portfolio. Purchase prices are looked up from the demo price
    history on each purchase date (as-traded, so HLXS is bought pre-split)."""
    out = []
    for t, qty, date in EXAMPLE_PORTFOLIO:
        close = demo.prices(t)["frame"]["close"]
        d = close.index[close.index.searchsorted(pd.Timestamp(date))]
        out.append({"ticker": t, "shares": qty, "purchase_price": round(float(close[d]), 2), "purchase_date": date})
    return out


def analyze_portfolio(holdings: list[dict]) -> tuple[dict, str]:
    tickers = sorted({h["ticker"].upper() for h in holdings})
    bench = service.benchmark_for(tickers)
    hs = [portfolio.Holding(h["ticker"].upper(), float(h["shares"]), float(h["purchase_price"]), h["purchase_date"]) for h in holdings]
    for h in hs:
        if h.shares <= 0 or h.purchase_price <= 0:
            raise ValueError(f"{h.ticker}: shares and purchase price must be positive.")
    data = {t: service.prices(t) for t in tickers}
    sectors = {t: service.profile(t)["sector"] for t in tickers}
    res = portfolio.analyze(hs, data, service.prices(bench), sectors, get_settings().risk_free_rate)
    res["benchmark"] = {"ticker": bench, "name": demo.INDICES[bench]["name"] if bench in demo.INDICES else service.LIVE_INDEX_PROXIES.get(bench, bench)}
    res["is_demo"] = all(service.is_demo(t) for t in tickers)
    return res, bench


def monte_carlo(holdings: list[dict], horizon_days: int, n_sims: int, method: str, lookback_years: float,
                annual_return_override: float | None, annual_vol_override: float | None, seed: int | None,
                initial_value: float | None = None) -> dict:
    res, _ = analyze_portfolio(holdings)
    rets = res["_daily_returns"]
    rets = rets[rets.index > rets.index[-1] - pd.Timedelta(days=int(365 * lookback_years))]
    value = initial_value or res["summary"]["total_value"]
    out = montecarlo.simulate(rets, res["_weights"], value, horizon_days, n_sims, method, seed=seed,
                              annual_return_override=annual_return_override, annual_vol_override=annual_vol_override)
    out["is_demo"] = res["is_demo"]
    return out
