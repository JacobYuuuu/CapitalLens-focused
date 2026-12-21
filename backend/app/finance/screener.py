"""Stock screener: metric definitions, per-company metric calculation and filter evaluation.

Every metric is computed from data the platform already holds (annual statements, daily prices,
cash dividends). A metric that cannot be computed is ``None`` - never zero - and a company with a
missing value fails any filter on that metric (we cannot confirm it passes).

Definitions (latest fiscal year = "FY", trailing twelve months = "TTM")
-----------------------------------------------------------------------
* P/E = price / FY diluted EPS (None if EPS <= 0). Forward P/E needs analyst estimates, which no
  free source used here provides, so it is always reported as unavailable.
* EV/EBITDA, P/S, P/B, FCF yield: see ``ratios.valuation_multiples``.
* Dividend yield = TTM cash dividends per share (split-adjusted, from the price feed) / price.
* Volatility = annualized std. dev. of the last 252 daily total returns.
* Beta = OLS slope of the last 252 daily total returns on the benchmark's (raw, not Blume-adjusted).
* Momentum 12-1 = total return from t-252 to t-21 trading days (skips the latest month, the
  standard Jegadeesh-Titman construction that avoids short-term reversal).
* DCF upside = base-case value per share from the platform's default DCF / price - 1.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

TRADING_DAYS = 252


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    group: str
    fmt: str            # money | pct | mult | num | text
    description: str
    higher_is_better: bool | None = None
    pit: bool = False   # can be computed point-in-time for backtests


FIELDS: list[Field] = [
    Field("sector", "Sector", "Profile", "text", "GICS sector (live universe) or the demo sector."),
    Field("industry", "Industry", "Profile", "text", "SEC SIC industry description (live) or demo industry."),
    Field("price", "Price", "Market", "money", "Last close or latest intraday quote, USD."),
    Field("market_cap", "Market cap", "Market", "money", "Price x shares outstanding, USD millions.", pit=True),
    Field("enterprise_value", "EV", "Market", "money", "Market cap + total debt - cash, USD millions."),
    Field("pe", "P/E", "Valuation", "mult", "Price / latest fiscal-year diluted EPS. Not meaningful if EPS <= 0.", False, True),
    Field("forward_pe", "Fwd P/E", "Valuation", "mult", "Requires analyst EPS estimates; not available from the free data sources used.", False),
    Field("ev_ebitda", "EV/EBITDA", "Valuation", "mult", "Enterprise value / FY EBITDA (operating income + D&A).", False),
    Field("ps", "P/S", "Valuation", "mult", "Market cap / FY revenue.", False, True),
    Field("pb", "P/B", "Valuation", "mult", "Market cap / FY-end shareholders' equity.", False, True),
    Field("fcf_yield", "FCF yield", "Valuation", "pct", "FY free cash flow (CFO - capex) / market cap.", True, True),
    Field("dividend_yield", "Div. yield", "Valuation", "pct", "Trailing-12-month cash dividends per share / price.", True, True),
    Field("dcf_upside", "DCF upside", "Valuation", "pct", "Default base-case DCF value per share / price - 1 (model output, not a forecast).", True),
    Field("revenue_growth", "Rev growth", "Growth", "pct", "FY revenue / prior FY revenue - 1.", True, True),
    Field("eps_growth", "EPS growth", "Growth", "pct", "FY diluted EPS / prior FY - 1 (None if prior EPS <= 0).", True, True),
    Field("gross_margin", "Gross mgn", "Profitability", "pct", "FY gross profit / revenue.", True, True),
    Field("operating_margin", "Op mgn", "Profitability", "pct", "FY operating income / revenue.", True, True),
    Field("net_margin", "Net mgn", "Profitability", "pct", "FY net income / revenue.", True, True),
    Field("roe", "ROE", "Returns", "pct", "Net income / average shareholders' equity.", True, True),
    Field("roa", "ROA", "Returns", "pct", "Net income / average total assets.", True),
    Field("roic", "ROIC", "Returns", "pct", "NOPAT / average (debt + equity - cash).", True),
    Field("debt_to_equity", "Debt/Eq", "Balance sheet", "mult", "Total debt / shareholders' equity.", False, True),
    Field("current_ratio", "Current", "Balance sheet", "mult", "Current assets / current liabilities.", True),
    Field("beta", "Beta", "Risk", "num", "Raw OLS beta of 1-year daily total returns vs the benchmark.", None, True),
    Field("volatility", "Volatility", "Risk", "pct", "Annualized std. dev. of 1-year daily total returns.", False, True),
    Field("momentum_12_1", "Mom 12-1", "Momentum", "pct", "Total return from 12 months to 1 month ago.", True, True),
    Field("return_6m", "6M return", "Momentum", "pct", "Total return over the last 126 trading days.", True, True),
    Field("return_1y", "1Y return", "Momentum", "pct", "Total return over the last 252 trading days.", True, True),
]
FIELD_BY_KEY = {f.key: f for f in FIELDS}
NUMERIC = {f.key for f in FIELDS if f.fmt != "text"}


def _f(x) -> float | None:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _ratio(a, b, positive_denominator: bool = True) -> float | None:
    a, b = _f(a), _f(b)
    if a is None or b is None or b == 0 or (positive_denominator and b < 0):
        return None
    return a / b


def _simple_returns(index: pd.Series) -> tuple[np.ndarray, pd.Index]:
    """pct_change(fill_method=None).dropna() in NumPy: the backtester calls this thousands of times,
    where pandas' per-call overhead dominated (same values; differences are float rounding only)."""
    v = index.to_numpy(dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        ret = v[1:] / v[:-1] - 1
    keep = ~np.isnan(ret)
    return ret[keep], index.index[1:][keep]


def price_metrics(tr_index: pd.Series, bench_tr_index: pd.Series | None) -> dict:
    """Risk and momentum metrics from a total-return index (split- and dividend-adjusted)."""
    s = tr_index.dropna()
    out = {"volatility": None, "beta": None, "momentum_12_1": None, "return_6m": None, "return_1y": None}
    if len(s) < 30:
        return out
    r, r_dates = _simple_returns(s)
    r, r_dates = r[-TRADING_DAYS:], r_dates[-TRADING_DAYS:]
    if len(r) >= 60:
        out["volatility"] = float(np.std(r, ddof=1) * np.sqrt(TRADING_DAYS))
    if bench_tr_index is not None and len(bench_tr_index) > 1:
        b, b_dates = _simple_returns(bench_tr_index)
        pos = b_dates.get_indexer(r_dates)  # inner join on date
        a, b = r[pos >= 0], b[pos[pos >= 0]]
        b_var = float(np.var(b, ddof=1)) if len(b) > 1 else 0.0
        if len(a) >= 60 and b_var > 0:
            out["beta"] = float(np.cov(a, b, ddof=1)[0, 1] / b_var)
    if len(s) > TRADING_DAYS:
        out["momentum_12_1"] = float(s.iloc[-22] / s.iloc[-1 - TRADING_DAYS] - 1)
        out["return_1y"] = float(s.iloc[-1] / s.iloc[-1 - TRADING_DAYS] - 1)
    if len(s) > 126:
        out["return_6m"] = float(s.iloc[-1] / s.iloc[-127] - 1)
    return out


def ttm_dividend_yield(dividends: pd.Series, splits: pd.Series, price: float, as_of: pd.Timestamp) -> float | None:
    """Trailing-12-month dividends per share in today's share terms / price.
    An empty dividend history means the feed reports no dividends, i.e. a true zero yield."""
    if not price or price <= 0:
        return None
    total = 0.0
    for d, amt in dividends.items():
        d = pd.Timestamp(d)
        if as_of - pd.Timedelta(days=365) < d <= as_of:
            ratio = 1.0
            for sd, sr in splits.items():
                if pd.Timestamp(sd) > d:
                    ratio *= float(sr)
            total += float(amt) / ratio
    return total / price


def fundamental_metrics(fin: dict, ratios: dict, valuation: dict) -> dict:
    inc = fin["income_statement"]
    last = -1
    eps = inc.get("eps_diluted", [None])
    eps_growth = None
    if len(eps) >= 2 and _f(eps[-2]) and _f(eps[-2]) > 0 and _f(eps[-1]) is not None:
        eps_growth = eps[-1] / eps[-2] - 1
    pick = lambda k: _f(ratios.get(k, [None])[last]) if ratios.get(k) else None  # noqa: E731
    return {
        "market_cap": _f(valuation.get("market_cap")), "enterprise_value": _f(valuation.get("enterprise_value")),
        "pe": _f(valuation.get("pe")), "forward_pe": None, "ev_ebitda": _f(valuation.get("ev_ebitda")),
        "ps": _f(valuation.get("ps")), "pb": _f(valuation.get("pb")), "fcf_yield": _f(valuation.get("fcf_yield")),
        "revenue_growth": pick("revenue_growth"), "eps_growth": _f(eps_growth),
        "gross_margin": pick("gross_margin"), "operating_margin": pick("operating_margin"), "net_margin": pick("net_margin"),
        "roe": pick("roe"), "roa": pick("roa"), "roic": pick("roic"),
        "debt_to_equity": pick("debt_to_equity"), "current_ratio": pick("current_ratio"),
    }


# ---------------------------------------------------------------------------- filters

OPS = {">=": lambda v, x: v >= x, "<=": lambda v, x: v <= x, ">": lambda v, x: v > x, "<": lambda v, x: v < x}


def passes(row: dict, filters: list[dict]) -> bool:
    """All filters must hold. Text filters match exactly (case-insensitive); numeric filters compare
    the stored value (percentages as fractions). Missing values fail."""
    for flt in filters:
        k, op, x = flt["field"], flt.get("op", ">="), flt.get("value")
        v = row.get(k)
        if k not in NUMERIC:
            if x in (None, "", []):
                continue
            allowed = {str(a).lower() for a in (x if isinstance(x, list) else [x])}
            if v is None or str(v).lower() not in allowed:
                return False
            continue
        v, x = _f(v), _f(x)
        if x is None:
            continue
        if v is None or op not in OPS or not OPS[op](v, x):
            return False
    return True


def apply_screen(rows: list[dict], filters: list[dict]) -> tuple[list[dict], dict]:
    kept = [r for r in rows if passes(r, filters)]
    missing = {}
    for flt in filters:
        if flt["field"] in NUMERIC and _f(flt.get("value")) is not None:
            n = sum(1 for r in rows if _f(r.get(flt["field"])) is None)
            if n:
                missing[flt["field"]] = n
    return kept, {"excluded_for_missing_data": missing}


# Predefined strategies. Thresholds are conventional screening levels, not recommendations.
PRESETS: list[dict] = [
    {"id": "value", "name": "Value", "description": "Cheap on earnings and cash flow, with a sound balance sheet.",
     "filters": [{"field": "pe", "op": "<=", "value": 20}, {"field": "fcf_yield", "op": ">=", "value": 0.04},
                 {"field": "debt_to_equity", "op": "<=", "value": 1.5}],
     "sort": {"field": "fcf_yield", "dir": "desc"}},
    {"id": "growth", "name": "Growth", "description": "Double-digit revenue growth with growing earnings.",
     "filters": [{"field": "revenue_growth", "op": ">=", "value": 0.10}, {"field": "eps_growth", "op": ">=", "value": 0.10}],
     "sort": {"field": "revenue_growth", "dir": "desc"}},
    {"id": "quality", "name": "Quality", "description": "High returns on capital, strong margins, modest leverage.",
     "filters": [{"field": "roic", "op": ">=", "value": 0.15}, {"field": "operating_margin", "op": ">=", "value": 0.15},
                 {"field": "debt_to_equity", "op": "<=", "value": 1.0}],
     "sort": {"field": "roic", "dir": "desc"}},
    {"id": "momentum", "name": "Momentum", "description": "Positive 12-1 month and 6-month price momentum.",
     "filters": [{"field": "momentum_12_1", "op": ">=", "value": 0.10}, {"field": "return_6m", "op": ">=", "value": 0.0}],
     "sort": {"field": "momentum_12_1", "dir": "desc"}},
    {"id": "dividend", "name": "Dividend", "description": "Meaningful yield that free cash flow can cover.",
     "filters": [{"field": "dividend_yield", "op": ">=", "value": 0.02}, {"field": "fcf_yield", "op": ">=", "value": 0.03}],
     "sort": {"field": "dividend_yield", "dir": "desc"}},
]
