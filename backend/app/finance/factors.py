"""Factor regressions: time-series OLS of excess returns on factor returns.

    r_t - rf_t = alpha + sum_k beta_k f_{k,t} + e_t

Coefficients are ordinary least squares. Standard errors are Newey-West (HAC), which stay
valid when residuals are heteroskedastic or autocorrelated, as daily equity returns are.
The lag length is the usual rule of thumb floor(4 (T/100)^(2/9)) with Bartlett weights.

Annualization: alpha and factor contributions are multiplied by the periods per year (252
daily, 12 monthly); residual volatility by sqrt(periods per year). A factor's contribution
to the average return is beta_k x mean(f_k), so the average excess return splits exactly
into alpha plus the contributions (an OLS identity, because the residuals have zero mean).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import stats

MODELS: dict[str, dict] = {
    "capm": {"name": "CAPM", "factors": ["MKT"]},
    "ff3": {"name": "Fama-French 3-factor", "factors": ["MKT", "SMB", "HML"]},
    "carhart": {"name": "Carhart 4-factor", "factors": ["MKT", "SMB", "HML", "MOM"]},
    "ff5": {"name": "Fama-French 5-factor", "factors": ["MKT", "SMB", "HML", "RMW", "CMA"]},
    "ff6": {"name": "Fama-French 5 + momentum", "factors": ["MKT", "SMB", "HML", "RMW", "CMA", "MOM"]},
}
FACTOR_INFO = {
    "MKT": ("Market", "Market return minus the risk-free rate."),
    "SMB": ("Size", "Small minus big: small-cap stocks minus large-cap stocks."),
    "HML": ("Value", "High minus low: high book-to-market (value) minus low (growth) stocks."),
    "RMW": ("Profitability", "Robust minus weak: high operating profitability minus low."),
    "CMA": ("Investment", "Conservative minus aggressive: low asset growth minus high."),
    "MOM": ("Momentum", "Winners minus losers over the prior 12 months, skipping the latest month."),
}


def newey_west_lags(n: int) -> int:
    return int(math.floor(4 * (n / 100) ** (2 / 9)))


def ols_hac(y: np.ndarray, X: np.ndarray, lags: int | None = None) -> dict:
    """OLS with an intercept already in X's first column; Newey-West covariance."""
    n, k = X.shape
    XtX_inv = np.linalg.inv(X.T @ X)
    beta = XtX_inv @ X.T @ y
    e = y - X @ beta
    L = newey_west_lags(n) if lags is None else lags
    u = X * e[:, None]
    S = u.T @ u
    for l in range(1, L + 1):
        w = 1 - l / (L + 1)
        G = u[l:].T @ u[:-l]
        S += w * (G + G.T)
    cov = XtX_inv @ S @ XtX_inv
    se = np.sqrt(np.diag(cov))
    t = beta / se
    dof = n - k
    p = 2 * stats.t.sf(np.abs(t), dof)
    sst = float(((y - y.mean()) ** 2).sum())
    sse = float((e ** 2).sum())
    r2 = 1 - sse / sst if sst > 0 else float("nan")
    adj = 1 - (1 - r2) * (n - 1) / dof if dof > 0 else float("nan")
    return {"beta": beta, "se": se, "t": t, "p": p, "r2": r2, "adj_r2": adj, "resid": e,
            "resid_std": float(np.sqrt(sse / dof)) if dof > 0 else float("nan"), "n": n, "lags": L}


def to_monthly(df: pd.DataFrame) -> pd.DataFrame:
    """Compound daily simple returns to calendar months; drops partial first/last months."""
    m = (1 + df).groupby(df.index.to_period("M")).prod() - 1
    counts = df.groupby(df.index.to_period("M")).size()
    full = counts[counts >= 15].index
    m = m.loc[m.index.isin(full)]
    m.index = m.index.to_timestamp("M")
    return m


