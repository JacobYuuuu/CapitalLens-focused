"""Mean-variance portfolio optimization (Markowitz) with SciPy.

Inputs are annualized: expected returns ``mu`` (n,) and covariance ``cov`` (n, n). Weights sum to 1
and stay inside ``[lower, upper]`` (lower = 0 means long-only).

* Minimum variance:        min w'Σw
* Maximum Sharpe:          max (w'μ - rf) / sqrt(w'Σw)
* Target return:           min w'Σw  s.t. w'μ = target
* Target volatility:       max w'μ   s.t. sqrt(w'Σw) <= target
* Risk parity (ERC):       each asset's risk contribution w_i (Σw)_i / w'Σw equals 1/n
* Efficient frontier:      target-return problems between the min-variance return and the highest
                           return the constraints allow.

Estimation helpers: historical or CAPM-implied expected returns, and covariance shrinkage toward a
constant-correlation target, Σ = (1-δ)S + δF (Ledoit-Wolf-style, with δ chosen by the user).
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import linprog, minimize

TRADING_DAYS = 252


class OptimizationError(ValueError):
    pass


# ------------------------------------------------------------------------- estimation
def historical_inputs(returns: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Annualized arithmetic mean and sample covariance of daily returns (rows = days)."""
    return returns.mean(axis=0) * TRADING_DAYS, np.cov(returns, rowvar=False, ddof=1) * TRADING_DAYS


def capm_returns(returns: np.ndarray, bench: np.ndarray, rf: float, erp: float) -> tuple[np.ndarray, np.ndarray]:
    """E[r_i] = rf + beta_i * ERP, with beta from daily returns vs the benchmark."""
    var_b = np.var(bench, ddof=1)
    betas = np.array([np.cov(returns[:, i], bench, ddof=1)[0, 1] / var_b for i in range(returns.shape[1])])
    return rf + betas * erp, betas


def shrink_covariance(cov: np.ndarray, delta: float) -> np.ndarray:
    """Blend the sample covariance with a constant-correlation target (same variances, average correlation)."""
    if delta <= 0:
        return cov
    sd = np.sqrt(np.diag(cov))
    corr = cov / np.outer(sd, sd)
    n = len(sd)
    rbar = (corr.sum() - n) / (n * (n - 1)) if n > 1 else 0.0
    target = rbar * np.outer(sd, sd)
    np.fill_diagonal(target, sd ** 2)
    return (1 - delta) * cov + delta * target


# ------------------------------------------------------------------------- stats
def stats(w: np.ndarray, mu: np.ndarray, cov: np.ndarray, rf: float) -> dict:
    var = float(w @ cov @ w)
    vol = float(np.sqrt(max(var, 0.0)))
    ret = float(w @ mu)
    rc = (w * (cov @ w)) / var if var > 0 else np.zeros_like(w)
    asset_vol = np.sqrt(np.diag(cov))
    return {"expected_return": ret, "volatility": vol, "sharpe": (ret - rf) / vol if vol > 0 else None,
            "risk_contributions": rc.tolist(), "effective_n": float(1 / np.sum(w ** 2)) if np.any(w) else 0.0,
            "diversification_ratio": float(w @ asset_vol / vol) if vol > 0 else None, "max_weight": float(np.max(np.abs(w)))}


# ------------------------------------------------------------------------- solvers
def _check(n: int, lower: float, upper: float) -> None:
    if lower > upper:
        raise OptimizationError("The minimum weight is above the maximum weight.")
    if n * upper < 1 - 1e-9 or n * lower > 1 + 1e-9:
        raise OptimizationError(f"No portfolio of {n} assets can sum to 100% with weights between {lower:.0%} and {upper:.0%}.")


def _solve(obj, n: int, lower: float, upper: float, extra: list[dict] | None = None, x0: np.ndarray | None = None, jac=None) -> np.ndarray:
    _check(n, lower, upper)
    cons = [{"type": "eq", "fun": lambda w: np.sum(w) - 1, "jac": lambda w: np.ones_like(w)}] + (extra or [])
    start = np.clip(np.full(n, 1 / n) if x0 is None else x0, lower, upper)
    res = minimize(obj, start, jac=jac, method="SLSQP", bounds=[(lower, upper)] * n, constraints=cons,
                   options={"maxiter": 1000, "ftol": 1e-12})
    if not res.success:
        raise OptimizationError(f"The optimizer did not converge: {res.message}")
    w = np.clip(res.x, lower, upper)
    return w / w.sum()


def min_variance(cov: np.ndarray, lower=0.0, upper=1.0) -> np.ndarray:
    return _solve(lambda w: w @ cov @ w, len(cov), lower, upper, jac=lambda w: 2 * cov @ w)


