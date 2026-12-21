"""Monte Carlo simulation of portfolio value.

Each path draws daily *log* returns for every holding jointly, so cross-asset correlation is
preserved, then combines them with constant (daily-rebalanced) portfolio weights:

    r_p,t = sum_i w_i (exp(x_i,t) - 1)
    V_T   = V_0 x prod_t (1 + r_p,t)

Return generators
    normal      x_t ~ N(mu, Sigma)                         (Cholesky of the sample covariance)
    student_t   x_t = mu + L z sqrt((nu-2)/W), W ~ chi2(nu) (same covariance, fatter tails)
    bootstrap   x_t = a historical day drawn with replacement (keeps empirical fat tails/skew)

Risk measures on the horizon P&L distribution at confidence c:
    VaR_c  = -quantile_{1-c}(V_T - V_0)                  (a positive number = loss)
    CVaR_c = -E[V_T - V_0 | V_T - V_0 <= -VaR_c]         (expected shortfall)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

LIMITATIONS = [
    "Assumes the future return distribution resembles the historical sample window; regime changes are not modelled.",
    "Normal and Student-t generators assume returns are independent day-to-day (no volatility clustering or momentum).",
    "The historical bootstrap can only replay days that occurred in the lookback window.",
    "Weights are held constant (daily rebalancing); transaction costs, taxes, and cash flows are ignored.",
    "Correlations are estimated from history and tend to rise during market stress, so tail risk may be understated.",
    "Results are probabilistic estimates for education, not forecasts or investment advice.",
]


def simulate(returns: pd.DataFrame, weights: dict[str, float], initial_value: float, horizon_days: int,
             n_sims: int = 10_000, method: str = "normal", df: int = 5, seed: int | None = 42,
             annual_return_override: float | None = None, annual_vol_override: float | None = None,
             confidence_levels: tuple[float, ...] = (0.95, 0.99), checkpoints: int = 60) -> dict:
    if method not in ("normal", "student_t", "bootstrap"):
        raise ValueError("method must be normal, student_t or bootstrap")
    if not 1 <= horizon_days <= 2520:
        raise ValueError("Horizon must be between 1 and 2520 trading days (10 years).")
    if not 100 <= n_sims <= 50_000:
        raise ValueError("Number of simulations must be between 100 and 50,000.")
    tickers = [t for t in weights if t in returns.columns]
    w = np.array([weights[t] for t in tickers], dtype=float)
    if w.sum() <= 0:
        raise ValueError("Portfolio weights must be positive.")
    w = w / w.sum()
    logr = np.log1p(returns[tickers]).dropna()
    if len(logr) < 60:
        raise ValueError("Need at least 60 days of overlapping history across holdings.")
    hist = logr.to_numpy()
    mu = hist.mean(axis=0)
    cov = np.cov(hist, rowvar=False, ddof=1).reshape(len(tickers), len(tickers))

    # historical portfolio stats (used to honour user overrides)
    hist_port = (np.expm1(hist) @ w)
    hist_ann_ret = float(np.prod(1 + hist_port) ** (252 / len(hist_port)) - 1)
    hist_ann_vol = float(hist_port.std(ddof=1) * np.sqrt(252))
    scale = 1.0
    if annual_vol_override is not None:
        if annual_vol_override <= 0:
            raise ValueError("Volatility override must be positive.")
        scale = annual_vol_override / hist_ann_vol
    shift = 0.0
    if annual_return_override is not None:
        # shift every asset's mean log return by the same amount so the portfolio drift matches
        target_daily_log = np.log1p(annual_return_override) / 252
        current_daily_log = np.log1p(hist_ann_ret) / 252
        shift = target_daily_log - current_daily_log

    rng = np.random.default_rng(seed)
    chol = np.linalg.cholesky(cov + np.eye(len(tickers)) * 1e-12)
    wealth = np.ones(n_sims)
    steps = sorted(set(np.linspace(0, horizon_days, min(checkpoints, horizon_days) + 1).astype(int)))
    fan = {0: np.ones(n_sims)}
    demeaned = hist - mu
    for t in range(1, horizon_days + 1):
        if method == "bootstrap":
            x = demeaned[rng.integers(0, len(hist), n_sims)] * scale + mu + shift
        else:
            z = rng.standard_normal((n_sims, len(tickers))) @ chol.T
            if method == "student_t":
                z *= np.sqrt((df - 2) / rng.chisquare(df, n_sims))[:, None]
            x = mu + shift + z * scale
        wealth *= 1 + np.expm1(x) @ w
        if t in steps:
            fan[t] = wealth.copy()

    terminal = wealth * initial_value
    pnl = terminal - initial_value
    risk = []
    for c in confidence_levels:
        q = float(np.quantile(pnl, 1 - c))
        tail = pnl[pnl <= q]
        risk.append({"confidence": c, "var": -q, "var_pct": -q / initial_value,
                     "cvar": float(-tail.mean()), "cvar_pct": float(-tail.mean() / initial_value)})
    pct = [5, 25, 50, 75, 95]
    fan_out = [{"day": s, **{f"p{p}": float(np.percentile(fan[s], p) * initial_value) for p in pct}} for s in sorted(fan)]
    counts, edges = np.histogram(terminal, bins=60)
    return {
        "inputs": {"method": method, "n_sims": n_sims, "horizon_days": horizon_days, "initial_value": initial_value,
                   "lookback_days": len(hist), "seed": seed, "student_t_df": df if method == "student_t" else None,
                   "weights": dict(zip(tickers, w.round(4).tolist()))},
        "assumptions": {
            "historical_annual_return": hist_ann_ret, "historical_annual_volatility": hist_ann_vol,
            "simulated_annual_return": annual_return_override if annual_return_override is not None else hist_ann_ret,
            "simulated_annual_volatility": hist_ann_vol * scale,
        },
        "terminal": {
            "mean": float(terminal.mean()), "median": float(np.median(terminal)),
            "std": float(terminal.std(ddof=1)), "min": float(terminal.min()), "max": float(terminal.max()),
            "probability_of_loss": float((pnl < 0).mean()),
            "percentiles": {f"p{p}": float(np.percentile(terminal, p)) for p in [1, 5, 10, 25, 50, 75, 90, 95, 99]},
        },
        "risk": risk,
        "fan_chart": fan_out,
        "histogram": [{"bin_start": float(edges[i]), "bin_end": float(edges[i + 1]), "count": int(counts[i])} for i in range(len(counts))],
        "limitations": LIMITATIONS,
    }
