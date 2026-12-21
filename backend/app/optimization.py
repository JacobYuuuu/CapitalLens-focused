"""Use-case layer for portfolio optimization: build return history, estimate inputs, solve, disclose."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import get_settings
from .data import service
from .finance import optimize as opt
from .finance.timeseries import TRADING_DAYS, total_return_index

MAX_ASSETS = 25


def run(body: dict) -> dict:
    s = get_settings()
    holdings = body.get("holdings") or []
    tickers = list(dict.fromkeys([t.strip().upper() for t in (body.get("tickers") or []) if t.strip()] +
                                 [h["ticker"].upper() for h in holdings]))
    if len(tickers) < 2:
        raise ValueError("Choose at least two securities to optimize.")
    if len(tickers) > MAX_ASSETS:
        raise ValueError(f"Use at most {MAX_ASSETS} securities.")
    rf = float(body.get("risk_free_rate", s.risk_free_rate))
    lower = -float(body.get("max_short", 0.0)) if body.get("allow_short") else float(body.get("min_weight", 0.0))
    upper = float(body.get("max_weight", 1.0))
    years = float(body.get("lookback_years", 3))
    model = body.get("return_model", "historical")
    delta = float(body.get("shrinkage", 0.0))

    # ---- return history (total returns, common dates only)
    tr, close, splits = {}, {}, {}
    for t in tickers:
        p = service.prices(t)
        tr[t] = total_return_index(p["frame"]["close"], p["dividends"], p["splits"])
        close[t], splits[t] = p["frame"]["close"], p["splits"]
    bench = body.get("benchmark") or service.benchmark_for(tickers)
    bp = service.prices(bench)
    tr_b = total_return_index(bp["frame"]["close"], bp["dividends"], bp["splits"])
    frame = pd.DataFrame(tr).dropna()
    end = frame.index[-1]
    frame = frame.loc[end - pd.DateOffset(years=years):]
    rets = frame.pct_change().dropna()
    bench_r = tr_b.reindex(rets.index).pct_change().reindex(rets.index)
    first_dates = {t: tr[t].first_valid_index().date().isoformat() for t in tickers}
    notes = []
    if len(rets) < TRADING_DAYS * 0.9 * years:
        short = [t for t, d in first_dates.items() if pd.Timestamp(d) > end - pd.DateOffset(years=years)]
        notes.append(f"Only {len(rets)} common trading days are available"
                     f"{' because ' + ', '.join(short) + ' started trading later' if short else ''}; all estimates use this shorter window.")
    if len(rets) < 120:
        raise ValueError("Fewer than 120 days of overlapping history: too little to estimate a covariance matrix.")
    R = rets.to_numpy()

    mu_hist, cov_s = opt.historical_inputs(R)
    cov = opt.shrink_covariance(cov_s, delta)
    betas = None
    if model == "capm":
        b = bench_r.fillna(0).to_numpy()
        mu, betas = opt.capm_returns(R, b, rf, s.equity_risk_premium)
        mu_fn = lambda x: opt.capm_returns(x, b[: len(x)], rf, s.equity_risk_premium)[0]  # noqa: E731
    elif model == "custom":
        custom = body.get("expected_returns") or {}
        mu = np.array([float(custom.get(t, mu_hist[i])) for i, t in enumerate(tickers)])
        mu_fn = lambda x: mu  # noqa: E731
    else:
        mu, mu_fn = mu_hist, None

    def pack(pid: str, name: str, w: np.ndarray, note: str = "") -> dict:
        return {"id": pid, "name": name, "weights": [float(x) for x in w], "note": note, **opt.stats(w, mu, cov, rf)}

    portfolios, errors = [], []
    solvers = [
        ("min_variance", "Minimum variance", lambda: opt.min_variance(cov, lower, upper)),
        ("max_sharpe", "Maximum Sharpe", lambda: opt.max_sharpe(mu, cov, rf, lower, upper)),
        ("risk_parity", "Risk parity", lambda: opt.risk_parity(cov, max(lower, 0.0), upper)),
        ("equal_weight", "Equal weight", lambda: np.full(len(tickers), 1 / len(tickers))),
    ]
    if body.get("target_return") is not None:
        tr_t = float(body["target_return"])
        solvers.append(("target_return", f"Target return {tr_t:.1%}", lambda: opt.target_return(mu, cov, tr_t, lower, upper)))
    if body.get("target_volatility") is not None:
        tv = float(body["target_volatility"])
        solvers.append(("target_volatility", f"Target volatility {tv:.1%}", lambda: opt.target_volatility(mu, cov, tv, lower, upper)))
    for pid, name, fn in solvers:
        try:
            portfolios.append(pack(pid, name, fn(), "Ignores the weight limits" if pid == "equal_weight" and 1 / len(tickers) > upper else ""))
        except opt.OptimizationError as e:
            errors.append({"id": pid, "name": name, "error": str(e)})
    if holdings:
        mv = {}
        for h in holdings:
            t = h["ticker"].upper()
            sf = float(np.prod([float(r) for d, r in splits[t].items() if pd.Timestamp(d) > pd.Timestamp(h["purchase_date"])])) if len(splits[t]) else 1.0
            mv[t] = mv.get(t, 0.0) + float(h["shares"]) * sf * float(close[t].iloc[-1])
        tot = sum(mv.values())
        if tot > 0:
            portfolios.append(pack("current", "Your portfolio", np.array([mv.get(t, 0.0) / tot for t in tickers]),
                                   "Current market values; not constrained"))

    try:
        front = opt.frontier(mu, cov, lower, upper, points=int(body.get("frontier_points", 40)))
    except opt.OptimizationError as e:
        front, errors = [], errors + [{"id": "frontier", "name": "Efficient frontier", "error": str(e)}]
    draws = int(body.get("bootstrap", 0))
    boot = opt.bootstrap_max_sharpe(R, rf, lower, upper, draws, seed=7, mu_fn=mu_fn, delta=delta) if draws else {"draws": 0}
    sd = np.sqrt(np.diag(cov))
    is_demo = all(service.is_demo(t) for t in tickers)
    return {
        "tickers": tickers, "is_demo": is_demo, "benchmark": bench,
        "window": {"start": rets.index[0].date().isoformat(), "end": rets.index[-1].date().isoformat(), "days": len(rets)},
        "assets": [{"ticker": t, "expected_return": float(mu[i]), "historical_return": float(mu_hist[i]), "volatility": float(sd[i]),
                    "beta": None if betas is None else float(betas[i]), "first_date": first_dates[t]} for i, t in enumerate(tickers)],
        "correlation": (cov / np.outer(sd, sd)).round(4).tolist(),
        "portfolios": portfolios, "errors": errors, "frontier": front, "bootstrap": boot,
        "assumptions": {"risk_free_rate": rf, "return_model": model, "shrinkage": delta, "lower": lower, "upper": upper,
                        "equity_risk_premium": s.equity_risk_premium, "lookback_years": years},
        "notes": notes,
        "limitations": [
            "Expected returns estimated from a few years of history carry large standard errors (roughly volatility ÷ √years: "
            "a 30%-volatility stock measured over 3 years has a mean known only to about ±17% a year). Optimizers magnify "
            "those errors by loading up on whichever assets happened to do best.",
            "Covariances are estimated more reliably than means, which is why minimum-variance and risk-parity portfolios are "
            "usually more stable than maximum-Sharpe ones. Shrinkage and weight limits reduce the error-maximizing effect.",
            "Mean-variance treats risk as volatility only. It ignores fat tails, liquidity, taxes and trading costs, and "
            "assumes the estimated relationships stay constant.",
            "These are hypothetical model portfolios for analysis, not recommendations.",
        ],
        "source": "Demo data (synthetic)" if is_demo else "Tiingo daily total returns (split- and dividend-adjusted)",
    }
