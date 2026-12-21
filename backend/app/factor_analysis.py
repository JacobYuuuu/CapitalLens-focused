"""Factor exposure analysis for a security or a portfolio."""
from __future__ import annotations

import pandas as pd

from .data import factor_data, service
from .finance import factors as fx
from .finance.timeseries import total_return_index

LIMITATIONS = [
    "Exposures are estimated from past returns over the chosen window; they drift as a company or portfolio changes.",
    "A portfolio is analysed with its current holdings at fixed current market-value weights over the whole "
    "window (a holdings-based view), not its actual trading history.",
    "Standard errors are Newey-West (heteroskedasticity- and autocorrelation-consistent). A p-value below 0.05 "
    "is conventionally called significant; with several factors, some will look significant by chance.",
    "Alpha is the average return not explained by the factors. It includes skill, luck, missing factors and "
    "estimation error, and is rarely significant over a few years.",
    "Daily regressions can understate the market beta of less liquid stocks (non-synchronous trading); the "
    "monthly option reduces this at the cost of fewer observations.",
]


def _returns(ticker: str) -> pd.Series:
    p = service.prices(ticker)
    return total_return_index(p["frame"]["close"], p["dividends"], p["splits"]).pct_change(fill_method=None)


def run(body: dict) -> dict:
    weights: dict[str, float] = {}
    label = None
    if body.get("holdings"):
        values = {}
        for h in body["holdings"]:
            t = h["ticker"].upper()
            values[t] = values.get(t, 0.0) + float(h["shares"]) * service.current_price(t)
        tot = sum(values.values())
        weights = {t: v / tot for t, v in values.items()}
        label = body.get("label") or "Portfolio"
    else:
        tickers = [t.upper() for t in body.get("tickers", []) if t.strip()]
        if not tickers:
            raise ValueError("Choose a ticker or a portfolio.")
        weights = {t: 1 / len(tickers) for t in tickers}
        label = tickers[0] if len(tickers) == 1 else "Equal-weight basket"
    tickers = list(weights)

    fdata = factor_data.factors_for(tickers)
    F = fdata["frame"]
    rets = pd.DataFrame({t: _returns(t) for t in tickers}).dropna()
    end = min(rets.index[-1], F.index[-1])
    start = end - pd.DateOffset(years=float(body.get("lookback_years", 3)))
    rets = rets[(rets.index > start) & (rets.index <= end)]
    port = (rets * pd.Series(weights)).sum(axis=1)

    model, freq = body.get("model", "ff5"), body.get("frequency", "daily")
    window = body.get("rolling_window") or (126 if freq == "daily" else 24)
    main = fx.regress(port, F, model, freq, rolling_window=window)

    comparison = []
    for m in fx.MODELS:
        try:
            r = fx.regress(port, F, m, freq)
            comparison.append({"model": m, "name": fx.MODELS[m]["name"], "r2": r["r2"], "adj_r2": r["adj_r2"],
                               "alpha": r["coefficients"][0]["coef"], "alpha_t": r["coefficients"][0]["t"],
                               "alpha_p": r["coefficients"][0]["p"], "residual_vol": r["residual_vol"]})
        except ValueError:
            continue

    holdings = []
    if len(tickers) > 1:
        for t in tickers:
            try:
                r = fx.regress(rets[t], F, model, freq)
            except ValueError:
                continue
            holdings.append({"ticker": t, "weight": weights[t], "r2": r["r2"],
                             "alpha": r["coefficients"][0]["coef"],
                             "betas": {c["term"]: c["coef"] for c in r["coefficients"][1:]},
                             "t": {c["term"]: c["t"] for c in r["coefficients"][1:]}})

    return {
        "subject": {"label": label, "tickers": tickers, "weights": weights},
        **main,
        "comparison": comparison,
        "holdings": holdings,
        "factor_info": {k: {"label": v[0], "description": v[1]} for k, v in fx.FACTOR_INFO.items()},
        "models": {k: v["name"] for k, v in fx.MODELS.items()},
        "is_demo": fdata["is_demo"],
        "source": fdata["source"],
        "factor_data_end": str(F.index[-1].date()),
        "limitations": LIMITATIONS,
    }