def regress(asset_returns: pd.Series, factors: pd.DataFrame, model: str, frequency: str = "daily",
            rolling_window: int | None = None) -> dict:
    """Regress an asset's simple returns (not excess) on a model's factors.

    ``factors`` must hold the model's factor columns and RF, all as simple decimal returns.
    """
    cols = MODELS[model]["factors"]
    df = pd.concat([asset_returns.rename("R"), factors[cols + ["RF"]]], axis=1, join="inner").dropna()
    if frequency == "monthly":
        df = to_monthly(df)
    ppy = 252 if frequency == "daily" else 12
    min_n = 60 if frequency == "daily" else 24
    if len(df) < min_n:
        raise ValueError(f"Only {len(df)} {frequency} observations overlap with the factor data; "
                         f"at least {min_n} are needed.")
    y = (df["R"] - df["RF"]).to_numpy()
    F = df[cols].to_numpy()
    X = np.column_stack([np.ones(len(df)), F])
    res = ols_hac(y, X)
    b, se, t, p = res["beta"], res["se"], res["t"], res["p"]

    means = F.mean(axis=0)
    contrib = {c: float(b[i + 1] * means[i] * ppy) for i, c in enumerate(cols)}
    coefs = [{"term": "alpha", "label": "Alpha", "coef": float(b[0] * ppy), "coef_raw": float(b[0]),
              "se": float(se[0] * ppy), "t": float(t[0]), "p": float(p[0]), "annualized": True}]
    for i, c in enumerate(cols):
        coefs.append({"term": c, "label": FACTOR_INFO[c][0], "description": FACTOR_INFO[c][1],
                      "coef": float(b[i + 1]), "coef_raw": float(b[i + 1]), "se": float(se[i + 1]),
                      "t": float(t[i + 1]), "p": float(p[i + 1]), "annualized": False,
                      "factor_mean_annual": float(means[i] * ppy), "factor_vol_annual": float(F[:, i].std(ddof=1) * math.sqrt(ppy))})

    # Variance attribution: share of the fitted variance from each factor (covariance decomposition).
    fitted = F @ b[1:]
    var_y = float(y.var(ddof=1))
    var_share = {c: float(b[i + 1] * np.cov(F[:, i], fitted, ddof=1)[0, 1] / var_y) if var_y > 0 else None
                 for i, c in enumerate(cols)}

    out = {
        "model": model, "model_name": MODELS[model]["name"], "frequency": frequency, "periods_per_year": ppy,
        "start": str(df.index[0].date()), "end": str(df.index[-1].date()), "observations": res["n"],
        "hac_lags": res["lags"], "coefficients": coefs,
        "r2": res["r2"], "adj_r2": res["adj_r2"],
        "residual_vol": res["resid_std"] * math.sqrt(ppy),
        "total_vol": float(y.std(ddof=1) * math.sqrt(ppy)),
        "avg_excess_return": float(y.mean() * ppy),
        "avg_rf": float(df["RF"].mean() * ppy),
        "contributions": {"alpha": float(b[0] * ppy), **contrib},
        "variance_share": {**var_share, "residual": 1 - res["r2"]},
        "cumulative": _cumulative(df, y, X, b),
    }
    if rolling_window and len(df) > rolling_window + 20:
        out["rolling"] = _rolling(df, cols, rolling_window, step=5 if frequency == "daily" else 1, ppy=ppy)
        out["rolling_window"] = rolling_window
    return out


def _cumulative(df: pd.DataFrame, y: np.ndarray, X: np.ndarray, b: np.ndarray) -> list[dict]:
    """Cumulative excess return, the factor-explained part and the alpha + residual part."""
    explained = X[:, 1:] @ b[1:]
    rows = []
    c_y = c_f = c_a = 0.0
    step = max(1, len(df) // 400)
    for i, d in enumerate(df.index):
        c_y += y[i]
        c_f += explained[i]
        c_a += y[i] - explained[i]
        if i % step == 0 or i == len(df) - 1:
            rows.append({"date": str(d.date()), "actual": c_y, "factors": c_f, "alpha_resid": c_a})
    return rows


def _rolling(df: pd.DataFrame, cols: list[str], window: int, step: int, ppy: int) -> list[dict]:
    y_all = (df["R"] - df["RF"]).to_numpy()
    F_all = df[cols].to_numpy()
    rows = []
    for end in range(window, len(df) + 1, step):
        y = y_all[end - window:end]
        X = np.column_stack([np.ones(window), F_all[end - window:end]])
        b, *_ = np.linalg.lstsq(X, y, rcond=None)
        e = y - X @ b
        r2 = 1 - (e ** 2).sum() / ((y - y.mean()) ** 2).sum()
        rows.append({"date": str(df.index[end - 1].date()), "alpha": float(b[0] * ppy), "r2": float(r2),
                     **{c: float(b[i + 1]) for i, c in enumerate(cols)}})
    return rows
