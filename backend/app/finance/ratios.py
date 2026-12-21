"""Financial-statement analysis: growth, margins, returns, leverage, liquidity and valuation.

All functions take the normalised statement dict produced by the data providers
(lists ordered oldest -> newest). Ratios that are undefined (zero/negative denominators)
return ``None`` so the UI can show "NM" (not meaningful) instead of a misleading number."""
from __future__ import annotations

from typing import Sequence


def safe_div(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or b == 0:
        return None
    return a / b


def growth_series(values: Sequence[float | None]) -> list[float | None]:
    out: list[float | None] = [None]
    for prev, cur in zip(values[:-1], values[1:]):
        out.append(None if prev in (None, 0) or cur is None or prev < 0 else cur / prev - 1)
    return out


def cagr(first: float | None, last: float | None, years: int) -> float | None:
    if not first or last is None or first <= 0 or last <= 0 or years <= 0:
        return None
    return (last / first) ** (1 / years) - 1


def _avg(series: Sequence[float | None], i: int) -> float | None:
    """Average of year i and i-1 balances (falls back to the ending balance in year 0)."""
    cur = series[i]
    prev = series[i - 1] if i > 0 else None
    if cur is None:
        return None
    return cur if prev is None else (cur + prev) / 2


def _get(d: dict, key: str, n: int) -> list[float | None]:
    return list(d.get(key) or [None] * n)


def total_debt(bal: dict, i: int) -> float:
    return (bal.get("short_term_debt", [0] * (i + 1))[i] or 0) + (bal.get("long_term_debt", [0] * (i + 1))[i] or 0)


def compute_ratios(fin: dict) -> dict:
    inc, bal, cf = fin["income_statement"], fin["balance_sheet"], fin["cash_flow"]
    n = len(fin["fiscal_years"])
    rev = _get(inc, "revenue", n)
    gp = _get(inc, "gross_profit", n)
    ebit = _get(inc, "operating_income", n)
    ni = _get(inc, "net_income", n)
    eps = _get(inc, "eps_diluted", n)
    pretax = _get(inc, "pretax_income", n)
    tax = _get(inc, "income_tax", n)
    da = _get(cf, "depreciation_amortization", n)
    equity = _get(bal, "total_equity", n)
    assets = _get(bal, "total_assets", n)
    cash = _get(bal, "cash_and_equivalents", n)
    ocf = _get(cf, "operating_cash_flow", n)
    capex = _get(cf, "capital_expenditures", n)

    debt = [total_debt(bal, i) for i in range(n)]
    invested = [None if equity[i] is None else debt[i] + equity[i] - (cash[i] or 0) for i in range(n)]

    out: dict[str, list[float | None]] = {
        "revenue_growth": growth_series(rev),
        "net_income_growth": growth_series(ni),
        "eps_growth": growth_series(eps),
        "gross_margin": [safe_div(gp[i], rev[i]) for i in range(n)],
        "operating_margin": [safe_div(ebit[i], rev[i]) for i in range(n)],
        "ebitda_margin": [safe_div((ebit[i] or 0) + (da[i] or 0), rev[i]) if ebit[i] is not None else None for i in range(n)],
        "net_margin": [safe_div(ni[i], rev[i]) for i in range(n)],
        "fcf_margin": [safe_div((ocf[i] or 0) + (capex[i] or 0), rev[i]) if ocf[i] is not None else None for i in range(n)],
        "effective_tax_rate": [safe_div(tax[i], pretax[i]) if (pretax[i] or 0) > 0 else None for i in range(n)],
        "roe": [], "roa": [], "roic": [],
        "debt_to_equity": [safe_div(debt[i], equity[i]) if (equity[i] or 0) > 0 else None for i in range(n)],
        "net_debt": [debt[i] - (cash[i] or 0) for i in range(n)],
        "current_ratio": [safe_div(_get(bal, "total_current_assets", n)[i], _get(bal, "total_current_liabilities", n)[i]) for i in range(n)],
        "quick_ratio": [],
        "interest_coverage": [safe_div(ebit[i], _get(inc, "interest_expense", n)[i]) for i in range(n)],
    }
    tca, tcl, invy = _get(bal, "total_current_assets", n), _get(bal, "total_current_liabilities", n), _get(bal, "inventory", n)
    for i in range(n):
        avg_eq = _avg(equity, i)
        out["roe"].append(safe_div(ni[i], avg_eq) if (avg_eq or 0) > 0 else None)
        out["roa"].append(safe_div(ni[i], _avg(assets, i)))
        etr = out["effective_tax_rate"][i]
        etr = 0.21 if etr is None or not 0 <= etr <= 0.5 else etr
        nopat = None if ebit[i] is None else ebit[i] * (1 - etr)
        avg_ic = _avg(invested, i)
        out["roic"].append(safe_div(nopat, avg_ic) if (avg_ic or 0) > 0 else None)
        out["quick_ratio"].append(safe_div(None if tca[i] is None else tca[i] - (invy[i] or 0), tcl[i]))

    out["cagr"] = {
        "revenue": cagr(rev[0], rev[-1], n - 1),
        "net_income": cagr(ni[0], ni[-1], n - 1),
        "eps": cagr(eps[0], eps[-1], n - 1),
    }
    return out


def valuation_multiples(fin: dict, price: float, shares_outstanding: float) -> dict:
    """Trailing (latest fiscal year) valuation multiples.

    market cap = price x shares outstanding
    enterprise value = market cap + total debt - cash
    P/E = price / diluted EPS (NM if EPS <= 0); EV/EBITDA NM if EBITDA <= 0."""
    inc, bal, cf = fin["income_statement"], fin["balance_sheet"], fin["cash_flow"]
    i = len(fin["fiscal_years"]) - 1
    mcap = price * shares_outstanding
    debt = total_debt(bal, i)
    cash = bal.get("cash_and_equivalents", [0])[i] or 0
    ev = mcap + debt - cash
    ebitda = (inc["operating_income"][i] or 0) + (cf.get("depreciation_amortization", [0] * (i + 1))[i] or 0)
    eps = inc.get("eps_diluted", [None])[i]
    rev = inc["revenue"][i]
    ni = inc["net_income"][i]
    eq = bal.get("total_equity", [None])[i]
    fcf = (cf.get("operating_cash_flow", [0])[i] or 0) + (cf.get("capital_expenditures", [0])[i] or 0)
    return {
        "price": price,
        "shares_outstanding": shares_outstanding,
        "market_cap": mcap,
        "total_debt": debt,
        "cash": cash,
        "enterprise_value": ev,
        "pe": safe_div(price, eps) if (eps or 0) > 0 else None,
        "ev_ebitda": safe_div(ev, ebitda) if ebitda > 0 else None,
        "ev_revenue": safe_div(ev, rev),
        "ps": safe_div(mcap, rev),
        "pb": safe_div(mcap, eq) if (eq or 0) > 0 else None,
        "fcf_yield": safe_div(fcf, mcap),
        "earnings_yield": safe_div(ni, mcap),
        "ebitda": ebitda,
    }