def max_sharpe(mu: np.ndarray, cov: np.ndarray, rf: float, lower=0.0, upper=1.0) -> np.ndarray:
    if np.max(mu) <= rf:
        raise OptimizationError("No asset is expected to beat the risk-free rate, so the maximum-Sharpe portfolio is undefined.")
    def neg(w):
        v = np.sqrt(w @ cov @ w)
        return -(w @ mu - rf) / v
    best = None
    for x0 in (None, min_variance(cov, lower, upper)):     # two starts guard against a poor local stop
        try:
            w = _solve(neg, len(mu), lower, upper, x0=x0)
        except OptimizationError:
            continue
        if best is None or neg(w) < neg(best):
            best = w
    if best is None:
        raise OptimizationError("The maximum-Sharpe problem did not converge.")
    return best


def max_return(mu: np.ndarray, lower=0.0, upper=1.0) -> float:
    n = len(mu)
    _check(n, lower, upper)
    r = linprog(-mu, A_eq=np.ones((1, n)), b_eq=[1], bounds=[(lower, upper)] * n, method="highs")
    return float(-r.fun)


def target_return(mu: np.ndarray, cov: np.ndarray, target: float, lower=0.0, upper=1.0) -> np.ndarray:
    hi, lo = max_return(mu, lower, upper), -max_return(-mu, lower, upper)
    if not lo - 1e-9 <= target <= hi + 1e-9:
        raise OptimizationError(f"A {target:.1%} expected return is not reachable with these constraints (range {lo:.1%} to {hi:.1%}).")
    return _solve(lambda w: w @ cov @ w, len(mu), lower, upper, jac=lambda w: 2 * cov @ w,
                  extra=[{"type": "eq", "fun": lambda w: w @ mu - target, "jac": lambda w: mu}])


def target_volatility(mu: np.ndarray, cov: np.ndarray, target: float, lower=0.0, upper=1.0) -> np.ndarray:
    w_min = min_variance(cov, lower, upper)
    floor = float(np.sqrt(w_min @ cov @ w_min))
    if target < floor - 1e-9:
        raise OptimizationError(f"{target:.1%} volatility is below the minimum-variance portfolio's {floor:.1%}.")
    return _solve(lambda w: -(w @ mu), len(mu), lower, upper, jac=lambda w: -mu, x0=w_min,
                  extra=[{"type": "ineq", "fun": lambda w: target ** 2 - w @ cov @ w, "jac": lambda w: -2 * cov @ w}])


def risk_parity(cov: np.ndarray, lower=0.0, upper=1.0) -> np.ndarray:
    """Equal risk contributions. Unconstrained long-only ERC solves min ½w'Σw - (1/n)Σ ln w (then rescale),
    which is convex; with weight caps we minimise the squared deviations of contributions instead."""
    n = len(cov)
    _check(n, max(lower, 0.0), upper)
    y = minimize(lambda x: 0.5 * x @ cov @ x - np.sum(np.log(x)) / n, np.full(n, 1 / n), jac=lambda x: cov @ x - 1 / (n * x),
                 method="L-BFGS-B", bounds=[(1e-10, None)] * n, options={"maxiter": 5000, "gtol": 1e-12}).x
    w = y / y.sum()
    if w.max() <= upper + 1e-9 and w.min() >= lower - 1e-9:
        return w
    def obj(w):
        rc = w * (cov @ w)
        return float(np.sum((rc / rc.sum() - 1 / n) ** 2))
    return _solve(obj, n, max(lower, 1e-6), upper, x0=w)


def frontier(mu: np.ndarray, cov: np.ndarray, lower=0.0, upper=1.0, points: int = 40) -> list[dict]:
    w0 = min_variance(cov, lower, upper)
    r0, r1 = float(w0 @ mu), max_return(mu, lower, upper)
    out = []
    for t in np.linspace(r0, r1, points):
        try:
            w = w0 if t == r0 else target_return(mu, cov, float(t), lower, upper)
        except OptimizationError:
            continue
        out.append({"expected_return": float(w @ mu), "volatility": float(np.sqrt(w @ cov @ w)), "weights": w.tolist()})
    return out


def bootstrap_max_sharpe(returns: np.ndarray, rf: float, lower: float, upper: float, draws: int, seed: int,
                         mu_fn=None, delta: float = 0.0) -> dict:
    """Re-estimate inputs on resampled histories (days drawn with replacement) and re-solve max Sharpe.
    The spread of the resulting weights shows how much the 'optimal' answer depends on sampling noise."""
    rng = np.random.default_rng(seed)
    T, n = returns.shape
    ws = []
    for _ in range(draws):
        sample = returns[rng.integers(0, T, T)]
        mu, cov = historical_inputs(sample)
        if mu_fn is not None:
            mu = mu_fn(sample)
        cov = shrink_covariance(cov, delta)
        try:
            ws.append(max_sharpe(mu, cov, rf, lower, upper))
        except OptimizationError:
            continue
    if not ws:
        return {"draws": 0}
    W = np.array(ws)
    return {"draws": len(ws), "mean": W.mean(axis=0).tolist(), "p05": np.percentile(W, 5, axis=0).tolist(),
            "p95": np.percentile(W, 95, axis=0).tolist(), "zero_share": (W < 1e-4).mean(axis=0).tolist()}
